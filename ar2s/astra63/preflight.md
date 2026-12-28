# CP2-M4：首次任务回放前的检查

M4 已实现并在这条 DROID 样例上运行，入口是 [preflight.py](preflight.py)，输出在 [sample](../../samples/droid_one_rpl/cp2_m4_preflight/README.md)。结果为 `passed_for_assumption_labeled_baseline`：允许在既有假设下做第一次 M5 回放；不是几何验收、真实控制器验证或抓取成功结论。原 AR2S 入口与默认行为不变，模型调用为 0。

新建 CP2 实验会在 M4 与 M5 之间执行[机器人投影对齐检查点](../../docs/pipeline-refactoring/changes/R14-robot-alignment.md)。保留本页的四帧图示，额外按实拍标注帧重投影和计分。

## 输入、处理和输出

```mermaid
flowchart TD
  M3[M3 SimScene：XML / 机器人 / 初态 / 控制映射] --> C[检查文件来源、初始接触与 M2 参数继承]
  M1[M1：原始 H5 / 动作时间轴 / 视频映射] --> F[286 行 FK 约定核对与控制时钟检查]
  M3 --> F
  M3 --> S[完整场景静置 2 秒]
  M3 --> R[独立机器人夹具：7 个关节小幅响应 / 夹爪开合]
  M3 --> P[罐子与三类接触参数的低速探针]
  M1 --> V[两机位四个时刻：实拍与观测关节状态投影]
  M3 --> V
  C --> G[Preflight：各检查数值、判定、未知项与资产哈希]
  F --> G
  S --> G
  R --> G
  P --> G
  V --> G
  G --> M5[M5 读取报告；重置到原 M3 初态后首次回放]
```

输入入口是 M3 `sim_scene.json`，递归核对 M2、M1、CP1 和 prepared 数据的哈希。不会只凭路径存在就跳过来源检查。配置 [preflight_config.json](preflight_config.json) 在正式检查前固定工程阈值；这些阈值是运行筛查标准，不是测得的真实误差容限。

| 检查 | 具体做什么 | 结果的边界 |
| --- | --- | --- |
| 初态 | 关节范围、完整初态、执行器映射、闭环约束；检查罐/碗与支撑接触，无意外机器人初始接触 | `mj_forward` 接触，不是动态任务 |
| M2 继承 | 核对 771 个物体/支撑碰撞 geom、实际网格顶点/面、质量/惯量/变换、接触参数和全局求解设置 | 继承 M2 已通过的有限碗腔/落入检查，不谎称重新运行全部探针 |
| FK | 用所有 286 行**观测关节**计算腕部 attachment，与 H5 Cartesian observation 比较 | 同源软件约定检查，不是独立真实位姿测量 |
| 时间 | 对 270 条命令检查 0.5 ms 物理步上的因果下发、skip 等待、控制映射；不推进场景 | 不运行完整任务，不重复 joint7 偏移/平滑 |
| 静置 | 完整 M3 场景、冻结初始目标、运行 2 秒；统计对象平移/旋转/速度、机器人保持误差 | 末态丢弃，不能替代 M5 初态 |
| 控制 | 机器人独立夹具，移除物体和台面；各关节 +0.04 rad 后返回，分别重置；夹爪到 0.6 再打开 | 保留机构、自碰撞、执行器参数；只是初始姿态附近的局部响应 |
| 新接触对 | 保留罐碰撞片/惯量，关闭重力，以 0.05 m/s 接近三类静态接触面 | 普通机械臂用相同参数的平墙代理；两种垫片保留实际盒尺寸但转为轴对齐。不是完整夹持试验 |
| 投影材料 | 两机位 × frame 0/94/188/283，实拍左眼、机器人运动学渲染、半透明叠加 | `passed` 仅指成功生成材料；没有宣称实拍对齐通过，没有伪造运动物体轨迹 |

## 为什么 FK 相差 90°？

H5 `observation/robot_state/cartesian_position` 的位置对应腕部连接点 `robot_attachment`，不是 `robot_tcp`。TCP 在 attachment 的局部 z 方向还相隔 0.167 m：安装偏移 0.007 m 加 TCP 偏移 0.160 m。

姿态的预期关系是 `R_attachment = R_recorded @ Rz(+π/2)`。已有模型 attachment 绕 z 旋转 +135°，M1 对第七关节减 45°，合起来是固定 +90°。M4 按此明确变换核对全部观测行，没有拟合新的场景偏移。不能拿这两个不同参考点/坐标轴的直接差值判断标定错了。

查阅的 DROID 源码以 `forward_kinematics(robot_state.joint_positions)` 生成 Cartesian observation，四元数转 Euler xyz radians。固定 commit、源码摘录和限制在 [preflight_semantics.json](preflight_semantics.json)。因此位置约 3.18×10⁻⁸ m、姿态约 1.18×10⁻⁶ rad 的最大残差，只能证明软件约定一致。它**不能验证相机外参、真实基座安装、机器人实际几何**。该 episode 的历史 commit 未记录，当前固定源码只提供语义证据。

## 哪些还不确定？

- CP1 几何仍为 `not_accepted`；质量/摩擦没有实测值。零初速也是明确假设，H5 初始观测关节速度另存于 FK 报告。
- 固定采集源码支持 Robotiq 2F 家族，不能独立确认本 episode 的精确型号。开合方向检查只确认仿真接口内部一致。
- 真实采集控制器与 MuJoCo 已有位置伺服并未做参数辨识；局部控制通过不等于复现了真机控制响应。
- 双机位材料可供查看，但没有独立人工标注的像素误差或验收。实拍遮挡不在纯机器人投影中模拟；部分轮廓会覆盖真实遮挡物。
- 画面使用最后已读取的状态；首帧尚无已读状态时使用初始最近状态近似。ext1 首帧偏差 +66.5 ms，ext2 +61.5 ms；每张图分别记录时间偏差。
- 接触/闭环误差默认每 5 ms 采样，可能漏掉采样间峰值；警告、非有限值与速度数值保护每物理步检查。有限低速接触不保证全任务接触稳定或摩擦准确。

## 结果与判定

`preflight.json` 是下游入口；`execution_checks_passed` 和 `handoff.M5_allowed_under_recorded_assumptions` 只有全部必需检查明确为 `true` 时才为真。任一检查未通过，保存 `blocked` 报告，CLI 返回 2；输入合同损坏或执行异常会报错，不生成可交付包。独立图像精度、硬件型号、真实控制器等未知项放在 `fidelity`，不能被数值检查抹掉。

| 文件 | 用途 | Git 策略 |
| --- | --- | --- |
| `preflight.json` | 判定、源引用、M5 handoff、完整资产哈希 | 跟踪 |
| `config.json`、`semantics.json`、`run.json` | 阈值、固定源码证据、运行版本与代码哈希 | 跟踪 |
| `initial / physics_inheritance / fk / timing / standstill / controls / mixed_contacts / projection_evidence.json` | 八组结果、原始数值和边界说明 | 跟踪 |
| `traces/*.npz` | 各独立试验 time/qpos/qvel/ctrl、接触和约束采样 | 可重算，忽略 |
| `alignment/*.png`、`index.html` | 实拍/机器人/叠加图与控制曲线页面 | 可重算，忽略 |

M5 用 `load_preflight` 复查结果哈希与来源，确认允许带假设的基线，然后读取 handoff 指向的**原始 M3 场景**。必须重置 `cp2_initial`、`time=0`，使用原 schedule。M4 不导出新的物体初态，也不更新源资产；控制查询建议用整数步号乘 dt，避免浮点累加的 `data.time` 在时间边界略小于事件时刻。

## 运行和恢复

使用 CP2 仿真环境与 [渲染依赖](requirements-cp2-render.txt)，本机 Python 为 `/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python`。先恢复上游 M2/M3 缓存。

```bash
MUJOCO_GL=egl python -m ar2s.astra63.preflight \
  --output outputs/astra63_droid_checkpoint2/cp2_m4_reproduce

MUJOCO_GL=egl python -m ar2s.astra63.preflight \
  --restore-cache samples/droid_one_rpl/cp2_m4_preflight/preflight.json

MUJOCO_GL=egl python -m unittest discover -s tests -p test_astra_preflight.py -v
```

`--scene`、`--config` 可显式传入其他合同/阈值；输出必须是新目录且不能位于上游包内。本版接触 fixture 针对本例 `beverage_can` 与已提供 Panda/Robotiq 模型，不是任意机器人/物体的通用验证器。恢复会先完整重算并比较记录哈希，只补齐相同的缺失缓存，不覆盖已改变的文件。不同代码或渲染环境造成不一致时停止，应新建运行目录。
