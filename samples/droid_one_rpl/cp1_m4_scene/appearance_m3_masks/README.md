# CP1-M4：复用 M3 完整物体 mask 的取色版本

这是当前推荐的外观候选：[scene_candidate.json](scene_candidate.json)。保留此前 `../appearance_projected/` 作为对照。

用户指出重新生成的 color mask 不准、漏掉罐盖，因此这次直接复用早期 M3 OpenCV 诊断实验的完整物体轮廓。不是当前默认 astra-direct 尺寸预测分支的输出，也不是原 AR2S 的 SAM 分割。`region_inputs/regions.json`、图片索引、运行参数和原始区域调用证据保留来源；边界腐蚀仍为原来的 3 px，罐子实际 mask 与 M3 PNG 逐像素一致。两张原始左图的哈希、眼别、帧号、时间和像素映射均已校验，没有重新调用 Astra。

| 指标 | 前一版独立 color mask | 复用 M3 mask |
| --- | ---: | ---: |
| 罐子网格顶点数 | 64,514 | 64,514 |
| 得到颜色的顶点 | 5,074 | 25,294 |
| 近似表面积覆盖 | 31.9% | 50.4% |
| 罐盖近似面积覆盖 | 未单独统计；提示明确排除盖子 | 86.1% |

新增了罐盖和轮缘的观测颜色，没有增加网格密度或修改几何、位姿、相机。罐盖仍是平面封顶，拉环等只可能出现在投影颜色里，没有恢复凸凹几何。反光已烘焙进颜色，不是金属反射材质。透明碗不采样透射背景。覆盖率不是分割准确率或渲染真实性评分；旧 mask 也只是模型粗轮廓，仍待视觉复核。

本机 `renders/ext{1,2}_beverage_can_mask_detail.jpg` 是实拍 / 实际 mask 的放大对照；`*_beverage_can_detail.jpg` 是实拍 / 纯色 / 投影色三联图。图片、OBJ、Blend、NPZ 等为忽略的可生成缓存。跟踪下游候选、建模方案、区域及来源记录、源调用和图片身份索引。

先按上级 README 离线重建纯色场景，再运行：

```bash
python -m ar2s.astra63.colorize_scene \
  --candidate outputs/astra63_droid_checkpoint1/astra/cp1_m4_rebuilt/scene_candidate.json \
  --measurement-regions samples/droid_one_rpl/cp1_m4_scene/appearance_m3_masks/region_inputs/regions.json \
  --density-mode legacy-simple \
  --blender /path/to/blender \
  --output outputs/astra63_droid_checkpoint1/astra/cp1_m4_m3_masks_rebuilt
```

使用 `--measurement-regions` 才会继承来源 M3 的 3 px 腐蚀；`--regions-file` 是旧 M4 2 px 规则的重放入口，不能混用以声称逐像素复现本版本。新标注必须显式指定 `--annotate-regions`，防止无意中重新生成一套边界。

当前对应运行 `cp1_m4_color_m3_masks_run02`，无新模型调用，软件检查通过；M5 视觉检查与修正尚未完成。

本目录保存历史 SIMPLE 三级细分结果。默认颜色入口现已采用按边长加密，重放本历史版本需明确使用 `--density-mode legacy-simple`。新版本见 [appearance_dense_2mm](../appearance_dense_2mm/README.md)。
