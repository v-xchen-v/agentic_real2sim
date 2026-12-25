# 半 Agentic · 模型根据反馈决定下一步试什么

这里用“半 Agentic”表示**程序给定实验方式，模型根据上一次结果选择有限动作**。同一条 DROID 录像中有两个例子。理解边界时，先看哪一项观察能改变模型的下一步，再看程序可以拒绝什么。

<a name="edit"></a>

## 任务一 · 修碗的轮廓，还是停止修改？

[历史首轮](../../samples/droid_one_rpl/cp1_m5_refinement/round_00/review.json)中，模型看到双机位的实拍与候选渲染。它只提议外扩碗下部轮廓，保留口沿和高度。接下来是固定的 [`refinement.run`](../../ar2s/astra63/refinement.py#L214-L261)。

| 顺序 | 决定权 | 实际动作与停止方式 |
| --- | --- | --- |
| 1. 提议修改 | 模型 | 可提出局部修改、判断视觉满意、请求测量或指出证据不足。样例最多改两次，可审阅三次。 |
| 2. 决定能否执行 | 程序 | [`validate_review / apply_edits`](../../ar2s/astra63/refinement_contract.py#L45-L105) 核对对象与机位，禁止改锁定的测量尺寸。超出预算或违反约束就停止。 |
| 3. 决定是否保留 | 程序 | 重建、重新渲染、重算每个物体和机位的轮廓重叠度 IoU。要求平均增益至少 0.002，任意一项退化不超过 0.02。未通过则保留上版并停止。 |
| 4. 看结果再判断 | 模型 | [评分](../../samples/droid_one_rpl/cp1_m5_refinement/round_00/selection.json)平均提升 0.00562。模型看过新证据后在[第二轮](../../samples/droid_one_rpl/cp1_m5_refinement/round_01/review.json)选择 `insufficient_evidence`，还有一次修改机会未用。 |

**如何验证复检不能省**　固定另一个机位提升 0.04，罐子保持不变。让碗在本机位分别退化 0.019 和 0.021。两次平均改善都足够，只有前者通过。[test_edit](./README.md#checks) 用真实 `compare_scores` 核对。这里衡量的是对已有标注的拟合，独立几何验收仍要另做。

<a name="proposal"></a>

## 任务二 · 根据抓取结果提出下一次位移

模型使用已评价候选、接触和拟合证据，能换父候选、给出 XYZ 增量或提议停下。它不能更改机器人指令、摩擦、评分标准或自由调渲染工具。图像是程序预先选出的。

| 一次决策前后 | 证据和结果 |
| --- | --- |
| 动作前 | [`calls/007/memory.json`](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/calls/007/memory.json) 中已有 8 个配置，最新和最优均为 c007。还有 5 次调用和 2 个配置名额。程序提供[实拍、零偏移、c007 三张对照图](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/calls/007/images.json)，不提供保留集。 |
| 模型选择 | [第 8 次提案](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/calls/007/proposal.json)选 c007 作为父候选，沿 X 增加 0.5 mm。此前 c006 之后曾[回到 c005](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/calls/006/proposal.json)，说明不必从最近一次继续。 |
| 程序执行 | [`validate`](../../ar2s/astra63/grasp_alignment/proposer.py#L38-L49) 校验后，从 `[-7.5, -7, 3]` 得到绝对位移 `[-7, -7, 3] mm`。程序将罐、碗和支撑一起平移，分配编号 c008，从 t=0 重放并评价。 |
| 动作后 | [`calls/008/memory.json`](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/calls/008/memory.json) 已包含 c008。相同提案放进这份候选历史会触发 `Duplicate candidate`。它只能用于检验重复执行，不能解释原动作当时是否合法。 |

## 程序真正拦住了哪些动作？

- **硬约束**　父候选必须有效，比较对象必须存在。增量每轴最多 10 mm，绝对平移每轴最多 50 mm，必须有限。`propose` 不得重复已有候选的坐标。11 mm 会被拒绝，[只消耗调用机会](./orchestration.md)。
- **Prompt 约定**　停止时应填零增量。把上例的 `decision` 改为 `stop`，保留 +0.5 mm。校验仍返回 `[-7, -7, 3] mm`，[外层循环](../../ar2s/astra63/grasp_alignment/search.py#L219-L255)在创建候选前停止，选中原来的 c007，X 仍为 −7.5 mm。
- **谁有权停止**　程序先校验整条回复。即使写着 `stop`，+11 mm 也会先被拒绝。只要还有预算，程序就会再问一次。单独复用校验函数时，应同时检查决定类型。[R8 的逐轮对照](./changes/R08-search-budget.md#comparison)
- **版本差异**　[当时的 Prompt](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/selection_v1/source_code/proposer.py)按拟合损失找最佳方案。[当前 Prompt](../../ar2s/astra63/grasp_alignment/proposer.py)要求完整任务优先。用新规则重排旧结果不能推断模型按新规则会提出相同方案。

[复核 test_proposal](./README.md#checks) · [中断恢复](./orchestration.md) · [为什么最终选择 c008](./human.md#selection) · [可自主选择工具的另一条路径](./agentic.md)
