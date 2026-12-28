# CP2-M1：输入核对与回放约定

**M1 把 CP1 场景、真机控制记录、视频时间和已有机器人模型连接成一个可校验的回放输入包。** 它不重建机器人，也不执行物理仿真。当前已对同一条 RPL episode 跑通，结果保存于 [sample](../../samples/droid_one_rpl/cp2_m1_replay_inputs/README.md)。新增入口不改变原 AR2S 默认流程。

## 输入 → 核心处理 → 输出

```mermaid
flowchart TD
  C[CP1-M6：初始物体 / 支撑 / 相机 / 验收状态] --> V[核对 episode、哈希、标定和初始画面]
  D[prepared_episode：H5 / 双路 SBS MP4 / CSV / 标定] --> V
  R[已有 Panda + Robotiq XML / 网格 / RobotProfile] --> A[核对机器人资产、关节与坐标约定]
  V --> T[区分动作目标与实测状态 / 按记录时间建立映射]
  T --> O[ReplayInputs + ControlSchedule + TimeAlignment]
  A --> O
  O --> M2[CP2-M2：物理与碰撞资产]
  O --> M3[CP2-M3 / M5：装配与动态控制]
  O --> M6[CP2-M6：实拍与仿真时间对照]
```

| 输入 | 用途 | 本版边界 |
| --- | --- | --- |
| `cp1_m6_checkpoint/scene_package.json` 及完整资产、`validation_report.json` | 固定初始对象位姿、已缩放米制网格、支撑、相机和 `t_init` | 技术验证必须通过；独立几何验收仍为 `not_accepted`，原样继承 |
| `prepared_episode/trajectory.h5` | 动作目标用于下发；实测状态用于初始化和后续诊断 | 首版要求完整 episode，不自动截掉动作前缀 |
| 两路 SBS MP4、时间 CSV、metadata、标定和准备来源文件 | 将真实帧对应到采集时刻，并核对 CP1 初始画面 | 两机位初始参考均须为左眼 frame 0；不支持任意视频猜测时钟 |
| `FRANKA_PANDA` 与已有 Panda、Robotiq XML/网格/许可证 | 明确后续使用哪个机器人及控制转换 | 核对文件与命名；尚未编译 MuJoCo、验证 FK 或确认实物夹爪完全匹配 |

输出文件相互引用并记录 SHA-256。外部源路径相对输出目录，包内 JSON 只引用本地文件；没有复制视频、CP1 大网格或机器人资产。搬移时应保留相对目录布局，或重新运行 M1；它不是脱离源数据也可独立运行的物理场景。

| 输出 | 保存什么 | 下游如何用 |
| --- | --- | --- |
| `replay_inputs.json` | episode、源引用/哈希、子文件哈希、坐标约定、继承状态与缺口 | M2～M6 的入口，先通过 `load_replay_inputs()` 校验 |
| `control_schedule.json` | 初始实测姿态、实际下发事件、转换后的目标、跳过行、回放区间 | M3/M5 按记录时间取目标，不能再走 legacy 轨迹转换 |
| `time_alignment.json` | 568 个视频帧的原始/相对采集时间、容器时间、SVO 时间、当时可用的动作与观测；286 行 H5 时间 | M4/M6 对齐、解释缺帧与采集/下发时间差 |
| `robot_manifest.json` | 完整 RobotProfile、71 个资产引用与哈希、待验证的基座初值 | M3 装配现有机器人，M4 检查坐标与运动学 |
| `collector_semantics.json` | DROID 采集代码的固定版本链接、关键摘录、解释限制 | 复查 `skip_action` 与 `control_start` 的依据 |
| `run.json` | 实际运行计数、视频检查、软件版本和实现哈希 | 运行证据；不等于 MuJoCo 或任务成功报告 |
| `recorded_streams.npz` | H5 中原始动作/观测/时间数组的压缩副本 | 可选缓存，缺失不阻塞加载；原始 H5 仍是源数据 |
| `SHA256SUMS` | 产物文件校验表 | sample 表只覆盖跟踪文件，缓存另有 payload 哈希 |

## 时间和控制到底如何处理？

本版采用 **记录的 `control_start` 时钟 + 因果保持**。新的有效目标下发前保持初态或上一条目标，不在两个目标之间向未来插值；不按 MP4 的 60 FPS 或原模拟器的 15 Hz 重新压缩时间。

1. 共同零点沿用 CP1：`t_init = 1701398967154 ms`。ext1 首帧为 0 s，ext2 首帧为 +0.005 s。
2. 初始机器人姿态取读取区间中点最接近零点的实测状态。本例为 H5 第 0 行，读取区间 `[1701398967219, 1701398967222] ms`，中点比零点晚 **66.5 ms**。这是有记录的初始化近似，不能称为零点的同步测量；M3/M4 还须明确初始速度策略。
3. 286 行中，`skip_action=true` 的 0～10、281～285 行不形成新命令，但保留时间。采集代码在这类行构造 action 字典而不调用 `env.step`；本例还核对了 `movement_enabled` 与跳过标记互补。
4. 第 11～280 行共 **270 条有效命令**，第一条在 **0.906 s**，最后一条在 **20.117 s**。此前保持初态，此后保持最后目标，直到末行 `step_end` 对应的 **20.475 s**。
5. 指令时刻取 `control_start`，它只是主机上的下发开始代理，不是测得的硬件执行时刻。DROID 来源代码已固定 commit，但该 episode 仅记录采集器版本 1.3，没有历史 commit；语义证据及局限随包保存。
6. Panda 第七关节减 π/4 **一次**；夹爪 0=open、1=closed，乘 255 并保留 profile 的闭合上限 `255 × 0.78 / 0.8 = 248.625`。不按本次最大值重新归一化，也不应用原模拟器的五点夹爪平滑。

同一 H5 行里的图像、读取状态和 action 不是同时发生的。`time_alignment.json` 为每个图像分别查询捕获时刻之前最后下发的有效命令、最后已完成读取的实测状态；找不到则为 `null`，不挪用未来状态。初始化使用最近状态是单独声明的近似，不改变这条诊断规则。

两路视频均为 284 帧，容器标称 60 FPS，但真实采集覆盖分别是 `[0, 20.201] s` 和 `[0.005, 20.206] s`。H5 的 284、285 行没有视频。M6 可用 `video_frame_at()` 在采集覆盖内寻找最近帧，平局取更早帧；默认最大配对误差 50 ms，只是显示容差。覆盖外或离任何帧太远则返回 `None`，不能复制末帧冒充真实对照，也不能把此容差称为曝光同步精度。

## 使用与复现

从 repo 根目录运行，依赖 NumPy、OpenCV、h5py；本机已用 `/Data/agentic_real2sim_xichen6/envs/droid-prep/bin/python` 执行。无需 Astra、Blender、MuJoCo 或 CoACD 运行时。Git 已包含 [CP1-M6 样例](../../samples/droid_one_rpl/cp1_m6_checkpoint/README.md)的全部场景资产。

```bash
python -m ar2s.astra63.replay_inputs \
  --cp1-package samples/droid_one_rpl/cp1_m6_checkpoint/scene_package.json \
  --prepared samples/droid_one_rpl/prepared_episode \
  --output outputs/astra63_droid_checkpoint2/cp2_m1_reproduce
```

输出目录必须不存在且不能位于任一输入目录内。程序先校验来源，在临时目录写包并验证，成功后发布；不覆盖现有 sample 或源文件。完整解码两路视频，验证帧数/尺寸、CSV/H5 时间及首帧左眼与 CP1 PNG 的像素一致。

```python
from pathlib import Path
from ar2s.astra63.replay_inputs import load_replay_inputs
from ar2s.astra63.replay_timing import command_targets_at, video_frame_at

manifest, payloads = load_replay_inputs(
    Path('samples/droid_one_rpl/cp2_m1_replay_inputs/replay_inputs.json'))
schedule = payloads['control_schedule.json']
targets, source_rows = command_targets_at(schedule, [0.0, 0.906, 1.0])
# targets 为 N×8：7 个已转换的关节目标 + 夹爪控制量。
# source_rows=-1 表示初态保持，不能解释成 H5 action。
frames = payloads['time_alignment.json']['cameras']['ext1']['frames']
pair = video_frame_at(frames, 1.0)  # 无有效实拍对应时返回 None
```

原 `RobotSceneSim` 的 legacy loader 尚不能直接消费此时间合同。后续 M3/M5 要新增适配入口，保持这些目标的时间与转换次数；不能再经过旧的 15 Hz 重采样、关节偏移或五点平滑。

## 已验证与下一步

新增测试覆盖不规则时间、前中后跳过动作、因果保持、初态与夹爪转换、H5 非法输入、视频缺口、同一行的时间差，以及 JSON/来源缺失与缓存可选性。样例实际运行额外验证完整源文件、两路视频和已有机器人资产。

M1 完成表示输入完整性和回放约定已建立。CP1 几何精度、机器人 identity 基座/FK、实物夹爪匹配、初始速度、碰撞、质量/摩擦/惯量都还未验证；没有执行任何 `mj_step`。下一模块是 **CP2-M2：碰撞几何与物理先验**。
