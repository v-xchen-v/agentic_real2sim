# CP1-M6：已导出局部场景，技术验证通过，独立验收待完成

从 M5 的 `neutral_geometry/selected` 继续，完成零模型调用的场景导出、实际资产检查和双视角重渲染。**Git 中的场景包可独立加载。CP1 状态为 `not_accepted`**，因为真实几何和尺度仍未独立验收。

## 从哪里开始看？

- [scene_package.json](scene_package.json)：下游入口，包含 episode/初始时刻、对象参数及来源、位姿、相机、材质和资产清单。
- [validation_report.json](validation_report.json)：技术验证结果、未知尺寸及 M5 未解决问题。
- [碗 ext2 中性几何对照](evidence/m5_panels/ext2_receiving_bowl_detail.jpg)：保留的 M5 审阅证据，帮助区分形状和材质问题。
- 可用 Blender 直接打开 [外观场景](assets/appearance/scene.blend) 或 [几何伴随场景](assets/geometry/scene.blend)。
- 如需双机位实拍与渲染对照，按下方步骤[生成离线网页](#viewer)。

本包只包含罐、碗和假设的局部台面支撑片，原来的相机与坐标保持不变。没有完整静态背景、水槽或机器人。OBJ 为物体局部米制坐标，应用 manifest 中的位姿一次；Blend 中已经摆放好。透射材质保存在 Blend，OBJ RGB 不包含这种光学材质。

## 本次验证了什么？

| 检查 | 实测结果 | 能说明什么 |
| --- | --- | --- |
| 包内引用与哈希 | 32 个资产全部通过 | 当前完整本地包无缺失/损坏 |
| OBJ / Blend | 两种场景的目标及支撑网格顶点、拓扑一致 | 文件表达一致；不说明形状与真物准确吻合 |
| 网格与碗口 | 正材料体积、流形边、开放碗口，轴向射线命中内底约 0.008 m | 导出几何的程序结构有效 |
| 摆放 | 两对象最低点在支撑上表面，均位于支撑片内，包围盒彼此分离 | 符合设定的初始支撑与分离关系 |
| 相机转换 | ext1 最大误差约 0.000075 px，ext2 约 0.000047 px；每机位 27 点 | Blender / OpenCV 投影实现一致，不是原始标定精度 |
| 外观保存 | 罐的颜色属性、碗的色调和实际透射材质存在 | 已有外观没有在导出时丢失 |
| 搬移后加载 | 独立临时目录验证通过，四张重渲染像素一致 | 不依赖原 M4/M5 场景目录 |

尺寸与 M3 保持一致：罐高 0.104 m、外径 0.057 m，碗外径 0.198 m。这些仍是 Astra 的估计值。碗高 **0.098 m**、内开口直径 **0.192 m**、内腔深度 **0.090 m** 仍明确标为建模假设。M6 没有新增测量，也没有调整物体。

M5 留下的 ext2 碗下缘歧义继续存在：真实外壁、透射背景和阴影难以区分。技术验证成功不能消除这项歧义，当前没有人工视觉或独立尺度验收，也没有 MuJoCo 动态验证。

## 实跑与测试

最终导出源运行：`outputs/astra63_droid_checkpoint1/astra/cp1_m6_run02`。Blender 4.5.3 LTS，验证阶段约 35.756 秒，额外模型调用 **0 次**。先前 `run01` 保留为首次实跑记录；之后增加双视角覆盖及外观契约检查，再执行最终运行。

63 项 Astra 测试通过。另做真实搬移验证以及两项负例：修改网格被哈希检查拒绝；同步更新哈希后，重新打开 Blend 仍检测到 OBJ 顶点不一致并拒绝。记录见 [portability_validation.json](portability_validation.json)，实际网格/相机检查见 [inspection.json](verification/inspection.json)。

## 从 Git 检出后怎样使用？

[CP2](../../../docs/pipeline-refactoring/03-workflow.md#r5) 可以直接读取 `scene_package.json`。Git 包含清单中的全部 32 份资产，分别为 10 份 JSON、2 份 Blend、6 份 OBJ、2 张实拍图和 12 张 M5 审阅图。无需恢复 M4/M5 缓存或运行 Blender。

在仓库根目录检查本包所有跟踪文件的完整性。

```bash
(cd samples/droid_one_rpl/cp1_m6_checkpoint && sha256sum -c SHA256SUMS)
```

<a name="viewer"></a>

## 可选 · 重新验证场景并生成离线网页

`verification/renders/`、`viewer/` 和 Blender 运行日志可重新生成，Git 忽略这些文件。以下 Bash 命令将场景复制到新目录，验证两份 Blend，生成双机位对照图和网页。请替换 Blender 路径。整个过程无需调用模型，也不会改写样例中的验证记录。

```bash
src=samples/droid_one_rpl/cp1_m6_checkpoint
mkdir -p outputs
out=$(mktemp -d outputs/cp1-check-XXXXXXXX)
cp -R "$src"/{assets,evidence,scene_package.json,validation_report.json} "$out/"
python -m ar2s.astra63.checkpoint \
  --verify-package "$out/scene_package.json" \
  --blender /path/to/blender \
  --output "$out/verification"
python -m ar2s.astra63.checkpoint_viewer \
  --package "$out/scene_package.json" --output "$out/viewer"
```

打开命令打印的 `viewer/index.html`，可以切换机位、全景、任务区域和单个物体，也可以并排查看或透明叠加。两侧使用相同的裁剪坐标。静态总览在 `viewer/overview.jpg`，各机位对照图在 `verification/renders/ext1_comparison.jpg` 和 `ext2_comparison.jpg`。

## 可选 · 从 M5 重新导出

只有需要重新建包时才按 [M5 恢复说明](../cp1_m5_refinement/README.md)准备配套场景并重放中性审阅。将新包导出到独立目录。

```bash
python -m ar2s.astra63.checkpoint \
  --m5-run /path/to/restored-m5-neutral-run \
  --blender /path/to/blender \
  --output outputs/astra63_droid_checkpoint1/astra/cp1_m6_restored
```

如果原本已有完整 M5 sample 缓存，可省略 `--m5-run` 使用默认输入。新环境重建可能改变 Blend 元数据与文件哈希，生成的新 manifest 应如实保存；不要把新资产填入旧清单后声称字节一致。来源快照里的历史路径不作为运行依赖。

完整输入输出、流程图、检查边界与状态定义见 [M6 模块文档](../../../ar2s/astra63/checkpoint.md)。下一步是独立核查真实形状/布局或补充测量，再形成有证据的 CP1 验收结论。
