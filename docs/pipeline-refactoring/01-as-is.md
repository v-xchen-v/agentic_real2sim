# 现状 · 拿到 c008 后还缺什么？

**任务**　把罐子放入碗的方案已经选定。操作者要重放这一次抓取，拿到任务报告和可播放的双机位对照页。核对版本 `079bc54`，跳过 Phase 0，原开发对话未作为证据。运行结果见[基线](./02-baseline.md)。

```text
操作者选新输出目录 → astra_sample.py c008 → 启动固定回放脚本
  → 校验历史抓取包 M9、确认选中 c008   ← 单独检出代码第一次在这里停下
  → 加载摩擦参数包 M8 和更早的场景、轨迹、物理资产
  → 复用零偏移 c000 → 对 c008 重新计算一次物理 → 评价 → 写任务报告
  → 载入展示资源 → 生成对照图和两路视频 → 写页面、标明固定回放
  → 检查任务和状态一致性 → 返回退出码
```

| 从哪里查 | 这一步影响什么 |
| --- | --- |
| [入口 main](../../scripts/astra_sample.py) | 拒绝已存在的输出目录和样例目录内的输出。`--dry-run` 只打印命令。 |
| [固定回放 alignment](../../scripts/astra_replay_c008.py) | 校验 `alignment_package.json` 中全部 312 项。即使只回放 c008，c000 的历史文件缺失也会中止。 |
| [Experiment](../../ar2s/astra63/grasp_alignment/experiment.py) 和 [sources](../../ar2s/astra63/replay_review/bundle.py) | 继续沿上游清单加载 M8、M5 回放、场景、动作和几何资源。仅补第一份清单不能启动物理。 |
| [execute](../../ar2s/astra63/grasp_alignment/executor.py) 和 [accepted](../../ar2s/astra63/grasp_alignment_review/selection.py) | 先检查初始穿透，再复用或运行物理。程序判断稳定举起、释放、入碗与静止等条件。 |
| [Review.publish](../../ar2s/astra63/grasp_alignment/review.py) | 用历史视频提供实拍和零偏移画面，重新渲染选定方案，生成两个三栏对照视频。任务报告写出时这一步仍可能未完成。 |

首次需要 Codex 补的是**没有随 Git 交付的样例文件**。见 [M9 忽略规则](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/.gitignore) 和 [M8 忽略规则](../../samples/droid_one_rpl/cp2_m8_parameter_identification/.gitignore)。本次没有重建原始视频到场景的过程，也没有重新搜索候选。
