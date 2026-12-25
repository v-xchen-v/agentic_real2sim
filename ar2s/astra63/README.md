# Astra 可选路径：CP1 场景、CP2 首次回放与 CP3 反馈校正

[新实验入口](../../docs/pipeline-refactoring/03-workflow.md#r13)从已有 CP1 重建或复用 CP2，接续摩擦扫描、发布与位移搜索。[固定样例脚本](../../scripts/astra_sample.md)可单独重跑 CP2、重放已选 c008 或打开结果页。

检查点边界：[CP1 / CP2 / CP3](../../docs/astra-checkpoints.md)。CP2 截止 M7 静态背景；原 CP2-M8/M9 现归 CP3-M1/M2，历史实验包仍保留原路径与编号。

本文详细说明 **CP1-M1 观测准备**；[CP1-M2 场景理解与目标定义](scene_spec.md)读取这些观测，调用 Astra 并输出可审阅的 `SceneSpec`。编号只覆盖检查点 1 之前的流程，新增入口均不改动原 AR2S 默认流程。

[CP1-M3 测量说明](measurements.md)记录当前默认的 Astra 逐时刻估计：每个时间组独立看双机位双目图，按证据和参考尺寸的 15% 差异筛选，再逐尺寸取中位数；位置、平面与稀疏深度只取初始时刻。输出为待验证的建模初始参数。历史联合调用与 OpenCV 几何候选保留为显式可选路径。

[CP1-M4 建模说明](scene_builder.md)记录 Astra 参数方案、Blender 米制网格与场景、初始位姿拟合和标定相机；另有可选的初始实拍投影顶点取色。M4 已生成本例候选，未知尺寸保持建模假设，M5 已实现双视角审阅与局部修正，M6 已完成导出和技术验证。

[CP1-M5 对照修正](refinement.md)管理有限轮次的双视角审阅、约束校验、M4 局部修改与候选选择。首轮实验修正了碗下部轮廓，随后因证据不足停止；没有将模型审阅或轮廓分数当作 CP1 验收。

M5 新运行默认将中性几何与实际外观分开审阅，历史实验重放保留原模式。[中性审阅样例](../../samples/droid_one_rpl/cp1_m5_refinement/neutral_geometry/README.md)从已选候选继续，仍因实拍透明碗边界不清而停止，没有追加修改；原场景材质与几何保持不变。

[CP1-M6 导出与验证](checkpoint.md)不调用模型，导出可搬移的场景包，重新打开两份 Blend 检查实际资产、相机和支撑并渲染。[样例场景包](../../samples/droid_one_rpl/cp1_m6_checkpoint/README.md)技术验证通过，独立几何验收仍未完成，CP1 状态为 `not_accepted`，未成为 MuJoCo 动态仿真成品。

[CP2-M1 输入与回放约定](replay_inputs.md)已实现并对本例运行：固定 CP1、已有机器人、动作目标和真实时间轴，交付 [sample 输入包](../../samples/droid_one_rpl/cp2_m1_replay_inputs/README.md)。286 行中有 270 条有效命令，声明回放时长 20.475 秒；尚未执行 MuJoCo 动态回放。CP2 后续模块继续独立编号，不改变原方法。

[CP2-M2 碰撞资产与物理先验](physics_assets.md)已实现并运行，交付 [sample](../../samples/droid_one_rpl/cp2_m2_physics_assets/README.md)：凸碰撞分片、显式质量/摩擦假设、惯量、MuJoCo 接触与局部落入检查。1,042 个探针检查通过，机器人任务回放尚未执行。后续装配见 CP2-M3。

[CP2-M3 机器人与场景装配](sim_scene.md)已运行并交付 [sample](../../samples/droid_one_rpl/cp2_m3_sim_scene/README.md)：已有 Panda＋Robotiq、M2 动态物体/支撑、两机位相机、初态 keyframe、按名称绑定的原生时间控制接口及 real / sim 静态页。M3 本身不执行动力学时间步，后续检查见 M4。

[CP2-M4 回放前检查](preflight.md)已运行并交付 [sample](../../samples/droid_one_rpl/cp2_m4_preflight/README.md)：完整场景静置、局部关节/夹爪控制、混合接触、全部观测 FK 与时间检查通过，生成双机位运动学叠加页。可以进入带明确假设的 M5 首次回放；实拍对齐精度、硬件与真实控制器仍未独立验证。

[CP2-M5 首次动态回放](dynamic_replay.md)已运行并交付 [sample](../../samples/droid_one_rpl/cp2_m5_dynamic_replay/README.md)：原初态下完整执行 20.475 秒，40,950 个物理步，无警告，保存全部状态与接触。罐发生约 7.4 cm 位移及约 91° 旋转，未记录到罐—碗接触；保留首次结果。目标跟踪误差单独报告，任务事件和 real / sim 同步视频待 M6。

[CP2-M6 视频与事件诊断](replay_review.md)已运行并交付 [sample](../../samples/droid_one_rpl/cp2_m6_replay_review/README.md)：双机位同步 real / sim MP4 和交互页面，逐帧来源、事件与几何/接触依据。结果为罐子侧倒、未入碗；CP2 首次基线与诊断材料已交付，真实图像/物理精度仍未独立验收。M6 不新增物理 rollout。

## CP1-M1 观测准备

独立可选入口，不改变原 AR2S pipeline 或默认模型。M1 不调用 Astra，也不依赖 Blender、ZED SDK 或 API key。依赖 `numpy`、`opencv-python`（headless 版本也可）和 `h5py`；这些包已在本次数据准备环境中可用。

从仓库根目录运行：

```bash
python -m ar2s.astra63.observations \
  --sample samples/droid_one_rpl/prepared_episode \
  --output outputs/astra63_droid_checkpoint1/astra/m1_run01
```

`--output` 必须是新目录，且不能位于 sample 内。程序先验证输入，在临时目录生成全部产物，成功后发布完整目录；失败时清理自己生成的临时目录。sample 全程只读，运行产物不进入 Git。

## 观测包是什么？

观测包就是图片及描述其来源/对应关系的 JSON。每张图可追溯到 episode、相机、左右眼、视频帧号、H5 行、时间戳、标定和源文件哈希。缩略图还保存缩放坐标变换，因此模型选中的图像区域可以映射回原图供后续测量使用。

M1 的输入为已准备的 DROID sample：`SHA256SUMS`、`preparation_provenance.json`、一份 `metadata_*.json`、一份 `*_cameras.json`、`trajectory.h5`，以及 ext1/ext2 对应的 MP4、K 和时间 CSV。它不是原始 SVO 下载/解码入口，也不接受缺少时间侧文件的任意视频。

输出如下：

```text
m1_run01/
├── observations.json       所有帧的来源、时间、标定、图像路径/哈希和检查结果
├── model_inputs.json       拟送给 M2 的有序左眼预览、文字标签和坐标映射
├── contact_sheet.jpg       所选两机位画面按时间排列的人工检查预览
├── frames/
│   ├── ext1/{left,right}/frame_000000.png …
│   └── ext2/{left,right}/frame_000000.png …
└── previews/               所选左眼帧的 JPEG 缩略图
```

所有输出图片均为真实文件。JSON 中图片路径相对观测包根目录；`source.sample_root_relative_to_bundle` 指向原 sample，用于复查原视频/H5 等源文件。图片和标准化标定随包保存；若要在另一台机器访问原始源文件，需同时保留 sample 或更新其路径引用。

仓库另存 [cp1_m1_observations](../../samples/droid_one_rpl/cp1_m1_observations/README.md)，包含本次 16 张预览、拼图和相对路径 manifest。它是可直接 checkout 的精简参考；本机完整包另存该目录下的 `full/`，被 Git 忽略。本参考的 schema 为 `ar2s.astra63.m1_reference.v1`，其 `manifest.images` 自带标签、源帧和时间信息，不依赖完整运行目录。

## 默认选哪些帧？

全量解码两段视频，拆出并保存**所有帧的原分辨率左右眼 PNG**。本 sample 为 284 帧 × 两机位 × 两眼，共 1,136 张 PNG。这里保留的是解码后像素，没有声称恢复 MP4 压缩前的原始传感器数据。

供 M2 阅读的输入单独选择：默认以 ext1 为参考，在 H5 `estimated_capture` 时间范围内均匀选 8 个时刻，包含开始和结束；再为每个时刻寻找 ext2 中时间最近的帧，平局取更早一帧。它不是均匀取 8 个帧号，也不保证两个机位使用相同帧号。若片段太短或映射重复，实际参考帧数可能小于请求数；实际选择记录在 manifest 中。

每组提供两个左眼预览，共默认 16 张。右眼完整图用于后续双目测量。预览默认宽度上限 640 像素、不放大、保持比例，sample 的预览为 640×360。图像标签含相机角色、序列号、左右眼、原视频帧号和相对估计采集时间。

可显式改变选择，不修改原 sample：

```bash
python -m ar2s.astra63.observations \
  --output outputs/astra63_droid_checkpoint1/astra/m1_selected \
  --reference-camera ext1 --frames 0 94 188 283 --preview-width 960
```

`--frames` 和 `--num-frames` 互斥。它们只控制给 M2 的预览选择，完整四路 PNG 仍全部导出。`model_inputs.json` 标记为 `proposed_inputs_not_sent_to_model`，不是 API 调用日志；真正送入模型的内容应由 M2 另行记录。

## 时间与坐标约定

- `video_time_seconds`：MP4 的标称播放时间，不是实际演示时间。本 sample 的视频约 4.73 秒，采集跨度约 20.20 秒。
- `estimated_capture_ms`：H5 估计采集时间；M1 以其进行跨机位匹配。相对时间统一减去参考相机首帧的此时间，不能分别归零后假装两机位同时开始。
- `estimated_capture_camera_relative_seconds`：原 CSV `capture_relative_seconds`，相对该机位自己的首帧。该字段源于 H5 estimated_capture，不是 SVO 时间。
- `svo_timestamp_ns`：SVO 时间，接近 H5 frame_received；以十进制字符串存储，避免 JavaScript 等消费者丢失纳秒整数精度。`svo_relative_seconds` 使用参考相机首帧的 SVO 时间为共同原点。
- 每个选择组分别记录 ext2−ext1 的 estimated_capture 时间差和 SVO 时间差。最近时间匹配不等于验证了曝光同步，不能当作运动物体的严格同步多视角观测。

内参对应原分辨率左眼；外参保留 world→left-camera 的方向和米制平移，未转换成 Blender 相机坐标或重新估计。右眼 K 和外参没有由准备好的文件直接提供，因此不编造它们；保留双目基线供后续测量工具使用。

完整眼图只做左右半图裁剪，不缩放。每台相机的 `pixel_transform_sbs_from_eye` 给出眼图到并排原视频的像素变换。左眼预览按 OpenCV resize 的像素中心约定记录：`u' = (u + 0.5) × sx - 0.5`，同理处理 v。manifest 同时保存变换、逆变换及 `K_preview = A × K_left`。后续几何优先使用原分辨率眼图与原 K；不要给缩略图错误地配上原 K。

## 已检查和仍未检查的内容

程序检查全体 sample 哈希、所需文件身份、视频完整解码与 CSV 帧数一致、CSV/H5 时间逐项一致、帧号连续、时间单调、相机矩阵合法，以及原动作行与导出图像的对应。动作没有图像的行单独列出，本 sample 为每机位的 284、285 行；不裁动作、不补图像。

M1 不识别任务对象、不选择最终 `t_init`、不验证遮挡或外参投影精度，也不生成深度/网格。frame 0 仍是待检查候选。矩阵合法不代表物理标定准确；全量图片保存和 API 能收图也不代表场景理解已经完成。

测试：

```bash
python -m unittest discover -s tests -p test_astra_observations.py -v
```

测试使用有意设置的不规则时间和错位机位，检查按时间而非帧号配对、像素拆分、缩放投影与逆映射、源数据只读、不覆盖旧结果，以及损坏哈希、CSV/H5 不一致、视频截断和无效外参的拒绝行为。

### CP2-M6 彩色外观回放（可选）

[彩色回放说明](textured_review/README.md)：把最终 CP1 的罐身/罐盖顶点色烘焙为 MuJoCo UV 纹理，碗使用显式有色透明显示近似；复用同一次 M5 状态与 M6 时间轴，生成独立 real / 原版 sim / 彩色 sim 对比材料。原碰撞、物理参数和基线结果保留。

[CP2-M7 静态背景重建与合成](static_background/README.md)已运行：按机位恢复局部米制背景、观测/未知区域，合成同一 M5 状态；[样例](../../samples/droid_one_rpl/cp2_m7_static_background/README.md)提供背景/来源检查/原前景切换。补全有伪影，视觉验收待完成；不改变碰撞和基线结果。

[CP2-M7 纯Astra精细mask](static_background/fine_masks/README.md)使用原分辨率和局部裁剪，单独保存对象/阴影/实际排除区域；[样例对照](../../samples/droid_one_rpl/cp2_m7_static_background_fine_masks/README.md)保留原粗版，不改变原M5物理。

### CP3：反馈驱动的物理与抓取校正

[CP3-M1 参数辨识](parameter_identification/README.md)：冻结双机位真实测量，扫描五组垫片摩擦并独立回放。[样例](../../samples/droid_one_rpl/cp3_m1_parameter_identification/README.md)提供 real / 原基线 / 候选及测量点页面；结果 `range_only`，未复现抓取搬运，原基线保留。

[CP3-M2 历史驱动抓取对齐](grasp_alignment/README.md)：已运行 9 次新回放，用户复查后按任务验收优先的 V2 标准正式选用 c008；c009 留作历史对照，默认入口与场景引用已同步更正。原方法和原基线保留。
