# 从原始来源数据到 CP1-M1 输入：流程、信息与设计

更新：2026-12-15。本文描述 **CP1-M1 之前的数据准备**，交付物是 `samples/droid_one_rpl/prepared_episode/`。它是[检查点 1 实现规划](checkpoint1-implementation-plan.md)的前置条件，不新增“第九步”或另一个 CP1 模块。CP1-M1 再把这份 prepared 数据变成完整眼图和带标签的观测包。

这条准备流程已实际执行：视频导出沿用 AR2S 原代码；原件复制、时间对齐、外参字段兼容、打包和审计由我们补充。没有使用 Astra，没有进行物体识别、深度计算或三维重建。已有产物已归档；从 source 一键生成完整 prepared 的通用 CLI 尚未实现。

## 1. 三层目录分别是什么？

| 层次 | 内容及作用 | 与下一层的关系 | Git |
| --- | --- | --- | --- |
| [source_data/](../../samples/droid_one_rpl/source_data/README.md) | 本例选用的七个原始来源文件；两个外部机位 SVO、metadata/H5、两份 ZED 配置和 PointWorld 外参 | 可重新执行解码和准备，原件保持不变 | 约 28 MB，跟踪 |
| [prepared_episode/](../../samples/droid_one_rpl/prepared_episode/README.md) | 通用格式的视频、标定、轨迹、时间映射与来源记录 | **CP1-M1 的输入**；也是原方法 input builder 的共同数据入口 | 约 12 MiB，跟踪 |
| [cp1_m1_observations/](../../samples/droid_one_rpl/cp1_m1_observations/README.md) | CP1-M1 拆出的眼图、抽帧、图像标签、缩放映射和观测索引 | CP1-M2 读取预览理解场景，后续测量按需读取原图 | 精简参考约 2.3 MB 跟踪；`full/` 约 1.08 GB 不跟踪 |

`prepared_episode` 是准备好的**演示数据**，不是原始压缩包的直接解压结果，也不包含运行整个 real2sim 系统需要的所有资源。后续仍需要各阶段工具、模型权重、已提供的机器人模型以及生成的场景产物。

本例 UUID 为 `RPL+32cba90c+2023-11-30-20h-49m-27s`，raw ID 为 `RPL_success_2023-11-30-20-49-27`，任务标注 `pnp-table-to-bowl-cans`。ext1 为 `24013089`，ext2 为 `25047636`。这是选定的公开 DROID episode，尚未确认属于论文 DROID-500。未下载/包含腕部视频，不能称为该 episode 的全部相机原始记录。

## 2. 数据怎样流动？

```mermaid
flowchart TD
  S[固定 source_data 原件与来源哈希] --> D[两台外部相机 SVO]
  S --> Z[匹配的 ZED 标定配置]
  S --> H[原始 metadata 和 trajectory.h5]
  S --> P[PointWorld 原始外参 JSON]
  D --> E[AR2S 原导出器 + ZED SDK]
  Z --> E
  E --> V[两路校正双目 MP4 + 左眼 K / 基线]
  D --> T[我们新增：SVO 时间对照 H5 时间]
  H --> T
  T --> C[逐帧时间 CSV]
  P --> A[我们新增：外参字段兼容副本]
  H --> O[原样复制 metadata / H5]
  V --> B[组装、审计、固定哈希]
  C --> B
  A --> B
  O --> B
  B --> I[prepared_episode：CP1-M1 输入]
  I --> M[CP1-M1：生成观测包]
  I --> R[原 AR2S build_raw_episode：生成原路径运行输入]
```

流程终点是 prepared 数据交付完成。图中的两个消费者用于说明接口边界；**原 `build_raw_episode` 不是生成 prepared_episode 的上游程序，CP1-M1 也不必先运行它。**

## 3. 原始信息来自哪里？

| 来源 | 文件 | 如何匹配 | 保存的原始信息 |
| --- | --- | --- | --- |
| DROID raw 1.0.1 | `24013089.svo`、`25047636.svo` | metadata 的 ext1/ext2 序列号 | 两台相机各自的双目录像和 SVO 时间 |
| 同一条 DROID episode | `metadata_*.json`、`trajectory.h5` | UUID / raw ID | 任务标注、机位角色、完整机器人动作/状态及时间记录 |
| NVlabs/PointWorld 发布的 ZED 配置 | `SN24013089.conf`、`SN25047636.conf` | 相机序列号 | SDK 读取的标定配置 |
| PointWorld-DROID 外参归档 | `<UUID>_cameras.json` | 同一个 UUID | 已优化的相机外参，world→camera |

外参不是从本次视频临时估计的。ZED 配置与 PointWorld 外参也不是从同一个 DROID 压缩包自然得到的，而是另外获取并按序列号/UUID 对应。source_data 保留所需原件与各自来源，不把不同来源混称为“DROID 自带标定”。

完整归档中只需要本条外参成员；保留该成员、归档 URL/哈希和成员路径即可描述来源。SDK、解码环境和模型权重属于运行依赖，不属于原始 episode 文件。具体 URL、SHA-256、许可和选择范围见 [source_manifest.json](../../samples/droid_one_rpl/source_data/source_manifest.json)及 source_data README。

## 4. 每个准备步骤做什么、由谁负责？

以下是数据准备步骤，不是 CP1 的 8 个重建步骤。

| 准备步骤 | 输入 | 处理与设计原因 | 输出 | 执行者 |
| --- | --- | --- | --- | --- |
| 固定来源与身份 | 七个源文件及下载清单 | 核对 UUID、机位序列号和哈希，防止混用 episode 或标定 | 可复查的 source_data | 我们新增的文件整理/校验 |
| 解码与视频导出 | 两路 SVO、匹配 ZED 配置 | 解码并校正左右眼，以可供通用工具读取的格式保存 | 两个双目 MP4、两个 K/基线侧文件 | **AR2S 原导出器 + ZED SDK** |
| 时间对齐 | SVO 时间、H5 相机与控制时间 | 为导出帧找到对应 H5 行，保留播放时间与采集时间的区别 | 两个 timestamps.csv | **我们新增的审计脚本** |
| 外参适配与原件保留 | PointWorld JSON、metadata、H5 | 在副本中补字段以兼容原入口，原动作/状态直接复制 | adapted cameras JSON、原样 metadata/H5 | **我们新增的组装逻辑** |
| 输入审计与固定版本 | 前述九个数据文件 | 核对完整解码、对应关系、矩阵和文件哈希；保存来源与已知限制 | prepared_episode | 我们新增的审计/打包 |

### 视频导出实际沿用了什么？

调用链是原 [extract_stereo_from_svo.py](../../scripts/extract_stereo_from_svo.py) → [export_episodes_from_raw.py](../../scripts/export_episodes_from_raw.py) 中的 `extract_stereo_mp4_from_svo` → [SVOReader](../../scripts/svo_reader.py) / ZED SDK。

本次使用 SDK 4.2.5、关闭深度，读取校正后的左右眼图；原代码将左眼放左侧、右眼放右侧，拼成 2560×720 图，再由 ffmpeg 编码为 MP4（H.264、yuv420p、CRF 18、标称 60 fps）。每只眼为 1280×720。prepared 阶段仍保存并排视频，逐帧左右眼 PNG 的拆分属于下一步 CP1-M1。

原导出器同时从 SDK 读取当前导出分辨率的左眼 K，以及绝对值转换为米的基线，写入 K.txt。**基线约 0.12 m 是同一台双目相机左右眼之间的距离，不是 ext1 和 ext2 两台相机之间的距离。**没有从画面“目测”这些参数，也没有输出物体深度。

### 外参适配为什么没有改几何？

原始 PointWorld JSON 使用 `optimized_extrinsics`。原 [raw_episode.py](../../ar2s/agents_visual/raw_episode.py) 的外参读取优先接受 `refined_extrinsics`，其次 `vggt_extrinsics`。准备副本新增 `refined_extrinsics = optimized_extrinsics`，原字段保留，4×4 数值、单位和 world→camera 方向不变；这只是兼容命名，不是新增优化或精度保证。

原 JSON 在 source_data 和 prepared 的 provenance 中保留。代码中的字段名不能作为“重新标定成功”的证据；矩阵合法性和实际投影精度也要分别判断。

### 哪些东西完全没改？

metadata 与 trajectory.h5 原样复制，其哈希与 source_data 中原件一致。H5 保留完整的 286 行动作/状态；没有为了对齐 284 帧而裁掉最后两行，也没有补造视频帧。准备过程没有运行物体分割、SAM 3D、跟踪或 Astra。

## 5. 时间映射是怎样建立的？

新增脚本使用原 SVOReader 逐帧读取 SVO 时间，将每次成功读取对应的时间与该相机 H5 `frame_received` 比较，寻找最近行，并检查映射唯一、误差在整数毫秒取整范围内。它不是直接假设第 i 帧必然对应第 i 行；本例检查后恰好得到 0…283 → H5 行 0…283。

| CSV 字段 | 含义 | 后续用途 |
| --- | --- | --- |
| `frame_index` | 导出 MP4 的零起始帧号 | 定位图片 |
| `video_time_seconds` | 帧号 / 视频标称 fps | 从播放位置定位帧，不当作采集时间 |
| `capture_relative_seconds` | H5 estimated_capture 相对该机位首帧的秒数 | 保留单机位的估计采集时间；不能分别归零后视作跨机位同步 |
| `svo_timestamp_ns` | 原 SVO 时间戳，接近 frame_received | 保留原时间证据；M1 写入 JSON 时使用字符串防止纳秒精度丢失 |
| `h5_row` | 对应 H5 行 | 关联机器人状态与动作 |
| `h5_frame_received_ms` | H5 记录的接收时间 | 与 SVO 时间交叉核对 |
| `h5_estimated_capture_ms` | H5 估计采集时间 | M1 用共同时间原点做跨机位最近时间匹配 |
| `control_step_start_ms` | 对应控制步开始时间 | 保留控制时间关联供后续使用 |

本例实际限制：

- SDK 声称每段 SVO 有 285 帧，但只有 284 次读取返回 SUCCESS；末尾 EOF 未得到有效图像。沿用原导出行为，记录差异。
- MP4 均为 284 帧、标称 60 fps，播放约 4.733 秒；SVO 时间跨度约 20.201 秒，间隔不恒定。因此不能拿播放器秒数直接定位真实动作时间。
- SVO 与 H5 frame_received 的残差小于 1 ms，SVO 比 estimated_capture 晚约 41～42 ms；这几个字段不能混用，也不代表已测得精确曝光时刻。
- 两机位相同帧号的 SVO 时间差中位数约 4.63 ms，范围约 −12.36…38.00 ms。M1 根据 estimated_capture 做最近时间匹配并保留实际差值，不声称两外部机位严格同步。

**原 AR2S input builder 不消费新增的时间 CSV；CP1-M1 会读取并核对它。** 两条方法共享相同源文件，不等于原方法已经自动使用了这套时间对齐逻辑。后续比较或回放若涉及动作时间，需要显式检查各自消费者，而不能仅凭目录中存在 CSV 就认为两边已经对齐。

## 6. 交给 CP1-M1 的输入契约

直接运行 `python -m ar2s.astra63.observations --sample samples/droid_one_rpl/prepared_episode --output <新目录>`。接口实现见 [observations.py](../../ar2s/astra63/observations.py) 的 `verify_sample`、`load_timestamps`、`load_calibration` 和 `build_observations`。

| 文件 | 数量 | CP1-M1 怎样使用 |
| --- | --- | --- |
| `<serial>-stereo.mp4` | 2 | 全量解码，核对帧数/分辨率/标称 fps，再拆左右眼 |
| `<serial>-stereo.K.txt` | 2 | 第一行 9 个 K 值、第二行米制基线；原尺寸左眼内参 |
| `<serial>-timestamps.csv` | 2 | 核对连续帧号、H5 行和时间；用于跨机位选帧 |
| `<UUID>_cameras.json` | 1 | 核对 episode 身份，读取 world→left-camera 外参，验证刚体矩阵 |
| `metadata_*.json` | 1 | 任务标注、两外部机位序列号、轨迹长度和 UUID |
| `trajectory.h5` | 1 | 读取动作行数和时间数组，核对 CSV；不在 M1 回放动作 |
| `preparation_provenance.json`、`SHA256SUMS` | 各 1 | 校验上述九个数据文件及固定 sample 的一致性 |
| `provenance/` | 目录 | 保存原外参、标定源配置、验证报告和来源/许可材料 |

prepared 输入尚无物体列表、mask、深度、米制网格、物体位姿或选定的最终 `t_init`。这些不能从“数据准备通过”推导出来。只提供了左眼 K 与相机外参，不能为右眼编造额外 K/外参。

准备审计已检查动作数值有限、全视频解码、时间对应与矩阵合法性。M1 会再次检查它真正依赖的文件/时间/矩阵约束；未完成的视觉语义、遮挡和标定投影检查仍保留为 pending，frame 0 只是候选。

## 7. 原方法 builder 与 CP1-M1 是两个消费者

| 消费者 | 输入 | 输出 | 边界 |
| --- | --- | --- | --- |
| 原 `ar2s.agents_visual.cli.build_raw_episode` | prepared 目录 | role 命名视频/K、扁平机器人轨迹、外参 npz、camera_selection、visual input stub | 给原重建路径组装运行输入；固定 `--camera ext1` 的兼容检查不调用 VLM |
| 新 `ar2s.astra63.observations` | 同一 prepared 目录 | 完整眼图、观测索引、预览与标签 | 给 Astra CP1-M2 及后续测量准备观测，不调用 Astra |

本例两个入口都已读入同一准备数据并运行通过。原 builder 的成功不代表 Astra 场景结果已接入原下游；M1 的成功也不代表场景布局验收通过。机器人 profile/模型由后续入口与已有资源提供，不从视频猜测机械臂几何。

## 8. 已有代码与可重复执行范围

| 部分 | 现状 |
| --- | --- |
| SVO → MP4/K | 原 AR2S CLI 可单独执行；命令见 [source_data README](../../samples/droid_one_rpl/source_data/README.md) |
| 时间审计、外参适配、初次 prepared 组装 | 已实际执行的 [prepare_episode.py](investigation/prepare_episode.py)；为本次 episode 写的审计脚本，仍使用最初的本机工作目录常量 |
| Git sample 打包 | 已将原件/准备结果复制为可移植目录，保留了哈希、来源与许可；不是原 builder 自动产出的目录 |
| prepared → M1 观测包 | 新的独立 CLI 已实现、已测试并实际运行；见 [M1 使用说明](../../ar2s/astra63/README.md) |

原审计脚本可以作为已执行逻辑的证据，但**不能声称它已是接受任意 `source_data/` 的通用准备入口**。若要从新 checkout 重新生成完整 prepared，应先解码导出，再按该脚本的步骤做时间匹配、字段适配和审计；后续可把这些步骤封装为显式 source/output 参数的独立入口，仍不修改原导出器。

仅运行已有 prepared → M1 需要 numpy、OpenCV、h5py，不需要 ZED SDK、GPU 或 API key。重新从 SVO 解码还需要 ZED SDK/pyzed、CUDA GPU 和 ffmpeg。本次保留隔离解码环境，不把它们打包进样例。

## 9. 为什么这样分层？

- **原件与转换结果分开：**能检查到底是来源文件、解码、时间对应还是后续重建造成差异；适配字段不污染原外参。
- **共用 prepared 数据：**原方法和 Astra 接收到同一套视频、标定与轨迹，不因各自准备数据而引入额外差异。
- **时间信息单列：**保留原视频编码行为，同时补上精确到帧的对应证据；不通过重编码或裁动作掩盖差异。
- **内参、基线与外参分清：**它们分别解决像素投影、同一机位双目测量和跨机位空间关系，不能互相代替。
- **来源与校验独立：**每层记录自己的输入身份与转换方式。哈希只能证明文件一致性，不证明语义正确或标定精度。
- **可生成的大文件留本地：**源数据和 prepared 足够小而且是固定实验依据；完整眼图可以重建，但按用户要求仍保留本机完整包供后续使用。

## 10. 中间文件保留与清理

权威文件位置为 source_data、prepared_episode 和 cp1_m1_observations。旧导出工作目录中的 MP4/K 与旧 prepared 副本在逐文件确认后可以清理；本条外参原件保存后，完整 PointWorld 相机归档也无需继续占用工作空间。

清理记录见 [data-preparation-cleanup.json](investigation/data-preparation-cleanup.json)：记录删除的文件、原哈希、体积及保留位置/重新获取依据。此前 input_check 中的五个数据链接改为读取当前 prepared_episode，验证报告、审计预览、Astra 接口记录、完整 M1 观测包和解码环境保留。历史准备脚本运行时使用过的目录不再等同于当前权威位置。
