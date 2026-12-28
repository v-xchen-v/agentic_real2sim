# 从真实录制到 MuJoCo，要准备哪些输入？

以 [DROID 罐子入碗样例](../samples/droid_one_rpl/README.md)为例。实拍中，机械臂抓起饮料罐，把它放进碗中。现在想在 MuJoCo 里让机器人模型执行录下来的动作，观察它能否碰到罐子、能否夹住，以及松手后罐子落在哪里。

**从头采集时，最值得带回来的数据是两台固定双目相机的原始画面、对应的相机标定、机器人实际状态、下发的控制目标，以及能把它们放到同一条时间轴上的记录。** 同时记下机械臂和夹爪型号、基座位置、操作对象与任务目标。录制结束后可以再估物体的形状和位姿。缺失的指令、时间记录或特定机位的标定，事后通常很难从视频里准确补回。

| ext1 · 24013089，初始左眼画面 | ext2 · 25047636，初始左眼画面 |
|---|---|
| ![从 ext1 看罐、碗与机械臂](../samples/droid_one_rpl/cp1_m6_checkpoint/evidence/m5_panels/ext1_real.jpg) | ![从 ext2 看同一次操作](../samples/droid_one_rpl/cp1_m6_checkpoint/evidence/m5_panels/ext2_real.jpg) |

两张图来自**两个不同的机位**。每台相机还各有一只右眼。机位之间提供不同视角，同一机位的左右眼提供双目尺度线索。仿真里，机械臂的外形和关节约束来自仓库已有的机器人模型。罐子和碗的初始位置来自重建，后面怎么动由接触和动力学计算。

本文对应 [`ar2s.astra63`](../ar2s/astra63/README.md) 与 [`scripts/astra_pipeline.py`](../scripts/astra_pipeline.py)。仓库首页另有[原版 AR2S 与 AIRBOT 数据准备流程](../README.md#data-preparation)，入口、模型依赖和支持的机器人不同。

[按手头材料选入口](#start) · [采集与准备](#capture) · [标定](#calibration) · [轨迹和时间](#time) · [CP1 建模](#cp1) · [CP2 输入](#cp2) · [运行与看图](#run) · [CP3 与复演](#cp3) · [换自己的数据](#new-data)

<a id="start"></a>

## 1. 先确定从哪里开始

想知道“还缺什么”，先看手上的数据已经走到了哪一步。下表中的目录相对 [`samples/droid_one_rpl/`](../samples/droid_one_rpl/)，命令从仓库根目录运行。

| 我手上有 | 还要准备什么 | 能先做哪一步 |
|---|---|---|
| 一段普通 RGB 视频，或一张首帧照片 | 同一录制的另一视角、左右眼数据、标定、时间表和机器人记录 | 先判断任务、物体和遮挡。当前 Astra 输入读取器无法直接接收这类素材 |
| 两路 SVO、轨迹和 metadata | 相机配置、外参、解码环境，导出视频并建立逐帧时间映射 | [准备 `prepared_episode/`](#capture) |
| 完整 `prepared_episode/` | 做 M1 只需解码和读 H5 的 Python 依赖。继续估尺还要配套双目标定与来源文件 | [生成双视角观测](#observations)，核对机位、首帧与时钟 |
| 已经导出的 `cp1_m6_checkpoint/` | 查看场景可用 Blender。做物理回放要再接入同一录制、机器人、物理配置。统一入口还会检查标定和粗标注 | [验证 CP1，装配 CP2](#cp2) |
| 已有完整 CP2 基线、精细背景、运动观测 | 同一实验的上游文件、状态、接触记录、标注与来源 | 用 [`reuse`](#cp3) 从物理参数扫描开始 |
| 想验证以前选出的 c008 | 历史候选对应的 CP2/CP3 缓存或独立复现输入包 | [固定复演](#fixed)，无需再搜索 |
| 只想看看代码改动有没有破坏样例 | 含完整 CP1 资产的样例和 CP2 Python 环境 | 运行 [`python scripts/astra_case.py`](../samples/droid_one_rpl/regression/README.md)，离线检查 21 个阶段 |

```mermaid
flowchart TD
    A["原始录制和标定"] --> B["prepared_episode<br/>双目视频、轨迹、逐帧时间、内外参"]
    A --> C["双目校正记录<br/>rectified_stereo.json"]
    B --> D["CP1 观测、理解、估尺与建模"]
    C --> D
    D --> E["CP1 场景包<br/>物体、支撑面、相机、网格、证据"]
    B --> F["CP2 还原控制时间轴并装配 MuJoCo 场景"]
    E --> F
    G["机器人 XML、网格和物理配置"] --> F
    B --> H["实拍前景粗标注与补充遮罩"]
    C --> H
    F --> I["预检和机器人投影对齐"]
    H --> I
    I --> J["原动作回放<br/>状态、接触、任务结果"]
    J --> K["着色与粗背景合成"]
    H --> K
    C --> K
    K --> L["精细背景与真实运动观测"]
    L --> M["CP3 摩擦扫描与场景平移搜索"]
    J --> M
```

**`rebuild` 从图中的 CP1 场景包开始。** 它重建 CP2，随后可以继续做精细标注和 CP3。要从原片重新估尺、建模，先走第 2～5 节。只想跑仓库这条样例，可以直接到[第 6 节](#cp2)。

<a id="capture"></a>

## 2. 采集时要保留什么，如何得到 prepared_episode

### 2.1 录制一次完整的操作

| 采集项 | 为什么要保留 | 这条样例怎样提供 |
|---|---|---|
| 抓取前、接触、搬运、释放和稳定后的画面 | 首帧确定初始布局。后续帧能露出曾被遮挡的边界，也能验证抓取结果 | 两台固定 ZED，各保留完整左右眼视频 |
| 相机和机器人身份 | 确定哪段视频配哪份标定，关节值对应哪台机器人 | episode UUID、机位角色、设备序列号、机械臂和夹爪型号 |
| 相机内参、双目基线、相机与世界的相对位姿 | 把像素变成有尺度的射线，把机器人和物体投影回实拍 | 两份 ZED 配置和本 episode 的 PointWorld 外参 |
| 机器人实际状态 | 初始化仿真，检查相机下机械臂和夹爪是否对齐 | 逐次读取的七个关节角、夹爪位置、读取起止时间 |
| 控制程序下发的目标与时间记录 | 用当时的目标驱动仿真，保留控制间隔和暂停 | 关节位置目标、夹爪目标、控制时间和 `skip_action` |
| 视频与控制时钟的关联 | 让图像帧找到当时已经读到的状态和已发出的指令 | SVO 时间、H5 相机时间、控制时间和导出帧号 |
| 任务描述与现场结果 | 定义什么叫成功，区分夹住、搬走、释放和最终入碗 | `current_task=pnp-table-to-bowl-cans`，实拍记录 `success=true` |

如果可以安排采集，建议先拍一小段静止初态，让罐底、碗口、夹爪和台面在至少一个机位清晰可见。额外拍一段没有机械臂和物体遮挡的空场景，量一下物体尺寸、重量、碗的内径与深度，记录罐子是否装液体。这些是有助于复核的额外证据。当前样例没有要求空场图、腕部视频、现成深度图、目标 CAD、逐帧物体 6D 位姿或实测摩擦系数。额外测量需要明确接入建模或物理配置，单独放在目录里不会自动生效。

### 2.2 原始记录和程序输入分开保存

样例的 UUID 是 `RPL+32cba90c+2023-11-30-20h-49m-27s`。在 [`source_data/`](../samples/droid_one_rpl/source_data/README.md) 中可以找到七份来源文件，约 28 MB。DROID 提供两份 SVO、`metadata_*.json` 和 `trajectory.h5`。两份 `SN<序列号>.conf` 及一份 `<UUID>_cameras.json` 来自另外的标定来源。[来源清单](../samples/droid_one_rpl/source_data/source_manifest.json)记录了文件身份，使用数据请同时查阅[来源及许可](../samples/droid_one_rpl/source_data/README.md#来源与许可)。

从 SVO 重新导出时需要匹配的 ZED SDK、`pyzed`、可用的 CUDA GPU 和相机配置。[原始导出命令](../samples/droid_one_rpl/source_data/README.md#校验与导出入口)生成双目 MP4 和 K 文件。还要保留原始 metadata 与 H5、整理外参、把成功解码的帧逐一映射到 H5 行，并生成准备记录和校验表。仓库里已经有[完成这些步骤的样例](../samples/droid_one_rpl/prepared_episode/README.md)，使用它可以跳过 SDK 解码。

```text
prepared_episode/
├── metadata_<UUID>.json
├── <UUID>_cameras.json
├── trajectory.h5
├── 24013089-stereo.mp4          ext1 的左右眼并排视频
├── 24013089-stereo.K.txt        ext1 左眼内参和双目基线
├── 24013089-timestamps.csv      ext1 导出帧与 H5 的对应关系
├── 25047636-stereo.mp4          ext2 的左右眼并排视频
├── 25047636-stereo.K.txt
├── 25047636-timestamps.csv
├── preparation_provenance.json
├── SHA256SUMS
└── provenance/                  标定原件、转换证据与许可等
```

九个主要数据文件由三份公共文件和每台相机各三份文件组成。运行时请保留整个目录。`observations.verify_sample()` 会逐一读取 `SHA256SUMS` 中的文件，还会核对 `preparation_provenance.json` 中记录的路径、字节数与摘要。当前清单也包含 README 和来源附件。只拷贝九份数据文件会在读视频前就失败。

`metadata_<UUID>.json` 至少要核对 `uuid`、`current_task`、`success`、`trajectory_length`、`ext1_cam_serial`、`ext2_cam_serial` 和 `robot_serial`。同一目录只放一个 episode。两台相机序列号必须不同，并与文件名和外参字典中的键一致。

<a id="calibration"></a>

## 3. 标定为什么有三种文件

| 文件 | 它能回答的问题 | 实际使用位置 |
|---|---|---|
| [`24013089-stereo.K.txt`](../samples/droid_one_rpl/prepared_episode/24013089-stereo.K.txt) 等 | 这只左眼如何把三维点投到像素上？同一台相机的左右眼相距多远？ | CP1-M1 读内参与基线，CP2-M1 复核场景所用标定 |
| [`<UUID>_cameras.json`](../samples/droid_one_rpl/prepared_episode/RPL+32cba90c+2023-11-30-20h-49m-27s_cameras.json) | 两台外部相机分别从哪里看工作台？ | M1 建立公共坐标系，CP1 建模和 CP2 投影沿用 |
| [`rectified_stereo.json`](../samples/droid_one_rpl/cp1_m3_measurements/rectified_stereo.json) | 用来估尺和算深度的左右眼是否匹配这次校正和这份视频？ | CP1-M3 起核对双目参数，CP2-M7 用于背景深度 |

**内参和基线。** K 文件第一行是按行展开的 3×3 左眼内参，第二行是以米计的双目基线。ext1 的 `fx≈525.44 px`、`cx≈648.12 px`、`cy≈374.60 px`，基线约 0.12016 m。这个 12 cm 是 ext1 自身左右眼的间距。两台外部相机之间的相对位置要从外参推导。K 对应 1280×720 单眼原图。把图缩到 640×360 或裁剪后要同步调整内参和像素坐标。

**外参方向。** 读入的 `T_left_camera_from_world` 把世界坐标变到该机位左眼坐标，平移用米，OpenCV 相机轴为 x 向右、y 向下、z 向前。检查某个世界点时，先算 `P_cam = R × P_world + t`，再算 `u = fx × X/Z + cx`、`v = fy × Y/Z + cy`。点应在相机前方。若手中矩阵描述相机在世界中的姿态，要先确认方向再求逆。样例给原 `optimized_extrinsics` 增加了同值的 `refined_extrinsics` 字段以兼容接口，精度沿用原标定。

**完整双目标定。** 单眼 K 文件没有直接给出右眼参数。[`stereo_calibration.export()`](../ar2s/astra63/stereo_calibration.py) 从原始 SVO 与 ZED 配置导出两眼内参、分辨率、畸变、双目变换及视频摘要。`baseline_m` 用米，`sdk_stereo_transform_mm` 的平移用毫米。[校验函数](../ar2s/astra63/measurement_geometry.py)要求已校正的水平双目图。重新运行 [CP1-M3](../ar2s/astra63/measurements.py) 还会沿 `source_files` 核对原始文件。只从现成 CP1 包运行 CP2 时，M7 直接使用这份双目标定及匹配的视频，不必重新解码 SVO。

<a id="time"></a>

## 4. 真实动作怎么进入仿真

### 4.1 H5 中的目标和实测值各有用途

比如控制器要求关闭夹爪，实物夹在两指之间时，实际开度可能仍然很大。如果直接把实测姿态逐帧写进仿真，手指会被强行放在录下的位置，接触和控制器对运动的影响就很难检验。这里用实测值初始化和核对投影，用下发目标驱动仿真，让罐子的运动由接触产生。

[`replay_timing.load_streams()`](../ar2s/astra63/replay_timing.py) 读取动作、状态和控制时钟，[`observations.load_timestamps()`](../ar2s/astra63/observations.py) 将 H5 的相机时间与 CSV 对照。设 N 是 H5 的动作行数，本例 N = 286。

| `trajectory.h5` 中的路径 | 内容和约定 |
|---|---|
| `action/joint_position` | 目标关节角，N×7，弧度，顺序与 Panda 模型对应 |
| `action/gripper_position` | 目标夹爪位置，N 或 N×1。当前 profile 约定 0 打开、1 闭合 |
| `observation/robot_state/joint_positions` | 关节实测角，N×7，弧度 |
| `observation/robot_state/gripper_position` | 夹爪实测位置，同样归一化到 [0, 1] |
| `observation/timestamp/control/step_start`、`control_start`、`step_end` | 同一 `control/` 组下的周期开始、控制发送开始、周期结束，整数毫秒 |
| `observation/timestamp/robot_state/read_start`、`read_end` | 本次实测状态的读取区间，整数毫秒 |
| `observation/timestamp/skip_action` | N 个布尔值。为真时保持上一目标，时间照常前进 |
| `observation/timestamp/cameras/<序列号>_frame_received` 和 `<序列号>_estimated_capture` | 两个机位都要有，分别是收到图像和估计采集的时间，与 CSV 交叉核对 |

上述 H5 各流长度要一致。每行应满足 `step_start ≤ read_start ≤ read_end ≤ control_start ≤ step_end`，每个控制或读取时钟在行间严格递增。若另有 `observation/controller_info/movement_enabled`，程序会检查它与 `skip_action` 互补。控制目标和实测状态都要是有限值。

[`make_schedule()`](../ar2s/astra63/replay_timing.py) 以 CP1 参考帧的估计采集时间为零点。初态选读取区间中点最接近零点的实测值，本例相差 +66.5 ms。以后在每个有效 `control_start` 更新目标，两次发送之间保持上一次目标。首条命令之前保持初态，最后一条之后保持到记录结束。`control_start` 近似发送时刻，实际执行器可能还有延迟。

本例前 11 行和后 5 行跳过发送，所以 **286 行状态记录产生 270 条有效指令**。第一条命令在 0.906 s，最后一条在 20.117 s，整个回放持续 20.475 s。另有两行没有对应图像，原因是视频提前结束。缺图和跳过指令分别处理。可对照 [CP2-M1 运行记录](../samples/droid_one_rpl/cp2_m1_replay_inputs/run.json)。

### 4.2 用第 240 帧查一次时间

打开 [ext1 时间表](../samples/droid_one_rpl/prepared_episode/24013089-timestamps.csv)。`frame_index` 从零开始，`h5_row` 表示这张图随哪一行数据记录。`video_time_seconds` 由容器帧率给出，`svo_timestamp_ns` 是 SVO 纳秒时间，`h5_frame_received_ms` 与 `h5_estimated_capture_ms` 分别记录收帧和估计采集时刻。另有 `control_step_start_ms` 和相对本机位首帧的 `capture_relative_seconds`。

| 查看第 240 帧时问什么 | ext1 | ext2 |
|---|---:|---:|
| 播放器里的时间 | 4.000 s | 4.000 s |
| 相对本机位首帧的采集时间 | 17.151 s | 17.134 s |
| 放到共同零点后的采集时间 | 17.151 s | 17.139 s |
| 对应的 H5 记录行 | 240 | 240 |
| 采集时已经发出的最近一条指令来自哪一行 | 238 | 238 |
| 采集时已经读完的最近一次状态来自哪一行 | 239 | 239 |

ext1 的估计采集时间是 `1701398984305 ms`。第 240 行的状态到 `1701398984362 ms` 才读完，控制发送到 `1701398984421 ms` 才开始。用这一行的状态和指令解释这一帧，会把未来信息提前带进来。两机位同帧号还相差 12 ms。夹爪快速移动时，这些时间差可能表现为明显的像素偏移。

以下命令直接读取[样例的时间映射](../samples/droid_one_rpl/cp2_m1_replay_inputs/time_alignment.json)。输出依次为机位、播放秒数、共同时间轴秒数、已发指令行、已读状态行。

```bash
python - <<'PY'
import json
from pathlib import Path
path = Path("samples/droid_one_rpl/cp2_m1_replay_inputs/time_alignment.json")
data = json.loads(path.read_text())
for role in ("ext1", "ext2"):
    row = data["cameras"][role]["frames"][240]
    print(role, row["container_time_s"], row["capture_time_s"],
          row["last_dispatched_command_h5_row"],
          row["last_available_observed_state_h5_row"])
PY
```

本例两段 MP4 各 284 帧，标称 60 fps，播放约 4.73 s，实际采集跨度约 20.20 s。H5 第 284、285 行没有导出图像。程序按时间寻找能匹配的实拍帧，在视频覆盖范围外保留缺失。最终合成视频的第 240 帧使用展示时间轴，不能和这里的原视频第 240 帧直接互换。

<a id="cp1"></a>

## 5. 从录制重建初始场景，哪些东西由程序生成

<a id="observations"></a>

### 5.1 先检查两台相机实际看到了什么

从仓库根目录运行。需要 NumPy、OpenCV 和 h5py，不会请求模型。完整导出会产生约 1.1 GB 的眼图。如果只想看选帧结果，直接打开[已有拼图](../samples/droid_one_rpl/cp1_m1_observations/contact_sheet.jpg)即可。

```bash
mkdir -p outputs
obs=$(mktemp -d outputs/observations-XXXXXXXX)
python -m ar2s.astra63.observations \
  --sample samples/droid_one_rpl/prepared_episode \
  --output "$obs/m1"
```

[`observations.py`](../ar2s/astra63/observations.py) 把每帧沿中线拆成左右眼，导出 284 × 2 × 2 = 1,136 张 PNG。`observations.json` 保存每张图的来源和时间，`model_inputs.json` 记录下一步要看的预览图。检查 `contact_sheet.jpg` 时先看三件事。

1. 两台相机是否看到了同一次操作，机械臂运动方向和物体状态是否合理？
2. 初始时刻罐子和碗是否已经被碰过，底部接触位置和支撑面能否看清？
3. 后续有没有更清楚的视角可用于估尺，哪些边界始终被遮挡？

M1 默认在 ext1 的真实采集时间范围内均匀取 8 个时刻。本例得到的参考帧为 `0, 40, 81, 121, 162, 202, 242, 283`。每次在 ext2 找最接近的采集时间，最后给 M2 两个机位共 16 张左眼预览。M3 估尺时再读左右眼原图。

### 5.2 从选帧到可搬移场景包

| 环节 | 读取什么 | 输出和需要复核的判断 |
|---|---|---|
| [M2 场景理解](../ar2s/astra63/scene_spec.md) | 带机位、时间和来源的预览、任务线索 | [`scene_spec.json`](../samples/droid_one_rpl/cp1_m2_scene_spec/scene_spec.json) 选择 `pair_000`，确定罐、接收碗和支撑关系。核对目标身份与初始时刻 |
| [M3 米制估尺](../ar2s/astra63/measurements.md) | M2 规格、配对原图、双目标定和来源记录 | [`measurements.json`](../samples/droid_one_rpl/cp1_m3_measurements/measurements.json) 汇总多个时刻的尺寸。初始位姿线索只取初始组，避免把搬动后的罐子当成原位置 |
| [M4 几何与外观](../ar2s/astra63/scene_builder.md) | 估计尺寸、支撑面、初始图像、相机和建模方案。取色另用物体轮廓与材质假设 | [`build_plan.json`](../samples/droid_one_rpl/cp1_m4_scene/build_plan.json)、物体局部网格、摆放变换和 Blender 场景。核对碗口是否真的开口、底面是否落在台面上 |
| [M5 双视角修形](../ar2s/astra63/refinement.md) | 几何候选、外观候选、原图和[初始物体轮廓](../samples/droid_one_rpl/cp1_m4_scene/appearance_m3_masks/region_inputs/regions.json) | [`refinement_report.json`](../samples/droid_one_rpl/cp1_m5_refinement/refinement_report.json) 和两套选定候选。查看同一次修改对两个机位的影响及停止原因 |
| [M6 导出与验证](../ar2s/astra63/checkpoint.md) | 选定候选、方案、标定与证据 | [`scene_package.json`](../samples/droid_one_rpl/cp1_m6_checkpoint/scene_package.json) 和 [`validation_report.json`](../samples/droid_one_rpl/cp1_m6_checkpoint/validation_report.json)。重新打开 Blend，检查网格、相机、支撑关系与渲染 |

从新录制生成方案和判断时，M2、默认的 M3、M4 方案生成和 M5 审阅会使用视觉语言模型，M4～M6 涉及 Blender。已有兼容的模型回复、区域或方案时，部分步骤支持离线重放。M6 验证本身不发模型请求。各模块的链接中有具体命令和可复用的输入。

**怎样区分测量、估计与假设？** 以碗为例，双机位能提供开口外沿的线索，透明外壁、背景和阴影却很难分开。M3 得到碗外径约 198 mm，碗高、内径和内腔深度留空。M4 为了让容器有开口、内壁和底面，使用 98 mm 高、192 mm 开口内径和 90 mm 内腔深度作为建模假设。两组值在后续都会影响碰撞。若想验证“松手后确实能落入碗”，优先实测这些尺寸，尤其是内径和底厚。

![ext2 对透明碗下缘的几何审阅](../samples/droid_one_rpl/cp1_m6_checkpoint/evidence/m5_panels/ext2_receiving_bowl_detail.jpg)

从左到右依次是 ext2 实拍、单独渲染的碗和轮廓叠加。绿色来自原始粗标注，洋红色来自几何投影。注意碗底附近实际可见的边界。即使外形接近，内腔、壁厚和接触形状仍然有不确定性。可结合[中性几何审阅记录](../samples/droid_one_rpl/cp1_m5_refinement/neutral_geometry/README.md)查看。

### 5.3 怎样交给另一个人或新 Session

交付 [`cp1_m6_checkpoint/`](../samples/droid_one_rpl/cp1_m6_checkpoint/README.md) 目录中 Git 跟踪的整套文件，约 61.43 MB。保持 `scene_package.json`、同目录的 `validation_report.json` 和清单内 32 份资产的相对位置。只发一个 JSON 会丢掉网格，只发一份 Blend 会丢掉程序需要的物体身份、初始时刻和来源检查。

| 资产 | 数量 | 用途 |
|---|---:|---|
| `assets/geometry/` 和 `assets/appearance/` 下的 `scene.blend` | 2 | 分别查看几何与外观，已按场景位姿摆放 |
| 两套 `meshes/*.obj` | 6 | 每套都有罐、碗和局部台面。坐标为局部米制，应用清单中的物体变换一次 |
| `evidence/observations/*.png` | 2 | 两路初始左眼原图，CP2 会逐像素比对 |
| `evidence/m5_panels/*.jpg` | 12 | 形状、投影和外观的双视角审阅证据 |
| `evidence/` 下的 JSON | 10 | 记录规格、测量、候选、建模方案、审阅和图片来源 |

当前工作区已将这 32 份资产纳入普通 Git 跟踪。若检出的版本只有 10 份 JSON，还需要同版的 22 份网格、场景和图片，合计约 61.23 MB。先按[下节](#checks)检查本地副本。额外渲染、网页、Blender 日志可重新生成。`technical=passed` 说明交付包通过技术检查，真实几何独立验收仍为 `not_accepted`。此时已有局部场景，完整机器人、接触参数、动力学回放和背景由后续步骤补齐。

<a id="cp2"></a>

## 6. 已有 CP1，怎样准备能执行动作的仿真

### 6.1 启动前需要的四项样例输入

下表对应 `inputs.json` 的前四个字段。这些文件在当前样例中都有，运行时从选定路径读取。最后两个字段 `baseline` 和 `background` 在 `rebuild` 模式下指向将要生成的文件。

| 字段 | 样例路径 | 什么时候读，为什么需要 |
|---|---|---|
| `cp1_package` | [`cp1_m6_checkpoint/scene_package.json`](../samples/droid_one_rpl/cp1_m6_checkpoint/scene_package.json) 和完整目录 | CP2-M1 读取初始场景、相机和时间零点。M2/M3 据此做碰撞与装配，着色时再取外观网格 |
| `prepared` | [`prepared_episode/`](../samples/droid_one_rpl/prepared_episode/README.md) | 提供同一次操作的动作、状态、时钟、标定和视频。CP1 只保存了两张初始观测，无法代替全程记录 |
| `stereo` | [`cp1_m3_measurements/rectified_stereo.json`](../samples/droid_one_rpl/cp1_m3_measurements/rectified_stereo.json) | M7 用校正双目对估计可见背景的深度，检查机位、分辨率和视频身份 |
| `coarse_annotations` | [`cp2_m7_static_background/annotations/`](../samples/droid_one_rpl/cp2_m7_static_background/annotations/) 整个目录 | 投影对齐使用实拍机器人和夹爪轮廓。M7 通过遮罩排除前景，保留静态背景 |

**为什么还没运行 M7 就要 M7 目录？** 目录名来自历史实验。这里复用的是对真实视频做的标注，生成它们时不需要本次仿真的结果。统一入口启动时会检查四项输入，即使只跑到 `robot_alignment` 也会先查双目标定和补充遮罩。单独运行 `replay_inputs` 只检查 M1 所需的那部分，可以用来定位问题。

粗标注目录至少按以下结构保留。程序会用原视频重做送标图，核对回答对应的机位、帧号、图片和配置。

```text
annotations/
├── annotations.json
├── config.json
├── ext1/          annotations.json, images.json, request.json, request_transport.json, response.json
├── ext2/          同上
└── supplemental/  supplemental.json, request.json, request_transport.json, response.json
```

这里有三类不同的轮廓数据。[CP1 物体轮廓](../samples/droid_one_rpl/cp1_m4_scene/appearance_m3_masks/README.md)用于初始取色和修形。上面的粗标注用于机器人对齐与背景去除。后续 `masks/` 的精细多边形依赖本轮粗背景，用来减少夹爪附近残影并帮助选择运动观测裁剪区域。三份数据对应的对象、分辨率和生成时机都不同。

### 6.2 机器人和物理参数从哪里来

`inputs.json` 没有 `robot` 字段。[`robot_assets()`](../ar2s/astra63/replay_inputs.py) 使用仓库的 [`FRANKA_PANDA`](../ar2s/droid_sim/scene/robot_profile.py) 配置，读取以下文件。

- [`panda_nohand.xml`](../assets/robot/franka_emika_panda/panda_nohand.xml) 描述七自由度机械臂。
- [`2f85.xml`](../assets/robot/robotiq_2f85/2f85.xml) 描述 Robotiq 2F-85 夹爪。
- 两套 XML 引用的网格及对应许可证需要一起保留。本例 [`robot_manifest.json`](../samples/droid_one_rpl/cp2_m1_replay_inputs/robot_manifest.json) 共记录 71 份文件。

先确认关节顺序、零位、单位、夹爪开合方向和基座坐标。当前程序要求机器人序列号以 `panda-` 开头，基座到世界的初始变换取单位矩阵。真实夹爪型号及安装误差仍需实物或独立标定确认。只换一个 XML 文件无法同步改变关节映射和接触逻辑。

[`physics_baseline.json`](../ar2s/astra63/physics_baseline.json) 给出初始物理参数。罐子质量暂取 0.05 kg，碗暂取 0.25 kg，摩擦使用初始配置。CP2-M2 构建碰撞片和惯量，检查碗口、内底和接触。渲染用的透明碗外观、动力学需要的空腔碰撞形状、背景合成里的台面图像是三件独立的事。实际碰撞由物体和局部支撑面承担，M7 添加的背景只参与显示。

<a id="checks"></a>

### 6.3 先用两次检查判断输入是否够用

下文命令都从仓库根目录用 Bash 和配置好的 [CP2 Python 环境](../scripts/astra_sample.md)运行。M1 主要使用 NumPy、OpenCV 和 h5py。物理及渲染还需要 [MuJoCo、SciPy、trimesh](../ar2s/astra63/requirements-cp2.txt)、[PyOpenGL](../ar2s/astra63/requirements-cp2-render.txt) 和可用渲染后端。生成及检查视频还需要 FFmpeg 与 ffprobe。已有场景和标注时，跑 CP2 不需要 ZED SDK、Blender 或在线模型。

**第一步，查样例文件是否完整。** 两张校验表通过时没有输出。末尾的函数只查场景、双目标定和标注相关文件是否在位，不能判断标定精度。

```bash
s=samples/droid_one_rpl
(cd "$s/prepared_episode" && sha256sum -c SHA256SUMS --quiet) &&
(cd "$s/cp1_m6_checkpoint" && sha256sum -c SHA256SUMS --quiet) &&
python - <<'PY'
from scripts.astra_sample import check_cp2_inputs
check_cp2_inputs()
print("CP2 所需的场景、双目标定和粗标注文件已找到")
PY
```

**第二步，真正读一次场景、视频和控制流。** 这条命令在新目录里生成 CP2-M1 输入。它会解码两段视频并检查机器人文件，无需运行动态仿真。

```bash
mkdir -p outputs
check=$(mktemp -d outputs/input-check-XXXXXXXX)
python -m ar2s.astra63.replay_inputs \
  --cp1-package samples/droid_one_rpl/cp1_m6_checkpoint/scene_package.json \
  --prepared samples/droid_one_rpl/prepared_episode \
  --output "$check/m1"
```

本例预期打印 `270 commands / 20.475s`。打开 `$check/m1/run.json` 看视频长度、初态时间偏差和有效指令数。`control_schedule.json` 可查每条命令，`time_alignment.json` 可查第 240 帧这样的时间关系。

这里的[检查](../ar2s/astra63/replay_inputs.py)还包括 UUID 一致、每份场景资产的大小和摘要匹配、技术报告对应当前清单、相机序列号和内外参与 CP1 一致、两个机位的第 0 帧左眼与 CP1 初始图逐像素相同。若重新压制过视频，即使肉眼看起来一样，也可能改变像素和摘要。此时应回到原视频或重新生成相应的场景与标注。

<a id="run"></a>

## 7. 用一份清单跑到机器人对齐，再决定是否继续

### 7.1 建立独立实验

下面用样例数据新开一次实验。各段命令在同一个 Bash 终端执行。`run` 是新目录，`inputs.json` 中的相对路径以**清单所在目录**为起点。若换终端，把 `run` 重新设为打印出的目录即可。

[`PipelineInputs.load()`](../ar2s/astra63/pipeline_inputs.py) 要求恰好六个路径字段。`baseline` 将指向首次回放，`background` 将指向精细背景。在 `rebuild` 下保持示例路径。刚开始运行时，这两份文件还不存在。

```bash
mkdir -p outputs
run=$(mktemp -d outputs/real2sim-XXXXXXXX)
echo "$run"
cat > "$run/inputs.json" <<'JSON'
{
  "cp1_package": "../../samples/droid_one_rpl/cp1_m6_checkpoint/scene_package.json",
  "prepared": "../../samples/droid_one_rpl/prepared_episode",
  "stereo": "../../samples/droid_one_rpl/cp1_m3_measurements/rectified_stereo.json",
  "coarse_annotations": "../../samples/droid_one_rpl/cp2_m7_static_background/annotations",
  "baseline": "cp2/m5/replay_run.json",
  "background": "fine/background_package.json"
}
JSON
python scripts/astra_pipeline.py --inputs "$run/inputs.json" --mode rebuild --dry-run
```

`--dry-run` 预览的是命令顺序和计划采用的路径。它不解码视频、不执行仿真、不请求模型，也不替代第 6 节的输入检查。预览中应能看到 CP2、精细标注、精细背景、运动观测、扫描、发布和搜索。

如果准备在同一次实验中继续做 CP3，先看[第 8 节的预算选项](#cp3)。下方命令沿用默认值。需要预留修正或补试次数时，从第一次实际执行开始就传入相同的预算参数。

### 7.2 第一站，先看机器人投影

这一步会运行碰撞检查、装配和局部物理预检，到机器人投影对齐为止，不发出模型请求。

```bash
export MUJOCO_GL=egl
python scripts/astra_pipeline.py --inputs "$run/inputs.json" --mode rebuild --until robot_alignment
```

打开 `$run/cp2/robot_alignment/index.html`。查看第 240 帧时，直接打开同目录的 `ext1_000240.png` 和 `ext2_000240.png`。逐帧数据在 `robot_alignment.json`。下面是历史样例中夹爪中心偏差最大的 ext2 第 40 帧。

![ext2 第 40 帧，从左到右为实拍、整体轮廓和夹爪局部](pipeline-refactoring/changes/R14-ext2-000040.jpg)

青色为实拍粗标注，黄色为 MuJoCo 投影。这里使用拍摄时已经可用的**实测关节状态**，首帧使用初态近似。此时尚未执行抓取，改变摩擦无法修正这组轮廓。

- 两个机位的基座和整条手臂都偏，先核对基座到世界的变换、模型比例和外参方向。
- 只有一个机位持续偏，先核对该机位的序列号、K、图像分辨率、裁剪和外参。
- 静止时接近、运动快时偏差增大，先沿第 4 节查时间映射和姿态取样。
- 手臂对得上而夹爪偏，检查夹爪型号、安装偏移、开合方向、遮挡和粗标注。

这些现象用于安排排查顺序，单张图无法确定误差原因。[历史对齐检查](pipeline-refactoring/changes/R14-robot-alignment.md)共 16 组，整体 IoU 均值 0.736，夹爪 IoU 均值 0.603。粗轮廓包含部分线缆和模糊边缘。程序会因证据缺失、来源错配或预检失败而停下，分数只用于诊断。

### 7.3 第二站，用原命令做第一次动力学回放

在上一步已完成的实验中继续。以下命令会执行完整物理回放、渲染和背景合成，沿用已有粗标注，新增模型请求为零。

```bash
python scripts/astra_pipeline.py --inputs "$run/inputs.json" --mode rebuild --resume --until cp2
```

生成物相对 `$run/cp2/`。排查时从最早出现差异的阶段开始，先看该行材料。

| 阶段 | 先打开 | 要回答的问题 |
|---|---|---|
| M1 控制输入 | `m1/run.json`、`m1/time_alignment.json` | 实际发出了多少条指令？图像和指令落在同一时间轴上吗？ |
| M2 碰撞 | `m2/collision_review.html`、`m2/validation_report.json` | 碰撞体有没有堵住碗口？局部接触检查是否通过？ |
| M3 装配 | `m3/preview/index.html`、`m3/scene.xml` | 机械臂、物体和台面初始位置是否合理？单独搬走 XML 会丢失它引用的网格 |
| M4 预检 | `m4/preflight.json`、`m4/index.html` | 静置、关节和夹爪动作、数值检查是否允许进入回放？ |
| 投影对齐 | `robot_alignment/index.html` | 同一实测姿态投影到两个机位后，各处差多少？ |
| M5 动力学 | `m5/replay_run.json`、`m5/index.html` | 是否跑完记录时长？到哪里发生接触、侧倒或脱手？ |
| M6 诊断 | `m6/replay_review.json`、`m6/index.html` | 同一时刻实物和仿真分别发生了什么？夹住、抬起还是推倒？ |
| 彩色前景 | `colored/index.html` | 物理状态保持不变时，颜色和材质怎样影响观看？ |
| M7 粗背景 | `m7/background_package.json`、`m7/index.html` | 机械臂周围是否有残影？哪些表面有观测，哪些区域来自补图？ |

[样例的已记录结果](../samples/droid_one_rpl/regression/expected.json)是 40,950 个物理步、40,951 个状态，罐子最大离地约 1.52 mm，随后侧倒，没有入碗。真实录制成功，初始仿真失败。这个差异有诊断价值，应保留原始回放、参数和视频，单独保存以后做的校正。

只需要固定样例的九步 CP2 时，也可直接在新目录运行 `python scripts/astra_sample.py cp2 outputs/my_cp2`。它使用样例默认输入，不维护统一入口的续跑进度。要继续到 CP3，建议一开始就用上面的清单。

<a id="cp3"></a>

## 8. 什么时候还需要模型、精细标注或历史缓存

### 8.1 从首次回放继续校正

先预览同一实验尚未执行的命令。

```bash
python scripts/astra_pipeline.py --inputs "$run/inputs.json" --mode rebuild --resume --until search --dry-run
```

去掉 `--dry-run` 会开始后续计算，其中部分步骤会向模型服务发送图片或请求提案。当前样例默认使用 `gpt-6.3-astra` 和 `http://127.0.0.1:4142/v1`。新数据接入前确认服务可用、允许发送相应图像，并核对[调用预算与续跑规则](pipeline-refactoring/03-workflow.md#r13)。只加 `--resume` 会保留上次的停止点，所以这里明确写出 `--until search`。

| 步骤 | 从哪取得输入 | 新增模型调用与交付 |
|---|---|---|
| `masks` | 本轮粗背景及对应实拍帧 | 模型给出两机位共 16 份精细多边形。写 `masks/annotations.json` |
| `fine` | 粗背景和匹配的精细标注 | 程序生成 `fine/background_package.json`。这才是清单中的 `background` |
| `motion` | 原视频、回放时钟和精细背景中的裁剪区域 | 8 批模型请求，记录 16 个时刻、两个机位的罐顶、罐底和碗口等观测。遮挡点可留空。输出 `motion/observations.json` |
| `scan` 和 `publish`，沿用历史编号 M8 | 首次回放、实拍运动观测、夹爪垫片配置 | 物理回放比较 0.5、0.75、1、1.5、2 倍滑动摩擦，发布 `published/working_friction.json`。无需新提案 |
| `search`，沿用历史编号 M9 | M8 工作倍率、同一实验的状态和场景、候选历史、真实观测 | 模型提出局部调整，程序校验并从初态重放。查看 `search/index.html`、`search/selected_alignment.json` 和 `search/alignment_report.json` |

这里的[摩擦倍率](../samples/droid_one_rpl/cp2_m8_parameter_identification/working_friction.json)作用于夹爪垫片。历史样例选用 0.75，辨识结论为 `range_only`，真实摩擦系数仍未知。[M9 平移](../ar2s/astra63/grasp_alignment/executor.py)将罐、碗和支撑面作为一组移动，机器人和原控制序列保持固定。历史 [c008](../samples/droid_one_rpl/cp2_m9_grasp_alignment/selected_alignment.json) 采用世界坐标 `[−7, −7, +3] mm`，仿真中完成了入碗。新录制不应预填这组数值。

首次启动时可以设置 `--mask-repair-budget N`，允许对合法范围外的内孔修正最多 N 帧，每帧一次。`--friction-sweep N` 给主搜索未成功时的额外物理补试设置上限。两者默认 0，续跑时要保持原参数。完整交付要分别看 `pipeline.json` 中的 `delivery.primary_task_success`、`delivery.friction_sweep` 以及对照图。程序正常结束也可能只交付了失败诊断。

### 8.2 已有一次完整运行，如何选择复用方式

| 想做什么 | 入口 | 应保留的输入 |
|---|---|---|
| 接着同一次实验往下跑 | `--resume` 与原来的 `--mode` | 原 `inputs.json`、`pipeline.json`、已完成阶段的目录、原输入和预算 |
| 基线与运动观测不变，重新扫描和搜索 | `--mode reuse` | 新实验目录里的 `inputs.json`、完整 `cp2/`、`fine/`、`motion/` 以及所引用的共享输入。保持相对路径，避开已有 `scan/`、`published/`、`search/` |
| 复核代码决策和交付文件 | `python scripts/astra_case.py` | Git 中的样例、回归预期、对照材料和 Python 环境。无需历史仿真缓存 |
| 重建 CP2 并复演历史候选 | `python scripts/astra_case.py --rebuild` | 上述样例及历史 c008 的额外依赖。两次动力学分别取自己的上游输入 |

`reuse` 入口先检查 `baseline`、`background` 及 `motion/observations.json`。后续仍会沿[来源引用](../ar2s/astra63/pipeline_sources.py)读取场景、控制、状态与接触缓存、视觉资产、精细区域及模型原回复。只复制三个 JSON 无法重现这条依赖链。若只想先看扫描结果，`reuse --until publish` 不需要新模型调用。详见[复用目录示例](pipeline-refactoring/03-workflow.md#r13)。

<a id="fixed"></a>

**单独复演 c008。** [`python scripts/astra_sample.py c008 outputs/my_c008`](../scripts/astra_sample.md) 读取历史固定候选及对应的完整样例缓存。CP1 的 Blend 和网格已经随样例保存，历史 CP2/CP3 的状态、接触、背景和视频等仍有一部分在 Git 之外。跨机器复现请使用[独立复现入口](pipeline-refactoring/README.md#独立复现入口)指定的代码版本和同版 `c008-inputs.tar`。如果目标是为新录制重建场景，可以跳过这个历史包。

<a id="new-data"></a>

## 9. 换成自己的录制，哪些能沿用，哪些要改

### 9.1 先区分文件格式和当前实现的限制

| 变化 | 可以沿用的部分 | 需要重新准备或修改的部分 |
|---|---|---|
| 同一个机器人和相机，重新录了一次罐子入碗 | 经复核仍有效的设备模型和标定方法 | 新 UUID、视频和 H5、时间表、来源清单、初始物体位置、CP1 包及对应轮廓。旧标注绑定原图，换一次录制就要核对来源 |
| 机位移动或分辨率改变 | 设备型号与任务定义 | 重新确定外参，校正对应分辨率的内参和双目图。[M7 取帧](../ar2s/astra63/static_background/observations.py)目前要求 2560×720 左右并排输入 |
| 录制更短，或抓取发生在别的时刻 | 按采集时间建立映射的逻辑 | 检查 [M4 展示帧](../ar2s/astra63/preflight_config.json)、[粗标注帧](../ar2s/astra63/static_background/config.json) 和 [M8 运动观测时刻](../ar2s/astra63/parameter_identification/config.json)。默认有第 283 帧和 20.3 s 的观测请求 |
| 想从中途某帧开始 | 按时间定位图像和机器人状态的方法 | 现有 CP2-M1 要求两个机位第 0 帧左眼，且起点不能晚于首行控制发送时刻。要设计一致的轨迹截取、时钟重置和新初态 |
| 换机械臂或夹爪 | 观测、标定和时间检查思路 | 适配 profile、关节数、单位、零位、基座与末端安装、执行器、接触几何、垫片名称和动作语义。只有末端轨迹时，还欠缺当前回放器要求的关节目标与观测 |
| 更换操作对象或任务 | 分阶段保存场景、做原动作回放、再用证据校正的流程 | M4 主要支持同一支撑面上的旋转体。物理、着色、标注提示和[成功判定](../ar2s/astra63/grasp_alignment/evaluator.py)多处使用 `beverage_can`、`receiving_bowl` 和入碗条件，需按新任务适配 |

还要特别留意两处代码。当前 [`colorize_scene.run()`](../ar2s/astra63/colorize_scene.py) 与 [`refinement.run()`](../ar2s/astra63/refinement.py) 会从固定的 `samples/droid_one_rpl` 读取部分规格、标定或测量。即使传入新候选，仍可能读到旧样例。接另一条录制时，应先把这些来源改为明确传入的同一份 episode，再做取色和修形。保留原回归样例便于检查改动。

粗标注也需要单独准备。[`static_background --annotate-output`](../ar2s/astra63/static_background/__main__.py) 可以用匹配的 `--prepared` 和 `--stereo` 请求两机位初次标注。统一入口还检查 `supplemental/` 的原始请求、回复和补充遮罩。这一步需要另行取得与首轮画面对应的补充证据，或调整编排以支持无补充遮罩的实验。复制样例的 `supplemental.json` 会导致来源错配。

### 9.2 新录制建议按这个顺序接入

1. **先验证记录。** 把新数据放在独立目录，保留原始时间与单位。完成第 2 节的准备包，运行 CP1-M1，打开双机位拼图。先解决视频解码、错机位、时钟和遮挡问题。
2. **再验证静态几何。** 检查真实初态、双目尺度和世界坐标。用两路相机重投影核对罐底、碗口和台面，把估计值、实测值和假设分开保存。确认 M6 场景包能单独加载。
3. **单独验证命令时间轴。** 将第 6 节命令的 `--cp1-package` 和 `--prepared` 指向新数据。找一帧夹爪接近物体的画面，检查该时刻已经可用的状态和已下发的目标。
4. **补齐真实标注，先看机器人投影。** 用新实验的四项共享输入建立清单，跑到 `robot_alignment`。如果夹爪在接触前就明显错位，先排查时间、标定和模型安装。
5. **保留原动作基线。** 跑到 `cp2`，记录第一次接触、夹持、抬升和释放。失败也保留结果，定位最早的真实与仿真差异。
6. **最后才选择校正项。** 例如接触位置对得上但夹住后滑落，再比较质量、夹爪闭合、接触和摩擦。若任务已完成，先看关键时刻和物体轨迹能否解释实拍，避免只凭最后一帧判断物理精度。

对应的样例、逐阶段预期和可审阅材料见[离线回归案例](../samples/droid_one_rpl/regression/README.md)。这条案例同时保留了初始侧倒和校正后入碗，换录制时应为新任务另外定义实际观察量和成功条件。
