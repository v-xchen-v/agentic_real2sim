# CP2-M7 sample：静态背景与同一动态回放合成

本例已生成两机位局部米制背景，合成原 M5 的20.475秒动态回放。打开 [HTML 对比页](index.html)，可在**背景合成、来源检查、原彩色前景＋有限物理支撑**之间切换，并保持机位与帧号。[交付合同](background_package.json)状态为 `partial_metric_background_review_ready`，视觉验收为 `pending`。

**这不是完整房间模型。** 每台相机使用自己的局部三角表面；无可靠深度的颜色放在8m远的显示载体上，不能当作实测几何。没有观测的部分仅作图像修补，存在涂抹、边缘/阴影不连续；来源检查模式用紫色显示这些区域。

## 实际结果

| 量 | ext1 | ext2 |
| --- | ---: | ---: |
| 选取原视频帧 | 8 | 8 |
| 多帧稳定背景颜色覆盖 | 95.59% | 89.74% |
| 通过双目/时间检查的米制深度覆盖 | 21.41% | 23.50% |
| 未知/不稳定颜色，需合成填补 | 4.41% | 10.26% |
| 局部网格顶点 / 三角面 | 5,509 / 6,320 | 6,021 / 6,885 |
| 相机→世界→相机的最大计算往返误差 | <1e-12 px | <1e-12 px |
| 支撑附近点相对原台面高度的中位数 | −5.33 mm | −3.08 mm |

计算往返只检查坐标实现，不代表真实标定达到该精度。支撑高度是附近多个静态表面的诊断值，并非台面标定真值，未用于移动原物体/机器人/台面。有效深度像素不一定形成连续网格，遮挡能力比深度覆盖更有限。跨机位差异报告保存在 [background_report.json](background_report.json)，两机位均参与重建，不构成独立验证。

每个显示模式、每台机位616帧，1280×424、30FPS。两种背景模式共新渲染2,464帧，原彩色前景视频直接复用；没有新增物理时间步。原罐子侧倒、未持续抬起、未入碗的结果不变。背景质量0、无碰撞；原有限台面仍负责支撑，仅在背景模式隐藏其显示表面。透明碗重新渲染，但只有alpha近似，不模拟折射。

## 哪些观察促成了修正？

首次两次Astra调用分别处理每台相机的8张图。首版报告的稳定颜色覆盖两路均约95.6%，但后续模型筛查指出ext2右下角疑似保留安装底座和线缆，以及碗区域修补伪影。见 [首次筛查](review_history/initial/review.json)；这是模型意见，不是人工或独立真值。

随后一次补充标注给ext2增加了固定硬件排除区域，应用到全部8帧。最终覆盖下降至89.74%，未知区域相应扩大；不能把更高的覆盖率当作更好的去前景结果。原回答与补充回答分别保留，模型建议的硬件归属和边界仍待复核。碗后方始终不可见的背景无法从这些帧中还原真实细节，当前修补伪影未解决。首次筛查不能被当作修正后的验收结论。

[修正后筛查](review_history/final/review.json)认为可辨认的安装硬件/线缆已基本消失，但底座原位置、碗后方及海绵/水槽边界仍有明显补全失真，模型视觉筛查仍未通过。它不能代替独立验收，也未自动改写物理或历史结果。

本次共5次显式模型调用：2次初始mask、1次首次视觉筛查、1次补充mask、1次修正后筛查。构建合同保留3次标注调用；两次筛查另存`review_history/initial/`和`review_history/final/`。恢复时不调用模型。

## 输入输出与 Git 跟踪

- [annotations/annotations.json](annotations/annotations.json)：原8帧×2机位的排除多边形与来源；各机位保留请求、响应与发送图片哈希。
- [补充排除](annotations/supplemental/supplemental.json)：独立保存的静态硬件排除与理由；构建会重建其参考图片并核对发送哈希。
- [config.json](config.json)、[background_report.json](background_report.json)：门槛、覆盖、深度和空间限制。
- [physics_invariants.json](physics_invariants.json)、[run.json](run.json)：物理不变量、代码/运行环境、零物理rollout。
- [render.json](render.json)、[events.json](events.json)：视频索引与原M6诊断。

合同、配置、结果、原始回答及首次筛查证据拟跟踪。首次筛查的两张旧版合成图保留为历史观测证据（最终输出已改变，不能用最终配置原样恢复）。其余网格、图片、视频、HTML、重复时间轴与曲线均本地保留但Git忽略；`background_package.json`保存全部生成资产哈希。`SHA256SUMS`校验拟跟踪的小文件及历史图片。

## 恢复与查看

CP1 场景随 Git 提供。恢复 CP2 上游缓存后运行以下命令。

```bash
# 本机 Python：/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python
MUJOCO_GL=egl python -m ar2s.astra63.static_background \
  --restore-cache samples/droid_one_rpl/cp2_m7_static_background/background_package.json

python -m http.server 8772 --bind 127.0.0.1 \
  --directory samples/droid_one_rpl/cp2_m7_static_background
```

随后访问 <http://127.0.0.1:8772/>。新实验使用新输出目录，命令和算法详见 [实现说明](../../../ar2s/astra63/static_background/README.md)。原AR2S默认路径、M1～M6合同与失败基线均未覆盖。

验证记录：[verification.json](verification.json)。原有122项与M7新增8项测试、Chrome原控制与三模式切换检查通过；实际移走一份NPZ后，零模型调用/零物理rollout重建，全部资产哈希一致并补回1份文件。工程验证不等于视觉筛查通过。
