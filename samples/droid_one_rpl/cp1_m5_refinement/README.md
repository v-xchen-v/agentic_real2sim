# CP1-M5：双视角审阅与局部修正

本条 episode 已运行 M5：**2 次 Astra 审阅、1 次碗形局部修改**，随后因 `insufficient_evidence` 停止。不是检查点验收通过。选定外观候选：[selected/scene_candidate.json](selected/scene_candidate.json)；配套低面数几何：[selected_geometry/scene_candidate.json](selected_geometry/scene_candidate.json)。

随后另做一次[中性几何审阅](neutral_geometry/README.md)：12 张图将纯色几何和实际外观分开。Astra 仍认为 ext2 的透明碗边界证据不足，没有追加修改；选定候选保持相同。新实验、原始回答与完整本地缓存单独保存在 `neutral_geometry/`，下文记录原先两次审阅。

后续 [M6 场景包](../cp1_m6_checkpoint/README.md)已导出并通过技术验证，CP1 独立几何验收仍未完成。这里的原模型回答、候选状态及实验记录保持不变。

## 改了什么？结果如何？

Astra 认为罐在两个视角基本可接受，建议仅将碗下部半径适当外扩，使下半部更饱满。没有调整罐、尺寸、摆放、相机、支撑面或时刻；碗高/内径/内腔仍是先前的建模假设。局部修改后重新进行 2 mm 视觉网格加密，保留有色透射材质及原 mask 取色。

| 对象 / 机位 | 修改前 IoU | 修改后 IoU |
| --- | ---: | ---: |
| 罐 / ext1 | 0.9188 | 0.9188 |
| 罐 / ext2 | 0.9101 | 0.9101 |
| 碗 / ext1 | 0.9104 | 0.9182 |
| 碗 / ext2 | 0.8338 | 0.8485 |
| 四组平均 | 0.8933 | 0.8989 |

这些是对同一批输入视角中旧 M3 粗轮廓的拟合，不是独立标签或真实尺寸准确率。初始/最终叠图分别在本机 `round_00/evidence/`、`round_01/evidence/`；`ext2_receiving_bowl_detail.jpg` 尤其值得看。三联图为实拍 / 渲染 / 绿色粗标注与洋红几何投影。

第二次审阅认为 ext2 的碗仍有右上偏差和左下轮廓不足，但当前半透明画面不足以区分形状、位姿与外观影响。按粗标注直接移动可能损害另一方向，因此保留已有改善，没有强行用完最后一次修改预算。完整原文见 [round_01/review.json](round_01/review.json)。下一步需核查碗边界/底部定位证据；M6 可以记录未知或未通过，不能将这次停止写成 CP1 通过。

## 保存与复现

跟踪 `refinement_report.json`、config/inputs、每轮原请求/响应及图片索引、审阅/选择、建模方案、候选 JSON、材质和来源记录。作为 M6 输入的 selected 两份候选直接跟踪。图片、OBJ/Blend、渲染、执行任务和可重复数值报告为忽略的本地缓存，完整文件本机保留。

本例源运行 `cp1_m5_run01`，默认最多 2 次修改/3 次审阅，实际两次 API 共 35,389 token，84.646 秒。第二次 `cp1_m5_run02_replay` 无模型调用，选定候选 JSON、OBJ 字节和解码渲染像素与第一次相同。55 项测试通过；相机、尺寸、位姿与初始状态校验通过不等于视觉验收。

先按 M4 README 重建其原几何和 `appearance_dense_2mm` 配套缓存。然后在相同固定输入下用本目录保存的原审阅重放，不调用 Astra：

```bash
python -m ar2s.astra63.refinement \
  --blender /path/to/blender \
  --replay-from samples/droid_one_rpl/cp1_m5_refinement \
  --output outputs/astra63_droid_checkpoint1/astra/cp1_m5_replayed
```

如果 M4 重建在其他目录，使用 `--candidate` 和 `--geometry` 指向配套的外观与原几何；候选 JSON 必须匹配本次输入哈希。重放仍会重建/渲染，并核对每轮图片哈希；不同环境导致图片变化时明确失败，不把新画面配上旧回答。首轮实验尚未声明额外 0.15 归一化截面半径改变量上限，当前重放加入该更严格检查并记录差异，原提案满足该限制。

完整契约、输入输出、流程图及边界见 [refinement.md](../../../ar2s/astra63/refinement.md)。`inputs.json` 仅将源运行路径改为 sample 相对路径，其余原始模型回答和指标保持不变。
