# 单条 episode 数据准备：实际执行记录

执行日期：2026-12-15。代码分支：`repro/droid-one-episode-checkpoint1`；原代码 `880389b`。本次只准备数据、安装隔离解码环境并验证原入口读取，未调用 Astra/VLM，也未执行视觉重建。原方法代码和默认配置没有修改。

## 当前可用的输入

当前共享输入目录：[samples/droid_one_rpl/prepared_episode/](../../../samples/droid_one_rpl/prepared_episode/README.md)；原件见 [source_data/](../../../samples/droid_one_rpl/source_data/README.md)。首次准备使用过的 `droid_data/prepared/droid_one_rpl/raw_data/` 工作副本已清理，两条后续方法读取仓库内固定 prepared 输入，各自新建运行目录。原数据盘下载副本仍保留于 [`droid_data/raw/RPL_success_2023-11-30-20-49-27/`](../../../droid_data/raw/RPL_success_2023-11-30-20-49-27/)。

| 项目 | 实际结果 |
| --- | --- |
| UUID | `RPL+32cba90c+2023-11-30-20h-49m-27s` |
| 任务标注 | `pnp-table-to-bowl-cans`；metadata 的 success 为 true，但不代表重建已成功 |
| 外部相机 | ext1 `24013089`、ext2 `25047636` |
| 录像 | 两路原始 SVO 已下载；各导出 284 帧校正后的左右并排 MP4 |
| 图像大小 | 并排画面 2560×720，单眼 1280×720 |
| 导出帧率/播放时长 | 每路 60 fps、4.733333 秒；这是 SDK 标称帧率下的编码结果，真实时间要查映射表 |
| SVO 时间戳跨度 | 两路均约 20.201 秒，间隔不完全均匀 |
| 双目基线 | ext1：0.1201576309 m；ext2：0.1200320740 m |
| 动作 | 完整 286 行；关节目标形状 `(286, 7)`，夹爪目标形状 `(286,)`；值均为有限数 |
| 外参 | 原始 PointWorld JSON 已保留；两矩阵为有效 4×4 刚体变换，旋转正交性与行列式检查通过 |
| 原入口兼容性 | `build_raw_episode --camera ext1` 已成功，保留 ext2 为补充机位；没有触发自动选机位 VLM |
| 腕部视频 | 本次未下载，原入口允许缺省 |

内参与基线来自 ZED SDK 对实际 SVO 的读取。外参只在准备副本中增加 `refined_extrinsics` 兼容字段，数值直接复制 `optimized_extrinsics`，保留世界到相机方向及原字段。矩阵数值检查通过，不等于已证明相机与机器人在画面上精确对齐；该项仍需后续投影/渲染核查。

## 两个必须带入后续实验的时间问题

### 导出帧数与动作行数不同

ZED SDK 4.2.5 对每路 SVO 报告 285 帧，但只有 284 次 `grab()` 返回 `SUCCESS`。尝试定位最后一帧也返回 `END_OF_SVOFILE_REACHED`；EOF 后的时间戳和位置不能据此当成已成功解码的图像。未修改的 repo 导出器因此各输出 284 帧。本次保留这一行为，未猜测补图或改写原 SVO。

将每张成功帧的 SVO 时间戳与 HDF5 的 `frame_received` 比较后，**导出帧 0～283 唯一对应 HDF5 行 0～283**，差异均小于 1 ms，符合 HDF5 毫秒整数截断的量级。动作行 284、285 没有对应导出画面；完整动作仍保留为 286 行，不做静默裁剪或重复末帧。

原输入构建器接受了这组输入。对初始场景检查，第 0 帧与第 0 行存在对应；对后续整段跟踪或动态回放，仍需显式处理末尾两行动作没有画面的事实，不能把 builder 通过当成时序完整性已经解决。

### MP4 播放时间不是真实采集时间

原导出器采用 SDK 报告的 60 fps 编码，但保存帧的实际间隔中位数约 66.75 ms，且会变化。因此原本约 20.2 秒的 SVO 时间跨度，编码为约 4.73 秒视频。直接把视频第 1 秒当作真实演示第 1 秒会错位。

每路已保存 `<serial>-timestamps.csv`，同时放在共享输入目录和 audit 目录。字段包含：

```text
frame_index
video_time_seconds          导出 MP4 中的帧时间（frame_index / 60）
capture_relative_seconds    HDF5 estimated_capture 相对该机位首帧的时间
svo_timestamp_ns
h5_row
h5_frame_received_ms
h5_estimated_capture_ms
control_step_start_ms
```

SVO 时间戳更接近 HDF5 的 `frame_received`；相对 `estimated_capture` 约晚 41～42 ms，不能直接把两者混用。Astra 若按视频播放秒数返回参考时刻，先对应到导出帧号，再用该 CSV 转换到原动作行和采集时间。原方法与 Astra 都沿用同一导出视频；以后若增加实时速率的预览视频，必须标明是派生物并保留映射，不能悄悄替换某一组输入。

两机位同编号帧也并非严格同时曝光：ext2 相对 ext1 的时间差中位数约 4.629 ms，范围约 −12.358～38.000 ms；第 0 帧相差约 4.637 ms。初始参考暂取两路第 0 帧作为候选，待检查物体是否静止、遮挡是否允许估计初始布局后再确定。运动阶段的多视角测量应查时间戳，不能一律认为相同帧号完全同步。

## 文件与证据

下图记录首次执行时的工作目录。旧 exported MP4/K、旧 prepared 工作副本及 PointWorld 全量相机归档已在固定样例打包后清理；audit、原输入检查结果和下面的预览/报告链接仍保留。当前权威位置与边界见[完整准备流程](../source-to-cp1-m1-input.md)。

```text
droid_data/
├─ raw/RPL_success_2023-11-30-20-49-27/    原始 metadata、HDF5、两路 SVO
├─ pointworld_download/cameras.tar.zst    原标定归档，所需成员归档后已清理
├─ pointworld_cam_extrinsics/             原始单条 cameras JSON
├─ zed_calib/                            两台相机的 SN*.conf
├─ checkpoint1_downloads.json            来源 URL、文件大小与 SHA-256
└─ prepared/droid_one_rpl/raw_data/
   ├─ 24013089-stereo.mp4 / .K.txt
   ├─ 25047636-stereo.mp4 / .K.txt
   ├─ 24013089-timestamps.csv
   ├─ 25047636-timestamps.csv
   ├─ metadata_<UUID>.json
   ├─ <UUID>_cameras.json                 带兼容字段的副本
   ├─ trajectory.h5                      完整原始动作与观测
   └─ preparation_provenance.json        准备文件的 SHA-256 与适配依据

outputs/data_preparation/
├─ exported/<raw_id>/                    原脚本直接导出的 MP4 与 K
├─ audit/                                全帧解码检查、时间映射、初始图与抽帧
└─ input_check/droid_one_rpl/             原 builder 成功读取的证据
   ├─ raw_episodes/
   └─ visual_droid_one_rpl.py
```

- [双机位抽帧预览](../../../outputs/data_preparation/audit/two-view-contact-sheet.jpg)：每个机位抽取 0、94、188、283 帧，按行排列，标明相机与帧号。
- [ext1 初始左眼图](../../../outputs/data_preparation/audit/24013089-frame000000-left.png) · [ext2 初始左眼图](../../../outputs/data_preparation/audit/25047636-frame000000-left.png)。
- [验证报告](validation.json) · [下载与来源清单](downloads.json) · [固定共享输入清单与哈希](prepared-input.json) · [原入口执行日志](input-build.log)。
- [准备与检查脚本](prepare_episode.py)：复用原 SVOReader，校验完整导出、创建时间映射和共享输入，不更改原方法。

预览图已生成，但本次工具未能将图片有效显示到助手视野，因此没有据图确认对象数量、具体形状或初始遮挡。任务解释仍来自 metadata；人工/Astra 视觉检查和基于标定的投影核查是下一步，不在这里虚报通过。

## 环境与可重复执行命令

系统盘准备前仅余约 1.6 GB。数据和隔离环境实际放在 `/Data/agentic_real2sim_xichen6/`：仓库 `droid_data` 与 `outputs/data_preparation` 是指向该数据盘的链接。没有改动系统默认 Python、原方法环境或 `/usr/local/zed`。

解码环境为 Python 3.10 的独立 venv，ZED SDK 4.2.5（CUDA 12.1 build）仅解压到本地；`pyzed 4.2` 安装在该 venv。缺少的 `libturbojpeg` 从 Ubuntu 包提取到本地运行库目录。原 conda 基础 Python 的 C++ 库过旧，启动器通过进程内 `LD_PRELOAD` 选择系统 `libstdc++`，不更改全局环境。[Python 依赖版本](droid-prep-requirements.txt)

实际启动器：`/Data/agentic_real2sim_xichen6/setup/run-droid-prep`。以下命令从本仓库根目录执行：

```bash
# 使用原仓库导出器；已存在的 MP4 + K 会跳过。
/Data/agentic_real2sim_xichen6/setup/run-droid-prep \
  -m scripts.extract_stereo_from_svo \
  --raw_id RPL_success_2023-11-30-20-49-27 \
  --raw_root droid_data/raw \
  --output_root outputs/data_preparation/exported

# 逐帧验证、时间映射、准备输入和预览图。
/Data/agentic_real2sim_xichen6/setup/run-droid-prep \
  notes/2026-12-15-astra63-droid-checkpoint1/investigation/prepare_episode.py

# 只验证原入口能读这份输入；固定 ext1，避免触发 VLM。
/Data/agentic_real2sim_xichen6/setup/run-droid-prep \
  -m ar2s.agents_visual.cli.build_raw_episode \
  droid_data/prepared/droid_one_rpl/raw_data \
  --episode-id droid_one_rpl --camera ext1 \
  --artifact-root outputs/data_preparation/input_check
```

最后一步本次已执行成功；再次执行若提示目标已存在，应保留已有证据或换一个检查目录，不必覆盖。`ext1` 只是本次无 API 调用的兼容检查选择，不是模型判定的最优机位。构建出的机器人 profile 是 repo 默认的 `franka_panda + robotiq_2f85`，也不代表已据图验证其与这条真实记录完全一致。

原始来源下载 URL 和 SHA-256 见 `downloads.json`；详细下载命令复用[原准备指南](../../2026-12-14-agentic-real2sim/droid-one-episode.md)。ZED SDK 包与解压文件、venv 和安装日志保留在数据盘，未放入代码仓库。

## 仓库内固定 sample（2026-12-15）

按用户要求，准备后的共享输入已复制为仓库内真实文件：[samples/droid_one_rpl](../../../samples/droid_one_rpl/prepared_episode/README.md)，约 12 MiB，使用普通 Git 跟踪。后续原方法与 Astra 路径统一读取此目录，原始 SVO 和解码环境仍保留在数据盘。样例包含九个输入、可移植 provenance、完整哈希和上游外参许可；不依赖本机数据盘链接。

样例文件与原准备输入逐项 SHA-256 一致。原 `build_raw_episode` 使用 `samples/droid_one_rpl/prepared_episode --episode-id droid_one_rpl --camera ext1 --artifact-root outputs/data_preparation/tracked_sample_check` 再次构建成功，得到两个机位和 286 行轨迹；没有 API 调用，没有改动原入口代码。视频/动作时间差异和初始帧待检查状态仍适用。

样例在主代码仓库暂存，尚未 commit 或 push；本 feature 文档属于独立 notes 仓库。

## 原始来源子集也纳入 sample

用户确认后，新增 [source_data/](../../../samples/droid_one_rpl/source_data/README.md)，原样复制两个外部机位 SVO、metadata、trajectory.h5、两份 ZED 配置和本条 PointWorld 原始外参 JSON。七个源文件合计 27,815,883 字节，均匹配此前下载清单的 SHA-256。连同说明和许可约 28 MB，普通 Git 跟踪，不使用 LFS。

本目录包含本次选用的来源子集，不是包含腕部视频的完整 episode；完整外参归档、ZED SDK 和权重不纳入 sample。原数据盘副本保留。metadata/H5 和原始标定副本与 prepared_episode 中相应文件一致，新增文件的哈希、上游 URL 和目录关系都记录在 source_manifest.json。

已验证原导出器的 SVO 路径查找能识别新目录的两台外部相机，并将缺少的腕部 SVO 识别为不存在。本次未重新解码视频或生成新场景；先前 prepared/M1 结果继续使用。原始来源、prepared 输入和精简观测的三份校验表均通过，完整 M1 眼图仍被忽略。

## 中间副本清理

按用户要求，删除 15 个中间文件，共 42,521,003 字节（约 40.55 MiB）：原视频导出目录的 4 个 MP4/K 文件、旧 prepared 工作目录的 10 个文件，以及 PointWorld 相机归档。前两组逐文件与当前 prepared 输入或保留的历史 prepared-input.json 比对，完全一致后才删除；归档核对原下载哈希，并确认本条所需成员已保存在 source_data。

首次 input_check 的五个符号链接已改向当前 prepared_episode。旧准备脚本里的工作目录常量仍代表最初执行位置；重跑该脚本前需先按本页命令重新导出视频。这次没有把可写工作目录链接到固定 sample，以避免历史脚本覆盖样例。

完整清单及保留位置见 [data-preparation-cleanup.json](data-preparation-cleanup.json)。保留原始下载副本、source_data、prepared_episode、完整 M1 观测包、审计/接口验证证据、解码环境和 SDK；只清理已经核实的中间文件。
