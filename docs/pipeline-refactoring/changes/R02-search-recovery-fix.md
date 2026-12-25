# R2 · 恢复搜索后，在该停止的时候停下

[计划 R2](../decisions.md#r2) · [R1 补证](./R01-search-recovery-baseline.md) · [原始基线](../02-baseline.md#r1) · 2026-12-18 · **离线验收通过，人工 Review 待审**

**R1 与 R2 联合 Review**　R1 发现恢复时漏算了一次未改善。R2 让正常和恢复路径共用 [`settle_pending()`](../../../ar2s/astra63/grasp_alignment/search.py#L177-L202)。复核完整记录时三组结果一致，替换或截断评价文件时又发现两处问题。

| Review 发现 | 追加修正 |
| --- | --- |
| c004 目录里的 c003 评价也会被结算 | [R2.1 核对待结算提案、历史和磁盘结果](./R02.1-candidate-identity.md) |
| 评价损坏被记成普通实验失败，程序继续提案 | [R2.2 读取失败时保留现场，正常失败只结算一次](./R02.2-recovery-errors.md) |

## Before / After

首次对照设 `calls=3`、`stale=2`。使用同一份 c004 评价，最佳候选仍为 c003。[R12.2 之后的复验](../02-baseline.md#compare-recovery)在临时副本里让 c001 排第一，保证计数与候选一致。表中依次为连续未改善次数、进入 `propose` 的索引和停止决定。

| 场景 | Before · R1 基线 `53eea87` | After · R2 |
| --- | --- | --- |
| A 正常执行 | 3，`[3]`，停止 | 3，`[3]`，停止 |
| B 评价已保存，历史尚无 c004 | 2，`[3, 4]`，再次取提案 | 3，`[3]`，停止 |
| C 已有 c004，仍有 `pending` | 2，`[3, 4]`，再次取提案 | 3，`[3]`，停止 |

三组修复后的历史与旧版正常结果完全一致。均保留 4 条尝试、`calls=4`、一条 c004，清除 `pending`，以 `no_improvement_patience` 停止。旧版索引 4 在提案入口即被替身截停。两版真实模型请求、物理执行和渲染均为零。

## 代码改了哪里？

1. [接受提案](../../../ar2s/astra63/grasp_alignment/search.py#L248-L251)时仍先保存尝试、调用次数和 `pending`。评价完成后，由同一个函数处理正常执行和重启恢复。
2. 历史里没有这条候选就读回评价或沿用原执行路径。已有时核对后复用。计算原最佳排名时排除这条候选，避免在 C 中拿新结果和它自己比较。
3. 有效且改善时清零，有效但未改善时加一，无效时保持计数。候选、计数和清除 `pending` 的结果一起保存。保存后再次启动不会重复结算。

<a name="checks"></a>

## 怎么复核？

在仓库根目录激活 CP2 环境。先做[两版对照](../02-baseline.md#compare-recovery)，再跑四组检查。初次 24 项通过，追加 [21 项记录校验与失败对照](../../../tests/test_astra_search_integrity.py)后，45 项全部通过。

```bash
export MUJOCO_GL=egl
python -B docs/pipeline-refactoring/compare_search_recovery.py
python -B -m unittest discover -s tests -p 'test_astra_search*.py' -v
python -B docs/pipeline-refactoring/check_extraction.py
python -B -m unittest discover -s tests -p 'test_astra_sample_scripts.py'
python -B -m unittest discover -s tests -p 'test_astra_grasp_alignment.py' -k best -k reject -k placement -k task
```

- 首次的 8 项[恢复测试](../../../tests/test_astra_search_recovery.py#L113-L180)还覆盖结算后再中断、改善清零、无效候选维持原值、未到阈值时只加一和初始 c000 不扣预算。改善和无效两组只调整临时评价。另有 9 项离线检查、2 项入口检查和 5 项抓取规则测试。
- [原离线检查](../check_extraction.py#L133-L174)现在要求正常与恢复的完整历史相等。隔离目录中，同一套新断言在旧版能检出缺陷，换入本次 `search.py` 后通过。B、C 中断时的历史文件分别与 R1 实际写出的文件逐字节相同。
- 单独从 `53eea87` 导出必要的依赖和样例，只加入当前 `search.py` 与两个搜索测试文件，在临时目录和独立 HOME 下复跑，29 项搜索测试全部通过。

## 请 Review

**怎样区分“候选已保存”和“这次未改善已计入”？** 对照[中断时磁盘状态](../../../tests/test_astra_search_recovery.py#L59-L101)和[结算代码](../../../ar2s/astra63/grasp_alignment/search.py#L183-L201)。旧状态 C 仍有 `pending`，需要补计。新状态完成结算后没有 `pending`，再次启动直接判断停止条件。

**边界与回退**　[版本校验](../../../ar2s/astra63/grasp_alignment/experiment.py#L83-L118)保持启用。测试在临时目录模拟旧历史结构，未迁移冻结实验。真实目录若源码摘要不同仍会拒绝恢复。用截断文件模拟读取失败，未测试真实断电、并发写入和实际仿真。若正常路径或排序、预算发生额外变化，保留现场，回退本项代码与回归断言，按匹配的冻结版本运行。R10 仍受其他前置项限制。
