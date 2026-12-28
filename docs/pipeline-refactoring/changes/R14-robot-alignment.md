# R14 · 机器人投影和实拍轮廓有多吻合？

2026-12-28 · [计划](../decisions.md#r14) · [暂停与续跑](../03-workflow.md#robot-alignment) · [检查点地图](../../astra-checkpoints.md) · 基线 `224599f`

**在 M4 预检之后、M5 动力学回放之前，先检查同一姿态在两路相机里的投影。** 如果实测关节角对应的夹爪已经偏离实拍，就有理由先查时间映射、标定和机器人几何。此时尚未执行抓取，调整接触或摩擦无法改变这组投影。

## 先看一次实测

**ext2 第 40 帧**的夹爪中心偏差最大，达到 **19.23 px**。左侧是实拍，中间是整体轮廓，右侧放大夹爪。青色来自实拍粗标注，黄色来自 MuJoCo。下图是便于在 Git 里查看的 JPEG，指标直接用掩膜计算。

![ext2 第 40 帧实拍、整体轮廓和夹爪局部](./R14-ext2-000040.jpg)

| 机位 | 视图数 | 整体 IoU | 整体边界距离 | 夹爪 IoU | 夹爪边界距离 | 夹爪中心偏差 |
|---|---:|---:|---:|---:|---:|---:|
| ext1 | 8 | 0.754 | 9.79 px | 0.638 | 4.44 px | 8.39 px |
| ext2 | 8 | 0.718 | 9.38 px | 0.569 | 4.68 px | 11.14 px |
| **合计** | **16** | **0.736** | **9.59 px** | **0.603** | **4.56 px** | **9.77 px** |

每个视图等权，来自同一条 DROID 录制。距离均按 640 × 360 像素网格计算。IoU 是交集面积除以并集面积，越大越重合。边界距离取两个方向的平均最近轮廓距离，忽略画面边缘造成的截断。夹爪中心取可见掩膜的质心，不能直接换算成三维抓取点误差。

**诊断结论**　这条录制里，ext2 的夹爪平均偏差比 ext1 大。背景去除用的粗标注倾向覆盖线缆和不确定边缘，投影则隔离机器人，未复现真实遮挡。单凭这个差值无法归因于相机标定。报告保留 `diagnostic_only` 和 `independent_alignment_status=unverified`，不设精度阈值，不要求人逐帧签收。

## Before / After

| 环节 | 原有行为 | 现在 |
|---|---|---|
| M4 预检 | 每个机位 4 组投影，检查能否渲染 | 原有图和判定保留。新页面可展开查看第 0、94、188、283 帧的叠加图 |
| M4 → M5 | 通过后直接回放 | [CP2 编排](../../../scripts/astra_sample.py#L19-L36)运行 `robot_alignment`，生成 16 张三栏图、逐帧 JSON 和本地页面。证据缺失或错配时停止，低分保留作诊断 |
| 停止与恢复 | 统一入口最早停在粗背景 | [统一入口](../../../scripts/astra_pipeline.py)支持 `--until robot_alignment`。续跑核对来源、逐帧记录、汇总和图片后，从 M5 接续。旧进度与 `reuse` 保持原步骤 |

## 怎么得到这组证据？

1. [读取实拍标注](../../../ar2s/astra63/robot_alignment.py)时使用输入清单中已有的 `coarse_annotations`。它与 M7 共用，无需等本轮 M7 完成。核对录制、机位、视频、请求、回复和实际送标的左眼 JPEG。按标注采样第 0、40、80、120、160、200、240、283 帧，不拿 M4 的临近帧代替。
2. [沿用 M4 的时间与姿态映射](../../../ar2s/astra63/preflight_review.py)取画面采集时已可用的实测关节状态。首帧用初态近似。记录 H5 行号和时间差。MuJoCo 在 1280 × 720 投影，按每个 2 × 2 区域至少一半像素被覆盖缩小掩膜。
3. 整体参考取 `robot` 和 `gripper` 的并集，单独评估夹爪。保留原多边形，不膨胀、不计罐子、碗和阴影。夹爪缺标时跳过并显示有效计数，有标注但没有投影时 IoU 为 0，距离留空。整个机器人缺失时停止。[查看器](../../../ar2s/astra63/robot_alignment_review.py)并排显示同帧实拍、整体和夹爪。

## 怎么运行？

**新实验**　按[运行指南](../03-workflow.md#robot-alignment)从 CP1 启动。常规 `rebuild` 自动经过检查点。单独用 `--resume` 保持上次停止位置，用 `--resume --until cp2` 才继续到粗背景。使用原有清单和预算。

**已有 M4，单独补算**　在仓库根目录使用 [CP2 环境](../../../scripts/astra_sample.md)，确保样例 M4、上游资产和缓存已备齐，选择尚不存在的输出目录。此命令不改旧实验进度，不调用模型。

```bash
export MUJOCO_GL=egl PYOPENGL_PLATFORM=egl
python -m ar2s.astra63.robot_alignment \
  --preflight samples/droid_one_rpl/cp2_m4_preflight/preflight.json \
  --annotations samples/droid_one_rpl/cp2_m7_static_background/annotations/annotations.json \
  --output outputs/robot-alignment-review
python scripts/astra_sample.py view outputs/robot-alignment-review --port 8781
```

本机从 CP1 重建的实验保留在 `outputs/robot-checkpoint-Udq211JB/`。打开 `cp2/robot_alignment/index.html`，点击图片看原图，`robot_alignment.json` 可查每帧来源和数据。大文件留在本机，其他环境可用上面的命令重新生成。

## 验证与回退

- **同源复算**　从 CP1 重建、从 R13.1 的 M4 补算、从仓库样例 M4 补算，三份报告仅输入引用不同，逐帧指标、HTML 和全部图片一致。原 M4 的 24 张 PNG 和 `projection_evidence.json` 与 R13.1 逐字节相同。
- **错配与恢复**　在临时副本中用 ext1 第 40 帧替换 ext2 同帧，交接校验拒绝该图。原实验 `--resume` 没有重跑，用 `--resume --until cp2 --dry-run` 预览从 M5 开始。Chrome 在 1440 和 390 像素视口均解码 24 张图，无横向溢出。
- **下游对照**　用本次 M4 在单独的 `m5-check/` 执行 20.475 秒回放。`cache/states.npz`、`cache/contacts.npz` 和 `observed_robot.json` 与 R13.1 逐字节一致。本次未重跑 M6 到 M9，没有新增在线请求。
- **回归**　375 项 Astra 测试、9 项流程检查通过。重点覆盖[指标与错帧](../../../tests/test_astra_robot_alignment.py)、[中断恢复与旧进度](../../../tests/test_astra_pipeline.py)。在 CP2 环境运行下列命令。

```bash
python -B -m unittest discover -s tests -p 'test_astra*.py'
python -B docs/pipeline-refactoring/check_extraction.py
```

**失败与回退**　缺证时保留 M4，按报错恢复同一来源的文件后续跑。若要换视频或标注，另建实验。旧版实验可继续按原进度运行，需要对照时单独补算。若要复现改动前的流程，使用基线版本和新的输出目录，保留当前实验。

**Review 重点**　只看第 40 帧的夹爪偏差时，能否从页面定位到正确的机位、实拍帧和关节状态，并区分粗标注误差与尚未验证的真实标定误差？
