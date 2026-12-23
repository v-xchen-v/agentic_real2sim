#!/usr/bin/env bash
# Stage R10 inputs only. No simulation, rendering or model requests.
set -euo pipefail
mode=${1:-}
case "$mode" in
  reuse|rebuild) ;;
  *) echo "Usage: bash docs/pipeline-refactoring/prepare_r10.sh reuse|rebuild" >&2; exit 2 ;;
esac
cd "$(dirname "$0")/../.."
py=${CP2_PYTHON:-/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python}
export MUJOCO_GL=egl PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
s=samples/droid_one_rpl
mkdir -p outputs
b=$(mktemp -d "outputs/r10-$mode-XXXXXXXX")
echo "本次目录 $b" >&2
# The caller captures just the path. Keep diagnostics visible even on failure.
inputs="$b/inputs.json"
git rev-parse HEAD > "$b/version.txt"
git diff --exit-code --stat 66200ee -- ar2s scripts assets/robot samples/droid_one_rpl >&2
command -v ffmpeg >&2
command -v ffprobe >&2

if [ "$mode" = reuse ]; then
  # Retain the relative links between manifests, including ../../../assets/robot.
  cp -a "$s"/{cp1_m6_checkpoint,prepared_episode} \
        "$s"/{cp2_m1_replay_inputs,cp2_m2_physics_assets,cp2_m3_sim_scene,cp2_m4_preflight} \
        "$s"/{cp2_m5_dynamic_replay,cp2_m6_replay_review,cp2_m6_textured_review} \
        "$s"/{cp2_m7_static_background,cp2_m7_static_background_fine_masks} "$b/"
  mkdir "$b/cp1_m3_measurements"
  cp "$s/cp1_m3_measurements/rectified_stereo.json" "$b/cp1_m3_measurements/"
  cp -a "$s/cp2_m8_parameter_identification/real_observations" "$b/motion"
  src=.
  baseline=cp2_m5_dynamic_replay/replay_run.json
  background=cp2_m7_static_background_fine_masks/background_package.json
else
  src="../../$s"
  baseline=cp2/m5/replay_run.json
  background=fine/background_package.json
fi
cat > "$inputs" <<JSON
{
  "cp1_package": "$src/cp1_m6_checkpoint/scene_package.json",
  "prepared": "$src/prepared_episode",
  "stereo": "$src/cp1_m3_measurements/rectified_stereo.json",
  "coarse_annotations": "$src/cp2_m7_static_background/annotations",
  "baseline": "$baseline",
  "background": "$background"
}
JSON
"$py" -B - "$inputs" "$mode" <<'PY' | tee "$b/inputs.log" >&2
import sys
from pathlib import Path

from scripts.astra_sample import check_cp2_inputs
from ar2s.astra63.observations import verify_sample
from ar2s.astra63.pipeline_inputs import PipelineInputs
from ar2s.astra63.checkpoint_contract import load_json, verify_inventory
from ar2s.astra63.scene_spec import require, sha256

p = PipelineInputs.load(Path(sys.argv[1]))
check_cp2_inputs(p)
verify_sample(p.prepared)
scene = load_json(p.cp1_package)
verify_inventory(scene, p.cp1_package.parent)
v = load_json(p.cp1_package.parent / 'validation_report.json')
require(v['success'] and v['acceptance']['package_ready'] and
        v['package_manifest_sha256'] == sha256(p.cp1_package), 'CP1 validation mismatch')
print(sys.argv[2], scene['episode_uuid'], 'CP1 package ready, checkpoint1:', v['acceptance']['checkpoint1'])
for path in (p.cp1_package, p.stereo, p.coarse_annotations/'annotations.json',
             p.coarse_annotations/'supplemental/supplemental.json'):
    print(path, sha256(path))
if sys.argv[2] == 'reuse':
    from ar2s.astra63.pipeline_sources import review_sources
    from ar2s.astra63.static_background.fine_masks.bundle import validate
    from ar2s.astra63.parameter_identification.observations import CONFIG, frozen_batches

    sources = review_sources(p, display=True)
    validate(p.background)
    require(load_json(p.baseline)['baseline_complete'], 'Incomplete CP2 baseline')
    source = p.root / 'motion/observations.json'
    _, batches = frozen_batches(source, load_json(CONFIG), sources.alignment, p.background, scene['episode_uuid'])
    print('motion batches', len(batches), 'observations', sum(map(len, batches.values())))
    for path in (p.baseline, sources.alignment, p.background, source):
        print(path.relative_to(p.root), sha256(path))
PY
if [ "$mode" = rebuild ]; then
  "$py" scripts/astra_sample.py cp2 "$b/cp2" --inputs "$inputs" --dry-run | tee "$b/preview.log" >&2
fi
printf '%s\n' "$b"
