# CP2-M7：静态背景与动态回放合成

M7 把同一条 DROID 视频中的静态环境加入现有 real / sim 页面。它是 Astra 可选路径的独立扩展，不改原 AR2S，也不重新运行 M5 物理。

```mermaid
flowchart TD
  V[两机位原双目视频＋内外参/基线] --> F[各取8个时刻，左右眼缩至640×360]
  F --> A[Astra 标出机器人/罐/碗等前景]
  A --> R[审阅漏遮区域，保留补充 mask 和原始调用]
  F --> C[同机位多帧中值＋颜色稳定性筛选]
  R --> C
  F --> D[标定双目 SGBM＋左右一致性＋时间深度筛选]
  R --> D
  C --> G[观测背景/未知区域/仅显示用修补]
  D --> M[米制局部三角网格：CP1 世界坐标]
  G --> M
  M --> S[MuJoCo 仅显示背景；按机位选择表面]
  B[原M5保存状态＋M6时间轴＋彩色前景] --> S
  S --> O[两机位 real/sim 视频与HTML：合成/来源检查/原前景]
```

## 输入与输出

| 输入 | 用途 |
| --- | --- |
| `prepared_episode/*-stereo.mp4` | 原左右并排视频；左右眼各1280×720，分别缩小，禁止把不同机位按像素直接混合 |
| `cp1_m3_measurements/rectified_stereo.json` | 两眼内参、约0.12m基线、原视频校验值 |
| `cp2_m6_textured_review/textured_review.json` | 解析冻结的M5状态、M6映射、彩色前景及原M3相机/物理场景 |
| `annotations/` | 每帧前景多边形、实际发送图片哈希、原始Astra回答；补充mask独立保存 |
| `config.json` | 采样帧、mask扩张、深度/颜色可靠性门槛、网格步长和编码参数 |

输出 `background_package.json` 引用源合同和全部缓存哈希。`background_report.json` 记录观测覆盖、米制深度、跨机位差异、有限支撑对齐诊断和未验收项。`physics_invariants.json` 检查原有几何的碰撞参数、质量/惯量、关节、执行器、相机、状态布局等编译值。`render.json` 索引六路视频：两机位 × 三种模式。

`background/` 含各机位局部OBJ表面、PNG纹理/覆盖图、原图上的mask拼图和NPZ深度证据。NPZ中的 `observed` 表示通过多帧颜色门槛；`depth_valid` 表示通过双目和时间筛选，不能混为同一个覆盖率。网格按3像素采样，拒绝无观测单元和深度跳变，实际可遮挡面积还小于有效深度像素面积。

## 它具体怎么恢复背景？

每台固定相机取帧0、40、80、120、160、200、240、283。Astra 分别看8张左眼图，标出整个机器人、夹爪、罐、透明碗及可辨认的动态阴影。即使碗或机器人底座不动，也属于要移除的前景。多边形扩大8像素；补充的静态排除区域应用到该机位全部8帧。模型mask仍是候选，漏标会使残影进入背景。

遮掉前景后，至少两个时刻有观测且颜色MAD不超过12的像素才保留。SIFT静态特征的原始位移用于检查相机是否固定；不通过图像变形掩盖相机移动。深度由已标定双目SGBM计算，不是让Astra猜距离；检查极线、左右一致性、纹理、0.3～5m范围，以及至少两个时刻和4%相对MAD。无效深度保持缺失。

三角网格通过内参反投影，再按原外参转换到CP1世界坐标。两机位各有自己的局部表面；交叉投影仅作差异诊断，**尚未融合为共同的完整房间模型**，也未拟合完整台面/墙面平面或训练3DGS。只能用于原机位合成，不能宣称新视角可靠。

## 没有观测或深度的地方怎么办？

- 有颜色、没有可靠深度：放到相机前方8m的显示载体上。8m是人为显示位置，绝不是测量结果，无法提供正确的局部遮挡。
- 始终被遮挡或颜色不稳定：OpenCV Telea仅做图像修补。来源检查模式用紫色格子标出这些像素，绝不把修补结果转成有效深度。
- 永久遮挡区域没有真值可恢复；目前补全会出现模糊、拉伸、边界/阴影不连续。改善需要额外空场景观测或独立的几何/生成式补全实验。

静态背景加入MuJoCo世界体，质量0、碰撞位0。原有限台面仍负责碰撞，仅在背景模式隐藏其显示表面。按原M5每帧保存状态绘制机器人、罐和碗，逐帧核对对象/TCP位姿，不调用 `mj_step`。透明碗重新与新背景合成，但仍是alpha近似，不模拟折射。OBJ沿用标准UV和PNG `vflip=false`，避免重复翻转。

## 运行与恢复

本机使用 `/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python`。先恢复原CP1/CP2所需缓存。新目录构建：

```bash
MUJOCO_GL=egl python -m ar2s.astra63.static_background \
  --annotations samples/droid_one_rpl/cp2_m7_static_background/annotations/annotations.json \
  --supplemental-masks samples/droid_one_rpl/cp2_m7_static_background/annotations/supplemental/supplemental.json \
  --output outputs/astra63_droid_checkpoint2/my_background
```

新episode可用 `--annotate-output <新目录> --prepared <目录> --stereo <标定>` 显式请求Astra；实际入口仅支持本例的2560×720双目格式、两外部机位和640×360模型输入。补充mask是可选冻结输入，必须与保存的模型回答相符，其原始背景检查图会重新生成并核对发送哈希；不会静默修改首次标注。

```bash
MUJOCO_GL=egl python -m ar2s.astra63.static_background \
  --restore-cache samples/droid_one_rpl/cp2_m7_static_background/background_package.json
```

恢复只复用保存回答，新增模型调用和物理rollout均为0；先重建并比较所有资产哈希，再补缺失文件，拒绝覆盖已修改文件。渲染环境/源码改变导致不同哈希时停止。物理与时间轴合同不回写上游。

## 可选：纯 Astra 精细 mask

[原分辨率与局部裁剪候选](fine_masks/README.md)使用独立入口和样例目录，保留原粗mask包。通过同帧原图/旧mask/新mask及背景对照检查细化效果；不接入SAM，不改变原M5物理。
