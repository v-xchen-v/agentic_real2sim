# Orchestration · 谁接手下一步，失败后从哪里继续？

**先分清三种入口。** 重建基线、探索候选和交付已选结果的状态不同。把它们混用，最容易重复花费算力，或者让旧产物参与新判断。核对版本 `079bc54`。

| 任务 | 谁依次调用，传什么 | 失败或中断时 |
| --- | --- | --- |
| 重建 CP2 基线 | [`astra_sample.cp2`](../../scripts/astra_sample.py#L15-L31) 串起 8 个模块。输入 → 碰撞资产 → 场景 → 预检 → 动态回放 → 对照 → 彩色外观 → 粗背景。每步读本次上一步的清单。 | 子命令失败即停。入口要求新目录。精细 mask 绑定原粗背景，没有自动接到新基线。仅核对源码。 |
| 探索位移 | [`search.run`](../../ar2s/astra63/grasp_alignment/search.py#L18-L75) 先冻结配置和来源，再按 `search_history.json` 处理待完成候选和预算。 | 允许读取同一实验的进度。先检查 `pending` 和候选目录，不能仅凭最后一个目录名判断是否完成。 |
| 固定回放 | [`main`](../../scripts/astra_sample.py#L56-L83) 启动一次 [`alignment`](../../scripts/astra_replay_c008.py#L28-L70)，复用 c000、重算 c008，最后渲染和返回。 | 无搜索、续跑或隐式重试。保留失败记录，核实输入后换新输出目录。[实际结果](./02-baseline.md) |

## 1. 搜索时，什么需要持久化？

```text
读历史 → 校验提案 ── 拒绝 → 记 attempts、扣一次调用 → 再判断预算
              ├── 主动停止 → 记停止原因 → 从已有候选中选择
              └── 接受 → 先存 pending → 执行并评价 → 追加候选 → 清 pending
                              ↑                               ↓
                              └──── 中断后从磁盘恢复       更新连续未改善次数
```

- **还原模型当时所见**　读 `calls/007/memory.json`、`images.json` 和 `proposal.json`。[前后状态](./half-agentic.md#proposal)解释为什么不能用最新历史重验旧动作。
- **决定下一步**　读 `search_history.json` 的 `calls`、`candidates`、`attempts`、`stale` 和可选的 `pending`。已存在 `selected_alignment.json` 时跳过提案循环，继续后续验证和发布。
- **分开算两种预算**　最多 12 次提案调用、10 个配置（含零偏移）。被拒只扣调用机会。已进入执行但失败的候选也写入历史，会占配置名额。有效候选连续 3 次未改善即可停止。当前实现按任务优先排序判断改善，[历史实现](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/selection_v1/source_code/search.py)按旧标准判断。

## 2. 从同一个状态分叉，结果有什么不同？

从 c000–c007、已调用 7 次开始。剩余 5 次调用和 2 个配置名额。

| 情形 | 剩余调用 / 配置 | 下一步与证据 |
| --- | --- | --- |
| 原提案沿 X 增加 0.5 mm | 4 / 1 | 保存 c008 的评价，[下一轮记忆](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/calls/008/memory.json)已包含它。历史观察。 |
| 把这一次改成 11 mm | 4 / 2 | 校验拒绝，`execute` 调用 0 次，外层再次请求提案。用替身截停第二次请求。[test_rejection](./README.md#checks) |
| 已存 c008 的评价，尚未追加历史就中断 | 4 / 1 | 恢复后 c008 在历史中只有一条，清除 `pending`，未再次执行物理。[test_recovery](./README.md#checks) |

历史最终用掉 9 次提案和 10 个配置，停止原因是 `budget_exhausted`。此时还剩 3 次调用，耗尽的是配置。见[搜索历史](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/search_history.json)。

## 3. 恢复前先辨认落盘位置

[候选恢复逻辑](../../ar2s/astra63/grasp_alignment/search.py#L24-L48)先检查候选是否已写入历史。若没有，按以下次序处理。

| 候选目录已有的文件 | 当前行为 | 覆盖情况 |
| --- | --- | --- |
| `evaluation.json` | 读评价并补入历史 | 已用保存的 c008 评价做中断对照 |
| 有 `execution.json`，无评价 | 读已有状态和接触缓存，重做评价 | 源码核对 |
| 仅有 `cache/states.npz`，无执行报告 | 按中断失败记录，不隐式重跑该候选 | 源码核对 |
| 都没有 | 调用 `execute` | 源码核对 |

<a name="patience"></a>

## 4. 没有重复物理，为什么仍然多请求一次提案？

**中断对照已复现一个差异。** 取 c003 之后的真实提案和 c004 的保存评价，人工把连续未改善次数设为 2，阈值为 3。c004 数值有效但没有改善。只改变是否在评价已写出、候选历史还没写回时中断。

| 路径 | 已有候选 | 连续未改善次数 | 实际下一步 |
| --- | --- | ---: | --- |
| 一次执行完 | c000–c004 | 3 | 以 `no_improvement_patience` 停止 |
| 从 `pending` 恢复 | 同一批，内容完全相同 | 2 | 再进入一次 `propose`，测试在此截停 |

[正常分支](../../ar2s/astra63/grasp_alignment/search.py#L59-L68)在执行后更新 `stale`，[恢复分支](../../ar2s/astra63/grasp_alignment/search.py#L42-L47)补入候选并移除 `pending` 后没有更新该计数。这解释了提前停止条件的差异。

[test_interrupted_patience](./check_extraction.py#L133-L175) 运行真实搜索循环，替换模型和物理，不产生真实调用费用。这是人为构造的边界情况，不代表历史实验曾中断。**测试通过表示差异仍存在。** [建议如何修正与验收](./decisions.md#backlog)
