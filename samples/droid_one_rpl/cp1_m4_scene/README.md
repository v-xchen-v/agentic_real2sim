# CP1-M4：几何场景候选

下游读取 [scene_candidate.json](scene_candidate.json)：罐、带开口/内腔的碗、局部支撑台面、两个标定相机及参数来源。状态为 `candidate_pending_M5_validation`，不是 CP1 通过。

| 参数 | 值 | 来源 |
| --- | ---: | --- |
| 罐高 / 外径 | 10.4 / 5.7 cm | 保留 M3 候选 |
| 碗外径 | 19.8 cm | 保留 M3 候选 |
| 碗高 / 口内径 / 内腔深度 | 9.8 / 19.2 / 9.0 cm | Astra 建模假设，未测得 |

跟踪：`scene_candidate.json`、`build_plan.json`、图片/输入索引、原始 `model_call/`、`source_runs.json`、本文和校验配置。场景文件、OBJ、渲染图、图片及执行中间文件均忽略；本机已生成，新的 checkout 需重放。

在仓库根目录执行，无需再次调用 Astra：

```bash
python -m ar2s.astra63.scene_builder \
  --plan-file samples/droid_one_rpl/cp1_m4_scene/build_plan.json \
  --blender /path/to/blender \
  --output outputs/astra63_droid_checkpoint1/astra/cp1_m4_rebuilt
```

生成目录中有可直接消费的 `scene_candidate.json` 和其引用的全部资产。源图来自已跟踪的 prepared_episode；需要 Python 的 M1/M3 依赖和 Blender。本机 Blender 路径为 `/Data/agentic_real2sim_xichen6/tools/blender-4.5.3-linux-x64/blender`，版本 4.5.3 LTS。

本目录的几何默认是纯色预览，没有包装纹理、碗的半透明光学效果或背景。当前推荐外观候选见 [appearance_dense_2mm/](appearance_dense_2mm/README.md)，按 2 mm 边长加密罐与碗，并给碗添加有色透射材质；同样复用 M3 完整轮廓取色。前一版保留在 [appearance_m3_masks/](appearance_m3_masks/README.md)；初版独立 color mask 实验保留在 `appearance_projected/`，采用初始实拍可见表面的投影颜色，保留这份几何候选作为对照。

`source_runs.json` 区分原始方案调用和零调用的重放构建。当前场景候选来自 `cp1_m4_run02_replay`，方案和原调用证据来自 `cp1_m4_run01`，回答未改写。原调用 47.463 秒，39,481 token。Mesh/Blender 相机数值检查通过，不等于对真实场景准确性验收。机械臂未提供、未推测；物体还没有 MuJoCo 物理属性。

完整设计、参数/坐标说明、纹理对比和命令见 [scene_builder.md](../../../ar2s/astra63/scene_builder.md)。
