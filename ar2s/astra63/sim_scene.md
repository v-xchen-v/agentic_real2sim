# CP2-M3：已有机器人、物理场景与相机装配

**M3 把 M2 物理资产、M1 回放约定和已有 Panda＋Robotiq 模型装进一个可重新加载的 MuJoCo 场景。** 已在同一条 RPL episode 上运行，生成 [sample](../../samples/droid_one_rpl/cp2_m3_sim_scene/README.md) 和双机位初态 real / sim 页面。它完成装配与静态检查，尚未通过 M4 对齐/稳定性预检查，也没有执行 M5 任务回放。

## 输入 → 输出

```mermaid
flowchart TD
  M1[CP2-M1：初态 / 控制事件 / 机器人清单] --> R[挂接已有 Panda + Robotiq；绑定执行器]
  M2[CP2-M2：凸碰撞片 / 质量惯量 / 支撑 / 数值配置] --> S[组装 MuJoCo 场景]
  R --> S
  CP1[CP1：原位姿 / 相机标定 / 几何与首帧] --> S
  S --> I[初始化关节与被动连杆；保存初态 keyframe]
  I --> V[导出 XML 后重新加载；核对参数与相机投影]
  V --> P[双机位 real / sim 初态页面]
  V --> O[SimScene / 控制映射 / 碰撞审计 / 运行报告]
  O --> M4[CP2-M4：对齐、接触、稳定性与控制预检查]
```

| 输入 | 用途与约束 |
| --- | --- |
| `cp2_m2_physics_assets/physics_assets.json` | 检查 M2 已通过，引用实际凸分片、每个 body 的唯一惯量、原位姿和有限支撑；不重新分解或调参 |
| M2 引用的 `cp2_m1_replay_inputs/replay_inputs.json` | 沿用初始机器人状态、270 条有效命令、原生时间轴与已经转换的目标 |
| M1 指明的 Panda / Robotiq 模型 | 使用清单中的现有 XML、网格和许可证，不让 Astra 重建机器人 |
| M1/M2 共同引用的 CP1 包 | 复用相机标定、初始图像及低面数外形，保留 CP1 未独立验收状态 |

| 输出 | 保存内容 / 下游用途 |
| --- | --- |
| `sim_scene.json` | 下游入口、全部依赖哈希与完成边界；状态 `assembled_pending_M4_preflight` |
| `scene.xml` | 可独立加载的完整 MJCF；机器人、两动态物体、固定有限支撑、两台相机、简化显示几何与灯光 |
| `robot/`、`collision/`、`visual/` | XML 所需本地资产，含机器人许可证；路径均为包内相对路径，无临时目录或外部绝对网格路径 |
| `control_mapping.json` | 按名称找到的关节/执行器 ID、qpos/qvel 地址、真实增益/力与控制限值 |
| `control_schedule.json` | M1 已转换事件的逐字段副本；不再次减偏移、缩放、平滑或重采样 |
| `initial_state.json` | 全部初始 qpos/qvel/ctrl、时间来源、被动关节策略及 `cp2_initial` keyframe 名称 |
| `cameras.json` | 原 K、外参、MuJoCo 相机变换、主点/像素中心转换 |
| `collision_audit.json` | 实际碰撞组、有效摩擦/软接触混合规则、初始接触列表 |
| `validation_report.json` | 重新加载后的编译、参数、控制范围、投影检查与待办；不等于 M4 通过 |
| `preview/` | 两路真实首帧、实际 MuJoCo 初态渲染、内嵌图片的 HTML 页面 |
| `run.json` | 模块运行、源码哈希、依赖版本与渲染后端 |

JSON 合同/配置/结果拟 Git 跟踪。XML、网格、图片和 HTML 可恢复，本地完整保留但 Git 忽略。运行时 loader 会核对完整资产，不能把缺网格的 Git checkout 当作已可加载场景。

## 机器人在哪一步放进来的？

**就是 M3。** 按提供的 `FRANKA_PANDA` 约定，将 Robotiq 的 `base_mount` 挂到 Panda 的 `attachment`，再将 Panda 的 `link0` 放到 M1 提供的基座变换。本例基座为 identity，是 DROID 世界等于机器人基座世界的待验证约定；没有移动罐、碗或相机来配合夹爪。

机械臂命名加 `robot_` 前缀，夹爪加 `robot_gripper_` 前缀。原模型的增益、力限、关节范围、质量、惯量、阻尼/armature、夹爪传动与自碰撞排除都保留，并在导出的 XML 重新加载后与提供的模型比较。前缀也避免嵌套 MjSpec 默认类重名：只在内存编译成功、不检查 XML 重载，会漏掉这类交付问题。

该模型共有 **15 个机器人关节、8 个执行器**：机械臂 7 个，夹爪 8 个关节通过四连杆约束/耦合实现、由 1 个 tendon 执行器驱动。不是 8 个彼此独立控制的机器人关节。模型保留 3 条 equality 约束和 6 条原始机器人自碰撞排除；没有新加机器人对物体/支撑的穿透豁免。

TCP 使用原 profile 的 `base_mount` 局部偏移 `(0,0,0.160) m`。本例初态 FK 给出约 `(0.364501, −0.108026, 0.385086) m`，但尚未与实物机器人投影或真实 TCP 定义独立对齐；它是模型计算结果。

## 初态和控制如何接入？

- 机械臂直接使用 M1 的第 0 行实测状态转换结果，包括已经减去 π/4 的第七关节。M3 不再应用零点偏移。
- 夹爪驱动关节使用 M1 的种子值。其余 6 个被动关节先检查闭环等式；若不满足，只解这些被动关节的几何闭环，保持机械臂和驱动种子不动，不运行动力学静置。本例初始夹爪全开，参考配置已满足约束，未触发求解。
- 机器人和物体 **qvel 全部设为零**，这是明确初始化假设，不声称从 H5 恢复了速度。实测状态读取中点比 CP1 起点晚 66.5 ms，继续保留该偏差。
- 保存 `cp2_initial` keyframe，移除机器人自带的 `home` keyframe，避免误用原模型展示姿态。MuJoCo 的普通 `MjData(model)` 初始值并不自动选择 keyframe；应调用 `reset_scene()` 或 `mj_resetDataKeyframe`。
- 按 joint / tendon 名称查找执行器，不假设 XML 内第几个 actuator 恰好对应第几个目标。M1 的 270 条事件加初态共 271 组目标都通过模型控制范围检查；超范围报错，不偷偷裁剪。

`apply_recorded_targets()` 只改 `data.ctrl`，不会写机器人或物体 qpos，也不会调用 `mj_step`。它沿用 M1 的因果保持：首条有效命令之前保持初态，随后按真实下发时间切换目标，不使用未来目标插值。完整按物理步长推进和保存轨迹由 M5 实现。

## 物理设置是否仍与 M2 一样？

两物体保持 free joint，质量仍为 50 g / 250 g；每个 body 只保留一个显式 inertial，新增显示 geom 的 mass=0。有限支撑没有扩大，也没增加地面。M2 的 0.5 ms 步长、`implicitfast`、Newton、100 次迭代、容差 1e−10、多点凸接触等全局设置逐项核对不变。

但 **加入机器人会产生新的接触对**，不能只看物体自身的 `solref` 就断言所有接触都是 2 ms：

| 接触对 | 当前有效接触时间常数 | 摩擦 / 来源 |
| --- | --- | --- |
| 罐—碗、物体—支撑 | 2 ms | M2 `[1, 0.005, 0.0001]`，未实测假设 |
| 物体/支撑—普通机械臂或夹爪壳体 | 11 ms | M2 2 ms 与机器人原 20 ms 按相同优先级混合；滑动摩擦取两者较大值 |
| 物体/支撑—夹爪内侧接触垫 | 4 ms | 原垫片 priority=1 生效，滑动摩擦分别 0.7 / 0.6 |

原夹爪垫片的高优先级也使有效 `condim=3`：只启用滑动摩擦，不会因为物体自身 condim=6 就自动启用垫片接触的扭转/滚动摩擦。这个差异随审计保留，M4 需要明确验证。

碰撞审计保存实际组参数及混合结果。`mask_enabled` 表示 bitmask 允许该类接触；机器人原有自碰撞排除、同体/父子过滤仍适用。M3 保留提供模型的接触设计，不以未执行的抓取结果调参数；M4 必须检查新的整机接触是否稳定，尤其是薄分片与机械臂/夹爪的接触，不能直接沿用 M2 的局部通过结论。

本例初态有 64 个物体—支撑接触，最小距离约 −1.24×10⁻¹⁰ m，属于接近零的数值接触；没有初态机器人—物体/支撑接触。这里只检查 t=0，不代表机器人运动后无碰撞或场景不会漂移。

## 相机与预览说明

原 `K_left`、外参和 1280×720 分辨率原样保留。使用 MuJoCo 原生 `focalpixel`、`principalpixel` 和 `sensorsize`，分别处理 fx/fy、非中心主点，以及 OpenCV / OpenGL 相机轴向与半像素中心约定。

每台相机额外渲染 9 个已知三维球标记，通过分割图提取像素质心与期望投影比较，最大容差 1 px；样例两机位测试网格的质心误差均为 0 px。这个结果只验证软件投影转换，不能证明原始标定或机器人基座准确到 0 像素。单元测试另覆盖 fx≠fy 的非中心主点情况。

双机位页面并排显示真实首帧与 `cp2_initial` 渲染。物体沿用 CP1 低面数几何和建模配色，使用不透明的均匀颜色；机器人用自带材质，隐藏碰撞分片。**没有迁移 CP1 的实拍顶点纹理或玻璃着色器**，也没有重建完整背景；原高密度视觉资产仍保留在 CP1。页面用于检查装配，不是写实度或几何验收。

## 运行、恢复与使用

本机使用 `/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python`。M3 需要在 M1/M2 依赖之外具备原生 MuJoCo 渲染环境，见 [requirements-cp2-render.txt](requirements-cp2-render.txt)。本次在独立 CP2 venv 中升级 PyOpenGL 至 3.1.10，解决基础环境旧 3.1.0 的 EGLDeviceEXT 缺失；不修改原环境。该 venv 用于 MuJoCo，继承的旧 pyrender 对 PyOpenGL 的固定版本要求与之不同，本任务不使用 pyrender。

从 repo 根目录运行：

```bash
MUJOCO_GL=egl python -m ar2s.astra63.sim_scene \
  --physics-assets samples/droid_one_rpl/cp2_m2_physics_assets/physics_assets.json \
  --output outputs/astra63_droid_checkpoint2/cp2_m3_reproduce
```

输出目录必须不存在且不能位于任一上游输入目录内。程序先检查 M1/M2/CP1 来源，在临时目录组装，导出后从 XML 重新加载、验证、渲染，通过后发布完整目录；不修改旧输出或源文件，不调用模型。

CP1 场景随 Git 提供。先按 [M2 说明](physics_assets.md)恢复碰撞资产缓存，再运行以下命令补齐 M3 缓存。

```bash
MUJOCO_GL=egl python -m ar2s.astra63.sim_scene \
  --restore-cache samples/droid_one_rpl/cp2_m3_sim_scene/sim_scene.json
```

恢复会在临时目录重建并逐文件比较已有哈希，只补齐缺失且相同的缓存，不覆盖变更。不同实现/渲染驱动可能导致预览哈希不同；这种情况应保留旧结果，在新目录重新运行并记录新环境，不能伪装成原缓存。

```python
from pathlib import Path
import mujoco
from ar2s.astra63.sim_scene import load_sim_scene
from ar2s.astra63.sim_runtime import reset_scene, apply_recorded_targets

path = Path('samples/droid_one_rpl/cp2_m3_sim_scene/sim_scene.json')
scene, payload = load_sim_scene(path)
model = mujoco.MjModel.from_xml_path(str(path.parent / scene['scene']))
data = reset_scene(model, payload['initial_state'])
source_row = apply_recorded_targets(
    model, data, payload['control_mapping'], payload['control_schedule'])
# 初始 source_row=-1：保持实测初态。此调用只赋值 ctrl，不推进时间。
# M4 尚未通过，不应直接把 scene 的装配成功当成允许正式 M5 回放的检查结果。
```

自动测试覆盖原模型重载、被动连杆闭环、执行器顺序打乱、目标越界、禁止二次转换和写 qpos、初态重置、实际相机光栅投影。本次新增 9 个测试，Astra 相关测试共 **89 passed**。

下一步是 **CP2-M4：整机初态、FK/实拍对齐、接触稳定性和控制预检查**。本模块未执行任何 `mj_step`，没有抓取成败结论。
