# R10 · 独立复现入口

**任务**　接收指定的 CP1 场景，经 CP2 的基线和标注进入 CP3，重新扫描工作摩擦、发布、搜索并交付。不得指定最终候选、沿用历史搜索目录或临时补步骤。首次结果保存前只读本入口与指定输入，不查看旧结果解释。

## 1. 先声明本次范围

用户指定一行后才运行该行。以下为一次全新尝试的上限，不含重试、补标或额外取景。两种方式均复用 CP1 导出和粗标注，均不重新建模。

| `R10_MODE` | CP2 做什么 | 新固定模型请求 | 新搜索提案 | 新完整物理回放上限 |
| --- | --- | ---: | ---: | ---: |
| `reuse` | 读取并核验完整 CP2 交付和已冻结的运动观测 | 0 | ≤12 | 14，扫描 5 + 搜索 ≤9 |
| `rebuild` | 重跑 CP2 八步，新做精细标注和运动观测 | ≤24，精细 16 + 运动 8 | ≤12 | 15，另含基线 1 |

`reuse` 验证已有交付能否被新实验接手。要验证 CP2 从场景包重新构建，选 `rebuild`。两者都需要本机 CP2 Python 3.10、EGL、FFmpeg、ffprobe 和已配置的 Astra 服务（`http://127.0.0.1:4142/v1`，`gpt-6.3-astra`）。若没有获准使用的服务或预算，停下并记录。不要打印密钥。

**输入**　使用本机 `agentic_real2sim` 仓库、程序基线 `66200ee`、`assets/robot/` 及 `samples/droid_one_rpl/` 中下列文件。准备脚本记录当前提交，并比对上述基线的程序、脚本与样例。只检出 Git 会缺少 CP1 的 22 份资产。复用 CP2 还需要原目录下的视频和缓存。缺件就记录首个缺口。

## 2. 在根目录准备输入

在同一 Bash 进程设置 `export R10_MODE=reuse` 或 `export R10_MODE=rebuild`，只选获准的一项。先执行本段。[准备脚本](./prepare_r10.sh)使用新目录，标准输出只返回路径。失败时终端仍会给出已创建的目录。记录首个错误和退出码，不重试。

```bash
set -euo pipefail
export CP2_PYTHON=${CP2_PYTHON:-/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python}
export MUJOCO_GL=egl PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
py="$CP2_PYTHON"
b=$(bash docs/pipeline-refactoring/prepare_r10.sh "${R10_MODE:?先声明方式}")
inputs="$b/inputs.json"
cat "$inputs"
```

- 共用输入为 `cp1_m6_checkpoint/`、`prepared_episode/`、`cp1_m3_measurements/rectified_stereo.json`、`cp2_m7_static_background/annotations/`（含 supplemental）。检查 `version.txt`、`inputs.json`、`inputs.log`。CP1 技术包就绪与独立几何验收分开报告。
- `reuse` 把 CP1、录制材料、CP2 M1–M7 及精细背景按原相对路径复制到本次目录。只从 `cp2_m8_parameter_identification/` 取 `real_observations/` 到 `motion/`。确认 8 批、32 条观测，扫描和搜索从空目录开始。
- `rebuild` 直接引用共用输入。检查 `preview.log` 中 8 步都写入本次目录。此时还没有新基线或精细包，不能混用原精细标注或原运动观测。

## 3. 执行选定方式

**从这里开始会消耗预算。** 逐步留存命令、退出码和日志。命令失败即停，保留本次目录。不要跨方式切换、修补回复或追加预算。搜索内部按既定规则处理拒绝和停止。

```bash
if [ "$R10_MODE" = rebuild ]; then
  "$py" scripts/astra_sample.py cp2 "$b/cp2" --inputs "$inputs" 2>&1 | tee "$b/cp2.log"
  "$py" -m ar2s.astra63.static_background.fine_masks --inputs "$inputs" \
    --annotate-output "$b/masks" 2>&1 | tee "$b/masks.log"
  "$py" -m ar2s.astra63.static_background.fine_masks --inputs "$inputs" \
    --annotations "$b/masks/annotations.json" --output "$b/fine" 2>&1 | tee "$b/fine.log"
  "$py" -m ar2s.astra63.parameter_identification --inputs "$inputs" \
    --annotate-output "$b/motion" 2>&1 | tee "$b/motion.log"
fi
"$py" -m ar2s.astra63.parameter_identification --inputs "$inputs" \
  --observations "$b/motion/observations.json" --output "$b/scan" 2>&1 | tee "$b/scan.log"
"$py" -m ar2s.astra63.parameter_identification --inputs "$inputs" \
  --publish-from "$b/scan/identification.json" --output "$b/published" 2>&1 | tee "$b/published.log"
```

先读 `published/identification.json` 的 `sources` 和 `published/working_friction.json`。基线与精细背景须匹配本次清单。若没有 `provisional_working_candidate`，或发布视频未展示该候选，保留扫描结论并停在交接处。不要手选倍率。满足条件后只启动一次搜索。

**版本差异**　本页准备脚本锁定的历史基线 `66200ee` 另要求工作倍率为 0.75，否则停在交接处。R10.4 起的新搜索从 M8 读取倍率。接续已发布的新实验时，沿用该次清单和发布目录，跳过本页的历史基线准备步骤。

```bash
"$py" -m ar2s.astra63.grasp_alignment --inputs "$inputs" \
  --m8 "$b/published" --output "$b/search" 2>&1 | tee "$b/search.log"
```

## 4. 先保存首次结果

先写本次目录的 `first.md`，失败也写。若准备时尚未生成目录，保存第一条失败命令与原因。写完后再读计划和历史记录。

1. **独立性**　记录实际版本、方式、输入来源、每步命令与退出码、首个缺口、额外人工操作。只要临时补了步骤，就保留首次受阻结论。
2. **预算**　将固定调用、`search/search_history.json` 的 `calls`、回复文件、有效请求证据和实际物理回放分别计数。复用旧回复不计新请求。停止与越界占提案机会，配置最多 10 个，含复用的零位移配置。记录 `stop_reason`，请求是否送达不明时标未知。
3. **交付**　核对 `published/index.html` 的方法与复现链接、`published/README.md` 及观测页。核对 `search/experiment.json` 的来源。对照 `selected_alignment.json`、`alignment_report.json`、`validation.json` 与 `alignment_package.json` 的候选和清单。确认对应 `candidates/<id>/cache/states.npz`、`videos/ext1.mp4`、`videos/ext2.mp4` 和 `index.html` 齐全，视频可解码、页面链接指向本次结果。失败候选也要能打开其实际记录。缺件时保留失败位置。
4. **结论**　分别报告流程能否独立完成、技术交付、仿真任务和人工意见。只有 `task_success_demonstrated=true` 且 `selection_status=accepted_task_result` 才能报仿真任务成功。诊断候选可以交付。按 `published/timeline.json` 说明实拍覆盖范围。无本次人工意见时记“未复核”，同一 episode 的保留观测不算独立验证。

将首次记录的位置与结论追加到 [R10 工作项](./changes/R10-independent-handoff.md)，更新计划和首页。停在 R10，不启动其他验收或自动重试。
