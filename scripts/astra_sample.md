# Astra 样例：几个固定命令

从准备好的 CP1 场景包开始新实验时，使用 [`astra_pipeline.py` 和输入清单](../docs/pipeline-refactoring/03-workflow.md#r13)。可先用 `--dry-run` 预览，用 [`--until robot_alignment`](../docs/pipeline-refactoring/03-workflow.md#robot-alignment) 停在机器人与相机对齐检查点，或用 `--until cp2` 只跑基线。下方的固定命令继续单独使用。

**[样例回归测试](../samples/droid_one_rpl/regression/README.md)**　在 CP2 环境运行 `python scripts/astra_case.py`。快速检查 21 个阶段并生成本地审阅页。添加 `--rebuild` 可重建 CP2 并单独复演 c008，均不调用模型。

首次跑 CP2 请先看[场景、机器人、轨迹和标注的准备说明](../docs/pipeline-refactoring/03-workflow.md#r5)。脚本会在启动前提示缺少的场景资产、立体标定或粗标注。

从仓库根目录，在装好依赖的 Python 环境执行。物理及渲染依赖见 [requirements-cp2-render.txt](../ar2s/astra63/requirements-cp2-render.txt)；它是附加依赖清单，不是整个数据准备、Blender、模型服务环境的完整锁定文件。

```bash
# 从已有 CP1 场景重跑 CP2，直到粗静态背景合成
python scripts/astra_sample.py cp2 outputs/my_cp2

# 用已经选定的 c008 偏移，重跑一次物理和对照视频；不重新搜索
python scripts/astra_sample.py c008 outputs/my_c008

# 打开已有结果（也可用 cp1 / cp2 / cp3 / demo）
python scripts/astra_sample.py view outputs/my_c008
python scripts/astra_sample.py view outputs/my_cp2/m7 --port 8781
```

加 `--dry-run` 只打印命令。相对路径按仓库根目录解释；必须使用新输出目录。进度直接显示在终端，出错即停，原模块保留各自的输入校验与结果报告。

CP2 按九步运行。输入 → 碰撞 → 装配 → 预检查 → [机器人投影对齐](../docs/pipeline-refactoring/changes/R14-robot-alignment.md) → 回放 → 对照 → 彩色外观 → 粗背景。各步使用本次新输出；精细 mask 绑定原粗背景，因此不自动接到新基线。c008 脚本复用原工作摩擦和已有算法，报告状态是否与历史一致。两者都不新增 Astra 调用。

以下单项操作仍使用各自的模块。

```bash
# 恢复 M3 缺失缓存；不调用模型
python -m ar2s.astra63.restore_measurements

# 恢复原动态回放缓存；会重新执行冻结的物理回放
python -m ar2s.astra63.dynamic_replay --restore-cache samples/droid_one_rpl/cp2_m5_dynamic_replay/replay_run.json

# 重建介绍页媒体、流程图和分享包
python docs/astra-real2sim-demo/build.py
node docs/astra-real2sim-demo/render_figure.cjs
python docs/astra-real2sim-demo/build.py --package
```

`astra_sample.py` 的固定命令不支持续跑。单独运行某个模块时，可复制脚本中的 `python -m ...` 命令。完整阶段说明见 [Astra 文档](../ar2s/astra63/README.md)。

`cp2` 可直接使用 Git 中的 [CP1 场景包](../samples/droid_one_rpl/cp1_m6_checkpoint/README.md)，无需从 M5 重建场景。`c008` 还依赖历史 CP2/CP3 状态、接触日志、背景和展示资产，并会校验 `alignment_package.json` 的全部成员。这些历史缓存需要另行准备，缺文件时按对应样例的 README 恢复。上面的 M3/M5 恢复命令只覆盖部分依赖。

无显示器环境需可用 EGL；脚本只在未设置 `MUJOCO_GL` 时默认设为 `egl`。当前命令经过连接、输出隔离及页面检查，但精简后的 CLI 没有再做完整物理回放。已完成的物理验证使用撤下的旧入口，详见 [Phase 0：运行链、决策与证据](../docs/astra-checkpoints.md#phase-0)。c008 的通过条件是状态哈希一致且满足当前任务门槛；它不进行新搜索或独立保留验证。
