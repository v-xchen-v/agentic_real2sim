# 固定 LLM 调用 · 一次选场景，八次估尺寸

**固定回放没有模型调用。** 向前追到同一条录像的场景构建，能找到两种可复用的调用方式。一次请求可以由模型选择初始画面，八次请求也可以完全由程序排定。判断依据是**谁决定下一次要做什么**。

<a name="scene"></a>

## 任务一 · 从两个机位判断要重建什么

```text
8 个时刻 × 2 个机位 → 一次场景理解 → 校验引用 → 生成候选 SceneSpec
                                    └─ 引用错误 → 保留回复和错误，停止发布
```

| 要从这次调用带走什么 | 在这个样例里怎样做 |
| --- | --- |
| 调用者和输入 | [`make_content`](../../ar2s/astra63/scene_spec.py#L222-L253) 给出任务描述、可选时刻和 16 张带 ID 的预览。图片逐张核对摘要，程序保留标定与时间的控制权。 |
| 模型能选什么 | 选择初始图像对，指出物体、关系、范围和证据，可请求补充观察。输出遵循 [`SceneUnderstanding`](../../ar2s/astra63/scene_contract.py)，程序不自动采集新图。 |
| 这一次的调用预算 | [运行记录](../../samples/droid_one_rpl/cp1_m2_scene_spec/run.json)为 `gpt-6.3-astra`，1 次请求、0 次自动重试、读超时 240 秒、输出上限 16,000 tokens。当前 [`run` 默认值](../../ar2s/astra63/scene_spec.py#L338-L357) 为 180 秒和 128,000 tokens。重放历史时区分两者。 |
| 程序怎样防止误用 | [`validate_understanding`](../../ar2s/astra63/scene_contract.py#L69-L128) 检查图像 ID、初始时刻、对象关系和支撑环路。模型输出已返回但校验失败时，保存原回复和失败报告，不发布 `scene_spec.json`。 |
| 谁接手结果 | [候选场景](../../samples/droid_one_rpl/cp1_m2_scene_spec/scene_spec.json)选中 `pair_000`。重建饮料罐和碗，台面作为支撑。模型提出了 3 项补充观察，语义复核仍待完成。 |

**试一个容易漏掉的错误**　饮料罐的初态证据原为 `ext1_000000`。只换成确实存在的 `ext1_000040`，结构仍合法，但它属于 `pair_001`。真实校验函数以 `Initial-state evidence must come from the target pair` 拒绝。[test_scene](./README.md#checks) 还核对了原回复重建的完整对象与保存的 SceneSpec 一致。

[原始请求](../../samples/droid_one_rpl/cp1_m2_scene_spec/request.json)保留了当时的 Prompt。离线核对发现它的开头与当前 `PROMPT` 一致，`run.json` 记录的 `scene_spec.py` 文件摘要与当前文件不同。只能确认这份输入输出的复核结果。

<a name="dimensions"></a>

## 任务二 · 分时刻估尺寸，再由程序合并

[`run_consensus`](../../ar2s/astra63/dimension_consensus.py#L191-L255) 先排初始时刻，再逐组读两个机位的左右眼图片。每次调用使用一组的四张图和标定，返回物体尺寸、依据与证据充分性。初始时刻额外估计初始几何。模型不能挑下一组或决定何时停止采样。

[历史记录](../../samples/droid_one_rpl/cp1_m3_measurements/run.json)计划和实际尝试均为 8 次，模型 `gpt-6.3-astra`，每次输出上限 128,000 tokens。程序按物体、按尺寸独立运行 [`aggregate_dimensions`](../../ar2s/astra63/dimension_consensus.py#L103-L147)。

1. 排除未知、证据不足和缺少几何依据的估计。若初始时刻的该尺寸合格，只保留相对差异**严格小于 15%** 的值。初始值也不合格时，跳过参考值筛选。
2. 至少保留 3 个值才标为 `consensus_estimate`，1–2 个标为 `limited_evidence`，0 个保留 `unknown`。尺寸取中位数，位置和形状标签不按此规则合并。
3. 这次罐高保留 99、103、105、105 mm，得到 104 mm。碗外径得到 198 mm，碗高没有足够证据，仍为未知。[test_dimensions](./README.md#checks) 把一个合格值改到恰好偏离 15%，保留数从 4 变为 3。

**下一次复用**　保留每次调用的输入 ID、实际 Prompt、模型与预算、原始输出、筛选理由和最终值。可以用已提交的 `pair_*/model_call/response.json` 离线重算，不依赖 Git 忽略的 `prediction.json`。一旦让模型看修改效果再决定继续或停止，就要记录[反馈循环](./half-agentic.md#edit)。
