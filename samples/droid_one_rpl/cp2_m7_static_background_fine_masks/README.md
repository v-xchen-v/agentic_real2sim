# CP2-M7 sample：纯 Astra 精细 mask 候选

本例按用户选择的路线1完成：Astra看1280×720原图及局部放大裁剪，输出更详细的轮廓。没有接入SAM3，原[粗mask背景](../cp2_m7_static_background/README.md)完整保留。

- [mask与背景对照页](mask_comparison.html)：同一原图、旧mask、新mask，以及对象/阴影/实际排除/差异切换；点击可看原尺寸。
- [动态 real / sim](index.html)：同一M5状态的新背景候选，支持背景合成/来源检查/原前景切换。
- [量化差异](comparison.json)：逐帧排除面积变化、背景颜色和深度覆盖。它们不是分割准确率。
- [模型A/B筛查](review/summary.json)：基于原图和叠加图的模型意见，不能当作独立真值验收。

## 相比旧版具体改了什么？

每台机位仍取原帧0、40、80、120、160、200、240、283。每次Astra调用只处理一个时刻，同时提供原图、机械臂/碗/罐及可见固定硬件的放大裁剪，全部裁剪保留原图坐标映射。旧多边形只用来确定观察区域，新轮廓由Astra重新标注。

原版在640×360上统一扩张8像素，相当于原图约16像素。新版分别保存紧贴物体mask、阴影mask和实际排除区域，按模型声明的边界不确定性在原图上扩张2/4/6像素。透明碗仍排除整个投影范围，机械臂内部确实可见的背景空隙可保留。

栅格化和扩边由确定性程序执行，未调用自动分割或边缘吸附算法。模型不确定性不是经过标定的概率，多边形更多也不代表像素准确率已经验证。

## 实际覆盖结果

| 量 | ext1 旧 → 新 | ext2 旧 → 新 |
| --- | ---: | ---: |
| 多帧稳定背景颜色 | 95.59% → 96.45% | 89.74% → 92.28% |
| 通过双目/时间检查的深度 | 21.41% → 21.56% | 23.50% → 24.61% |
| 未知/不稳定颜色 | 4.41% → 3.55% | 10.26% → 7.72% |

新增保留区域必须检查是否为真实背景，不能只凭覆盖升高判定改善。仍是两机位局部表面，没有完整房间融合；永久遮挡区域仍需图像修补。水槽/台面等结构补全失真不会仅靠细化mask全部解决。

为便于归因，双目深度、时间聚合、Telea修补、原相机、彩色前景、M5运动/物理及M6时间轴/事件均保持原设定。背景仍不可交互，原罐子侧倒结果不变。每机位每模式616帧、30FPS，没有新增物理rollout。

## A/B模型筛查结论

两台机位均选择`preferred_mask=fine`：抽查帧0/120/240时，夹爪、线缆、罐及碗轮廓更贴合，杯子、海绵与水槽边缘的误删有所减少。模型仍指出部分台面阴影排除过宽、细边安全余量需复查。

ext1相对旧版通过模型初筛；ext2因原碗区域、水槽/海绵边界及右下角仍有明显补全失真，整体筛查未通过。细化mask确有可见改善的模型证据，但背景成品仍未独立验收；两台机位的完整意见见[筛查记录](review/summary.json)。

## 调用与修正证据

初始逐帧标注16次，其中ext2第200帧的内部孔洞越出了外轮廓，程序拒绝使用。之后针对同一帧/同一批图片进行1次显式Astra修正，核对其他多边形和所有外轮廓不变。最终保留16个有效时刻及1份被拒绝的原回答；另有2次机位级A/B筛查，共19次模型调用。构建和恢复不调用模型。

`annotations/repair_history/ext2_000200/`保存被拒绝回答，`annotations/ext2/000200/repair_context.json`保存修正关联。有效回答、发送图片索引、裁剪位置和图片哈希均保留，不静默改写模型坐标。

## 保存与恢复

配置、合同、原始请求/响应、修正证据、面积统计与筛查结果拟跟踪。原图裁剪、二值mask、叠加图、背景网格、PNG/NPZ/视频、HTML及重复时间轴均可恢复，Git忽略。全部构建资产哈希在`background_package.json`，拟跟踪小文件哈希在`SHA256SUMS`。

```bash
# 本机 Python：/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python
MUJOCO_GL=egl python -m ar2s.astra63.static_background.fine_masks \
  --restore-cache samples/droid_one_rpl/cp2_m7_static_background_fine_masks/background_package.json

python -m http.server 8773 --bind 127.0.0.1 \
  --directory samples/droid_one_rpl/cp2_m7_static_background_fine_masks
```

先恢复原CP1/CP2以及粗mask M7的上游缓存。新实验使用新目录；恢复先比较所有资产哈希再补缺失文件，拒绝覆盖已修改文件。审阅输入JPEG同样可以从源资产恢复并核对发送哈希，不重做模型筛查。

实现与命令：[fine_masks/README.md](../../../ar2s/astra63/static_background/fine_masks/README.md)。

验证见[verification.json](verification.json)：135项测试通过；Chrome验证64种原图分辨率mask显示、动态视频控制与同帧模式切换；实际移走NPZ后，369项构建资产重建哈希一致，补回1份文件，另验证恢复1张筛查JPEG。恢复新增模型调用和物理rollout均为0，原粗版源码哈希保持不变。
