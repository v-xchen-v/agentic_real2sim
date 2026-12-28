# Orchestration · 谁接手下一步，失败后从哪里继续？

**运行整条实验**　[R13 使用方法](./03-workflow.md#r13) · [实现](../../scripts/astra_pipeline.py) · [验证](./changes/R13-pipeline.md)。人选择输入、重建或复用、停止点和补试预算。Python 依次启动下表中的 CP2 与探索步骤，沿用原模块的校验。固定 c008 保持独立入口。

`pipeline.json` 记录实验配置、预算上限、阶段进度和交付摘要。每个步骤正常退出并生成交接文件后才推进。收到中断时，程序从第一个未完成步骤接手。提案和候选的结算仍归 M9 的 `search_history.json` 管理。

**[R13.1 精细标注修正](./03-workflow.md#mask-repair-budget)**　入口只向 `masks` 传递帧数上限。这个模块能区分几何错误、核对原回复，并从 `repair_history/` 看出哪些帧已用过机会。编排器只在它成功退出后启动 `fine`。直接重试整个失败命令会把网络错误和数据错配也纳入付费重试。

**先分清三种入口。** 重建基线、探索候选和交付已选结果的状态不同。把它们混用，最容易重复花费算力，或者让旧产物参与新判断。初始核对版本 `079bc54`，搜索恢复已按 [R2](./changes/R02-search-recovery-fix.md) 更新。

| 任务 | 谁依次调用，传什么 | 失败或中断时 |
| --- | --- | --- |
| 重建 CP2 基线 | [R5 核对场景和末步输入](./03-workflow.md#r5)后，[`astra_sample.cp2`](../../scripts/astra_sample.py#L19-L36) 串起 9 个模块。输入 → 碰撞资产 → 场景 → 预检 → [机器人投影对齐](./03-workflow.md#robot-alignment) → 动态回放 → 对照 → 彩色外观 → 粗背景。末步按同一组选源传粗标注、补充标注和标定。 | 入口发现缺件时不建输出目录。M4 预检或对齐证据检查失败时停止，保留已生成的诊断。精细 mask 绑定原粗背景，没有自动接到新基线。[R3 调度与摘要对照](./02-baseline.md#r3) |
| 探索位移 | [`search.run`](../../ar2s/astra63/grasp_alignment/search.py#L93-L122) 先冻结配置和来源，再按 `search_history.json` 处理待完成候选和预算。 | [实验版本匹配](../../ar2s/astra63/grasp_alignment/experiment.py#L101-L146)才能续跑。先检查 `pending` 和候选目录，不能仅凭最后一个目录名判断是否完成。 |
| 固定回放 | [`main`](../../scripts/astra_sample.py#L65-L94) 启动一次 [`alignment`](../../scripts/astra_replay_c008.py#L28-L70)，复用 c000、重算 c008，最后渲染和返回。 | 无搜索、续跑或隐式重试。保留失败记录，核实输入后换新输出目录。[实际结果](./02-baseline.md) |

**先核对来源，再冻结。** [R3](./changes/R03-input-sources.md) 复现了新目录读取旧缓存。[R4](./03-workflow.md#r4) 由 M8 在扫描和发布时各写一份交接。M9 读取所选发布目录的文件，核对同版报告和五份候选引用，再写入 `experiment.json`。若清单版本不符，请回到对应发布目录核查，保留原包。

**什么时候需要 `--inputs`？** 单独传 B 的 `--m8` 只切换发布目录，评分仍会读历史样例 A 的碗方案。[旧行为实测](./02-baseline.md#r6-1)。新入口自动传递同一份清单。按 [R6.2 分步运行](./03-workflow.md#r6-2)时需手动传入。程序负责三处交接。

1. CP2 检查和九步调度共用路径。精细背景仍单独构建，先核对粗包与所选回放，再取对应视频。精细标注在首次请求前保存来源，续跑先检查全部旧回复，再请求缺失帧。
2. M8 [收尾](./changes/R06.2-pipeline-inputs.md#review-2)只补已完成调用的缺失记录，不发请求。扫描前核对 M3 和 CP1 的机位标定，按采样规则从批次还原观测。发布先核对来源再读包，避免验证时已经打开了未选的 A。
3. M9 在恢复或执行 c000 前检查发布包。评分从所选场景取碗，展示从同一精细背景取外观，用 M8 视频的时间轴。只有空目录可以初始化。非空目录缺 `experiment.json` 时[停在读取历史之前](./changes/R06.2-pipeline-inputs.md#review)。

## 1. 搜索时，什么需要持久化？

```text
读历史 → 校验提案 ── 拒绝 → 记 attempts、扣一次调用 → 再判断预算
              ├── 合法停止 → 扣一次调用、记停止原因 → 从已有候选中选择
              └── 接受 → 先存 pending → 结算候选，更新 stale，清 pending → 保存
重启读到 pending ────────────────────────↑
重启读到 astra_stop → 跳过提案 → 补写或沿用选择结果
```

- **还原模型当时所见**　读 `calls/007/memory.json`、`images.json` 和 `proposal.json`。[前后状态](./half-agentic.md#proposal)解释为什么不能用最新历史重验旧动作。
- **决定下一步**　恢复时[先核对 `search_history.json` 的计数](./changes/R12.2-w4-contract.md#review-fix)。`calls` 对应全部尝试，`stale` 仅根据已结算候选计算。`pending` 已占一次尝试，暂不参与排名。冲突时保留现场。已有 `selected_alignment.json` 也要先通过检查。
- **分开算两种预算**　最多 12 次提案调用、10 个配置（含零偏移）。被拒只扣调用机会。已进入执行但失败的候选也写入历史，会占配置名额。有效候选连续 3 次未改善即可停止。当前实现按任务优先排序判断改善，[历史实现](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/selection_v1/source_code/search.py)按旧标准判断。

<a name="friction-sweep"></a>

### 当前倍率能完成任务吗？只有整轮未成功才试其他倍率

**[R10.5 · 可选补试](./changes/R10.5-friction-sweep.md)**　启动时给出 `--friction-sweep N`，上限为 N 次额外回放，默认 0 次。M8 给出工作倍率和拟合表现接近的备选倍率。M9 先固定工作倍率，让 Astra 根据反馈提议位移。Python 在整轮结束后决定是否需要补做摩擦 sweep。

```mermaid
flowchart TD
    A["M8 工作倍率 → M9 位移搜索"] --> B{"搜索正常结束且证据一致？"}
    B -->|否| X["保留现场，检查来源或恢复搜索"]
    B -->|是| C{"整轮有候选通过任务验收？"}
    C -->|有| D["沿用 M9 选定结果，额外回放 0 次"]
    C -->|无| E{"有合格非零位移、未试备选倍率和回放预算？"}
    E -->|无| F["保留诊断结果与停止原因"]
    E -->|有| G["固定同一位移，只换倍率，完整回放一次"]
    G -->|运行异常或证据错配| X
    G -->|通过任务验收| H["记录成功的倍率与位移，停止"]
    G -->|任务未通过| E
```

**为什么看整轮？** [R10 的 reuse](./changes/R10-independent-handoff.md#c007) 用 0.75 倍，最后的 c009 未成功，停止原因为 `budget_exhausted`。重读 `outputs/r10-reuse-cTBy3o0e/search/search_history.json`，按 [V2 规则](../../ar2s/astra63/grasp_alignment_review/selection.py#L17-L53)有 6 个候选通过，最终选中 c007。这种情况下无需换倍率。模型返回 `stop` 也只表示提案结束。

**[R10.5 实跑](./changes/R10.5-friction-sweep.md#run)**　2 倍下 c003 倾倒后，Astra 从成功的 c002 继续提议 c004。达到配置上限后，Python 从整轮 8 个成功候选中选出 c009。主搜索停止原因为 `budget_exhausted`，补试停止原因为 `primary_success`。前者说明为什么不再提议位移，后者说明为什么省下两次换档回放。

**如果整轮都没成功，怎样少跑几次？**

1. 仅在主搜索正常结束、没有待结算候选且选取结果为 `diagnostic_only_no_task_success` 时考虑补试。按已有 `eligible` 和 `rank` 选一个数值有效且通过实拍对齐的最佳非零位移。零位移已有 M8 扫描记录。没有合格位移就保留诊断。
2. 从同一次 M8 的 `near_equivalent_grid_multipliers` 去掉工作倍率，按拟合集损失从小到大试，保留集不参与排序。[重建副本](./changes/R10.3-friction-scan.md#comparison)首选 2 倍，备选依次为 0.75 和 0.5 倍。这个顺序由该次报告决定。
3. 每次固定该位移、场景、机器人指令、控制和评分规则，使用对应 M8 候选的四块垫片参数从头回放。复用 [`accepted()`](../../ar2s/astra63/grasp_alignment_review/selection.py#L19-L37) 检查实拍对齐、稳定抓起、释放并在碗内静止。首次通过即停。全部失败只说明本次组合未成功。
4. 这份副本的补试最多另加 2 次物理回放，零新增模型请求。不得隐式扩大 [R10 原预算](./R10-entry.md)。记录原位移 ID、位移值、实际倍率、任务证据和停止原因。保留原搜索和 M8 的辨识结论，补试单独存放。展示补试结果时，零位移对照也必须取自补试倍率。

**边界**　M8 的 `range_only` 说明多个倍率在原位移下拟合接近。不同位移下能否稳定夹持和释放要逐次验证。[主搜索](./changes/R10.4-working-friction.md#review)每轮只接收一个工作候选。[补试](../../ar2s/astra63/grasp_alignment/friction_sweep.py#L90-L125)使用独立子目录，保留主搜索历史与 `working_friction.json`。

**中断恢复**　先[核对主搜索停止条件](../../ar2s/astra63/grasp_alignment/search.py#L300-L312)。物理回放前在 `alignment_report.json` 中登记 `friction_sweep.pending`。恢复时核对已登记的倍率、位移、顺序与预算，复用已有结果前核对轨迹、接触记录和模型。目录未登记、已登记目录丢失、有效回放缺少任务判断或判断相互矛盾时停止，保留本次机会的记录。

**只缺页面时**　用原清单核对选定场景、保留集结果、历史、选择、报告、渲染记录和两路视频，核对通过后恢复页面。原清单保持不变，避免把另一轮的验证结果登记到本轮。[第一轮](./changes/R10.5-friction-sweep.md#review) · [第二轮](./changes/R10.5-friction-sweep.md#review-2) · [第三轮反例](./changes/R10.5-friction-sweep.md#review-3)

## 2. 从同一个状态分叉，结果有什么不同？

从 c000–c007、已调用 7 次开始。剩余 5 次调用和 2 个配置名额。

| 情形 | 剩余调用 / 配置 | 下一步与证据 |
| --- | --- | --- |
| 原提案沿 X 增加 0.5 mm | 4 / 1 | 保存 c008 的评价，[下一轮记忆](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/calls/008/memory.json)已包含它。历史观察。 |
| 改为 `stop`，增量为 0 或 +0.5 mm | 4 / 2 | 两者均以 `astra_stop` 结束，未执行新位移，仍选 c007。[R8](./changes/R08-search-budget.md#comparison) |
| 把这一次改成 11 mm | 4 / 2 | 即使写着 `stop` 也会先拒绝，继续下一轮。若下一轮合法停止，剩余 3 / 2。[两次调用的落盘对照](./changes/R08-search-budget.md#comparison) |
| 连续五次提交 11 mm | 0 / 2 | 没有执行新配置，耗尽提案预算，以 `budget_exhausted` 结束。[R8 测试](../../tests/test_astra_search_budget.py#L110-L113) |
| 已存 c008 的评价，尚未追加历史就中断 | 4 / 1 | 恢复后 c008 在历史中只有一条，清除 `pending`，未再次执行物理。[test_recovery](./README.md#checks) |

历史最终用掉 9 次提案和 10 个配置，停止原因是 `budget_exhausted`。此时还剩 3 次调用，耗尽的是配置。见[搜索历史](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/search_history.json)。

<a name="recovery"></a>

## 3. 恢复前先辨认落盘位置

**先核对历史文件本身。** [首次验收](./changes/R06.3-input-isolation.md#resume)中，外部历史让 M9 跳过 c000，断链又让它重新进入 c000。[修复后](./changes/R06.2-pipeline-inputs.md#resume-fix)，M9 先核对实验版本，再确认历史链接指向本次搜索目录内的有效文件。外部链接或断链都会在读取历史、写候选状态之前停止。

**回复已保存，历史还没登记怎么办？** 先[核对回复对应的请求](./changes/R12.2-w4-contract.md#review-5)，再[核对回复与提案](./changes/R12.2-w4-contract.md#review-4)。匹配的成功回复可直接复用，匹配的失败回复只计一次。冲突或损坏时不改历史，不扣预算。若历史写着拒绝，但当时的候选足以让提案通过，也要停止排查。

**最后一次获准的动作能恢复吗？** [按每次提案前的历史核对](./changes/R12.2-w4-contract.md#review-2)。若当时只用了 11 次，第 12 次获准后中断仍可结算。`pending` 的候选和完整提案必须与最后一次批准记录一致。即使另一个位移本身合法，也不能直接替换。

**已有候选是否与提案一致？** [按每轮可见的候选重算绝对位移](./changes/R12.2-w4-contract.md#review-3)，与评价或失败记录对照。已有的调用和候选提案文件也要匹配，保留原件。否则下一轮可能拿到与评价矛盾的动作，或按错误记录开始补试。

**停止决定何时生效？** 保存的 `stop` 必须是最后一次尝试，恢复时仍要通过提案校验。确认 `astra_stop` 后，搜索已结束。即使还剩提案预算、`selected_alignment.json` 尚未写入，重启也只从已有候选中选择。若同时有 `pending`、没有候选或最后一次尝试与停止决定不符，先报错并保留历史。[R8 两个中断点的对照](./changes/R08-search-budget.md#resume)。

[`settle_pending`](../../ar2s/astra63/grasp_alignment/search.py#L177-L202) 在恢复时用加入该候选前的历史重算位移，核对 `pending`。随后按下表处理。读到损坏或冲突的证据就报错停止，保留原文件供排查。

| 当前候选的证据 | 当前行为 | 覆盖情况 |
| --- | --- | --- |
| 历史中已有候选 | 必须有对应的评价或失败文件。核对编号、位移和排序依据。若旧记录仍有 `pending`，通过后只补计数 | [R2.1 历史与磁盘冲突](./changes/R02.1-candidate-identity.md) · [R10.5 缺件](./changes/R10.5-friction-sweep.md#review-2) |
| `evaluation.json` | 校验后补入历史。错放 c003 或文件截断都不结算 | [c004 两类反例](./changes/R02-search-recovery-fix.md)与 [c008 正常恢复](./README.md#checks) |
| `failure.json` | 提案和位移一致才复用失败记录，不重复执行。与评价并存时停止 | [R2.2 失败恢复](./changes/R02.2-recovery-errors.md) |
| 只有执行结果，尚无评价 | 核对 `override.json` 的位移和垫片参数，c000 另核对两份缓存与 M8 一致，再重评 | [替身验证重评一次、物理执行零次](../../tests/test_astra_search_integrity.py#L202-L221) |
| 只有状态缓存，缺执行报告 | 可读则沿用中断失败规则，损坏则停下。两者都不重跑 | [损坏缓存](../../tests/test_astra_search_integrity.py#L186-L193)与[可读缓存](../../tests/test_astra_search_integrity.py#L262-L263) |
| 新候选尚未写入历史，且没有以上结果 | 调用 `execute`。普通实验失败占用一个配置名额，`stale` 不变 | [失败替身对照](../../tests/test_astra_search_integrity.py#L222-L263) |

<a name="patience"></a>

## 4. 没有重复物理，旧版为什么仍会多进入一次提案函数？

**R1 发现的差异。** 取 c003 之后的真实提案和 c004 的保存评价，人工把连续未改善次数设为 2，阈值为 3。c004 数值有效但没有改善。只改变中断时点。

| 路径 | 已有候选 | 连续未改善次数 | 实际下一步 |
| --- | --- | ---: | --- |
| 一次执行完 | c000–c004 | 3 | 以 `no_improvement_patience` 停止 |
| 从 `pending` 恢复 | 同一批，内容完全相同 | 2 | 再进入一次 `propose`，测试在此截停 |

在 [R1 基线](./02-baseline.md#r1)中，原程序将“保存候选”和“更新计数”分成两次写入。恢复路径清除了 `pending`，却漏掉了计数更新。

**R2 已修复。** 正常执行和恢复共用结算函数。[R12.2 补修](./changes/R12.2-w4-contract.md#review-fix)后，两条路径都数最后一次改善后有效的候选。有效改善清零，有效未改善加一，无效保持原值。候选、计数和移除 `pending` 后的状态一起写入历史。再启动时没有 `pending` 就跳过结算。[回归检查](./check_extraction.py#L133-L174)现在要求两条路径的完整历史一致。[三个场景和结算后再中断的对照](./changes/R02-search-recovery-fix.md)都按预期停止。
