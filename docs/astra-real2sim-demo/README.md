# Astra × Agentic Real2Sim：从真实操作到物理回放

[![最终 real / sim：左为实拍，右为 c008 仿真](assets/poster_ext1.jpg)](assets/final_ext1.mp4)

**[▶ 播放最终 real / sim 视频](assets/final_ext1.mp4)** · [第二机位](assets/final_ext2.mp4) · [打开完整图文介绍](index.html)

用 DROID 的一条“把罐子放进透明碗”记录，展示 Astra 如何读图、提出建模方案，并根据仿真反馈逐轮修正场景。视频左侧是实拍，右侧是最终选定的 c008。仿真执行原机器人命令，罐子稳定夹持约 **8.72 秒**，随后释放并静止在碗内。

## 整个过程，一张图

![Astra 实现可选 Agentic Real2Sim 路径的六阶段流程](assets/pipeline.png)

[流程图 PNG](assets/pipeline.png) · [可缩放 SVG](assets/pipeline.svg)

## 通过这个样例看六个阶段

| 阶段 | 做了什么 | 交出什么 |
| --- | --- | --- |
| **1. 整理真实观测** | 解码两个外部双目相机的 SVO，拆分左右眼，把图像与机器人状态/命令按时间对应。使用已有 ZED 标定与 PointWorld 外参。 | 带时间、机位、标定和来源的观测包。 |
| **2. Astra 理解与估尺** | 识别罐、透明碗、台面及抓取任务；看 8 个时刻的双目图像，提出尺寸候选，程序筛选并取中位数。 | 对象、支撑关系、初始状态和尺寸估计。罐高约 10.4 cm、直径 5.7 cm；碗外径约 19.8 cm。 |
| **3. Astra 方案 + Blender 建模** | Astra 给出参数化形状；程序与 Blender 建立罐和带内腔的碗，从实拍投影取色。双视角渲染后再审阅，本例局部修正了碗下部形状。 | 带尺寸、颜色、初始位姿和相机的三维场景包。 |
| **4. MuJoCo 装配与首次回放** | 为网格增加碰撞体、质量、惯量及接触参数，接入已有 **Panda + Robotiq 2F-85** 模型，按原记录命令执行完整 20.475 秒动作。 | 实际模拟状态、接触日志和 real / sim 对照。本例最初未稳定抓起。 |
| **5. 静态背景与 CP2 基线** | Astra 标注前景排除区域，程序结合多帧、双目深度和修补重建静态视觉背景，与同一首次回放状态合成。 | 带背景的 real / sim 和首次失败诊断；背景仅显示，原物理基线保留。 |
| **6. CP3 参数辨识与 Astra 闭环** | 先比较 5 组摩擦，均未稳定抓起，暂取 0.75 倍；再固定工作摩擦，Astra 根据画面、接触、相对姿态、实际闭合及全部历史提议场景平移，程序逐候选从头回放。 | 9 次新回放后，按完整任务验收选用 c008：整体平移 **[−7, −7, +3] mm**。 |

前 3 组对应 **CP1：初始场景构建**；第 4～5 组对应 **CP2：完整场景与首次动态回放**；第 6 组对应 **CP3：反馈驱动的物理与抓取校正**（CP3-M1 参数辨识、CP3-M2 抓取对齐）。机械臂使用提供的模型；标定使用已有数据。桌面纹理等静态背景只参与显示，实体支撑另有碰撞几何。

## Astra 的“agentic”作用在哪里？

它既提出结构化建模方案，也在工具执行之后根据结果改变下一步实验。例如，第一轮 [−10, −8, 0] mm 已出现稳定抓起；回调到 [−7, −6, 0] mm 后，搬运中的漂移变大。Astra 随后回到先前较好的候选，改试高度，并逐步缩小步长。

```text
观测与历史 → Astra 提议 → 程序校验 → 工具执行 / 完整回放
    ↑                                      ↓
    └──────── 画面、接触、姿态与任务证据 ────────┘
```

Astra 负责理解和提议；Blender/几何程序负责生成网格、颜色和渲染；MuJoCo 负责实际碰撞与动力学。程序固定单位、时钟、边界和评分并保存历史。CP3-M2 中机器人命令和工作摩擦保持不变，调整的是罐、碗和支撑相对机器人的摆放。

## 怎样判断结果够好？

先检查完整执行、真实对齐、持续稳定夹持，以及释放后是否在碗内静止；通过后再比较图像误差，并慢放检查入碗阶段。用户观看完整视频后，选择规则修正为任务验收优先，正式选定 c008。

这是**单条 episode 的仿真演示**。尺寸、质量和摩擦仍含建模假设；背景部分区域经过修补；c008 尚无单独的保留验证或新 episode / 真机验证。这里的候选试验数量不能当作机器人成功率。

## 分享与来源

- 展示版：[index.html](index.html)，开头为最终双栏视频，支持切换机位、抓起跳转和入碗慢放。
- [完整介绍包](astra-real2sim-demo.zip)：解压后直接打开 `index.html`，媒体都在包内；也可用静态服务器打开。
- 数据：[DROID](https://droid-dataset.github.io/) 的公开 raw episode `RPL+32cba90c+2023-11-30-20h-49m-27s`；外参来自 [PointWorld-DROID](https://huggingface.co/datasets/nvidia/PointWorld-DROID)。本样例不代表已获得作者的 Droid-500 划分。
- 本页介绍原 [Agentic Real2Sim](https://agentic-real2sim.github.io/) 仓库新增的可选 Astra 路径。本地实际请求/返回模型名为 `gpt-6.3-astra`，原方法保留。
- [来源清单](sources.json)保存图片/视频/结果文件的哈希。本页没有增加模型调用或物理回放，只裁剪、标注和编排已有结果。

## 在仓库中重建展示文件

文字、HTML、流程图和小型插图作为文档保存；MP4 与 ZIP 是可从固定缓存重建的展示产物，Git 忽略。本机已经生成完整媒体和分享包。

```bash
# 需要对应样例缓存，以及 OpenCV / Pillow / ffmpeg
/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python docs/astra-real2sim-demo/build.py
# 仅修改流程图时，可跳过媒体重建：build.py --figure-only
# 需要 Playwright + Chrome；导出 PNG，并检查 SVG 文字边界
node docs/astra-real2sim-demo/render_figure.cjs
# 将页面和媒体一起打包
/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python docs/astra-real2sim-demo/build.py --package
python -m http.server 8776 --bind 127.0.0.1 --directory docs/astra-real2sim-demo
```

`CP2_PLAYWRIGHT_MODULE` 可指向本机 Playwright 模块，`CP2_CHROME_PATH` 可指定 Chrome。重建需要仓库，查看分享包无需仓库。更详细的技术证据见 [样例结果](../../samples/droid_one_rpl/cp3_m2_grasp_alignment/README.md)。
