# CP1-M4：Astra + Blender 建模、装配与可选表面取色

M4 实现检查点 1 的步骤 5+6：把 M2 的对象和初始时刻、M3 的尺寸候选及相机标定转换为米制物体网格和同一世界坐标下的场景。Astra 提出建模参数和图像线索；程序校验参数、求支撑面上的位置；Blender 创建实际网格、相机、场景和渲染图。输出是待 M5 检查的 `SceneCandidate`，不是 CP1 已验收，也不是 MuJoCo 可交互刚体。

## 输入与输出

| 输入 | 用途 |
| --- | --- |
| M2 `scene_spec.json` 及固定 M1/episode 数据 | 对象 ID、初始组、支撑关系、相机、参考帧与来源校验 |
| M3 `measurements.json` | 尺寸、初始中心、支撑面、未知项；非空尺寸不得被 M4 静默改变 |
| `rectified_stereo.json` | 校正参数及原视频身份校验；不重新估计相机 |
| 初始两机位四张眼图 + 后续七组各两张左眼 | 18 张图辅助建模；后续帧不能支持初始摆放 |
| Astra API 与 Blender 可执行文件 | 一次参数方案调用，然后独立后台 Blender 执行；不需要交互式 Blender 插件 |

```mermaid
flowchart TD
  M2[M2 对象 / 支撑关系 / 初始组] --> P[Astra 建模方案]
  M3[M3 尺寸 / 初始中心 / 支撑面] --> P
  I[18 张带来源图像 + 固定标定] --> P
  P --> V[校验已知尺寸与未知假设\n保存 build_plan.json]
  V --> G[旋转截面建模\n封闭罐 / 有真实开口的碗]
  V --> L[初始两视角底部轴心像素\n在固定支撑面求位置]
  G --> B[Blender 网格 / 材质 / 相机 / 场景]
  L --> B
  B --> C[拓扑 / 尺寸 / 碗口射线 / 相机投影检查]
  C --> O[scene_candidate.json + OBJ + scene.blend\n双视角渲染及实拍对比]
  O --> A[可选：初始实拍可见表面投影取色]
  O --> M5[M5：双视角检查与修改循环]
  A --> M5
```

| 输出 | 含义 |
| --- | --- |
| `scene_candidate.json` | 下游交付契约 `ar2s.astra63.scene_candidate.v1`，单位米，含网格路径、对象变换、参数来源、相机及未完成项 |
| `build_plan.json` | Astra 返回的参数方案；显式保存缺失尺寸的建模假设，可重放/编辑 |
| `meshes/*.obj` | 各对象局部坐标的米制网格；位姿不烘焙进顶点 |
| `scene.blend` | 可打开的完整几何候选；对象、局部支撑台面、两个标定相机和预览灯光 |
| `placements.json` | 初始位置线索、拟合残差、相对 M3 中心的修正量、支撑接触及朝向假设 |
| `blender_job.json`、`build_scene.py` | 实际几何数据和后台执行脚本；脚本不需要访问模型 |
| `renders/ext1.png`、`ext2.png` | 固定真实机位的 1280×720 渲染 |
| `renders/*_comparison.jpg` | 左实拍、右渲染；其他真实物体/机器人/背景仍在实拍侧，但不属于本次生成范围 |
| 输入索引、`model_call/`、`blender_report.json`、`run.json`、`SHA256SUMS` | 图片身份、原提示/回答、实际执行和软件检查证据 |

## 尺寸不够时怎样建模？

本条 M3 的罐高 0.104 m、罐外径 0.057 m、碗外径 0.198 m 已有多时刻候选，M4 按原值保留，并标为 `m3_estimate`，不改写 M3。碗高、口内径、内腔深度为 null；为了创建可检查的容器，Astra 提出 `modeling_assumption` 并解释依据。当前分别为 0.098、0.192、0.090 m，不能称为测量值。

对象采用归一化的旋转外截面，局部 Z 从底部 0 到总高，最大半径由外径确定。罐为封闭外形；碗外轮廓之外，还建立内壁、口沿环面和内底。当前径向壁厚 `(0.198−0.192)/2=0.003 m`，底部材料高度 `0.098−0.090=0.008 m`，两者均来自假设。内腔不能退化成实心圆柱或封口外壳。

这是一版适合罐/碗的参数化执行器，只支持旋转体及同一支撑面上的初始物体，不是任意类别、任意拓扑的通用建模系统。复杂器具不能靠这两个 primitive 自动还原。几何脚本由程序维护，Astra 输出结构化参数，未直接执行未经校验的自由 Python 代码。

## 初始位置和坐标怎样确定？

Astra 只在两个初始左图中标记“底部接触圆的轴心”，并区分可见、推断和未知。最低轮廓像素通常是靠近相机的轮缘，不等于底面中心。当前四个轴心均为推断。

程序固定 M3 支撑平面，解线性最小二乘，求平面内两个坐标，使底部轴心在两机位的投影接近标记。推断点的方程权重为可见点的一半。相对 M3 中心垂直投影的横向修正超过 10 cm 或秩不足，则保留 M3 初始化并记录拒绝，交给后续检查；不是悄悄移动相机来拟合。这个阈值是工程保护，不是已验收精度标准。

本次罐底部横向修正约 2.8 mm、碗约 16.1 mm；相对 Astra 标记的重投影残差分别为 1.16/2.37 px、2.92/4.30 px。这只是对模型标记的拟合，不是对独立标注的误差。局部原点为底部轴心，+Z 沿支撑法向，初始直立接触是假设；轴对称形状的 yaw 固定为约定值，未恢复包装正面朝向。

原外参是 `T_cv_camera_from_world`，OpenCV 相机坐标为右/下/前。Blender 相机局部为右/上/后，因此：

```text
T_world_from_blender_camera = inverse(T_cv_camera_from_world) × diag(1, -1, -1, 1)
```

内参转换保留焦距、主点和像素纵横比。实际 Blender `world_to_camera_view` 对每机位九个已知点的测试最大差异约 0.000060/0.000040 px，说明转换代码一致；不能据此证明原数据标定准确。

## 为什么初版没有纹理？原方法有吗？

初版使用简单整体颜色、粗糙度和中性灯光，是几何预览的实现选择；M4 规划不要求最终没有纹理。罐子的包装图案、碗的半透明光学效果、台面/背景纹理没有在这个默认分支恢复。M5 不能把整张图的颜色差异直接当作几何错误，应分别检查轮廓、布局、遮挡和外观。

原 AR2S 当前调用 SAM 3D 的包装器设置 `with_texture_baking=False`、`use_vertex_color=True`，生成带**逐顶点颜色**的 GLB，不是默认烘焙 UV 贴图。MuJoCo 直接渲染路径对 GLB 顶点 RGB 求平均作为单色；彩色 USD 导出器则从视觉网格读回逐顶点颜色，写为 `displayColor` 并接入材质。几何修正代码保留顶点顺序，以免颜色错位。见 `third_party/sam-3d-objects/notebook/inference.py:101`、`ar2s/agents_sysid/scene_config.py:56` 和 `ar2s/droid_sim/usd_exporter.py:132`。这描述当前代码，不代表所有 SAM 3D 可选设置或所有渲染路径都相同。

## 可选：Astra + 工具生成彩色网格

按用户“试试”的要求，新增 `colorize_scene`，程序把可见网格顶点投影回实拍采样颜色。初版额外请求 Astra 标出取色区域；用户指出不准且漏掉罐盖后，当前推荐复用已有 M3 完整物体轮廓，不再重复调用模型。没有让模型逐顶点猜 RGB，也没有用后续运动帧直接给初始几何贴色。

当前默认按最大边长 2 mm 加密全部重建对象，独立于取色 mask；历史方式是仅对可取色对象执行 SIMPLE 三级细分，可用 `--density-mode legacy-simple` 重放。两种方式都不平滑或位移原表面，保持尺寸、位姿及相机。对每个顶点检查正深度、图像范围、表面朝向、保守区域 mask 和场景射线遮挡；多个视角都合格时选更正对表面的机位。旧 M4 区域使用 2 px 腐蚀；复用 M3 时继承其 3 px 腐蚀。金属罐盖的观测颜色允许进入外观预览，不能仅因反光便把整个盖子去掉。Astra 的区域仍是粗分割，配准和选区错误仍可能把错误颜色带上网格。

采样得到的 sRGB 转为线性 RGB，存入 Blender 的 `observed_color` 顶点属性；`color_source_view` 记录来源机位，0 表示未观察。OBJ 以 `v x y z r g b` 扩展导出颜色，兼容性依赖读取器，完整属性以 `.blend` 为准。这是顶点颜色，尚未做 UV 展开/贴图烘焙。

实拍颜色已经包含原光照，因此彩色分支使用无光照颜色预览，避免再把同一明暗重复着色；它不是恢复了物理反照率、反射或透明材质。未知/背面保留底色，不算观察到的纹理。半透明碗不从透射背景取色；现在可通过 `--material-plan` 指定带色透射材质。其颜色、透射权重、粗糙度和折射率明确标为假设，不能宣称恢复了实测物理材质。

初版罐有 64,514 个细分顶点，其中 5,074 个得到实拍颜色，顶点覆盖 7.9%，近似表面覆盖 31.9%。复用 M3 后，网格密度不变，25,294 个顶点获得颜色，近似表面覆盖增至 50.4%，平面罐盖约 86.1%。两者不同是因为细分顶点分布不均，不能把顶点比例当成表面积比例。碗覆盖为 0。颜色已经写入网格，但包装文字的准确性、两机位接缝和对齐质量仍待人工/后续视觉检查。

颜色实验保存 `color_regions.json`、区域叠图、mask、`appearance_report.json`、逐顶点来源 NPZ、彩色 OBJ/Blend 及三联图。三联图依次为实拍、原纯色几何、投影彩色网格；`*_beverage_can_detail.jpg` 为三倍放大的局部对照，不增加原图细节。

## 运行与重放

本机独立 Blender 4.5.3 LTS 位于 `/Data/agentic_real2sim_xichen6/tools/blender-4.5.3-linux-x64/blender`。环境通过官方 Linux 包准备，没有改原 AR2S 环境；可使用自己的可执行路径或 `BLENDER_BIN`。Python 使用已有 droid-prep 依赖。

```bash
python -m ar2s.astra63.scene_builder \
  --blender /path/to/blender \
  --output outputs/astra63_droid_checkpoint1/astra/cp1_m4_new_run
```

默认一次 `gpt-6.3-astra` 调用，18 张原分辨率 JPEG；输出预算 128,000，不设置 reasoning effort，不自动重试或换模型。模型负责方案，几何工具/Blender 执行。超过客户端请求体预算时明确失败。

不调用模型，重放保存的建模方案：

```bash
python -m ar2s.astra63.scene_builder \
  --plan-file samples/droid_one_rpl/cp1_m4_scene/build_plan.json \
  --blender /path/to/blender \
  --output outputs/astra63_droid_checkpoint1/astra/cp1_m4_rebuilt
```

`--plan-file` 也允许显式修改的方案，仍需通过尺寸/引用校验，不改变 M3 输入。Blender 脚本包含 `build_object`、`place_object`、`apply_edit` 操作，位姿/颜色操作不重建对象网格；当前 CLI 每次输出独立候选，M5 自动选择和调度局部修改现由独立的 [refinement](refinement.md) 实现，M4 提供局部执行器。

```bash
python -m ar2s.astra63.colorize_scene \
  --candidate outputs/astra63_droid_checkpoint1/astra/cp1_m4_rebuilt/scene_candidate.json \
  --blender /path/to/blender \
  --measurement-regions samples/droid_one_rpl/cp1_m4_scene/appearance_m3_masks/region_inputs/regions.json \
  --material-plan samples/droid_one_rpl/cp1_m4_scene/appearance_materials.json \
  --density-mode max-edge --max-edge-mm 2 --max-faces-per-object 500000 \
  --output outputs/astra63_droid_checkpoint1/astra/cp1_m4_color_new
```

推荐的 `--measurement-regions` 校验源图哈希、眼别、帧号、时间、像素映射并继承原 M3 腐蚀参数，无需模型调用。这里复用早期 OpenCV 诊断分支的模型粗轮廓；当前默认 astra-direct 分支本身没有 mask，也没有借用原 AR2S 的 SAM。用 `--regions-file <已有 color_regions.json>` 按旧 M4 2 px 规则重放区域；需要新标注时必须显式指定 `--annotate-regions`，一次调用只看两个初始左图。这三个参数互斥。此首版颜色入口绑定本仓库的 droid_one_rpl 固定 M2/M3 输入，并检查候选身份和标定；不是任意 episode 的通用上色入口。

输出目录必须新建。错误保留日志和已有证据，不覆盖历史。网格/场景、渲染和解码图片是可生成文件；样例保留给下游的 `scene_candidate.json`、建模/取色方案和原始调用证据。`.blend`/OBJ 的重放不保证文件字节一致（可含元数据）；本次 OBJ 和位置结果一致，两机位渲染像素一致。

M4 不创建机器人资产，不做 MuJoCo 碰撞分解、质量/惯量/摩擦，也没有静态背景重建；M5 修正循环由独立模块负责。

## 问答：更密的顶点能改善写实感吗？为什么复用 mask？

更密的顶点只能改善颜色插值的采样分辨率，不能纠正错误 mask、尺寸/位姿误差或投影接缝。历史 SIMPLE 版本虽有约 6.45 万顶点，但中间 8.58 cm 直筒沿竖直方向只有 8 段，环向却有 768 个顶点，分布很不均。总顶点数不能代表各方向的颜色采样密度；对此处加密有实际意义。原图中的罐仅几十像素宽，继续加密也不能凭空增加图像没有记录的细节。

处理顺序应为：复用并核查同一对象/同一帧的完整物体 mask → 核对两视角几何轮廓/位姿与投影 → 检查取色覆盖和接缝 → 必要时切换 UV 图像纹理，独立控制纹理分辨率。UV 不需要把颜色分辨率绑定到网格密度，但也不能恢复输入没有记录的细节。若要在新光照下写实渲染，还需估计反照率、金属度、粗糙度等；当前无光照预览只是投影观测颜色。

用户指出 color mask 不对后，检查发现早期 M3 的罐子选区明确包含罐顶、轮缘和罐身，两个初始原图与 M4 哈希一致。于是直接复用其 3 px 腐蚀后的物体 mask，输出与原 mask 逐像素一致。**不能复用的是有效深度点 mask**：罐盖即使双目深度无效，也可能有可用的外观观测。透明碗仍不能把透射背景当作材质颜色。

复用消除了重复标注造成的不一致，不保证原 mask 就正确。颜色覆盖不是准确率。罐盖现在有颜色，但几何仍是平面封顶，拉环等没有真实厚度/凹槽。局部 mask 对照见 sample 的 `appearance_m3_masks/renders/*_beverage_can_mask_detail.jpg`，外观三联图见同目录 `*_beverage_can_detail.jpg`；都需要继续视觉复核。

## 通用视觉网格加密：不依赖对象类别或 mask

`mesh_density.py` 只依赖 numpy。Blender 将输入网格按实际 loop triangles 三角化，再对超过阈值的共享边统一插入中点。相邻三角面用对应的细分模板接合，避免裂缝；两条边被切分时选择较短的剩余对角线。新顶点始终位于原三角面表面，不做平滑、位移或新的形状推断。长度按对象变换后的世界米制计算，不忽略对象缩放。

作用于候选中全部重建对象，涵盖外壁、内壁、罐盖、底面和口沿，独立于物体是否能直接投影取色。局部支撑片不在这次加密范围。输入与输出检查封闭材料体积、尺寸、朝向、碗口与内底；输出仍是视觉网格，不能直接当成 MuJoCo 碰撞网格。

配置：`--density-mode max-edge`（默认），`--max-edge-mm 2`，`--max-faces-per-object 500000`。每物体预算以三角面数计算，若下一整轮会超预算则保留当前有效网格，报告 `target_met=false`、剩余长边数及实际最大边长，不假装已经达到请求密度。`scene_candidate.json.mesh_density` 和 `density_report.json` 保存配置与检查结果；后者是可重建缓存。历史 `legacy-simple` 保留旧的“有 mask 才细分三级”行为，仅用于复现对照。

`appearance_materials.json` 是独立可跟踪的材质计划。当前碗使用浅灰绿色调（沿用原预览线性 RGB 0.82/0.85/0.84）、透射权重 0.65、粗糙度 0.3、IOR 1.47。这些是初始化假设，不是 Astra 新估计或测量。Blender Principled BSDF 用真实透射路径，Alpha 保持 1，避免用镂空冒充透光。该对象不使用投影背景取色，材质色调写入 OBJ RGB；完整透射属性存于 `.blend` 和候选 JSON，OBJ RGB 本身无法表示折射。透明材质分支使用 64 个 Cycles samples 与 8 次 transmission bounces。

在当前未恢复背景和真实环境照明的情况下，碗透过的是简化场景，不能期待与实拍完全一致。壁厚、粗糙度、折射率也影响效果，需要后续视觉调整。参数加在 Astra 可选路径，不改变原 AR2S 的 SAM 3D、USD 或 MuJoCo 实现。

后续 M5 已实现并完成本条样例的一次碗形修正，随后因证据不足停止，详见 [M5 模块](refinement.md)及 [M5 样例](../../samples/droid_one_rpl/cp1_m5_refinement/README.md)。M4 的历史候选和本页实验数值保持为各自运行记录。
