# CP1-M6：场景导出、技术验证与验收材料

M6 接收 M5 已选定的场景，导出可搬移的场景包，重新打开实际资产验证并生成双视角对照。它不调用 Astra、不修改几何、不自动补全测量。技术检查通过与真实场景验收分别记录；首版只完成技术验证及可独立复查的材料，人工/测量验收仍需另行完成。

## 输入与输出是什么？

| 输入 | 用途 |
| --- | --- |
| M5 `refinement_report.json` 与两份 selected 候选 | 确定已选外观、低面数几何和最后审阅，拒绝未完成运行 |
| 两份 Blend、对象 OBJ、支撑 OBJ、build plan | 复制实际资产，保留米制局部坐标与已有材质 |
| M2 SceneSpec、M3 measurements、标定记录 | 核对对象范围、初始时刻、相机、保留尺寸及支撑平面 |
| M5 初始实拍、图片索引和最后审阅图 | 固定对照时间，保留中性几何/实际外观的历史审阅证据 |

默认输入为 `samples/droid_one_rpl/cp1_m5_refinement/neutral_geometry/`。导出时通过现有输入加载器验证 M2/M1/源视频与标定来源；已导出的包再次验证时只读取包内资产，不依赖这些原目录。

```mermaid
flowchart TD
  M5[M5 已选外观 + 几何 + 最后审阅] --> C[核对对象 / 时刻 / 单位 / 标定 / 尺寸来源]
  M23[M2 / M3 / 来源证据] --> C
  C --> P[复制资产与证据 / 写相对路径及哈希 manifest]
  P --> B[重新打开两份导出 Blend]
  B --> T[核对实际网格 / 位姿 / 相机 / 支撑 / 碗口 / 材质]
  T --> R[重新渲染 / 与初始实拍并排]
  R --> V[技术验证报告 + 未解决问题 + 假设清单]
  V --> H[可交付场景包 / CP1 仍待独立验收]
  P --> X[可复制到其他目录再次验证]
  X --> B
```

输出结构：

```text
cp1_m6_checkpoint/
├── scene_package.json       下游入口：身份、t_init、坐标、对象、相机、资产哈希
├── validation_report.json   技术结论、CP1 状态、假设和未解决问题
├── assets/
│   ├── appearance/          scene.blend + 稠密有色 OBJ + 支撑 OBJ
│   └── geometry/            scene.blend + 低面数几何 OBJ + 支撑 OBJ
├── evidence/                M2/M3/M5 快照、初始左眼实拍、最后审阅面板
├── verification/
│   ├── inspection.json      从实际重新打开的资产计算的检查结果
│   └── renders/             两种场景重渲染 + 两机位实拍/外观对照
├── source_runs.json         来源记录，加载时不依赖其中的原路径
└── SHA256SUMS
```

`scene_package.json` 使用 `ar2s.astra63.checkpoint_scene.v1`；验证报告使用 `ar2s.astra63.checkpoint_validation.v1`。资产清单记录相对路径、SHA256、字节数和用途。历史候选/规格快照中的原路径仅保留作来源证据，不是包的运行入口。

对象 OBJ 顶点在物体局部坐标中，单位米；应用一次 `T_world_from_object`，不再乘额外尺度。直接加载 Blend 时对象已经摆好，不要再次施加变换。外观 OBJ 使用顶点 RGB 扩展，不包含透射材质；完整颜色属性和着色器在外观 Blend 中。几何与外观版本共享形状参数、位姿及相机，低面数网格是后续处理的几何伴随资产，不自动等于 MuJoCo collision mesh。

## 实际检查什么？

1. **契约与来源一致性**：M5 已完成；M2/M3 哈希与 M5 输入一致；对象无缺失/重复；初始组、时刻、米制单位一致；保留的 M3 尺寸不变，未知尺寸不能被改标为测量。
2. **坐标与引用**：有限数值、刚体变换、无隐式缩放/反射；相机与源标定一致；支撑面与 M3 一致；运行文件在包内，哈希及大小匹配。两机位实拍身份、帧号、时间和大小均匹配。
3. **重新加载资产**：两份 Blend 的对象范围与 manifest 一致；无外链库或未打包图像依赖；OBJ 与实际 Blend 的顶点/拓扑相符；维度误差不超过 1 µm；封闭材料体积为正，边为流形。检查不等于任意自相交检测。
4. **摆放及开口**：各对象最低点距局部支撑上表面不超过 1 µm，全部落在有限支撑片范围内；射线可从碗口到达内底。本例对象包围盒分离，因此可确认彼此不相交；若包围盒重叠，只记录需进一步碰撞检查，不能据此认定穿透或不穿透。
5. **相机与外观**：从实际相机对每机位 27 个多深度测试点投影，与 OpenCV 标定投影比较，误差阈值 0.01 px；核对罐的颜色属性、碗的色调和实际接入的透射材质。前者是坐标转换一致性，不验证标定的真实精度；后者是材质保存检查，不验证写实程度。
6. **实际渲染与只读性**：每份场景从两个机位重渲染，输出实拍与外观渲染的同分辨率并排图；再次核对资产哈希，确认验证未修改场景。

这些阈值针对程序一致性，不是声称真实物体达到微米或亚像素重建精度。模型生成的尺寸、假设几何、粗 mask 和同一批拟合相机都不是独立真值。

## 验收状态怎么读？

| 字段 | 含义 |
| --- | --- |
| `success` | 本次技术验证是否正常完成 |
| `acceptance.technical = passed` | 资产、契约与上述确定性检查通过 |
| `acceptance.package_ready = true` | 完整本地包可加载、查看和继续研究 |
| `acceptance.checkpoint1 = not_accepted` | 当前没有独立几何验收通过的证据 |
| `independent_geometry_acceptance = not_performed` | 尚未由独立人工/测量核对真实形状和布局 |
| `mujoco_physics_ready = false` | 未装配/验证机器人、碰撞分解、质量、惯量、摩擦与抓取 |

首版没有把模型满意、IoU 改善或技术检查成功提升为验收通过的开关。M5 最后的决定、逐对象未知尺寸及 unresolved 原文进入报告。后续独立审阅可以使用这些材料提出有依据的验收结论，不能改写历史模型证据。

本条场景只含罐、碗和假设的局部台面支撑片。没有完整静态背景、真实水槽或机器人；这些属于明确的样例范围。M6 不把这份局部场景称为全环境或机器人仿真成品。

## 运行和搬移后验证

```bash
python -m ar2s.astra63.checkpoint \
  --blender /path/to/blender \
  --output outputs/astra63_droid_checkpoint1/astra/cp1_m6_new
```

默认使用当前固定 sample；可通过 `--m5-run`、`--scene-spec`、`--measurements`、`--calibration` 明确指定配套输入。每次使用新输出目录，原 AR2S 入口及已有结果不变，不需要 Astra API。

```bash
python -m ar2s.astra63.checkpoint \
  --verify-package /path/to/copied-package/scene_package.json \
  --blender /path/to/blender \
  --output /path/to/new-verification
```

第二种用法只需要完整包和验证代码/Blender 环境。缺文件、哈希错误或引用越界会明确失败；Blender 检查失败会保留日志和技术失败报告，不生成验收通过结论。验证先检查完整性再运行 Blender，完整性前置失败时不会创建验证输出。

结果展示可独立运行 `python -m ar2s.astra63.checkpoint_viewer --package /path/to/scene_package.json --output /path/to/new-viewer`。它读取已保存的 M6 渲染，输出图片内嵌的离线 HTML、两机位静态总览及展示来源清单；支持机位、全景/局部区域、并排/透明叠加切换及下载。两侧裁剪一致，无额外图像对齐或颜色修正，不调用模型或重新建模。

样例跟踪 JSON 交付、证据与验证报告；可重建的 Blend/OBJ/图片/脚本缓存本地完整保存、Git 忽略。Git clone 后先恢复 M4/M5 的缓存，再运行 M6 到新目录。重建可能改变 Blend/PNG 元数据及文件哈希，因此应生成新的 manifest；不能将新资产放进旧 manifest 后声称逐字节复现。完整本地包搬移后则应严格通过原清单验证。
