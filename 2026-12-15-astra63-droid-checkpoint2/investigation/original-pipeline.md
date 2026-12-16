# CP2 前置调查：原流程有哪些可复用部分？

2026-12-15，只读调查。主仓库版本 `ae2d481`；原 AR2S 入口未被 Astra 路径修改。本文区分已查到的代码行为与 CP2 的拟议适配，不代表已经运行原方法或 CP2。

## 原 CP1 后的执行链

[`run_pipeline.py`](../../../ar2s/run_pipeline.py) 的固定顺序是：

```text
visual_processing → geometry_prior → scene_view_repair
→ physical_prior → scene_prep → grasp_optimization
```

原第 4 阶段补充物理先验；第 5 阶段调用碰撞准备和确定性标定；第 6 阶段选择 sweep 或 loop 做抓取优化。CP2 可以借用前三者中的工具和底层单次动态执行，但不能直接运行到 `grasp_optimization` 后声称这是“未优化的首次回放”。

## 查证表

| 主题 | 源码事实 | 对 CP2 的意义 |
| --- | --- | --- |
| 质量 | [`agents_physical_prior/apply.py`](../../../ar2s/agents_physical_prior/apply.py) `_mass_from_density` 用密度×网格体积×尺度³，保留用户给定提示 | Astra 米制网格无需再次缩放；罐外包络体积不代表金属材料体积，缺少壁厚/内容物时需显式先验 |
| 凸分解 | [`collision_prep.py`](../../../ar2s/agents_sysid/collision_prep.py) 为对象生成 CoACD 片并写 `collision_dir` | 可复用算法；碗必须实际检查内腔，不能默默退回单凸包 |
| scene prep | [`orchestrator_prompt.md`](../../../ar2s/agents_sysid/orchestrator_prompt.md) 要求依次调用 `collision_prep`、`calibrate_scene`；明确不做抓取优化 | 模块边界清楚，但上层 agent 不是 CP2 必需依赖 |
| 基座与支撑 | [`calibrate.py`](../../../ar2s/agents_sysid/calibrate.py) 默认 `optimize_robot_base=False`、identity 基座；支撑参数从 manifest 透传 | 默认位姿是约定，不是新测量；CP2 要检查 CP1 世界坐标是否一致 |
| 机器人配置 | [`robot_profile.py`](../../../ar2s/droid_sim/scene/robot_profile.py) `FRANKA_PANDA` 指定 Panda/Robotiq XML、7 个关节、joint7 零位偏移、夹爪映射 | 使用现有资产，检查真实设备匹配；不让 Astra 重建机器人 |
| 动作导出 | [`raw_episode.py`](../../../ar2s/agents_visual/raw_episode.py) 读取 H5 `action/joint_position`、`action/gripper_position`，转为平铺数组 | 这代表目标指令，不是 `observation/robot_state` 实测轨迹；必须分别保存含义 |
| 仿真时间 | [`robot_scene_sim.py`](../../../ar2s/droid_sim/scene/robot_scene_sim.py) 默认 15 Hz 控制、60 Hz 展示、每展示帧 10 个物理步；按固定整数比例插值 | 不能不加说明地用于当前非严格 15 Hz 的记录；新增入口需显式时间策略 |
| 物体位姿接口 | 同文件 `_load_pose_sequence` 要求存在初始 pose，后面缺帧则保持上一帧 | 动态初始化可兼容单帧，但不能把内部补齐数组当成真实跟踪序列；禁用于伪造运动学成功 |
| 动态 / 运动学 | 同文件 `sim_one_frame`：运动学分支逐帧写机器人及物体 qpos 并 `mj_forward`；动态分支设 ctrl 并 `mj_step` | CP2 正式回放必须走动态分支，物体后续位置由物理计算 |
| 刚体装配 | 同文件 `_build_mjcf_model`：动态对象加 freejoint；视觉 geom 不参与碰撞且质量为 0；质量分到凸片，`condim=6` | 必须核对编译后的总质量/惯量和碰撞配置；凸片均分质量只是近似 |
| 碰撞模式 | [`skills/probe_grasp.py`](../../../ar2s/agents_sysid/skills/probe_grasp.py) `robot_collision_filter` 由参数控制是否屏蔽非抓取对象；顶层 PipelineConfig 当前 `full_collision=True` | 首版需明确保留碗/台面等接触。旧 docstring 仍描述 reduced mode，不能只读注释推断当前默认 |
| 成功指标 | [`grasp_probe.py`](../../../ar2s/droid_sim/grasp_probe.py) `DISPLACEMENT_THRESHOLD_M=0.05`；`_analyse_lift` 的 `grasped` 实际为最大 3D 位移 ≥ 阈值 | 推开、碰飞也可能满足。持续抬升/TCP 距离是 legacy 诊断，不再 gating；CP2 要另写任务结果语义 |
| 显示外观 | [`scene_config.py`](../../../ar2s/agents_sysid/scene_config.py) 从原 SAM3D GLB 的顶点颜色取平均 RGBA；没有逐顶点 MuJoCo 材质映射 | CP1 的有色 OBJ/Blend 不能按原 GLB 查找逻辑自动完整恢复纹理；首版简化外观需注明 |

部分源码 docstring 还沿用旧的阶段编号和旧抓取标准。设计以当前实际分支与判断式为准，不把注释中的“持续抬升成功”误写成正在执行的条件。

## 样例本次盘点

详见 [input-audit.json](input-audit.json)，来源文件没有修改。

- H5：动作关节 `(286,7)`、夹爪 `(286,)`；实测关节/夹爪也有对应数组。
- 两路 MP4：各 284 帧、2560×720 双目并排、容器 FPS=60。控制 `step_start` 跨 20.339 s，不能由容器播放时长推断任务持续时间。
- 16 行 `skip_action`，需进一步确认执行语义；当前只统计，没有过滤。
- 动作和观测夹爪值最大值分别约 0.629 与 0.379，不能各自归一化到样本最大值后宣称相同命令。
- 初始 ext1/ext2 估计采集时刻相差 5 ms；既有 M2 明确未验证精确曝光同步。双机位视频对齐应保留各自时刻与误差。
- Panda/Robotiq XML 和其 59/8 个直接网格引用存在；没有在本轮编译模型、验证 FK 或证明资产对应真机。
- `/Data/agentic_real2sim_xichen6/envs/droid-prep/bin/python` 下未发现 mujoco、coacd、trimesh。其他环境未盘点，不能据此断言整台机器都没有；本轮没有安装任何包。

## 建议复用与新增边界

复用已有机器人资产、RobotProfile、MuJoCo 场景构建/单次动态执行工具和可检查的凸分解工具。CP2 显式新增 CP1 初态适配、控制时间映射、物理参数来源、稳定性诊断及双机位视频报告。原代码默认入口保持不变。

完整原下游目前消费 `manifest.yaml`、`scale.npy`、FoundationPose pose store、相机侧文件和扁平机器人轨迹。CP1-M6 的 JSON 不是它的直接替代品，必须通过新增适配入口或隔离的兼容 bundle 明确桥接。若转为单帧主相机 pose，需做 `T_camera_from_object = T_camera_from_world × T_world_from_object`，米制网格只应用一次尺度。是否采用这个兼容接口，还是添加直接初态的可选入口，留在 CP2-M1 实现设计时确定，不在本轮修改原格式或校验。

本调查支持[CP2 设计草稿](../checkpoint2-design.md)，不支持“接上原入口即可自动成功”或“CP1 已经物理可用”的结论。

## 后续补充：M9的三项诊断参考

2026-12-16新增 [原抓取路径的接触/相对姿态/闭合调查](cp2-m9-original-pipeline-reference.md)，按当前源码区分默认sweep与可选loop、指令与实际响应、真实标定机位渲染与真实视频。此补充为后续M9设计服务，不改变本文首次调查的时间与范围。
