# CP2-M5：固定配置的首次动态回放

入口是独立包 [dynamic_replay/](dynamic_replay/)，命令为 `python -m ar2s.astra63.dynamic_replay`。M5 读取 M4 放行的原场景与原动作时间轴，重置 M3 初态后执行一次物理回放，交付状态、接触、故障与下游播放接口。原 AR2S 默认路径、CP1 和上游 CP2 合同均不修改。

M5 的“完成”是声明区间完整运行；抓取、搬运、释放、是否进入碗中以及 real / sim 同步视频是 M6 的工作。数值预算是否超限、任务是否成功、是否接近真机分别记录，不合并成一个 `success`。

## 输入 → 处理 → 输出

```mermaid
flowchart TD
  M4[M4 preflight.json：允许带假设的首次基线] --> V[验证合同与全部资产哈希]
  M3[M3：原场景 / 机器人 / 初态 / 执行器映射] --> V
  M1[M1：原时间戳动作目标 / 观测 / 视频时间映射] --> V
  V --> I[重置 cp2_initial / 时间零 / 不静置预热]
  I --> T[整数步号 × 0.5 ms]
  T --> C[查找已经到时的最后指令 / 保持 ctrl]
  C --> F[mj_forward：当前状态的位姿、接触和力]
  F --> L[保存每步状态、接触统计 / 采样具体接触点与力]
  L --> S[mj_step：只由动力学推进物体和机器人]
  S --> D{完成区间或数值故障?}
  D -->|继续| T
  D -->|结束| O[ReplayRun：执行状态 / 诊断 / 原始状态与接触日志]
  O --> M6[M6 从实际状态渲染 / 按真实采集时间配视频 / 判断任务行为]
```

| 输入 | 使用方式 |
| --- | --- |
| `cp2_m4_preflight/preflight.json` | 验证全部必需检查、放行字段、原 M3 引用与初态/控制哈希；阻塞报告不可运行 |
| M3 `scene.xml`、`initial_state.json`、`control_mapping.json` | 原模型、已有机器人与相机；从 `cp2_initial` 开始，全部初速为零的既有假设不变 |
| M1 `control_schedule.json` | 270 条有效命令，0～20.475 s；保留 16 个 skip 行的等待，不改为固定 15 Hz |
| 原 H5 observation 与 `time_alignment.json` | 只用于模拟关节与真机观测的时间对照；不回写物体或机器人位置 |
| [config.json](dynamic_replay/config.json) | 日志频率、数值停止保护和诊断阈值；不包含新的物理参数或优化选项 |

## 机械臂和物体具体如何运动？

每个物理步先按 `tick × dt` 查找已经下发的最后一条命令。第一条命令 0.906 s 之前保持原观测姿态；最后一条 20.117 s 之后保持末目标直到 20.475 s。M1 已做第七关节 −π/4 和夹爪映射，M5 不重复转换，不加未来目标插值、五点平滑或新的截断。

只有 `data.ctrl` 会在循环中赋值。模型原有伺服、机构、重力和接触决定下一步 `qpos/qvel`；罐、碗只初始化一次，不使用视觉轨迹逐帧覆盖位置。M4 的静置/探针末态不参与 M5。没有 warm-up、成功搜索或随机化。

`mj_forward` 在当前 held target 下计算一致的位姿、接触和约束力，再记录当前时刻，最后执行一个 `mj_step`。这明确包含每步额外的前向计算；原积分器、求解器、0.5 ms 步长和软接触参数原样保留。使用整数步号查控制，避免浮点累加的引擎时间略早于时间戳而漏掉边界指令。

## 保存哪些状态和接触？

| 输出 | 内容 | Git 策略 |
| --- | --- | --- |
| `replay_run.json` | 入口、源引用、完整资产哈希、完成状态、M6 handoff | 跟踪 |
| `config.json`、`run.json` | 固定配置、实际版本与实现哈希、一次 rollout 的记录 | 跟踪 |
| `execution.json` | 请求时长、已执行步数、有效日志覆盖、警告/故障和停止原因 | 跟踪 |
| `diagnostics.json` | 接触组、穿透/闭环预算、关节目标误差、物体原点位移与高度 | 跟踪 |
| `observed_robot.json` | 按实测状态读取中点配对的关节误差，不与动作目标混淆 | 跟踪 |
| `command_dispatch.json` | 每条命令实际对应的物理 tick、滞后和是否执行 | 跟踪 |
| `contact_catalogue.json` | 实际 geom/body/角色、关节地址和接触力坐标约定 | 跟踪 |
| `cache/states.npz` | 每个物理 tick 的完整状态及接触统计 | 可重算，忽略 |
| `cache/contacts.npz` | 每 10 步即 5 ms 的完整接触点、geom、坐标系和 6D wrench | 可重算，忽略 |
| `cache/terminal_state.npz` | 引擎完整 integration state，含故障状态；失败时标记不可信 | 可重算，忽略 |
| `index.html` | M5 数值概览和曲线；不是 M6 视频页 | 可重算，忽略 |

`states.npz` 保留每步 `time_s`、`engine_time_s`、命令来源行、qpos/qvel/act/ctrl/actuator_force、TCP 世界位姿、每个物体原点位姿与自由关节速度、各接触组的 detected/active 数和最小距离、闭环残差。原数组顺序在 catalogue 与 M3 中确定。位姿用米和 **wxyz** 四元数；自由关节速度前三项为世界坐标线速度，后三项为局部角速度。物体 pose 是 body 原点，不能与惯性中心混称。

`contacts.npz` 使用 `sample_state_index + offsets` 表达变长接触集合。每行保存原 geom 对、语义 pair 索引、距离、世界位置、contact frame 的三行世界方向、condim、约束地址，以及 `mj_contactForce` 的接触坐标系 6 维力/力矩。前三项为 N，后三项为 Nm，不把不同坐标系的 wrench 直接相加。`active` 仅指已分配接触约束，不保证正力或稳固夹持；统计的最大法向力也是 5 ms 采样值，可能漏掉采样间峰值。

## 何时停止，如何解释失败？

| 情况 | 行为 |
| --- | --- |
| 正常到达区间终点 | `baseline_complete=true`；仍不自动判断任务成功 |
| MuJoCo warning、非有限状态/求解输出、时间异常 | 停止，保留有效前缀和原始故障末态，`baseline_complete=false` |
| qvel 任一分量超过 30 | 停止并明确记录。沿用 M4 的混合单位数值保护，不冒充所有关节统一物理限速 |
| 运行时异常或中断 | 保存已完成日志与异常信息；无法写盘、进程被强杀等外部故障不保证完整交付 |
| 穿透超过 3 mm、connect 残差超过 1 mm、joint 残差超过 0.001 rad | 逐步记录超限区间；不调参或把这类超限藏进“完成”字段 |
| 抓空、推倒、跌落 | 继续记录，除非随后触发数值故障；不为抓成功重跑 |

“物体原点升高 2 cm”只是描述性 flag。倾倒、推动也能改变原点高度，所以输出始终保留 `task_outcome=unclassified_pending_M6_review`；M6 必须结合接触、持续运动、释放后位置及视频判断。模拟关节 − 控制目标与模拟关节 − 真实 observation 是两个不同的结果，分别保存。后者按状态读取区间中点配最近物理 tick，不超出有效运行覆盖进行外推，也不把主机时间代理包装成硬件同步精度。

CP1 几何未独立验收、未知质量/摩擦、未知真实控制器响应、精确夹爪身份与图像精度等限制随 `inherited_fidelity` 传给 M6。完成 20.475 s 不能说明这套仿真已能预测真机成功率。

## 新运行、发布 sample 与恢复

使用既有 CP2 环境，本机是 `/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python`。M5 核心不渲染，不依赖 Astra、Blender、API 或 EGL；M6 渲染仍需 EGL 环境。

```bash
python -m ar2s.astra63.dynamic_replay \
  --output outputs/astra63_droid_checkpoint2/cp2_m5_baseline_001

# 把已经执行的结果放进 samples：只复制和重定位引用，不再运行物理。
python -m ar2s.astra63.dynamic_replay \
  --publish-from outputs/astra63_droid_checkpoint2/cp2_m5_baseline_001/replay_run.json \
  --output samples/droid_one_rpl/cp2_m5_dynamic_replay

# 先恢复上游，再以同一固定配置重算；仅补齐哈希相同的缺失缓存。
python -m ar2s.astra63.dynamic_replay \
  --restore-cache samples/droid_one_rpl/cp2_m5_dynamic_replay/replay_run.json
```

输出目录必须不存在且不能位于上游包中。源输入或实现不同，应选择新的运行目录；恢复不覆盖已改动文件。`--restore-cache` 为重建缓存执行固定 replay，不是搜索不同配置；原首次基线保留。代码放入独立子包，避免新增模块改变 M1～M4 原有的顶层实现清单及缓存哈希。

M6 入口为 `ar2s.astra63.dynamic_replay.bundle.load_replay_run`。它核对全部资产、来源链、日志长度/时间轴、接触索引、原始初态与完成字段；不应只读取一个布尔值。`M6_review_available` 也允许检查未完成的运行，但画面只能覆盖 `valid_time_coverage_s`。之后渲染必须从本次保存状态产生，用原相机和 M1 视频采集时间配对，不用 MP4 标称 60 FPS 当真实任务时钟。
