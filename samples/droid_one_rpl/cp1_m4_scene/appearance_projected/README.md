# M4 彩色网格：从初始实拍投影取色

下游候选为 [scene_candidate.json](scene_candidate.json)。沿用父目录的几何、位姿和相机；Astra 标出可取色区域，程序通过几何可见性检查，把原图颜色写入网格顶点。

罐有 5,074 个顶点获得实拍颜色，约占细分后顶点的 7.9%；按面面积加权的近似表面覆盖为 **31.9%**。未观察到的区域保留底色，不能算已恢复外观。半透明碗不从透射背景取色，保留原材质。

这是顶点颜色，不是 UV 贴图。颜色包含原照片的照明，采用无光照颜色预览；不是物理反照率、透明/反射材质重建。颜色配准、包装文字和接缝仍待检查，M5 尚未运行。

本机可查看以下忽略的生成文件：

- `renders/ext1_beverage_can_detail.jpg`、`ext2_beverage_can_detail.jpg`：局部三联图，依次为实拍、纯色几何、彩色网格，放大三倍但没有增加原始细节。
- `renders/ext1_flat_vs_color.jpg`、`ext2_flat_vs_color.jpg`：完整场景三联图。
- `scene.blend`：包含 `observed_color` 顶点属性与来源机位属性。
- `meshes/beverage_can.obj`：含 `v x y z r g b` 的彩色顶点扩展；兼容性依赖读取器。
- `appearance_report.json` 和 `*_color_evidence.npz`：覆盖率、可见性和逐顶点来源。

跟踪的是 `scene_candidate.json`、取色方案 `color_regions.json`、原始 `model_call/`、来源/图片索引和说明；Blend、OBJ、渲染、NPZ 和中间文件都忽略。父目录的几何先按其 README 重建，然后可零模型调用重放上色：

```bash
python -m ar2s.astra63.colorize_scene \
  --candidate outputs/astra63_droid_checkpoint1/astra/cp1_m4_rebuilt/scene_candidate.json \
  --regions-file samples/droid_one_rpl/cp1_m4_scene/appearance_projected/color_regions.json \
  --density-mode legacy-simple \
  --blender /path/to/blender \
  --output outputs/astra63_droid_checkpoint1/astra/cp1_m4_color_rebuilt
```

原始区域选择调用来自 `cp1_m4_color_run01`，只看两个初始左图，耗时 20.914 秒，4,405 token；本候选来自零调用的 `cp1_m4_color_run02_replay`。所有建模假设继续保留，不因增加颜色而升级为已验证尺寸。

用户复核指出此版 color mask 不准且漏掉罐盖。更新版见 [appearance_m3_masks](../appearance_m3_masks/README.md)，直接复用已有 M3 轮廓；本目录保留为历史对照，不视为外观验收通过。

本目录保存历史 SIMPLE 三级细分结果。默认颜色入口现已采用按边长加密，重放本历史版本需明确使用 `--density-mode legacy-simple`。新版本见 [appearance_dense_2mm](../appearance_dense_2mm/README.md)。
