# Astra 路径的三个检查点

2026-12-16 按用户确认调整：**静态背景仍属 CP2；其后的物理参数辨识与抓取对齐归入 CP3。** 检查点表示交付边界，不改变已经执行的实验或结果。

| 检查点 | 要回答的问题 | 模块范围 | 交付与验收 |
| --- | --- | --- | --- |
| CP1：初始场景重建 | 视频是否还原成合理的三维布局？ | CP1-M1～M6：观测、理解、估尺、建模、修正、导出 | 米制网格、颜色、位姿、相机和双视角静态对照；假设与未知项可检查 |
| CP2：完整场景与首次动态回放 | 接入已有机器人，执行原动作会发生什么？ | CP2-M1～M7：输入约定、物理资产、装配、预检查、回放、诊断、静态背景合成 | 原配置的完整状态/接触日志与带背景 real / sim 视频；成功或失败均是有效基线，背景质量另行验收 |
| CP3：反馈驱动的物理与抓取校正 | 为什么失败，怎样通过有依据的调整改善？ | CP3-M1 参数辨识；CP3-M2 历史驱动抓取对齐 | 参数范围、全部候选及失败、独立回放与基线对照；检查真实对齐、稳定抓起、搬运、释放及入碗，不保证总能改善 |

```mermaid
flowchart LR
  C1[CP1 初始场景] --> C2[CP2 已有机器人 + 原命令回放]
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
| CP2-M7 | CP2-M7 | `ar2s.astra63.static_background` | [静态背景](../samples/droid_one_rpl/cp2_m7_static_background_fine_masks/README.md) |
| CP3-M1 | CP2-M8 | `ar2s.astra63.parameter_identification` | [参数辨识](../samples/droid_one_rpl/cp3_m1_parameter_identification/README.md) |
| CP3-M2 | CP2-M9 | `ar2s.astra63.grasp_alignment`；结果选择/发布为 `grasp_alignment_review` | [抓取对齐](../samples/droid_one_rpl/cp3_m2_grasp_alignment/README.md) |

`cp3_m1_*` / `cp3_m2_*` 当前是文档导航目录。已执行实验仍位于 `cp2_m8_*` / `cp2_m9_*`，其中的 schema、来源路径、哈希、模型回答、候选 ID 与 `selection_v1` 均保留，旧编号用于解释实验发生时的记录。没有复制实验包，也没有将 c009 的验证改称 c008 的验证。

未来新实验显式使用 `--output outputs/astra63_droid_checkpoint3/<run_id>`。既有 Python 模块名不含检查点编号，继续复用；`grasp_alignment` 不传 `--output` 时仍指向历史样例，不能把它当成自动创建 CP3 新实验。内部 schema 中的旧编号属于兼容标识。

## 当前样例状态

- CP2：完成首次回放，罐侧倒/未入碗；静态背景已生成，视觉质量仍有待验收项。
- CP3-M1：五组摩擦均未稳定抓起，结论 `range_only`；0.75 倍是暂定工作参数，不是实测真值。
- CP3-M2：9 次新回放，用户复查后按 V2 完整任务门槛选 c008，整体平移 `[−7, −7, +3] mm`，稳定夹持约 8.72 秒后释放入碗；没有单独的 c008 保留验证。

释放与入碗目前是 CP3-M2 的完整动作验收项。未来若独立实现专项优化，再定义 CP3-M3；本次没有新增该模块。

[CP2 设计](../notes/2026-12-15-astra63-droid-checkpoint2/checkpoint2-design.md) · [CP3 设计](../notes/2026-12-16-astra63-droid-checkpoint3/checkpoint3-design.md) · [对外图文介绍](astra-real2sim-demo/README.md)
