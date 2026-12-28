# DROID 单条案例 · 罐子入碗

同一份录制有两个有用的结果。原动作回放时，罐子侧倒，最大离地约 1.52 mm。固定工作倍率 0.75、场景平移 [−7, −7, +3] mm 后，历史 c008 持续夹持约 8.72 秒，释放并稳定入碗。**日常回归要同时保护原始失败和校正后的成功。** 其他录制、其他搜索和后来的在线实验可以产生不同的候选。

## 先跑一次

从仓库根目录用 [CP2 Python 环境](../../../scripts/astra_sample.md)运行。快速模式需要能导入 CP2 依赖，包括 NumPy、OpenCV、h5py、MuJoCo、SciPy 和 trimesh。无需模型服务、Blender 或本机大型缓存。

```bash
python scripts/astra_case.py
```

终端打印本次目录 `outputs/droid-case-…/`。直接用浏览器打开 **`index.html`**，先看原动作诊断、R14 轮廓和 M9 候选对照，再点开相应阶段的「输入与输出」。页面用相对链接读取仓库内的样例与实验文件，请保留目录结构。适合机器检查的 `result.json` 含检查版本、来源、预期、实际值、错误和证据路径。成功退出 0，差异或缺件退出非零。每次新建目录，不改样例或上次报告。

| 何时运行 | 命令 | 实际覆盖 |
|---|---|---|
| 平时修改代码 | `python scripts/astra_case.py` | 21 个阶段。复算可离线执行的逻辑，检查已保存的交接和证据 |
| 修改物理、渲染或编排 | `python scripts/astra_case.py --rebuild` | 额外从 CP1 场景包重建 CP2 九步，再独立复演 c008，共 22 项。[CP1 资产](../../../docs/pipeline-refactoring/03-workflow.md#r5)随 Git 提供。另需原 c008 依赖的 CP2/CP3 缓存、EGL、FFmpeg 和 ffprobe |
| 已有上次完整回归目录 | `python scripts/astra_case.py --inspect outputs/droid-case-XXXXXXXX` | 用当前检查代码复核原目录的 CP2 和 fixed。保留原目录，另写报告。适用于上述回归布局 |
| 只在测试中检查 | `python -m unittest discover -s tests -p 'test_astra_case.py'` | 运行快速案例及反例，使用临时目录。已纳入 `test_astra*.py` 测试发现 |

三种模式都不请求在线模型。重建会运行两次真实的 MuJoCo 动力学回放。本机一轮约 8 分钟、455 MB。快速模式通常只需几秒。耗时受硬件和环境影响。

## 每个阶段交给谁看？

[阶段定义](../../../scripts/astra_case.py)给出输入、主输出、查看材料和人要回答的问题。[检查函数](../../../scripts/astra_case_checks.py)用现有业务代码复算并核对[基线](expected.json)。表里省略的目录前缀可在审阅页逐项展开。

| 阶段 | 主要输入 → 输出 | 自动检查与人工复核材料 |
|---|---|---|
| CP1 · M1 观测 | prepared 视频、H5、时间戳 → `manifest.json` | 重选 8 组时刻并匹配两路相机，检查 16 张预览和拼图 |
| M2 理解 | 观测和保存的解释 → `scene_spec.json` | 重建规格，检查目标时刻、罐和碗的身份 |
| M3 估尺 | 8 份回复 → `measurements.json` | 重新聚合。罐高 104 mm，碗外径 198 mm，碗高未知 |
| M4 建模 | 尺寸与建模方案 → `scene_candidate.json` | 核对闭合罐和开口碗，检查碗高假设 |
| M5 修形 | 候选与两视角指标 → `refinement_report.json` | 重算接受条件，逐机位比较修改前后 IoU |
| M6 导出 | 已选几何与外观 → `scene_package.json` | 逐一校验 32 份资产的大小和 SHA-256，复核几何、单位、相机与导出记录。保留真实几何未签收状态 |
| CP2 · M1 控制 | 场景、轨迹 → `replay_inputs.json` | 从 H5 重建全部 270 条控制指令，核对跳过的 16 行 |
| M2 碰撞 | 回放输入 → `physics_assets.json` | 1,042 个接触探针，重建时可查看碰撞页 |
| M3 装配 | 物理资产与机器人 → `sim_scene.json` | 29 维位置、8 个执行器、2 个机位。重建时查看初姿 |
| M4 预检 | 装配场景 → `preflight.json` | 重算回放许可，查看数值检查和投影 |
| R14 对齐 | 实测姿态投影、实拍标注 → 对齐指标 | 复算 16 组整体和夹爪分数。重建时逐帧比较 `robot_alignment.json` 和检查页 |
| M5 回放 | 原始状态与指令 → `replay_run.json` | 40,950 步、40,951 个状态。重建时比较状态和接触文件 |
| M6 诊断 | 回放与实拍时钟 → `replay_review.json` | 重算 616 帧的时轴，确认侧倒未入碗，查看末帧和事件 |
| M6 着色 | 回放与 CP1 外观 → `textured_review.json` | 核对物理不变量，重建时看着色前后 |
| M7 粗背景 | 彩色前景与已有标注 → `background_package.json` | 检查双机位和物理不变量，查看夹爪附近残影 |
| 精细标注 | **历史粗背景**与 16 份回复 → `annotations.json` | 重建送标图，复验原始修正、几何和排除区面积。看 `masks.jpg` 第 200 帧 |
| 精细背景 | 原粗包与精细标注 → 精细 `background_package.json` | 检查视觉质量仍待验收，查看填充边缘 |
| CP3 · 运动观测 | 原精细包与时间表 → `observations.json` | 复原 8 批 32 条观测。看 `motion.jpg` 中罐底被遮挡时是否留空 |
| M8 扫描 | 历史五档物理结果 → `identification.json` | 重算拟合选择，对照拟合与保留集损失，结论为 `range_only` |
| M8 交接 | 辨识报告 → `working_friction.json` | 核对所选倍率、报告来源和未辨识真实摩擦的声明 |
| M9 选择 | 工作倍率与 10 个候选 → `selected_alignment.json` | 用当前策略重选并对照评价明细。查看夹持和任务结果，c008 没有独立保留验证 |
| 固定复演 | 历史场景与 c008 → `fixed/alignment_report.json` | 仅物理回归。核对状态、任务、双路可解码视频和页面链接 |

**重建的边界**　CP2 从已有 CP1 导出开始，停在粗背景。精细标注绑定历史粗包，后续的观测、五档扫描和十个候选保留原来源。固定 c008 单独读取原输入。没有重做 CP1 建模、在线提案、五档物理扫描或端到端搜索。重新搜索请选择[正式入口和相应预算](../../../docs/pipeline-refactoring/03-workflow.md#r13)。

## 以后改代码时怎么用？

1. 先运行快速案例，确定第一个出现差异的阶段。看该行的输入、预期、实际输出和错误。若改过物理或渲染，再运行物理回归。
2. 视觉质量单独判断。记录运行目录、阶段、机位、帧号、观察和判断即可。机器报告始终保留 `human_review=not_assessed`。未改行为时，回归应通过。
3. 若有意改变行为，保留旧报告，说明为什么该指标应变化，核对新图或视频，再单独审阅 [expected.json](expected.json) 的差异。程序没有自动覆盖基线的选项。不要为了让测试通过而把其他运行的候选或工作倍率写进来。

**R14 输入说明**　[projections.png](projections.png) 为 R14 基线 `39e380d` 的无损掩膜。按 [measure](../../../ar2s/astra63/robot_alignment.py) 传入 `write_frame` 的两张布尔投影掩膜编码，每个像素取 `127 × robot + 128 × gripper`。从上到下是第 0、40、80、120、160、200、240、283 帧，左列 ext1，右列 ext2，每格 640 × 360。重建时同一视图的像素数和指标按绝对误差 0.00001 核对，用于识别程序变化。该容差不代表真实标定精度。物理文件逐字节复现针对原环境，换版本时先排查依赖差异。
