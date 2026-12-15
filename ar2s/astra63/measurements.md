# CP1-M3：米制测量候选与 Astra 直接预测实验

CP1-M3 对应检查点 1 规划中的步骤 4。按用户“先用这种方法”的选择，当前默认采用 **Astra 直接预测深度和米制尺寸**，并进一步使用多个时刻来估计不随动作变化的尺寸/形状。输出供 M4 作为建模初始参数，明确标记 `estimated_pending_validation`，不当作独立测量真值。先实现的区域选择/OpenCV 几何路径保留为显式可选检查。

原 AR2S 默认流程、SAM 3/FoundationStereo/SAM 3D 和原尺度估计代码均保留。新增入口位于 `ar2s.astra63`，独立记录输出、配置和证据。

## 当前默认：逐时刻估计、证据筛选、尺寸中位数

`--method astra-direct --dimension-mode per-time` 为当前默认。沿用 M1 的 8 个时间组，每组两机位各左右眼 **4 张图**，分别发起一次请求；共 8 次请求、32 张图。每次只看到本时刻的图片、已有标定和对象 ID/标签，不收到其他时刻图片、上次估计或期望共识。两机位配对沿用 M1 的 `selected_pairs`，不是自行按相同帧号假定同步。各组仍保留实际时间差。

相较下面的历史联合方案，后续时刻也补充右眼，以便每个时刻都有自己的米制双目线索。PNG 保存解码证据，发送原分辨率 JPEG quality 90；每个请求单独受 4.8 MB 限制。默认每次请求的输出预算仍为 128,000，未设置 reasoning effort；无自动重试。任一调用/契约失败即保留已完成文件并停止，不把失败时刻静默当成无效尺寸。

```mermaid
flowchart TD
  I[M1 的 8 个时间组 + 标定 + M2 对象] --> F[每组单独调用 Astra\n两机位各左右眼，共4张]
  F --> E[按对象、按尺寸输出估计\n可见证据 / 引用 / 遮挡与未知原因]
  E --> Q[程序排除未知、证据不足、仅外观先验]
  Q --> K{初始时刻该尺寸合格?}
  K -->|是| T[保留相对差异严格小于15%的候选]
  K -->|否| A[保留其余所有合格候选]
  T --> M[逐尺寸取中位数\n记录原值、保留数、范围和拒绝理由]
  A --> M
  F --> P[仅初始时刻的中心、平面和稀疏深度]
  M --> O[measurements.json]
  P --> O
```

**借用的是原方法的稳健聚合思路，不是它的有效深度点检查。** 原方法对各帧的统一网格尺度筛选；这里分别对高度、外径、口内径、内腔深度筛选。Astra 每项报告 `sufficient/occluded/ambiguous/not_visible/not_applicable`，说明可见边界、标定约束和观测引用。程序只有在值有效、证据标为 `sufficient` 且依据不是 `appearance_prior/unknown` 时才准入。这仍是模型对证据的判断，没有真实 mask、有效深度点数或独立准确性验证。

初始时间组作为固定参考，不按本轮数值挑最接近共识的一帧。有合格参考时，按 `abs(value-reference)/reference < 0.15` 筛选；否则只取合格候选中位数。阈值作用于每个尺寸，罐高被遮挡不妨碍该帧直径可能合格。没有合格值时输出 null；只剩 1–2 个时刻仍保存估计，但标记 `limited_evidence`，至少 3 个才标 `consensus_estimate`。这两个状态均不表示准确性验收通过。

初始参考本身可能错，此时会排除正确的后续估计；中位数也无法消除所有帧共同的系统误差。独立请求避免直接互相抄数，但不是统计独立误差。`dimension_aggregation.json` 保存所有原始数值、参考、合格与保留数量、范围、相对差异和拒绝原因，供后续渲染核查。形状文字逐时刻保留，不把“圆柱/旋转体”这样的类别取中位数；位置、平面、深度只用初始时刻。

```bash
python -m ar2s.astra63.measurements \
  --stereo-calibration outputs/astra63_droid_checkpoint1/astra/cp1_m3_calibration/rectified_stereo.json \
  --output outputs/astra63_droid_checkpoint1/astra/cp1_m3_astra_consensus_new_run \
  --timeout 300
```

输出 `method=astra_direct_consensus`。每个 `pair_00*/` 保存四张眼图、来源/发送索引、`prediction.json` 和 `model_call/`；顶层保存 `dimension_aggregation.json`、`measurements.json`、`summary.md`、验证与校验记录。`--initial-only` 只跑固定初始组，单时刻结果不会标成多时刻共识。`--dimension-mode joint` 保留下面的历史联合方案；`--prediction-run` 显式采用已有单时刻实验，也不会声称做过逐时刻聚合。

本条 episode 已运行完成，并整理到 [samples/droid_one_rpl/cp1_m3_measurements](../../samples/droid_one_rpl/cp1_m3_measurements/README.md)。罐高中位数 10.4 cm（保留 4/8 时刻）、罐径 5.7 cm（7/8）、碗外径 19.8 cm（8/8）；碗高/口内径/内腔深度证据不足，输出 null。本轮没有合格候选因 15% 阈值被排除。样例跟踪下游 `measurements.json` 和原始调用/输入证据；实际输入 JPEG、解析后的 prediction、筛选明细、摘要和 PNG 均为忽略的本地缓存。

离线恢复命令为 `python -m ar2s.astra63.restore_measurements`。它只用已有响应、标定与视频，复用 `build_consensus_outputs` 后处理，重建全部 76 个派生产物并逐项对照历史哈希；已跟踪的 `measurements.json` 必须保持一致。没有 API 调用，不需要已有 outputs 或 full 归档；所有结果先在临时目录验证，再补齐缺失缓存，现有文件冲突时不覆盖。原始响应、原请求、运行与校验记录不靠重新执行来伪造。解码/JPEG 编码环境不匹配导致字节不同会明确报错。

## 历史联合模式：一次看多时刻，直接给一个尺寸答案

```mermaid
flowchart TD
  M2[M2 对象/初始时刻规格] --> A[Astra 直接预测]
  I[第0帧：两机位各左右眼，共4张原图] --> A
  C[内参、米制基线、外参] --> A
  S[额外7个时刻：两机位左眼，共14张原图\n仅补充不随时间变化的尺寸/形状] --> A
  A --> P[prediction.json\n尺寸、形状解释、初始中心、稀疏深度、未知项]
  P --> V[程序校验数值和引用\n保留模型估计来源]
  V --> O[measurements.json\nM4建模初始参数，后续需验证]
```

默认直接路径不要求先粗分割、计算深度或运行 FoundationStereo/SGBM。OpenCV 仅用于解码原视频并保存图片，没有在后台替模型求深度。相机参数来自数据和已核对的 SDK 校正标定。

```bash
python -m ar2s.astra63.measurements \
  --dimension-mode joint \
  --stereo-calibration outputs/astra63_droid_checkpoint1/astra/cp1_m3_calibration/rectified_stereo.json \
  --output outputs/astra63_droid_checkpoint1/astra/cp1_m3_astra_new_run \
  --timeout 300
```

此处指显式 `--dimension-mode joint`；模型为 `gpt-6.3-astra`，输出预算 128,000，没有设置 reasoning effort。联合模式调用一次模型，额外时刻不会导致自动多轮调用。`--initial-only` 用于只看初始时刻的消融对照。

本样例 M1 选了 0、40、81、121、162、202、242、283，共 8 个时刻。初始第 0 帧发送两机位左右眼 4 张；其余七个时刻各发两机位左眼，共 14 张；总计 **18 张原分辨率图片**。额外图片保存为 `shape_*.png`，索引 `shape_inputs.json` 标记 `initial_pose_evidence=false`。有实际采集时间，不使用视频播放时间替代。

后续帧只能帮助看清罐身、口沿、容器侧壁等结构，估计不随动作改变的尺寸。输出的物体初始中心、支撑平面及稀疏像素深度仍对应 M2 的第 0 帧目标。程序拒绝将后续观测 ID 用作初始深度探针；数值是否仍受后续位置误导，需要投影/渲染继续核对，不能仅凭 ID 正确就视为语义验证通过。

### 图片实际如何发送？

保留解码所得 PNG 作为来源证据；API 发送原分辨率 1280×720 的 JPEG（quality=90），不裁剪、不缩放，因此像素坐标保持一致，但 JPEG 像素值存在有损压缩。`sent_images.json` 同时记录来源 PNG、发送 JPEG 的哈希及编码方式；`image_inputs.json` 记录初始四张，`shape_inputs.json` 记录额外十四张。

这台机器的本地代理有约 5,000,000 字节的请求体限制，超过后会删除最早的图片。首次 18 张 PNG 请求触发了这个问题，模型没有看到初始图，结果被 M3 校验拒绝，未采用。客户端现在先检查完整编码请求体，超过 4,800,000 字节直接报错，不静默删图。成功的多时刻请求为 3,011,994 字节，含全部 18 张 JPEG；证据见 `model_call/request_transport.json`。这个字节限制与 `max_output_tokens=128000` 无关。

### 本条 episode 的多时刻结果

历史联合模式候选目录：`outputs/astra63_droid_checkpoint1/astra/cp1_m3_astra_multitime_run02/`；这些旧结果没有逐时刻筛选，不应回填为聚合结果。

| 尺寸（cm） | 单时刻预测 | 8 时刻预测 |
| --- | ---: | ---: |
| 罐高 | 10.3 | 10.1 |
| 罐外径 | 5.7 | 5.7 |
| 碗高 | 9.4 | 9.2 |
| 碗外径 | 20.1 | 19.8 |
| 碗口内径 | 19.0 | 18.9 |
| 碗内腔深度 | 未知 | 未知 |

模型引用后续帧来支持罐子的圆柱主体、碗的开口向上及上宽下窄的形状假设。这是自然语言形状描述，还没有生成网格。罐初始中心从 `[0.462, 0.086, -0.035]` 变为 `[0.460, 0.044, -0.035]` 米，变化约 4.2 cm，后续需投影核对。尺寸接近不证明准确性提高；两次调用还存在 PNG/JPEG 编码、提示和探针选择差异，不是仅改变时刻数量的严格消融实验。

联合模式输出的 `measurements.json` 使用 `method=astra_direct`，对象含 `dimensions_m`、初始中心、估计依据及不确定性；同时保留支撑平面、稀疏深度、形状解释和假设。未知值保持 null；`mesh_scale` 为 null，因为没有参考网格；朝向仍未求解。它不生成稠密深度、网格或 MuJoCo 对象。

也支持 `--prediction-run <成功的 direct_metric_probe 目录>`，将已完成的单时刻实验规范化为 M3 输出，核对原图哈希、episode、初始时间、相机和对象范围，以及原回答未被修改。这是显式采用历史结果，不再调用模型；不会声称旧结果看过后来增加的图片。原始回答保留，探针 ID 与已记录的像素位置做确定性关联。

## 可选几何入口读什么、输出什么？

| 输入 | 用途 |
| --- | --- |
| `cp1_m2_scene_spec/scene_spec.json` 及其引用的理解/观测文件 | 固定对象 ID、范围、初始组和机位；核对 episode、时间及标定未改动 |
| prepared_episode 的双目 MP4 | 按 M2 初始帧号顺序解码，拆出原分辨率左右眼。本例仅两机位第 0 帧，共 4 张图，不计算整段视频 |
| 右眼标定补充 `rectified_stereo.json` | 从同一 SVO 和原 ZED 配置读取左右眼**校正后**内参，核对分辨率、基线、变换和视频身份 |
| Astra 模型/接口配置，或显式 `--regions` | Astra 标出初始左眼测量区域；已有区域可显式复用并记录来源 |

M1/M2 中的 `K_right=null` 保留原样。M3 的校准文件作为额外证据保存，不去覆盖固定输入。ZED `.conf` 中的原始镜头参数不能直接当成已校正 MP4 的内参；本例从同 SDK 读取后才确认左右眼校正 K 相同、畸变为零、基线匹配。

```mermaid
flowchart TD
  S[M2 SceneSpec + 初始双目图 + 补充标定] --> R[Astra 标出左眼物体和干净台面区域]
  S --> E[图像极线检查]
  E --> D[OpenCV SGBM 左右双向匹配]
  D --> F[左右一致性 / 纹理 / 深度范围过滤]
  R --> P[区域内有效像素反投影到世界坐标]
  F --> P
  P --> T[台面 RANSAC + SVD 平面拟合]
  P --> O[可见物体表面点和范围]
  T --> C[双机位支撑平面一致性检查]
  T --> M[measurements.json + 点云 / 深度 / 预览]
  O --> M
  C --> M
```

## 粗分割是什么，为什么需要，区域怎么用？

Astra 返回多边形顶点，坐标为原图像素 `[x,y]`：x 向右、y 向下，原点在左上角。物体沿可见外轮廓圈选；台面选几块不被物体/水槽遮挡的内部区域。对象 ID 沿用 M2，不能新增另一个罐子或把后续时刻混进初始测量。

程序将多边形转换成与左眼图等尺寸的布尔 mask。作用是把深度点归到对象上：罐子的点不能混入台面、杯子或水槽；台面的点也不能包含物体和水槽凹陷。

深度先由完整左右眼图匹配得到，再按左眼 mask 取对应像素的深度。右眼对应位置由双目匹配寻找，不能直接套用左眼 mask。在左眼像素 `(u,v)` 读取深度 `Z` 后：

```text
X = (u - cx) × Z / fx
Y = (v - cy) × Z / fy
p_camera = [X, Y, Z]
p_world = inverse(T_left_camera_from_world) × p_camera
```

这里 `Z` 是光轴方向深度，不是相机到点的欧氏距离。粗区域先向内腐蚀 3 像素，移除边缘混合点；台面区域再排除物体区域。点与源像素一起保存，便于查回图像。输出也保存原图上的区域轮廓，仍需独立核查 Astra 是否圈对位置。

粗区域圈大可能混入背景，圈小会漏掉物体边缘。所以首版只报告 **可见点的世界坐标范围、到支撑平面的距离分布**，不会把这些范围写成完整物体的高度/直径。`full_dimensions_m` 和 `T_world_from_object` 明确为 null；准确轮廓、形状约束和注册仍需后续工作。

## 深度和几何检查怎么做？

1. 核对原始文件/图片哈希、M2 与 M1 的 episode/帧号/时间/标定一致，以及校正后的左右内参、畸变、基线和变换。拒绝把任意两个外部机位当成同一台双目相机的左右眼。
2. SIFT 双向描述子匹配，再拟合**一般基础矩阵**去除错配；未预先强制“同一行”。随后要求至少 20 个几何内点、内点占比 ≥60%、垂直残差中位数 <0.75 px、p90 <2 px、正视差比例 >80%。垂直错位的合成图仍必须失败。原始残差分布保留。
3. OpenCV `StereoSGBM`，视差搜索 256、块宽 7；左右各计算一遍。要求左右一致性误差 ≤1 px、局部灰度标准差 ≥2、深度在 0.25–4 m。采用 `Z=fx×baseline/(disparity−(cx_left−cx_right))`，无效点置 NaN，不插值补满。
4. 台面拟合使用 RANSAC 及 SVD，至少 100 点，内点比例 ≥55%，距离阈值 8 mm；拒绝点几乎共线的退化情况。法向朝观察相机一侧，但没有把它当作独立测得的重力方向。
5. 两机位都有平面候选时，检查法向夹角 ≤5°、两质心到另一平面的距离 ≤2 cm。阈值是本次诊断配置，不是已验收的任务精度。缺少任一平面就报告 insufficient_data，不强行融合。

输出 `depth_sensitivity_m_per_disparity_px` 是 `Z²/(fx×baseline)`：视差误差 1 px 引起的深度一阶变化量，不是统计置信区间。单机位、单帧多点也不是数千次独立测量。

半透明/镜面或材质未知的对象即使有有效视差，也标为 `untrusted_surface_depth`：匹配可能来自透射背景或反射，无法证明点落在碗壁。内腔深度、壁厚、隐藏底部保留未知。

## 为什么先用 OpenCV？原方案如何测尺寸？

这是首版的工程选择：现有隔离环境已具备 OpenCV，没有 FoundationStereo 权重及其运行环境，因此先运行轻量、可检查的几何实现。它不是 B 路线的必要条件，也没有证据证明其质量等价于 FoundationStereo。白色台面、透明碗已暴露其局限；是否引入 FoundationStereo 或其他深度方法，应作为明确的 backend 实验，而不能在记录中悄悄替换。

原方法的核心是**恢复已有网格的尺度**：

```text
FoundationStereo 深度 + SAM 3 mask → 物体米制点云 → 去除统计离群点
SAM 3D 网格 → 采样网格表面点
scale = 米制点云轴对齐包围盒对角线 / 网格采样点包围盒对角线
```

对应 [compute_mesh_scale.py](../../third_party/FoundationStereo/scripts/compute_mesh_scale.py)；深度点范围 0.01–5 m，至少 50 点，统计去噪使用 20 邻居、std_ratio=2。该阶段没有先用 ICP 把形状旋转对齐；它用包围盒对角线比近似恢复统一尺度。

[mesh_scale toolkit](../agents_visual/_toolkit/mesh_scale.py) 收集各帧尺度。如果关键帧尺度可用，保留与它相差 <15% 的帧，再取中位数；否则退回所有帧中位数。最后广播为 `(s,s,s)`。这不是逐一测出罐高、直径、碗壁厚；遮挡、mask 错误、深度错误、形状/方向差异都会影响比例。[scale_critic](../agents_visual/skills/scale_critic.py) 是数值稳定性警告，当前始终 accept，不是严格准确性验收。

我们这条直接建模路线目前没有 SAM 3D 参考网格，因此不能原样使用这个 `mesh_scale` 定义。M3 应提供米制几何约束，M4 才据此建模。

## 如何运行？

第一次补充右眼校正参数，需要已有 ZED 环境；只读打开同一来源数据，并将 `.conf` 复制到临时目录给 SDK 使用：

```bash
/Data/agentic_real2sim_xichen6/setup/run-droid-prep \
  -m ar2s.astra63.stereo_calibration \
  --output outputs/astra63_droid_checkpoint1/astra/cp1_m3_calibration_new/rectified_stereo.json
```

可选 OpenCV 几何路径不需要 SDK，只需 M1/M2 依赖及 OpenCV，必须显式选择：

```bash
python -m ar2s.astra63.measurements \
  --method opencv-sgbm \
  --scene-spec samples/droid_one_rpl/cp1_m2_scene_spec/scene_spec.json \
  --stereo-calibration outputs/astra63_droid_checkpoint1/astra/cp1_m3_calibration/rectified_stereo.json \
  --output outputs/astra63_droid_checkpoint1/astra/cp1_m3_new_run
```

当前机器使用 `/Data/agentic_real2sim_xichen6/envs/droid-prep/bin/python`。默认专属模型 `gpt-6.3-astra`、128,000 输出预算、240 秒读取超时；一次区域选择请求，无自动重试/模型替换，不设置 reasoning effort。`--regions <已有 regions.json>` 显式复用区域，记录输入路径和哈希，不计作新的模型调用。复用时应保持相同图片、对象和时刻。

输出目录必须新建且在输入目录之外。接口/结构错误返回失败并保存已有证据；几何不足属于有效的“不足”结果，不等于任务验收成功。

| 产物 | 内容 |
| --- | --- |
| `measurements.json`、`summary.md` | 分机位测量候选、平面、可见点范围、未测字段与状态 |
| `image_inputs.json`、4 张 PNG | 本次使用的完整眼图、帧号/时间、哈希；来自 prepared MP4，与 M1 原眼图像素一致 |
| `regions.json`、`*_mask.png`、`*_regions_overlay.jpg` | Astra 二维选区、实际腐蚀后的 mask、可读叠图 |
| `region_call/` 或 `region_source.json` | 精确提示/图片身份/响应，或者显式复用记录 |
| `*_epipolar.json`、`*_stereo.npz` | 校正检查、视差、深度、有效点掩码、左右误差和深度敏感度 |
| `*_points.npz`、`*_depth_preview.jpg` | 区域点云与源像素、深度预览（无效点为黑色） |
| `run.json`、`validation.json`、`SHA256SUMS` | 代码/输入哈希、几何配置、运行状态、检查边界及产物校验值 |

## 能否直接让 Astra 预测深度、尺度？

这是在默认切换前先完成的受控实验，结果支持继续探索这条路径。入口 `direct_metric_probe` 使用同一初始时刻的四张原图、完整标定、M2 对象说明及 18 个指定左眼像素，不运行深度工具，也不把已有深度/点云/尺寸发送给模型。

像素探针仅按已保存区域的行四分位数及所在行前景像素中位数选取，没有按深度有效性筛选。因此有的探针没有可靠几何对照值，不能事后只保留容易成功的点。

让 Astra 直接给出每个探针的光轴深度（米）、主观范围，以及它认为找到的右眼对应点/视差；不知道就返回 null。对物体则预测高度、外径、容器口内径/内腔深度，标明是双目对应估计、标定几何估计、外观先验还是未知。请求中的公式只解释数值含义，没有工具在后台计算预测答案。

```bash
python -m ar2s.astra63.direct_metric_probe \
  --reference-run outputs/astra63_droid_checkpoint1/astra/cp1_m3_run02 \
  --stereo-calibration outputs/astra63_droid_checkpoint1/astra/cp1_m3_calibration/rectified_stereo.json \
  --output outputs/astra63_droid_checkpoint1/astra/cp1_m3_direct_astra_new_run
```

响应保存后，程序才读取已算好的 SGBM 深度，对同一像素做数值比较，并核对模型报告的视差是否满足深度公式。输出为 `prediction.json`、`comparison.json`、`summary.md`、精确调用/输入记录和校验表。

这项实验检验的是 **稀疏像素深度与对象米制尺寸预测**，不是直接生成整幅稠密深度图。没有尺寸真值或 SAM 3D 参考网格，不能把它解释为已经验证了尺寸准确性或原方法含义的 mesh_scale。与 SGBM 接近只是一种一致性线索，尤其碗的 SGBM 值也可能错误。

## 原方法用了多少个时刻？

原默认 `frame_step=1`、`max_frames=None`、`heavy_max_frames=None`，FoundationStereo 处理已保留的全体帧。本例若不额外限帧，每个所用机位有 284 帧。尺度脚本独立运行默认 20 帧，但正式 pipeline 的 `MeshScaleInput.num_frames=500`，因此本例最多扫描 284 帧。逐物体还需过滤缺 mask、无效/不足深度点、离群点，以及与关键帧尺度差超过约 15% 的帧，然后取中位数；实际保留多少帧需查看运行结果。当前未运行这条 episode 的原方法重建，不能将“最多 284”写成已使用帧数。

原方法通常按对象获胜的机位计算尺度，备用机位按需要启用，并非默认将两个机位所有帧都融合。我们的单时刻直接实验与原方法多帧统计输入条件不同；新增多时刻直接预测也没有等同于原算法的 284 帧全量处理。

## 验证命令

```bash
python -m unittest discover -s tests -p 'test_astra_*.py' -v
```

新增几何测试包含已知 1 m 深度的合成双目图、主点偏移修正、世界坐标变换、低纹理失败、垂直错位拒绝、错误标定拒绝、带离群点平面、双视角平面冲突、透明表面不升级为可靠尺寸、错误区域引用，以及原始眼图与 M1 像素一致。软件测试通过不代表本条样例的几何精度已验收。
