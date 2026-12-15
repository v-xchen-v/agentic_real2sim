# Agentic Real2Sim 能做什么？

机器人研究者可以把一次真机操作记录变成可以重复执行的物理实验。以 AIRBOT 抓木勺为例，把录像、机器人动作和标定交给主流程，就能得到带物体、相机和机械臂的 MuJoCo 场景。重放同一段关节轨迹时，模拟器会计算夹爪能否带起勺子。研究者可以调整勺子的位置重试，也可以用仿真生成的观测和动作开展下游策略微调。[论文中的木勺实验](https://arxiv.org/html/2607.19190v5#S4.SS5.SSS0.Px1) · [主流程交付物](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/README.md#artifacts)

**阅读这套方案的时间背景。** 截至 2026-12-14，上游 `main` 的代码版本仍是 2026-08-27 提交的 `880389b`，距今 109 天，接近四个月。GPT-6 Astra 于 2026-09-03 发布，比这份代码晚 7 天。论文 v5 在 2026-10-11 修订，报告的模型对比覆盖 Gemma、Qwen、GPT-5.4 和 Claude Haiku 4.5。[上游提交](https://github.com/agentic-real2sim/agentic_real2sim/commit/880389bda289d2e78154c73ae1b6d23b7a650557) · [OpenAI 发布记录](https://developers.openai.com/api/docs/changelog#:~:text=Released%20GPT-6%20Astra) · [论文版本](https://arxiv.org/abs/2607.19190) · [论文模型对比](https://arxiv.org/html/2607.19190v5#S4.SS3)

Astra 发布后的视觉评测和 Real2Sim 实验给出了两个可以在本项目验证的方向。其一是用同一个 agent 串起选帧、审核与修复。其二是让它直接提供清晰关键帧的物体轮廓。文末按实际输入、输出与实验结果讨论哪些步骤值得合并。[单图与视频分割评测](https://arxiv.org/html/2609.35718v1#S1.T1) · [机器人场景构建实例](https://arxiv.org/html/2610.18835v2#S4.SS3.p1.1)

## 输入是几路视频？用的是哪份数据？

| 场景 | 数据与机位 |
| --- | --- |
| 论文的刚体操作主实验 | 作者从 DROID 抽取 500 条真实示范，称为 DROID-500。DROID 硬件有两台外部 ZED 2 和一台腕部 ZED Mini，三台都录同步双目视频。[论文实验](https://arxiv.org/html/2607.19190v5#S4.SS2) · [DROID 硬件](https://arxiv.org/html/2403.12945#S3.SS1) |
| AIRBOT 抓木勺 | 作者自行遥操作采集，桌外一台 ZED 2i 录下左右眼画面，再将视频、关节位置和夹爪开合记录打包成 DROID 格式。[自采实验](https://arxiv.org/html/2607.19190v5#S4.SS5.SSS0.Px1) |

公开代码的刚体流程至少需要一台已标定的外部双目相机，以及同步的机器人轨迹。两台外部相机都可用时，优先使用选出的主视角，另一台可用于补分割和修复场景。腕部视频可帮助识别操作对象。导出脚本中的 `droid_100` 是 DROID 的 100 条示例数据。论文另有一次四种 VLM 共用 100 条记录的对比实验。[视角定义](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/inputs.py#L86) · [示例数据说明](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/scripts/export_episodes_from_processed.py#L18) · [论文模型对比](https://arxiv.org/html/2607.19190v5#S4.SS3)

### 作者公开了 DROID-500 吗？

**截至 2026-12-15，本次核查没有找到完整 DROID-500 的下载包、论文所用的 500 条 episode ID 清单，或完整转换结果包。** 核查范围包括论文 v5、项目主页、GitHub 当前主分支文件树与 Releases，以及 Hugging Face 上的 `droid-500` 数据集名称搜索。论文说明随机选了 500 条、覆盖多种物体和操作，但该段没有给出清单下载链接。项目页有“Selected 25 Episodes”的重建展示，以及五个可切换浏览的 OpenUSD 场景；这些是部分公开展示，不能据此复现整批评测。[论文抽样说明](https://arxiv.org/html/2607.19190v5#S4.SS2) · [项目主页](https://agentic-real2sim.github.io/) · [代码仓库](https://github.com/agentic-real2sim/agentic_real2sim) · [Releases](https://github.com/agentic-real2sim/agentic_real2sim/releases)

**原始 DROID 有公开下载入口，可以自行选样本做实验。** 仓库的导出脚本给出了 `gs://gresearch/robotics/droid_raw`；普通 RLDS 版和 `droid_100` 示例版的低分辨率图像不含本流程需要的双目数据。仓库另有 `droid_sample_episodes.py`，可按任务和采集信息建立候选池并选样本，但未找到将其参数与论文那 500 条精确对应的说明。因此，现阶段可以设计自己的 DROID 子集实验；要严格对照论文的 48.4%，还缺原评测清单及对应设置。本次仅核查公开入口，没有下载数据或验证下载完整性。[原始数据与 RLDS 的区别](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/scripts/export_episodes_from_processed.py#L13) · [选样本脚本](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/scripts/droid_sample_episodes.py#L1)

### 只复现一条 DROID episode，怎么准备？

可以从原始 DROID 选一条，同时找到同 UUID 的 PointWorld 优化外参，再从 SVO 导出校正后的双目视频、内参和基线，连同 `trajectory.h5`、任务与相机 metadata 整理成主入口的 `raw_data` 文件夹。至少需要一台外部双目相机。具体示范、下载地址、转换命令和检查步骤见 [准备一条 DROID episode](droid-one-episode.md)。该示范的数据来源已核查，尚未运行完整重建。

2026-12-15 核查发现，NVIDIA 公开的 PointWorld 相机标定包约 19.5 MB，可单独下载；实际文件使用 `optimized_extrinsics`，当前 repo 只读取 `refined_extrinsics` 或 `vggt_extrinsics`，因此需要明确的字段适配。另一个公开代码缺口是旧批量整理脚本依赖缺失的 `scripts.generate_raw_download_lists`；单条示范可以直接整理文件，绕过该脚本。操作文档说明了两项处理及验证边界。[PointWorld 标定发布](https://huggingface.co/datasets/nvidia/PointWorld-DROID) · [本仓库输入检查](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/raw_episode.py#L233)

## 相机标定从哪里来？

- **内参**描述镜头如何把三维点投影到画面。导出器通过 ZED SDK 读取焦距、主点和双目基线，并随视频写出标定文件。[内参导出](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/scripts/export_episodes_from_raw.py#L39)
- **外参**描述外部相机相对机械臂基座的位置和朝向。DROID 路径读取 PointWorld 预先优化的逐条记录外参。AIRBOT 使用采集台提前测得并保存到 `station_calibration.json` 的变换矩阵。主流程启动时就会检查外参文件。[DROID 外参读取](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/raw_episode.py#L426) · [AIRBOT 标定](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/README.md#L147) · [输入检查](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/orchestrator.py#L200)

## 哪个模型在重建？VLM backend 负责什么？

以木勺为例，VLM 判断任务涉及哪些物体、哪一帧能看清勺子、分割是否夹带盘子，还可根据外观判断材质。负责生成三维形状的是 **SAM 3D Objects**，它接收关键帧和物体掩码。物体的实际尺寸还要借助双目深度估计。MuJoCo 负责计算接触和运动。[视觉工具分工](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/orchestrator_prompt.md#L22) · [网格生成入口](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/skills/mesh_recover.py#L53)

| 在什么场景问“用了哪个 VLM”？ | 有依据的答案 |
| --- | --- |
| 作者跑 DROID-500 主实验 | **Gemma 4 31B**。作者报告 500 条中有 242 条回放成功（48.4%）。[论文主实验](https://arxiv.org/html/2607.19190v5#S4.SS2.SSS0.Px1.p1.1) |
| 作者比较可替换的 backend | 在相同的 100 条记录上只替换 VLM，Gemma 4 31B、Qwen 3.6 35B、GPT-5.4 和 Claude Haiku 4.5 分别成功回放 48、45、43、37 条。[论文对比](https://arxiv.org/html/2607.19190v5#S4.SS3.p1.1) |
| 本地用代码默认配置 | 默认加载以 **Claude Opus 4.7** 为主的 YAML。每个子任务可单独指定模型，有的还配置了 GPT-4o 参与判断。[默认配置选择](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agent_configs/models.py#L39) · [相机选择配置](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agent_configs/config_anthropic_opus47.yaml#L121) |

论文还单独使用 GPT-5.5、Claude Opus 4.7 和 Gemini 3.5 Flash 对真实与模拟的关键帧进行回放评分。理解报告的“成功”时，要区分重建流程的 backend 和事后评分的模型。[评测方法](https://arxiv.org/html/2607.19190v5#S4.SS1.SSS0.Px1.p1.1)

## 刚体抓取经过哪些 stage 和模块？

入口 `python -m ar2s.run_pipeline` 按固定顺序执行六个 stage。自采数据转换在进入这六步前完成。下表从一次操作记录追到模拟器的抓取结果。[主入口](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/run_pipeline.py#L69)

| Stage | 模块 | 做什么，交付什么 |
| --- | --- | --- |
| 1 · `visual_processing` | `agents_visual` | VLM 选物体和关键帧、检查分割。SAM 3 分割，SAM 3D Objects 生成网格，FoundationStereo 算深度供尺寸恢复，FoundationPose 跟踪逐帧位置和朝向。输出物体模型、尺寸与轨迹。[视觉流程](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/orchestrator_prompt.md#L22) |
| 2 · `geometry_prior` | `agents_geometry_prior` | 利用候选朝向和物体支撑关系，修正物体朝向、放置高度与地面偏移，例如让勺子落在支撑它的盘子上。[几何修正](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_geometry_prior/apply.py#L176) |
| 3 · `scene_view_repair` | `agents_visual/subagents/scene_view_repair` | 检查漏掉的物体和真实画面与重建结果的偏差。有问题且有第二外部机位时，用第二视角重建，再逐物体选取结果。[跨视角修复](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/scene_view_repair.py#L84) |
| 4 · `physical_prior` | `agents_physical_prior` | VLM 从画面判断材质。程序查材质密度表（木材的代表值为 700 kg/m³），再乘以按实际尺寸缩放的网格体积，估算质量。[密度表](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_physical_prior/material_classify.py#L50) · [质量计算](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_physical_prior/apply.py#L158) |
| 5 · `scene_prep` | `agents_sysid`、`droid_sim` | **前提是已提供与真机匹配的机械臂和夹爪模型。** 本步根据标定确定机械臂基座的位置和朝向，可按配置细调，并写出校准结果。CoACD 为勺子等重建物体准备碰撞几何。[碰撞与场景准备](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_sysid/orchestrator.py#L69) |
| 6 · `grasp_optimization` | `agents_sysid/grasp_sweep` 或 `grasp_loop` | 默认在目标表面采样，微调物体相对夹爪的位置，然后用 MuJoCo 重放真机轨迹。记录各次回放中的物体位移，按位移判定结果，并选出最佳样本。配置也可选择由 VLM 根据回放建议下一次调整。[策略选择](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/run_pipeline.py#L373) |

## 场景重建前做了什么预处理？

以 AIRBOT 抓木勺为例，从一次采集到 SAM 3D 开始生成表面，程序先要把每帧画面与机械臂状态对上，再给勺子和盘子各找一张看得清的图，并标出它占哪些像素。

1. **导出双目录像和已有标定。** 采集输入包括 ZED 的 `camera.svo2`、机械臂的 `robot.mcap`、任务描述与设备信息，以及工作站事先测好的相机外参。导出脚本通过 ZED SDK 读取已经过双目校正的左右画面，把同一时刻的两张图左右并排写成 MP4，记录时间戳、相机内参和双目基线，并按相机序列号带上相机与机械臂基座之间的外参。[采集文件](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/README.md#L114) · [取出双目图像和时间戳](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/scripts/export_collected_episode.py#L99) · [导出相机外参](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/scripts/export_collected_episode.py#L209)
2. **按时间把画面和动作配对。** 给每一帧找时间戳最近的一条机器人记录，取出六个关节角，将夹爪开度归一化到 0～1，写成 DROID 格式的 `trajectory.h5`。这样，勺柄出现在某一帧时，就知道同一时刻机械臂是什么姿势、夹爪张开多少。这是 AIRBOT 自采数据进入主流程前的格式转换。已经按 DROID 格式导出的记录可以直接从 `--raw-data` 进入。[时间配对与轨迹导出](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/scripts/export_collected_episode.py#L185) · [主流程入口](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/run_pipeline.py#L592)
3. **确定从哪个机位看，拆出左右眼帧。** AIRBOT 的桌外只有一台双目相机，直接用它。有两台可用外部相机的 DROID 记录，默认由 VLM 根据若干帧挑选最容易看清目标与夹爪接触区域的机位。第 1 个 stage `visual_processing` 将并排视频拆成按帧编号的左图和右图，再把左图序列做成 SAM 3 使用的视频。[机位选择](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/raw_episode.py#L714) · [选机位的依据](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/camera_select_prompt.md#L16) · [拆帧与分割视频](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/orchestrator_prompt.md#L24)
4. **选物体、选帧、分割。** VLM 看抽样画面，识别要抓的勺子、托住勺子的盘子以及机械臂，并判断支撑关系。对勺子和盘子分别选择尽量早、物体看得清、遮挡少的关键帧。SAM 3 分出目标像素，程序检查掩码，必要时换帧或改提示词重试。到这里，SAM 3D Objects 收到的是**每个物体自己的一张 RGB 关键帧，以及同一帧上这个物体的掩码**。公开流程随后才运行 FoundationStereo，用双目深度恢复网格的真实尺寸。[视觉流程顺序](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/orchestrator_prompt.md#L45) · [关键帧标准](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/keyframe_select_prompt.md#L18) · [传给 SAM 3D 的输入](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/skills/mesh_recover.py#L148)

当前公开提交 `880389b` 中，AIRBOT 原始录制导出脚本引用的 `scripts.collected_episode_common` 模块缺失。本次未从 SVO2 和 MCAP 实跑导出。[导出脚本的依赖](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/scripts/export_collected_episode.py#L56)

### 静态背景为什么要补全？补的是什么？

看木勺放到盘旁桌面上的那一帧。勺柄占住了一小块画面，那一帧里看不到下面的桌面纹理。回放时勺子可以被拿走，桌面应该留在原处。如果把原图里的勺柄也存进静态背景，MuJoCo 里的勺子移走后，桌上还会留着一把勺子的影像。若只把勺柄所在的像素删掉，露出来的又会是一块空白。**背景补全要填的，就是前景移开后应该看见的那片环境。** [论文对背景遮挡区域的说明](https://arxiv.org/html/2607.19190v5#S3.SS2.SSS0.Px1.p1.1)

这片桌面如果在放下勺子之前拍到过，较早的帧就提供了真实纹理的参照。如果所有画面都挡住同一处，那里的具体木纹只能推测。论文交代了补全遮挡区域这个目标，未说明具体怎样选取其他帧、是否做跨帧拷贝或使用哪种图像修补模型。[论文的实现描述](https://arxiv.org/html/2607.19190v5#S3.SS2.SSS0.Px1.p1.1)

补全后，论文用 **3D Gaussian Splatting（3DGS）** 表示静态环境，并把它与录像的相机和仿真世界对齐。回放时，从同一机位分别渲染背景和 MuJoCo 前景，再按深度和前景透明度合成。勺子从桌面上拿走，露出的是背景里的桌面。如果是从盘里拿走，先露出的则是前景盘子的内表面。桌面能托住勺子，是因为 MuJoCo 另设了碰撞平面。[论文的合成顺序](https://arxiv.org/html/2607.19190v5#S3.SS2.SSS0.Px1.p1.1) · [桌面碰撞平面](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_scene_sim.py#L489)

公开版本 `880389b` 包含通用 3DGS 训练代码，但在刚体抓取主流程中未找到把前景去除、背景补全和静态 3DGS 训练串起来的调用。上述背景处理按论文描述记录。[刚体主流程](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/run_pipeline.py#L69) · [仓库中的通用 3DGS 训练代码](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/third_party/gaussian-splatting/train.py#L43)

## 场景是怎样重建的？

论文把场景分成**可交互的前景**和**可从不同机位渲染的静态背景**。以抓木勺为例，木勺、盘子和机械臂放进 MuJoCo，用来计算夹爪接触、盘子承托和物体运动。桌面纹理与远处环境用三维高斯（3DGS）表示，用来渲染背景画面。两层从同一机位渲染后，按深度合成。[论文原文 · Photorealistic rendering](https://arxiv.org/html/2607.19190v5#S3.SS2.SSS0.Px1.p1.1)

### 前景用三角网格表示可交互的物体

木勺是一个独立的仿真物体。视觉网格用顶点和三角面描述勺柄、勺头的表面。当前公开的 MuJoCo 抓取路径读取几何 OBJ，能取得原始 GLB 顶点颜色时，用其平均色渲染。MuJoCo 另用碰撞形状判断夹爪是否碰到它，并根据质量和接触更新它的位置与朝向。盘子即使一直没动，也可以因承托勺子而进入物理场景。机械臂使用已知机器人模型。[渲染颜色的来源](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_sysid/scene_config.py#L56) · [视觉网格与碰撞形状](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_scene_sim.py#L438)

1. **形状。** VLM 选清楚的视角和帧，SAM 3 分出目标像素。每个物体各有一组“关键帧 + 掩码”，SAM 3D Objects 据此推断三维表面并导出网格。视角里看不见的表面属于模型估计，网格还需要确定尺度。[逐物体重建](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/_toolkit/mesh_recover.py#L1)
2. **尺寸。** FoundationStereo 从左右图估计视差，用焦距和双目基线换算出以米计的深度。代码只取勺子掩码内的像素，用相机内参还原三维点。观测点云外包框的对角线除以网格外包框的对角线，得到缩放比例，再综合多帧估计。[深度换算](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/third_party/FoundationStereo/scripts/run_stereo_on_frames.py#L193) · [缩放比例](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/third_party/FoundationStereo/scripts/compute_mesh_scale.py#L76)
3. **摆放。** FoundationPose 将缩放后的网格对齐到 RGB 和深度观测，估计逐帧位置与朝向。已知的相机外参把这些位姿从相机坐标转换到机器人世界坐标。再利用“盘子支撑勺子”这样的关系修正朝向与高度。有第二外部机位时，还可用于修复漏掉或重建不佳的物体。[坐标转换](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_scene_sim.py#L245) · [支撑关系与高度修正](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_geometry_prior/apply.py#L176)
4. **物理交互。** 给物体配置质量和碰撞形状，载入机械臂、夹爪与录制的关节轨迹。动态抓取测试驱动机械臂，让 MuJoCo 计算接触和物体运动，记录勺子实际被抬高多少。默认流程会尝试不同的相对位置来校正抓取。[动态仿真](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_scene_sim.py#L595) · [抓取记录](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_sysid/grasp_sweep.py#L415)

#### 生成的网格怎样成为 MuJoCo 里能抓取的刚体？

SAM 3D 生成的是木勺的表面形状。要让夹爪能碰到它、推开它、把它夹起来，项目还要把这张网格装配成 MuJoCo 刚体。具体有四步。

1. **定尺寸与初始位姿。** 将 SAM 3D 的网格导出为 `visual.obj`。视觉网格和接触用的几何共用同一尺度，按跟踪并对齐后的初始位姿放置刚体。[网格导出](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/outputs.py#L203) · [尺度与位姿装配](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_scene_sim.py#L403)
2. **做碰撞几何。** 常规流程用 CoACD 把凹形网格近似成多个凸块，写入对象的 `collision/` 目录。例如若用单个凸包包住一个碗，碗口也会被包进去，物体看起来还没碰到底就可能发生接触。多个凸块可以更好地近似碗壁和凹槽。它们固定在同一个刚体上，一起运动。[碰撞准备](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_sysid/collision_prep.py#L4)
3. **赋质量、惯量和摩擦。** 质量可显式指定，也可用材质密度乘以缩放后的网格体积估算。代码将总质量平均分给碰撞块，由 MuJoCo 在编译时按各块形状和质量推算刚体惯量。接触使用配置的滑动、扭转和滚动摩擦系数，也有默认值。这些参数是仿真假设。[质量估计](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_physical_prior/apply.py#L158) · [碰撞块质量与摩擦](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_scene_sim.py#L452)
4. **给可动物体自由度，运行动态测试。** 一把可抓取的勺子作为一个 `body` 加上六自由度 `freejoint`，允许三维平移和旋转。固定支撑物可以参与碰撞并保持原位。测试时机械臂重放关节指令，MuJoCo 逐步求解接触，代码记录勺子的三维位移，以及位移最大时相对起点的高度变化。[刚体与自由关节](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_scene_sim.py#L423) · [动态抓取测试](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_sysid/skills/probe_grasp.py#L271)

### 背景用三维高斯表示环境的外观

“三维模型 + 静态贴图”容易混淆两种外观表示。勺子表面的木纹可以是贴在网格上的纹理，勺子转动时它跟着转。对于整个背景，论文先补全被前景遮住的区域，再用 3D Gaussian Splatting 把颜色和不透明度分布在三维空间里。这里“静态”指环境保持原位。相机横向移动时，近处的桌沿相对远处的墙会产生视差，渲染器据此生成新机位的画面。一张固定在画面后面的照片无法呈现这种视差。[论文分层渲染](https://arxiv.org/html/2607.19190v5#S3.SS2.SSS0.Px1.p1.1) · [高斯表示参数](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/third_party/gaussian-splatting/scene/gaussian_model.py#L103)

**只存在于 3DGS 背景中的物体，在这个项目里不可被机器人抓取、推动或碰撞。** 相机可以换角度观察它。以桌子为例，背景渲染出木纹，MuJoCo 中另设的碰撞平面负责托住勺子。[支撑平面](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_scene_sim.py#L490) · [论文分层渲染](https://arxiv.org/html/2607.19190v5#S3.SS2.SSS0.Px1.p1.1)

## 场景重建完了做什么？

### 机械臂在哪一步放进 MuJoCo？怎么回放轨迹？

木勺示范要复现的动作是从盘里取出勺子，再放到盘旁的桌面上。

1. **第 5 步 `scene_prep` 的前提是有现成的机械臂和夹爪模型，这一步确定基座放在哪里。** 仓库已提供 Franka Panda 配 Robotiq 2F-85、AIRBOT Play 配 G2 两套模型。换用新的机械臂时，需要提供对应的 MuJoCo 模型，并在 `RobotProfile` 中登记关节和夹爪的控制映射。视觉阶段会将 `robot` 从 SAM 3D 的网格重建列表中排除。抓木勺的 AIRBOT 例子默认以真机基座为世界坐标原点。采集时已经标定了相机和基座之间的位置与朝向，因此相机里估计出的勺子、盘子位姿可以换算到基座坐标系。第 5 步把基座的位置和朝向写入 `calibration.yaml`。[机器人模型配置](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_profile.py#L4) · [网格重建排除机器人](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/skills/mesh_recover.py#L81) · [基座默认位姿](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_sysid/skills/robot_base_align.py#L87) · [写入标定](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_sysid/calibrate.py#L161) · [物体坐标换算](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_scene_sim.py#L245)
2. **第 6 步 `grasp_optimization` 开始抓取回放时，才把机械臂装进这次回放的场景。** `probe_grasp` 用第 5 步的基座位姿创建 `RobotSceneSim`。它加载仓库自带的 `airbot_play_g2.xml`，里面已有六关节机械臂和 G2 夹爪，将模型固定到基座位置，再把勺子、盘子和桌面碰撞平面装进同一个 MuJoCo 场景。[创建仿真](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_sysid/skills/probe_grasp.py#L271) · [AIRBOT 模型](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_profile.py#L171) · [把机械臂装到基座](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_scene_sim.py#L386)
3. **在第 6 步里重放真机的关节轨迹。** 整理采集记录时，程序按时间戳给每帧画面配上 AIRBOT 的六个关节角和夹爪开合量。回放读取整理好的 `robot_traj.h5`，用第一帧初始化机械臂，再把插值后的关节和夹爪目标逐帧交给执行器，调用 `mj_step` 推进物理。勺子从盘里的初始位姿出发，每一帧的位置由仿真算出。夹爪合上后能否把它带出盘子，正是这次回放要检验的事。[采集数据配对](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/scripts/export_collected_episode.py#L200) · [读取轨迹](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_scene_sim.py#L172) · [动态回放](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_scene_sim.py#L595) · [论文木勺回放与真机画面对照](https://arxiv.org/html/2607.19190v5#S4.SS5.SSS0.Px1.p1.1)

### 为什么要用回放校正抓取位置？具体改了什么？

**因为重建出来的勺柄相对夹爪的位置可能有偏差。** 勺子的位置和朝向由 FoundationPose 从图像和深度估计，再用相机外参换算到机械臂基座坐标系。夹爪在哪里合拢，则由真机记录的关节角和机械臂模型决定。如果勺子的视觉位姿估得稍偏，或者相机到基座的标定有误差，仿真里勺柄和两指就可能错开。于是，同样的动作在真机上能夹住勺子，在仿真里却可能夹空。[视觉位姿估计](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/orchestrator_prompt.md#L29) · [相机到世界坐标的换算](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_scene_sim.py#L245) · [由关节指令计算夹爪位置](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_sysid/grasp_sweep.py#L179) · [论文中的抓取校正目的](https://arxiv.org/html/2607.19190v5#S3.SS1.p1.1)

**第 6 步的默认做法是固定真机录下的关节和夹爪指令，试几种物体的起始摆放。** 假设夹爪合拢时，仿真里的勺柄落在两指右侧。程序可以在下一次回放前把勺子和盘子一起向左挪，比如 1 厘米，然后从头重放。如果这次夹住了勺柄，说明这种摆放能让仿真复现这次接触。要断定最初的视觉重建恰好偏了 1 厘米，还需要独立测量真机上勺柄相对夹爪的位置。[场景物体一起平移](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_scene_sim.py#L267) · [逐帧执行关节指令](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_scene_sim.py#L595)

程序先按原始摆放回放一次，找到夹爪开始闭合的帧，用该帧的关节指令算出夹爪末端参考点的位置。然后默认从整个勺子表面采样 40 个点，各自计算平移量，使这个点在参考帧对准夹爪。每个平移量对应一次独立的完整回放。如果要调整高度，支撑平面也随之升降。[夹爪参考点](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_sysid/grasp_sweep.py#L179) · [采样与偏移计算](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_sysid/grasp_sweep.py#L525) · [支撑平面高度](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_scene_sim.py#L489)

`summary.yaml` 记录每次尝试的初始偏移和运动结果。判定用的是勺子**相对这一次回放起点**的最大三维位移，达到 5 厘米就标为 `grasped`。默认保留通过判定的回放视频，并在通过的样本中选位移最大的一个。勺子水平滑出 5 厘米也会通过，所以要确认它确实被夹起并放到盘旁，还要看回放里的动作。[位移阈值](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/grasp_probe.py#L39) · [位移计算](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/grasp_probe.py#L281) · [样本选择](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_sysid/grasp_sweep.py#L128) · [记录与视频](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_sysid/grasp_sweep.py#L394)

## 有了重建场景，作者用它做了什么？怎么验证它足够好？

公开的刚体抓取流程在抓取优化后结束。下面的回放评分、策略微调和真机对照是作者在论文里开展的实验。[公开主流程](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/run_pipeline.py#L69)

### 重建的场景能复现真机做过的事吗？

**有多少条成功？** AIRBOT 的木勺示范成功复现了“从盘里取出勺子，放到盘旁桌上”。批量实验用 Gemma 4 31B 转换 500 条 DROID 示范，其中 **242 条成功（48.4%），28 条部分成功，230 条失败**。分母包括中途停掉的记录。[木勺实机示例](https://arxiv.org/html/2607.19190v5#S4.SS5.SSS0.Px1.p1.1) · [DROID-500 抽样](https://arxiv.org/html/2607.19190v5#S4.SS2.p1.1) · [批量结果](https://arxiv.org/html/2607.19190v5#S4.SS2.SSS0.Px1.p1.1)

**怎么判定复现成功？** 每条示范从抓取搜索中筛出最多 5 个有回放视频且运动指标合格的候选。三位 VLM 评委对照真机与仿真的四个时刻（开始、中间两帧、结束），核对目标物体、最终位置、动作和夹爪最终位置。只要一位评委给任一候选至少 8/10，该条就算成功。最高 7 分算部分成功，最高 6 分及以下或没有有效评分计入失败。比如，只把木勺推开 5 厘米可能通过程序的位移筛选，但评委仍会看到取放动作或落点不对。[评分规则](https://arxiv.org/html/2607.19190v5#S4.SS1.SSS0.Px1.p1.1) · [抓取探测的位移阈值](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/grasp_probe.py#L39)

**画面和物体位姿有多准？** 有 **349 条**记录产出了可评测结果。全帧图像相似度平均为 PSNR 14.069 dB、SSIM 0.650。物体位姿轨迹误差 ADD-S（按模型点到最近参考点的距离计）平均为 **107 毫米**，即这个子集平均约 10.7 厘米。[指标定义](https://arxiv.org/html/2607.19190v5#S4.SS1.SSS0.Px2.p1.1) · [指标结果](https://arxiv.org/html/2607.19190v5#S4.SS2.SSS0.Px1.p1.1)

**哪些情况容易失败？物理参数验证过吗？** 作者观察到漏掉目标、把两个物体合成一张网格，以及初始位置、尺寸或朝向有偏差而夹空。每个物体只有有限的交互观测，质量、摩擦等参数缺少逐项的独立验证。[失败案例](https://arxiv.org/html/2607.19190v5#S4.SS2.SSS0.Px3.p1.1) · [论文局限](https://arxiv.org/html/2607.19190v5#S5.p2.1)

### 仿真增强数据能用来训练机器人吗？

**训练数据怎么来？** 图 6 右侧展示了同一示范增强前后的样子。作者挪动物体并用逆运动学重新计算机械臂轨迹，也可以换一个经过验证的抓取点、更换背景或移动相机。每个变体都重新仿真和渲染，输出同步的外部与腕部相机画面、机械臂与夹爪状态、动作指令。作者用这些示范微调在 DROID 上预训练的 **π₀.₅**。[数据增强方法](https://arxiv.org/html/2607.19190v5#S4.SS5.SSS0.Px2.p1.1) · [图 6](https://arxiv.org/html/2607.19190v5#S4.F6)

**测试时策略怎么操作？用的是增强前的原场景吗？** 图 6 左侧的 π₀.₅ 看当前两路相机画面、机器人状态和任务指令，预测一段关节动作。MuJoCo 执行完这段动作，把新观测送回策略。论文只说这次闭环测试发生在一个重建场景，物体按抓取优化得到的位姿初始化。左侧测试是否用了右侧的原场景、训练场景和测试场景如何划分，文中都没有交代。[闭环执行方式](https://arxiv.org/html/2607.19190v5#S4.SS5.SSS0.Px2.p2.1) · [图 6 图注](https://arxiv.org/html/2607.19190v5#S4.F6)

**测了多少回，成功率多少？增强带来多少提升？** 图 6 左侧的初始、抓起、投放是**同一次成功执行**的三个时刻。论文 v5 没有报告 π₀.₅ 一共测了多少回、成功几回，也没有给出有无增强数据时的成功率对照。这项实验展示了成功案例，重复执行的成功概率和增强带来的收益仍未知。[实验原文](https://arxiv.org/html/2607.19190v5#S4.SS5.SSS0.Px2.p2.1) · [图 6](https://arxiv.org/html/2607.19190v5#S4.F6)

### 仿真里测出的策略表现，能预判真机表现吗？

**这组数据从哪来？** 作者在真实机械臂和实物桌面环境里运行策略，测试六个留出的取放任务，又在每个任务对应的重建场景中运行同一个策略。因此，每个任务的真机成功率来自实际操作。DROID-500 的 500 条已有录像用于前面的示范回放评分。关于硬件，图 7 上半部分明确写了作者自建的 AIRBOT Play + G2 夹爪 + 一台外部 ZED 2i，用于遥操作采集抓木勺示范。下半部分展示六任务中的两个例子，图注和评测正文都没有单独列出这组测试的机械臂型号。[六任务评测设置](https://arxiv.org/html/2607.19190v5#S4.SS5.SSS0.Px3.p1.1) · [图 7 上、下两组实验](https://arxiv.org/html/2607.19190v5#S4.F7) · [木勺采集台配置](https://arxiv.org/html/2607.19190v5#S4.SS5.SSS0.Px1.p1.1)

**测的是哪个策略？怎么对照？** 作者使用一个**只用真实示范微调的 π₀ 策略**。在真机和对应仿真里，策略都根据各自环境的观测决定下一段动作。如果夹爪碰偏、物体滑走，这个偏差会出现在策略下一次看到的画面里，进而影响任务结果。[闭环评测设计](https://arxiv.org/html/2607.19190v5#S4.SS5.SSS0.Px3.p2.1)

**六个任务的结果有多一致？** 每个任务得到一对成功率，一项来自仿真，一项来自真机。六对数据的 Pearson 相关系数为 **r = 0.920，p = 0.009**。在这六个任务上，真机做得好的任务，策略在仿真里通常也做得好。单个任务在两边的绝对成功率仍有差别。[六任务结果与图 7](https://arxiv.org/html/2607.19190v5#S4.SS5.SSS0.Px3.p3.1)

### 除了刚体抓取，还验证过哪些场景？

作者也试了绳、布等可变形物体以及 Unitree G1 人形动作。图 5 将真实视频与模拟形变、参考动作与模拟动作分别并排展示，供读者观察形变、姿态和动作阶段是否相符。这里报告的是定性对照。[其他场景与图 5](https://arxiv.org/html/2607.19190v5#S4.SS4.p1.1)

## 额外思考

### 标题里的「Agentic」体现在哪里？除了比较 sim 和 real，agent 还做了什么？

**最能说明问题的是勺子分割失败时会发生什么。** 假设 SAM 3 把盘沿也圈进了木勺。视觉 agent 调用分割工具时，VLM 先选一帧能看清勺柄的画面，给出描述目标的词和候选框。SAM 3 返回掩码后，VLM 检查圈中的物体。如果这一轮的候选都不合格，程序进入第二轮，让模型在主视角另选一帧，有第二台外部相机时也尝试另一视角，再调用 SAM 3。选中的图像和掩码随后送给 SAM 3D，直接影响最后生成的是怎样一把勺子。**这里一次看图判断改变了下一次工具调用的输入。** 重试条件和最多两轮的预算由 Python 控制。[视觉 agent 绑定工具](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/orchestrator.py#L417) · [分割、检查与重试](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/segment_controller.py#L3) · [掩码如何进入三维重建](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/skills/mesh_recover.py#L148)

| 还要替人做哪个决定？ | 这个决定怎样改变仿真？ |
| --- | --- |
| **谁要被抓，谁在支撑它？** VLM 从画面识别操作对象，并给出“盘子托着勺子，桌面托着盘子”的支撑关系。 | 抓取测试用勺子作为目标。几何程序按支撑关系从下往上摆物体，为每个物体生成候选朝向，由 VLM 对照画面选取，程序再应用对应的朝向和高度修正。[抓取目标选择](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/pickup_objects.py#L1) · [支撑关系](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/support_tree_prompt.md#L3) · [朝向和高度修正](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_geometry_prior/apply.py#L176) |
| **这把勺子像什么材质？** VLM 看物体外观，判断更像木材还是其他材料。 | “木材”这个判断决定程序查哪一项密度，再乘以按实际尺寸缩放的网格体积，得到 MuJoCo 使用的质量估计。[材质判断与密度表](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_physical_prior/material_classify.py#L1) · [质量计算](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_physical_prior/apply.py#L158) |
| **发现重建有问题，哪个结果值得留下？** 在有两个外部机位的记录里，程序可用第二视角重新建模。 | 对两边都重建出的可疑物体，VLM 对照实拍画面选出较好的版本。如果第二视角胜出，代码实际替换该物体的网格、尺度和位姿。这个判断会修改交付的场景。论文最后给回放打分的三位 VLM 评委另用于统计复现率。[跨视角修复](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/scene_view_repair.py#L5) · [论文评测规则](https://arxiv.org/html/2607.19190v5#S4.SS1.SSS0.Px1.p1.1) |

**agent 能决定到哪一层？** 公开代码按固定顺序执行六个 stage。局部任务里，模型可以选对象、选帧、调用工具、判断结果是否可用。SAM 3D、FoundationStereo、FoundationPose 分别计算网格、深度和物体位姿，MuJoCo 计算接触和运动。连抓取位置的校正，默认也由程序采样并回放。将抓取策略设为 `loop` 后，VLM 才会在该环节根据诊断视图建议下一轮怎样平移场景。[主流程](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/run_pipeline.py#L532) · [视觉工具分工](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/orchestrator_prompt.md#L24) · [默认抓取配置](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agent_configs/config_anthropic_opus47.yaml#L225) · [可选的平移决策](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_sysid/grasp_loop.py#L391)

**这些判断贡献了多少成功率？** 论文让通用 agent 在三个此前由完整流程成功转换的案例上从头尝试，结果是 0/3 交付可运行场景。这项对照同时移除了专用 stage、工具和工作流程。要单独量化“让 VLM 选帧”或“让 VLM 审查掩码”的贡献，还缺在相同工具和相同示范上逐项替换这些判断的实验。[论文对照实验](https://arxiv.org/html/2607.19190v5#S4.SS3.SSS0.Px1.p1.1)

## GPT-6 Astra 能直接接手哪些工作？

截至 2026-12-14，这里讨论的是 9 月 3 日发布的原版 `gpt-6-astra`。它接受文字和多张图像，输出文本，支持结构化输出与函数调用。对一段 ZED 录像，应用先抽帧、附上机位和帧号。模型可以返回物体清单、轮廓坐标或工具调用，应用负责把多边形变成像素掩码、执行代码和运行仿真。[官方模型卡](https://developers.openai.com/api/docs/models/gpt-6-astra) · [图像输入指南](https://developers.openai.com/api/docs/guides/images-vision) · [函数调用机制](https://developers.openai.com/api/docs/guides/function-calling)

### 哪些工作值得让 Astra 接手，怎么试？

下面五项都是本项目待做的对照。表里的分数来自外部研究；GPT-6 × Blender 一项是新增的工具组合设想，尚无本项目的实测结果。每项先固定其他环节，再比较被替换的部分。

| 项目里的工作 | 目前的判断与依据 | 怎么做对照 | 看什么结果 |
| --- | --- | --- | --- |
| 选机位、关键帧、抓取目标，审核掩码 | **可直接换 VLM。** 现有接口已经接收图片，返回帧号、对象或审核意见。[选帧接口](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/keyframe_select.py#L114) | 对同一批录像给出相同候选帧和提示词，只换成 Astra。 | 是否选对物体、选中无遮挡的帧，是否发现掩码误含盘沿。 |
| 画出关键帧上的木勺轮廓 | **优先试单帧。** 单图分割得分为 Astra 81.3、参考方法 77.0（gIoU）。视频分割为 84.5、91.0（J&F）。[评测表 1](https://arxiv.org/html/2609.35718v1#S1.T1) | 固定同一关键帧，分别将 SAM 3 的掩码和 Astra 多边形生成的掩码送给 SAM 3D。 | 与人工轮廓的重叠率、细勺柄是否完整，以及原轨迹能否把勺子从盘里夹起并放到桌上。 |
| 诊断抓取失败，调用工具修场景 | **值得试合并。** RoboSimStudio 展示了 coding agent 借助仿真工具搭建擦拭任务的实例。[擦拭实验](https://arxiv.org/html/2610.18835v2#S4.SS3.p1.1) | 取相同的失败回放，两组都用 Astra、同一套工具和重试预算，一组沿用分步判断，一组让一个 agent 连续诊断和修复。 | 修成了多少条完整取放，平均用了几次工具调用、多少时间和费用。 |
| 算勺子该挪几毫米，验证夹爪接触 | **让求解器算位姿，试由 Astra 审核。** 室内位姿实验中，Astra 四轮消除 32% 的注入误差，求解器消除 73%，加 agent 审核达到 76%。[位姿实验](https://arxiv.org/html/2612.15487v1#S5.SS4.SSS0.Px1) | 给勺子施加已知平移或转角，对比 Astra 独自修正、求解器修正、求解器加 Astra 审核。三组均用 MuJoCo 重放同一轨迹。 | 还差多少毫米或多少度，夹爪是把勺子抬离盘子，还是只把它推开。 |
| 生成或修复三维资产：GPT-6 × Blender | **值得单独试的建模路线。** GPT-6 可通过 Python 或工具接口操作 Blender，编辑网格并查看渲染；能否恢复适合抓取的真实形状，仍需实验。 | 第一组用原 SAM 3D 网格，第二组由 GPT-6 在 Blender 中修复该网格；另设从参考图建模的一组，单独检验替代 SAM 3D 的可能性。固定相机、尺度依据、轨迹及下游优化预算。 | 未参与修改的视角是否吻合、勺柄宽厚和勺面凹陷是否合理、碰撞几何是否可用，以及完整取放成功率、时间和费用。 |

**如果先做一个，选关键帧木勺分割。** 只需要替换传给 SAM 3D 的一张掩码，就可以同时检查轮廓和最终取放。即使掩码分数提高，也能从回放看出这点改进有没有传到抓取结果。[SAM 3D 的输入](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/skills/mesh_recover.py#L148)

### 哪些工作可以直接交给 Astra？

- **选对象、选机位、选关键帧，审核已有结果。** 给它带帧号的多视角画面和任务说明，可以让它选出木勺、托住木勺的盘子、勺柄清楚的那一帧，并给出勺子的候选框。SAM 3 返回掩码后，再让它看叠加图，判断有没有把盘沿圈进去。也可以让它看渲染候选，选朝向或建议换视角重建。材质类别可由模型提议，质量仍由密度和体积估算。这些任务的输入输出与现有 VLM 接口匹配，Astra 在这个仓库的正确率还有待测量。[仓库的选帧接口](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/keyframe_select.py#L114) · [掩码审查与重试](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/segment_controller.py#L3) · [跨视角选择](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/scene_view_repair.py#L5)
- **清晰关键帧的实例分割值得直接试。** 在 *Hard Vision, Easy Vision* 的评测中，Astra 的单图分割得分为 **81.3 gIoU**，该项参考方法 SAM 3 Agent 为 **77.0**。论文描述了一种可在这里试的接口，让模型输出多边形顶点，再栅格化为掩码。这样就能把“这一帧的勺柄轮廓”交给下游 SAM 3D。连续视频是另一项测试。同一论文表 1 的视频分割为 **84.5 对 91.0（J&F）**。本项目需要勺子在夹爪遮挡前后仍对应同一物体，因此应单独测试整段掩码质量。[视觉评测表 1](https://arxiv.org/html/2609.35718v1#S1.T1) · [指标和参考方法](https://arxiv.org/html/2609.35718v1#S8.T2) · [掩码如何生成](https://arxiv.org/html/2609.35718v1#S8.p2.1)

### 更值得尝试合并的是哪部分？

**让同一个 agent 负责一次失败后的诊断和修复。** 例如回放里夹爪擦过了勺柄，给 Astra 看真机与仿真的对应帧、掩码叠加图和 MuJoCo 接触记录。它可以提出“检查勺柄轮廓”“从另一机位重估位姿”或“试一个初始位置偏移”，调用相应工具，读回结果，再决定保留哪次修改。这种方式可能把选帧、掩码审核、跨视角比较和部分抓取诊断合在同一段对话里。第二轮需要等第一轮的真实工具结果，重试上限以及什么算成功仍可以写成明确规则。原仓库默认的抓取位移搜索已经可以自动执行，不消耗 VLM 调用。[分割控制器](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/segment_controller.py#L3) · [默认抓取搜索](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_sysid/grasp_sweep.py#L3)

已经有接近这个设想的实物案例。*RoboSimStudio* 给两种 coding agent 同一段双臂用海绵擦拭横杆的手机视频，其中之一是 Codex 中的 GPT-6 Astra。两者各自在约一小时内借助已有仿真工具搭出了任务。随后实机测试发现横杆支座会被推走，原仿真却把支座固定住了。论文展示了 coding agent 根据失败反馈把约束改成可动刚体，再运行仿真验证。这个案例支持让 agent 编辑场景的物理假设、调用求解器查错。它是一项擦拭任务，论文没有把后面每次修复都归于 Astra。[实验设置](https://arxiv.org/html/2610.18835v2#S4.SS3.p1.1) · [支座修复](https://arxiv.org/html/2610.18835v2#S4.SS3.p3.1)

### 哪些结果仍需要几何和物理工具？

让模型指出“勺柄偏右”和给出“应该平移多少毫米”需要不同的证据。*AHa-3D* 在 **48 张合成室内图像**中人为扰动物体位姿。Astra 看轮廓反馈，自己改四轮，消除了 **32%** 的注入误差。在提供准确深度等实验条件下，位姿求解器消除了 **73%**，再让 agent 审核求解结果达到 **76%**。这是室内物体位姿实验，数值不能直接套到机械臂抓取上。对本项目，较有依据的方案是让 Astra 选择要修的物体、审核拟合后的结果，由双目深度、相机标定和位姿求解给出尺度与位姿，再让 MuJoCo 按真实关节轨迹计算碰撞、滑动和抬升。[位姿消融](https://arxiv.org/html/2612.15487v1#S5.SS4.SSS0.Px1) · [深度与输入条件](https://arxiv.org/html/2612.15487v1#A3.SS6.SSS0.Px3) · [仓库的尺度计算](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/third_party/FoundationStereo/scripts/compute_mesh_scale.py#L76)

同理，Astra 可以写 MJCF/Blender 场景程序，或让图像工具生成一块视觉上合理的桌面补全候选。要交付可抓取的勺子、能从新机位正确渲染的背景，还需要检验三维表面、跨视角一致性和接触。现有证据支持继续使用 SAM 3D、FoundationStereo、FoundationPose、机械臂模型和 MuJoCo，允许 agent 调用或更换具体工具。本次检索没有找到原版 Astra 在本仓库 DROID-500 上跑过完整转换的公开成绩。原论文通用 agent 的三个案例测的是 Gemma。[单图生成场景的 Astra 对照](https://arxiv.org/html/2612.15487v1#A3.SS4) · [多视角重建的测量差距](https://arxiv.org/html/2609.35718v1#S5.p3.1) · [原项目的对照实验](https://arxiv.org/html/2607.19190v5#S4.SS3.SSS0.Px1.p1.1)

### GPT-6 × Blender 能把建模和场景修复接过去吗？

**这个组合值得独立考虑，因为它让模型能直接修改三维资产。** 以木勺为例，可以让 GPT-6 看实拍参考图和当前重建的渲染图，通过 Blender 的 Python 接口或工具调用修改网格，再渲染检查。一次候选修改可以是补全断掉的勺柄、调整过厚的柄部，或修复缺失的勺面凹陷。模型提出并编写操作，Blender 执行几何编辑和渲染；比较结果后再决定保留哪次修改。这是拟议方案，本次没有执行 Blender 建模或验证 GPT-6 的修复效果。

**它可能接手到哪一步？可以分成三种实验。** 最小改动是保留 SAM 3D 的初始网格，只增加 Blender 修复。再进一步，让 GPT-6 根据参考图在 Blender 中程序化建模，或选择现成资产后调整尺寸和形状，作为 SAM 3D 的替代候选。第三种是调整整个场景的物体摆放、材质、灯光和背景，用已标定相机渲染，与实拍对照。桌面等规则结构可以先试程序化建模；木勺的细柄、凹面和遮挡部分则需要专门检验。背景也可尝试网格加材质，但它与论文的静态 3DGS 是不同表示，需要比较新视角下的效果。上述三种实验应分开做，才能判断收益来自资产修复、重新建模还是场景外观调整。

**怎么接回这个 repo？** 让 Blender 导出物体网格，再接入现有的物体尺度、姿态和场景说明。当前管线给下游的视觉网格统一为 OBJ，`manifest.yaml` 另行引用尺度和 FoundationPose 位姿。因此，导出时需要明确单位、局部原点和坐标轴，避免重复缩放；如果改变了局部坐标系，就要同步转换姿态或重新估计。修改形状后，也应重新生成碰撞几何，并重新检查依赖体积的质量估计。最后加载既有机械臂模型，在 MuJoCo 中回放真实轨迹。[网格输出约定](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/outputs.py#L195) · [尺度、姿态和物理字段](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/outputs.py#L309)

**怎样证明它做得更好？** 固定相机标定和尺度依据，留出部分视角或帧用于检查，避免模型只把一张渲染图调得像实拍。先比较原始网格与 Blender 修复网格，在相同轨迹和相同位置校正预算下，检查夹爪能否夹住勺柄、抬离盘子并完成放置；同时记录几何误差、穿透和滑落。当前代码的默认 `grasped` 判断允许物体位移达到阈值就算通过，因此这里必须额外区分“被推开”和“完成取放”。若几何更准确，回放表现却没有提高，也需要保留这个结果。

这条路线扩大了值得探索的替代范围：GPT-6 可以通过 Blender 参与资产生成和修改，后续再用几何测量与 MuJoCo 验证。**已有的 VLM 判断、SAM 3D 初始建模、人工资产修复，都可以分别成为替换对象。** 当前没有证据证明 GPT-6 × Blender 已在本项目替代整条重建流程，表格将它列为待验证的实验方向。

### 它能自己控制仿真机械臂吗？

这在下游策略评测中也值得试。RoboDojo 的一项外部研究让冻结的 Astra 根据观测给出可执行的运动目标，经固定程序处理后驱动机器人。42 个仿真任务、每个 50 回，共 **2,100 回，平均完整任务成功率 22.48%**。这是有试验次数和成功率的独立策略实验，测的是 Astra 作为控制策略的表现。对本项目，先用真机关节轨迹检验场景是否复现了原示范，再在同一场景单独评测 Astra 控制的机械臂，两组结果才各自有明确的含义。[RoboDojo 实验](https://arxiv.org/abs/2609.24170v3) · [本项目的真实轨迹回放](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_scene_sim.py#L595)

### 怎么知道原有模块真的可以删？

在相同 DROID 示范和相同回放预算下，先只把原有 VLM 调用换成 Astra，再分别试“一个 agent 合并多个判断”和“Astra 生成关键帧掩码”。每次只改一件事，纳入原流程失败过的示范。除了用独立评委按原规则检查目标、动作和落点，还要看细勺柄等小目标的掩码重叠率、物体位姿误差、每条耗时和调用费用。这样可以区分成功率的改变来自更强的模型、流程合并，还是分割器替换。以上是对照实验设计，本次未运行 Astra。[原论文的同批次 backend 对照](https://arxiv.org/html/2607.19190v5#S4.SS3.p1.1) · [回放评分办法](https://arxiv.org/html/2607.19190v5#S4.SS1.SSS0.Px1.p1.1)

接入也有两个现成差异。旧 YAML 给若干 VLM 调用传了 `temperature: 0.0`，Astra 的发布说明要求省略自定义温度，用工具调用时使用 Responses API。仓库的选帧路径默认还把图像长边缩到 1024 像素。要检验细勺柄的轮廓，可以传原图裁剪并保留坐标映射。否则模型收到的画面可能已经丢失细节。[API 发布记录](https://developers.openai.com/api/docs/changelog#:~:text=GPT-6%20Astra%20does%20not%20support%20custom) · [现有温度配置](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agent_configs/config_openai_gpt55.yaml#L65) · [图像缩放](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agent_configs/images.py#L13)

本页核对了原论文 v5、公开源码 `880389b`、Astra 的官方 API 文档及后续研究。文中数字均注明实验出处。
