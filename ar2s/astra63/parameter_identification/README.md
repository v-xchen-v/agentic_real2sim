# CP3-M1：真实运动约束下的垫片摩擦试验

当前归属 **CP3-M1**。旧实验中的 CP2-M8 编号、schema 和缓存路径保留；[检查点映射](../../../docs/astra-checkpoints.md)说明新边界。

首版CP3-M1实现一个有边界的**垫片滑动摩擦倍率扫描**：先冻结真实图像观测、拟合/保留时刻和参数范围，再从原初态运行完整动作，比较候选与真实罐子运动。没有实测质量或摩擦；结果最多是固定假设下的条件拟合，不能当作材料真值。原AR2S和CP2-M1～M7合同均保留。

[本条样例](../../../samples/droid_one_rpl/cp2_m8_parameter_identification/README.md)已运行：五组数值检查通过，0.75倍拟合/保留损失降低13.23%/15.92%，但0.5、0.75、2倍在预设容差下近似等价，输出`range_only`。五组均未完成抓起搬运；0.75倍主要减少侧倒。原M5状态与接触精确复现，候选不写回原配置。

```mermaid
flowchart TD
  V[原双机位视频＋M1真实采集时间] --> O[Astra标注罐顶/罐底中心、碗口参考及不确定性]
  O --> F[冻结7个拟合时刻＋9个保留时刻]
  B[原M5状态/接触力＋已有机器人模型] --> D[接触点Jacobian速度、有效摩擦、受力与滑动诊断]
  F --> G[预接触图像几何与真实关节响应检查]
  D --> C[四块垫片共享摩擦倍率：0.5/0.75/1/1.5/2]
  G --> C
  C --> R[每个候选从原初态执行完整20.475秒]
  R --> L[仅用拟合集选取，保留观测验证]
  L --> S[条件拟合/范围/不可辨识/几何或控制阻塞]
  R --> W[real / 原基线 / 独立候选视频]
  S --> W
```

## 输入输出

| 输入 | 用途 |
| --- | --- |
| `cp2_m5_dynamic_replay/replay_run.json` | 冻结原模型/初态/命令/状态/接触日志，逐层校验M1～M4来源 |
| `prepared_episode`原视频和H5 | 用真实采集时刻对照可见运动和关节观测；不按MP4容器FPS推断真机时间 |
| `cp2_m7_static_background_fine_masks` | 仅用真实can轮廓选择局部裁剪；对比页复用其显示背景，不进入拟合损失 |
| `config.json` | 原始16个观测时刻、拟合/保留划分、参数网格、预算、数值门槛和评分方法 |

输出`identification.json`及`identification_report.json`，保存全部候选、实际生效参数、观察误差、接触诊断、选择结果和限制。候选各有完整状态/接触日志、参数override、事件报告和数值检查。`index.html`显示real / 原基线 / 新候选；`observations.html`显示真实原图上的测量点和像素不确定性。

## 真实观测怎样得到？

按预先声明的16个时刻分别匹配两机位最近真实采集帧：0、3、6、6.8、7.2、7.6、7.8、8、8.2、8.6、9、10、12、15、18、20.3秒。每次模型调用看4个时刻的原1280×720图及局部裁剪，共8次调用。模型不看仿真图或候选分数。

罐的两项特征是顶盖和底面几何中心。碗口中心用于静态对齐诊断。所有点均为模型提议，尚未经人工或独立传感器验证。

| 轮廓能否约束中心 | 坐标与可见性 | 像素不确定度 `sigma_px` |
| --- | --- | --- |
| 能 | 原图坐标，`visible` 或 `partly_visible` | 必须为正。评分时下限 4 px，超过 25 px 不使用 |
| 不能 | `xy=null` 且 `visibility=unobservable` | 新请求填 0 作为占位，不计分 |

若旧批次因不可见点填了 `-1` 而中断，先复制原观测目录，再对副本执行 `--finalize-observations`。[R10.2](../../../docs/pipeline-refactoring/changes/R10.2-motion-observation-recovery.md#recovery) 只在归档的请求使用旧 schema、坐标为空且明确不可见时兼容该值。请保留涉及 `-1` 的批次目录中的 `images/`、`images.json`、`request.json` 与 `request_transport.json`。程序会[用该批原图核实请求版本](../../../docs/pipeline-refactoring/changes/R10.2-motion-observation-recovery.md#request-check)。若缺图，请从同次标注恢复原件。原回复保持不变。有坐标的点仍须满足正数要求。全部批次通过后才补写缺失的观测和索引。

时间索引0/3/5/7/9/11/13用于拟合，其余用于保留验证，两机位使用同一划分。先冻结观测才执行扫描。像素误差使用原相机投影，按各点sigma归一化，以δ=2的Huber损失聚合。选择只看可用罐顶/罐底的拟合损失，碗口和预接触几何用于诊断；不使用全画面RGB相似度，不以“抓成功”作为唯一目标。保留时刻来自同一episode，不能作为外部sim2real验证。

稀疏图像还提供“仍在桌面/可见离桌/进入碗投影/不确定”的模型观察。相邻状态只能给出事件区间，不能提供精确接触时刻或证明三维入碗。没有生成精确的真实6D轨迹。

## 滑动怎样计算？

读取M5每5ms的接触点、接触坐标系和保存的力，并按同一qpos/qvel重建该时刻几何。对两个接触体分别在**同一个接触点**计算Jacobian，再用`J·qvel`求世界速度，相减并转换到保存的接触坐标系。这样包含转动导致的表面速度，不能用物体质心速度代替。

仅在有效接触、法向力至少0.1N时统计滑动；切向速度门槛1cm/s。当前原模型使用棱锥摩擦锥：利用率为`sum(abs(f_t[i])/mu[i])/f_n`，不是椭圆锥的二范数。`condim=3`只使用两个切向分量，不辨识未参与约束的扭转/滚动摩擦。0.9利用率门槛、采样间隔及双侧受力/滑动持续时间均记录在配置与报告中。

这些力和滑动是**仿真内诊断**，不是实测指尖力。检测到短暂滑动并不等于已形成稳定抓取后才滑脱。

## 为什么改垫片，改动范围有多大？

实际垫片`priority=1`高于罐子，生效滑动摩擦为pad1=0.7、pad2=0.6。只改罐子的1.0不会改变这些接触。首轮改四块已有垫片geom的滑动摩擦，共享倍率；实际范围pad1为0.35～1.4，pad2为0.3～1.2。

这是**垫片材料**覆盖，会影响该垫片与任何已有对象的接触，不仅是罐子。因此逐候选审计pad与其他角色的接触，并核对实际`data.contact`混合摩擦。没有添加显式contact pair，没有更改碰撞资格、优先级、condim、求解器、质量/惯量、已有机器人模型、控制参数、源动作或初态。

当前编译模型的派生`mesh_polynormal`含相同位置的非有限槽位，比较时仅该数组允许对应NaN相等；其他编译数组仍逐项一致，非摩擦参数变化会拒绝。没有通过重建/移动物体掩盖误差。

## 扫描与结论边界

每次从原M3初态跑完整20.475秒；不从旧基线7.6秒状态开始，不继承其他候选末态。完成5个配置，含倍率1的基线精确复现；新配置仅4个，未命中成功也不继续扩大范围。原0.5ms步长、5ms接触记录和数值门槛沿用M5，数值不合格的候选不能被选中。

按拟合集损失选择后检查保留集。几何/控制门槛失败输出`blocked_by_geometry_or_control`；观测不足或两组误差没有实质改善输出`not_identifiable`；只有通过门槛、拟合集至少改善10%、保留集至少改善5%时才允许`conditional_fit`。多个网格候选在5%损失内时报告`range_only`，这个网格范围不是统计置信区间。即使条件拟合成功，也不声称得到真实材料系数。

罐质量/惯量保留50g基线假设。真实H5中的力矩数组已检查形状与有限值，但来源/补偿和指尖力映射未经标定，不用于拟合。质量、夹紧力、控制响应、几何和摩擦的耦合仍未解决；本版没有联合搜索其他参数。要验证可迁移性，仍需要未参与拟合的episode或实测数据。

## 命令与缓存

```bash
# 本机 Python：/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python
python -m ar2s.astra63.parameter_identification \
  --annotate-output outputs/astra63_droid_checkpoint3/my_real_observations

MUJOCO_GL=egl python -m ar2s.astra63.parameter_identification \
  --observations outputs/astra63_droid_checkpoint3/my_real_observations/observations.json \
  --output outputs/astra63_droid_checkpoint3/my_identification

MUJOCO_GL=egl python -m ar2s.astra63.parameter_identification \
  --publish-from outputs/astra63_droid_checkpoint3/my_identification/identification.json \
  --output samples/droid_one_rpl/my_cp3_m1_sample
```

发布只复制已执行实验并渲染，不再次运行物理。`--validate <identification.json>`校验交付及源合同。已完成的模型调用可用`--finalize-observations <目录>`校验收尾，不重新请求模型。

```bash
MUJOCO_GL=egl python -m ar2s.astra63.parameter_identification \
  --restore-cache samples/droid_one_rpl/cp2_m8_parameter_identification/identification.json
```

**CP3-M1完整缓存恢复会重复5次已冻结物理回放并重渲染**，但不调用模型、不搜索新参数；逐项比较哈希后才补缺失文件，拒绝覆盖已修改文件。配置/观测/关键结果跟踪，NPZ、重复逐帧数据、图片、视频和HTML按manifest恢复。

## 后续工作配置

扫描和发布会分别在结果目录写出 `working_friction.json`。发布时会增加展示资产并更新 `identification.json`，请将整个发布目录传给 M9 的 `--m8`，无需手工复制工作摩擦文件。M9 复用所选候选的零位移轨迹和接触记录，日常启动无需先执行整包校验。[`--validate` 和使用示例](../../../docs/pipeline-refactoring/03-workflow.md#r4)

文件记录拟合集选中的候选、倍率、原始辨识结论，以及同一候选的 override、states、contacts、catalogue 和 score。当前规则允许 `range_only` 或 `conditional_fit` 作为暂定工作值。其他结论会写出 `unavailable` 并保留报告，搜索会在冻结前停止。

本例以[working_friction.json](../../../samples/droid_one_rpl/cp2_m8_parameter_identification/working_friction.json)将0.75倍交给CP3-M2，原1倍为历史基线，0.5/2倍为未平移敏感性对照。CP3-M1实验合同、原配置与`range_only`结论保留。

CP3-M2已重设计为[grasp_alignment闭环](../../../notes/2026-12-16-astra63-droid-checkpoint3/checkpoint3-m2-grasp-alignment-plan.md)：每候选诊断、Astra loop/数值sweep、公共执行与评估、预算调度、一次保留验证和场景/回放交付。原`grasp_diagnostics`只是旧规划名，无已实现消费者需要兼容。平移后的候选必须从新初态重新运行物理；CP3-M2 已完成 9 次新回放，用户复查后正式选 c008；c008 无单独保留验证。
