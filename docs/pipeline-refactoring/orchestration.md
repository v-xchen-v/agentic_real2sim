# Orchestration · 谁接手下一步，失败后从哪里继续？

**先分清三种入口。** 重建基线、探索候选和交付已选结果的状态不同。把它们混用，最容易重复花费算力，或者让旧产物参与新判断。初始核对版本 `079bc54`，搜索恢复已按 [R2](./changes/R02-search-recovery-fix.md) 更新。

| 任务 | 谁依次调用，传什么 | 失败或中断时 |
| --- | --- | --- |
| 重建 CP2 基线 | [R5 核对场景和末步输入](./03-workflow.md#r5)后，[`astra_sample.cp2`](../../scripts/astra_sample.py#L17-L31) 串起 8 个模块。输入 → 碰撞资产 → 场景 → 预检 → 动态回放 → 对照 → 彩色外观 → 粗背景。末步按同一组选源传粗标注、补充标注和标定。 | 入口发现缺件时不建输出目录。M4 预检失败时保留诊断，不启动 M5。精细 mask 绑定原粗背景，没有自动接到新基线。[R3 调度与摘要对照](./02-baseline.md#r3) |
| 探索位移 | [`search.run`](../../ar2s/astra63/grasp_alignment/search.py#L86-L106) 先冻结配置和来源，再按 `search_history.json` 处理待完成候选和预算。 | [实验版本匹配](../../ar2s/astra63/grasp_alignment/experiment.py#L83-L118)才能续跑。先检查 `pending` 和候选目录，不能仅凭最后一个目录名判断是否完成。 |
| 固定回放 | [`main`](../../scripts/astra_sample.py#L58-L86) 启动一次 [`alignment`](../../scripts/astra_replay_c008.py#L28-L70)，复用 c000、重算 c008，最后渲染和返回。 | 无搜索、续跑或隐式重试。保留失败记录，核实输入后换新输出目录。[实际结果](./02-baseline.md) |

**先核对来源，再冻结。** [R3](./changes/R03-input-sources.md) 复现了新目录读取旧缓存。[R4](./03-workflow.md#r4) 由 M8 在扫描和发布时各写一份交接。M9 读取所选发布目录的文件，核对同版报告和五份候选引用，再写入 `experiment.json`。若清单版本不符，请回到对应发布目录核查，保留原包。

**什么时候需要 `--inputs`？** 单独传 B 的 `--m8` 只切换发布目录，评分仍会读历史样例 A 的碗方案。[旧行为实测](./02-baseline.md#r6-1)。新实验按 [R6.2 分步运行](./03-workflow.md#r6-2)，每次传同一份清单。程序负责三处交接。

1. CP2 检查和八步调度共用路径。精细背景仍单独构建，先核对粗包与所选回放，再取对应视频。精细标注在首次请求前保存来源，续跑先检查全部旧回复，再请求缺失帧。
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
- **决定下一步**　读 `search_history.json` 的 `calls`、`candidates`、`attempts`、`stale` 和可选的 `pending`。已存在 `selected_alignment.json` 时跳过提案循环，继续后续验证和发布。
- **分开算两种预算**　最多 12 次提案调用、10 个配置（含零偏移）。被拒只扣调用机会。已进入执行但失败的候选也写入历史，会占配置名额。有效候选连续 3 次未改善即可停止。当前实现按任务优先排序判断改善，[历史实现](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/selection_v1/source_code/search.py)按旧标准判断。

## 2. 从同一个状态分叉，结果有什么不同？

从 c000–c007、已调用 7 次开始。剩余 5 次调用和 2 个配置名额。

| 情形 | 剩余调用 / 配置 | 下一步与证据 |
| --- | --- | --- |
| 原提案沿 X 增加 0.5 mm | 4 / 1 | 保存 c008 的评价，[下一轮记忆](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/calls/008/memory.json)已包含它。历史观察。 |
| 改为 `stop`，增量为 0 或 +0.5 mm | 4 / 2 | 两者均以 `astra_stop` 结束，未执行新位移，仍选 c007。[R8](./changes/R08-search-budget.md#comparison) |
| 把这一次改成 11 mm | 4 / 2 | 即使写着 `stop` 也会先拒绝，继续下一轮。若下一轮合法停止，剩余 3 / 2。[两次调用的落盘对照](./changes/R08-search-budget.md#comparison) |
| 连续五次提交 11 mm | 0 / 2 | 没有执行新配置，耗尽提案预算，以 `budget_exhausted` 结束。[R8 测试](../../tests/test_astra_search_budget.py#L108-L111) |
| 已存 c008 的评价，尚未追加历史就中断 | 4 / 1 | 恢复后 c008 在历史中只有一条，清除 `pending`，未再次执行物理。[test_recovery](./README.md#checks) |

历史最终用掉 9 次提案和 10 个配置，停止原因是 `budget_exhausted`。此时还剩 3 次调用，耗尽的是配置。见[搜索历史](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/search_history.json)。

<a name="recovery"></a>

## 3. 恢复前先辨认落盘位置

**先核对历史文件本身。** [首次验收](./changes/R06.3-input-isolation.md#resume)中，外部历史让 M9 跳过 c000，断链又让它重新进入 c000。[修复后](./changes/R06.2-pipeline-inputs.md#resume-fix)，M9 先核对实验版本，再确认历史链接指向本次搜索目录内的有效文件。外部链接或断链都会在读取历史、写候选状态之前停止。

**停止决定何时生效？** `search_history.json` 保存 `astra_stop` 后，搜索已结束。即使还剩提案预算、`selected_alignment.json` 尚未写入，重启也只从已有候选中选择。若同时有 `pending`、没有候选或最后一次尝试与停止决定不符，先报错并保留历史。[R8 两个中断点的对照](./changes/R08-search-budget.md#resume)。

[`settle_pending`](../../ar2s/astra63/grasp_alignment/search.py#L156-L185) 在恢复时用加入该候选前的历史重算位移，核对 `pending`。随后按下表处理。读到损坏或冲突的证据就报错停止，保留原文件供排查。

| 当前候选的证据 | 当前行为 | 覆盖情况 |
| --- | --- | --- |
| 旧历史已有候选且仍有 `pending` | 核对编号和位移。若另有结果文件，还要核对排序依据。通过后只补计数 | [R2.1 历史与磁盘冲突](./changes/R02.1-candidate-identity.md) |
| `evaluation.json` | 校验后补入历史。错放 c003 或文件截断都不结算 | [c004 两类反例](./changes/R02-search-recovery-fix.md)与 [c008 正常恢复](./README.md#checks) |
| `failure.json` | 复用失败记录，不重复执行。与评价并存时停止 | [R2.2 失败恢复](./changes/R02.2-recovery-errors.md) |
| 只有执行结果，尚无评价 | 核对 `override.json` 的位移，读取执行记录、目录和两份缓存，再重评 | [替身验证重评一次、物理执行零次](../../tests/test_astra_search_integrity.py#L158-L176) |
| 只有状态缓存，缺执行报告 | 可读则沿用中断失败规则，损坏则停下。两者都不重跑 | [损坏缓存](../../tests/test_astra_search_integrity.py#L142-L149)与[可读缓存](../../tests/test_astra_search_integrity.py#L217-L218) |
| 没有以上结果 | 调用 `execute`。普通实验失败占用一个配置名额，`stale` 不变 | [失败替身对照](../../tests/test_astra_search_integrity.py#L178-L212) |

<a name="patience"></a>

## 4. 没有重复物理，旧版为什么仍会多进入一次提案函数？

**R1 发现的差异。** 取 c003 之后的真实提案和 c004 的保存评价，人工把连续未改善次数设为 2，阈值为 3。c004 数值有效但没有改善。只改变中断时点。

| 路径 | 已有候选 | 连续未改善次数 | 实际下一步 |
| --- | --- | ---: | --- |
| 一次执行完 | c000–c004 | 3 | 以 `no_improvement_patience` 停止 |
| 从 `pending` 恢复 | 同一批，内容完全相同 | 2 | 再进入一次 `propose`，测试在此截停 |

在 [R1 基线](./02-baseline.md#r1)中，原程序将“保存候选”和“更新计数”分成两次写入。恢复路径清除了 `pending`，却漏掉了计数更新。

**R2 已修复。** 同一个结算函数比较包含和排除本候选时的最佳排名。有效改善清零，有效未改善加一，无效保持原值。候选、计数和移除 `pending` 后的状态一起写入历史。再启动时没有 `pending` 就跳过结算。[回归检查](./check_extraction.py#L133-L174)现在要求两条路径的完整历史一致。[三个场景和结算后再中断的对照](./changes/R02-search-recovery-fix.md)都按预期停止。
