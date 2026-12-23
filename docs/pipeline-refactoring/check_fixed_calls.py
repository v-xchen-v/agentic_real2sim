"""Read the 44 archived DROID fixed calls. No API, rendering or sample writes."""
import base64
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ar2s.astra63 import appearance, dimension_consensus as dimensions, measurements, scene_builder, scene_spec
from ar2s.astra63.parameter_identification import observations as motion
from ar2s.astra63.scene_spec import require
from ar2s.astra63.static_background import observations as coarse
from ar2s.astra63.static_background.fine_masks import masks, observations as fine, review

SAMPLE = ROOT / "samples/droid_one_rpl"
M2 = SAMPLE / "cp1_m2_scene_spec"
M3 = SAMPLE / "cp1_m3_measurements"
M4 = SAMPLE / "cp1_m4_scene"
BACKGROUND = SAMPLE / "cp2_m7_static_background"
FINE = SAMPLE / "cp2_m7_static_background_fine_masks"
MOTION = SAMPLE / "cp2_m8_parameter_identification/real_observations"


def read(path):
    return json.loads(path.read_text())


def check_images(directory, request, root, rows, labels):
    """A Git export has the ordered digests but only some of the original images."""
    content = request["input"][0]["content"]
    images = [part for part in content if part["type"] == "input_image"]
    require(images == content[2::2] and (labels is None or len(labels) == len(rows)), str(directory))
    available = 0
    for index, (part, row) in enumerate(zip(images, rows, strict=True)):
        label = content[1 + 2 * index]["text"]
        if labels is None:  # CP1 uses JSON labels. M3 relocated the source PNGs.
            actual = json.loads(label)
            expected = dict(row)
            if "source_png" in expected:
                expected["source_png"] = Path(expected["source_png"]).name
            require({"observation_id", "eye", "frame_index", "camera_role"} <= actual.keys()
                    and all(expected[k] == value for k, value in actual.items()), f"Wrong label {directory} #{index}")
        else:
            require(label == labels[index], f"Wrong label {directory} #{index}")
        image = part["image_url"]
        path = root / row["path"]
        require(image["sha256"] == row["sha256"], f"Wrong image order or digest: {path}")
        if path.is_file():
            data = path.read_bytes()
            require(len(data) == image["bytes"] and sha256(data).hexdigest() == image["sha256"], str(path))
            part["image_url"] = image["data_url_header"] + "," + base64.b64encode(data).decode()
            available += 1
    return available


def audit():
    records = []

    def check(directory, name, rows, result, *, root=None, labels=None, prompt=None, schema=None):
        request = read(directory / "request.json")
        response = read(directory / "response.json")
        where = str(directory.relative_to(SAMPLE))
        model = request["model"]
        require(model == response["requested_model"] == response["model"] == "gpt-6.3-astra"
                and response["http_status"] == 200 and response["status"] == "completed"
                and response["success"] and response["automatic_retries"] == 0, where)
        tokens = request["max_output_tokens"]
        require(not request["stream"] and tokens == (16000 if directory == M2 else 128000), where)
        fmt = request["text"]["format"]
        reply = json.loads(response["text"])
        require(fmt["name"] == name and fmt["strict"] and fmt["type"] == "json_schema"
                and set(reply) == set(fmt["schema"]["required"]), where)
        if result:
            require(reply == read(directory / result), f"Derived output differs: {where}")
        text = request["input"][0]["content"][0]["text"]
        available = check_images(directory, request, root or directory, rows, labels)
        wire = "unrecorded"
        if name not in ("cp1_scene_understanding", "cp1_measurement_regions"):
            transport = read(directory / "request_transport.json")
            require(transport["image_count"] == len(rows) and transport["bytes"] == response["request_bytes"]
                    and transport["bytes"] <= transport["max_request_bytes"] == 4800000, where)
            wire = "metadata"
            if available == len(rows):
                payload = json.dumps(request, allow_nan=False).encode()
                require(len(payload) == transport["bytes"] and sha256(payload).hexdigest() == transport["payload_sha256"],
                        f"Request payload differs: {where}")
                wire = "verified"
        records.append(dict(directory=where, schema=name, model=model, max_output_tokens=tokens,
                            automatic_retries=response["automatic_retries"], images=len(rows),
                            images_verified=available, transport=wire,
                            prompt_prefix_matches=text.startswith(prompt) if prompt else None,
                            schema_matches=fmt["schema"] == schema if schema else None))
        return reply

    check_scene(check)
    check_background(check)
    check_annotations(check)
    require(len({r["directory"] for r in records}) == len(records) == 44
            and sum(r["images"] for r in records) == 271, "Unexpected DROID call inventory")
    return records


def check_scene(check):
    source = read(M2 / "inputs.json")
    spec = read(M2 / "scene_spec.json")
    budget = read(M2 / "run.json")["budget"]
    require(budget["read_timeout_seconds"] == 240 and budget["max_output_tokens"] == 16000, "M2 budget")
    check(M2, "cp1_scene_understanding", source["images"], "scene_understanding.json",
          prompt=scene_spec.PROMPT, schema=scene_spec.SceneUnderstanding.model_json_schema())
    frames = []
    for pair in source["selected_pairs"]:
        folder = M3 / pair["id"]
        initial = pair["id"] == spec["target"]["pair_id"]
        prompt = dimensions.FRAME_PROMPT + ("\nInitial geometry instructions:\n" + dimensions.INITIAL_PROMPT if initial else "")
        raw = check(folder / "model_call", "cp1_per_time_dimensions", read(folder / "sent_images.json"), None,
                    root=folder, prompt=prompt, schema=dimensions.FramePrediction.model_json_schema())
        frames.append(dimensions.validate_frame(raw, spec, pair, read(folder / "image_inputs.json"), initial))
    values = dimensions.aggregate_dimensions(frames, spec["target"]["pair_id"])["objects"]
    height = values["receiving_bowl"]["height_m"]
    require(height["status"] == "unknown" and height["value_m"] is None and height["retained_count"] == 0,
            "Insufficient evidence must leave bowl height unknown")
    plan = check(M4 / "model_call", "cp1_m4_parametric_build_plan", read(M4 / "sent_images.json"), "../build_plan.json",
                 root=M4, prompt=scene_builder.PROMPT, schema=scene_builder.BuildPlan.model_json_schema())
    scene_builder.validate_plan(plan, spec, read(M3 / "measurements.json"), read(M4 / "image_inputs.json"))
    color = M4 / "appearance_projected"
    check(color / "model_call", "cp1_m4_color_regions", read(color / "sent_images.json"), "../color_regions.json",
          root=color, prompt=appearance.PROMPT, schema=appearance.ColorRegions.model_json_schema())
    region = M4 / "appearance_m3_masks/region_inputs"
    left = [r for r in read(region / "image_inputs.json") if r["eye"] == "left"]
    check(region / "region_call", "cp1_measurement_regions", left, "../regions.json", root=M3 / "full/pair_000",
          prompt=measurements.REGION_PROMPT, schema=measurements.Regions.model_json_schema())


def check_background(check):
    cameras = ("ext1", "ext2")
    for role in cameras:
        folder = BACKGROUND / "annotations" / role
        rows = read(folder / "images.json")
        indices = read(folder.parent / "config.json")["frame_indices"]
        labels = [f"{role} frame_index={i}; 640x360 pixels." for i in indices]
        raw = check(folder, "cp2_static_background_exclusions", rows, "annotations.json", root=folder.parent,
                    labels=labels, prompt=coarse.PROMPT, schema=coarse.schema())
        coarse.validate_reply(raw, indices, 640, 360)
    assets = {r["path"]: r for r in read(BACKGROUND / "background_package.json")["assets"]}
    rows = [assets[f"annotations/supplemental/images/{role}_{file}"] for role in cameras
            for file in ("original.jpg", "filled.png", "audit.png")]
    check(BACKGROUND / "annotations/supplemental", "background_static_mask_supplement", rows, "supplemental.json",
          root=BACKGROUND, labels=[f"{role} {kind} 640x360" for role in cameras for kind in ("original", "background", "audit")])
    for stage in ("initial", "final"):
        folder = BACKGROUND / "review_history" / stage
        rows = [dict(r, path=r["path_from_package"]) for r in read(folder / "inputs.json")["images"]]
        raw = check(folder, "background_visual_screening", rows, "review.json", root=BACKGROUND,
                    labels=[f"{r['camera']} {r['label']}" for r in rows])
        require(raw["passed_visual_screening"] is False, str(folder))


def check_annotations(check):
    annotations = read(FINE / "annotations/annotations.json")
    observations = read(MOTION / "observations.json")
    for role in ("ext1", "ext2"):
        for frame in annotations["cameras"][role]["frames"]:
            folder = FINE / "annotations" / frame["directory"]
            require(scene_spec.sha256(folder / "polygons.json") == frame["reply_sha256"], str(folder))
            rows = read(folder / "images.json")
            labels = [f"image_id={r['id']}; sent_size={r['sent_size']}; source_crop_xywh={r['crop_xywh']}" for r in rows]
            prompt = fine.PROMPT + f"\nCamera {role}, original frame {frame['frame_index']}."
            if frame["directory"] == "ext2/000200":
                check_correction(check, folder, rows, labels, prompt)
            else:
                raw = check(folder, "cp2_fine_background_exclusions", rows, "polygons.json", labels=labels,
                            prompt=prompt, schema=fine.schema())
                masks.validate_reply(raw, rows)
        folder = FINE / "review" / role
        rows = read(folder / "inputs.json")
        raw = check(folder, "cp2_fine_background_mask_screening", rows, "review.json",
                    labels=[r["label"] for r in rows], prompt=review.PROMPT, schema=review.schema())
        require(raw["visual_screening_passed"] == (role == "ext1"), str(folder))

        camera = observations["cameras"][role]
        for batch in camera["batches"]:
            folder = MOTION / batch["directory"]
            start = batch["batch"] * 4
            mapping = camera["mapping"][start:start + 4]
            require(mapping == read(folder / "mapping.json")
                    and scene_spec.sha256(folder / "observations.json") == batch["reply_sha256"], str(folder))
            labels = [f"time_index={m['time_index']}; real capture={m['capture_time_s']:.4f}s; frame={m['frame_index']}; "
                      f"{kind}; crop original xywh={m['crop_xywh']}. Return FULL original coordinates."
                      for m in mapping for kind in ("full", "crop")]
            raw = check(folder, "cp2_real_motion_observations", read(folder / "images.json"), "observations.json",
                        labels=labels, prompt=motion.PROMPT, schema=motion.schema())
            motion.validate_reply(raw, [m["time_index"] for m in mapping])


def check_correction(check, folder, rows, labels, prompt):
    context = read(folder / "repair_context.json")
    prior = folder / context["prior_directory"]
    require(scene_spec.sha256(prior / "response.json") == context["prior_response_sha256"]
            and rows == read(prior / "images.json"), "Wrong original response or changed correction inputs")
    old = check(prior, "cp2_fine_background_exclusions", rows, None, labels=labels, prompt=prompt, schema=fine.schema())
    try:
        masks.validate_reply(old, rows)
    except ValueError as error:
        require(str(error) == context["error"] == "Hole outside outer polygon", str(error))
    else:
        raise AssertionError("Rejected mask unexpectedly passed")
    instruction = read(folder / "request.json")["input"][0]["content"][-1]["text"]
    require(json.loads(instruction.split("Prior JSON:")[-1]) == old, "Correction did not include the rejected reply")
    new = check(folder, "cp2_fine_mask_hole_correction", rows, "polygons.json", labels=labels,
                prompt=fine.PROMPT, schema=fine.schema())
    masks.validate_reply(new, rows)
    require(context["invalid_hole_polygon_indices"] == [6] and len(old["polygons"][6]["holes"]) == 1, str(folder))
    old["polygons"][6]["holes"] = []  # Compare a parsed copy only.
    require(old["polygons"] == new["polygons"], "Unexpected changes outside the rejected hole")


if __name__ == "__main__":
    calls = audit()
    print(json.dumps(dict(calls=calls, count=len(calls), image_occurrences=sum(r["images"] for r in calls),
                          images_verified=sum(r["images_verified"] for r in calls),
                          payloads_verified=sum(r["transport"] == "verified" for r in calls)), indent=2))
