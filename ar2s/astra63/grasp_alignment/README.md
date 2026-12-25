# CP3-M2：带尝试历史的 Astra 场景对齐

当前归属 **CP3-M2**。旧实验中的 CP2-M9 编号、schema 和缓存路径保留；[检查点映射](../../../docs/astra-checkpoints.md)说明新边界。

每次搜索先读取 M8 发布包选出的工作摩擦倍率。搜索期间倍率、机器人命令、控制器、质量、惯量和几何保持不变。Astra 根据已执行候选、接触点、实际闭合和实拍与仿真对照，提议罐子、碗和有限支撑的整体世界坐标平移。每个新候选都从 t=0 运行完整 20.475 秒。

```text
CP3-M1 工作摩擦 + CP2-M3 场景 + CP2-M1 命令/标定 + CP3-M1 真实标注
  → 验证并复用零偏移状态
  → 每候选诊断：接触 / 罐与 TCP 相对姿态 / 实际闭合
  → 全部历史、程序评分、零偏移/最佳/最近图片 → Astra 提议
  → 单轮/累计范围与重复检查 → 独立模型从头回放
  → 追加实际结果 → 下一轮（可回到任一已评估有效父候选）
  → 优先选完整通过任务的候选，再比拟合 → 锁定后复查保留集 → 三方对照页
```

`experiment.py` 冻结输入与预算；`executor.py` 只修改声明的初始平移和工作摩擦；`evaluator.py` 输出可计算的证据；`proposer.py` 接本地 Astra；`search.py` 负责预算、历史和选择；`review.py` 展示带彩色物体、透明碗和背景的对比。

```bash
MUJOCO_GL=egl /Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python \
  -m ar2s.astra63.grasp_alignment --output outputs/astra63_droid_checkpoint3/m2_task_first
```

默认读取历史 M8 样例。改变工作倍率时，直接传入对应的 M8 发布包。使用自己的基线和精细背景时还要指定同一实验的输入清单。以下命令会启动真实搜索，可能消耗模型调用和物理回放预算。

```bash
b=outputs/B
MUJOCO_GL=egl /Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python \
  -m ar2s.astra63.grasp_alignment --inputs "$b/inputs.json" \
  --m8 "$b/published" --output "$b/search"
```

M9 在写入 `experiment.json` 前核对 `working_friction.json`、辨识报告、候选文件和视频中的展示候选。仅接收 `provisional_working_candidate`。缺件、跨候选引用、来源或视频候选错配均会停止。仅传 `--m8` 时基线与精细背景仍须匹配历史样例。核对完整包和所有视频可使用 M8 的 `--validate`。

在 `experiment.json` 和 `alignment_report.json` 中查看 `working_friction`。例如历史样例为 `mu_0p75`，重建副本为 `mu_2p00`。两者的 `range_only` 均表示多个倍率表现接近，真实材料参数仍未知。[固定 c008 回放](../../../scripts/astra_replay_c008.py)继续要求历史 0.75 倍。[交接与复核](../../../docs/pipeline-refactoring/03-workflow.md#r4)

恢复时，程序从同一候选的 `fit_components` 核对拟合损失与两项对齐误差，并检查稳定搬运判断是否有对应的 `lift_intervals`。遇到冲突应保留原目录，核对实验版本和原评价。[查看评分错配如何改变下一轮](../../../docs/pipeline-refactoring/changes/R12.4-ranking-evidence.md)

### 只在整轮未成功时换倍率

开始新搜索时可在上述命令末尾加 `--friction-sweep 2`，允许最多两次额外物理回放。默认 0 次，续跑保持相同设置。主搜索仍按原预算在同一倍率下探索位移。

- 全部历史中只要有一个候选通过完整任务验收，就跳过补试。
- 否则取数值有效且通过实拍对齐的最佳非零位移。按 M8 拟合损失依次试近似等效的其他倍率，只改变垫片滑动摩擦。每次从头回放，首次通过即停，不再请求模型。没有合格位移或备选倍率就停止。
- 查看 `alignment_report.json` 的 `friction_sweep` 和页面的“摩擦补试”。每档证据在 `friction_sweep/<倍率候选 ID>/`。主搜索的选择、视频和保留集验证保持原归属。若补试成功，使用 `friction_sweep.source_candidate` 的位移和 `friction_sweep.selected_multiplier` 查找成功组合。[分支与证据](../../../docs/pipeline-refactoring/orchestration.md#friction-sweep)

### 续跑和结果解读

恢复时，历史中的每个候选都要有对应的评价或失败文件。抓取、释放和入碗判断缺失或冲突，或者停止原因与计数不符时，程序会停止。补试目录只复用本次报告已登记的尝试。

若 `search_history.json` 报[计数冲突](../../../docs/pipeline-refactoring/changes/R12.2-w4-contract.md#review-fix)，保留原目录，核对同次实验的记录和备份。`calls` 要与从 0 连续编号的尝试一一对应，`stale` 只统计最佳候选之后已结算的有效候选。`pending` 已占一次提案，仍在等待结算。

[最后一次获准的提案](../../../docs/pipeline-refactoring/changes/R12.2-w4-contract.md#review-2)可以恢复。程序核对获准前的预算与停止条件，确认 `pending` 的候选和提案与最后一次批准记录一致。保存的 `stop` 也要通过原有提案校验。

若模型已经回复，历史还没登记，第一个要看的是 `calls/NNN/`，其中 `NNN` 是 `calls` 当前值补足三位。程序会先[核对回复归属](../../../docs/pipeline-refactoring/changes/R12.2-w4-contract.md#review-5)，再比较回复与提案。若有 `response.json`，请一并保留本次的 `request_transport.json`。传输记录缺失、文件损坏或内容冲突时会停止，不扣预算或重发请求。

若报[提案或位移冲突](../../../docs/pipeline-refactoring/changes/R12.2-w4-contract.md#review-3)，按尝试中的 `call` 和 `candidate` 找到调用目录和候选目录。对照两处已有的 `proposal.json`、历史与评价或失败记录。提案是相对父候选的增量（毫米），评价记录的是绝对位置（米）。保留原件，先查明差异来源。

只缺页面时，沿用原命令和预算。程序核对选定场景、保留集结果、原报告和两路视频后恢复页面，保留原清单。首次交付前中断则使用 `run.json` 中的场景摘要和 `render.json` 中的候选与视频摘要。遇到缺件或错配，保留现场并核对原文件。[恢复反例与复验方法](../../../docs/pipeline-refactoring/changes/R10.5-friction-sweep.md#review-3)

历史兼容默认输出（新实验请显式传 `--output outputs/astra63_droid_checkpoint3/<run_id>`）：`samples/droid_one_rpl/cp2_m9_grasp_alignment/`。可用 `--output` 指定新实验目录。相同输入和源码下重复命令可继续已保存搜索；冻结源码或配置变化会拒绝续跑。已有 `selected_alignment.json` 时不继续搜索，也不重新向模型提供最终验证。

首版实现 Astra loop：最多 10 个配置（含复用零偏移）、12 次模型调用；每轴单步 ±10 mm、累计 ±50 mm；连续 3 个数值有效候选未改善“任务验收优先、再比较拟合”的排序时停止。失败执行保留并占名额；越界/重复提议消耗模型调用。surface sweep 和额外自由机位请求尚未实现，本实验额外机位预算为零。

V2 先要求完整稳定搬运与释放入碗的任务门槛，通过后才按图像误差排序；未通过者只能作为搜索诊断候选。拟合沿用 CP3-M1 罐顶/底图像点 Huber 损失；预接触罐和全拟合时刻碗口中位投影误差均须 ≤20 px。任务证据单独报告：完整网格底部离桌、双侧持续受力、相对夹持稳定性，以及末段在假设碗内、静止、有碗支撑且已释放。成功不能取代真实对齐评分。

夹爪实际 driver 角度来自 qpos；两对 pad 分别报告沿中心连线的有向包围盒表面间隙。这是局部几何诊断，不是经标定的真实开口。真实归一化观测和指令值另列。接触速度沿用保存 qvel 的接触点 Jacobian 方法，不从渲染后的零速度推测。

输出保留原始模型请求摘要/响应、每轮完整记忆、偏移、评价和失败；NPZ/MJB、密集接触/曲线、图片和视频属于缓存。`cache/scene.mjb` 可直接由同版 MuJoCo 加载，保存精确编译后的物理场景；彩色外观和背景由审阅模型附加，不参与物理。跨平台重建使用冻结 M3 + `override.json` + `initial_state.json`。全部缓存的自动删除后恢复尚未实现；不要把普通续跑命令当成完整恢复验证。

真实标注和保留时刻复用 CP3-M1，已在先前工作中看过，因此这里只是同 episode 复查。历史驱动是否优于固定 sweep 或只看最近一次的 loop，尚无等预算对照结论。

原 sweep 的“网格表面候选抓取点”用于计算 `TCP锚点 − 候选点世界位置`，执行时仍平移场景并回放原命令。本次 Astra 替换的是偏移提议方式；没有固定物体后重新规划机器人抓取轨迹。详见 [设计中的区别说明](../../../notes/2026-12-16-astra63-droid-checkpoint3/checkpoint3-m2-grasp-alignment-plan.md)。

当前样例已在用户复查后将默认结果从 c009 更正为 c008。最终验收/选择/发布入口为 `python -m ar2s.astra63.grasp_alignment_review`；原冻结搜索与源码保存在样例的 `selection_v1/`，不能用新版源码覆盖续跑原试验。发布通过复用视频完成，不重跑物理；旧示例链接重定向到正式结果，并提供 16 秒开始的入碗慢放。未来新搜索的 Astra 提示、最好候选和停止判断共同使用 V2 排序。
