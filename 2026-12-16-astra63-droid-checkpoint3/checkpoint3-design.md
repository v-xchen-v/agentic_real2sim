# CP3 设计：反馈驱动的物理与抓取校正

CP2 交付“按现有假设执行原动作”的固定基线；CP3 交付有证据的校正试验及其结论。输入包含 CP2 物理场景、已有机器人、原命令/时间映射、完整状态/接触日志、原视频/标定和背景显示资产。背景只改善审阅，不进入主要运动拟合损失。

| 模块 | 核心功能 | 输入 → 输出 | 当前验收结论 |
| --- | --- | --- | --- |
| CP3-M1 `parameter_identification`（原 CP2-M8） | 冻结真实观测，检查滑动/夹紧/几何/控制，做有边界的参数辨识 | CP2 基线 + 真实观测 + 参数网格 → 观测、独立候选回放、损失/可辨识性报告、暂定工作参数 | 五组垫片摩擦均未稳定抓起；`range_only`，0.75 倍是条件性工作参数 |
| CP3-M2 `grasp_alignment`（原 CP2-M9） | 每候选检查接触位置、罐与夹爪相对姿态、实际闭合；Astra 根据全部历史提议场景平移 | CP2 场景/原命令 + CP3-M1 工作摩擦/真实标注 → 独立回放、历史/失败、选定场景、real / 基线 / 候选对比 | 九次新回放，用户复查后选 c008；完整任务验收优先，再比较图像拟合；无单独 c008 保留验证 |

```mermaid
flowchart TD
  B[CP2 固定物理基线与真实观测] --> P[CP3-M1 参数辨识]
  P --> W[工作摩擦 + 可辨识范围 + 限制]
  W --> S[CP3-M2 冻结实验与预算]
  S --> D[接触 / 相对姿态 / 实际闭合 / 历史证据]
  D --> A[Astra 提议场景平移]
  A --> G[边界、重复和来源校验]
  G --> R[独立场景从 t=0 完整回放]
  R --> E[数值、真实对齐、完整任务证据]
  E --> D
  E --> O[预算内选择 / 明确无改善 / 结果审阅]
  V[CP2-M7 背景显示资产] -.仅显示.-> O
```

CP3-M1 的拟合与保留观测在扫描前固定。CP3-M2 复用了同一 episode 的标注，因此不能称为外部泛化验证；当前 c008 的 V2 选择标准是在用户观看视频后修正的，旧 c009 验证单独保留。

每个新配置从其初态完整运行 20.475 秒。M2 固定工作摩擦、质量/惯量、几何、相机和机器人命令，只平移罐、碗和有限支撑。参数与位置分步试验，避免同时改变多个因素后无法解释改善来源。

CP3 允许输出无可靠改善、不可辨识、数值失败或几何/控制阻塞。成功抓起不取代真实对齐、释放和入碗检查；单条 episode 的候选数量不是机器人成功率。释放/入碗目前是 M2 的验收项，专项优化若独立实现，再规划 M3。

## 实现、样例和新实验

- [参数辨识实现](../../ar2s/astra63/parameter_identification/README.md) · [CP3-M1 样例入口](../../samples/droid_one_rpl/cp3_m1_parameter_identification/README.md) · [实施记录](investigation/cp3-m1-parameter-identification.md)
- [抓取对齐实现](../../ar2s/astra63/grasp_alignment/README.md) · [CP3-M2 样例入口](../../samples/droid_one_rpl/cp3_m2_grasp_alignment/README.md) · [实施记录](investigation/cp3-m2-history-alignment.md)
- [参数辨识详细设计](checkpoint3-m1-parameter-identification-plan.md) · [抓取对齐六个子模块](checkpoint3-m2-grasp-alignment-plan.md)

新实验显式设置 `--output outputs/astra63_droid_checkpoint3/<run_id>`。既有代码模块入口稳定；默认路径和 schema 中旧编号保留兼容。已有冻结数据仍在 `cp2_m8_*` / `cp2_m9_*`，新 sample 目录仅提供导航；详见 [迁移约定](../../docs/astra-checkpoints.md)。
