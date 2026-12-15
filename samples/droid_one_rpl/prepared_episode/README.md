# Prepared episode：准备后的单条 DROID 演示数据

这是 Stage 1+2+3 → 检查点 1 的固定共享输入，供原方法和新增 Astra 路径比较。约 12 MiB，使用普通 Git 跟踪真实文件，无需 Git LFS、数据盘链接或重新解码 SVO。它是准备好的输入，尚不是完成重建或通过视觉验收的场景。

`prepared_episode` 表示**从原始 episode 选取所需观测，完成格式转换、标定补充与时间对应后得到的数据包**。它既不是原始压缩包的完整解压目录，也不是运行整个 real2sim 系统需要的全部输入。它是原方法的 input builder 和 Astra CP1-M1 共用的 episode 数据入口；后续可以继续使用这里保留的轨迹和标定，但还需要各阶段的中间产物、工具、模型权重和已提供的机器人模型等资源。

## 从原始数据到这个目录做了什么？

| 原始来源 | 准备操作 | 当前文件 |
| --- | --- | --- |
| 本条 DROID 的两台外部相机 SVO | 使用原仓库导出器和 ZED SDK 解码，导出校正后的左右眼并排视频 | 两个 `*-stereo.mp4` |
| ZED 相机标定（与相机序列号对应的配置） | 通过 SDK 读取本次导出分辨率的左眼内参及米制基线 | 两个 `*-stereo.K.txt`；原标定配置保留在 `provenance/` |
| 原始 DROID metadata 与 trajectory H5 | 原样复制，不裁动作、不改轨迹 | `metadata_*.json`、`trajectory.h5` |
| SVO 帧时间与 H5 相机/控制时间 | 逐帧对照，记录导出帧号、H5 行和不同时间字段 | 两个 `*-timestamps.csv` |
| PointWorld-DROID 外参归档中本 episode 的 JSON | 取出匹配记录，为原 repo 兼容接口新增 `refined_extrinsics`，值等于原 `optimized_extrinsics`；没有重新估计相机 | `*_cameras.json`；原 JSON 保存在 `provenance/` |
| 上述来源与准备结果 | 保存 URL、转换记录、验证结果、许可和文件哈希 | `preparation_provenance.json`、`provenance/`、`SHA256SUMS` |

因此，并不是“从一个 raw 压缩包里拿出几个文件”就能得到本目录。原始 episode 和标定来自不同来源，视频经过解码导出，时间映射与兼容字段是准备时新增的。此包只包含本次选择的两个外部机位，未下载/包含腕部视频，也没有包含原始 SVO。

```text
DROID 原始 episode：两机位 SVO + metadata + trajectory.h5
                  + 匹配的相机标定 / PointWorld 外参
                              ↓ 数据准备
                      prepared_episode/
                      ↙               ↘
              原方法 input builder    Astra CP1-M1
                                         ↓
                               cp1_m1_observations/
```

已另存 [M1 固定观测参考](../cp1_m1_observations/README.md)：16 张预览、双机位拼图和可移植 manifest，方便 checkout 后直接审阅。完整眼图及观测索引放在相邻的本地 `../cp1_m1_observations/full/`，不纳入 Git，可由 M1 重新生成。本目录校验表覆盖固定输入，观测目录有独立校验表。

- Episode：`RPL+32cba90c+2023-11-30-20h-49m-27s`
- Raw ID：`RPL_success_2023-11-30-20-49-27`
- 原始版本：DROID raw `1.0.1`。
- metadata 中的任务：`pnp-table-to-bowl-cans`，`success=true`。具体对象和遮挡尚待视觉确认；未确认此条属于论文 DROID-500。
- ext1：`24013089`；ext2：`25047636`。未包含腕部相机视频。

## 包含什么

| 文件 | 用途 |
|---|---|
| `24013089-stereo.mp4`、`25047636-stereo.mp4` | 两个外部机位各自的左右眼并排视频，2560×720，每只眼 1280×720 |
| `*-stereo.K.txt` | 对应左眼内参及双目基线（约 0.12 米；不是两台外部相机之间的距离） |
| `*-timestamps.csv` | 导出帧号、播放时间、SVO 时间、H5 对应行与控制时间 |
| `*_cameras.json` | 两个机位的外参，world→camera；来自 PointWorld 的优化结果 |
| `trajectory.h5` | 原始完整机器人状态与动作，286 行 |
| `metadata_*.json` | 原始 episode metadata |
| `preparation_provenance.json` | 九个共享输入文件的尺寸和 SHA-256、转换说明 |
| `provenance/` | 原始外参、相机标定配置、来源 URL/哈希、验证报告和上游许可 |

本例选用的原始 SVO、metadata、轨迹和标定原件已另存并跟踪于 [source_data/](../source_data/README.md)。完整外参归档、ZED SDK、模型权重和完整运行产物不纳入 Git。使用这里的 MP4 不需要 ZED SDK；从 SVO 重新导出才需要它。

## 如何使用

在已安装本项目原入口依赖的 Python 环境中，从仓库根目录运行：

```bash
python -m ar2s.agents_visual.cli.build_raw_episode \
  samples/droid_one_rpl/prepared_episode \
  --episode-id droid_one_rpl --camera ext1 \
  --artifact-root outputs/sample_input_check
```

输出为 `outputs/sample_input_check/droid_one_rpl/` 下的 `raw_episodes/` 和 `visual_droid_one_rpl.py`。显式选择 ext1，使本次输入构建不触发自动选机位的 VLM；这不表示 ext1 已被判断为最优视角。原入口代码和默认配置均未修改。

校验样例完整性：

```bash
cd samples/droid_one_rpl/prepared_episode
sha256sum -c SHA256SUMS
```

两种方法均读取本目录，输出和缓存写到各自独立目录。不要因某种方法重建失败而替换样例。初始参考暂为 frame 0，仍需检查遮挡和投影；确认或更改参考帧时，两种方法必须同步使用同一个选择。

## 时间对应与已知限制

两段 MP4 均完整解码得到 **284 帧**（0…283），而原 H5 有 **286 行**。ZED SDK 报告 SVO 有 285 帧，但只有 284 次读取返回 SUCCESS；末尾读取返回 EOF。保留原导出器行为，未补帧、裁动作或编造缺失图像。

导出帧 0…283 唯一对应 H5 行 0…283，SVO 时间与 `frame_received` 的差小于 1 ms，符合整数毫秒取整。H5 行 284、285 没有导出图像。SVO 时间比 H5 的 `estimated_capture` 晚约 41–42 ms。CSV 的 `capture_relative_seconds` 来自 H5 `estimated_capture` 相对该机位首帧的时间；SVO 时间单独保存在 `svo_timestamp_ns`。两者不能混用，也不应当作已验证的精确曝光时间。

MP4 标称 **60 fps / 4.733 秒**，但 SVO 时间跨度约 **20.201 秒**，帧间隔也不固定。不得用 MP4 播放秒数推算机器人真实运动时间，应读取 `*-timestamps.csv`。两个机位同帧号也并非严格同步：ext2−ext1 中位数约 4.63 ms，范围约 −12.36…38.00 ms，frame 0 相差约 4.64 ms。

已经验证完整视频解码、动作数值有限、内参与基线、外参旋转矩阵有效，以及原输入 builder 可以读取。尚未完成对象/遮挡视觉核查、外参投影精度验证或场景重建。原入口默认 `franka_panda + robotiq_2f85`，尚未据画面验证与真实硬件完全一致。

## 来源、转换和许可

原始视频、轨迹、metadata 来自 [DROID 数据集](https://droid-dataset.github.io/)，下载入口见 [官方说明](https://droid-dataset.github.io/droid/the-droid-dataset.html)。感谢 DROID 作者及数据采集团队。原始 URL、文件哈希和 PointWorld 归档成员记录在 [downloads.json](provenance/downloads.json)。官方数据说明页本次未找到明确的原始数据许可声明；这里保留来源，不把本仓库代码许可当作数据许可。

视频与 K 使用本仓库 `880389bda289d2e78154c73ae1b6d23b7a650557` 的原 `scripts.extract_stereo_from_svo` 导出，ZED SDK 4.2.5、关闭深度。轨迹和 metadata 原样复制；时间 CSV 是逐帧对照 SVO 和 H5 后生成的附加信息。完整验证结果见 [validation.json](provenance/validation.json)，其中路径相对本 sample 根目录。

外参来自 NVIDIA 的 [PointWorld-DROID](https://huggingface.co/datasets/nvidia/PointWorld-DROID)。原 JSON 保存在 [pointworld-original-cameras.json](provenance/pointworld-original-cameras.json)；输入副本仅新增 `refined_extrinsics`，值等于原 `optimized_extrinsics`，保留原字段及 world→camera 方向，未重新估计相机。此字段适配不代表新增的精度保证。

PointWorld-DROID 外参及其改动受随附 [NVIDIA License](provenance/PointWorld-DROID-LICENSE.pdf) 约束，允许按其条款复制和分发，用途限于非商业研究或评估；它不继承本仓库的代码许可。[上游数据卡](provenance/PointWorld-DROID-dataset-card.md) 一并保留。两个原始 `SN*.conf` 来自 [NVlabs/PointWorld 的 data 分支](https://github.com/NVlabs/PointWorld/tree/data/real/droid_zed_calibrations)，附该项目的 [Apache 2.0 许可](provenance/PointWorld-code-LICENSE.txt)。
