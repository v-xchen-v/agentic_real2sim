# CP2-M4 sample：回放前数值检查与投影材料

本例已完成 CP2-M4，结果为 **`passed_for_assumption_labeled_baseline`**：可以按已记录假设进入 M5 首次动态回放。正式任务尚未回放，未进行抓取优化。真实图像精度、精确硬件型号、真实控制器响应与物理先验仍未独立验证；CP1 `not_accepted` 原样继承。

入口：[preflight.json](preflight.json)。查看：[index.html](index.html)，含检查状态、各关节响应曲线、双机位四个时刻的实拍/机器人/叠加图。投影采用**观测关节状态的运动学渲染**，不是任务动力学结果，也没有伪造运动物体位姿。页面成功生成不代表图像对齐验收通过。

| 检查 | 结果 |
| --- | --- |
| 初始接触/约束 | 64 个物体—支撑接触，无意外机器人初始接触；关节范围与闭环约束通过 |
| M2 继承 | 771 个物体/支撑碰撞 geom、实际网格与物理/数值参数一致，继承其有限碗腔检查 |
| FK 软件约定 | 全部 286 行；最大位置残差 3.18×10⁻⁸ m、姿态残差 1.18×10⁻⁶ rad |
| 命令时间 | 270 条命令、16 个 skip 行，0.5 ms 网格因果下发；时间审计不执行任务 |
| 2 秒静置 | 无警告；罐最大平移约 0.0000175 mm，碗约 0.0132 mm；机械臂保持误差约 0.00664 rad |
| 七关节局部控制 | 分别 +0.04 rad 后返回，最大目标误差约 0.00667 rad |
| 夹爪开合 | 垫片中心距离约 93.400 → 43.092 → 93.349 mm，不是测得的夹口净宽 |
| 三类低速接触 | 均通过；最大采样穿入约 0.198 mm，不代表摩擦/抓取准确 |
| 投影材料 | ext1/ext2 × frame 0/94/188/283，共 8 组 |
| 测试 / 模型调用 | 97 个 Astra 相关测试通过 / 0 次模型调用 |

H5 的 Cartesian observation 对应腕部 attachment，TCP 另沿局部 z 偏移 0.167 m；姿态需应用固定 Rz(+90°)。记录的 Cartesian 本身由 measured joints 的 FK 得到，因此残差很小只是软件约定一致。源码证据与历史版本限制保存在 [semantics.json](semantics.json)。不能把它解读成真机与仿真已经精确对齐。

## 文件和下游用法

- [config.json](config.json)：正式检查前固定的工程阈值、时长和采样设置。
- [initial.json](initial.json)、[physics_inheritance.json](physics_inheritance.json)：初态接触和 M2 继承检查。
- [fk.json](fk.json)、[timing.json](timing.json)：逐观测行残差、腕部/TCP 约定及逐指令时钟检查。
- [standstill.json](standstill.json)、[controls.json](controls.json)、[mixed_contacts.json](mixed_contacts.json)：各独立试验数值和通过条件。
- [projection_evidence.json](projection_evidence.json)：每张投影图的真实帧、观测状态行、时间偏差与未知项。
- [run.json](run.json)：实现哈希和运行环境。所有报告、图片与 NPZ 哈希都列在 `preflight.json`。

M5 先用 `load_preflight` 复查哈希与状态，再按 handoff 读取原始 M3 场景，**重置原 `cp2_initial`、时间归零**。不使用任何静置/接触探针末态；对象后续必须由动力学演化。控制查询使用整数物理步号乘 0.5 ms，不重复 joint7 偏移或重新平滑。真实控制器与现有 MuJoCo 位置伺服并未辨识等价，报告必须保留该限制。

阈值是工程筛查值，不能包装成物理真实度标准。接触/闭环峰值默认每 5 ms 采样，可能漏掉采样间峰值；警告、非有限值与速度数值保护每 0.5 ms 检查。原生 MuJoCo 相机的软件投影核对继承 M3，实拍外参准确度仍未知。

## Git 和恢复

JSON、README、Git 规则及顶层 `SHA256SUMS` 拟跟踪。`traces/`、`alignment/` 与 `index.html` 本地完整保留，Git 忽略；包括 12 个独立试验 NPZ、24 张 PNG 和页面。顶层校验表只覆盖跟踪文件，manifest 另记录全部运行资产。

先恢复上游 M2/M3 缓存。使用 CP2 环境与 EGL，在仓库根目录运行：

```bash
MUJOCO_GL=egl python -m ar2s.astra63.preflight \
  --restore-cache samples/droid_one_rpl/cp2_m4_preflight/preflight.json

MUJOCO_GL=egl python -m ar2s.astra63.preflight \
  --output outputs/astra63_droid_checkpoint2/cp2_m4_reproduce
```

恢复只补齐与已记录哈希一致的缺失缓存，不覆盖改变的文件。不同代码/渲染环境造成不一致时停止，应新建运行目录。实际 Python 是 `/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python`，依赖见 [requirements-cp2-render.txt](../../../ar2s/astra63/requirements-cp2-render.txt)。

详细流程、输入输出与判定边界见 [模块说明](../../../ar2s/astra63/preflight.md)。
