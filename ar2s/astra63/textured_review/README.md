# CP2-M6：可选的 CP1 彩色外观回放

这条路径解决 **CP2-M3 只接入 geometry 网格和统一颜色，导致 M6 丢失 CP1 彩色外观**的问题。输入仍是同一次 M5 物理状态与原 M6 时间对应；输出是独立的彩色 real / sim 视频、网页和外观审计。原 M3～M6 资产与默认实现保留，可以比较两版。

## 从哪里取颜色，怎样进入 MuJoCo？

```mermaid
flowchart TD
  CP1[最终 CP1 scene_package.json] --> OBJ[appearance 彩色 OBJ 与材质说明]
  OBJ --> Can[罐身圆柱 UV + 罐盖/底部平面 UV<br/>线性 RGB 插值后保存 PNG]
  OBJ --> Bowl[碗：原稠密网格 + 有色色调<br/>显式 alpha 透明显示近似]
  M3[原 M3 XML：机器人/碰撞/物理参数/相机] --> Visual[仅替换两个对象的视觉资产]
  Can --> Visual
  Bowl --> Visual
  Visual --> Check[验证物理不变量与视觉网格位置]
  M5[M5 保存状态] --> Render[按原 M6 时间轴渲染；不推进物理]
  Check --> Render
  M6[原 M6 时间轴/实拍/诊断证据] --> Render
  Render --> Output[彩色视频 + 三方对比图 + 交互网页]
```

这是当前“罐子＋碗”样例的适配器，罐子 UV 要求对象局部 Z 轴是旋转轴；不宣称是任意物体的自动 UV 展开器。输入使用 **最终 CP1-M6 包的 appearance 资产**，不回退到 M4 历史候选。

| 对象 | 上游资产 | 本模块处理 | 保留的限制 |
| --- | --- | --- | --- |
| 罐子 | 80,354 顶点、160,704 三角面，OBJ 扩展中保存 sRGB 顶点色 | 几何不变；1024×1536 PNG，上部圆柱罐身，下部独立罐盖/罐底；三角形内部在线性 RGB 插值，再转 sRGB；各区独立填充边缘，圆柱接缝环绕 | 约 50.9% 表面积有观测颜色；罐盖约 85.8%；未观测区域保留底色。不会增加原图中不存在的细节 |
| 碗 | 167,810 顶点、335,616 三角面；统一色调＋Blender Principled 透射材质 | 原稠密视觉网格和色调；MuJoCo alpha=0.35 的可配置显示近似 | alpha 不是 transmission=0.65 的物理换算；没有真实折射/Fresnel，也不是从实拍恢复的碗纹理 |

CP1 罐子颜色已包含实拍光照，因此用 emission=1 保留颜色，避免再把同一光照乘进去。MuJoCo 旧式显示管线用 `colorspace=linear` 载入这些显示 RGB，防止第二次 sRGB 解码；这里不是 PBR 线性光照材质。OBJ 导出标准 UV（V=1−图片 Y）。**MuJoCo 的 OBJ 导入器会再做 V=1−V，因此 PNG 必须设置 `vflip=false`**。内联 XML 的 `texcoord` 没有这个导入转换，不能用内联网格测试代替 OBJ 路径测试。实际 OBJ 加载、方向/中间灰阶渲染，以及圆柱罐身/罐盖/罐底的端到端烘焙测试覆盖这个约定。罐盖上的拉环/高光仍是颜色，没有新增浮雕或金属反射模型。

关闭离屏 MSAA，使用 1280×720 渲染后缩小到 640×360 保持平滑，三方对比中的两种 sim 使用相同设置。原因是本机透明碗叠加 MSAA 时，重复渲染偶尔产生一个像素一个通道相差 1 的结果，导致逐字节缓存校验失败；不是网格、颜色或物理状态发生变化。

透明碗可能出现 MuJoCo 透明面排序限制；没有重建背景，无法恢复真实背景透射。原始 Blender 透射材质和假设完整记在 `appearance.json`，不把这次预览称为等价迁移或写实验收。

## 如何保证只修外观？

- 保留原 M3 碰撞网格、刚体质量/惯量、关节、执行器、约束、相机和 keyframe；两个 visual geom 仍为零质量、禁用碰撞。
- 逐项比较编译后的物理数组与 858 个非本次替换的 geom/mesh。视觉网格会引起编译器角自由度长度尺度的约 `3.3e-11` 差异；显式复制原值以及场景统计量，保持原裁剪/阴影尺度。
- MuJoCo 会将网格重新居中并旋转，geom 变换会补偿。验证 2,048 个采样顶点与完整局部包围盒，拒绝额外坐标变换或缩放。
- 每个展示帧写入原 M5 的 `qpos/qvel/act/ctrl/time`，只执行 `mj_fwdPosition`，核对对象与 TCP 位姿；`mj_step` 调用为 0。
- 原 M6 的时间轴、事件与诊断文件原样复制。原回放“罐子侧倒、未入碗”的结论不因颜色修复而变化。

这是**保存状态的渲染模型**，不作为另一套调参后的物理 rollout。运行开始与结束都会验证原上游包哈希。

## 运行、结果与恢复

使用既有 CP2 渲染环境（MuJoCo、NumPy、SciPy、OpenCV、FFmpeg）：

```bash
MUJOCO_GL=egl python -m ar2s.astra63.textured_review \
  --output samples/droid_one_rpl/cp2_m6_textured_review

# 新配置写到新目录。已有 output 会被拒绝。
MUJOCO_GL=egl python -m ar2s.astra63.textured_review \
  --review samples/droid_one_rpl/cp2_m6_replay_review/replay_review.json \
  --config ar2s/astra63/textured_review/config.json \
  --output outputs/astra63_droid_checkpoint2/colored_review

# 先恢复原 CP1/M3/M5/M6 缓存，再重建本层。
MUJOCO_GL=egl python -m ar2s.astra63.textured_review \
  --restore-cache samples/droid_one_rpl/cp2_m6_textured_review/textured_review.json

python -m http.server 8771 --bind 127.0.0.1 \
  --directory samples/droid_one_rpl/cp2_m6_textured_review
```

| 文件 | 用途 | Git |
| --- | --- | --- |
| `textured_review.json` | 源合同引用、全部资产哈希与结果身份 | 跟踪 |
| `appearance_config.json`、`appearance.json` | 烘焙参数、覆盖率、材质近似和限制 | 跟踪 |
| `physics_invariants.json` | 编译模型物理一致性与网格局部坐标检查 | 跟踪 |
| `render.json`、`run.json` | 编码验证、对比图索引、环境与代码哈希 | 跟踪 |
| `config.json`、`events.json` | 沿用原 M6 配置和诊断证据 | 跟踪 |
| `timeline.json`、`evidence_traces.json` | 从已跟踪的原 M6 复制，可恢复 | 忽略 |
| `visual/` | 烘焙 UV OBJ、PNG 和原碗视觉网格副本 | 忽略 |
| `videos/`、`stills/`、`index.html` | 两机位各 616 帧的合成视频、对比图与交互网页 | 忽略 |

恢复先在临时目录重新生成并逐资产核对哈希，再补缺失文件；不同代码/渲染环境产生差异时拒绝覆盖。没有新的模型调用。

测试：`tests/test_astra_textured_review.py` 覆盖线性插值、罐身接缝、独立罐盖/罐底、内联 XML 与实际 OBJ 导入的不同 V 约定、贴图四象限/灰阶、罐身/罐盖/罐底的端到端颜色一致性，以及质量/摩擦/碰撞/时间步篡改拒绝；原 `tests/check_cp2_review_browser.cjs` 可通过 `CP2_REVIEW_URL` 对彩色页面检查实际视频解码与交互。
