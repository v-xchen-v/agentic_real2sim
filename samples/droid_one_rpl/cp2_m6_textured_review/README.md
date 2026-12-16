# CP2-M6 sample：CP1 彩色外观回放

**把最终 CP1 彩色资产接回 MuJoCo 回放。** 这是同一次 M5 状态的外观修复版本；原 [统一配色 M6](../cp2_m6_replay_review/README.md) 完整保留，原物理结果仍为罐子侧倒、未进入碗。

页面：[index.html](index.html)。合同：[textured_review.json](textured_review.json)。浏览器页包括两机位完整 real / sim 合成视频、逐帧/切机位/事件跳转，以及 **real / 原统一配色 / 彩色版** 三方对比和同区域罐子裁剪。每路 616 帧、1280×424、30 FPS；实拍缺帧策略和原 M6 一致。

## 这次补了什么？

| 项目 | 实际处理 |
| --- | --- |
| 罐身与罐盖 | 沿用最终 CP1 的 80,354 顶点、160,704 三角面和实拍投影颜色，烘焙为 1024×1536 UV 贴图；罐盖与罐底单独展开 |
| 碗 | 沿用最终 CP1 的 167,810 顶点、335,616 三角面和色调；用 alpha=0.35 作透明显示近似 |
| 物理一致性 | 858 个其他 geom/mesh、质量/惯量、关节、执行器、约束、相机和 keyframe 的编译值检查通过 |
| 视觉位置 | 两对象各检查 2,048 个顶点及完整包围盒；最大局部坐标差约 1.82e-9 m，无额外缩放或位姿变换 |
| 时间与运动 | 原 M6 时间轴/诊断原样复制；每帧核对原 M5 对象与 TCP 位姿；新增物理步数为 0 |
| 模型调用 | 0；复用 CP1 已有颜色和几何，没有重新让 Astra 建模 |

**罐子颜色只有部分来自观测。** 已观测面积约 50.9%，罐盖约 85.8%；其余面保持 CP1 底色。颜色包含原画面光照，旋转后不会生成正确的新反光。罐盖拉环/高光仍是颜色而不是新增浮雕。

**碗不是照片纹理。** CP1 保存的是 Blender 有色透射材质。MuJoCo alpha 透明只作显示近似，不是透射参数的物理转换，也无法恢复折射/Fresnel或真实背景；透明面排序可能有伪影。几何、位姿、运动与背景的既有误差仍保留，不能把接回颜色当作写实程度已验收。

两种 sim 对比均关闭离屏 MSAA，按 1280×720 渲染后缩为 640×360。这样避免透明碗在多重采样下偶发的单像素 ±1 亮度差；不改变碰撞或物理参数。

## 文件与复现

- [appearance.json](appearance.json)：最终 CP1 来源、网格/颜色覆盖率、烘焙方式和碗材质限制。
- [appearance_config.json](appearance_config.json)：贴图规格与碗透明度预览参数。
- [physics_invariants.json](physics_invariants.json)：编译模型的物理不变量、网格位置检查。
- [render.json](render.json)：视频/图片索引、实际编码参数与罐子区域颜色变化诊断。
- [events.json](events.json)：原 M6 诊断，未改为成功结果。
- [run.json](run.json)：实现与环境信息，零物理 rollout、零模型调用。

这些合同、配置、结果、README 与 Git 规则拟跟踪。`visual/` 中网格与贴图、`videos/`、`stills/`、HTML、重复的时间轴与曲线本地完整保留但不跟踪；全部缓存哈希在 manifest 中。先恢复原 CP1/M3/M5/M6，之后可用同一环境恢复本层；不会重跑物理：

```bash
# 本机 Python：/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python
MUJOCO_GL=egl python -m ar2s.astra63.textured_review \
  --restore-cache samples/droid_one_rpl/cp2_m6_textured_review/textured_review.json

python -m http.server 8771 --bind 127.0.0.1 \
  --directory samples/droid_one_rpl/cp2_m6_textured_review
```

新实验使用 `--output` 指向新目录；原目录拒绝覆盖。恢复会先完整重建并逐项比对哈希，再补缺失文件；不同代码或渲染环境造成不一致时停止。

实现与输入输出详情：[textured_review/README.md](../../../ar2s/astra63/textured_review/README.md)。

## UV 映射修复

之前一版 PNG 设置了额外的垂直翻转，而 MuJoCo 的 OBJ 导入器已经自动翻转 V，导致罐身与罐盖采到错误区域。现改为标准 OBJ UV＋PNG `vflip=false`，不改 CP1 源颜色、几何或物理。新增真实 OBJ 四象限渲染与圆柱三分区烘焙/导入测试，防止只测试内联 XML 而遗漏文件导入约定。

与 CP1 原始顶点色插值相比，全部三角面中心的平均绝对 RGB 通道误差（0～255）从罐身 25.35、罐盖 44.49 降至 0.44、0.53。这检查的是颜色传递一致性，不是与实拍的重建误差。

修复后验证：122 个 Astra 相关测试通过；Chrome 视频解码、逐帧、保持帧号切机位、速度/暂停、放大、事件跳转和实拍缺帧显示通过。两路视频和全部缓存重新生成后哈希一致，准确补回一个被移走的贴图文件；新增物理步数为 0。
