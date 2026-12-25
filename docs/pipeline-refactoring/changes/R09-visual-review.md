# R9 · 固定 c008 的双机位复核

2026-12-23 · [计划 R9](../decisions.md#r9) · [人工复核方法](../human.md#review) · **交付版本已核对，人工未复核**

用浏览器打开本机 `outputs/pipeline-refactoring/R09-c008-zBXzboMz.html`。上方为 ext1，下方为 ext2，每路从左到右依次是实拍、零偏移 c000、选定的 c008。点 **16 s 入碗** 从四分之一速开始，暂停后可同步逐帧查看。[重新生成页面](#checks)

<a name="observations"></a>

## 请复核这三个动作

本页对应 `outputs/c008-zBXzboMz/result/`，回放代码 `079bc54`，固定选择 c008 V2，状态摘要 `d083515426e3`。以下均为从 0 编号的展示帧。表中列出待观察的动作，收到意见后在最后一栏追加复核人、日期、机位、帧号、观察和决定。

| 播放入口 | ext1 要看什么 | ext2 要看什么 | 人工记录 |
| --- | --- | --- | --- |
| 7 s · 抓起，帧 210–300 | 比较 210、257、300，罐底何时离开支撑面？ | 对照同一段，罐子是否随夹爪上移，途中有无滑落？ | 未复核 |
| 16 s · 入碗，帧 480–569 | 慢看 519–528，罐子接近碗沿、夹爪张开的先后是否与实拍一致？ | 对照碗沿和罐子轨迹，接触后有无异常反弹或侧移？ | 未复核 |
| 19 s · 末态，帧 570–615 | 看夹爪离开后罐子是否继续移动。实拍只对照到 606。 | 从另一侧看罐子是否留在碗内，标明遮挡。607–615 只能看仿真。 | 未复核 |

**记录意见**　可以直接回复 `R9 / 复核人 / ext1 或 ext2 / 帧号或秒数 / 看到的动作 / 通过、退回或无法判断`。两路分开记录。遮挡或缺帧的部分记“无法判断”，未收到意见的部分保留“未复核”。若两路、复核人或程序判断有冲突，保留各自依据，先查时间映射和评分覆盖，暂停签收。页面只播放视频，决定记在本表。

## 哪些结论已有证据？

- **抓起**　[程序评价](../../../samples/droid_one_rpl/cp2_m9_grasp_alignment/candidates/c008/evaluation.json#L20-L29)给出的稳定举起区间为 8.565–17.285 s。7 s 是观察开始时刻。
- **入碗**　仿真首次检测到罐子与碗接触的时刻为 17.3385 s，最后一次记录到夹爪与罐子接触是在 [17.590 s](../../../samples/droid_one_rpl/cp2_m9_grasp_alignment/candidates/c008/evaluation.json#L63-L76)。仅凭这两个时间无法判断碰撞是否自然。
- **末态**　[程序](../../../ar2s/astra63/grasp_alignment/evaluator.py#L105-L126)在仿真最后 0.5 s 检查放置、静止、碗接触和释放，结果为 `task_accepted=true`。两路实拍的最后采集时刻分别是 20.201 s 和 20.206 s，无法据此确认实物一直稳定到仿真结束。

[展示时间表](../../../samples/droid_one_rpl/cp2_m6_replay_review/timeline.json)按最近采集帧配对。该文件与本次展示使用的精细背景时间表逐字节一致。表中时间均为秒。

| 展示帧 | 仿真时刻 | ext1 实拍帧 / 采集时刻 | ext2 实拍帧 / 采集时刻 | 罐子与碗的接触点数 |
| --- | ---: | --- | --- | ---: |
| 520 | 17.3335 | 243 / 17.368 | 243 / 17.356 | 0 |
| 521 | 17.3665 | 243 / 17.368 | 243 / 17.356 | 3 |
| 606 | 20.2000 | 283 / 20.201 | 283 / 20.206 | 8 |
| 607 | 20.2335 | 无 | 无 | 9 |
| 615 | 20.4750 | 无 | 无 | 9 |

两路实拍在 520、521 各自复用了第 243 帧，不能从中读出实物首次接触的精确时刻。视频末帧播放位置为 20.500 s，仿真取最后一个有效状态 20.475 s。

**历史归属**　[用户当时偏好 c008](../../../samples/droid_one_rpl/cp2_m9_grasp_alignment/release_review.json)的意见保留在原记录。旧保留集结果仍[属于 c009](../../../samples/droid_one_rpl/cp2_m9_grasp_alignment/validation.json)，c008 为 `not_evaluated`。固定回放的 `validation.json` 为 `not_performed`。本轮没有新增评价或人工意见。

<a name="checks"></a>

## Before / After · 如何避免看错版本？

以 `eff3695` 为基线。[原交付检查](../verify_c008.py)核对状态、链接和视频规格。[复核页生成脚本](../review_c008.py)先运行原检查，再对照 [V2 原清单](../../../samples/droid_one_rpl/cp2_m9_grasp_alignment/alignment_package.json#L1560-L1567)中的状态和两路视频摘要。这样可以同时排除同规格的旧视频和机位错配。

| 同一份交付 | 原检查 | 生成复核页 |
| --- | --- | --- |
| 两路均为本次 c008 | 通过 | 通过，两路内嵌视频与原件逐字节一致 |
| 在临时副本中只把 ext2 换成 [V1 c009](../../../samples/droid_one_rpl/cp2_m9_grasp_alignment/selection_v1/selected_alignment.json) 的同名视频 | 仍通过，均为 H.264、1920×424、30 fps、616 帧 | 拒绝 `videos/ext2.mp4`，没有写出页面 |
| 在临时副本中交换 c008 两路视频的文件名 | 仍通过 | 读到第一路即拒绝 `videos/ext1.mp4`，没有写出页面 |

从项目根目录执行。需要本次完整回放目录、[匹配的样例包](../README.md)和 ffprobe。原目录与离线页均在 Git 之外。已有离线页可单独打开，无需安装依赖。重新生成时指定新的文件名。

```bash
r=outputs/c008-zBXzboMz/result
python3 -B docs/pipeline-refactoring/review_c008.py "$r" outputs/R09-check.html
```

Chrome 138 自动检查了两路的三个播放入口、慢放、暂停、前后逐帧、末帧重播和缺帧提示。实测暂停后两机位落在同一展示帧。播放时的进度显示以 ext1 为准，精确对照请先暂停。按上述命令重新生成的页面与本机交付页逐字节一致，另通过 9 项[离线流程检查](../README.md#checks)。

<details>
<summary>复查首次接触与实拍覆盖 · 需要 CP2 环境的 NumPy</summary>

```bash
py=${CP2_PYTHON:-/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python}
"$py" -B - <<'PY'
import json
from pathlib import Path
import numpy as np

c = Path("outputs/c008-zBXzboMz/result/candidates/c008")
frames = json.loads(Path("samples/droid_one_rpl/cp2_m6_replay_review/timeline.json").read_text())["frames"]
pairs = json.loads((c / "catalogue.json").read_text())["pairs"]
pair = next(p["index"] for p in pairs if sorted(p["roles"]) == ["beverage_can", "receiving_bowl"])
with np.load(c / "cache/states.npz") as states:
    active = states["pair_active_count"][:, pair]
    print("first active contact", states["time_s"][np.flatnonzero(active)[0]])
    for i in (520, 521, 606, 607, 615):
        f = frames[i]
        print(i, f["sim_time_s"], f["cameras"], active[f["state_index"]])
PY
```

</details>

**适用范围与回退**　仅绑定这份固定 c008 交付。重新编码也会改变摘要，其他版本另留证据。R10 应使用当次交付的身份与人工意见。移除本页工具后仍可用原 `result/index.html`，需手工核对视频版本和播放位置。未修改评分、原交付或历史样例，未发模型请求或重跑仿真。

**待复核**　两机位中，罐子接触碗沿到夹爪松开的动作是否与实拍相符？请注明能支持判断的帧号。
