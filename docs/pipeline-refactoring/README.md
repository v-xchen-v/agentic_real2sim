# Astra Pipeline · 新实验与固定 c008 回放

**要从 CP1 场景包重新实验，请打开 [R13 运行指南](./03-workflow.md#r13)。** `rebuild` 从基线开始，`reuse` 从已有 CP2 和运动观测开始。两个入口都能扫描、发布和搜索。下方固定 c008 的历史验收流程只重放已选结果。

<details>
<summary>只想复现时展开这里。先保存首次结果，再读后面的分析。</summary>

## 独立复现入口

从这个项目根目录用 Bash 执行。任务是用已选位移重放一次抓取，交付报告、两个机位的视频和索引页。不调用模型，不重做搜索。

- 程序版本 `079bc54`。需要本机 [CP2 仿真环境](../../scripts/astra_sample.md)、EGL、FFmpeg 和 ffprobe。实测 Python 3.10.18、MuJoCo 3.5.0、NumPy 1.26.4、OpenCV 4.12.0。换机器时用 `CP2_PYTHON` 指定等效解释器的绝对路径。
- 随本说明提供 [verify_c008.py](./verify_c008.py)。另取同一版本的 `c008-inputs.tar`。本机位置和校验值见命令，异机需由样例维护者提供同一文件并设置 `C008_INPUTS` 绝对路径。包和本说明均未包含在上述代码提交里。
- 若缺少材料、校验失败或需临时补命令，记录首个缺口后停止。预计需约 4 GB 临时空间，运行数分钟。

```bash
(
  set -eu
  root=$PWD
  py=${CP2_PYTHON:-/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python}
  pack=${C008_INPUTS:-"$root/outputs/pipeline-refactoring/fresh-20261218T075807Z/c008-inputs.tar"}
  check="$root/docs/pipeline-refactoring/verify_c008.py"
  test -x "$py" && test -f "$check" || { echo "缺少解释器或检查脚本" >&2; exit 1; }
  printf '%s  %s\n' 9750fc7ec43c1d78c1482e144be8ae18c2e32eebcdbb7d34f895b54d22975d6d "$pack" | sha256sum -c -
  mkdir -p "$root/outputs"
  run=$(mktemp -d "$root/outputs/c008-XXXXXXXX")
  work=$(mktemp -d)
  printf '记录目录 %s\n临时工作区 %s\n' "$run" "$work"
  git clone -q --local --no-checkout "$root" "$work/code"
  cd "$work/code"
  git checkout -q --detach 079bc542f59bd1cfbdd26ccf564a4c40cfeced2c
  tar --keep-old-files -xf "$pack"
  mkdir "$work/home"
  export HOME="$work/home" PATH="$(dirname "$py"):/usr/local/bin:/usr/bin:/bin"
  env -i HOME="$HOME" PATH="$PATH" MUJOCO_GL=egl PYTHONNOUSERSITE=1 \
    "$py" scripts/astra_sample.py c008 "$run/result" > "$run/replay.log" 2>&1 || {
      tail -n 20 "$run/replay.log" >&2
      exit 1
    }
  "$py" -I "$check" "$run/result" > "$run/check.json"
  cat "$run/check.json"
)
```

两个命令均成功才报告技术交付通过。打开记录目录下的 `result/index.html`，确认两路视频可以播放。若需评价视觉质量，分别记录机位、时刻和观察。独立验收请另存首次结果、退出码和任何额外操作。临时工作区仅供本次执行，核对后可清理。

</details>

## 本轮进展

**2026-12-28 · [R15 单条样例回归](./changes/R15-droid-case.md)**　修改代码后用 `python scripts/astra_case.py` 生成[逐阶段审阅页](../../samples/droid_one_rpl/regression/README.md)。快速检查 21 项，另跑物理时可复查固定 c008，共 22 项。两个入口都不请求模型。

**2026-12-28 · [R14 机器人与相机对齐](./changes/R14-robot-alignment.md)**　[可在 M4 之后暂停](./03-workflow.md#robot-alignment)。同一条录制的双机位 16 组实测，整体 IoU 均值 0.736，夹爪 IoU 均值 0.603。参考来自背景粗标注，独立精度未验收。新实验保留在 `outputs/robot-checkpoint-Udq211JB/cp2/robot_alignment/index.html`。

**2026-12-25 · [R13.1 新 Session 首轮在线验收通过](./changes/R13.1-mask-repair-budget.md#online)**　用 [`--mask-repair-budget 3`](./03-workflow.md#mask-repair-budget) 启动。程序自行修正 2 帧，从 CP1 到 M9 一次完成，耗时 46 分 40 秒。选中本轮 c009，仿真任务与技术交付通过，人工视觉质量未签收。打开本机 `outputs/r13.1-independent-2YdT1tch/search/index.html` 查看交付。[Review 提示词](#r13-1-next)

**2026-12-25 · [R13 新 Session 在线验收](./changes/R13-pipeline.md#online)**　首轮独立重建因一帧内孔越界停止。副本中人工授权并单独修正一次后，统一入口续跑到 M9，仿真任务和技术交付通过。原始记录保留，人工视觉质量未复核。

**2026-12-25 · 六项 Workflow 已完成离线核对。** [合并复验](./changes/R12.3-priorities.md)通过 347 项测试和 9 项流程检查。想直接审阅代码，打开 [M9 评分](./changes/R12.4-ranking-evidence.md)和 [M8 旧请求](./changes/R10.2-motion-observation-recovery.md#request-check)的修复对照。

| 关键问题 | 当前结论 |
| --- | --- |
| [W1 换目录](./changes/R12.2-w1-inputs.md)和 [W2 建场景](./changes/R12.2-w2-scene.md) | 显式指定共享资产后可隔离原样例。测量未知的尺寸保留假设标记 |
| [W3 基线](./changes/R12.2-w3-baseline.md)和 [W4 搜索](./workflow-discovery.md#w4-contract) | 基线跑完也可能抓取失败。人选定实验后，程序管理受限提案、预算与恢复 |
| [W5 验收](./changes/R12.2-w5-selection.md)和 [W6 交付](./changes/R12.2-w6-delivery.md) | 先看稳定搬运和释放入碗，再比拟合。固定 c008 与新搜索各自交付 |

<details>
<summary>展开查看历次结果、独立验收与原始失败记录</summary>

**[R12.2 W4 · 受限搜索](./workflow-discovery.md#w4-contract)**　[第五轮技术复核通过](./changes/R12.2-w4-contract.md#recheck-5)。M9 会核对回复归属，错配不扣预算。人工未签收。

**[R12.1 · 抓取失败后，谁决定下一步？](./workflow-discovery.md#w4)**　[用户选定平移实验](./changes/R12.1-w4-decision-trace.md#session)，[M9 复用有效的 M8 发布包](./workflow-discovery.md#handoff)。先看[第 3 次提案如何回到 c001](./changes/R12.1-w4-decision-trace.md#rounds)，再看[旧规则为何选中任务失败的 c009](./changes/R12.1-w4-decision-trace.md#revision)。[八个反例](./changes/R12.1-w4-decision-trace.md#review-fix)已复核。

**[R10.5 · 重建副本已完成 M9 搜索与技术交付](./changes/R10.5-friction-sweep.md#run)**　2 倍下 9 次新回放有 8 次通过仿真验收，选中 c009，整体平移 `[-7.5, 0, 0] mm`。[条件补试](./orchestration.md#friction-sweep)跳过，额外回放 0 次。换档效果未实测，人工未复核。打开本机 `outputs/r10.2-recovery-FjMQtPcT/search/index.html` 查看双机位对照。

[第三轮恢复修复](./changes/R10.5-friction-sweep.md#review-3)已通过离线复验。换入 c007 的验证结果或删除 c009 的场景都会阻止恢复页面。放回原件后页面与原交付一致，清单仍为 273 项。任务判断冲突或停止条件未达到时，程序不会追加补试。

**[R10.4 · M9 从 M8 读取工作摩擦](./changes/R10.4-working-friction.md)。** 0.75 和 2 倍交接均通过离线验证。模型只提议位移，主搜索期间固定倍率。历史固定 c008 继续使用 0.75 倍。[续跑时核对已结算候选](./changes/R10.5-friction-sweep.md#review)也适用于关闭补试的实验。

**[R10.3 · 五档摩擦扫描通过](./changes/R10.3-friction-scan.md)。** 5 次回放全部完成，零新增模型请求。本次按拟合损失选出 2 倍，原 M9 入口只接受 0.75 倍。[对照实验](./changes/R10.3-friction-scan.md#comparison)表明，只改变观测的不确定度就足以交换两档的名次。两次结论均为 `range_only`。

**[R10.2 · M8 运动观测已离线恢复](./changes/R10.2-motion-observation-recovery.md)。** 两机位 8 批共 32 条，4 个不可见的罐底点均不计分。恢复过程保留原回复，零新增请求和回放。[旧版占位值补修](./changes/R10.2-motion-observation-recovery.md#request-check)已拦截请求错配。

**[R10.1 · 精细标注恢复](./changes/R10.1-fine-mask-recovery.md)技术检查通过，已提交 `ac56a1c`。** 在重建副本中复用 13 帧，另 3 帧各请求一次，只移除越界内孔。两轮补修已拦截[跨帧回复、混合几何错误](./changes/R10.1-fine-mask-recovery.md#review-fix)及[同帧不同批次的补丁](./changes/R10.1-fine-mask-recovery.md#review-prior)。16 帧重新校验通过，补修未增加请求。[三帧视觉抽查](./changes/R10.1-fine-mask-recovery.md#review)可选。

**[R10 · `rebuild` 首次独立运行受阻](./changes/R10-independent-handoff.md#rebuild-first)。** CP2 八步完成。16 份精细标注回复中，3 帧的内孔顶点落在外轮廓之外。精细标注退出 1，完整回放 1 次，未启动运动观测或 CP3。技术交付未完成，CP3 任务未评估，人工未复核。

**[R10 · `reuse` 首次独立运行与技术交付通过](./changes/R10-independent-handoff.md#reuse-first)，仿真任务成功，人工未复核。** 复用同版 CP2 和冻结运动观测，重新扫描、发布与搜索，自动选中 `c007`。新增固定请求 0 次、提案 9 次、完整回放 14 次。[Review 发现的两处链接问题已修复并离线复验](./changes/R10-independent-handoff.md#page-links)。[独立复现入口](./R10-entry.md)

**查看 c007**　在本机打开 `outputs/r10-reuse-cTBy3o0e/search/index.html`。两路视频从左到右依次是实拍、零位移和 **c007**。从 16 秒看释放和入碗，实拍只对照到展示帧 606。[复核时刻与证据](./changes/R10-independent-handoff.md#c007)

**[R9 · 双机位交接](./changes/R09-visual-review.md#observations)已核对版本，人工未复核。** 在本机打开 `outputs/pipeline-refactoring/R09-c008-zBXzboMz.html`。点 **16 s 入碗** 慢放，暂停后可逐帧对照。两路实拍均止于第 606 展示帧。[如何重新生成](./changes/R09-visual-review.md#checks)

**[R8 · 停止后续跑修复](./changes/R08-search-budget.md#resume)已离线通过，待人工复核。** 搜索已经保存 `astra_stop` 时，即使还没写出选择结果，重启也不会再提案。零增量和 +0.5 mm 停止均保持原预算。[正常停止与越界拒绝对照](./changes/R08-search-budget.md#comparison)。

**[R7 · 固定 LLM 调用](./changes/R07-fixed-llm-calls.md)已离线核对，待人工复核。** 核对 44 份历史请求和回复，未发新请求。先看[调用清单](./fixed-llm-calls.md#inventory)，再跟一帧看[为什么 HTTP 200 仍被拒绝](./fixed-llm-calls.md#repair)。

**[R6.3 · 双目录隔离复验](./changes/R06.3-input-isolation.md#recheck)已离线通过。** 按用户要求跳过本次 Review，未作人工签收。移走历史样例 A 前后，新实验 B 在 8 项检查中读取的路径和次数一致。20 组对照全部符合预期。M9 遇到外部历史或断链会停下，保留候选状态。

</details>

- **想运行**　用[统一入口](./03-workflow.md#r13)预览或启动新实验。单独排查某个模块时看[清单与分步命令](./03-workflow.md#r6-2)。
- **想追溯输入**　[首次失败](./changes/R06.3-input-isolation.md#resume) · [R6.2 续跑修复](./changes/R06.2-pipeline-inputs.md#resume-fix) · [复验命令](./changes/R06.3-input-isolation.md#checks)。旧版实验保留原目录，使用新代码时另开搜索目录。
- **想复核**　[M9 恢复评分](#r12-4-next)、[M8 旧版兼容](#r10-2-next)和[摩擦补试](#r10-5-next)都有离线对照。视觉意见可另记在 [c007](./changes/R10-independent-handoff.md#c007) 和 [c008](./changes/R09-visual-review.md#observations)。
- **下一步**　[已处理的缺口与暂缓项](./changes/R12.3-priorities.md)。若要验证迁移，选择另一条有独立成功标准的录制，从 W1 检查输入，分开记录适配和任务结果。

此前的 [R1 补证](./changes/R01-search-recovery-baseline.md)与 [R2 修复](./changes/R02-search-recovery-fix.md)解决了搜索恢复漏计，另有 [R2.1 候选错配](./changes/R02.1-candidate-identity.md)和 [R2.2 记录损坏](./changes/R02.2-recovery-errors.md)的处理。[复核修复前后](./02-baseline.md#compare-recovery)。

[整体计划与优先级](./decisions.md#backlog) · [七项判断](./decisions.md#questions) · [目标流程](./decisions.md#target) · [按阶段核对来源](./decisions.md#plan) · [固定回放独立验收](#fixed-verification)

<a name="work-item"></a>

### 按编号执行与 Review

以下用 R1、R2 举例。可发 **`Review R10`** 只读核对首次记录、交付与修复。另行安排独立验收时请只发[对应指令](#r10-session)。包括 `git commit R1` 在内，下面四条都是发给 Codex 的消息，请勿直接粘贴到终端。

| 指令 | 在这个项目中会做什么 |
| --- | --- |
| `执行 R1` | 对照正常完成和两个中断时点。只补测试和证据，更新 [R1 变更记录](./changes/R01-search-recovery-baseline.md)与[计划](./decisions.md#r1)，保持业务逻辑不变。 |
| `Review R1` | 只读核对三组测试、实际差异与验收条件。重点检查已保存的 `calls` 和实际进入 `propose` 的次数是否分开记录。 |
| `git commit R1` | 只在本地提交 R1 的测试与文档，返回提交哈希和文件范围。保留其他工作区改动，不推送。 |
| `执行 R2` | 先看 R1 是否确认了恢复差异和复现条件。证据充分才按 [R2](./decisions.md#r2) 修复，否则说明缺口。 |

需要调整时可说“按 Review 意见调整 R1，复验并追加到原记录”。要查其他编号，从[计划表](./decisions.md#backlog)的“状态与证据”打开对应记录。固定回放的独立验收按[专用入口](#fixed-verification)另做。

1. **动手前**　核对基线版本、依赖、允许差异和验收条件。每增加一个机制，都要能说明它解决了什么实际问题，以及去掉它会有什么具体后果。按编号查找 `changes/` 中的记录，首次才新建，文件名如 `R01-search-recovery-baseline.md`。每项一份，复验保留首次结果。
2. **验证后**　用同一输入写 Before / After。补证写原来已知和本次新证据，修复写程序行为的实际差异。链接改动的函数、测试、复现命令和阶段证据，列出限制、回退条件、对后续项的影响和一个审阅问题。
3. **交给人审阅**　记录回链计划的固定编号，计划行链接记录。分开写验收与人工 Review 状态。更新本页进展，给出下一项提示词后停下。若受阻，保留首个缺口。收到人工意见后再记决定和复验结果。

提交时将本项代码、测试和记录放在一起。用 `git log --oneline --fixed-strings --grep='(R1)'` 查该编号的提交，用记录文件的 Git 历史查对应版本。

<a name="r13-1-next"></a>

### R13.1 · 预算内自动修正

```text
Review R13.1。核对 R13 首轮失败与恢复记录。检查预算不足或存在其他错误时是否零修正，修正途中中断后能否避免重复调用，以及只有全批通过时才进入 fine。区分离线回放和在线验收。
```

<a name="r12-4-next"></a>

### R12.4 · M9 评分复核

> Review R12.4。比较[首次反例](./changes/R12.2-w5-selection.md#gap)与[修复后的结果](./changes/R12.4-ranking-evidence.md)。核对评分和区间冲突能否改变排名或消耗补试次数，重排历史候选并检查旧入口的交付。只读，不调用模型或重跑物理。

<a name="r12-2-w4-next"></a>

### R12.2 W4 · 抓取失败后的诊断与受限调整

> Review R12.2 W4。核对[当前合同](./changes/R12.2-w4-contract.md#contract)和代码，检查主搜索与补试各自何时停止。按[复核命令](./changes/R12.2-w4-contract.md#checks)重验[计数](./changes/R12.2-w4-contract.md#review-fix)和[预算边界](./changes/R12.2-w4-contract.md#review-2)。确认第 12 次合法提案只结算一次，第 13 次被拦截。按[第五轮对照](./changes/R12.2-w4-contract.md#review-5)核对同大小错配、外来失败回复和缺失传输记录是否在扣预算、写提案或执行前停止。检查无摘要的旧样例是否仍能恢复。区分复用回复和新请求。只读，不启动模型或物理回放。

<a name="r12-1-next"></a>

### R12.1 · W4 历史决策链

> Review R12.1。核对[流程图](./workflow-discovery.md#handoff)是否区分人工选择实验方向和 M9 依赖 M8 发布包。按[复核命令](./changes/R12.1-w4-decision-trace.md#checks)检查交接、九轮提案、两版选取和[误通过反例](./changes/R12.1-w4-decision-trace.md#review-fix)。只读，不调用模型或重跑物理。

<a name="r10-5-next"></a>

### R10.5 · 摩擦补试

> Review R10.5。按[第三轮修复](./changes/R10.5-friction-sweep.md#review-3)核对 c009 缺页恢复、验证文件错配和场景丢失。确认互相矛盾的任务判断、尚未达到的停止条件都不能触发补试。区分[原版实跑](./changes/R10.5-friction-sweep.md#run)与新版离线复验。只读，不启动搜索或回放。

<a name="r10-4-next"></a>

### R10.4 · 工作倍率交接

[变更和离线测试](./changes/R10.4-working-friction.md#checks) · [交接与使用方式](./03-workflow.md#r4)。重建副本使用 `outputs/r10.2-recovery-FjMQtPcT/` 下的 `inputs.json` 和 `published/`。

```text
Review R10.4。只读核对 0.75、2 倍发布包，查 M9 的零位移状态、垫片参数、提案、报告和视频标签是否同源。
核对错配与续跑拒绝、固定 c008 仍只接受 0.75 倍。区分离线 stop 替身与真实模型回复。
不发模型请求，不重跑物理，不启动真实搜索。
```

<a name="r10-3-next"></a>

### R10.3 · 五档摩擦扫描

[扫描记录与复核命令](./changes/R10.3-friction-scan.md#checks)使用 `outputs/r10.2-recovery-FjMQtPcT/scan/`。核对时直接使用保存的状态即可。

```text
Review R10.3。只读复核五档扫描与输入来源。检查 1 倍能否复现 M5、不可见点是否排除、
拟合和保留数据有没有混用，以及工作候选能否由报告推导。分开说明倍率选择、材料辨识和抓取结果。
核对 R10.2 的历史副本与后续兼容规则。不发请求，不重跑物理，不发布、不搜索。
```

<a name="r10-2-next"></a>

### R10.2 · M8 运动观测

[已核对的恢复副本](./changes/R10.2-motion-observation-recovery.md#review)为 `outputs/r10.2-recovery-FjMQtPcT/`。[请求错配补修](./changes/R10.2-motion-observation-recovery.md#request-check)仅在使用旧版 `-1` 时需要该批原图。

```text
Review R10.2。只读核对 8 批 32 条观测、原回复和输入来源，确认旧版缺失占位值仅用于不可见点。
复核重复收尾零写入、4 个不可见罐底点不计分、新请求拒绝负数。核对换入旧请求与同长度提示词时能否拒绝补写和扫描。
不新增模型请求，不启动扫描、搜索或物理回放。
```

<a name="r10-1-next"></a>

### R10.1 · 精细标注恢复

```text
Review R10.1。只读核对两轮补修，确认跨帧错配、同帧不同批次的修正、两种排列的混合错误都在续跑写入和请求前停止。
核对三帧的原回复、错误位置、补丁和合成结果，检查合法孔和外轮廓是否保留。
核对精细包来源、重复运行零请求及修正失败转人工的证据。视觉抽查可选，未抽查时保留未确认状态。
保留首次 rebuild 结果，不发新请求，不启动运动观测或 CP3。
```

<a name="r10-session"></a>

### R10 · 新 Session 的接续指令

[`reuse` 首次结果](./changes/R10-independent-handoff.md#reuse-first)和 [`rebuild` 首次失败](./changes/R10-independent-handoff.md#rebuild-first)均已保存。下列指令供另行授权的独立运行使用。另开 Session，工作目录选本仓库，确认当次请求与物理回放预算后只发一段。上方固定回放的独立入口另有用途。

<details>
<summary>复用已有 CP2，重跑 CP3 · 最多 12 次模型请求</summary>

```text
执行 R10 独立验收，R10_MODE=reuse。只读 docs/pipeline-refactoring/R10-entry.md 及其指定输入。
按入口核对 CP1、复用同版 CP2 和冻结运动观测，重新扫描、发布与搜索。允许本次新增固定请求 0 次、
搜索提案最多 12 次，新增完整物理回放最多 14 次。首次失败不换方式，不追加调用，不补步骤。
先保存 first.md 再看计划及历史，分别报告独立运行、交付、任务和人工状态。停在 R10。
```

</details>

<details>
<summary>从 CP1 场景包重建 CP2，再运行 CP3 · 最多 36 次模型请求</summary>

```text
执行 R10 独立验收，R10_MODE=rebuild。只读 docs/pipeline-refactoring/R10-entry.md 及其指定输入。
复用 CP1 场景包和粗标注，重建 CP2，重新执行 CP3。允许本次精细标注最多 16 次、运动观测最多 8 次、
搜索提案最多 12 次，新增完整物理回放最多 15 次。首次失败不换方式，不追加调用，不补步骤。
先保存 first.md 再看计划及历史，分别报告独立运行、交付、任务和人工状态。停在 R10。
```

</details>

<details>
<summary>修复后 · 复验 R6.3</summary>

```text
只做 R6.3，按 docs/pipeline-refactoring/README.md 的“按编号执行与 Review”推进。
先读 03-workflow.md 的 R6.2 操作说明，按声明准备临时 A、B 和单独共享目录。
按 decisions.md 的 R6 总条件与 changes/R06.1-input-selection.md 的验收设计做独立对照。
追踪实际读取，先保留首次结果，再查 R6.2 实现与测试。撤走未共享 A，B 的各阶段应仍可到达相同边界。
用内容一致但路径错配的引用、缺机位、缺失或重复批次、错背景和裁剪来源做反例。
复跑 check_input_isolation.py，核对本地历史、跨目录历史和断链三组续跑，保留首次失败记录。
用替身统计模型、渲染、仿真与 c000 调用，确认在对应动作前停止。核对 R4、R5、固定 c008 拒绝其他候选。
不修改历史样例，不发真实请求，不做完整仿真。记录证据与未验证项，更新 R6 和 R10 的依赖状态。
如发现缺口，记录最小反例并交回修复。停在 R6.3，不代替人工签收或启动 R10。
```

</details>

### 固定 c008 的交接进度

只检出代码会在校验历史包时停止。给出匹配的样例包后，原程序能自动跑完仿真和视频交付。**新 Session 独立验收仍待完成**，可与 R1 分开安排。只把[验收提示词](#fixed-verification)和必要输入交给独立验收者。

[固定路径与入口](./01-as-is.md) · [运行对照](./02-baseline.md) · [交接材料与同机验证](./03-workflow.md) · [原决策](./decisions.md#fixed) · 本机页面 `outputs/c008-zBXzboMz/result/index.html`

## 六类记录怎么读？

要从探索中发现下一项可复用能力，先读 [R12发现清单](./workflow-discovery.md)；以下六类记录提供已有证据与分工说明。

**想读懂一次决定**，沿着“提出 c008 → 判断是否成功 → 看视频后修订标准”读。**想自己动手**，从下表任选一个问题，运行对应检查。

| 问题 | 记录 | 证据来源 |
| --- | --- | --- |
| 罐子最后在碗里，为什么还会失败？ | [Workflow · 筛选候选与交付](./workflows.md) | 既有评价、离线重排、实跑 |
| 恢复时怎样避免多进入一次提案函数？ | [Orchestration · 持久化、预算和恢复](./orchestration.md#patience) | R1 受控中断对照，R2 已修复 |
| 模型调用 8 次，为什么仍是固定流程？ | [固定 LLM · 场景、尺寸、建模与标注](./fixed-llm-calls.md) | [44 份调用核对与错误复验](./changes/R07-fixed-llm-calls.md#checks) |
| 能修改什么，什么时候该放弃？ | [半 Agentic · 修碗和调整位移](./half-agentic.md) | 历史反馈、边界实验 |
| 能自己选机位、看新图再决定吗？ | [Agentic · 自主取景](./agentic.md) | 原 AR2S 的另一条路径，工具替身实验 |
| 用户看到了评分漏掉的什么现象？ | [Human · 改判与复核方法](./human.md) | 历史用户复核、[R9 双机位记录](./changes/R09-visual-review.md) |

**范围**　固定 c008 回放不请求模型。[R10 的 `reuse` 运行](./changes/R10-independent-handoff.md#reuse-first)单独验证了接手已有 CP2 后的全新搜索与交付。CP3-M1 工作摩擦与 CP3-M2 抓取对齐仍使用历史目录名 `cp2_m8`、`cp2_m9`。

<a name="checks"></a>

<details>
<summary>动手复核 · 9 个离线检查</summary>

在项目根目录使用 CP2 仿真环境，Python 3.10。使用随代码提交的样例和本目录 [check_extraction.py](./check_extraction.py)，无需额外回放包。只在临时目录写模拟状态。

```bash
# 激活 CP2 环境后运行全部检查
MUJOCO_GL=egl python -B docs/pipeline-refactoring/check_extraction.py

# 单独检查中断恢复，把方法名换成下方任意一项即可
MUJOCO_GL=egl python -B docs/pipeline-refactoring/check_extraction.py Extraction.test_interrupted_patience
```

- 场景与几何用 `test_scene`、`test_dimensions`、`test_edit`。
- 提案与编排用 `test_proposal`、`test_rejection`、`test_recovery`、`test_interrupted_patience`。
- 选取和工具边界用 `test_selection`、`test_views`。

R2 更新了 `test_interrupted_patience`，现在要求正常执行与中断恢复的完整历史一致。其他检查仍按原条件验证。[R1 与 R2 的完整对照和测试命令](./changes/R02-search-recovery-fix.md)。模型请求、物理计算、LangGraph 调度与实际渲染不在这些检查内。

</details>

<a name="fixed-verification"></a>

<details>
<summary>固定 c008 独立验收 · 新 Session 只发这一段</summary>

```text
只做 Phase 5。请在本项目只截取 docs/pipeline-refactoring/README.md 的“独立复现入口”
到折叠块结束，按其中说明交付固定 c008 回放。首次运行前不要读原对话、分析或旧结果。
需要临时补材料、变更命令或运行失败就停。把实际输入、命令、退出码、产物和首次介入
写入同目录 05-verification.md。保存后再看完整索引、基线和交接记录。
分别判断独立运行、可复用范围、程序与人的分工。标出未做的检查，更新索引。不改业务代码。
```

</details>

<details>
<summary>固定 c008 的阶段记录 · 2026-12-18 · 079bc54</summary>

| 阶段 | 状态 |
| --- | --- |
| 0 | 跳过。未依赖原开发对话，从提交的代码和样例重新取证。 |
| 1 | [还原固定路径](./01-as-is.md)，[六类记录](./workflows.md)补充上游决定和跨路径对照。 |
| 2 | [完成实跑与缺件对照](./02-baseline.md)。 |
| 规划 | [保留现有回放，补齐材料交接](./decisions.md#fixed)。 |
| 3 | [交接与验证](./03-workflow.md)。 |
| 4 | 跳过。当前问题没有要求改变选取策略。 |
| 5 | 待新 Session 验收。 |

</details>
