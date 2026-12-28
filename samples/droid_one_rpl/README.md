# 单条 DROID 样例：输入、CP1 场景、CP2 基线与 CP3 校正

**[离线回归与逐阶段审阅](regression/README.md)**　运行 `python scripts/astra_case.py`，查看 21 个阶段的输入、输出、预期值和人工复核材料。物理回归加 `--rebuild`。

重复执行：[简短脚本说明](../../scripts/astra_sample.md)。`python scripts/astra_sample.py cp2 outputs/my_cp2` 在新目录串行生成 CP2 基线。

检查点边界：[CP1 / CP2 / CP3](../../docs/astra-checkpoints.md)。CP2 截止 M7 静态背景；原 CP2-M8/M9 现归 CP3-M1/M2，历史实验包仍保留原路径与编号。

Episode：`RPL+32cba90c+2023-11-30-20h-49m-27s`。任务标注为 `pnp-table-to-bowl-cans`。

```text
droid_one_rpl/
├── source_data/            本例选用的原始 SVO、metadata、轨迹及标定原件
├── prepared_episode/       数据准备结果：转换后的视频、标定、轨迹和时间映射
├── cp1_m1_observations/     检查点 1 / 模块 1 的观测输出
│   ├── manifest.json      16 张预览的来源、时间、标定和像素映射
│   ├── contact_sheet.jpg  双机位预览拼图
│   ├── previews/          Git 跟踪的 16 张左眼 JPEG
│   └── full/              Git 忽略的完整观测包，约 1.08 GB
├── cp1_m2_scene_spec/      检查点 1 / 模块 2 的场景规格候选与调用证据
│   ├── scene_spec.json    初始时刻、对象范围、证据与相机信息
│   ├── summary.md         可读结果，语义仍待独立复核
│   └── inputs.json …      相对路径输入引用、原始回答、请求/响应及验证记录
├── cp1_m3_measurements/    检查点 1 / 模块 3 的尺寸候选与逐时刻筛选证据
│   ├── measurements.json 尺寸中位数、初始状态及未知项
│   ├── dimension_aggregation.json  可恢复缓存：各时刻估计和筛选理由
│   ├── pair_000/ …        跟踪原始响应、调用与图片索引；图片/解析结果可恢复
│   └── full/              Git 忽略的源 PNG 及本机已有原运行归档
├── cp1_m4_scene/          检查点 1 / 模块 4 的几何候选与建模方案
│   ├── scene_candidate.json  下游场景契约，未知尺寸保持建模假设
│   ├── build_plan.json       可零模型调用重放的参数方案
│   ├── appearance_projected/ 初版独立 color mask 对照
│   ├── appearance_m3_masks/  复用 M3 mask 的历史对照
│   └── appearance_dense_2mm/ M5 输入：2 mm 视觉网格与有色透射材质候选
├── cp1_m5_refinement/     双视角审阅、局部修改、选定场景及停止理由
│   └── neutral_geometry/ 另一次中性几何审阅；保留同一候选与原实验
├── cp1_m6_checkpoint/     可搬移场景包、实际资产验证和独立审阅材料
├── cp2_m1_replay_inputs/  现有机器人引用、有效动作目标和实拍时间对应
├── cp2_m2_physics_assets/ 凸碰撞资产、质量/摩擦假设、惯量和局部碰撞检查
├── cp2_m3_sim_scene/      已有机器人装配、控制映射、初态和双机位预览
├── cp2_m4_preflight/      回放前检查、独立试验日志及双机位运动学叠加
├── cp2_m5_dynamic_replay/ 首次完整动态回放、状态/接触日志与数值诊断
├── cp2_m6_replay_review/  双机位 real / sim 视频、事件与基线结果诊断
├── cp2_m6_textured_review/ 可选：CP1 彩色外观、同一 M5 状态与三方对比
├── cp2_m7_static_background/ 局部米制背景、覆盖审计与同一状态合成
├── cp2_m7_static_background_fine_masks/ 纯Astra原图＋裁剪的精细mask候选与对照
└── cp2_m8_parameter_identification/ 冻结真实观测、五组垫片摩擦回放与三方对比
```

- [source_data/](source_data/README.md)：约 28 MB，Git 跟踪；七个原始来源文件，含两路 SVO，未包含腕部视频。可用于重做数据准备，解码环境需另行安装。
- [prepared_episode/](prepared_episode/README.md)：约 12 MiB，Git 跟踪。原方法和 Astra 共用的已准备 episode 数据；包含解码导出、标定补充和时间对应的结果，不是 raw 完整解压目录，也不包含运行整个流程所需的全部模型/工具资源。
- [cp1_m1_observations/](cp1_m1_observations/README.md)：Git 跟踪的精简参考约 2.3 MB；本机 `full/` 内有 1,136 张完整眼图和全部索引，未跟踪。
- [cp1_m2_scene_spec/](cp1_m2_scene_spec/README.md)：可由 Git 跟踪的第三轮场景理解输出和调用证据；引用前两层数据，不重复复制图片。先看 [结果摘要](cp1_m2_scene_spec/summary.md)。
- [cp1_m3_measurements/](cp1_m3_measurements/README.md)：跟踪下游交付 `measurements.json` 和 8 个时刻的原始响应/输入证据；图片、重复解析的回答、筛选明细和摘要均为忽略的可恢复缓存。运行 `python -m ar2s.astra63.restore_measurements` 可离线重建，不调用 Astra。
- [cp1_m4_scene/](cp1_m4_scene/README.md)：跟踪几何场景交付、建模方案和调用证据；`appearance_dense_2mm/` 保存当前网格加密、实拍投影颜色与半透明材质候选；之前两个外观版本保留作对照。Blend、OBJ、渲染和图片不跟踪，可用保存方案重放到新目录，无需再次调用模型。

- [cp1_m5_refinement/](cp1_m5_refinement/README.md)：两次审阅、一次碗形局部修改后因证据不足停止；随后一次[中性几何审阅](cp1_m5_refinement/neutral_geometry/README.md)仍无法消除实拍边界歧义，没有追加修改。selected 候选、模型调用和修改过程跟踪，重数据缓存可零调用重放。

- [cp1_m6_checkpoint/](cp1_m6_checkpoint/README.md)：零模型调用导出两份场景，重新加载验证并生成双视角对照。Git 包含全部 32 份场景资产，检出后可直接用于 CP2。额外渲染和网页可按说明生成。技术验证通过；真实几何、尺寸与外观仍待独立验收。

各部分有独立的 `SHA256SUMS`，M1/M3/M4/M5/M6 顶层校验表只覆盖跟踪文件；M6 `scene_package.json` 另记录 32 份资产的路径、大小和哈希。数据流为 `source_data → prepared_episode → cp1_m1_observations → cp1_m2_scene_spec → cp1_m3_measurements → cp1_m4_scene → cp1_m5_refinement → cp1_m6_checkpoint`。CP1-M1～M6 已运行：M5 保留一次碗形修正，M6 交付技术可用的局部场景包；尺寸、摆放与外观仍待独立复核，CP1 尚未验收通过。

- [cp2_m1_replay_inputs/](cp2_m1_replay_inputs/README.md)：已运行第二个检查点的输入准备。引用 CP1 包、prepared 数据和已有 Panda/Robotiq 模型，保存 270 条有效命令、20.475 秒时间轴及双机位逐帧映射。合同、控制目标和报告拟跟踪；原始数组副本 NPZ 可恢复并忽略。尚未执行动态仿真。

- [cp2_m2_physics_assets/](cp2_m2_physics_assets/README.md)：已生成罐/碗碰撞片，保留有限支撑及两物体动态状态，保存质量/摩擦假设与惯量；1,042 个接触检查及局部落入试验通过。合同/配置/报告拟跟踪，网格/XML/HTML/轨迹缓存忽略并可恢复；没有机器人任务回放。

- [cp2_m3_sim_scene/](cp2_m3_sim_scene/README.md)：已装配现有 Panda＋Robotiq、M2 物理资产和标定相机，提供初态及执行器映射与双机位 real / sim 页面。JSON 合同/结果拟跟踪，XML/网格/预览可恢复并忽略；M3 本身不执行任务回放。

- [cp2_m4_preflight/](cp2_m4_preflight/README.md)：初态、FK 约定、时钟、2 秒静置、局部关节/夹爪响应及新混合接触检查通过；生成 8 组运动学投影材料。JSON 判定与数值拟跟踪，NPZ/PNG/HTML 可恢复并忽略。允许带已记录假设进入 M5，真实画面对齐及物理准确度仍未知；M4 本身不执行任务回放。

- [cp2_m5_dynamic_replay/](cp2_m5_dynamic_replay/README.md)：完整运行 20.475 秒、40,950 个物理步，保存 40,951 个状态。无引擎警告，接触/闭环预算内；罐侧倒的日志证据保留，不为任务成功调参。合同/配置/结果拟跟踪，NPZ 与数值网页可恢复并忽略；M5 自身不生成同步视频，后续材料见 M6。

- [cp2_m6_replay_review/](cp2_m6_replay_review/README.md)：两机位各 616 帧的同步 real / sim 合成视频、机位切换/逐帧/事件跳转网页和诊断证据。网格底部最高间隙仅 1.52 mm，末态侧倒且明确在碗外；CP2 工程范围交付，不等于任务成功或高保真。事件/时间映射与合同拟跟踪，曲线/视频/PNG/HTML 可恢复并忽略，未新增物理回放。

- [cp2_m6_textured_review/](cp2_m6_textured_review/README.md)：可选彩色回放。最终 CP1 的罐身/罐盖顶点色转成 UV 纹理，碗保留色调并采用明确的透明显示近似；相同 M5 状态、原 M6 时间映射和诊断。提供实拍／原统一配色／彩色版对比；合同和结果拟跟踪，网格、图片、视频与页面可恢复并忽略。

## 运行入口

原输入 builder 和 M1 都读取 `prepared_episode/`：

```bash
python -m ar2s.agents_visual.cli.build_raw_episode \
  samples/droid_one_rpl/prepared_episode --episode-id droid_one_rpl --camera ext1 \
  --artifact-root outputs/sample_input_check

python -m ar2s.astra63.observations \
  --sample samples/droid_one_rpl/prepared_episode \
  --output samples/droid_one_rpl/cp1_m1_observations/full
```

使用已安装对应依赖的 Python 环境。M1 默认输入现为 `samples/droid_one_rpl/prepared_episode`，拒绝覆盖已存在的 `full/`；新 checkout 可按上述命令生成，本机已有结果可直接使用。需要保留额外实验时，为 `--output` 选择 `outputs/` 下的新目录。

[CP2-M7 样例](cp2_m7_static_background/README.md)：双机位静态背景、可靠深度与未知区域，保留原物理基线；补全/遮挡仍待视觉验收。

[CP2-M7 精细mask候选](cp2_m7_static_background_fine_masks/README.md)：按用户选择的纯Astra路线细化轮廓，提供原图/旧mask/新mask及背景对照；保留原粗版与物理基线。

### CP3：反馈驱动的物理与抓取校正

[CP3-M1 参数辨识](cp3_m1_parameter_identification/README.md)：真实16时刻、五组垫片摩擦完整回放，0.75倍拟合/保留误差改善13.23%/15.92%，但0.5/0.75/2近似等价且均未完成抓取。保留所有候选与 `range_only` 结论，提供 real / 原基线 / 候选网页。

[CP3-M2 历史驱动抓取对齐](cp3_m2_grasp_alignment/README.md)：已运行 9 次新回放，用户复查后按任务验收优先的 V2 标准正式选用 c008；c009 留作历史对照，默认入口与场景引用已同步更正。原方法和原基线保留。
