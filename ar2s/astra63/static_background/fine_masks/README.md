# CP2-M7：纯 Astra 精细 mask 候选

这是M7的额外可选路径。用同一条episode、同样的双机位各8帧，比较更精细的前景排除是否能改善背景恢复。原粗mask、背景包及物理基线保留。

```text
原1280×720左眼图 + 机械臂/碗/罐/固定硬件的放大裁剪
  → Astra逐帧输出多边形、内部空洞、阴影、边界不确定性
  → 按像素中心约定转换到原图坐标
  → 紧贴物体mask / 单独阴影mask
  → 原图上按不确定性扩张2/4/6像素
  → 每2×2块只要有一个排除像素就保留，接入640×360背景处理
  → 同一双目深度、时间聚合、图像修补和MuJoCo合成
  → 新旧mask/背景对照 + 同一M5动态real/sim
```

原版在640×360上标多边形并统一扩张8像素，相当于原图约16像素。新版每次请求只处理一个时刻，同时给出原图与局部放大图；最多两个请求并发。裁剪区域由旧多边形的包围范围加40原图像素选取，旧轮廓只用于选择观察区域，不直接作为新mask。局部图最多放大2倍，长边不超过1280；放大不创造新像素证据，但有助于模型聚焦。

每个多边形声明自身使用的`image_id`，局部像素通过`(p+.5)*crop_size/sent_size-.5+crop_origin`还原。可以用多个多边形描绘夹爪和线缆、保留真实可见的内部背景空洞。透明碗不允许内部空洞：其整个投影范围都会影响背后画面。`moving_shadow`单独保存，仍参与最终前景排除。

`uncertainty`由Astra给出，低/中/高分别对应2/4/6原图像素的边缘余量；这是可替换的工程设定，不是经过标定的概率。JSON轮廓仍是模型候选，输出更密或排除面积更小均不等于像素精度已经验证。**没有调用SAM，也没有自动像素分割或边缘吸附。**

## 接口

```bash
# 本机运行环境：/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python
python -m ar2s.astra63.static_background.fine_masks \
  --annotate-output outputs/astra63_droid_checkpoint2/my_fine_annotations

MUJOCO_GL=egl python -m ar2s.astra63.static_background.fine_masks \
  --annotations outputs/astra63_droid_checkpoint2/my_fine_annotations/annotations.json \
  --output outputs/astra63_droid_checkpoint2/my_fine_background
```

标注阶段保留16次请求/响应及每张发送图片的尺寸、裁剪坐标、文件哈希。重复使用同一标注目录时校验配置/图片/响应，复用成功调用；不会自动重试失败调用、修改原回答或改用其他模型。新实验使用新目录。

### 已收到完整回复，但出现 `Hole outside outer polygon`

普通续跑会再次校验原回复。先保留失败目录，另建同深度的工作副本，确保输入清单里的相对路径仍有效。以下示例适用于已有 `inputs.json`、`cp2/`、`masks/` 的 R10 重建目录。在仓库根目录用 CP2 环境执行，先把 `src` 设为该目录。

```bash
b=$(mktemp -d outputs/fine-recovery-XXXXXXXX) &&
cp -a "${src:?}"/{inputs.json,cp2,masks} "$b/" &&
echo "$b" &&
python -m ar2s.astra63.static_background.fine_masks \
  --inputs "$b/inputs.json" --annotate-output "$b/masks" --repair-holes 0
```

**先用 0 检查预算。** 若存在可修正帧，程序会列出帧名并以非零状态停止，模型请求为 0。记录上方输出的副本目录。确认预算后，仍用同一副本执行下面的命令。例中上限为 3 帧，每帧只追加一次请求。若失败帧超过上限、原回复缺失或存在其他校验错误，程序在发请求前停止。

若看到 `Request payload differs`，先找回同一帧的 `request.json`、`request_transport.json` 和 `response.json`。程序会从原视频还原发送的图片，连同提示词和返回格式核对整份请求。换用其他帧的回复和传输记录会被拒绝。若一帧同时有越界孔和其他错误（如透明碗带孔），先交人工处理。增加预算无法解决这两种问题。

若看到 `Repair prior`，检查修正请求末尾的 `Prior JSON:` 与 `repair_history` 中原回复的 `text`。同一帧用相同图片请求两次，得到的轮廓也可能不同。程序在合并前比较完整 JSON，缺失、解析失败或不一致都会停止。保留现场，找回同一次运行的修正记录和原回复，不要拼接不同批次的文件。

```bash
python -m ar2s.astra63.static_background.fine_masks \
  --inputs "${b:?}/inputs.json" --annotate-output "$b/masks" --repair-holes 3 &&
MUJOCO_GL=egl python -m ar2s.astra63.static_background.fine_masks \
  --inputs "$b/inputs.json" --annotations "$b/masks/annotations.json" --output "$b/fine"
```

程序按原图和原回答定位越界顶点。模型只能给指定内孔返回新顶点，或用 `points=[]` 和理由明确建议去掉这个孔。程序保留外轮廓、其他内孔和全部其他标注，重新校验完整几何。全部帧通过后才可构建。若修正仍失败或中途断开，保留现场交人工核对，不要换副本反复请求。

在 `masks/repair_history/<机位>_<帧号>/` 查原回复。当前帧目录下的 `repair_context.json` 记录失败位置和原回复来源，`response.json` 保留真实补丁，`polygons.json` 是合成后的整帧。后续构建会重新合成并核对。修正通过后再次运行标注命令不增加调用。已生成的精细包使用下方缓存恢复命令，构建命令只接受新目录。

### 构建与复核

构建和缓存恢复只复用保存回答，新增模型调用及物理rollout均为0。默认输入为已有M7粗背景合同，逐层验证M1～M6源资产。背景图像、网格、视频和HTML均为可恢复缓存；物理不变量、原M5状态及M6时间轴/事件保持一致。

```bash
MUJOCO_GL=egl python -m ar2s.astra63.static_background.fine_masks \
  --restore-cache samples/droid_one_rpl/cp2_m7_static_background_fine_masks/background_package.json
```

`background_package.json`使用独立`static_background_fine_masks.v1` schema；`mask_config.json`记录原图级边缘余量，`config.json`记录沿用的背景处理参数，其旧全局`mask_dilation_px`为null表示不使用。`annotations/`保存模型证据，`masks/`保存三种原图分辨率二值mask，`comparison/`保存同图新旧覆盖和差异图。

`mask_comparison.html`可逐帧查看原图、旧mask、新mask（物体/阴影/实际排除/差异），以及新旧填补/来源检查背景；`index.html`提供新候选的完整动态对照。差异中的青色表示旧遮新保留，橙色表示新增排除。覆盖变化只是面积统计，不能替代边界验收。始终不可见的背景仍需补全，当前Telea产生的结构失真不会仅因mask细化而全部消失。

可显式运行模型A/B筛查：

```bash
python -m ar2s.astra63.static_background.fine_masks \
  --package samples/droid_one_rpl/cp2_m7_static_background_fine_masks/background_package.json \
  --review-output samples/droid_one_rpl/cp2_m7_static_background_fine_masks/review
```

每台机位审阅原视频帧0/120/240的原图、旧mask、新mask，以及两版背景/来源检查图。审阅独立于构建，不能自动当作独立真值验收。`review/`中的发送JPEG可由源资产重新编码并校验哈希；`--restore-cache`在恢复构建资产后也会补回这些图片，不重复模型调用。

本例有一份原始回答的内部孔洞越出外轮廓，被检查拒绝。之后用相同图片进行一次显式Astra修正，程序核对其他多边形和所有外轮廓不变。最终保留16个有效时刻及1份被拒绝的原回答，`annotations/repair_history/`和对应`repair_context.json`记录修正来源。不是自动重试，也没有静默裁剪或手工改写模型坐标。
