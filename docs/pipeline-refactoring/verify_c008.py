"""Check one finished c008 delivery against the frozen sample in the current checkout."""
import argparse
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = set()
        self.videos = set()

    def handle_starttag(self, tag, attrs):
        for key, path in attrs:
            if key in ("href", "src") and path:
                self.links.add(path)
                if tag == "video" and key == "src":
                    self.videos.add(path)


def check(output):
    sample = Path("samples/droid_one_rpl/cp2_m9_grasp_alignment")
    report = json.loads((output / "alignment_report.json").read_text())
    states = "candidates/c008/cache/states.npz"
    digest = sha256((output / states).read_bytes()).hexdigest()
    if not (report["selected_candidate"] == "c008" and report["task_accepted"] is True
            and report["states_byte_identical"] is True and report["physics_rollouts"] == 1
            and report["new_model_calls"] == 0 and digest == report["replayed_states_sha256"]
            == report["original_states_sha256"] == sha256((sample / states).read_bytes()).hexdigest()):
        raise ValueError("Check c008 task, replay settings and state hashes")

    page = Page()
    page.feed((output / "index.html").read_text())
    page.close()
    expected = {"videos/ext1.mp4", "videos/ext2.mp4"}
    if page.videos != expected or "alignment_report.json" not in page.links:
        raise ValueError("Expected two camera views and a link to the report")
    for target in sorted(page.links):
        path = (output / target).resolve()
        if not path.is_relative_to(output) or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Broken or external page link: {target}")

    videos = {}
    for target in sorted(expected):
        raw = subprocess.check_output([
            "ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0",
            "-show_entries", "stream=codec_name,width,height,avg_frame_rate,nb_read_frames",
            "-of", "json", str(output / target)
        ])
        stream, = json.loads(raw)["streams"]
        if stream != dict(codec_name="h264", width=1920, height=424, avg_frame_rate="30/1",
                          nb_read_frames="616"):
            raise ValueError(f"Unexpected video: {target} {stream}")
        videos[target] = stream
    return {"states_sha256": digest, "task_accepted": True, "videos": videos,
            "links": sorted(page.links), "human_review": "not_assessed"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    print(json.dumps(check(parser.parse_args().output.resolve()), indent=2))
