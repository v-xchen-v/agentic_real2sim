# Astra 路径：当前已经实现的部分

本文件记录已有代码和实际产物。到检查点 1 的 A/B 方案、8 个步骤、6 个模块以及兼容约束已集中移到[checkpoint1-implementation-plan.md](checkpoint1-implementation-plan.md)，后续实现讨论更新该文件。

## 检查点 1 范围内当前有哪些入口？

| 部分 | 实际状态 | 代码/说明 |
| --- | --- | --- |
| 本机 Astra 接口验证 | 文本、多图、JSON Schema、工具调用与返回结果均已实测；原生视频仍待验证；Blender 已在 M4 独立后台执行 | [独立脚本](../../scripts/astra_local_smoke.py) · [验证记录](investigation/astra-local-api.md) |
| M1 观测准备 | 已生成完整眼图、时间/标定索引和供 M2 使用的预览；6 项测试与真实输入验证通过 | [M1 代码](../../ar2s/astra63/observations.py) · [使用说明](../../ar2s/astra63/README.md) · [运行记录](investigation/m1-observations.md) |
| CP1-M2 场景理解与目标定义 | 已用本地 Astra 读取 16 张预览并生成 SceneSpec 候选；待独立视觉复核 | [契约与用法](../../ar2s/astra63/scene_spec.md) · [运行记录](investigation/cp1-m2-scene-spec.md) |
| CP1-M3 米制估计 | 默认 Astra 直接预测；多时刻帮助形状/尺寸，初始状态固定。几何工具为可选检查；数值待验证 | [使用说明](../../ar2s/astra63/measurements.md) · [运行记录](investigation/cp1-m3-measurements.md) |
| CP1-M4 建模与装配 | 已生成罐/碗/局部支撑、双标定相机与渲染；可选实拍顶点颜色，优先复用 M3 mask | [模块说明](../../ar2s/astra63/scene_builder.md) · [运行记录](investigation/cp1-m4-scene-builder.md) |
| CP1-M5 对照修正 | 两次审阅、一次碗形修正；另一次中性几何审阅仍证据不足，无追加修改，未验收 | [模块说明](../../ar2s/astra63/refinement.md) · [运行记录](investigation/cp1-m5-refinement.md) |
| CP1-M6 场景导出与验证 | 完成可搬移场景包、实际资产技术验证和对照材料；独立几何未验收 | [模块说明](../../ar2s/astra63/checkpoint.md) · [实跑结果](investigation/cp1-m6-checkpoint.md) |

## M1 读什么、输出什么？

从原始来源文件生成 prepared_episode 的流程、设计和执行分工见[数据准备说明](source-to-cp1-m1-input.md)。其中视频导出沿用 AR2S 原逻辑，时间 CSV、外参兼容与打包由我们补充。

输入是 [samples/droid_one_rpl/prepared_episode](../../samples/droid_one_rpl/prepared_episode/README.md)：两机位双目 MP4、内外参、基线、时间 CSV、H5 轨迹及来源/校验信息。

M1 校验文件和时间对应，拆分并保存两机位的全部左右眼图片；按估计采集时间选参考画面，并为另一机位寻找最近时间的匹配。它记录实际时间差，不把同帧号当作同步曝光。没有调用模型，也没有识别物体或生成深度。

本次得到 1,136 张完整眼图、8 组/16 张预览。每张图可查明源机位、左右眼、帧号、H5 行、时间戳、标定和哈希；预览另带缩放与逆变换。这就是“可追溯观测包”。

当前目录：

```text
samples/droid_one_rpl/
├── source_data/            本例选用的七个原始来源文件，Git 跟踪
├── prepared_episode/                  固定输入，Git 跟踪
├── cp1_m1_observations/
│   ├── manifest.json       可移植的精简观测索引
│   ├── previews/          Git 跟踪的 16 张预览
│   ├── contact_sheet.jpg  Git 跟踪的拼图
│   └── full/              仅本地：完整眼图、observations.json、model_inputs.json
└── cp1_m2_scene_spec/      可由 Git 跟踪的第三轮场景规格候选及调用证据
    ├── scene_spec.json    初始时刻、对象范围、证据和相机
    └── summary.md         可读摘要；独立语义复核待完成
```

[观测输出说明](../../samples/droid_one_rpl/cp1_m1_observations/README.md)给出文件接口和重新生成命令。M1 默认输入为 `samples/droid_one_rpl/prepared_episode`，拒绝覆盖既有输出。原输出路径通过软链接仍可访问；完整包被 Git 忽略。

## CP1-M2 读什么、输出什么？

独立入口：`python -m ar2s.astra63.scene_spec --observations samples/droid_one_rpl/cp1_m1_observations --output <新目录>`。模型默认为专属配置中的 `gpt-6.3-astra`，使用本机 Responses 代理；原 AR2S 模型和默认入口未改动。

```mermaid
flowchart LR
  M1[M1 精简或完整观测包] --> V[程序核对来源/图片/时间/标定]
  V --> A[Astra 读取 16 张预览\n对象、动作、初始组、参考帧、未知项]
  A --> U[scene_understanding.json\n模型判断]
  U --> C[程序检查引用与初始证据范围]
  C --> S[scene_spec.json\n加入真实时间与相机信息]
  S --> R[独立看图复核及补图需求]
  R --> M3[CP1-M3 米制估计：已实现]
```

模型只从 M1 中已有的帧组选择初始时刻。程序读取该组的真实时间，保留两个机位的时间差；形状参考可以用后续帧，初始状态/支撑关系证据只能用目标组。标定和米制基线是已有输入；对象的米制尺寸和初始位姿仍没有测量。

每对象列出稳定 ID、角色、重建/支撑/排除范围、初始证据、形状参考、建模建议、测量需求和遮挡。机器人只能排除或要求提供已有模型，不能由图片猜测网格。桌面局部支撑几何与完整静态背景分开，后者不在 CP1 范围内。

输出含 `inputs.json`、精确提示/schema、已发图片哈希、实际返回模型名、用量/耗时、原始理解 JSON、场景规格、验证状态和可读摘要。模型要求补图时记录请求，首版不自动抓取或重试；不足的结果不会被提升为验收通过。完整接口和失败处理见[CP1-M2 使用说明](../../ar2s/astra63/scene_spec.md)，实际候选见[运行记录](investigation/cp1-m2-scene-spec.md)。

第三轮输出的可移植副本位于 [samples/droid_one_rpl/cp1_m2_scene_spec](../../samples/droid_one_rpl/cp1_m2_scene_spec/README.md)。样例只调整输入文件引用，保留原始回答、历史预算和验证状态；原 `outputs/` 运行记录保持原样。

## CP1-M3 现在采用哪条路径？

按用户选择，默认 `python -m ar2s.astra63.measurements` 走 `astra-direct`：直接向 Astra 提供原图、相机标定和 M2 目标定义，让它预测米制尺寸、初始中心、支撑平面和稀疏像素深度。新增多个时刻仅帮助形状/尺寸，初始位置和深度仍固定第 0 帧。未知项保持 null，每项数值带估计来源和不确定性；可以作为 M4 的初始化参数，但还不是独立测得的真值。

当前默认按 8 个时间组分别调用 Astra，每组两机位左右眼共 4 张，共 32 张。各请求不共享其他时刻的估计。逐对象、逐尺寸先排除模型判断证据不足/仅先验的值；初始参考合格时再保留相对差异 <15% 的值，最后取中位数。参考不合格时取其余合格值的中位数；不足 3 个保留时刻标记证据有限，无值则 null。位置、平面和深度只取初始时刻。证据是否合格仍是模型判断，不等价于原方法的有效深度点检查。

`dimension_aggregation.json` 记录原值、保留数和拒绝理由。各组发送原分辨率 JPEG quality 90，源 PNG、编码、时间和哈希另存；单请求限制 4.8 MB。`--initial-only` 为单时刻对照；`--dimension-mode joint` 保留旧的 18 图一次联合估计方案。详见[逐时刻聚合记录](investigation/cp1-m3-consensus.md)。

`--method opencv-sgbm` 是显式可选的几何诊断路径，保留 Astra 区域选择、左右一致性检查、点云及平面拟合。它不是直接预测路径的前置步骤。原方法 FoundationStereo 和尺度恢复代码没有改动；M3 不产出原算法含义的 mesh_scale；M4 按这些尺寸候选直接生成米制网格。

运行命令和输入输出见 [M3 使用说明](../../ar2s/astra63/measurements.md)，单时刻、多时刻及几何对照的实际证据见 [M3 执行记录](investigation/cp1-m3-measurements.md)。

## M3 样例如何保存与恢复？

`samples/droid_one_rpl/cp1_m3_measurements/measurements.json` 作为下游 M4 的固定交付直接跟踪；原始请求、响应、输入/图片索引和标定也跟踪。图片、重复解析的回答、聚合明细和摘要则忽略，避免重复保存可生成数据。样例跟踪范围约 347 KB。

运行 `python -m ar2s.astra63.restore_measurements`，从已有视频和响应离线补齐缓存，不调用模型；恢复结果与历史哈希及已跟踪的 measurements 校验，不覆盖不同的已有文件。详见样例 README 和[聚合记录](investigation/cp1-m3-consensus.md)。

## 当前还没确认什么？

M1 的矩阵检查不代表标定投影准确，预览生成不代表物体清单或初始时刻已确定。CP1-M2 已给出对象、遮挡与初始状态的模型解释，但仍需独立核查。先审阅 [M2 运行记录](investigation/cp1-m2-scene-spec.md)与候选，CP1-M3 已输出模型估计，几何/尺寸仍需验证；M4 已生成待检查候选；M5 已完成首轮审阅与局部修正，剩余碗轮廓歧义需继续核查，不能当作 CP1 通过。

## M4 如何把尺寸变成场景？纹理与 mask 怎样复用？

M2 对象/初始组 + M3 尺寸与支撑面 + 固定标定 → Astra 参数方案 → 程序校验并求位置 → Blender 建模、相机与渲染 → 待 M5 检查的 `SceneCandidate`。详见[输入输出及流程图](../../ar2s/astra63/scene_builder.md)。样例在 `samples/droid_one_rpl/cp1_m4_scene/`。

罐高/外径与碗外径保持 M3；碗高/内径/内腔深度是明确的建模假设。实际碗网格有内壁、底面和开放碗口；没有机器人、MuJoCo 物理属性或完整背景。

初版额外 color mask 只覆盖罐身，用户发现边界不准且罐盖没有纹理。当前 `appearance_m3_masks/` 直接复用早期 M3 OpenCV 诊断的完整罐轮廓，校验原图身份并保留 3 px 腐蚀；两机位罐 mask 与 M3 逐像素一致，没有新增模型调用。默认 Astra 尺寸预测分支本身不生成 mask，这个历史来源在样例中另存。新 mask 不应在每个模块各画一套；共享物体 mask，按用途另作有记录的筛选。

顶点数保持 64,514，罐表面取色覆盖从 31.9% 增至 50.4%，罐盖约 86.1%。覆盖不是准确率；旧粗轮廓、几何配准和跨视角接缝仍待核查。优先核查 mask/投影，再考虑 UV 贴图；单纯加密顶点无法修正错位。罐盖拉环没有真实几何，金属高光是烘焙颜色，不是物理材质。透明碗继续保留预览材质。

## 所有物体如何统一加密？透明物体怎样上色？

用户进一步要求所有物体尽量稠密，并给透明物体上色。现在默认用世界米制最大边长 2 mm 加密所有重建对象，独立于 mask；每物体预算 50 万三角面，超预算必须报告未达标。共享边中点细分保证无裂缝，保留原三角面形状。当前罐 80,354 顶点、碗 159,746 顶点，实际最长边分别 1.9846/1.9949 mm；尺寸/体积/位姿/碗口检查通过。历史 SIMPLE 三级仍可显式重放。

碗使用可调整的浅灰绿有色透射材质，参数从独立 `appearance_materials.json` 读取，明确标为假设；不把透射背景投影为碗的固有颜色。完整光学材质保存在 Blend 与候选 JSON，OBJ RGB 只有色调。没有真实背景和环境光时，透射效果还不能完全匹配实拍。样例当前推荐 `cp1_m4_scene/appearance_dense_2mm/`，保留旧版对照；49 项测试通过。

## M5 实际修了什么，为什么停止？

M5 用现有 M4 候选、同一初始双视角及原 M3 粗轮廓，提供全图和放大叠图给 Astra。没有重新标注 mask；几何比较使用未腐蚀多边形，取色仍使用原 3 px 腐蚀。审阅输出被限定为支持面内小位移或建模假设的形状调整，固定相机、时刻、M3 保留尺寸。

首轮判断罐在两个视角基本可接受，建议仅把碗下部半径适度外扩。M4 只重建碗，随后重新加密/渲染；尺寸、位姿、罐、相机和支撑不变。碗 IoU 从 ext1 0.9104→0.9182、ext2 0.8338→0.8485；四组平均 0.8933→0.8989。该指标只表示对已有粗标注的输入视角拟合。

第二次审阅返回 `insufficient_evidence`：ext2 中碗的右上偏差与左下轮廓剩余误差，无法从当前半透明影像可靠区分形状、位姿与外观影响。继续平移可能同时损害另一方向，因此保留已有改善并停止，没有用完最后一次修改预算。输出 `selected/`、低面数几何伴随候选和每轮过程记录；M6 随后完成导出及技术验证，独立验收仍未完成。


### M5 为什么另做中性几何审阅？

参考原 pipeline 的统一颜色比较，新增 12 图审阅，将不透明洋红几何与实际有色/透射外观分开。它只生成诊断图，不保存材质替换到源场景。从已选候选继续的一次 Astra 审阅仍认为 ext2 透明碗边界不清，没有修改几何；当前缺少的是更清晰的实拍边界证据。完整[中性审阅结果及输入输出](../../samples/droid_one_rpl/cp1_m5_refinement/neutral_geometry/README.md)。M6 随后完成导出及技术验证，CP1 尚未验收通过。


## M6 导出了什么，是否到达 CP1？

M5 选定候选 → 核对 M2/M3/初始证据 → 复制两份 Blend 与网格、相机/位姿/材质及证据 → 写相对路径和哈希的 `scene_package.json` → 重新加载资产检查并渲染 → `validation_report.json`。详见[流程图和契约](../../ar2s/astra63/checkpoint.md)。

当前已交付[局部场景包](../../samples/droid_one_rpl/cp1_m6_checkpoint/README.md)，包含罐、碗和假设支撑片；没有完整背景或机器人。技术检查通过表示包可加载、内部尺寸/坐标/资产一致，不能验证 Astra 尺寸是否真实准确。碗高/内径/内腔仍是假设，ext2 边界歧义保留；CP1 状态为 `not_accepted`，下一步是独立审阅或补充测量，而不是再次让同一模型自评后宣布通过。
