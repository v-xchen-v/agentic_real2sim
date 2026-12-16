# CP3-M2：历史驱动的抓取对齐

本目录是新编号下的导航入口，历史实验包仍在 `../cp2_m9_grasp_alignment/`。候选 ID、搜索历史、视频、schema 和来源哈希保持原样。

从 CP2 场景和原命令、CP3-M1 工作摩擦出发，Astra 根据接触、相对姿态、实际闭合和全部尝试历史提议场景平移，程序逐候选从头回放。正式结果 c008：整体平移 `[−7, −7, +3] mm`，稳定夹持约 8.72 秒后释放入碗。

- [已有实验说明](../cp2_m9_grasp_alignment/README.md)
- [选定结果](../cp2_m9_grasp_alignment/selected_alignment.json) · [结果报告](../cp2_m9_grasp_alignment/alignment_report.json)
- [打开正式对照页（需要本地缓存）](../cp2_m9_grasp_alignment/index.html#entry)
- [模块与命令](../../../ar2s/astra63/grasp_alignment/README.md) · [三检查点说明](../../../docs/astra-checkpoints.md)

旧记录 CP2-M9 / M9 对应当前 CP3-M2。V2 任务验收标准在用户观看视频后修正，c009 历史对照与验证保留；c008 无单独保留验证。本次改编号没有新增模型调用或物理回放。
