# CP2-M3 sample：已有机器人与 MuJoCo 场景装配

Episode：`RPL+32cba90c+2023-11-30-20h-49m-27s`。已装配并重新加载验证，生成双机位初态 real / sim 对照；**没有运行动力学时间步或真机动作回放，M4 预检查尚未通过**。

入口：[sim_scene.json](sim_scene.json)。初态页面：[preview/index.html](preview/index.html)，由实际 MuJoCo 初始状态渲染；预览采用均匀物体配色，不继承 CP1 的写实顶点颜色/玻璃着色器。

| 实际结果 | 值 |
| --- | --- |
| 已有机器人 | Panda + Robotiq 2F-85，M1 指明的模型和参数 |
| 执行器 | 7 个机械臂执行器 + 1 个夹爪 tendon 执行器 |
| 机器人关节 / 约束 | 15 个关节、3 条 equality、6 条原始自碰撞排除 |
| 完整模型 | nq=29、nv=27、nu=8、27 bodies、860 geoms、2 cameras |
| 物体 / 支撑 | 罐和碗均动态；原有限支撑固定，未增加地面 |
| 初态 | M1 实测状态；读取中点距 CP1 零点 +66.5 ms；全部速度设零的明确假设 |
| 目标检查 | 初态 + 270 条命令均在模型控制范围内，不二次转换、不裁剪 |
| 相机软件检查 | 各 9 个标记的实际分割质心与期望投影一致；不等于验证实物标定 |
| 初始接触 | 64 个物体—支撑接触，最小距离约 −1.24×10⁻¹⁰ m，无初始机器人—物体/支撑接触 |
| 数值配置 | 保留 M2 全局 0.5 ms 步长、多点凸接触等设置；机器人接触混合参数另行记录 |
| 模型调用 / `mj_step` | 0 / 0 |

**基座 identity、机器人 FK/实拍对齐、实物夹爪身份和完整场景稳定性仍待 M4。** 质量/摩擦、碗形/尺寸依旧是上游假设；CP1 `not_accepted` 原样继承。

- [control_mapping.json](control_mapping.json)：按名称绑定的执行器、关节地址和原控制参数。
- [control_schedule.json](control_schedule.json)：M1 已转换事件的完整副本，禁止再次减第七关节偏移或平滑/重采样。
- [initial_state.json](initial_state.json)：完整初态、零速度假设、被动连杆闭合记录；使用 `cp2_initial` keyframe。
- [cameras.json](cameras.json)：标定 K、外参及原生 MuJoCo 相机参数。
- [collision_audit.json](collision_audit.json)：实际碰撞组、混合参数和初始接触。
- [validation_report.json](validation_report.json)：XML 重新加载后的编译与检查；success 仅表示 M3 装配成功。
- [run.json](run.json)：源码哈希和运行环境。

`scene.xml` 及 `robot/`、`collision/`、`visual/`、`preview/` 全部本地保留、Git 忽略，可恢复。JSON、README 与 Git 规则拟跟踪；顶层 `SHA256SUMS` 只覆盖跟踪文件，manifest 另记录完整资产哈希。机器人许可证复制在本地 `robot/` 中，原件已由 repo 提供。

CP1 场景随 Git 提供。先恢复 [M2 缓存](../cp2_m2_physics_assets/README.md)，再运行以下命令补齐本目录的缓存。

```bash
MUJOCO_GL=egl python -m ar2s.astra63.sim_scene \
  --restore-cache samples/droid_one_rpl/cp2_m3_sim_scene/sim_scene.json
```

独立新运行：

```bash
MUJOCO_GL=egl python -m ar2s.astra63.sim_scene \
  --output outputs/astra63_droid_checkpoint2/cp2_m3_reproduce
```

默认输入即本例 CP2-M2。恢复只补齐哈希相同的缺失文件；不同实现或渲染环境造成差异时停止，不覆盖旧结果。

本机使用 `/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python`，渲染依赖见 [requirements-cp2-render.txt](../../../ar2s/astra63/requirements-cp2-render.txt)。操作与运行接口见 [模块说明](../../../ar2s/astra63/sim_scene.md)：先 `load_sim_scene`、`reset_scene`，再由 `apply_recorded_targets` 赋值 ctrl；这三个步骤不会执行任务回放。

下一模块是 CP2-M4。尤其需要检查新接触对：物体与普通机器人碰撞的时间常数为 11 ms；夹爪垫片优先级保留原 4 ms、滑动摩擦 0.7/0.6、condim=3。这些不同于 M2 物体之间的 2 ms、condim=6，不能把局部落入通过当作整机预检查通过。
