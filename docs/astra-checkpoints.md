# Astra 检查点

[Real2Sim 输入指南](astra-real2sim-inputs.md)　从手里的录制或场景包选择起点，按阶段检查数据和外部依赖。

[逐阶段输入、输出与审阅材料](../samples/droid_one_rpl/regression/README.md)　用固定样例复算关键决策，比较原始侧倒与校正后入碗两种结果。

**2026-12-28 更新**　新增独立可停的 `robot_alignment` 检查点，位于 CP2-M4 预检与 M5 动力学回放之间。保留 CP1、CP2、CP3 的交付编号和旧实验。[查看实测对照图与分数](pipeline-refactoring/changes/R14-robot-alignment.md) · [只跑到这里](pipeline-refactoring/03-workflow.md#robot-alignment)

2026-12-16 按用户确认调整：**静态背景仍属 CP2；其后的物理参数辨识与抓取对齐归入 CP3。** 检查点表示交付边界，不改变已经执行的实验或结果。

| 检查点 | 要回答的问题 | 模块范围 | 交付与验收 |
| --- | --- | --- | --- |
| CP1：初始场景重建 | 视频是否还原成合理的三维布局？ | CP1-M1～M6：观测、理解、估尺、建模、修正、导出 | 米制网格、颜色、位姿、相机和双视角静态对照；假设与未知项可检查 |
| **Robot-to-Camera Alignment** | 实测关节姿态投影到相机后，与实拍轮廓差多少？ | CP2-M4 后的 `robot_alignment` | 双机位同帧对照、整体与夹爪 IoU、边界和中心距离。只诊断，未独立验收精度。 |
| CP2：完整场景与首次动态回放 | 接入已有机器人，执行原动作会发生什么？ | CP2-M1～M7：输入约定、物理资产、装配、预检查、回放、诊断、静态背景合成 | 原配置的完整状态/接触日志与带背景 real / sim 视频；成功或失败均是有效基线，背景质量另行验收 |
| CP3：反馈驱动的物理与抓取校正 | 为什么失败，怎样通过有依据的调整改善？ | CP3-M1 参数辨识；CP3-M2 历史驱动抓取对齐 | 参数范围、全部候选及失败、独立回放与基线对照；检查真实对齐、稳定抓起、搬运、释放及入碗，不保证总能改善 |

```mermaid
flowchart LR
  C1[CP1 初始场景] --> M4[CP2 装配与预检] --> RA[机器人与相机对齐]
  RA -->|证据齐全| C2[CP2 原命令回放]
  RA -->|证据缺失或错配| X[停止并查来源]
  C2 --> B[CP2-M7 静态背景合成]
  C2 --> P[CP3-M1 物理参数辨识]
  B -.显示资产.-> R[CP3 候选对照]
  P --> A[CP3-M2 历史驱动的场景对齐]
  A --> R
  R --> E[接触 / 姿态 / 闭合 / 完整任务证据]
  E --> A
```

CP2 保留固定基线。CP3 的参数或场景调整只作用于独立候选；每个新物理配置从自己的初态重跑。背景是显示资产，其完成不代表摩擦可辨识，也不参与主要运动拟合损失。

## 新旧编号与实际入口

| 当前编号 | 历史编号 | 代码入口（保持稳定） | 当前样例入口 |
| --- | --- | --- | --- |
| `robot_alignment` | 旧 M4 只有投影图 | [`ar2s.astra63.robot_alignment`](../ar2s/astra63/robot_alignment.py) | [运行与复核](pipeline-refactoring/changes/R14-robot-alignment.md) |
| CP2-M7 | CP2-M7 | `ar2s.astra63.static_background` | [静态背景](../samples/droid_one_rpl/cp2_m7_static_background_fine_masks/README.md) |
| CP3-M1 | CP2-M8 | `ar2s.astra63.parameter_identification` | [参数辨识](../samples/droid_one_rpl/cp3_m1_parameter_identification/README.md) |
| CP3-M2 | CP2-M9 | `ar2s.astra63.grasp_alignment`；结果选择/发布为 `grasp_alignment_review` | [抓取对齐](../samples/droid_one_rpl/cp3_m2_grasp_alignment/README.md) |

`cp3_m1_*` / `cp3_m2_*` 当前是文档导航目录。已执行实验仍位于 `cp2_m8_*` / `cp2_m9_*`，其中的 schema、来源路径、哈希、模型回答、候选 ID 与 `selection_v1` 均保留，旧编号用于解释实验发生时的记录。没有复制实验包，也没有将 c009 的验证改称 c008 的验证。

未来新实验显式使用 `--output outputs/astra63_droid_checkpoint3/<run_id>`。既有 Python 模块名不含检查点编号，继续复用；`grasp_alignment` 不传 `--output` 时仍指向历史样例，不能把它当成自动创建 CP3 新实验。内部 schema 中的旧编号属于兼容标识。

## 当前样例状态

- [机器人与相机对齐](pipeline-refactoring/changes/R14-robot-alignment.md)已对同一条录制补算 16 组视图。整体 IoU 均值 0.736，夹爪 IoU 均值 0.603。仅用于诊断。
- CP2：完成首次回放，罐侧倒/未入碗；静态背景已生成，视觉质量仍有待验收项。
- CP3-M1：五组摩擦均未稳定抓起，结论 `range_only`；0.75 倍是暂定工作参数，不是实测真值。
- CP3-M2：9 次新回放，用户复查后按 V2 完整任务门槛选 c008，整体平移 `[−7, −7, +3] mm`，稳定夹持约 8.72 秒后释放入碗；没有单独的 c008 保留验证。

释放与入碗目前是 CP3-M2 的完整动作验收项。未来若独立实现专项优化，再定义 CP3-M3；本次没有新增该模块。

[CP2 设计](../notes/2026-12-15-astra63-droid-checkpoint2/checkpoint2-design.md) · [CP3 设计](../notes/2026-12-16-astra63-droid-checkpoint3/checkpoint3-design.md) · [对外图文介绍](astra-real2sim-demo/README.md)

<a id="phase-0"></a>
## Phase 0：现状、运行链与决策证据

2026-12-18 只读核查，主仓库基准 `079bc54`。本节只整理已有事实，不修改算法、冻结实验或引入调度框架。本次没有重跑仿真或调用模型；重新计算了下述两份状态文件的 SHA-256，并检查代码、配置和记录。

证据标签：**[码]** 当前代码能证明的行为；**[录]** 已保存运行数据；**[文]** 仓库叙述性记录，未必有完整原始执行日志；**[话]** 本次仍可见的历史用户消息；**[待]** 未证实或缺失。模型回答属于运行记录，但回答里的尺寸、因果判断不因此成为真值。历史助手回答和完整终端交互不可见，不补写其内容。下文链接均为仓库相对路径；`outputs/` 和部分 sample 缓存仅存在本地，不能假定新 checkout 已有。

### 最初目标与现在的能力边界

最初要选一条公开 DROID episode，增加可选的 Astra + Blender 路径，以便将来和原 AR2S 方法使用同一输入比较，先交付 CP1 初始场景，再逐步延伸到机器人回放、背景及反馈校正。[话][文：原始 intent][E1] 当前样例确实已走到 CP3 c008 的仿真抓取入碗；这不等于完成原方法对照、CP1 独立几何验收、训练策略或真机迁移验证。[录：选择][E8]、[候选结果][R4]、[验证状态][E26]

| 当前可以完成 | 实际输入 → 输出 | 仍依赖什么 / 证据 |
| --- | --- | --- |
| 固定 episode 的 CP1 | prepared 视频、标定、时间与轨迹 → 观测、场景理解、尺寸估计、参数化网格、双视角修正及场景包 | 模型估计和部分碗几何假设；独立验收仍待完成。[文][E2]、[录][E3] |
| CP2 原动作回放及背景合成 | 已有 CP1 包 + 已提供 Panda/Robotiq 模型 + 真机命令 → MuJoCo 状态、接触日志、双机位 real/sim | 机器人不是从视频重建；质量等未实测。脚本终点是粗背景，精细背景是另外保存的候选。[码][E4]、[录][E5] |
| CP3 条件参数扫描及历史反馈搜索 | 冻结场景/动作 + 模型图像观测 → 摩擦候选、场景平移候选、诊断和选择 | 固定一个 episode、对象 ID、支撑和历史输入；不是任意视频通用入口。[码][E6]、[录][E7][E8] |
| 固定 c008 重放与展示 | 已选偏移 + 历史依赖包 → 一次新物理回放、状态比对、视频和 HTML | 不新增模型调用，不重新搜索；先恢复被忽略的大文件。[码][E22]、[录][R1][R2] |

### 成功运行：固定 c008 的独立重放

选取 `outputs/astra_workflow/verify_c008_01/`。`run.json` 记录 2026-12-16 09:49:20～09:51:54 UTC、`status=complete`，根目录为本仓库。[录][R1] 下列是记录中的**步骤命令**，已将本机解释器和绝对输出路径换成可读的相对表示；顶层启动命令及完整 shell 环境没有在该记录中保存，不能由它反推出。

```bash
# 工作目录：仓库根。历史命令，仅用于追溯；当前已无 workflow.recorded。
MUJOCO_GL=egl python -m ar2s.astra63.workflow.recorded alignment \
  --output outputs/astra_workflow/verify_c008_01/artifacts/cp3-m2

# 当前对应入口，必须使用新目录；本次 Phase 0 未执行。
python scripts/astra_sample.py c008 outputs/my_c008
```

记录环境为 Python 3.10.18、MuJoCo 3.5.0、NumPy 1.26.4、SciPy 1.15.3、trimesh 4.12.2，其他版本见 [R1]。当时 HEAD 为 `b0a1673`，但运行清单另保存了七个 `workflow/*.py` 哈希；当前文件已撤下，在本地可见 Git 历史中也未找到该入口的提交。**只有哈希，没有这些文件的源码快照，checkout 当时 HEAD 不足以恢复整个执行器。** 当前简化入口的验证范围只到命令连接、输出隔离、加载和页面；旧物理运行不能冒充当前 CLI 的端到端实测。[码][E4][文][E9][待：旧执行器完整来源]

| 追踪位置 | 输入、执行及产物 | 依据 |
| --- | --- | --- |
| 来源及准备 | 公开 DROID 的两外部机位 SVO、metadata/H5，加另行匹配的 PointWorld ZED 配置及优化外参。原 AR2S + ZED 导出视频/K；新增准备脚本匹配时间、适配外参字段，形成 `prepared_episode`。未确认属于 DROID-500 | [文][E10]；原件及哈希见其 source manifest 链接 |
| 场景与命令 | CP1 `scene_package.json` → CP2 `replay_inputs.json`（prepared、机器人 manifest、命令 payload）→ `physics_assets.json` → `sim_scene.json` → `preflight.json` → `replay_run.json`。真实动作驱动仿真，不逐帧指定物体轨迹 | [录][E3][E5][E24]；[码][E6] 中 `Experiment` 及 [sources()][E23] 引用 |
| 工作参数 | `cp2_m8_parameter_identification/working_friction.json` → `mu_0p75` 的 override、states、contacts、catalogue、score；`identification.json` 再指回原 CP2 M5。质量、几何、控制与相机沿用冻结输入 | [录][E25]；[码][E6] 逐文件校验来源 |
| 选定偏移 | `cp2_m9_grasp_alignment/selected_alignment.json` 指定 c008，世界平移 `[−7,−7,+3] mm`。平移罐、碗和有限支撑；机器人基座、控制命令、相机、几何及质量不随之修改 | [录][E8]；[码：executor][E11] |
| 物理执行 | 零偏移 c000 复用 0.75 倍摩擦的旧状态；c008 从 t=0 执行一次新物理回放。`physics_rollouts=1`、`new_model_calls=0`，不是十候选重新搜索 | [录][R2]；当前对应执行逻辑见 [E22][E11] |
| 产物与验收 | `artifacts/cp3-m2/` 下的 `alignment_report.json`、`search_memory.json`、`validation.json`、`candidates/c008/cache/{states,contacts}.npz`、`videos/{ext1,ext2}.mp4` 和 `index.html`。报告 `task_accepted=true` 且 `states_byte_identical=true` | [录][R2]；本次核查两路视频和页面存在，未重新作视觉验收 |

新旧 c008 状态文件 SHA-256 本次重算均为 `d083515426e3b266df216433a5ce729239a381736e554c158585bcd7f530ba4e`。原状态位于 `samples/droid_one_rpl/cp2_m9_grasp_alignment/candidates/c008/cache/states.npz`，新状态位于上述输出。它证明这两份状态字节一致，不证明跨环境必然一致或场景真实。记录显示稳定夹持 8.72 秒、该区间 TCP 内质心最大漂移约 1.225 mm，随后释放、静止并受假设碗几何支撑。[录][R4]

验收程序要求数值及实拍对齐合格、稳定抓起搬运、释放后入碗并静止，再比较 fit loss。阈值包括离支撑 5 mm、双侧力 0.1 N、保持 0.2 s、TCP 内质心漂移上限 20 mm、末态窗口 0.5 s；这些是软件任务定义，未标定成真实成功概率。[码][E12] 本次重放 `validation.status=not_performed`；历史 c008 也是 `not_evaluated`，不能把状态重现当成新增独立验证。[录][R7][E26]

### 人工介入路径：为什么原来选 c009，后来选 c008？

两者共用几何、摩擦 0.75、机器人命令和相机。**候选轨迹第一次分歧**是 `calls/008/proposal.json`：运行时 Astra 看过此前候选指标及图像，建议从 c008 再沿世界 X 正向移动 0.25 mm，以检验 fit 改善趋势；程序校验提案并独立回放 c009。[录][R3]

| 项目 | c008 | c009 |
| --- | --- | --- |
| 累计世界平移 mm | `[−7,−7,+3]` | `[−6.75,−7,+3]` |
| fit loss，越低越好 | 2.047807 | 2.036172 |
| 当前任务判断 | 稳定夹持且最终入碗 | `lift_and_hold=false`、整体 `placement_success=false`；末态在碗内并不够 |
| 选择历史 | V2 用户复查后选定 | V1 按 fit 选定，预算耗尽后锁定 |

依据：[录：完整候选记忆][R4]、[录：V1 选择][R5]。**验收路径第一次分歧**发生在用户复查入碗视频后：用户指出 c009 碰撞/不对齐、更偏好 c008；开发阶段把选择规则改成“完整任务门槛优先，再比 fit”。程序按 V2 重排已有结果，新增模型调用、物理回放、holdout 评估均为 0。[话][录：selection_revision][R6][码][E12]

旧 fit 图像结束于约 15 s，释放/入碗发生在 17 s 后，原拟合目标未覆盖用户关注的完整阶段。记录明确区分“用户观察到碰撞”和“程序判定稳定夹持失败”：后者不能单独证明某次碰撞是失败原因。不应把 c009 简写成“完全没入碗”，也不能宣称 V2 当时就指导了运行时搜索。原 V1 源码、选择和验证保存在 `selection_v1/`；c008 是事后选择，没有借用 c009 的验证分数。[录][R5][R6][E8]

另一个任务失败基线是摩擦扫描：五个倍率 `1、0.5、0.75、1.5、2` 都没有稳定抓起，虽各次程序执行完成。短暂接触中的滑动不能证明“已经稳定夹住，只因摩擦不足而滑脱”。因此后续转向接触位置、相对姿态、闭合过程和整体平移有依据，但没有单因素因果实验能证明失败只来自位置。[录][E7]

### 关键决定：看到了什么、谁决定下一步？

“开发阶段”指用户与编写代码的 Codex 在会话中确定方法、边界或实现；“运行时 Astra”只指已有入口发起的模型请求。可见用户消息能证明需求由用户提出，不能还原每个常量究竟由谁首次提出。

| 决定及触发信息 | 决策者与程序职责 | 取舍、证据强度与未做的事 |
| --- | --- | --- |
| 一条罐+碗样例；保留原方法 | 人选范围；开发阶段增加独立 `astra63` 路径 | 为后续同源比较保留数据；尚无本例原方法完整对照。[话][文][E1][E10] |
| 从 SVO 准备数据，保留真实时间 | 开发阶段写准备逻辑；程序按 SVO/H5 匹配 | MP4 标称 60 fps、播放约 4.73 s，采集跨度约 20.20 s，不能拿播放器秒数代替动作时间。外参是已有数据，不由 Astra 推测。[文][E10] |
| 路线 B：直接参数化建模；A 和原方法留待对照 | 人决定先试 B；运行时 Astra 给对象/尺寸/建模参数，程序检查后调用 Blender | A 是拟议的 Astra 协调专用工具路线，尚未实现，不是原 AR2S 的改名。当前 B 也不是 LLM 任意操作 Blender 的开放循环；未证明可普遍替代专用工具。[话][文][E28][E13] |
| M3 从单次估计改为八时刻独立估计 | 人要求多看时刻并借鉴筛选；Astra报告每项证据；程序逐尺寸筛选取中位数 | `<15%` 参考阈值沿用原思路，至少三时刻是证据数量约定。本例因 15% 阈值排除的值为 0，不能声称它已改善精度；无尺寸真值。[文：聚合记录][E14] |
| M4 复用早期 mask、加密、给透明碗色调 | 人指出罐盖漏色、轮廓不准并要求加密；开发阶段接线；程序投影/细分 | 默认 astra-direct 不产 mask；实际颜色用早期 OpenCV 诊断分支保存的模型粗轮廓，不能删除该分支资产后声称完整可复现。2 mm/50 万面是预算约定；旧 25 万面不足，增到 50 万后达标，但没有独立密度消融。[文][E2] |
| M5 局部修形后停止 | Astra看双视角、粗轮廓与渲染，提议扩大碗下部；程序执行并比较；下一轮模型判证据不足 | 平均 IoU 0.893291→0.898908，相对原模型粗标签改善；中性材质补图仍不能消除透明碗歧义。停止是有效结果，不是几何验收通过。[文][E15] |
| CP2 接已有机器人与基线物理 | 人明确没有实测质量，接受记录假设；开发阶段配置；程序装配/检查 | 罐 50 g、碗 250 g、默认摩擦不是测量。2 ms 接触时间常数、0.5 ms 步长等有局部数值排障依据，不是实测柔顺性；机器人硬件等价性未独立确认。[话][码][E16][录][E5] |
| 彩色显示与物理分开 | 人发现丢色/贴图错位；开发阶段定位 UV 翻转并修复；程序用原状态重渲染 | OBJ 导入再翻 V，PNG 额外 vflip 导致错误；改为 false，记录有颜色传递误差下降。透明碗 alpha=0.35 是显示假设。修复不改变抓取状态。[文][E17] |
| 背景采用纯 Astra 精细轮廓 | 人选择精细标注方案；Astra看原图/裁剪输出轮廓；程序栅格化及扩边 | 一份孔洞越界回答被拒绝，显式修正一次，原回答保留。覆盖升高不是 mask 准确率；ext2 背景整体模型筛查仍未通过。背景不可碰撞，另有物理支撑。[录/文][E18] |
| 0.75 倍摩擦作为工作值 | 程序扫描预设五点并按 fit 选；人推动继续诊断接触 | fit 改善约 13.23%、同 episode holdout 约 15.92%；0.5/0.75/2 近等价，`range_only`。未辨识真实材料摩擦，质量/控制/几何固定。[录][E7] |
| 用历史反馈决定下一次场景平移 | 人要求吸取前次尝试；运行时 Astra提议父候选与增量；程序限制范围、回放、打分、停止 | 当前预算十配置含零基线、十二次模型调用上限；每轴步长 10 mm、累计 50 mm、投影门槛 20 px 是设计限制。历史搜索九次新回放；原表面 sweep/额外视角未实现，没有 loop 优于 sweep 的对照。[话][码][E6][录][R3][R4] |
| c009→c008，完整任务先于 fit | 人看视频发现旧目标遗漏；开发阶段改验收；程序重排 | 见上节。不是运行时 LLM 自行修改验收标准，也不是新独立试验。[录][R6] |
| 输出预算 128000；轻量脚本替代框架 | 人提出预算和减重；开发阶段改默认值/入口 | M2 曾在 10000 截断，16000 完成；128000 短请求成功不证明长输出硬上限，未设置 reasoning effort。旧框架被撤下是复杂度取舍，不是算法失败。[话][文][E19][E9][码][E4] |

### 每次运行所需与一次性排障

| 类别 | 保留的操作 / 不应机械重复的操作 | 依据 |
| --- | --- | --- |
| 每次新物理候选 | 固定来源与哈希、单位/坐标/时间约定；验证初态及接触；只改声明参数；从 t=0 重跑；保存状态、接触、评价与视频。新输出目录，不能覆盖原 sample | [码][E4][E6][E11] |
| 仅新模型实验 | 确认可用模型服务，保存实际 model ID、请求/响应、图片身份、预算与失败。模型选择/判断之后仍需程序验收 | [码：客户端][E20]、[录][R3]；固定 c008/CP2 不需模型服务 |
| 按缺失恢复 | 从保存回答重建解析、图像、网格或展示缓存；按模块 README 校验和恢复。物理状态缓存有时需要真正重跑物理；“恢复”不统一等于复制文件 | [文：运行指南][E21]；缺缓存时才做，不是每次重新下载 raw |
| 一次性数据准备 | 下载/抽取本条原件、解码和时间审计、外参字段适配、归档。准备脚本仍有原本机目录常量，不是任意 source→prepared 的通用 CLI | [文][E10] |
| 一次性故障诊断 | M2 截断后显式再试；精细 mask 单帧孔洞修正；UV 错误定位；测试中临时移走缓存再恢复；无 DISPLAY 时补 EGL | [文][E19][E18][E17][E9]。保留失败证据和最终修复，不要求每轮重复制造故障 |
| 需长期保留的排障结论 | 无头渲染的 EGL 条件、正确 UV 约定、透明渲染关闭 MSAA 的设置已经成为运行配置/实现，不能当临时文件删除；模型不可确定的几何仍应保留未知 | [码][E4]、[文][E17][E15] |

当前可执行命令与恢复入口集中在 [脚本说明][E21]。外层脚本无自动续跑；`grasp_alignment` 自己仍有基于冻结实验及已保存回答的恢复逻辑，这两层不能混为一谈。[码][E4][E27] 相同模型请求重新调用不保证得到旧回答；复现实验决策要使用保存回答，而不是把新生成结果冒充历史恢复。

### 历史冲突和离开会话后仍缺什么

| 说法 / 记录冲突 | 当前依据与处理 |
| --- | --- |
| CP1 intent 仍写“其余重建模块待实现”“M4…仍未到达 CP1”；M5 调研也有“M6 未实现” | 同一 intent 后文及 M6 包已记录 M1～M6 技术完成，独立验收未完成。[文][E1][E15][录][E3] 将前者按历史阶段阅读，不当当前状态 |
| `working_friction.json` 写下一模块 `planned_not_run` | 它是冻结交接时的状态；后来已有 CP3 对齐记录。[录][E25][E8] 不回写交接文件破坏来源哈希 |
| 当前搜索代码采用 V2，历史首选却是 c009 | 历史 V1 源码/选择和事后 revision 同时保留。[码][E6][录][R5][R6] 不能用当前代码描述当时模型看到的全部提示或选择标准 |
| 文档旧框架有 run/check/resume；当前只有 cp2/c008/view | 历史验证明确标旧框架；当前两个脚本合计 167 行。[文][E9][码][E4] 当前入口未做删减后的完整物理重验，不能沿用旧测试数量 |
| 现在叫 CP3，文件夹/schema 仍叫 CP2-M8/M9 | 上方编号映射是有意兼容；CP3 目录为导航，非另一份实验 |
| 会话设想 Astra 可取代大量专用工具，或“主要因为滑脱” | 前者是探索假设；后者是用户观察/假说。局部样例成功、短接触滑动都不足以证明一般替代能力或单一失败原因。[话][录][E7] 模型发布日期/外部能力声明本次未作外部验证 |

只看**完整工作目录**，大多数决策已能找到记录；只看 **Git checkout** 则仍缺缓存和部分旧输出。还没有闭合的证据包括：

- **执行复现：**旧未定位源码的执行器、完整顶层启动记录、完整环境锁定；精简 CLI 的一次新端到端验证；全新 checkout 到全部依赖缓存的恢复演练。[待][R1][E9][E21]
- **数据准备：**当前样例 prepared 可直接用，但从 raw 重新生成所有准备产物仍依赖本机化审计脚本及 ZED 环境。metadata/外参来源、时间对应已有文档，无需再靠口头解释。[文][E10]
- **决策复现：**历史请求、失败、c009→c008 理由已保存；不可见的其他口头判断、每个数值常量的最初作者和全部尝试顺序不能补猜。若再次改验收或人工挑候选，仍需明确记录观察、理由和是否已看验证集。[待][话][R6]
- **真实性与泛化：**尺寸/质量/摩擦真值、机器人硬件与控制等价性、独立几何及背景验收、c008 独立验证、原方法同例对照、其他 episode 和真机结果均未由本轮证据建立。单次确定性状态重现不能换算成任务成功率。[录][E3][E5][E7][E8][E18]

这份清单是后续重构的证据边界，不预先要求增加新的框架。Phase 0 只补本文和运行指南，不清理历史产物、不更改业务代码。

[E1]: ../notes/2026-12-15-astra63-droid-checkpoint1/intent.md
[E2]: ../notes/2026-12-15-astra63-droid-checkpoint1/how-it-works.md
[E3]: ../samples/droid_one_rpl/cp1_m6_checkpoint/scene_package.json
[E4]: ../scripts/astra_sample.py
[E5]: ../samples/droid_one_rpl/cp2_m1_replay_inputs/robot_manifest.json
[E6]: ../ar2s/astra63/grasp_alignment/experiment.py
[E7]: ../samples/droid_one_rpl/cp2_m8_parameter_identification/identification_report.json
[E8]: ../samples/droid_one_rpl/cp2_m9_grasp_alignment/selected_alignment.json
[E9]: ../notes/2026-12-16-astra-sample-workflow/verification.md
[E10]: ../notes/2026-12-15-astra63-droid-checkpoint1/source-to-cp1-m1-input.md
[E11]: ../ar2s/astra63/grasp_alignment/executor.py
[E12]: ../ar2s/astra63/grasp_alignment_review/selection.py
[E13]: ../ar2s/astra63/scene_builder.md
[E14]: ../notes/2026-12-15-astra63-droid-checkpoint1/investigation/cp1-m3-consensus.md
[E15]: ../notes/2026-12-15-astra63-droid-checkpoint1/investigation/cp1-m5-refinement.md
[E16]: ../ar2s/astra63/physics_baseline.json
[E17]: ../notes/2026-12-15-astra63-droid-checkpoint2/investigation/cp2-m6-colored-appearance.md
[E18]: ../samples/droid_one_rpl/cp2_m7_static_background_fine_masks/README.md
[E19]: ../notes/2026-12-15-astra63-droid-checkpoint1/investigation/cp1-m2-scene-spec.md
[E20]: ../ar2s/astra63/astra_client.py
[E21]: ../scripts/astra_sample.md
[E22]: ../scripts/astra_replay_c008.py
[E23]: ../ar2s/astra63/replay_review/bundle.py
[E24]: ../samples/droid_one_rpl/cp2_m5_dynamic_replay/replay_run.json
[E25]: ../samples/droid_one_rpl/cp2_m8_parameter_identification/working_friction.json
[E26]: ../samples/droid_one_rpl/cp2_m9_grasp_alignment/validation.json
[E27]: ../ar2s/astra63/grasp_alignment/search.py
[E28]: ../notes/2026-12-15-astra63-droid-checkpoint1/checkpoint1-implementation-plan.md
[R1]: ../outputs/astra_workflow/verify_c008_01/run.json
[R2]: ../outputs/astra_workflow/verify_c008_01/artifacts/cp3-m2/alignment_report.json
[R3]: ../samples/droid_one_rpl/cp2_m9_grasp_alignment/calls/008/proposal.json
[R4]: ../samples/droid_one_rpl/cp2_m9_grasp_alignment/search_memory.json
[R5]: ../samples/droid_one_rpl/cp2_m9_grasp_alignment/selection_v1/selected_alignment.json
[R6]: ../samples/droid_one_rpl/cp2_m9_grasp_alignment/selection_revision.json
[R7]: ../outputs/astra_workflow/verify_c008_01/artifacts/cp3-m2/validation.json
