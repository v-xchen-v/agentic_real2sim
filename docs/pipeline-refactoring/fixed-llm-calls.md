# 固定 LLM 调用 · 从选场景、估尺寸到建模与标注

[一次选场景](#scene) · [八次估尺寸](#dimensions) · [R7 调用清单](#inventory) · [一帧标注如何修正](#repair)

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

<a name="inventory"></a>

## R7 · 一份模型回复能直接交给下一步吗？

先对上**发了什么**，再看**程序接不接受**，最后查**哪次运行用了它**。例如 M3 的碗高是 `unknown`，M4 为了能建模选了 [98 mm](../../samples/droid_one_rpl/cp1_m4_scene/build_plan.json#L113-L119)，来源写作 `modeling_assumption`。[几何校验](../../ar2s/astra63/scene_geometry.py#L69-L81)会拒绝把它标成实测估计。以后要改善碗高置信度，应回到测量证据。

### 调用清单

[离线核对](./changes/R07-fixed-llm-calls.md#checks)覆盖 Git 样例中的 **44 份请求与回复，12 类输出，共 271 张次图片**。包括外观对照、筛查与一次显式修正。一次运行需要几次请求取决于选了哪些步骤、复用了哪些结果。[M5 修形与 M9 提案](./half-agentic.md)另记。

各行链接到实际请求。完整 Prompt、图片标签和返回结构分别在 `input[0].content` 与 `text.format.schema` 中。44 份均为 `gpt-6.3-astra`，关闭流式输出，启用严格 JSON Schema，记录自动重试 0 次。场景的输出上限为 16,000 tokens，其余为 128,000。下表超时单位为秒，未知表示没有找到原调用的读超时实参。

| 步骤与请求示例 | 请求数 × 每次图片 | 回复交给谁 | 历史超时 / 当前入口 |
| --- | --- | --- | --- |
| [M2 场景](../../samples/droid_one_rpl/cp1_m2_scene_spec/request.json) | 1 × 16，两机位左眼预览 | `SceneUnderstanding` 通过引用检查后生成候选场景 | 240 / [180，当前输出上限 128,000](../../ar2s/astra63/scene_spec.py#L338-L351) |
| [M3 估尺](../../samples/droid_one_rpl/cp1_m3_measurements/pair_000/model_call/request.json) | 8 × 4，每组两机位双目 | `FramePrediction` 逐组校验再合并 | 未知 / [240](../../ar2s/astra63/dimension_consensus.py#L191-L193)，样例命令的 300 仅供重跑 |
| [M4 建模](../../samples/droid_one_rpl/cp1_m4_scene/model_call/request.json) | 1 × 18，初始四图和后七组左眼 | `BuildPlan`，原运行请求一次，[复用方案](../../samples/droid_one_rpl/cp1_m4_scene/source_runs.json)零次 | 未知 / [300](../../ar2s/astra63/scene_builder.py#L138-L140) |
| [M4 取色对照](../../samples/droid_one_rpl/cp1_m4_scene/appearance_projected/model_call/request.json) | 1 × 2，初始左眼 JPEG | `ColorRegions`，保留[原标注和零调用复用记录](../../samples/droid_one_rpl/cp1_m4_scene/appearance_projected/source_runs.json) | 未知 / [300](../../ar2s/astra63/colorize_scene.py#L89-L103) |
| [早期 M3 区域](../../samples/droid_one_rpl/cp1_m4_scene/appearance_m3_masks/region_inputs/region_call/request.json) | 1 × 2，初始左眼 PNG | `Regions`，后续[复用已有轮廓](./02-baseline.md#r3-inputs) | [本机原调用 240](./changes/R07-fixed-llm-calls.md#local) / [240](../../ar2s/astra63/measurements.py#L184-L186) |
| [M7 粗标注](../../samples/droid_one_rpl/cp2_m7_static_background/annotations/ext1/request.json) | 2 × 8，每机位八帧 | `frames`，检查帧顺序、轮廓和图像边界 | 未知 / [300](../../ar2s/astra63/static_background/observations.py#L81-L96) |
| [补标](../../samples/droid_one_rpl/cp2_m7_static_background/annotations/supplemental/request.json)和[粗背景筛查](../../samples/droid_one_rpl/cp2_m7_static_background/review_history/final/request.json) | 1 × 6 补标，2 × 6 筛查 | 两机位补充遮罩，初次和最终筛查均未通过 | 未知 / 未找到同名生成入口 |
| [M7 精细标注](../../samples/droid_one_rpl/cp2_m7_static_background_fine_masks/annotations/ext1/000000/request.json) | 8 × 4 和 8 × 5，整帧与局部裁剪 | `polygons`，16 份原回复中有 1 份被拒 | [样例配置 300](../../samples/droid_one_rpl/cp2_m7_static_background_fine_masks/annotations/config.json) / [300](../../ar2s/astra63/static_background/fine_masks/config.json) |
| [单帧修正](../../samples/droid_one_rpl/cp2_m7_static_background_fine_masks/annotations/ext2/000200/request.json) | 1 × 5，同图和被拒原文 | 重新验证后写入该帧的最终轮廓 | 未知 / 未找到同名修正入口 |
| [精细背景筛查](../../samples/droid_one_rpl/cp2_m7_static_background_fine_masks/review/ext2/request.json) | 2 × 13，按机位对照 | `visual_screening_passed`，ext1 通过，ext2 未通过 | 未知 / [300](../../ar2s/astra63/static_background/fine_masks/review.py#L72-L78) |
| [M8 运动标注](../../samples/droid_one_rpl/cp2_m8_parameter_identification/real_observations/ext1/batch_00/request.json) | 8 × 8，每批四时刻，每时刻整帧和裁剪 | `frames`，按映射核对时间索引、原图坐标和可见性 | 未知 / [300](../../ar2s/astra63/parameter_identification/observations.py#L178-L217) |

**同名输出仍可能改变含义。** [R10.2](./changes/R10.2-motion-observation-recovery.md#recovery) 更新 M8 的缺失点约束后，41 份可比较的历史请求中，33 份输出结构与当前 schema 一致，32 份首段匹配当前 Prompt 前缀。8 份运动标注使用旧提示词和旧 schema，另一处提示词差异在取色对照。旧请求要求避开金属罐盖和底部强反光，[当前模板](../../ar2s/astra63/appearance.py#L59-L77)要求保留完整可见轮廓，包括盖和边缘。复验原区域时直接读历史输出。换用新模板要记录为新实验。前缀相同也不能据此推断动态上下文或整份请求相同。

<a name="repair"></a>

### 跟一帧看完拒绝、修正和采用

在当前 [R13.1 入口](./03-workflow.md#mask-repair-budget)中，人给预算，Python 判断要修哪几帧并复检。模型只为指定内孔给出新顶点或删除理由。这是带条件分支的固定 LLM 调用。以下是早期样例的单帧证据。

1. 打开 [ext2 第 200 帧原回复](../../samples/droid_one_rpl/cp2_m7_static_background_fine_masks/annotations/repair_history/ext2_000200/response.json)。HTTP 200，状态 `completed`，JSON Schema 合法。第 7 个轮廓是夹爪，孔洞顶点越过外圈。[`validate_reply`](../../ar2s/astra63/static_background/fine_masks/masks.py#L17-L50) 拒绝，报 `Hole outside outer polygon`。
2. [修正说明](../../samples/droid_one_rpl/cp2_m7_static_background_fine_masks/annotations/ext2/000200/repair_context.json)指回原回复和下标 6。另一次请求带着[相同的五张图](../../samples/droid_one_rpl/cp2_m7_static_background_fine_masks/annotations/ext2/000200/images.json)和原 JSON，只允许改指定的 `holes`。两次请求的自动重试数都是 0。
3. [最终 18 个轮廓](../../samples/droid_one_rpl/cp2_m7_static_background_fine_masks/annotations/ext2/000200/polygons.json)仅删除该孔，通过校验并被[标注清单](../../samples/droid_one_rpl/cp2_m7_static_background_fine_masks/annotations/annotations.json)引用。记录只支持这一次显式修正，无法据此认定模型有权自行追加请求。
4. [ext2 背景筛查](../../samples/droid_one_rpl/cp2_m7_static_background_fine_masks/review/ext2/review.json)仍指出碗原位置补洞失真。轮廓合法和画面可接受要分别判断。

[两次早期失败与复验命令](./changes/R07-fixed-llm-calls.md#local) · [R10 可以复用什么](./changes/R07-fixed-llm-calls.md#r10)
