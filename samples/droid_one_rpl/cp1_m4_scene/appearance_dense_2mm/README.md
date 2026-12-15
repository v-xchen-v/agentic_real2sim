# CP1-M4：2 mm 视觉网格与半透明物体材质

当前候选为 [scene_candidate.json](scene_candidate.json)，父目录保留原始纯色几何，`../appearance_m3_masks/` 保留前一版。此版复用相同 M3 mask，不调用模型；几何加密与是否可投影取色分开，罐和碗都执行。

| 对象 | 前一外观版本顶点数 | 当前顶点数 | 当前三角面数 | 实际最长边 |
| --- | ---: | ---: | ---: | ---: |
| 饮料罐 | 64,514 | 80,354 | 160,704 | 1.9846 mm |
| 半透明碗 | 1,634 | 159,746 | 319,488 | 1.9949 mm |

默认最大边长 2 mm，每对象最多 500,000 个三角面。本轮两对象均达到要求。初次以 250,000 为预算时，碗中止在部分加密状态并如实报告未达标；扩大预算后完成。加密只沿原三角面插入点，不平滑、不改变外形、尺寸、摆放或相机。两对象均保持封闭材料体积与正确面朝向，碗口仍开放。所有初始标定、M3 尺寸与 M4 未测尺寸假设保持不变。

罐仍使用原图投影顶点色，近似表面积覆盖 50.9%；加密改变了采样分布和覆盖估计，覆盖率不能当作真实性分数。半透明碗也上色：使用浅灰绿的有色透射材质，参数在 [appearance_materials.json](appearance_materials.json)。其颜色取自原几何预览的线性 RGB，透射 0.65、粗糙度 0.3、IOR 1.47 均是可调整的初始假设，没有声称已从图像恢复真实物理参数。

碗不用透过碗看到的背景作为自身纹理，因此“投影颜色覆盖”为零并不代表它没有颜色。其状态是 `assumed_tinted_transmission_material`。材质用 Principled BSDF 透射，Alpha=1；实际保存的 `.blend` 节点已经重新打开核对。当前未重建完整环境，因此透光效果取决于简化场景，需继续视觉调整。OBJ RGB 保存色调，但不支持这种完整透射材质，使用 `.blend` 或候选 JSON 获取材质参数。

## 查看结果

本机 `renders/ext{1,2}_{beverage_can,receiving_bowl}_previous_vs_dense.jpg` 为实拍 / 前一版 / 2 mm 加密与新材质的对照。`*_detail.jpg` 是实拍 / 原始纯色 / 当前外观。图片是三倍最近邻放大，没有增加原始图像信息。本次同时改变了网格与碗材质，不能把碗的全部外观变化归因于网格加密。透明材质渲染使用 64 samples，之前为 16。

自动检查通过不等于已验收图像。49 项测试通过；原 AR2S 路径未修改；M5/M6 仍未完成。

## 零模型调用重建

先按上级 README 将原始纯色场景重建到 `outputs/astra63_droid_checkpoint1/astra/cp1_m4_rebuilt/`，再运行：

```bash
python -m ar2s.astra63.colorize_scene \
  --candidate outputs/astra63_droid_checkpoint1/astra/cp1_m4_rebuilt/scene_candidate.json \
  --measurement-regions samples/droid_one_rpl/cp1_m4_scene/appearance_m3_masks/region_inputs/regions.json \
  --material-plan samples/droid_one_rpl/cp1_m4_scene/appearance_materials.json \
  --density-mode max-edge --max-edge-mm 2 --max-faces-per-object 500000 \
  --blender /path/to/blender \
  --output outputs/astra63_droid_checkpoint1/astra/cp1_m4_dense2mm_rebuilt
```

改用 `--max-edge-mm 1` 可试更密版本，但须检查预算与实际 `target_met`。旧方式用 `--density-mode legacy-simple` 重放；使用未上色的原始几何作为输入，不叠加细分或材质历史。

跟踪下游候选、密度配置、材质方案、区域及来源、输入身份索引、校验表和 `comparison_generation.py`。后者从当前与相邻 `appearance_m3_masks/` 的生成缓存制作旧/新对照，可在这些缓存齐全时重跑。图片/Blend/OBJ/NPZ/密度及渲染报告/执行脚本均是忽略的缓存。源运行 `cp1_m4_dense2mm_tint_run02` 记录在 `source_runs.json`。
