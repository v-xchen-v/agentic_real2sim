"""R3: compare recorded SHA-256 values with local files and paths tracked in HEAD."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "samples/droid_one_rpl"


def groups():
    def read(name):
        return json.loads((SAMPLE / name).read_text())

    m1 = "cp2_m1_replay_inputs"
    replay = read(m1 + "/replay_inputs.json")
    yield "prepared", m1, replay["sources"]["prepared"].values()
    yield "robot", m1, read(m1 + "/robot_manifest.json")["assets"]
    yield "CP2-M1", m1, replay["payloads"].values()
    for label, folder, filename in (
        ("CP1", "cp1_m6_checkpoint", "scene_package.json"),
        ("coarse", "cp2_m7_static_background", "background_package.json"),
        ("fine", "cp2_m7_static_background_fine_masks", "background_package.json"),
        ("M8", "cp2_m8_parameter_identification", "identification.json"),
    ):
        yield label, folder, read(folder + "/" + filename)["assets"]


def digest(path):
    result = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def main():
    tracked = set(subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", "HEAD"], cwd=ROOT, text=True
    ).splitlines())
    complete = True
    print("group    entries  outside_HEAD  missing  changed  first_local_issue")
    for label, root, rows in groups():
        missing, changed, outside = [], [], 0
        for row in rows:
            path = (SAMPLE / root / row["path"]).resolve()
            name = path.relative_to(ROOT).as_posix()
            outside += name not in tracked
            if not path.is_file():
                missing.append(name)
            elif digest(path) != row["sha256"]:
                changed.append(name)
        issues = missing + changed
        print(f"{label:8} {len(rows):7} {outside:13} {len(missing):8} {len(changed):8}  "
              f"{issues[0] if issues else '-'}")
        if issues:
            complete = False
    return 0 if complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
