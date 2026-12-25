# R8 · 模型说停止，程序一定会停吗？

2026-12-23 · [计划 R8](../decisions.md#r8) · [提案与反馈](../half-agentic.md#proposal) · 基线 `2f5c132` · **[Review 后的恢复修复](#resume)已离线通过，待人工复核**

**先校验位移，再处理停止。** `stop` 带 0.5 mm 时，程序接受停止，保留原候选。带 11 mm 时，程序拒绝整条回复。只要还有预算，就再问一次。这两种情况都没有执行新位移。

## Before / After

此前 [`test_proposal` 和 `test_rejection`](../check_extraction.py#L82-L109)分别检查了合法非零停止的校验返回值、越界后的下一次提案入口。首轮[新测试](../../../tests/test_astra_search_budget.py)走完外层循环，核对历史、剩余预算、停止原因和最终选择。Review 又发现停止后中断会多提案。按用户确认，本项补修续跑逻辑，正常提案规则和历史样例保持原样。

<a name="comparison"></a>

## 从同一份历史分叉

固定 [第 8 次提案前的记忆](../../../samples/droid_one_rpl/cp2_m9_grasp_alignment/calls/007/memory.json)和[原提案](../../../samples/droid_one_rpl/cp2_m9_grasp_alignment/calls/007/proposal.json)。已用 7 次提案，已有 c000–c007 共 8 个配置，`stale` 设为 0。父候选 c007 的位置为 `[-7.5, -7, 3] mm`，也是此时按当前规则排第一的候选。只改决定与 X 轴增量，Y、Z 增量均为 0。

[预算](../../../ar2s/astra63/grasp_alignment/experiment.py#L19-L25)起点为 **剩余 5 次提案、2 个配置名额**。表中位移统一换算为毫米。前四行只看第一份回复，最后两行继续运行到选定候选。

| 替身回复 | `validate` 的结果 | 累计提案次数 | 剩余提案 / 配置 | 程序动作 |
| --- | --- | ---: | ---: | --- |
| `stop`，0 mm | `[-7.5, -7, 3]` | 8 | 4 / 2 | `astra_stop`，选 c007 |
| `stop`，+0.5 mm | `[-7, -7, 3]` | 8 | 4 / 2 | `astra_stop`，仍选 c007，X 保持 −7.5 mm |
| `propose`，+11 mm | `Increment exceeds bound` | 8 | 4 / 2 | 落盘拒绝原因，无停止原因，进入第 9 次提案 |
| `stop`，+11 mm | 同上 | 8 | 4 / 2 | 同样先拒绝，进入第 9 次提案 |
| 上述任一越界回复后，下一次给 `stop`，0 mm | 第二次通过 | 9 | 3 / 2 | 第二次回复才触发 `astra_stop`，选 c007 |
| 连续 5 次 `propose`，每次 +11 mm | 全部拒绝 | 12 | 0 / 2 | `budget_exhausted`，选 c007，无第 13 次提案 |

每组的 `execute` 调用均为 **0**，配置总数始终为 8，未生成 c008。`search_history.json` 的 `calls` 统计已处理的提案机会，`attempts[].call` 从 0 编号。替身代替模型返回，真实请求次数为 0。

### 为什么会这样？

1. [`proposer.validate`](../../../ar2s/astra63/grasp_alignment/proposer.py#L38-L49) 先检查父候选、比较对象、每轴 10 mm 的步长和 50 mm 的累计上限。零增量是 [Prompt 的停止约定](../../../ar2s/astra63/grasp_alignment/proposer.py#L10-L14)。通过校验后函数返回绝对位移，单位为米。
2. [`search.run`](../../../ar2s/astra63/grasp_alignment/search.py#L219-L255) 对拒绝写入 `rejected_or_call_failed` 和具体原因，扣一次提案机会，重新判断预算。对合法 `stop` 也扣一次，保存 `astra_stop` 后跳出。只有获准执行的 `propose` 才写 `pending`。
3. 停止后从已有候选中[按任务优先规则选择](../../../ar2s/astra63/grasp_alignment_review/selection.py#L37-L53)。本例即使算出了 X = −7 mm，也不会拿这个未经执行的位置替换 c007。

<a name="resume"></a>

## Review 补修 · 已经停止，为什么重启还会再问一次？

原程序先把 `astra_stop` 写入 `search_history.json`，再写 `selected_alignment.json`。两次写入之间中断时，重启只看选择文件是否存在和预算是否用完。还剩 4 次提案和 2 个配置名额，程序就又问了一次。

固定前面的 c007 历史，分别让第 8 次回复为零增量停止和 +0.5 mm 停止。给重启后的提案函数准备一条可执行的原提案。两种停止回复的结果相同。

| 中断点 | Before · `2f5c132` | After · 本次修复 |
| --- | --- | --- |
| 停止已保存，选择文件尚未写入 | 多进入一次提案和执行函数，`calls=9`，留下待执行的 c008 | 补写选择文件，选 c007，`calls=8`，提案和执行均未进入 |
| 选择文件也已写完 | 沿用 c007，`calls=8` | 同样沿用已有选择，未重写历史或选择 |

[恢复入口](../../../ar2s/astra63/grasp_alignment/search.py#L204-L220)按[当前停止规则](../../../ar2s/astra63/grasp_alignment/search.py#L300-L312)核对已保存的停止原因。合法停止已计入预算，重启跳过提案循环，从已评价候选中选择。已有停止记录时，[选择前不再重复写历史](../../../ar2s/astra63/grasp_alignment/search.py#L253-L263)。无需新增文件。

**遇到冲突先停下。** 旧缺陷可能同时留下 `astra_stop` 和 `pending`。直接结算会误执行候选。若没有候选，直接初始化又会多跑 c000。若最后一条尝试并非停止，就无法用它确认停止决定。三种情况均报 `inconsistent astra_stop record`，保留原记录供核对。

[中断测试](../../../tests/test_astra_search_budget.py#L115-L166)在补修前有两组失败，均发生在写选择文件之前。补修后四组通过，[三组冲突](../../../tests/test_astra_search_budget.py#L168-L187)均被拒绝。另用真实的 `Experiment` 初始化和版本检查复验上述四组，重启后提案与执行次数均为 0。提案、执行和展示使用替身，测试在读取保留集前截停。

**适用范围**　同版代码和输入，历史已完整写入。未模拟写到一半的损坏或并发写入。[实验版本校验](../../../ar2s/astra63/grasp_alignment/experiment.py#L118-L137)仍然生效，更新代码后请保留旧目录，在新目录开始实验。

<a name="checks"></a>

## 如何复验

在仓库根目录用 CP2 Python 3.10.18 执行。第一条只运行 R8，第二条含 R8、恢复及完整性检查。

```bash
py=${CP2_PYTHON:-/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python}
export MUJOCO_GL=egl
"$py" -B -m unittest discover -s tests -p 'test_astra_search_budget.py' -v
"$py" -B -m unittest discover -s tests -p 'test_astra_search_*.py'
"$py" -B -m unittest discover -s tests -p 'test_astra_pipeline_inputs.py'
"$py" -B docs/pipeline-refactoring/check_extraction.py
```

- **首次结果**　R8 共 4 项测试，越界后继续的测试同时覆盖 `propose` 和 `stop`。工作区和 `2f5c132` 导出副本加首轮测试均通过 33 项搜索测试、9 项流程检查。
- **补修复验**　工作区及 `2f5c132` 导出副本叠加本次代码和测试，均通过 35 项搜索测试（含 6 项 R8 测试）和 9 项流程检查。工作区另通过 32 项输入交接测试。
- **证据边界**　[测试](../../../tests/test_astra_search_budget.py#L45-L85)使用临时目录，在下一次提案前读取已保存的历史，在 `selected_alignment.json` 写完后、读取保留集之前截停。实验初始化、提案、执行和展示使用替身。没有新模型请求、仿真、渲染或质量验收。
- **对后续项的影响与回退**　R10 应单列提案和执行预算。若将合法非零停止改成拒绝，可能多消耗提案机会。此变更需要另行决策。若正常恢复受阻，保留现场，在同版副本核查。回退本次修复会重新引入上述中断风险。

**待复核**　停止已保存、选择尚未保存时，重启能否只补选择，保持已用 8 次提案和 8 个配置不变？
