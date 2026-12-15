# CP1-M5：中性几何与实际外观分开审阅

从上一次 M5 的 [selected](../selected/scene_candidate.json) 和 [selected_geometry](../selected_geometry/scene_candidate.json) 继续，额外运行一次 `gpt-6.3-astra` 双视角审阅。结果仍为 **`insufficient_evidence`，没有追加修改**。本目录两份 selected 及其场景资产与输入完全相同；原实验保留在父目录。CP1 未验收，M6 尚未实现。

后续进展：[M6 已导出场景包并通过技术验证](../../cp1_m6_checkpoint/README.md)，独立几何验收仍待完成；本页及 JSON 保留该轮 M5 的历史结论。

## Astra 看到了什么？

本次共 12 张请求图，来自同一初始时刻、同一两个标定机位：2 张实拍、2 张中性全场景图、4 张对象几何三联图、4 张外观对照图。全场景中保留支撑面；孤立对象图隐藏其他网格，物体统一为不透明洋红色漫反射材质。源 Blend 不保存修改，正式候选仍保留投影颜色和有色透射材质。

优先查看本机生成的碗 ext2 面板：

- [几何三联图](round_00/evidence/ext2_receiving_bowl_detail.jpg)：实拍 / 孤立中性几何 / 绿色粗轮廓与洋红几何投影。
- [单独外观对照](round_00/evidence/ext2_receiving_bowl_appearance.jpg)：实拍 / 实际有色透射材质。
- [中性全场景](round_00/evidence/ext2_neutral_geometry_scene.jpg)：检查位置、支撑与对象关系。
- [Astra 原始审阅](round_00/review.json)：各对象、机位的几何判断与单独外观问题。

中性碗不透明是诊断设计，用于减少合成图的材质干扰；它不会消除实拍透明碗的模糊边界。局部裁剪放大不增加源图信息，两个视角都参与了拟合。

## 得到了什么结论？

| 对象 / 机位 | Astra 本轮判断 | 剩余问题 |
| --- | --- | --- |
| 罐 / ext1、ext2 | 主要几何可接受 | 约 1～2 px 小偏差；盖面、卷边等细节未充分验证 |
| 碗 / ext1 | 主要几何可接受 | 左上边缘有偏差，半透明边界不可靠 |
| 碗 / ext2 | 仍不确定 | 相对粗轮廓右偏约 5 px、上偏约 4.6 px；下部真实外壁、透射背景和阴影难以区分 |

Astra 认为按两个视角的水平残差平移碗，会同时向上移动投影、破坏已有底缘对齐；继续外扩或改变高度也缺少一致证据。因此保留上次变得更饱满的碗形，没有消耗编辑预算。四组平均 IoU 保持 **0.898908**，仅是对旧 M3 粗标注的拟合，不是独立准确率。

下一步若继续改几何，需要更明确的碗口极点、下部外轮廓或接触位置证据。碗高、内开口、内腔深度仍是建模假设，不能由这一轮审阅变成真实测量。外观亮度、透射与环境反射问题单独保留。

## 保存、验证与重放

源运行 `cp1_m5_neutral_run01`，一次 API：18,687 输入 + 2,015 输出 = 20,702 token，42.955 秒。请求 994,063 bytes，12 张图均在本地传输预算内；最大输出 128,000，未设置 reasoning effort，无自动重试。完整调用、图片身份、模型回答、配置、候选、来源和不变性报告可 Git 跟踪；Blend、OBJ、图片、执行任务等可恢复文件保留本机并忽略。

57 项测试通过。零调用重放 `cp1_m5_neutral_run02_replay` 的中性渲染像素、12 张实际请求 JPEG、selected 候选及资产一致。Blender PNG 元数据不同，源 PNG 文件哈希如实分别记录；不宣称 PNG 字节相同。几何、位姿、相机和源场景哈希不变。旧 8 图模式的首轮图片索引、哈希和指标也保持一致。详见 [validation.json](validation.json)；没有人工视觉验收。

先按父目录 README 恢复上一轮 M5 的 selected 配套缓存，再从仓库根目录重放本轮：

```bash
python -m ar2s.astra63.refinement \
  --candidate samples/droid_one_rpl/cp1_m5_refinement/selected/scene_candidate.json \
  --geometry samples/droid_one_rpl/cp1_m5_refinement/selected_geometry/scene_candidate.json \
  --review-mode neutral-geometry \
  --replay-from samples/droid_one_rpl/cp1_m5_refinement/neutral_geometry \
  --blender /path/to/blender \
  --output outputs/astra63_droid_checkpoint1/astra/cp1_m5_neutral_replayed
```

若重新生成资产位于其他目录，显式传入相应两份候选；输入 JSON 哈希及请求图片必须匹配保存的实验。`inputs.json` 仅调整为 sample 相对路径，原模型请求与回答保持不变。
