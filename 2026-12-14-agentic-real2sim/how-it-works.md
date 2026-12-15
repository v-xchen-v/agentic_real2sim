# Agentic Real2Sim：How it works

这份文档沿一条真实机器人示范，逐个模块解释录像、标定和动作如何变成可回放的 MuJoCo 场景。当前整理到输入、完整视觉阶段、几何修正和双视角场景修复，并在此设置第一个重点检查点；后续物理及仿真模块随讨论更新。

示例使用公开 DROID episode `RPL+32cba90c+2023-11-30-20h-49m-27s`，任务标注为 `pnp-table-to-bowl-cans`，即把罐子从桌面放进碗里。解释依据公开代码 `880389b`；本次未运行完整重建。用途与论文评测见 [purpose.md](purpose.md)，下载和转换命令见 [准备一条 DROID episode](droid-one-episode.md)。

<a id="overview"></a>

## 先看全流程：输入什么，到哪里验收？

本文的 **Stage 是 `run_pipeline.py` 的执行阶段，模块是讲解编号**：模块 1 在阶段执行前整理输入；模块 2～8 同属 Stage 1；模块 9、10 分别对应 Stage 2、3。第一次复现计划跑到 Stage 3 结束，之后人工验收任务场景布局。[六阶段定义](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/run_pipeline.py#L69)

### 总流程图：执行顺序与阶段交付

实线表示本篇已经展开的执行路径；检查点后的虚线表示尚待逐模块研究的后续阶段。视觉结束的保存点用于排错，绿色检查点才是本次最小复现的重点验收位置。

```mermaid
flowchart TD
    raw["数据准备（另见准备指南）<br/>两台外部相机 SVO → 校正后的双目 MP4<br/>内参、基线、已有外参、机器人动作、metadata"]
    input["模块 1 · raw_episode<br/>匹配标定、选主机位、整理动作<br/>输出 VisualInput + 标准化输入文件"]
    visual["Stage 1 · visual_processing（模块 2～8）<br/>分割 → 网格 → 深度 → 尺度 → 位姿 → 导出<br/>输出 state.json + sysid_inputs 场景数据包"]
    saved["中间产物保存点<br/>对象齐全吗？网格、尺度、跟踪有明显错误吗？"]
    geometry["Stage 2 · geometry_prior（模块 9）<br/>候选朝向选择 + 支撑高度修正<br/>更新网格、位姿、manifest；保存修正报告"]
    repair["Stage 3 · scene_view_repair（模块 10）<br/>实拍与渲染对照；必要时换机位重建、逐对象替换<br/>输出最终场景数据包 + 对照图 + 修复报告"]
    check["检查点 1 · 人工验收三维布局<br/>两个机位：真实画面 ↔ 最终场景渲染<br/>检查对象、形状、尺寸、朝向、位置和支撑"]
    physics["Stage 4 · physical_prior<br/>物理先验（待展开）"]
    prep["Stage 5 · scene_prep<br/>碰撞与机器人场景装配（待展开）"]
    robot["外部提供的已知机器人与夹爪模型<br/>输入指定对应类型；不由视频重建"]
    grasp["Stage 6 · grasp_optimization<br/>动态回放与抓取位置校正（待展开）"]
    raw --> input --> visual --> saved --> geometry --> repair --> check
    check -.-> physics -.-> prep -.-> grasp
    robot -.-> prep
    classDef checkpoint fill:#e5f5e9,stroke:#2e7d32,stroke-width:2px,color:#163c20;
    classDef later fill:#f5f5f5,stroke:#888,stroke-dasharray:5 5,color:#444;
    class check checkpoint;
    class physics,prep,grasp,robot later;
```

### 本次复现的输入与目标输出

以下以本文的两台外部双目相机 DROID 示例为准。每台相机都有左右眼；“两个机位”与“一台相机的左右眼”是不同维度。

| 输入 | 形式与来源 | 谁使用 |
| --- | --- | --- |
| 真实视频 | DROID SVO 经 ZED SDK 导出为左右并排 MP4；本例使用两台外部相机 | 拆帧、分割、网格、深度、跟踪，以及双视角修复 |
| 相机内参 K、双目基线 B | 与每路导出视频匹配的 `.K.txt`；由标定/SDK 提供 | 米制深度、点云反投影与渲染 |
| 相机外参 | 本例从 PointWorld 标定准备，输入整理为 `cameras_extrinsics.npz` | 相机坐标与机器人基座坐标转换、跨机位比较 |
| 机器人动作 | DROID `trajectory.h5` 中的关节与夹爪目标，整理为 `robot_traj.h5` | 当前阶段保留；后续驱动仿真机器人 |
| 任务与设备信息 | `metadata_*.json`、任务描述、机器人与夹爪类型 | 选机位、识别任务对象、指定已有机器人模型 |

到检查点 1，应拿到三类输出：

| 输出 | 代表文件 | 回答什么问题 |
| --- | --- | --- |
| 修正后的任务场景数据包 | `sysid_inputs/manifest.yaml`、`objects/<对象>/`、相机与动作文件 | 有哪些物体，长什么样、多大、放在哪里；下一阶段读什么 |
| 真实与仿真的对照图 | `scene_view_repair/detect/`；走完修复分支后还有 `after_sim_*.png` | 从已标定机位看，任务场景布局是否对应实拍 |
| 执行与修复记录 | `state.json`、`sysid_inputs/geometry_priors.json`、`scene_view_repair/report.json` | 哪些对象失败、被替换或仍有问题；选择依据是什么 |

**范围：此检查点检验任务对象的三维布局。** 当前公开刚体主流程没有在这里交付完整静态 3DGS 背景，检查渲染也不包含机器人；物理参数、碰撞与动态抓取仍在后续阶段。机器人模型必须另外提供，不能从这里的物体网格推导出来。详见[背景与物理边界](#background-scope)。本次是依据源码整理复现路径，尚未运行这些产物。

### 阅读导航

| 执行位置 | 按输入到输出的顺序阅读 |
| --- | --- |
| 阶段前 | [1 输入整理](#module-1) |
| Stage 1 · visual_processing | [2 拆帧与对象识别](#module-2) → [3 分割](#module-3) → [4 网格生成](#module-4) → [5 深度](#module-5) → [6 尺度](#module-6) → [7 位姿跟踪](#module-7) → [8 导出](#module-8) |
| 视觉结束 | [保存中间产物与排错](#visual-save) |
| Stage 2 · geometry_prior | [9 朝向与支撑高度修正](#module-9) |
| Stage 3 · scene_view_repair | [10 双视角检查与候选替换](#module-10) |
| 本次目标 | [检查点 1：验收内容与停止命令](#checkpoint-1) |
| 替代路线（待实验） | [按检查点输出重新设计：GPT-6.3-Astra 可以合并或省掉哪些模块](#astra63-redesign) |

<a id="visual-dataflow"></a>

## 视觉阶段数据流：视频怎样变成场景数据包？

下图的箭头表示**数据依赖，不表示并行调度**。当前执行顺序仍是模块 2 → 3 → 4 → 5 → 6 → 7 → 8；例如深度计算本身不需要网格，但主流程安排它在网格生成之后运行。相机外参、机器人动作与类型从输入包保留到最终导出，不需要从物体图像重新推断。

```mermaid
flowchart TD
    vi["VisualInput<br/>视频、标定、任务、机器人动作与类型"]
    frames["模块 2 · 拆帧与识别<br/>左右眼 PNG、左眼视频<br/>对象清单、抓取目标、支撑树"]
    seg["模块 3 · SAM 3 + VLM 选帧与审核<br/>每对象：mask 序列、关键帧、来源机位"]
    mesh["模块 4 · SAM 3D Objects<br/>每对象：任意尺度的 GLB 网格"]
    depth["模块 5 · FoundationStereo + 标定换算<br/>每机位：米制深度图"]
    scale["模块 6 · 网格与观测点云的大小比较<br/>每帧尺度记录 + 每对象汇总尺度"]
    pose["模块 7 · FoundationPose<br/>位姿序列 + 跟踪叠加图 + 实际跟踪尺度"]
    export["模块 8 · ground_ref + resolve + 导出<br/>保留具备网格、有效尺度和跟踪产物的对象"]
    bundle["sysid_inputs/<br/>manifest、OBJ、scale.npy、foundation_pose.npz<br/>相机参数、机器人动作、参考视频"]
    vi --> frames
    frames -->|左眼视频、对象与角色| seg
    seg -->|同机位同帧 RGB + mask| mesh
    frames -->|左右图 + 内参 + 基线| depth
    mesh --> scale
    depth --> scale
    seg -->|mask + 关键帧| scale
    frames -->|左眼 RGB + 内参| pose
    seg -->|mask 序列与来源机位| pose
    mesh --> pose
    depth --> pose
    scale -->|单帧尺度记录| pose
    mesh --> export
    scale -->|汇总尺度| export
    pose --> export
    vi -->|相机、动作、机器人类型| export
    frames -->|对象角色；支撑树保留在 state| export
    export --> bundle
```

**尺度有两个消费者。** 导出使用模块 6 筛选后的汇总值；当前 FoundationPose 另从前 20 帧中的单帧尺度记录取中位数，可能与导出值不同。这是需要核对的实际接口差异，不能把图中的“尺度”理解成全流程始终只用一个数。[具体说明](#module-7)

后面的模块都按“输入 → 处理 → 输出与接收者”列出接口，再保留具体机制、例子、文件树和源码证据。下文路径默认相对 `<run_root>`；`objects/...` 在场景数据包语境下指 `sysid_inputs/objects/...`。

<a id="module-1"></a>

## 模块 1：输入整理 `raw_episode`

| 接口 · 阶段前 | 内容 |
| --- | --- |
| 输入 | 已导出的双目 MP4、每机位内参与基线、已有外参、`trajectory.h5`、metadata |
| 处理 | 检查并匹配文件；选择主机位；转换动作与外参格式 |
| 输出 → 接收者 | `VisualInput`、标准化输入文件、`camera_selection.json` → Stage 1；动作与机器人类型同时保留给后续装配 |

### 它负责什么，处于哪一步？

它把准备好的 DROID 文件转换成后续模块统一使用的输入。运行 `python -m ar2s.run_pipeline --raw-data ...` 时，主入口先调用 `build_raw_episode()`，再构造 `VisualInput`，随后才开始六个 stage。若通过 `--input` 指定已经生成的输入文件，就直接加载它。[主入口](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/run_pipeline.py#L592)

```text
数据准备：SVO → ZED SDK → 双目 MP4 + 内参 K + 基线
                                  ↓
输入整理：视频 + 已有外参 + 动作轨迹 + metadata
                                  ↓
                    检查机位、选择主视角、转换格式
                                  ↓
                   VisualInput + 本次运行的输入文件
                                  ↓
                         第一个 stage：视觉处理
```

SVO 解码在进入这个模块之前完成。到输入整理结束，罐子和碗还没有被分割，也没有生成它们的三维网格。

### 它收到哪些输入？

| 输入 | 在这个例子中的作用 |
| --- | --- |
| 外部相机双目视频 | 从不同机位观察罐子、碗和夹爪。至少需要一台可用的外部双目相机；本例准备两台。 |
| 每台双目相机的内参 K 与基线 | 描述像素如何对应成像方向，并为后续双目深度提供真实长度依据。 |
| 相机外参 | 描述机器人基座坐标到相机坐标的变换，让后续重建出的罐子能够放到机械臂所在的坐标系。 |
| `trajectory.h5` | 提供记录中的机器人动作指令，后续用于驱动仿真机械臂。 |
| `metadata_*.json` | 提供任务描述，以及 ext1、ext2、wrist 与相机序列号的对应关系。 |

文件检查与相机匹配见 [输入发现函数](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/raw_episode.py#L230)。

### SVO 是什么？为什么还要转换成 MP4？

**SVO 是 ZED 相机的专用录制格式，可理解为保存双目图像序列、时间戳及相关相机信息的容器。** 具体信息随设备和录制设置而异，`.svo`、`.svo2` 需要相应 ZED SDK 读取。

这个项目通过 SDK 读取左右眼画面，并启用双目校正，使匹配点的搜索主要沿水平方向进行。随后将同一时刻的左图、右图左右并排写入 MP4；同时读取当前图像对应的内参 K 与双目基线，保存到匹配的 `.K.txt`。这样后续视觉工具就能使用普通视频和明确的标定参数。[SVO 导出实现](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/scripts/export_episodes_from_raw.py#L110)

在这条流程里，SVO 提供录制观测，三维形状和深度在后续步骤才计算。机械臂动作另存在 `trajectory.h5`；相机相对机器人基座的外参另从 PointWorld 标定取得。SDK 读取 SVO 时还可能需要对应序列号的 ZED 出厂标定文件，因此数据准备中单独配置了 `SN<serial>.conf`。[标定文件的读取](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/scripts/svo_reader.py#L33)

### “每台相机各自的基线”是指什么？

**双目基线 B 是一台双目相机内部，左、右两个镜头光学中心之间的距离。** 两台外部双目相机共有两组左右眼，每组有自己的基线：

```text
外部相机 A：左镜头 ←—— 基线 A ——→ 右镜头

外部相机 B：左镜头 ←—— 基线 B ——→ 右镜头
```

这里的基线与外部相机 A、B 之间的距离是两回事。外参则描述各台相机相对机器人基座的位置和朝向。

**为什么需要基线？** 同一个罐子在左右图中的水平位置有差异，这个差异叫视差 d。在标准双目校正模型下、计入主点校正后，深度满足：

```text
Z = fx × B / d

Z：沿相机光轴方向的深度，单位米
fx：水平方向焦距，单位像素
B：双目基线，单位米
d：对应点的水平视差，单位像素
```

例如，假设焦距为 700 像素、基线为 0.12 米、视差为 42 像素，则深度为 2 米。这只是说明关系的示例数值，并非上述 DROID episode 的标定。其他条件相同时，物体越近，视差越大。

因此，基线让双目估计具有真实长度单位，为后续判断罐子的深度和尺寸提供依据。本项目通过 ZED SDK 读取基线，并换算为米；`.K.txt` 第一行写内参矩阵的九个数，第二行写基线。[内参与基线导出](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/scripts/export_episodes_from_raw.py#L39)

### 为什么用双目相机？多台单目相机能不能用？

**可以。两台独立单目相机在满足标定、时间同步和重叠视野等条件后，就能组成一套双目系统；更多单目相机也可以进行多视角重建。** 成品双目相机把两个镜头固定在一个设备中，提供已知基线、配套标定及同步采集，使这条流程较容易获得可直接计算深度的图像对。

```text
成品双目相机：同一设备的左镜头 + 右镜头
自行组合双目：独立相机 A      + 独立相机 B
                            ↓
      对应点匹配 + 已知相机几何 → 三角测量恢复深度
```

如果自行使用多台单目相机，需要解决：

- **标定。** 知道每台相机的内参、畸变，以及相机之间的相对位置和朝向。若要以米恢复物体尺寸，还要知道真实基线或其他尺度依据；把物体放到机器人旁边时，还需要相机与机器人基座的坐标关系。
- **同步。** 同一对图像应尽量对应同一时刻。机械臂和罐子在运动，时间差会使两路图像中的物体处在不同位置，破坏按同一空间点进行匹配的假设。
- **共同可见区域与匹配。** 两台相机必须同时看到待测的同一表面，才能对它进行三角测量。相机分布得很开、视角差异很大或遮挡严重时，共同可见区域和匹配质量可能下降。
- **适配重建方法。** 要继续使用当前 FoundationStereo 路径，需要先把两路图像校正为符合其输入约定的双目对，提供匹配的内参、基线和校正后坐标系的外参；也可以改用接受一般多机位输入的重建方法，并适配后续深度、尺度和位姿接口。

**这个 repo 当前采用的是成品双目的输入约定。** `FoundationStereo` 读取同编号左右图，再用 `depth = fx × baseline / disparity` 生成具有真实长度单位的深度，供后续网格缩放等步骤使用。两台外部 ZED 各有自己的一对左右眼；当前主路径从选中的机位内部计算双目深度，另一机位可用于补分割与重建修复。它没有在输入整理时自动把任意两台外部单目相机配成一个双目系统。因此，只有两路普通单目视频时，不能直接将它们左右拼接就当作现有输入，还需要上述标定、同步、校正和格式适配。[深度计算实现](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/third_party/FoundationStereo/scripts/run_stereo_on_frames.py#L110) · [深度用于网格尺度](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/third_party/FoundationStereo/scripts/compute_mesh_scale.py#L76)

多台单目相机与“一台单目相机移动拍摄”还需区分。后者也能为静态场景提供多视角，但存在尺度歧义，并且需要处理相机运动与物体运动的区别；这里的机械臂操作是动态过程，同步多机位图像更直接。以上替代方案是几何与接口层面的解释，本次未在此仓库实施。

### 模块内部做什么？

1. **检查哪些机位可用。** 从 metadata 识别相机序列号，检查相应视频、内参文件和可用外参。这里使用已有标定，没有根据视频重新估计相机位置。当前公开 PointWorld 文件与本 repo 接受的外参字段存在差异，准备数据时需按[单条 episode 指南](droid-one-episode.md)适配。
2. **选择主视角，保留补充视角。** 多个机位可用且使用默认 `auto` 时，让 VLM 看抽帧和任务描述选取主视角。例如希望选中罐子和夹爪接触区域更清楚的机位。也可通过 `--camera ext1` 指定；只有一个候选时直接选它。另一机位保留给后续补分割和修复。此时尚未将两路录像融合为一个三维场景。[选择与整理](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/raw_episode.py#L768)
3. **转换动作与外参格式。** 当前代码读取 `action/joint_position` 和 `action/gripper_position`，即记录中的关节目标与夹爪目标指令，写入内部 `robot_traj.h5`。这里应与实测关节状态区分。外参写入 `cameras_extrinsics.npz`，保留 `T_cam_from_world` 方向；后续通过求逆，把相机坐标中的物体位姿转换到机器人基座坐标。[动作转换](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/raw_episode.py#L482) · [外参约定](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/raw_episode.py#L424)
4. **组织输入并记录选择依据。** 为当前运行保存或链接视频和内参，保留来源文件，生成 `VisualInput` 及相应 Python 输入文件。`camera_selection.json` 记录主、辅机位和选择理由。后续模块可以据此找到任务描述、视频、标定、动作轨迹和机器人类型。[输出组织](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/raw_episode.py#L833)

### 输出怎样交给下一模块？agent 在这里负责什么？

`VisualInput` 是一份结构化输入清单，引用本次运行的文件。视频保留 ext1/ext2 的物理机位身份，哪一个是主视角由清单与选择记录指定；换主视角不会改变录像本身来自哪台相机。

| 主要产物 | 后续用途 |
| --- | --- |
| `ext1-stereo.mp4` / `ext2-stereo.mp4` 与 `.K.txt` | 提供视觉阶段使用的图像、内参和双目基线。 |
| `cameras_extrinsics.npz` | 提供物体相机坐标与机器人基座坐标的转换。 |
| `robot_traj.h5` | 提供后续仿真回放所需的动作指令。 |
| `camera_selection.json` | 记录主、辅机位、候选和选择理由。 |
| `visual_<episode_id>.py` / `VisualInput` | 将上述路径、任务描述和机器人类型交给视觉处理入口。 |

这一层的 VLM 判断主要是自动选机位。文件检查、格式转换和产物组织由 Python 执行。

<a id="module-2"></a>

## 模块 2：视觉阶段的拆帧与对象识别

| 接口 · Stage 1 | 内容 |
| --- | --- |
| 输入 | `VisualInput` 中的视频、标定、任务描述；可用时使用腕部视频辅助对象识别 |
| 处理 | 拆左右眼帧、生成左眼视频；识别对象、抓取目标及初始支撑关系 |
| 输出 → 接收者 | 左右 PNG → 深度；左眼视频与对象清单 → 分割；支撑树存入 `state.json` → 几何修正 |

输入整理后进入正式 Stage 1 `visual_processing`。本节讨论其中最先执行的几个工具，随后才进入分割与三维重建。

| 顺序与工具 | 处理什么、交付什么 |
| --- | --- |
| `svo_extract` → `video_build` | 将主视角已校正的双目 MP4 拆成逐帧左右图，再把左眼帧组成供 SAM 3 使用的单眼视频。工具保留了 `svo_extract` 这个名字，但这里实际读取 MP4。右眼帧保留给后续深度估计。 |
| `object_discovery` | VLM 看沿时间采样的多帧图像，识别操作相关对象，生成名称和描述；有腕部录像时优先使用，否则使用主外部相机左眼帧。清单包含 `robot`。例如可能得到罐子、碗、机械臂；这只是示意，本次未实际运行该示范。 |
| `pickup_objects` | 从对象清单中判断机械臂抓取哪些物体，供后续关键帧选择和抓取验证使用。在当前例子中，期望抓取目标为罐子。 |
| `support_tree` | 看第一帧和对象清单，判断每个非机器人对象的支撑者，形成以 `GROUND` 为根的支撑树。罐子和碗开始都在桌上且桌子未列为独立对象时，两者都由 `GROUND` 支撑。 |

这些结果保存在共享的 `state.json`。到这里已经确定对象和关系，尚未得到像素掩码；下一模块 `segment` 才为各对象选关键帧、调用 SAM 3 并检查分割。[视觉工具依赖顺序](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/orchestrator_prompt.md#L45) · [实际对象识别输入](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/object_discovery.py#L316) · [支撑关系](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/support_tree.py#L185)

### 怎样把双目视频拆成左右眼图片？为什么要拆？

输入的主视角 MP4 每一帧都是两张图左右并排：`[左眼图 | 右眼图]`。`svo_extract` 逐帧读取，把左右部分分别保存成 PNG 序列：

```text
主视角双目 MP4（每帧 = [左眼图 | 右眼图]）
   ├─ 左眼：frame_000000.png、frame_000001.png、……
   └─ 右眼：frame_000000.png、frame_000001.png、……
```

同一编号的左右图来自同一个视频帧，例如左眼和右眼的 `frame_000042.png` 是同一时刻从两个镜头看到的罐子。这里“左右眼”属于同一台双目相机；另一台外部相机有自己的一组左右眼画面。

有相机 ID 时，实际文件按机位分别放置，避免不同相机的同名帧互相覆盖：

```text
<run_root>/seq/<primary_camera_id>/
├─ K.txt
└─ frames/
   ├─ left/
   │  ├─ frame_000000.png
   │  ├─ frame_000001.png
   │  └─ ……
   └─ right/
      ├─ frame_000000.png
      ├─ frame_000001.png
      └─ ……
```

这样后续工具可以直接使用匹配的图像：VLM 可以抽取指定帧看罐子和碗，分割和网格恢复可以定位到某个对象的关键帧，FoundationStereo 可以读取同一编号的左右图估计视差与深度。默认逐帧提取；工具支持的抽帧设置若改变采样间隔，必须仍保持左右对应。

此处读入的图像已在数据准备阶段经过 ZED SDK 双目校正，工具进行拆分并复制匹配的内参，不再重新标定或校正图像。虽然名字叫 `svo_extract`，当前视觉入口实际接受的是已导出的 MP4。[拆帧工具与目录](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/skills/svo_extract.py#L1) · [拆分与帧编号处理](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/_toolkit/svo_extract.py#L1)

### 为什么拆完图片，还要生成一段左眼视频？

后续工具使用的输入形式不同。这里的 SAM 3 分割路径需要一段单视角视频，`video_build` 因此将左眼帧按顺序和记录的帧率编码为 `rectified_left.mp4`；原有 PNG 序列继续保留。

```text
左眼 PNG 序列 ──video_build──→ rectified_left.mp4 → 后续 SAM 3 分割
左眼 PNG + 同编号右眼 PNG ─────────────────────→ 后续双目深度估计
```

因此，重新生成的视频只包含左眼视角，右眼仍用于深度计算。拆帧和编码由程序执行，这两步不需要 VLM 判断。[左眼视频生成](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/skills/video_build.py#L1)

### 对象清单、抓取目标和支撑关系怎样区别？

在“把罐子放进碗里”的例子中，三种输出分别回答不同问题：

```text
object_discovery：有哪些操作相关对象？ → 罐子、碗、机械臂
pickup_objects：  机械臂抓哪个？       → 罐子
support_tree：    初始时谁支撑谁？     → 罐子和碗都由桌面支撑
```

以上是解释用的预期结果，未对该示范实际运行。对象识别和抓取目标判断使用时间采样的多帧图像；支撑关系使用第一帧。若桌子未被列为独立重建对象，初始关系可以表示为：

```text
GROUND（这里代表桌面支撑）
   ├─ 罐子
   └─ 碗
```

尽管目标是把罐子放入碗中，这棵树描述的是操作开始时的支撑关系。三类结果会分别帮助后续确定分割对象、围绕抓取目标选帧，以及在几何修正中调整初始摆放。

### 为什么需要“谁支撑着谁”？

**因为各物体的形状、尺度和位姿分别估计，组装后不一定能自然接触。** 真实画面里罐子和碗都在桌上，重建后却可能一个悬空、另一个陷入桌面。若直接开始物理仿真，物体会先下落或因穿透发生非预期移动，使机械臂的原轨迹更难接触到它们。支撑关系给后续几何修正提供了“它应该落在哪个表面”的依据。

这份关系在视觉阶段先识别，等网格、尺度和位姿齐全后，由 `geometry_prior` 使用：

1. **决定修正顺序。** 先处理支撑者，再处理它上面的物体。例如盘子托着勺子，就先确定盘子的朝向和高度，再调整勺子。
2. **计算高度修正。** 物体由另一物体支撑时，当前实现按网格顶点的世界坐标，计算 `高度偏移 = 支撑者最高点 − 被支撑者最低点`，再把偏移写入场景说明的 `pos_offset.z`。候选朝向改变后，网格上下边界也会变，所以这项计算参与朝向候选的生成与比较。[候选计算](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_geometry_prior/mesh_axis_align.py#L1080)
3. **统一直接放在桌面的物体。** 多个对象都由 `GROUND` 支撑时，代码选一个可信的对象底部作为共同平面高度，再竖直调整其他直接落在该平面上的对象。只有一个此类对象时，平面贴到该对象底部。`GROUND` 在桌面场景中可代表桌面支撑平面。[共同平面与高度修正](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_geometry_prior/mesh_axis_align.py#L1398)

**这是对初始摆放的几何约束。** “罐子最后要放进碗里”不会让系统把开始还在桌上的罐子提前摆入碗中；支撑树也不会将物体永久绑定。仿真运行后，抓起、滑动和掉落仍由 MuJoCo 的接触和动力学计算。

**当前高度修正有近似。** 上述最高点/最低点规则不能完整表达凹形容器内部的真实接触面。例如物体位于碗内时，碗沿的最高点未必是承托它的位置。因此，识别出“由碗支撑”有助于约束摆放，但不保证容器内部接触已经重建准确，仍需检查几何与回放。

<a id="module-3"></a>

## 模块 3：逐物体分割 `segment`

| 接口 · Stage 1 | 内容 |
| --- | --- |
| 输入 | 左眼视频/帧、对象名称与描述、抓取目标；可选补充机位 |
| 处理 | VLM 选关键帧与提示；SAM 3 分割传播；程序和 VLM 审核，最多两轮 |
| 输出 → 接收者 | 每对象 mask 序列、关键帧、来源机位与状态 → 网格生成、尺度估计、位姿跟踪 |

这仍属于 Stage 1 `visual_processing`。上一模块给出了“罐子、碗、机械臂”等对象名称和描述；这个模块要进一步确定它们在图像中各占哪些像素，为后续逐物体重建提供输入。

### 输入是什么，什么是 mask？

输入包括主视角的左眼帧、`rectified_left.mp4`、对象名称与描述，以及已识别的抓取目标等角色信息。有补充机位时，也保留其视频和标定路径，供重试使用。

**mask（掩码）是一张与图像像素对应的标签图。** 以罐子为例，属于罐子的像素标为前景，其余标为背景。它沿罐子的可见轮廓圈定区域，比一个包含罐子及周围背景的矩形框更细致。后续 SAM 3D 通过 RGB 图和 mask 知道这次应该重建哪个物体。

```text
一帧 RGB：罐子 + 碗 + 桌面 + 机械臂
                         ↓ segment
罐子 mask：只标出罐子像素
碗   mask：只标出碗的像素
机械臂 mask：标出机械臂区域，供后续对齐等用途
```

### 为什么每个物体各选一张关键帧？

同一时刻不一定能看清所有物体。例如某一帧罐子无遮挡，另一帧夹爪移开后碗才更清楚。因此 VLM 针对每个对象分别从候选帧中选择尽量早、可辨认且少遮挡的一帧，同时给出三个替代表达作为 SAM 3 提示词。如果早期画面看不清目标，可以选择更晚的帧；重试时则要求选择与之前失败帧有明显视觉差别的画面。[选帧规则](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/keyframe_select_prompt.md#L1)

```text
罐子 → 自己的关键帧 → RGB + 该帧罐子 mask
碗   → 自己的关键帧 → RGB + 该帧碗 mask
```

机械臂单独处理，使用第 0 帧和固定的文字提示，不走普通物体的选帧与候选框流程。它的 mask 后续可用于对齐，但机械臂模型由仓库预先提供，不进入 SAM 3D 重建列表。

### SAM 3 和 VLM 各做什么？

第一轮在主视角执行。程序将对象名称、替代表达，以及可用时由 VLM 提供的目标矩形框，组织为不同分割候选，批量交给 SAM 3。SAM 3 根据提示帧定位对象，并在视频前后传播分割，输出逐帧 mask。因此交付物包含一段 mask 序列，后续三维建模再从中取出关键帧对应的那一张。

VLM 负责选帧、提示和候选框，以及审核结果；SAM 3 负责计算像素掩码。审核前，程序先检查有多少帧产生非空 mask、传播是否几乎消失，并对早期仍有可用 mask 的情况提供补救路径。普通物体通过这些检查后，VLM 看关键帧上叠加的 mask 轮廓，判断有没有圈错对象、混入碗沿或漏掉重要部分。它并非逐帧审核整段视频；机械臂候选则采用程序检查，不送普通物体的 VLM mask 审核。[控制器实际实现](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/segment_controller.py#L1) · [审核图像与判断](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/mask_critic.py#L223)

### 分割不对时怎么办？

假设第一轮把碗的一部分也圈进了罐子：该候选被否决，程序尝试其他提示产生的候选；这个对象仍未得到可用结果时，进入第二轮。**当前控制器最多执行两轮，重试流程由 Python 固定。**

```text
第一轮：主机位选帧 → 多种提示调用 SAM 3 → 检查 mask
   ├─ 得到可用结果 → 保留
   └─ 尚未解决
         ↓
第二轮：主机位换帧；有条件时另试补充机位
         ↓
      再分割、审核、选择
```

第二轮仅处理尚未解决的对象，沿用第一轮的替代表达，改变关键帧并在可用时尝试另一机位。补充机位的拆帧和左眼视频生成在需要时才执行。同一轮主、辅视角都通过时优先选主视角。只在单帧得到 mask 的对象仍会进入重试，避免将单张成功视为正常视频传播。

两轮后仍未通过时，程序会尝试从已有候选中选出较可用的结果并标记 `degraded`，或丢弃该对象。因此“模块执行完成”不表示所有物体都分割成功。机械臂缺失 mask 时有单独的降级处理，默认非严格模式可以继续，严格模式会阻止后续 finalize。

### 输出给谁？

选中结果整理到统一目录，并将关键帧、来源相机和 accepted/degraded/dropped 状态写入 `state.json`：

```text
<run_root>/segmentation/
├─ <罐子对象名>/masks/000000.png、000001.png、……
└─ <碗对象名>/masks/000000.png、000001.png、……

state.json
├─ object_keyframes            每个对象使用哪一帧
├─ mask_camera_id_by_object    每个对象选中了哪个机位
└─ segmentation_result / segmentation_verdict
                              分割结果与状态
```

下一个模块是 `mesh_recover`：对每个非机器人物体，读取所选机位和帧号对应的 RGB 图，以及同一帧的 mask，交给 SAM 3D Objects 生成三维网格。若罐子的 mask 混进碗，三维重建就可能把两者混在一起，这也是分割阶段需要审核的原因。[逐物体 RGB 与 mask 的交接](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/skills/mesh_recover.py#L148)

<a id="module-4"></a>

## 模块 4：三维网格生成 `mesh_recover`

| 接口 · Stage 1 | 内容 |
| --- | --- |
| 输入 | 每个非机器人对象：选定机位的一张 RGB 关键帧 + 同帧 mask |
| 处理 | SAM 3D Objects 推断物体表面，逐对象导出 |
| 输出 → 接收者 | `meshes/<对象>.glb` 与状态记录 → 尺度估计、位姿跟踪、最终导出；此时没有真实尺寸保证 |

这一步仍属于 Stage 1 `visual_processing`，将每个物体的一张 RGB 关键帧与对应 mask 交给 **SAM 3D Objects**，生成该物体的三维表面网格。SAM 3 负责上一模块的像素分割，SAM 3D Objects 在这里负责从图像生成三维资产。

### 它具体拿哪张图，怎样调用模型？

程序读取上一模块留下的 `object_keyframes` 和 `mask_camera_id_by_object`。对罐子，找到选中机位的关键帧 RGB，再取同一机位、同一帧的罐子 mask；碗也独立配对。如果罐子的分割在补充机位胜出，这里就必须使用补充机位的 RGB，不能将那张 mask 套在主视角图上。[配对与逐物体任务](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/skills/mesh_recover.py#L92)

```text
罐子的关键帧 RGB + 同一帧罐子 mask → SAM 3D Objects → meshes/<罐子对象名>.glb
碗的关键帧 RGB   + 同一帧碗 mask   → SAM 3D Objects → meshes/<碗对象名>.glb
```

每个对象使用一张图和一个 mask；这次调用没有把整段视频或左右眼图像对一起交给 SAM 3D。mask 指定要生成哪个对象，RGB 提供它的外观和形状线索。程序将多个对象组织成一批任务，在 `qianjun_sam3d` 环境中加载一次模型，再逐个执行，避免每个物体重复加载权重。它检查图像和 mask 是否存在、mask 是否为空；尺寸不一致时将 mask 用最近邻插值调整到图像大小，再调用模型。[批量执行器](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/_toolkit/scripts/run_sam3d_batch.py#L115)

### 一张图为什么能生成三维物体？看不到的部分怎么办？

SAM 3D Objects 是训练得到的三维生成模型，结合可见图像线索和学到的形状规律，推断物体的三维表面。例如看到罐子的正面和部分侧面，它可以生成包括背面在内的形状候选。**不可见部分依赖模型推断，可能与真实物体不同。** 碗内部的凹陷、边缘厚度、罐子背面的细节，都不能仅凭“已经生成 GLB”就认为准确。[SAM 3D 的单图重建能力说明](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/third_party/sam-3d-objects/README.md#L15)

这里的 mesh（网格）用三维顶点和连接它们的三角面描述物体表面，能够从不同方向渲染查看。GLB 是保存这类三维资产的文件格式，可以包含几何和外观信息。本仓库的执行器从 SAM 3D 返回结果中取出 `glb` 并导出；它不在这一步把所有物体装配成完整仿真场景。

### 有了网格，真实尺寸和位置也确定了吗？

**这一步首先得到形状候选，后续还要确定真实尺度和位姿。** 本仓库将这里输出的网格尺度视为任意尺度，随后才运行双目深度估计和网格缩放。因此“看起来像罐子”的网格，还不能直接当成“直径几厘米的罐子”放入仿真。

```text
mesh_recover：RGB + mask → 物体表面网格
       ↓
stereo_depth：左右眼图像 + 标定 → 以米计的深度
       ↓
mesh_scale：深度 + mask + 网格 → 网格的真实尺度估计
       ↓
pose_tracking：估计物体随时间的位置与朝向
```

这是当前入口规定的执行顺序：先完成分割和网格生成，成功后再计算双目深度。后面的尺度、位姿和几何修正共同决定物体在场景中的摆放；要成为 MuJoCo 可交互刚体，还需碰撞几何、质量等物理装配。[尺度边界](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/_toolkit/mesh_recover.py#L1) · [执行顺序](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/orchestrator_prompt.md#L45)

### agent 在这里做什么，产物怎样保存？

视觉 orchestrator 调用 `mesh_recover` 工具，Python 按前面已选定的图像、mask 和机位组织任务，真正生成网格的是 SAM 3D Objects。这一模块没有额外让通用 VLM 编写网格或逐个评价生成结果。

```text
<run_root>/meshes/
├─ <罐子对象名>.glb
├─ <罐子对象名>.glb.json   成功状态、输入路径、耗时等
├─ <碗对象名>.glb
└─ <碗对象名>.glb.json

state.json → stages.mesh_recover：逐物体结果与网格路径
```

机械臂会从这批任务中排除，因为后续使用预先提供的机器人模型。单个对象失败会记录原因并继续处理其他对象；模块级 `ok=true` 只表示至少一个对象生成成功，不能据此判断罐子和碗都已成功重建。[成功条件与机器人排除](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/skills/mesh_recover.py#L52)

下一模块是 `stereo_depth`，开始利用之前保留的左右眼帧计算深度。本节说明的是源码可见的调用与数据流，本次尚未实际生成该示范的罐子或碗网格。

<a id="module-5"></a>

## 模块 5：双目深度估计 `stereo_depth`

| 接口 · Stage 1 | 内容 |
| --- | --- |
| 输入 | 同一双目相机、同帧左右 RGB + 内参 K + 米制基线 B |
| 处理 | FoundationStereo 估计视差；程序换算米制深度 |
| 输出 → 接收者 | `seq/<机位>/depth/frame_*_depth.npy` → 网格尺度与位姿跟踪；整帧深度并不等于背景资产 |

仍在 Stage 1 `visual_processing` 中。上一模块生成罐子和碗的表面网格，这一步使用 **FoundationStereo** 从左右眼图像估计深度，为后续恢复网格真实尺度提供依据。

### 输入怎样配对？

程序读取当前机位目录的 `K.txt`，取得相机内参和以米为单位的基线，再从 `frames/left/` 和 `frames/right/` 按相同文件名配对：

```text
frames/left/frame_000042.png  ─┐
                              ├─ FoundationStereo → 第 42 帧的视差图
frames/right/frame_000042.png ─┘
```

两张图来自同一台双目相机的两个镜头，已经经过双目校正。默认处理此前拆出的全部帧；运行参数可限制重型模型处理的帧数。这个模型调用接收左右 RGB 图，不需要罐子网格或罐子 mask。[配对与模型输入](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/third_party/FoundationStereo/scripts/run_stereo_on_frames.py#L110)

### FoundationStereo 算的是什么？怎样变成米制深度？

它估计左图中的像素在右图中对应的位置，得到水平视差。例如，罐子上的某个可见点在左图位于横坐标 350，在右图位于 308，视差就是 42 像素。模型对整幅图估计这种对应关系，形成视差图。

随后由程序用标定将视差转换为深度：

```text
左右图 → FoundationStereo → 视差 d
                                 ↓ 结合焦距 fx、基线 B
                           Z = fx × B / d
                                 ↓
                           以米计的深度图
```

沿用前面的示意数值，`fx = 700 像素`、`B = 0.12 米`、`d = 42 像素`，得到 `Z = 2 米`。这里的 Z 是沿左相机光轴方向的深度，尚不是机器人基座坐标中的位置；这些数值也并非当前示范的实测结果。如果推理时缩小了图像，代码同步缩放焦距再计算深度。[实际换算公式](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/third_party/FoundationStereo/scripts/run_stereo_on_frames.py#L189)

### 深度图是什么？输出到哪里？

深度图是一张与左眼推理图像像素对应的数值数组，每个位置保存估计的深度。它覆盖整个视野，所以既有罐子的深度，也有碗和桌面等区域的深度；对象身份由前面生成的 mask 提供。遮挡、反光和匹配错误等仍可能产生无效或不准确的深度，米制单位不代表每个像素都已准确测量。

```text
<run_root>/seq/<camera_id>/depth/
├─ frame_000000_depth.npy
├─ frame_000001_depth.npy
└─ ……

state.json → stages.stereo_depth：输出路径、状态等
```

代码也能将深度结合内参反投影为三维点云并输出 PLY，但主流程默认关闭这一可选导出；下游可直接读取深度图生成所需点。视觉 orchestrator 在这里调用工具，实际视差由 FoundationStereo 估计，深度换算与文件写出由程序执行，没有额外让 VLM 逐帧判断深度。[工具输出与默认点云设置](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/skills/stereo_depth.py#L1)

### 下一模块怎样利用它？

下一步是 `mesh_scale`。它将同一帧的深度图与罐子 mask 对齐，筛出属于罐子的有效深度，再结合内参生成以米为单位的可见表面点；这些点与 SAM 3D 网格进行尺度比较。

```text
整帧深度 + 罐子 mask + 内参 → 罐子的可见三维点
                                     + SAM 3D 罐子网格
                                     ↓
                               估计网格缩放系数
```

所以本模块提供真实长度单位的深度依据，网格具体缩放多少由下一模块决定。[下游如何读取深度与 mask](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/third_party/FoundationStereo/scripts/compute_mesh_scale.py#L127)

<a id="module-6"></a>

## 模块 6：网格尺度估计 `mesh_scale`

| 接口 · Stage 1 | 内容 |
| --- | --- |
| 输入 | 物体网格 + 同机位同帧的深度、mask、内参 + 关键帧信息 |
| 处理 | 反投影可见点云，与网格包围盒对角线比较；逐帧计算并筛选汇总 |
| 输出 → 接收者 | `seq/<机位>/scale/<对象>/frame_*_meta.npz` → 跟踪；`state` 中汇总尺度 → 导出 `scale.npy`；两者用法有差异，见正文 |

上一模块得到以米为单位的深度，SAM 3D 则已经生成任意尺度的罐子网格。本模块将这两种结果连接起来，估计网格坐标应乘以多大的统一缩放系数。这里的“模块 6”是本文讲解编号，仍属于顶层 Stage 1 `visual_processing`。

### 怎样从整帧深度中量出罐子的大小？

对同一机位、同一帧，取深度图、罐子 mask 和相机内参 K。用 mask 选出属于罐子的像素，再把这些像素及深度反投影为三维点：

```text
整帧深度图 + 罐子 mask
         ↓ 选出罐子像素，并结合内参反投影
罐子的可见表面点云（相机坐标，单位米）
```

反投影使用 `X = (u - cx) × Z / fx`、`Y = (v - cy) × Z / fy`：像素位置 `(u,v)` 和深度 `Z` 共同确定三维位置。程序过滤非有限值、超出深度范围的点，再去除统计离群点；有效点太少的帧跳过。这里得到的是相机可见部分的点云，不是物体全部表面的完整扫描。[反投影与过滤](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/third_party/FoundationStereo/scripts/compute_mesh_scale.py#L41)

### 拿什么与 SAM 3D 网格比较？

程序从罐子网格表面采样点，默认采样 50,000 个。然后分别为观测点云和网格采样点计算沿各自坐标轴的包围盒：取 X、Y、Z 各方向的最大值与最小值，得到包住这些点的长方体。用长方体的对角线长度作为整体大小的近似量：

```text
观测点云：包围盒对角线 D_observed（米）
网格采样：包围盒对角线 D_mesh（网格坐标单位）

缩放系数 s = D_observed / D_mesh
```

例如观测对角线为 `0.15 米`，网格对角线为 `1.5`，则 `s = 0.1`；网格三个方向的坐标都乘以 `0.1`，其对角线就对应 `0.15 米`。这是示意数值，不是该 episode 的测量结果。该实现计算统一尺度，不在此步单独拉伸罐子的高度或宽度，也不做 ICP 配准来求位置与朝向。[尺度公式](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/third_party/FoundationStereo/scripts/compute_mesh_scale.py#L72)

### 为什么用多帧，怎样确定最终系数？

夹爪遮挡、mask 混入背景或深度噪声都可能让某一帧量出的大小偏离。实际 wrapper 默认最多扫描前 500 张深度图，每张可用帧为每个对象估计一个尺度，再汇总结果；下层脚本独立运行时默认 20 帧，但主流程会显式传入 wrapper 的设置。

有该对象关键帧的有效尺度时，以它为参照，只保留与其相对差异小于 15% 的帧，再取保留尺度的中位数，同时计算标准差。关键帧尺度不可用时，退回对全部有效尺度取中位数。

```text
多帧分别计算尺度
         ↓
关键帧尺度可用？
   ├─ 是 → 保留与其相差小于 15% 的估计 → 取中位数
   └─ 否 → 对全部有效估计取中位数
         ↓
每个物体的 median_scale、std_scale、使用帧数
```

这里仍依赖“选中的关键帧比较可靠”这个假设。如果关键帧本身量错，过滤可能留下共同偏离真实尺寸的结果；多帧一致也不等于绝对尺寸准确。[实际汇总与默认帧数](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/_toolkit/mesh_scale.py#L35) · [关键帧筛选和中位数](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/_toolkit/mesh_scale.py#L116)

### 机位、产物和 agent 怎样衔接？

罐子的 mask 来自哪个机位，就使用那个机位的深度和内参。如果有物体选用了补充机位，且尚未计算该机位深度，`mesh_scale` 会先触发补充机位的 `stereo_depth`。只处理网格生成成功的对象。[机位分组与补充深度](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/skills/mesh_scale.py#L124)

```text
<sequence_dir>/scale/<对象名>/
├─ frame_000000_meta.npz   单帧尺度、观测点数等
├─ frame_000001_meta.npz
└─ ……

state.json → stages.mesh_scale.outputs.per_object
             median_scale、std_scale、num_frames_used 等
```

这一模块主要交付缩放系数，没有把原始 GLB 直接改写成最终场景。后续 `resolve` 将汇总值保存为 `[s, s, s]` 的 `.npy` 文件，交给后续消费者。尺度计算、筛选和汇总均由程序完成，没有新增 VLM 调用。[尺度文件输出](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/resolve.py#L128)

**继续追踪调用后发现，FoundationPose 当前没有直接使用这个筛选后的 `median_scale`。** 它另读序列前 20 帧中存在的单帧尺度文件，重新取中位数；一个也没有时使用 1.0。因此跟踪时的网格尺度可能与最终导出的尺度不同。下一模块记录了具体路径；本次只确认了源码中的差异，未实测其影响，也未修改实现。

### 尺寸一定准确吗？紧接着检查什么？

这是包围盒大小比较得到的近似：观测点云只覆盖可见表面，SAM 3D 网格可能形状不准，包围盒还受各自坐标轴和物体朝向影响。统一缩放只能调节整体大小，不能修复罐子过扁、碗壁过厚等局部形状错误。

紧接着的 `scale_critic` 是一个程序化数值检查：关注可用帧太少、尺度波动大、很多帧与关键帧不一致等问题。**当前只记警告，始终接受，不自动重建或重新估计尺度。** 它也不是 VLM 审核。之后才进入 `pose_tracking`，估计物体随时间的位置和朝向。[尺度检查的规则与边界](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/skills/scale_critic.py#L1)

<a id="module-7"></a>

## 模块 7：物体位姿跟踪 `pose_tracking`

| 接口 · Stage 1 | 内容 |
| --- | --- |
| 输入 | 网格、单帧尺度记录、所选机位 RGB/深度/内参、逐帧 mask |
| 处理 | FoundationPose 初始化、逐帧跟踪；必要时按 mask 重定位 |
| 输出 → 接收者 | `poses/<对象>/poses.npz`、`track_vis/`、`init_scale.txt` → 视觉审核与导出；初始位姿继续用于场景摆放 |

仍属于 Stage 1 `visual_processing`。这一步由 **FoundationPose** 估计物体在每一帧的位置和朝向。例如罐子开始在桌上，随后被抬起、移动，最后进入碗里；同一份网格需要在各帧对应到不同的位置与朝向。

这里的位姿有六个自由度：三维平移和三维旋转。物体形状由前面的网格给定，当前模块寻找把这份网格放进相机画面时应使用的变换。

### 为什么还要跟踪物体？只知道初始位置不够吗？

**网格和尺度解决“长什么样、多大”，位姿估计解决“放在哪里、朝向如何”。** 即使已经得到一个尺寸正确的罐子模型，仍需知道它相对机械臂的初始位置和朝向，才能把罐子摆到夹爪原轨迹能够接近的位置。这里最直接的必要信息是可靠的初始位姿。[物体初始摆放](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_scene_sim.py#L423)

**如果目标仅是启动一次动态抓取仿真，原则上不必已知物体整段真实轨迹。** 准备好物体模型、物理参数、初始位姿及机器人动作后，就能让物理引擎计算后续运动。当前 repo 额外跟踪整段视频，得到可检查的运动参考，并支持其逐帧指定物体姿态的回放模式；现有数据接口也按位姿序列组织。它们是当前实现保留整段序列的用途，不能据此说物理仿真本身要求提供每帧物体位置。

| 位姿序列在代码中的用途 | 罐子的位置怎样产生？ |
| --- | --- |
| 初始场景装配 | 从估计位姿取得初始位置和朝向，再结合几何与抓取位置修正进行摆放。 |
| 跟踪结果检查 | 把估计的三维框和坐标轴画回真实视频，检查它们是否随罐子移动，发现漂移。 |
| `is_kinematic=True` 回放 | 代码逐帧直接设置物体的位置和朝向，并关闭接触，用于按记录展示运动；物体照着走不代表夹爪在物理上抓住了它。 |
| 抓取测试使用的 `is_kinematic=False` | 初始化后只给机器人发送目标动作，调用 `mj_step` 推进接触与动力学。罐子的运动由仿真产生，不逐帧写入视觉跟踪位置。 |

例如，真实视频里罐子最终到了碗中，但动态仿真中夹爪抓空，罐子仍可能留在桌上。这种差异正是回放要暴露的问题。这里的跟踪结果也是视觉估计，不能当成无误差的真值。[两种模式的实际分支](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_scene_sim.py#L575) · [抓取测试启用动态模式](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_sysid/skills/probe_grasp.py#L271)

### 输入怎样组织，尺度怎样使用？

每个网格生成成功的物体单独运行一次跟踪，输入包括网格、单帧尺度记录、所选机位的左眼 RGB 序列、深度、内参，以及该物体的逐帧 mask。来源机位沿用分割结果，确保图像、深度和 mask 相互对应。

```text
罐子网格 + 尺度记录
第 i 帧 RGB + 深度 + 相机内参 + 可用的罐子 mask
                         ↓ FoundationPose
               第 i 帧罐子的位置与朝向
```

**尺度接口存在一个实际差异。** `PoseTrackingInput` 默认传 `icp_scale_num_frames=20`，下层脚本从序列前 20 帧中存在的 `scale/<object>/frame_*_meta.npz` 读取尺度并取中位数；它没有接收上一模块按关键帧筛选后写入 state 的 `median_scale`。缺少这 20 帧的尺度记录时会回退到 1.0。参数名保留 `icp` 字样，但这段代码实际读取的是当前尺度文件并缩放网格。[wrapper 默认参数](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/_toolkit/pose_tracking.py#L30) · [尺度读取](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/third_party/FoundationPose/run_demo_foundationstereo_video.py#L71) · [应用尺度与回退](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/third_party/FoundationPose/run_demo_foundationstereo_video.py#L298)

所以这里应检查实际写出的 `init_scale.txt` 和 `scaled_mesh.ply`，不能仅看上一模块的汇总值就认为跟踪一定使用了它。该差异可能使跟踪网格与最终仿真网格的尺寸不一致；影响程度尚未实测。

### 第一帧怎样定位？它等于建模关键帧吗？

默认 `init_frame=-1` 表示自动找到**最早有非空 mask 的帧**。这是跟踪初始化帧，不一定等于之前为 SAM 3D 选择的建模关键帧。SAM 3 将分割向前传播后，较早的帧也可能已有 mask。

在初始化帧，程序调用 `register()`：利用 mask 和深度估计物体大致位置，生成多个旋转候选，使用 FoundationPose 的细化和评分模型，对照 RGB 与深度选择位姿。这里可理解为不断尝试“把罐子网格放在什么位置、转成什么角度，才能与当前观测对上”。[初始化帧选择](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/third_party/FoundationPose/run_demo_foundationstereo_video.py#L226) · [初始位姿估计](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/third_party/FoundationPose/estimater.py#L167)

### 后续怎样跟踪？跟丢了怎么办？

初始化之后，逐帧调用 `track_one()`，以上一帧位姿为起点，用新一帧 RGB 和深度细化位置与朝向。这样利用时间连续性，不必每帧都从全部候选重新搜索。[逐帧细化](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/third_party/FoundationPose/estimater.py#L258)

```text
最早有 mask 的帧 → register：找到初始位姿
                              ↓
下一帧 RGB + 深度 → track_one：从上一位姿继续细化
                              ↓
有当前帧 mask 时，检查预测轮廓是否与它重叠
   ├─ 重叠足够 → 继续跟踪下一帧
   └─ 重叠太低 → 用当前 mask 再次 register
```

当前下层脚本默认开启 `reinit_with_mask=1`，wrapper 没有覆盖该开关。它将网格按当前位姿渲染为 mask，与该帧分割 mask 计算 IoU（交集面积除以并集面积）；IoU 小于 0.3 时重新定位。若 `track_one()` 抛出异常且当前 mask 可用，也会尝试重新定位。没有可用 mask 时无法靠该分支修复，单靠 mask 检查也不能保证跟踪准确。[跟踪、轮廓比较与重新定位](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/third_party/FoundationPose/run_demo_foundationstereo_video.py#L349) · [默认开关](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/third_party/FoundationPose/run_demo_foundationstereo_video.py#L440)

跟踪从初始化帧向后执行，不会在这个循环中恢复更早帧的真实运动。后续模拟器读取时，会将初始化帧之前的空缺填为初始化姿态，隐含物体此前静止的假设；因此“每帧都有输入姿态”不一定意味着每帧都成功进行了视觉估计。

### 输出是什么坐标，怎样交给仿真？

每帧输出一个 4×4 矩阵 `T_cam_from_obj`：其中包含旋转与平移，表示如何把网格局部坐标变换到相机坐标。程序保存逐帧文本并打包为 `poses.npz`，同时输出三维框和坐标轴叠加在实拍画面上的检查图。

```text
<run_root>/poses/<对象名>/
├─ ob_in_cam/frame_000000.txt、frame_000001.txt、……
├─ poses.npz          打包的逐帧位姿
├─ track_vis/         位姿叠加检查图
├─ init_scale.txt     本次跟踪实际使用的尺度
└─ reinit_log.csv     重新定位记录
```

文件从实际初始化帧开始，上图的 `000000` 仅为初始化在第 0 帧时的示意。如果物体在补充机位跟踪，wrapper 会通过已有外参把打包位姿统一转换到主相机坐标系。后续再用主相机外参求逆，将物体位姿变换到机器人基座坐标系。[补充机位坐标转换](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/skills/pose_tracking.py#L46) · [位姿打包](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/_toolkit/pose_tracking.py#L132) · [模拟器读取与早期帧填充](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_scene_sim.py#L229)

这些是从真实视频估计的物体运动。在后面的动态抓取回放中，它们用于场景初始化等；机械臂按动作指令运动，罐子随后是否被带起由 MuJoCo 接触和动力学计算，不能把视觉位姿序列当成“强制罐子逐帧照着走”的抓取成功证据。

### agent 在这里负责什么，下一步是什么？

位姿估计和重定位由 FoundationPose 及程序执行。紧接着的 `tracking_critic` 会抽取最多四张均匀分布的叠加图，让配置的 VLM 判断三维框是否跟着真实对象走。该检查在当前主流程中只记录警告，不会因为 VLM 否决就自动重跑整段跟踪；它与上面由 mask IoU 触发的内部重定位是两层不同的检查。[跟踪审核](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/tracking_critic.py#L1) · [主流程的 warning-only 规则](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/orchestrator_prompt.md#L79)

接下来是视觉阶段的 `ground_ref` 和结果整理，再进入独立的 `geometry_prior` 阶段。本节依据源码核对，尚未运行该示范的位姿跟踪。

<a id="module-8"></a>

## 模块 8：视觉阶段收尾与场景文件交付

| 接口 · Stage 1 收尾 | 内容 |
| --- | --- |
| 输入 | 逐工具结果：对象网格、汇总尺度、跟踪位姿、相机与动作、对象角色 |
| 处理 | 选临时地面参考；按对象合并完整结果；转 OBJ 并导出 manifest |
| 输出 → 接收者 | `sysid_inputs/` 场景数据包 + 保留中间信息的 `state.json` → Stage 2 几何修正 |

位姿跟踪之后，先完成上一节提到的 `tracking_critic` 抽帧审核，再执行 `ground_ref`。视觉 agent 到这里结束，外层 Python 调用 `finalize()`，依次执行 `resolve` 与文件导出。整个 Stage 1 `visual_processing` 的交付物由此形成。[收尾入口](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/orchestrator.py#L469)

### `ground_ref` 与之前的支撑树有什么区别？

`support_tree` 为各物体记录“由谁支撑”，`ground_ref` 则从场景对象中选一个地面参考对象。它优先从分割正常通过的对象中选，排除机器人和抓取目标；有多个候选时让 VLM 看第一帧判断，只有一个时直接选它。例如对象只有罐子、碗、机械臂且罐子为抓取目标，碗通过分割时就会成为唯一候选。这并不表示起初罐子一定放在碗里，也不会改写前面识别的支撑关系。[候选过滤与选择](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/ground_ref.py#L47)

**当前主流程的最终支撑平面由后面的 `geometry_prior` 决定。** `ground_ref` 选出的名字先写入场景说明；几何阶段随后根据支撑树及物体网格计算平面高度，将 `ground.reference` 改成 `GROUND`，并写入 `ground.offset`。因此这里的“选参考对象”还没有生成最终桌面，也不负责静态背景重建。[后续覆盖该字段的代码](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_geometry_prior/mesh_axis_align.py#L994)

### 为什么还需要 `resolve`？

此前结果按工具存放：分割工具一份、网格工具一份、尺度工具一份、跟踪工具一份。后面的场景构建需要按物体读取一整套信息。`resolve` 将它们按对象名称合并，并筛选真正具备所需产物的对象：

```text
同一个罐子：
  mesh_recover → 网格生成成功
  mesh_scale   → 至少有一帧有效尺度
  pose_tracking → 跟踪产物成功
          ↓ 三项都具备
  resolved_objects 中的罐子：网格路径 + 尺度路径 + 位姿路径
```

局部工具曾返回 `ok=true`，不代表所有对象都成功。因此这一步会丢弃只有部分结果的对象，并记录提示。**第一个抓取目标必须保留**：在当前例子中，若罐子没有完整结果，就报错停止，不能仅保留碗却声称场景已准备好。若只是其他对象失败，仍可能交付简化后的场景，但它不再完整复现原场景中的全部对象。[对象交集与抓取目标检查](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/resolve.py#L103)

`resolve` 同时将每个对象的汇总尺度写成 `[s,s,s]` 的 `.npy` 文件，整理相机 ID、抓取目标、参考画面和可用的机器人 mask。这里没有额外 VLM 调用。

### 最后导出哪些文件？`manifest.yaml` 是什么？

导出器将保留对象的 GLB 网格转为后续代码读取的 OBJ，整理尺度与打包位姿、相机参数、机器人轨迹、参考画面和视频，并生成 `manifest.yaml`。以下罐子、碗目录名仅为示意，实际使用识别出的对象名称：

```text
<run_root>/sysid_inputs/
├─ manifest.yaml
├─ objects/
│  ├─ <罐子对象名>/
│  │  ├─ visual.obj
│  │  ├─ scale.npy
│  │  ├─ foundation_pose.npz
│  │  └─ track_vis/
│  └─ <碗对象名>/
│     └─ 同类文件
├─ cameras/
│  ├─ intrinsics.txt
│  └─ extrinsics.npz
├─ robot_traj.h5
└─ real/
   ├─ first_frame.png
   ├─ video.mp4
   └─ robot_mask.png（有可用 mask 时）
```

`manifest.yaml` 是这次场景的说明与文件索引：列出对象名称、网格/尺度/位姿路径、初始化帧、机器人与夹爪类型、动作轨迹、相机参数、抓取目标及地面参考。`state.json` 则继续保留阶段执行结果、审核记录、支撑树等中间信息，后面的几何阶段仍会读取它。[文件导出](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/outputs.py#L73) · [manifest 字段](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/outputs.py#L309)

### 这时已经能进行物理抓取了吗？

**此时交付的是后续阶段继续加工的场景数据包。** 几何朝向、支撑高度等还要修正；质量在没有明确输入提示时暂不写入，后续由物理先验阶段补充；碰撞几何和机器人场景装配也尚待执行。该目录名虽然叫 `sysid_inputs`，视觉阶段结束并不等于 MuJoCo 抓取验证已完成。

紧接着进入顶层 Stage 2 `geometry_prior`，利用网格、位姿、真实参考图和支撑树修正物体朝向及初始摆放。该阶段会继续修改这里生成的文件与 `manifest.yaml`。

<a id="visual-save"></a>

## 中间产物保存点：视觉阶段结束

**这里保留产物、排查明显失败，第一次重点验收放到后面的 `scene_view_repair` 结束。** 到 Stage 1 `visual_processing` 的 `finalize` 完成，我们应该已经把一段真实演示转换成“对象网格、真实尺寸估计、物体位姿序列，以及关联的相机和机器人数据”。这是一个可检查、可继续加工的视觉场景数据包；尚未完成物理场景与抓取验证。以下清单保留用于排错，不要求在几何修正前完成场景布局验收。

以“机械臂把罐子从桌上放进碗里”为例，此时应能回答：罐子和碗各自长什么样、大约多大、开始在哪里，以及视频中罐子如何移动。机器人使用哪种已有模型、对应哪段动作轨迹，也应在数据包中明确。机器人模型由外部提供，视觉阶段没有从视频生成机械臂模型。

### 应该拿到什么，怎样检查？

下表是建议加入复现流程的人工检查项，**不是 repo 已实现的自动验收门槛**。当前尚未实际运行该示例，不能把这份清单当成已经通过的结果。

| 应有产物 | 查看哪里 | 重点检查什么 |
| --- | --- | --- |
| 任务所需的对象及支撑关系 | `state.json`、`sysid_inputs/manifest.yaml` | 罐子、碗等关键对象是否保留；抓取目标是否正确；“谁支撑谁”是否合理。不能只确认第一个抓取目标存在。 |
| 对象分割 | `segmentation/<对象>/masks/`，配合相同机位、相同帧的 RGB | mask 是否圈住正确对象，有没有把夹爪或桌面混进去；抓取、遮挡时是否明显丢失。 |
| 每个对象的三维表面 | `meshes/<对象>.glb`、导出的 `objects/<对象>/visual.obj` | 旋转查看模型，确认形状可辨认、没有明显缺块或多余连接。例如碗口是否被错误封住，这会影响之后的交互。隐藏表面仍是模型推测。 |
| 米制深度与对象尺度 | `seq/<机位>/depth/`、`objects/<对象>/scale.npy` | 深度是否有有效值，缩放后的尺寸是否符合实物量级。还应比较 `poses/<对象>/init_scale.txt` 与导出尺度，排查前述跟踪和导出使用不同尺度的问题。 |
| 对象位置、朝向与随时间的变化 | `poses/<对象>/poses.npz`、`track_vis/`；导出的 `foundation_pose.npz` | 初始摆放是否对应画面；抽看抓取前、抬起、移动、放下等关键时刻，三维框是否随对象移动，有没有漂移、突跳或跟到别的对象。 |
| 下游可读取的完整输入 | `sysid_inputs/` 内的 manifest、相机文件、`robot_traj.h5`、参考视频 | 文件引用是否有效，机器人类型是否匹配，帧号、机位和坐标约定是否对应同一条演示。 |

这里的核心检查可以画成：

```text
同一机位、同一时刻的真实画面
              ↕ 对照
物体网格 × 实际尺度 × 估计位姿 → 是否落在画面中的正确对象上？
              ↓
再检查关键对象是否齐全、支撑关系是否合理、下游文件是否完整
```

`track_vis` 的三维框和坐标轴能帮助发现明显错位，但它们贴合画面仍不能证明网格表面、隐藏形状或深度准确。应结合网格本身、尺度和原始画面检查，而非只看一张叠加图。

另一个容易误读的文件是 `real/first_frame.png`：当前导出可能取第一个抓取对象的首张可用跟踪可视化图，可能含叠加标记，也不保证是主机位的原始第 0 帧。比较时必须确认实际机位和初始化帧。相关严格导出检查默认关闭，其内置的“主机位、第 0 帧”假设也不适用于所有合法结果。[参考图检查的限制](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/outputs.py#L123)

### “通过”代表什么？哪些问题应先停下来？

建议把通过定义为：**任务关键对象具备可用网格、合理尺度和可解释的初始位姿，跟踪没有明显失效，且下游所需文件完整。** 这说明值得继续做几何修正和物理装配。repo 没有给出统一的量化准确率门槛，不能凭流程完成就声称达到某个厘米级精度。

若抓错对象、关键容器被丢弃、尺度明显异常、机位混用或跟踪严重漂移，应回到相应视觉模块排查。小幅朝向或支撑高度误差则是下一阶段 `geometry_prior` 要处理的内容，可以记录后继续，不必要求这里已经完美贴桌。

尤其要区分：

- 程序完成：`resolve` 能凑齐一组可导出的对象；非首个抓取目标仍可能被丢弃，审核警告也不一定阻断流程。
- 视觉检查通过：人工确认这组对象与估计结果足以支持当前任务。
- 物理验证通过：还要完成碰撞几何、质量等参数、机器人场景装配及动态回放，才能判断夹爪是否真的碰到、夹住并带动物体。

<a id="background-scope"></a>

### 没有静态背景吗？与之前讲的前景、背景两层是什么关系？

**论文的完整方案有静态背景，但当前公开刚体主流程的视觉阶段没有交付重建后的静态背景。** 前面“前景网格 + 静态 3DGS 背景”的解释来自论文；这里沿代码检查实际产物，两者需要明确区分。

| 所说的“背景” | 在视觉阶段结束时的状态 |
| --- | --- |
| 原始照片、视频中的桌面和远处环境 | 仍在参考 RGB 与视频里，但这些是观测画面，不是独立的背景三维资产。 |
| 去除前景、补全遮挡后重建的静态 3DGS 背景 | 论文描述了这条路径；公开版本 `880389b` 的刚体主流程中未找到串联调用，因此不列为视觉阶段的已有产物。 |
| 托住物体的桌面碰撞平面 | 后续几何阶段确定高度、场景装配时创建；它是简化的物理支撑面，不包含真实桌面纹理与远处环境。 |

当前对象发现提示词明确排除墙、地板等永久背景，也排除桌面（除非桌面本身是操作对象）。后面的场景一致性检查同样明确只渲染重建对象和参考平面，不渲染场景背景。因此不能把“整个视觉阶段跑完”理解成“论文的前景、背景两层都重建完了”。仓库包含通用 3DGS 代码，也不等于这条刚体流水线已经接入背景训练与合成。[对象发现的范围](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/object_discovery_prompt.md#L1) · [场景检查的渲染范围](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/scene_mismatch_prompt.md#L1) · [后续创建碰撞平面](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/droid_sim/scene/robot_scene_sim.py#L484)

例如拿走罐子后，完整外观复现还需要露出补全后的桌面纹理；视觉阶段只交付罐子等任务对象及相关数据，没有生成这片可独立渲染的背景。若复现目标包含论文的逼真画面，静态背景应另列为待核实、待补齐的环节，不能默认后续某个 stage 会自动完成。[论文背景补全与分层渲染的说明](purpose.md#静态背景为什么要补全补的是什么)

### 如何停在这里，再从下一阶段继续？

沿用[单条 DROID 演示准备文档](droid-one-episode.md)的配置路径，在模型环境、权重与后端凭据已配置后，可以运行：

```bash
python -m ar2s.run_pipeline \
  --input outputs/run_pipeline/droid_one_rpl/visual_droid_one_rpl.py \
  --until visual_processing \
  --no-cleanup
```

`--until` 包含指定阶段，因而会完成视觉导出后停止；`--no-cleanup` 保留中间产物，便于检查。检查后使用同一配置、同一输出目录继续：

```bash
python -m ar2s.run_pipeline \
  --input outputs/run_pipeline/droid_one_rpl/visual_droid_one_rpl.py \
  --start-from geometry_prior \
  --until scene_view_repair \
  --no-cleanup
```

这会继续执行几何修正和场景修复，并停在[检查点 1](#checkpoint-1)；若只想运行几何阶段，将停止参数改为 `--until geometry_prior`。后续阶段会修改部分视觉导出文件，需要保留此阶段产物作对比时，应先复制保存 `state.json` 和 `sysid_inputs/`，并保留原始视觉中间产物。以上是源码支持的运行方式，本次没有实际执行重建。[阶段范围及保留产物参数](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/run_pipeline.py#L714)

<a id="module-9"></a>

## 模块 9：几何先验修正 `geometry_prior`

| 接口 · Stage 2 | 内容 |
| --- | --- |
| 输入 | `sysid_inputs/` 中的网格/尺度/位姿/相机/实拍 + `state.json` 的支撑树与分割 |
| 处理 | VLM 选择轴对齐与 180° 旋转候选；程序按支撑关系修正高度 |
| 输出 → 接收者 | 原地更新网格、位姿、manifest；保存 `geometry_priors.json` 和候选图 → Stage 3 场景检查 |

这是顶层 Stage 2。前面每个物体独立恢复网格、尺度和位姿，即使都产出了文件，组合起来仍可能出现碗口朝下、物体倾斜、两个本应放在同一桌面的物体底部高度不一致等问题。**这一步用候选渲染与真实画面对照，修正朝向，再利用支撑关系调整竖直位置。** 它读取已导出的 `sysid_inputs/` 和 `state.json`，直接更新场景数据包。[实际调用顺序](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_geometry_prior/apply.py#L127)

### 输入是什么，为什么现在要用支撑树？

输入包括对象网格与尺度、FoundationPose 位姿、相机参数、真实视频、分割信息，以及 `state.json` 中的 `support_tree.relations`。程序先把相机坐标中的物体位姿变换到世界坐标，再按支撑树从父对象到子对象处理。

在“罐子从桌上放进碗里”的例子中，若初始画面里罐子和碗都在桌上，初始支撑关系应是：

```text
GROUND（共同桌面）
├─ 罐子
└─ 碗
```

这里不能因为罐子最终要进入碗，就预先把它记成由碗支撑。若初始状态确实是物体放在另一个物体上，则先修正下面的支撑物，再根据其高度摆上面的物体；这就是前面识别支撑关系的具体用途。[父子处理顺序](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_geometry_prior/mesh_axis_align.py#L1333)

### 第一步：六个候选中，哪种朝向符合真实画面？

`mesh_axis_align` 对每个对象生成六个候选：让网格自身的 `+X、−X、+Y、−Y、+Z、−Z` 依次指向世界的正上方。每个候选都是对原朝向施加一次旋转，并根据支撑关系计算对应的高度偏移。程序把候选放入场景，从已标定机位渲染，再让配置的 VLM 与实拍比较并选一个。

```text
已有碗网格 + 位姿 + 尺度
           ↓
六个“哪个局部方向朝上”的候选
           ↓ 从真实相机机位渲染
真实画面中的碗 ↔ 六张候选图
           ↓ VLM 选择
采用所选旋转，更新位姿与高度偏移
```

这不是要求所有物体都站立：细长物体平躺时，可以是它的某个横向局部轴朝上。它也不是在任意角度中连续搜索，只有六个轴对齐候选，因此带有“某个网格轴应与世界竖直方向对齐”的假设，无法保证适合任意斜靠姿态。

选定后，同一个世界坐标旋转修正会应用到该物体的所有已存位姿；位姿矩阵中的平移保持不变，竖直偏移另写入 manifest 的 `pos_offset.z`。因此它不重新运行 FoundationPose 跟踪。[候选生成](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_geometry_prior/mesh_axis_align.py#L1076) · [选择与位姿改写](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_geometry_prior/mesh_axis_align.py#L1276)

### 高度怎么修？桌面高度从哪里来？

对子物体，程序计算旋转后网格顶点的最低高度，再把它移到父物体最高点处：

```text
子物体竖直偏移 = 父物体最高点高度 − 子物体当前最低点高度
```

例如一个物体应放在平顶盒子上，而它的底部比盒顶高了 2 cm，就将它下移 2 cm；这是说明公式的假设数值，不是本次运行结果。

直接由 `GROUND` 支撑的物体决定共同桌面高度。只有一个这样的对象时，先保留其估计位置，让平面贴到它底部。有多个时，例如罐子和碗，程序让 VLM 根据跟踪可视化选择位姿估计较可信的对象，用其底部作为共同高度，将其他根对象上下移动到同一平面。VLM 选择失败时，代码回退到网格竖直高度最小的根对象。最后写入 `ground.reference=GROUND` 和 `ground.offset`；这是依据物体推定支撑平面，不是恢复桌面纹理或精细桌面形状。[共同平面与回退规则](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_geometry_prior/mesh_axis_align.py#L1397)

**这套支撑处理是几何近似。** “子物体最低点贴父物体最高点”对平顶支撑较直观，但碗的最高点通常是碗沿；物体放在碗内时，真正承托它的是内底或内壁。该公式不会自动求出凹面中的正确接触位置，所以支撑树正确也不保证摆放正确。它也没有在这一步通过重力下落和碰撞仿真求稳定姿态。

### 第二步：再检查是否需要旋转 180°

`mesh_orient` 对每个对象渲染四种情况：保持原状，以及绕网格局部 X、Y、Z 轴分别旋转 180°，让 VLM 对照实拍选择。可用于进一步检查碗口朝向、非对称物体正反等问题。实现的候选覆盖三个局部轴，不能简单说它只是在水平面里转方向。

这一步直接旋转 `visual.obj` 的顶点，旋转中心取顶点平均位置，避免绕偏离物体中心的局部原点旋转时把可见物体一起移走。原网格备份为 `visual_pre_orient.obj`，此步不改位姿序列。若发生旋转，`apply_geometry_priors` 随后根据最终网格重新计算支撑高度，因为非对称网格翻转后最高点、最低点可能变化。[四种候选与网格改写](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_geometry_prior/mesh_orient.py#L419) · [翻转后重新计算高度](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_geometry_prior/apply.py#L220)

### 输出什么，agent 在这里做了什么？

| 输出或修改 | 含义 |
| --- | --- |
| 对象的 FoundationPose 位姿存储 | 应用选中的轴对齐旋转，保留对齐前备份。 |
| `objects/<对象>/visual.obj` | 若选择了 180° 旋转，则更新网格并保留原件。 |
| `manifest.yaml` | 更新对象 `pos_offset.z`、共同支撑平面的 `ground.offset` 与 `ground.reference`。 |
| `geometry_priors.json` | 记录各对象候选选择、修正结果、跳过原因或错误。 |
| 候选对照图 | `axis_align_tmp/axis_align_panel_<对象>.png`、`orient_panel_<对象>.png` 等，便于人工回看 VLM 的依据。 |

**VLM 负责在程序生成的候选中做视觉选择，并在多个桌面根对象中选择可信参考。** 候选旋转、渲染、支撑高度计算与文件修改由程序执行。这一阶段是固定顺序调用这些组件，并非 agent 自由规划如何重新建模。

结果仍要在我们选定的检查点验收：例如各对象修正可能失败，且六候选朝向比较当前固定取真实第 0 帧，而位姿取最早可用帧；若初始化较晚且物体已移动，就需检查比较时刻是否匹配。[参考帧选择](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_geometry_prior/mesh_axis_align.py#L1133)

接下来是 `scene_view_repair`，检查组合后的任务场景与实拍是否一致，并尝试修复明显问题；完成它后再做第一个重点检查点。本节依据源码，尚未实际运行几何修正。

<a id="module-10"></a>

## 模块 10：双视角场景检查与修复 `scene_view_repair`

| 接口 · Stage 3 | 内容 |
| --- | --- |
| 输入 | 几何修正后的主场景、发现/保留对象清单、两机位实拍与标定；修复需第二机位输入 |
| 处理 | 找缺失或不一致对象；必要时换机位重建；逐对象选择、替换并重新调整高度 |
| 输出 → 接收者 | 最终 `sysid_inputs/` + `scene_view_repair/` 对照图与报告 → 检查点 1 人工验收，再进入后续阶段 |

这是顶层 Stage 3，也是我们选定的第一个重点检查点之前的最后一个模块。**它先找出遗漏或明显重建不对的物体；有问题时，以另一台相机为主视角重新生成一套候选场景，再逐对象选择保留原版或采用新版。** 这里的两个视角指两台外部相机的机位，每台仍有自己的双目视频；不是一台双目相机的左眼与右眼。[阶段入口](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/scene_view_repair.py#L84)

### 怎么知道哪些对象有问题？

第一种检查由程序完成：比较 `state.discovered_objects` 与 `state.resolved_objects`，找出发现过、但最终没有交付的非机器人对象。例如一开始发现了碗，后来因分割、网格、尺度或跟踪失败而未能导出，就列为缺失。虽然源码部分注释只提到 mask 失败，实际集合比较覆盖所有未进入 resolved 的原因。它不能发现一开始就完全没被识别出来的对象。[缺失对象检测](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/scene_view_repair.py#L340)

第二种检查让 VLM 看场景对照图：

| 相机机位 | 真实观测 | 当前重建 |
| --- | --- | --- |
| 主机位 A | A 拍到的真实画面 | 从 A 的标定机位渲染所有重建对象 |
| 补充机位 B | B 拍到的真实画面 | 从 B 的标定机位渲染同一组对象 |

例如一个罐子在 A 看起来正好对齐，但实际离相机太近，换到 B 可能明显偏离真实罐子的位置。两个机位能帮助暴露单个视角不容易判断的深度与形状问题。输入缺少可用的第二机位时，检测仍可只看主机位，但后面的换机位重建需要第二路输入。

VLM 检查位置、朝向、尺寸和形状，报告明显不一致的对象。这里是粗筛：提示词允许约一个物体半径的位置偏差，并提示关注尺寸超过约两倍或不足一半等明显异常；这些是给 VLM 的判断提示，不是程序计算的误差指标或精度保证。渲染只包含任务对象及参考平面，不包含机器人和完整静态背景。[场景检测调用](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/scene_view_repair.py#L359) · [检测提示词](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/scene_mismatch_prompt.md#L1)

### 发现问题后，具体怎样修？

假设当前版本中的罐子没有问题，但碗被重建成了接近封闭的块状物。程序会交换主、补充机位的输入属性，在相邻的 `<run_root>__v2/` 目录重跑**整个视觉阶段和几何修正阶段**，得到另一套场景。它不是只让 VLM 修补碗口，也不是只对碗重跑一次 SAM 3D。第二机位可能更容易看清碗口，因此有机会生成更好的候选；这是修复机制的示例，不是实测结果。

```mermaid
flowchart TD
    main["主场景 + 实拍 + 相机标定"] --> detect["找缺失对象；VLM 检查场景不一致"]
    detect --> problems{"有问题对象？"}
    problems -->|否| keep["保留当前场景<br/>保存检测图和报告"]
    problems -->|是| rebuild["以另一机位为主重跑<br/>视觉阶段 + 几何修正<br/>或复用已有 __v2 候选场景"]
    rebuild -->|构建失败或缺少可用候选| failed["保留主场景；记录未修复与错误"]
    rebuild -->|得到候选| exists{"主场景已有该对象？"}
    exists -->|没有| adopt["候选中找到对应对象则收录<br/>找不到则记录无法修复"]
    exists -->|有| compare["两候选分别从两机位渲染<br/>VLM 对照实拍二选一"]
    compare -->|原版较好| original["保留原对象"]
    compare -->|新版较好| swap["替换网格、尺度和位姿<br/>转换相机坐标并调整高度"]
    adopt --> final["保存最终场景渲染与报告"]
    original --> final
    swap --> final
    keep --> human["检查点 1：人工对照最终结果<br/>流程结束不等于验收通过"]
    failed --> human
    final --> human
```


如果相邻候选目录已经有 `manifest.yaml`，当前实现会复用它。复现时应确认它属于这次输入和配置，不能把“文件存在”直接理解为候选已完整重建且仍适用。[重建与复用分支](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/scene_view_repair.py#L122)

### VLM 怎样比较两个候选？会融合两个网格吗？

对主场景已有的问题对象，VLM 最多收到六张图：机位 A 的实拍、候选 A 渲染、候选 B 渲染，以及机位 B 的同样三张图。候选各自单独渲染，并统一使用洋红色，主要比较几何轮廓、大小和摆放，减少纹理差异的影响。

比较优先级是：**形状和尺寸 → 位置 → 朝向**。如果新版碗确实像一个开口容器，即使摆放还有些偏差，也可能优于位置正确但碗口封闭的原版。当前是二选一，没有把两个网格融合成一个模型。提示词甚至要求“两者都不好时选较不差的一个”，所以被选中只代表相对更合适，不代表达到验收标准。[候选比较](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/scene_view_repair.py#L489) · [比较优先级与强制二选一](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/object_view_compare_prompt.md#L1)

若主场景完全缺少该对象，则没有两个版本可比：第二套场景找到匹配对象后直接收录，再校正高度；两边都没有则记录无法修复。跨场景名称按精确匹配、唯一子串或唯一末尾词匹配，歧义时不猜测。因此对象名称匹配也是修复能否成功的一个条件。

### 采用新版时，究竟替换哪些数据？

程序备份原对象，然后替换网格、尺度和位姿序列，更新初始化帧。新版位姿原本属于另一台主相机坐标系，必须用已有外参转换：

```text
对象 → 新版主相机坐标 → 共同世界坐标 → 原主相机坐标
```

这样主场景才能统一解释所有物体的位置。替换后还会根据主场景的支撑关系重新计算该物体的竖直偏移。若存在与旧网格对应的碰撞几何，而新版没有碰撞几何，就删除过时的碰撞数据，留给后续场景准备重新生成。[资产替换与坐标转换](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/scene_view_repair.py#L584) · [重新调整支撑高度](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/scene_view_repair.py#L694)

### 完成后，检查点具体看哪些文件？

```text
<run_root>/scene_view_repair/
├─ report.json
├─ detect/
│  ├─ real_primary.png、sim_primary.png
│  └─ real_secondary.png、sim_secondary.png（有可用第二机位时）
├─ compare_<问题对象>/          两个候选与实拍的对照图
└─ after_sim_primary.png、after_sim_secondary.png
```

`detect/` 保存最初检测时的图。如果没有发现问题，函数直接返回，这时没有 `compare_*` 或 `after_sim_*` 是正常的。若走过修复分支，末尾会保存修复后的场景渲染；候选场景构建失败等提前返回也可能没有最终图。主交付仍是 `<run_root>/sysid_inputs/`，`__v2` 是提供替代对象的候选来源。

在第一个重点检查点，将真实图与**最终采用版本**的渲染并排看：是否还漏对象，形状与大小是否合理，两个机位中的位置和朝向是否对应，支撑高度是否明显异常。同时读 `report.json` 的 `unrepairable`、`v2_build_error` 和每个对象的 `action`。`repaired` 列表也包含 `kept_view1`（保留原版），不能把列表长度当成成功修复数量。

**这里没有“反复修改直到通过”的自动闭环。** 代码进行一轮检测、候选重建和逐对象选择，最后输出场景图，没有再次调用全场景 VLM 检测确认所有问题消失。检测 VLM 若返回 `None`，当前也不会自动将其视作不通过；若同时没有缺失对象，甚至可能进入“未发现问题”的返回分支。因此需要结合日志与对照图验收，不能只看流程完成或空问题列表。[检测返回分支](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/scene_view_repair.py#L104) · [逐对象处理与最终渲染](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/scene_view_repair.py#L163)

还有时刻一致性的限制：真实图默认取第 0 帧，场景中的各对象却取各自最早可用位姿。若某对象较晚才初始化，而且此前已经移动，比较的可能不是同一时刻；应检查各对象 `init_frame`，必要时人工使用对应帧，不能把这种差异直接归因于重建错误。[场景加载与实拍取帧](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/subagents/scene_view_repair.py#L220)

到这里可以执行我们约定的任务场景布局验收。VLM 负责发现视觉问题与比较候选，程序负责重跑流程、转换坐标和替换资产；物理交互是否成立仍待后续验证。本节依据源码，尚未实际运行或查看该示例的重建结果。

<a id="checkpoint-1"></a>

## 检查点 1：几何修正后，任务场景的三维布局是否合理？

**第一次重点验收放在 `geometry_prior` → `scene_view_repair` 之后。** 修正后再看场景，更容易判断真实演示中的任务物体是否被还原成合理的三维布局。此时可以把相同机位、对应时刻的真实画面与仿真渲染并排比较；前面的逐对象文件检查则用于定位发现的问题。

| 验收项 | 看什么 | 不通过时回查 |
| --- | --- | --- |
| 对象齐全 | 罐子、目标碗等任务关键对象都在最终 manifest 和渲染中 | 对象识别、分割、resolve 丢弃记录、候选收录 |
| 形状与尺寸 | 碗应有开口，罐子比例合理；从两个机位看大小都对应 | SAM 3D 网格、尺度记录、候选选择 |
| 位置与朝向 | 从两个机位看都落在对应对象处，容器开口、长轴方向合理 | 标定与帧号、位姿、几何修正、资产替换 |
| 支撑关系 | 无明显悬空或穿插；凹形容器接触需单独看 | 支撑树、网格底部/顶部近似、pos_offset.z |
| 对照有效 | 真实图与估计位姿对应的机位和时刻正确；使用最终版本的渲染 | init_frame、detect 与 after_sim 的版本区别 |
| 结果可追溯 | 记录未修复对象、候选选择和错误，不能只看流程完成 | geometry_priors.json、report.json 与运行日志 |

本例有两个已标定机位，应结合两个视角验收，避免一个视角看着对齐、另一个视角却暴露深度偏差。

这里的“场景”指重建的任务对象及参考平面。当前用于一致性检查的渲染不包含机器人和完整静态背景；这个检查点也不验证整段动态运动或抓取成功。内部机制见前文[模块 9](#module-9)、[模块 10](#module-10)。

验收时还需查看 `<run_root>/scene_view_repair/report.json` 及保存的对照图，确认是否存在未修复对象或执行错误。修复阶段允许失败后继续，因此“已经运行到这里”本身不能算人工验收通过。[修复阶段及失败处理](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/run_pipeline.py#L247)

### 如何运行到这里停止？

模型环境、权重、VLM 凭据及输入准备完成后，从头运行到这个检查点：

```bash
python -m ar2s.run_pipeline \
  --input outputs/run_pipeline/droid_one_rpl/visual_droid_one_rpl.py \
  --until scene_view_repair \
  --no-cleanup
```

如果已有视觉阶段产物，使用同一配置与输出目录继续：

```bash
python -m ar2s.run_pipeline \
  --input outputs/run_pipeline/droid_one_rpl/visual_droid_one_rpl.py \
  --start-from geometry_prior \
  --until scene_view_repair \
  --no-cleanup
```

此处记录的是计划采用的验收位置与源码支持的命令，本次尚未实际运行。

<a id="astra63-redesign"></a>

## 额外思考：按检查点 1 的输出重新设计，GPT-6.3-Astra 可以省掉哪些模块？

**目标是直接交付检查点 1 所需的初始三维布局，因此可以重新审视整段分割、跟踪和多个独立判断阶段是否必要。** 这比单纯将原有 VLM backend 换成 Astra 更可能减少流程复杂度。以下是替代方案与实验判断，前文仍描述原 repo；本次没有修改代码，也没有用 Astra 运行重建。

### 已确认的能力与尚未验证的部分

2026-12-15 核对的官方资料显示，GPT-6.3-Astra 已于 12 月 11 日发布，支持图像输入、结构化输出、函数调用；Responses API 的 `video_read` 工具允许模型自行选择视频时间段、采样帧率并回看片段。Persistent reasoning 支持在多次工具调用中持续检查与重试，当前为 beta。[模型页](https://developers.openai.com/api/docs/models/gpt-6.3-astra) · [发布记录](https://developers.openai.com/api/docs/changelog) · [视频理解](https://developers.openai.com/api/docs/guides/tools-video-understanding) · [持续推理](https://developers.openai.com/api/docs/guides/persistent-reasoning)

这些能力支持“让一个 agent 看视频、选证据、调用几何工具并反复检查”的设计，但**上述官方资料没有给出直接输出像素级 mask、米制深度、可交互物体网格或精确 6D 位姿的准确率保证**。模型页面的原生输出是文本，三维资产可以经模型编写代码、调用 Blender 等工具产生；这属于模型与执行工具的组合。旧 `purpose.md` 中对原版 GPT-6 Astra 的讨论，不能直接当成 6.3 的实测结论。

### 首先减少输出需求：我们到底要保留什么？

对于当前检查点，最小交付可以是：每个任务物体的网格、米制尺寸、**同一个初始时刻**的位置和朝向、支撑关系及参考平面，再加相机参数、渲染对照图与来源记录。已有机器人动作和模型类型继续保留，以便后续接入仿真。

整段物体位姿与整段 mask 对这个初始布局验收不是必需的。若初始帧被遮挡，可以用其他时刻或机位补充形状证据，但必须将最终位姿确定到选定初始时刻；不能把“后来拿起的罐子位置”和“第 0 帧的碗位置”拼成一个虚假的初始场景。必要时仍需要局部跟踪或多个时刻的估计。

原代码的 `resolve`、几何和渲染接口读取 FoundationPose 文件等约定，所以这是一个需要改接口或增加适配层的分支方案，**不能在现有流水线中直接跳过跟踪就期待后续照常运行**。若适配层写入单帧位姿，应明确标记为初始位姿估计，不能当作整段成功跟踪。

### 按模块的输入输出判断去留

下面保留讨论中的明确判断，再逐项展开“具体怎么做、原输出由谁补上”。“很适合”“值得尝试”是工程判断，尚无这条 episode 的替代成功率。

| 检查点前的模块 | 我的判断 |
| --- | --- |
| 1 输入整理 | 保留薄的程序适配层。SVO 解码、已有标定的读取、时间对应和格式转换仍需执行。 |
| 2 对象识别、抓取目标、支撑树，以及选机位/选帧 | **很适合合并给 Astra。** 让它查看视频，统一输出对象、角色、初始关系和关键帧，不必拆成多个独立判断流程。 |
| 3 整段视频分割 | **可以先缩成关键帧分割。** 若改走直接 Blender 建模、不再调用依赖 mask 的下游工具，甚至可能不需要这个模块。 |
| 4 SAM 3D 网格生成 | **Astra + Blender 很值得尝试替代规则物体。** 罐子用圆柱、碗用带内腔的旋转截面，再根据观测调整。复杂物体能否替代仍需实验。 |
| 5 双目深度 | 可以只算必要帧。**暂时保留可靠的米制测量来源**，不能把“看起来多大”当成实际尺寸。 |
| 6 独立尺度估计 | 如果 Blender 已按测得尺寸建模，这一步可以消失；沿用任意尺度的 SAM 3D 网格时仍需要。 |
| 7 整段物体跟踪 | **最值得先省掉。** 检查点只需要初始布局，可以改为初始位姿估计。省掉它主要因为需求缩小，而非 Astra 已替代精确跟踪。 |
| 8 导出 | 保留简单、确定性的文件和坐标校验，再输出场景包。 |
| 9 几何修正 + 10 双视角修复 | **很适合合成一个 Astra 驱动的“渲染—检查—修改”任务。** 调用 Blender/几何工具局部修物体，不必固定六个朝向、四种翻转，或总是换机位重建整套场景。 |

### 模块 1：保留的“薄适配层”具体做什么？

**原输入是 SVO、已有标定、metadata 和动作记录；输出是后面能一致读取的视频、标定、动作与路径清单。** 即使 Astra 能看视频，ZED 的 SVO 仍要通过 SDK 解码，内参和基线必须对应导出的画面，各机位时间还要与动作记录对上。

新方案保留这些确定性转换，只把“选哪个机位更容易看清罐子”交给后面的统一视频理解任务。程序给每路视频附上相机 ID、时间戳和标定引用；Astra 选择某一帧后，程序能够取回原始分辨率的那一帧及同一时刻的右眼图，而不是拿经过任意缩放的预览图直接做双目测量。

**删掉的是独立的选机位判断流程；保留的是数据正确对应的保证。** 验证时检查相机序列号、帧时间、内参/基线和动作索引能否对应。本项目使用已有外参，不把“读取标定”改成让模型猜相机位置。

### 模块 2：把多个判断合并后，Astra 应该交付什么？

原实现分别识别对象、抓取目标、支撑树和关键帧。新方案可给 Astra 两路带相机身份的视频和任务描述，让它在同一次有上下文的任务中查看、回看片段，再交付一份结构化场景说明。**合并成一个任务不代表只调用一次模型；模型仍可能多次读取视频。**

以本例为例，预期说明包含：

| 字段 | 解释用的预期内容，不是本次实际识别结果 |
| --- | --- |
| 对象身份 | 稳定 ID `can`、`bowl`；不同机位中同一个物体使用同一 ID |
| 任务角色 | `can` 是抓取对象；`bowl` 是目标容器；机器人使用已有模型 |
| 初始关系 | 若初始时两者均在桌上，则 `can → GROUND`、`bowl → GROUND` |
| 初始场景时刻 | 明确一个共同的 `t_init`，用于最终摆放与渲染对照 |
| 建模证据 | 每个对象的参考机位、时间戳、可见特征，以及哪里被遮挡；可以有多张 |
| 后续工具请求 | 需要解码哪些原始帧、哪些帧需要 mask、哪些时刻需要同步双目深度 |

这样，选帧可以直接利用“它是目标容器，需要看清碗口”这一上下文。文件层面不必先把整段视频全部拆成 PNG，再为每个小判断准备独立输入；如果下游已改为单帧工具，可以按需解码。若仍沿用现有 SAM 3 视频接口，就还要生成它需要的视频，不能仅凭 Astra 会读视频就删掉这个输入。

验收这一项，重点看对象身份是否跨机位一致、是否漏掉任务对象，以及有没有把“最终放进碗里”误写成初始支撑关系。它输出的是语义和取证计划，米制位置仍由后续估计。

### 模块 3：关键帧 mask 怎么保留，什么条件下连 mask 都能省？

**保守路线保留 mask，但不必生成整段 mask 序列。** 若罐子有一张无遮挡的建模图，就只为该图生成罐子 mask，送给 SAM 3D。若初始位姿注册使用的是另一帧，还需要那一帧的 mask。因此“关键帧分割”可能是每个对象的少量必要帧，而非固定每对象只有一张。

让 Astra 输出多边形并由程序栅格化，是替代单帧 SAM 3 的一个实验；需要检查轮廓是否包含桌面、是否漏掉细结构，以及它对后续网格和位姿的影响。视频理解本身不提供这种像素精度保证。

**激进路线先问：是否还有工具需要 mask 这个输入？** 如果直接在 Blender 中按几何参数建罐子和碗，也不再用依赖 mask 的 FoundationPose 注册和原 `mesh_scale`，就可以不交付原模块 3 的分割产物。但是，深度中的哪些点属于罐子，仍然需要确定；可尝试人工或模型提供的对应点、经过过滤的局部区域、几何拟合等方式。若最终仍借助分割完成点的筛选，则分割是按需调用的辅助工具，不能宣称像素归属问题凭空消失了。

### 模块 4：Astra + Blender 怎样具体建罐子和碗？

SAM 3D 原本接收 RGB 与 mask，交付一个形状候选。替代方案让 Astra 结合多视角参考与测量结果，编写 Blender 操作，直接交付网格文件。

- **罐子：** 以圆柱为初始形状，用测量约束确定半径与高度，根据实拍再决定是否需要罐沿、底部收口等细节。对检查点，先看整体轮廓和尺寸；若继续做抓取，还要检查夹爪实际接触区域的形状。
- **碗：** 建一条从外底、外壁、碗沿到内壁和内底的截面，再绕中心轴旋转成网格。这样能够明确建出开口与内腔，而不是一个封闭实心块。碗口直径、整体高度和可见内轮廓由观测约束；看不到的壁厚、内底仍要标记为假设。

Blender 执行建模并导出网格，Astra 负责选择建模方式、给出操作和比较渲染。将网格放进标定机位下看，两路画面的碗口和外轮廓都应基本对应。若物体并非旋转对称、形状复杂或关键结构不可见，应保留 SAM 3D 或其他资产作为候选，不强行套圆柱/旋转体。

**原来的“RGB + mask → 任意尺度网格”可以变为“参考图 + 测量约束 → 米制参数化网格”。** 这同时改变了模块 3 和 6 是否仍有必要，但尚需本例实验，不能仅凭 Blender 成功导出就认为恢复了真实物体。

### 模块 5：为什么只算必要帧，但暂时不删米制测量？

原模块为图像序列估计深度，供多帧尺度和跟踪使用。初始布局路线只需先对共同初始时刻及少量无遮挡参考时刻，取同一台相机的同步左右眼图计算深度；有遮挡或无效深度时再追加观测。

这些深度结合内参可以变为米制三维点。后续可以用属于罐子的可靠点约束其尺寸和位置，或者从多个已标定视角的对应点做几何求解。具体点选择和拟合工具尚需实现，不能把“有深度图”当成“已自动量好罐子直径”。

因此，**可以删去大量无必要帧的深度计算；仍需保留尺寸和距离的测量依据。** Astra 可以决定看哪里、调用哪种测量和诊断失败，但不能以“这是常见饮料罐”来推定准确尺寸。暂时保留 FoundationStereo 是工程上的起点，不意味着只有这个模型能完成测量。

### 模块 6：独立尺度估计怎样真正消失？

原网格没有确定的米制尺寸，因此需要估计 `s`，把网格坐标整体乘以它。若新流程已经将测得的半径和高度交给 Blender，导出网格的坐标数值也直接采用米，网格生成时就已完成尺寸确定，不再需要“生成后再统一缩放”的独立阶段。

此时适配层可以将 `scale.npy` 写为 `[1, 1, 1]`，**前提是确认导出的顶点已采用米制坐标**，而不只是 Blender 界面显示了某种单位。仍要检查包围盒尺寸与坐标约定，避免再次应用旧缩放系数。

沿用 SAM 3D 网格时，尺度估计仍需执行，可以只使用必要帧。省掉独立尺度模块表示这项工作被前移到建模约束中，并不表示尺寸无需测量。

### 模块 7：省掉整段 tracking 后，初始位姿由谁补上？

**不能删掉“物体放在哪里”，可以删掉当前目标不需要的“此后每一帧放在哪里”。** 对检查点 1，只要罐子和碗在共同 `t_init` 的位置与朝向可靠，就能渲染并检查初始布局。

保守路线给 FoundationPose 提供初始帧的 RGB、深度、mask 和带尺寸网格，执行一次注册，然后不运行后续逐帧跟踪。若这一帧不可用，须换机位、补观测或有限跟踪，恢复到同一初始时刻；不能直接拿后来的一帧充当开始状态。

激进路线由 Astra 提出摆放候选，再调用几何优化工具，以标定相机投影、可靠深度和支撑条件调整位置与旋转。模型可以建议“碗应朝上”，具体变换数值及残差由工具计算。无论采用哪种方式，都要输出明确的初始变换，例如 `T_world_from_object(t_init)`。

原 repo 还会读取位姿文件、初始化帧与跟踪可视化，所以适配层需要为单帧结果提供对应存储和渲染输入，替换依赖整段跟踪的审核。**这项节省来自检查目标改变，本身不依赖 Astra 已具备高精度逐帧跟踪能力。**

### 模块 8：导出器需要改成什么接口？

原 `resolve` 检查网格、有效尺度和跟踪结果的交集；新路线应改为检查“网格 + 明确米制尺寸 + 共同初始时刻的位姿 + 相机与任务元数据”。例如罐子的交付可以是：

```text
对象 ID：can
几何：visual.obj（顶点单位：米）
额外缩放：scale.npy = [1, 1, 1]（仅当网格已是米制）
初始状态：t_init + T_world_from_object
任务角色：pickup；初始支撑：GROUND
来源：参考机位/时间、测量依据、建模参数、不可见部分的假设
```

这是拟议接口，当前 repo 不直接读取这段文本。适配器需将世界坐标初始位姿转换到其要求的主相机坐标，写入相容的单帧位姿存储，并更新 manifest、`init_frame` 和文件引用。保留机器人动作、模型类型和相机文件，避免后续装配丢失输入。

确定性校验检查文件是否存在、单位和变换是否一致、对象是否齐全；它不会因为 Astra 输出了一段看似完整的 JSON 就认定场景可用。

### 模块 9 + 10：合并后的“渲染—检查—修改”具体怎么做？

现有实现用固定朝向候选纠正物体，发现明显不一致时又从第二机位重建整套场景。替代任务可以直接把当前场景、两路真实参考图、相机标定和可编辑参数交给 Astra：

1. 从 A、B 两个标定机位渲染当前任务对象，与对应时刻的实拍一起查看。
2. 指定问题对象和假设。例如“碗的外轮廓接近，但开口像封闭平面”，优先检查网格内腔；“A 对齐、B 偏移”，检查深度位置与相机/时间对应，不能立刻断言是哪一种原因。
3. 调用 Blender 或几何工具，修改碗的截面、尺寸或位姿；罐子没有问题时保留它。需要另一个机位重建碗时，只请求相关工具，而非默认重跑所有对象。
4. 再从两个机位渲染，查看这次修改是否改善形状与布局；保留候选和修改记录，能够回退到较好的版本。
5. 在约定的调用或时间预算内停止，交付当前最佳场景和未解决问题，进入人工检查点。无法改善也应明确记录，不能无限重试或只报告“成功”。

这样固定“六朝向 → 四翻转 → 换机位整场景重建”的控制流程可能不再必要。旋转矩阵、网格编辑、测量误差和渲染仍由执行工具完成。Astra 的持续推理能力为这种调度提供支持，但是否更快、是否真正改善场景仍需对照；尤其不能只根据同一个模型自己的判断验收。

### 路线 A：先保留专用几何模型，缩减到必要帧

先保留专用模型最难被替代的几何输出，把语义判断合并，并删掉初始场景不需要的整段计算：

```mermaid
flowchart TD
    data["两机位视频 + 已有标定 + 任务<br/>保留机器人动作与类型"]
    understand["Astra 统一查看视频<br/>对象、角色、支撑关系、初始时刻、关键帧"]
    assets["只处理必要帧<br/>SAM 3 mask + SAM 3D 网格<br/>同步双目深度 → 尺寸 + 初始位姿注册"]
    review["Astra + 渲染及几何工具<br/>两机位对照 → 局部修改 → 再渲染"]
    export["程序校验与导出<br/>网格、米制尺寸、初始位姿、支撑、相机、来源"]
    check["检查点 1<br/>人工对照最终布局；记录失败、时间和费用"]
    data --> understand --> assets --> review --> export --> check
```

这张图是拟议方案，并未实现。第一轮实验保留 SAM 3/SAM 3D、必要帧的深度与初始注册，避免同时更换所有几何来源。通过后，再用 Blender 程序化生成本例的罐子、碗，与原始网格做独立对照。两条路线都使用相同机位标定、初始时刻和最终验收要求。

### 路线 B：更激进地直接生成带尺寸和初始位姿的场景

这条路线值得在“罐子 + 碗”的简单示例上独立尝试。保留讨论中的完整流程：

```text
视频 + 已有标定 + 必要的尺寸/深度测量
                  ↓
Astra 理解对象、初始关系，选择参考画面
                  ↓
Astra + Blender 建立带尺寸的物体，调用几何工具摆放
                  ↓
从两个标定机位渲染 → 对照实拍 → 修改
                  ↓
程序校验并导出场景 → 检查点 1
```

**在这条路线里，模块 3、4、6、7 可能一起被替代：直接生成带尺寸和初始位姿的场景，下游就不再需要整段 mask、任意尺度网格和逐帧轨迹。** 对应关系为：

| 原本交付的中间产物 | 新路线怎样满足最终需要？ |
| --- | --- |
| 模块 3：mask 序列 | Blender 参数化建模直接使用参考图与测量约束，不再为 SAM 3D、原尺度脚本和 FoundationPose 准备 mask 序列；测量点筛选仍需有实现。 |
| 模块 4：SAM 3D 网格 | Astra 调用 Blender 生成罐子圆柱、碗的带内腔旋转体，导出实际网格。 |
| 模块 6：任意尺度到米制的缩放系数 | 建模参数已使用测量得到的米制尺寸，尺寸约束前移到资产生成。 |
| 模块 7：整段位姿 | 几何工具给出共同初始时刻的位姿；对当前检查点不再要求整段物体运动。 |

**被替代的是实现链条，形状、尺寸和位置这三个结果仍然必须有。** 若测量工具依赖分割，或者初始位置因为遮挡仍需跟踪，应按需保留相应工具；不能仅为减少模块数量而删除必需观测。模块 9、10 则合并为上面展开的局部渲染修复任务。

对本例而言，这条路线值得尝试；能否达到后续抓取需要的几何精度，仍要验证。不能凭看图猜测的常见尺寸建模，也不能把未见到的碗内壁当成已测得结构。**原 repo 不能直接跳过这些模块，需要调整文件接口和依赖它们的检查。** 在简单示例上成功，也不足以支持删除复杂物体的原重建路径。

### 什么结果支持真正删除旧模块？

先在同一条 episode 上与原流程比较：关键对象是否齐全；两机位轮廓、大小和位置是否对应；支撑是否合理；是否减少模型调用、重建帧数、时间与费用。若一个机位已反复参与修改，它不能再作为完全独立的验证视角；应额外留出未参与修改的观测（若有）、测量或人工核对。只有一条成功案例时，结论也只适用于该例，不能推广为整个 DROID 分布的替代成功率。

**最先尝试的是合并语义判断、缩减到必要帧、将整段跟踪改成初始注册。** Astra + Blender 替代网格与合并场景修复是下一组有价值的实验。即使后者可行，米制约束、标定、确定性导出和最终检查仍应作为明确接口保留。
