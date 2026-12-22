# Astra 样例：几个固定命令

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

CP2 脚本就是八条顺序调用：输入 → 碰撞 → 装配 → 预检查 → 回放 → 对照 → 彩色外观 → 粗背景。各步使用本次新输出；精细 mask 绑定原粗背景，因此不自动接到新基线。c008 脚本复用原工作摩擦和已有算法，报告状态是否与历史一致。两者都不新增 Astra 调用。

其他操作直接使用现成入口，不再包一层调度器：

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

没有新的 registry、锁、全局 fingerprint 或自动续跑。需要单独运行某个模块时，复制脚本中的那条 `python -m ...` 命令即可；完整阶段说明见 [Astra 文档](../ar2s/astra63/README.md)。
