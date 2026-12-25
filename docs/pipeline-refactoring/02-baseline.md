# 改动前 · 同一条命令，样例从哪来？

**首次失败在历史包校验。** 当前提交的 [样例命令](../../scripts/astra_sample.md) 能启动程序，但 Git 没有提供运行所需的全部资产。补齐已核对的样例后，同版入口才完整交付。下表沿一次排障过程逐行保留第一次失败。

2026-12-18 · `079bc542f59bd1cfbdd26ccf564a4c40cfeced2c` · 独立 checkout 根目录 · CP2 环境版本见[复现入口](./README.md)。使用 `env -i`，保留 HOME、指定 PATH、`PYTHONNOUSERSITE=1` 和 `MUJOCO_GL=egl`。命令为 `python scripts/astra_sample.py c008 <每次全新输出路径>`。

| 尝试 | 在前一次基础上改变什么 | 退出码 / 秒 | 实际停止位置 |
| --- | --- | --- | --- |
| `git-only` | 仅取提交内容，使用已有仿真环境 | 1 / 1.06 | `alignment` 校验 M9 抛出 `Missing/escaping package asset`。按清单顺序核对，312 项缺 109，首缺 `candidates/c000/cache/closure.json`。 |
| `m9` | 补 M9 清单缺件 109 项 | 1 / 5.39 | 进入 `Experiment`，M8 缺 `candidates/mu_0p50/cache/contacts.npz`。 |
| `m8` | 再补 M8 清单 243 项中的 156 项 | 1 / 5.99 | 进入 `load_replay_run`，M5 的回放资产不全。 |
| `bundle` | 从本机冻结样例补余下 3,882 项，核对已有文件，保留符号链接 | 0 / 188.30 | 复用零偏移，实际重放 c008，发布两路视频和页面。 |

前三次均未创建结果目录。补件由开发时 Codex 执行，程序没有自动恢复。最后一次启用了 `strace -f -e trace=openat` 记录文件访问，耗时不能用来做性能比较。样例副本中共有 4,147 个 Git 忽略项。复制后的全量校验将目录符号链接按链接目标比对，常规文件按 SHA-256 比对。

### 交付要查到哪一步？

- **进程中途**　08:02:46 UTC 的 `partial.json` 记录任务已经通过，但 `render.json` 和 `index.html` 仍不存在。此时程序还在执行。
- **退出以后**　c000 未完成任务，c008 被判 `lifted_and_placed_in_bowl`。读回 `states.npz` 与历史 SHA-256 一致，状态摘要为 `d083515426e3b266df216433a5ce729239a381736e554c158585bcd7f530ba4e`。两路视频各 616 帧，H.264，1920×424，30 fps。页面 10 个不同的本地引用全部可读。
- **范围**　模型调用 0 次，新增物理回放 1 次。没有新搜索或保留集验证。文件检查不能代替人工视觉复核。

<a name="proposal"></a>

### c008 的来源只作离线核对

保持 `calls/007/proposal.json` 不变，对 `calls/007` 和 `calls/008` 的 `memory.json` 分别调用 `validate(proposal, memory["candidates"])`。前者得到 `[-7, -7, 3] mm`，后者报 `Duplicate candidate`。输出见 `check_proposal.log`，解释见[半 Agentic](./half-agentic.md)。

### 证据在哪里？

根目录下 `outputs/pipeline-refactoring/fresh-20261218T075807Z/` 保存本机原始证据，Git 不包含这些文件。各尝试用同名前缀的 `.meta`、`.time`、`.log` 记录版本、退出和日志。`m9.json`、`m8.json`、`bundle.json` 记录每批补件。`bundle.check.json` 记录交付检查。`tests.log` 记录已提交的 `test_astra_sample_scripts.py` 和 `test_astra_grasp_alignment.py` 共 8 个测试通过，未使用工作区未提交的测试。

[改动与对照](./03-workflow.md) · [设计判断](./decisions.md)

<a name="r1"></a>

## R1 · 已有 c004 评价时，从两个时点恢复会怎样？

2026-12-18 · 业务代码与样例 `53eea87` · CP2 环境 Python 3.10.18 · [变更记录](./changes/R01-search-recovery-baseline.md) · [计划 R1](./decisions.md#r1)

**正常路径会停止。两个恢复路径都保留了完整候选，却少算一次未改善，准备再取提案。** 本次只观察搜索循环。固定 c008 回放的结果不参与本对照。

### 固定条件与中断点

从 [第 4 次提案前的记忆](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/calls/003/memory.json)取 c000–c003 和前三条尝试。使用[保存的提案](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/calls/003/proposal.json)和 [c004 评价](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/candidates/c004/evaluation.json)。c004 有效，加入前后最佳候选均为 c003。人工设 `calls=3`、`stale=2`，停止阈值为 3。

每组使用新的临时目录，预先放入相同评价。R1 测试运行真实的 `search.run`，用替身隔离实验环境、展示、提案与物理执行。在旧版 `search.py` 第 42 行候选写回前或写回完成后抛出异常，先读取磁盘，再对同一目录重新调用 `run`。没有模拟文件写到一半的损坏或实际进程崩溃。

| 场景 | 中断时磁盘上的候选 | 中断时 `pending` | 中断时 `calls / stale` |
| --- | --- | --- | --- |
| A 正常 | 无中断 | — | — |
| B 候选写回前 | c000–c003 | c004 | 4 / 2 |
| C 候选写回后 | c000–c004 | c004 | 4 / 2 |

B、C 中断时均有完整的 `evaluation.json`。两组都已记入第 4 条尝试，尚无 `stop_reason`。中断前已进入一次 `propose`。

### 最后一次截停时的实测结果

| 场景 | 已保存 `calls` | `stale` | 进入 `propose` 的次数及索引 | `execute` 次数 | 停止原因与截停位置 |
| --- | ---: | ---: | --- | ---: | --- |
| A 正常 | 4 | 3 | 1 次，`[3]` | 0 | 已写 `no_improvement_patience`，写入选取文件前截停 |
| B 写回前恢复 | 4 | 2 | 2 次，`[3, 4]` | 0 | 未产生，进入下一次提案时截停 |
| C 写回后恢复 | 4 | 2 | 2 次，`[3, 4]` | 0 | 未产生，进入下一次提案时截停 |

三组均为 c000–c004，c004 只有一条。四条 `attempts` 均为 `accepted`，索引 0–3 依次对应 c001–c004。`pending` 均已清除。测试逐项比对候选与尝试的完整内容。

`calls` 是累计写入的计数，提案次数只统计本次对照，含恢复前后。[循环](../../ar2s/astra63/grasp_alignment/search.py#L220-L242)先进入 `propose`，返回或处理请求失败后才增加计数。B、C 的替身在第二次进入时就截停。三组真实模型请求、物理重跑、渲染均为零。无法据此判断历史实验发生过中断或产生了额外费用。

### 复核

R1 当时在仓库根目录激活 CP2 环境。原对照 1 项和新增 3 项测试均通过，退出码 0。[R2](./changes/R02-search-recovery-fix.md) 已将相同命令下的断言改为检查正确的停止行为。再次运行会验证当前代码。

```bash
MUJOCO_GL=egl python -B docs/pipeline-refactoring/check_extraction.py Extraction.test_interrupted_patience
MUJOCO_GL=egl python -B -m unittest discover -s tests -p 'test_astra_search_recovery.py' -v
```

另从 `53eea87` 取相关源码、原检查和上述三份样例文件，加入新增测试，在临时目录用独立 HOME 和同一解释器复跑，两条命令均通过。工作区原有 9 项离线检查也全部通过。**这里的通过表示旧行为可以重复观察，修复验收见 [R2](./decisions.md#r2)。**

<a name="compare-recovery"></a>

### 怎样重新看到修复前的两个失败？

R1 的三项原始测试保存在提交 `0f1310e`，业务代码与 `53eea87` 相同。R2 将它们改为回归测试。要复核旧行为，在仓库根目录激活 CP2 环境，确保本地 Git 有 `53eea87`，运行以下命令。

```bash
MUJOCO_GL=egl python -B docs/pipeline-refactoring/compare_search_recovery.py
```

**当前复验与首次基线的区别**　[R12.2 补修](./changes/R12.2-w4-contract.md#review-fix)后，复验在临时副本中下调 c001 的损失，让 c002、c003 确实连续两次未改善。两版共用这份副本，比较的中断点和停止结果不变。首次基线保留上方原始条件。

[对照脚本](./compare_search_recovery.py)在临时目录导出旧版依赖和样例，用[同一组中断条件](../../tests/test_astra_search_recovery.py#L46-L111)先跑旧版，再只换入工作区的 `search.py`。C 按旧版写入顺序构造仍带 `pending` 的历史。两版分别启动独立 Python 进程，不切换工作区分支。

| 2026-12-18 实测 | A 正常 | B 写回前恢复 | C 写回后恢复 |
| --- | --- | --- | --- |
| `53eea87` | `stale=3`，`[3]` | `stale=2`，`[3, 4]` | `stale=2`，`[3, 4]` |
| 当前 `search.py` | `stale=3`，`[3]` | `stale=3`，`[3]` | `stale=3`，`[3]` |

六行均为 `calls=4`。方括号是实际进入 `propose` 的索引。脚本退出码 0 表示旧版两处漏计均已复现，当前版三组都按预期停止。它没有重跑真实搜索，也没有绕过真实实验目录的版本检查。

<a name="r3"></a>

## R3 · 新输出 B 到底读了谁的输入？

2026-12-18 · 业务代码 `ec8a032` · [计划 R3](./decisions.md#r3) · [变更记录](./changes/R03-input-sources.md) · [Review 后的反例](#r3-review) · [复核命令](#r3-checks)

**新建输出目录不能切换整条 Pipeline 的输入。** 下表中 A 代表 `samples/droid_one_rpl/`，B 代表临时目录 `run-B/`。分别观察各入口，未把它们串成一次真实运行。

| 给程序的输入 | 首次观察 | 判断 |
| --- | --- | --- |
| 指定 B 的 M4/M5 候选和区域 | 两者仍从 A 解析 M2 场景与 M3 标定。M5 省略区域参数也回到 A | 区域可显式指定，场景和标定另有默认来源 |
| `astra_sample.py cp2 B` | 8 次调度。末步组合 B 的彩色前景和 A 的粗标注、补充标注及标定 | 脚本明确复用。止于 B 的粗背景 |
| A 的精细标注配 B 的粗包 | 逐字节复制时通过绑定检查。只追加一个换行，报 `Wrong baseline/episode` | 同 episode 仍需匹配粗包摘要 |
| 运动标注同时给 B 的 `--baseline` 与 `--background` | 标注收到 B 的精细背景，视频和时间映射仍取 A。扫描入口才接收 B 的基线。发布时省略背景会取 A | 参数按子命令生效，标注前可能混用 |
| 直接给 `save_observations` 传 A 的观测和 B 的时间表路径 | 同一文件可进入视频核对。只追加换行，报 `Observation time alignment changed` | 单独测观测校验。完整入口若沿用旧清单，[加载回放输入](../../ar2s/astra63/replay_inputs.py#L227-L241)会先报 `Replay payload changed: time_alignment.json` |
| `search.run(B/search)`，A、B 都有交接文件 | B 的 `experiment.json` 冻结了 A 的工作摩擦、零位移缓存和碗方案。移走 A 的交接文件，B 的副本仍在，报 `FileNotFoundError` | 搜索固定读 A，输出参数没有选择上游的作用 |
| 给 `Review` 一个指向 B 的实验 | 取景装配收到 B 的场景和 A 的彩色资产、精细背景，时间轴也来自 A | 展示路径还会独立选源 |

测试把 CLI 下游调用、昂贵的依赖加载、物理执行和渲染替换掉。粗包和时间映射的正例都在下一项检查入口截停。搜索用最小清单执行真实的 `Experiment` 初始化与 `freeze`，在 c000 执行入口截停。最后一行单独测构造函数。以上不证明真实混合运行一定能通过全部检查。

<a name="r3-inputs"></a>

### 输入从哪里来？

以下路径相对 A，版本写作“最近修改该文件的提交 / SHA-256 前 12 位”。B 是路径对照，临时替身没有沿用历史数据的版本号。

<details>
<summary>CP1 外观与 CP2 的外部输入</summary>

| 输入和历史版本 | 由谁提供、怎么取得 | 消费者与路径 |
| --- | --- | --- |
| [`cp1_m4_scene/appearance_m3_masks/region_inputs/regions.json`](../../samples/droid_one_rpl/cp1_m4_scene/appearance_m3_masks/README.md) · `2113c08 / 308586231ded` | 早期 M3 的 [`opencv-sgbm` 分支](../../ar2s/astra63/measurements.py#L319-L354)保留 Astra 物体轮廓。取 Git 中同目录的 `image_inputs.json` 和 `run.json`。默认 `astra-direct` 只做直接估尺，不能补出这份轮廓 | [M4](../../ar2s/astra63/colorize_scene.py#L66-L84) 显式传 `--measurement-regions`，继承 3 px 腐蚀。[M5](../../ar2s/astra63/refinement.py#L289-L305) 默认取这个路径。换帧会拒绝。`--regions-file` 使用另一套规则 |
| `cp1_m2_scene_spec/scene_spec.json` · `f68e18e / 42d8a8fd23bf`。`cp1_m3_measurements/{rectified_stereo,measurements}.json` · `0040287 / da0790ca7474、885c8306749d` | M2 场景、M3 标定和估尺由样例提供。碗材质是另给的 [`cp1_m4_scene/appearance_materials.json`](../../samples/droid_one_rpl/cp1_m4_scene/appearance_materials.json) · `2113c08 / f4edf7d6640c` | [M4](../../ar2s/astra63/colorize_scene.py#L37-L43) 和 [M5](../../ar2s/astra63/refinement.py#L121-L126) 从工作目录下的 A 读取场景与标定，M5 另读尺寸。M4 通过 `--material-plan` 指定材质 |
| [`cp1_m6_checkpoint/scene_package.json`](../../samples/droid_one_rpl/cp1_m6_checkpoint/README.md) · `36fa48f / b70897ea074b` | [M6 导出](../../ar2s/astra63/checkpoint.py#L101-L148)选定的外观与几何，连同 `validation_report.json`、网格和图片一起领取或重建 | [CP2-M1](../../ar2s/astra63/replay_inputs.py#L99-L118) 校验包与技术验证记录。[彩色回放](../../ar2s/astra63/textured_review/bundle.py#L48-L60)沿仿真场景引用取包内外观网格，无需重做区域标注 |
| [`prepared_episode/SHA256SUMS`](../../samples/droid_one_rpl/prepared_episode/README.md) · `7c0c148 / 83c186650f4b`。`cp2_m1_replay_inputs/robot_manifest.json` · `14066a8 / b91444648dcf` | Git 提供双机位视频、时间戳、相机标定、`trajectory.h5`，以及仓库 `assets/robot/` 下 Panda 和 Robotiq 资产 | [M1](../../ar2s/astra63/replay_inputs.py#L41-L73)核对机器人文件。以场景起始时刻和记录的指令时钟生成 `B/m1/control_schedule.json`、`time_alignment.json` 和 `recorded_streams.npz` |

</details>

<details>
<summary>CP2 粗背景、精细背景和 CP3 的两种时间对应关系</summary>

| 输入和历史版本 | 由谁提供、怎么取得 | 消费者与路径 |
| --- | --- | --- |
| [`cp2_m7_static_background/annotations/`](../../samples/droid_one_rpl/cp2_m7_static_background/README.md) · `67cbbf2`。`annotations.json` 为 `c20417cb0968`，`supplemental/supplemental.json` 为 `dedd20060c84` | [粗标注入口](../../ar2s/astra63/static_background/observations.py#L71-L99)产生双机位各 8 帧标注。硬件遮罩来自另一次补充回答。复用时从 Git 取整个标注目录，包括配置和原回复 | [CP2 脚本](../../scripts/astra_sample.py#L17-L31)传两份路径，结合 `B/colored/textured_review.json` 构建 `B/m7/background_package.json`。构建循彩色前景的基线引用找视频，`--prepared` 在[新标注分支](../../ar2s/astra63/static_background/__main__.py#L18-L24)使用 |
| `cp2_m7_static_background/background_package.json` · `67cbbf2 / 161e5823fb73`。`cp2_m7_static_background_fine_masks/annotations/annotations.json` · `67cbbf2 / c5bd0ccc48a2` | [精细标注](../../ar2s/astra63/static_background/fine_masks/observations.py#L101-L125)另行生成。可领取匹配的标注和粗包。变更基线后需重新取得匹配证据 | [精细构建](../../ar2s/astra63/static_background/fine_masks/bundle.py#L40-L54)核对 `baseline_sha256` 和 episode。默认 `--baseline` 是 A 的粗包，需显式指定才能用 B |
| [`cp2_m7_static_background_fine_masks/background_package.json`](../../samples/droid_one_rpl/cp2_m7_static_background_fine_masks/README.md) · `67cbbf2 / c998dc6f766f` | 单独用 `static_background.fine_masks` 构建，或按该版本清单恢复。沿 `sources.coarse_background` 回到粗包，再沿 `sources.colored_review` 回到 `cp2_m6_textured_review/textured_review.json` | [运动标注](../../ar2s/astra63/parameter_identification/observations.py#L76-L85)用精细轮廓裁剪。M8 发布可传 `--background`。[M9 Review](../../ar2s/astra63/grasp_alignment/review.py#L19-L31)自行从 A 找精细包及关联的 `visual/`、`appearance.json` |
| **观测时间**　`cp2_m1_replay_inputs/time_alignment.json` · `14066a8 / f54bb052aa4a` → `cp2_m8_parameter_identification/real_observations/observations.json` · `660bad8 / 7ea7372ad449` | [CP2-M1](../../ar2s/astra63/replay_inputs.py#L139-L178)将每机位 284 帧对应到采集时刻。[M8 标注](../../ar2s/astra63/parameter_identification/__main__.py#L9-L24)固定从 A 取此表和视频，可复用已有观测目录避免请求 | [冻结观测校验](../../ar2s/astra63/parameter_identification/bundle.py#L35-L56)由 `replay_run.json → replay_inputs.json` 回查同目录时间表。实测两机位各 16 个最近帧、裁剪和分组均与 `real_motion.json` 一致。每机位 7 个拟合、9 个保留 |
| **展示时间**　`cp2_m6_replay_review/timeline.json` · `77a35c2 / 03b71db13015` | [M6](../../ar2s/astra63/replay_review/bundle.py#L49-L66)从回放状态和 M1 时间表生成 616 帧时间轴。粗、精背景和 M8 清单里对应文件摘要相同 | [M9 发布](../../ar2s/astra63/grasp_alignment/review.py#L85-L101)使用精细背景目录的 `timeline.json` 和 M8 的 `render.json` 所指视频。[拟合证据图](../../ar2s/astra63/grasp_alignment/review.py#L51-L83)单独用观测采集时刻匹配状态 |

</details>

<a name="r3-friction"></a>

### CP3 的工作摩擦是谁交给搜索的？

**R3 当时已找到历史交接文件，尚未找到生成步骤。** [R4 现在由扫描和发布直接写入](./03-workflow.md#r4)。 CP3-M1 的实验包仍位于 `A/cp2_m8_parameter_identification/`，下文简称 M8。`cp3_m1_parameter_identification/` 只有导航说明。

1. **原始基线**　[M8 清单](../../samples/droid_one_rpl/cp2_m8_parameter_identification/identification.json)的 `sources.baseline_run` 指向 `A/cp2_m5_dynamic_replay/replay_run.json`（`e972826 / 21d04377a2fd`），再指向 `A/cp2_m1_replay_inputs/replay_inputs.json`（`14066a8 / 7917c34890f0`）。
2. **扫描与发布**　[`build`](../../ar2s/astra63/parameter_identification/bundle.py#L126-L146)写出 `identification_report.json` 和 `identification.json`。[`publish`](../../ar2s/astra63/parameter_identification/artifacts.py#L45-L76)另加展示材料并更新清单。历史版本 `660bad8` 的报告摘要为 `24d192bd84a2`，发布后清单为 `0986113eefac`。交接必须明确绑定哪一版清单。
3. **另行交接**　同版 [`working_friction.json`](../../samples/droid_one_rpl/cp2_m8_parameter_identification/working_friction.json)（`e2045a9b9fee`）由 M8 的 `SHA256SUMS` 单独覆盖，未列入 `identification.json` 的 243 项资产。按[历史说明](../../samples/droid_one_rpl/cp2_m8_parameter_identification/README.md#给cp2-m9的工作摩擦)取同版文件。检索跟踪的 Python、Shell 和 Notebook，未找到独立写入入口，原操作者和生成命令未确认。
4. **搜索消费**　[`Experiment`](../../ar2s/astra63/grasp_alignment/experiment.py#L31-L81)固定从 A 读取 M8 和 `cp1_m6_checkpoint/evidence/build_plan.json`（`36fa48f / 0b2d59558acd`）。核对清单、报告和 `config.json`（`52443272e37a`）后按 `role=working_candidate` 找候选。还读 `features.json`、`real_motion.json` 和同候选的 `observed_robot.json`。[零位移执行](../../ar2s/astra63/grasp_alignment/executor.py#L52-L70)另读 `execution.json` 并复用缓存。

历史候选目录为 `M8/candidates/mu_0p75/`。交接的五份引用与清单逐项相符，本机文件摘要也相符。`override.json`（`6f27e1eab065`）、`score.json`（`110157157317`）在 Git 内。`cache/states.npz`（`ab711f8fa4a7`）、`cache/contacts.npz`（`9971ff3d442a`）和 `catalogue.json`（`ff741149d85b`）需配套缓存。[选择函数](../../ar2s/astra63/parameter_identification/scoring.py#L44-L66)用拟合集选候选，保留集参与后续诊断。0.75 是暂定工作倍率，0.5、0.75、2 在容差内近似等价，结论仍为 `range_only`。

<a name="r3-assets"></a>

### 本机有的文件，干净检出也有吗？

[只读核对脚本](./check_input_assets.py)逐项比较清单的 SHA-256，并核对路径是否在 Git 的 `HEAD` 中。下表是 `ec8a032` 本机与临时干净检出的首次结果。两处已有文件均无摘要冲突，范围仅限列出的清单。

| 清单 | 总项数 | 本机缺件 | 干净检出缺件 | 获取方式 |
| --- | ---: | ---: | ---: | --- |
| prepared / robot | 21 / 71 | 0 / 0 | 0 / 0 | 样例和仓库机器人目录 |
| CP1 场景包 | 32 | 0 | 22 | 领取同版包，或按 [CP1 恢复说明](../../samples/droid_one_rpl/cp1_m6_checkpoint/README.md)重建。首个缺件是 `assets/appearance/scene.blend` |
| CP2-M1 | 5 | 0 | 1 | 从原轨迹重建 `recorded_streams.npz` |
| 粗背景 / 精细背景 | 108 / 369 | 0 / 0 | 85 / 273 | 取匹配缓存，或在上游齐备后分别按[粗背景](../../samples/droid_one_rpl/cp2_m7_static_background/README.md)和[精细背景](../../samples/droid_one_rpl/cp2_m7_static_background_fine_masks/README.md)说明恢复 |
| CP3-M1 历史 M8 | 243 | 0 | 156 | 取匹配实验包，或按[恢复逻辑](../../ar2s/astra63/parameter_identification/artifacts.py#L79-L106)重跑冻结物理，含展示时还要重建展示材料 |

<a name="r3-review"></a>

### Review 补证 · 文件都能读，组合起来还对吗？

**以下结果保留 R3 的首次观察。** 在 `5737047` 可复现旧行为。[R4](./changes/R04-working-friction.md) 已把第一组改成拒绝错配的回归测试，其余三组留给 R6。

**原始样例核对通过。** [样例检查](../../tests/test_astra_input_sources.py#L56-L117)现在从报告选中的候选目录核对五份引用，按机位和时间索引逐条核对 32 条观测。以下每组只改临时副本的一处输入，观察业务函数怎么处理。

| 改动 | 正常输入 | 改动后的实际结果 | 后续 |
| --- | --- | --- | --- |
| [把工作候选的 states 引用换成另一候选的路径和摘要](../../tests/test_astra_input_sources.py#L333-L350) | 声明 `mu_0p75`，冻结倍率 0.75 | 声明和 override 引用仍为 0.75，冻结倍率变成 **0.50** | [R4](./decisions.md#r4) 核对五份文件是否属于同一候选 |
| [删除 ext2](../../tests/test_astra_input_sources.py#L681-L685) | 双机位各 16 条 | 接受，仅写出 ext1 的 **16 条** | [R6](./decisions.md#r6) 核对声明的机位集合 |
| [用首行覆盖 ext1 末行](../../tests/test_astra_input_sources.py#L687-L691) | 索引 0–15 | 拒绝，报 `Incomplete observation sampling` | R6 保留已有检查 |
| [将 crop_source_sha256 置为 64 个零](../../tests/test_astra_input_sources.py#L693-L700) | 32 条，摘要指向历史精细背景 | 仍接受 32 条，前后 `real_motion.json` 的 SHA-256 均与历史版本一致（前缀 `31976fc79c75`） | R6 核对本次指定的裁剪来源 |

**旧版为什么会通过？** `5737047` 的 `Experiment` 逐项校验摘要后，用 states 的上两级目录定位 `override.json`。两个候选都在同一清单内，单个文件的摘要都正确。测试用最小清单和缓存替身执行真实初始化与冻结，替换了上游加载，未执行动作。

[运动标注](../../ar2s/astra63/parameter_identification/observations.py#L191-L203)写入裁剪来源摘要。[save_observations](../../ar2s/astra63/parameter_identification/bundle.py#L35-L64)只遍历传入的机位，逐机位检查采样、视频和请求图片，未比对这份摘要。后三组直接调用该函数。重复索引在读取视频前被拒，其余两组从历史视频重建图片并核对已保存的回复。仅修改摘要的实验未改变裁剪框或图片内容。以上结果只覆盖这两个消费入口。

<a name="r3-checks"></a>

### 如何复核 R3？

在仓库根目录激活 CP2 环境，使用 Python 3.10。第一条只需跟踪文件，第二条只读检查本机缓存，缺件或摘要不符时退出码为 1。

```bash
MUJOCO_GL=egl python -B -m unittest discover -s tests -p 'test_astra_input_sources.py' -v
python -B docs/pipeline-refactoring/check_input_assets.py
```

首批 8 项通过，补齐背景链、搜索与展示来源等对照后共 13 项通过。临时检出 `ec8a032`，只加入这两个检查文件，再跑 [5 项样例核对与 8 项隔离对照](../../tests/test_astra_input_sources.py)和[原有 45 项检查](./changes/R02-search-recovery-fix.md#checks)，共 58 项通过。缓存脚本本机退出 0，干净检出按上表退出 1。没有补件、调用模型、运行仿真或渲染。

**Review 后复验**　同一基线，新增[四项对照](#r3-review)。本机及临时干净检出均通过 17 项 R3 检查，干净检出另过 45 项原有检查，共 62 项。缓存核对结果不变。第一条命令包含视频解码，无需模型请求、仿真或渲染。这是 `5737047` 的测试数。当前检查范围见 [R4 复核命令](./changes/R04-working-friction.md#checks)。

<a name="r6-1"></a>

## R6.1 · 指定 B 的 M8 以后，还会读 A 吗？

2026-12-22 · 代码 `5458e08` · [接口设计](./changes/R06.1-input-selection.md) · [计划](./decisions.md#r6-1) · [R6.2 修复后的结果](./changes/R06.2-pipeline-inputs.md)

**会。** R4 已让工作摩擦和零位移缓存跟随指定的发布包。下表前两行使用两套临时目录，保留真实的 [Experiment 初始化与冻结](../../ar2s/astra63/grasp_alignment/experiment.py#L31-L118)，替代上游场景加载和执行。后四行独立调用 [save_observations](../../ar2s/astra63/parameter_identification/bundle.py#L35-L64)，用 Git 中的视频、请求和回复重建图片，每次从全新观测副本开始。

| 对照 | `5458e08` 的实际结果 |
| --- | --- |
| A、B 的基线与背景分别逐字节相同，显式传入 B 的 M8 | 上游加载收到 B 的回放。`experiment.json` 中交接文件和零位移缓存来自 B，碗方案仍来自 A |
| 只移走临时 A 的 `replay_run.json`，仍传 B 的 M8 | 在[与历史样例比较](../../ar2s/astra63/grasp_alignment/experiment.py#L48-L57)时找不到 A 的基线，未进入执行 |
| 原始观测 | 32 条，32 个不同的 `(camera, time_index)` |
| 只把 ext1 的序列号写成 ext2 的 | 接受 32 条。视频本身没换 |
| ext1 第 0 项的请求时间从 0 改为 15 秒，同步修改批次映射，保留原帧与采集时间 | 接受 32 条。总表与批次一致，但与配置的采样时刻不符 |
| 将 ext1 首批文件复制到末批并同步回复摘要，总表不变 | 接受 32 条，只有 **28 个不同组合**。索引 0–3 各两次，12–15 缺失 |

最后一例能通过，因为程序[逐行检查批次能否在总表中找到，再比较总数](../../ar2s/astra63/parameter_identification/bundle.py#L49-L58)。[R3 重复总表索引](#r3-review)仍会被拒，两种输入不同。这里只验证读取与冻结边界，没有执行搜索、仿真、渲染或模型请求，不能据此推断历史样例存在这些错误。

<details>
<summary>如何复现这六个结果？</summary>

在 `5458e08` 的仓库根目录，使用 CP2 Python 环境。第一条命令的 35 项测试通过，包含 R3 已记录的标注路径、Review 选源和缺机位对照。第二条复用测试中的临时目录，验证上表。后续修复后应在该版本回看旧行为。

```bash
export MUJOCO_GL=egl PYTHONPATH="$PWD:$PWD/tests"
python -B -m unittest test_astra_input_sources test_astra_sample_scripts
python -B - <<'PY'
from collections import Counter
from unittest.mock import patch
from test_astra_input_sources import (
    InputSelection, ObservationConsumption, M8, experiment, search,
    check_reference, load_json, write_json, shutil,
)

case = InputSelection()
try:
    case.setUp()
    inputs = case.make_search_inputs()
    inputs[-2]["sim_scene"] = case.b / "scene/sim_scene.json"
    out = case.b / "search"
    with (patch.object(experiment, "SAMPLE", case.a),
          patch.object(experiment, "sources", return_value=inputs) as sources,
          patch.object(search, "execute", side_effect=InterruptedError("stop")) as execute,
          patch.object(search, "propose") as propose):
        with case.assertRaisesRegex(InterruptedError, "stop"):
            search.run(out, m8=case.b / M8)
        baseline = "cp2_m5_dynamic_replay/replay_run.json"
        sources.assert_called_once_with(case.b / baseline)
        frozen = load_json(out / "experiment.json")
        paths = [check_reference(ref, out) for ref in frozen["sources"]]
        assert case.a / "cp1_m6_checkpoint/evidence/build_plan.json" in paths
        assert case.b / M8 / "working_friction.json" in paths
        assert check_reference(frozen["zero_source"], out).is_relative_to(case.b / M8)
        (case.a / baseline).rename(case.a / "held")
        with case.assertRaises(FileNotFoundError) as error:
            search.run(case.b / "retry", m8=case.b / M8)
        assert error.exception.filename == str(case.a / baseline)
        execute.assert_called_once()
        propose.assert_not_called()
        print("B baseline + B M8 + A bowl. Removing A baseline blocks retry.")
finally:
    case.doCleanups()

for mode in ("control", "serial", "time", "batch"):
    case = ObservationConsumption()
    try:
        case.setUp()
        cameras = case.labels["cameras"]
        camera = cameras["ext1"]
        first, *_, last = camera["batches"]
        folder = case.source.parent / first["directory"]
        if mode == "serial":
            camera["serial"] = cameras["ext2"]["serial"]
        if mode == "time":
            path = folder / "mapping.json"
            records = load_json(path)
            records[0]["requested_time_s"] = camera["mapping"][0]["requested_time_s"] = 15
            write_json(path, records)
        if mode == "batch":
            shutil.copytree(folder, case.source.parent / last["directory"], dirs_exist_ok=True)
            last["reply_sha256"] = first["reply_sha256"]
        rows = case.consume(mode)
        keys = Counter((r["camera"], r["time_index"]) for r in rows)
        print(mode, len(rows), len(keys))
        assert len(rows) == 32 and len(keys) == (28 if mode == "batch" else 32)
    finally:
        case.doCleanups()
PY
```

</details>
