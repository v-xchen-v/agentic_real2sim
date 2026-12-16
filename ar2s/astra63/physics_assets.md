# CP2-M2：碰撞资产与显式物理先验

**M2 把 CP1 的外形转换成可用于 MuJoCo 接触计算的资产，并固定质量、惯量、摩擦及其假设。** 已在同一条 RPL episode 上实现、运行和验证，输出见 [sample](../../samples/droid_one_rpl/cp2_m2_physics_assets/README.md)。这一步包含局部碰撞/落入试验；机器人尚未装配，也没有执行真机动作回放。

## 输入、处理和输出

```mermaid
flowchart TD
  M1[CP2-M1 ReplayInputs / 源文件哈希] --> V[核对 episode、坐标、CP1 完整资产]
  CP1[CP1-M6 米制几何 / 选定轮廓 / 初始位姿] --> V
  CFG[显式基线：质量 / 摩擦 / 数值配置] --> P[按总质量计算质心和惯量]
  V --> C[生成凸碰撞分片；保留碗腔和有限支撑]
  V --> P
  C --> X[碰撞专用 MJCF；两物体动态、支撑固定]
  P --> X
  X --> Q[编译 / 质量惯量核对 / 接触探针 / 局部落入试验]
  Q --> O[PhysicsAssets / 配置 / 报告 / 剖面对照页]
  O --> M3[CP2-M3：机器人、相机与完整场景装配]
```

| 输入 | 用途 |
| --- | --- |
| `cp2_m1_replay_inputs/replay_inputs.json` | 验证源数据与身份，继承 CP1 状态和坐标；不改动作或时间合同 |
| CP1 完整场景包 | 使用低面数几何和选定建模轮廓；保留高密度视觉网格引用、原始位姿及未解决问题 |
| [physics_baseline.json](physics_baseline.json) 或 `--config` | 独立于几何的质量、摩擦、数值接触配置与探针阈值 |

首版明确支持本例的一个 `closed_revolution` 和一个 `open_bowl`，以及局部矩形支撑。它不是任意 SAM 3D 网格的通用凸分解器。程序会验证选定轮廓与 CP1 实际 OBJ 顶点、体积匹配，旧轮廓或不同几何会被拒绝。

| 输出 | 内容及用途 |
| --- | --- |
| `physics_assets.json` | 下游入口：物体/支撑、碰撞片引用、原始世界位姿、惯量、质量/摩擦、来源与完整资产哈希 |
| `physics_config.json` | 本次使用的完整配置快照；质量与摩擦来源、未知项、数值设定都保留 |
| `collision/<object>/*.obj` | object-local 米制凸碰撞片；不再缩放，不替换 CP1 视觉网格 |
| `collision_scene.xml` | 可编译的碰撞专用 MuJoCo 场景：罐和碗有 free joint，有限支撑固定，无机器人/相机/控制器 |
| `validation_report.json` | 每件物体分片检查、实际编译质量/惯量、全部接触探针、落入结果与边界 |
| `collision_review.html` | 从实际源网格和碰撞片提取的纵/横剖面对照，可分别开关两层；不是实拍对照 |
| `probe_contacts.xml`、`probe_drop.xml`、`probe_drop_trace.npz` | 可恢复的独立试验夹具与轨迹证据；不作为机器人任务结果 |
| `run.json` | 实际运行、依赖版本、实现哈希、原摩擦默认值的代码来源 |

入口和配置/报告拟 Git 跟踪。OBJ、XML、HTML 与 NPZ 是确定性生成缓存，本地完整保留但忽略；`physics_assets.json` 仍记录它们的哈希，运行前须恢复。

## 为什么采用这些碰撞分片？

MuJoCo 对 mesh 进行凸碰撞。若直接加载整只碗的单个网格作为碰撞形状，凸包可能盖住碗口；视觉上看到开口并不意味着罐能落进去。

原 AR2S 路径通过 CoACD 做通用凸分解。本例的 CP1 已提供明确的旋转体轮廓，因此新增路径直接沿轮廓构造凸片，不调用 CoACD，也不修改原路径：

- **罐**：一根连续的凸中心柱，加沿高度和圆周分段的外层。中心柱半径取最小外半径；外层与中心柱内部不重叠。这样保留罐颈/卷边轮廓，也避免把完整物体切成一叠很薄的实心片。
- **碗**：碗底和沿内外壁轮廓分割的凸扇区；不跨过内腔。可合并的凸底层仅在凸包体积与原分片总和一致时合并，去掉不必要的内部切面。
- **支撑**：保持 CP1 原有 `0.46 × 0.68 × 0.025 m` 有限盒子，局部顶面 z=0，原世界顶面 z=−0.086 m。没有添加无限地面或扩大支撑。

当前圆周 48 段，罐 **433 片**、碗 **337 片**，加支撑共 **771 个 geom**。最大圆弧弦误差界分别约 **0.061 mm / 0.212 mm**，小于配置的 0.25 mm；碰撞体积较 CP1 的 96 段网格约小 **0.214%**。这些指标描述离散误差，不是实物重建精度。

分片较多是本版的代价。还没有证明它适合实时完整机器人仿真；M3/M4 应测量实际代价。后续若合并/简化碰撞片，需要保留内腔并重新运行这些检查，不能为了提速直接换成封口凸包。

## 质量、惯量和摩擦从哪里来？

用户确认没有实测值，同意先用明确记录的基线假设。默认配置如下：

| 参数 | 当前值 | 含义和限制 |
| --- | --- | --- |
| 罐总质量 | 0.05 kg | 轻罐基线假设；空/满、内容物和真实质量均未知，不由金属密度推得 |
| 碗总质量 | 0.25 kg | 轻质碗基线假设；材质、真实壁厚未知 |
| 两物体及台面的 friction | `[1.0, 0.005, 0.0001]` | 复用原 `SceneObject` 默认值；依次为滑动无量纲系数、扭转摩擦长度 m、滚动摩擦长度 m，均未实测 |
| `condim` | 6 | 启用上述三类摩擦；M3 加入机器人后须另记录接触对混合所得的有效值 |

配置中的质量范围仅为说明不确定性的示例，不是置信区间，也没有进行参数搜索。允许用 `--config` 提供另一份有来源的配置；标为 `measured` 时必须提供 evidence，不能无说明地把估计升级成测量。

惯量按 CP1 **低面数闭合几何的均匀体积分布**积分，再归一化到指定总质量。罐采用均匀填充外包络的近似，不声称恢复罐壁或内容物分布；碗采用建模壁/底材料体积的均匀分布。记录质心、完整惯量矩阵、主惯量、体积和等效密度。等效密度仅为质量/体积，不是识别出的材料密度。

每个动态 body 只写一个显式 `<inertial>`，所有碰撞 geom 的 mass 都为 0。M3 添加视觉 geom 时也必须 mass=0，避免按分片数或视觉网格重复增加质量。程序检查编译后的质量、质心和主惯量确实与声明一致；罐和碗都保留 free joint，不固定碗来制造任务成功。

## 碰撞如何验证？

1. 每片闭合、凸、体积为正；总碰撞体积与 CP1 几何差异小于 1%，并验证弦误差界。
2. 编译实际 XML，检查质量、质心、惯量和两个动态物体的自由关节。
3. 在固定的局部碗夹具里，用半径 2 mm 球做 **1,042 个**检查：沿中心进入、内壁各层/各角度及接缝应接触，内腔空处不应接触，近底位置应接触碗底。有限探针不能证明不存在所有小于探针尺寸的缝隙。
4. 让本次**实际罐碰撞资产**从碗口上方 15 mm 处释放，运行 1.5 s。罐底初始 z=113 mm，碗内底 z=8 mm；记录接触、位置、速度、警告。测试阈值为底部参考原点不低于内底超过 3 mm，最终高度偏差≤3 mm、横向偏差<5 mm、线速度≤0.02 m/s且无引擎警告。这里的底部位置是罐底轴心，不是任意倾斜姿态下全部顶点的最低点。

最终样例 1,042 项全部通过；落入后罐底轴心约为 **7.999983 mm**，瞬态最低约 **6.988136 mm**，末速度近零，无 MuJoCo 警告。这里仍有约 1.012 mm 的瞬态软接触穿入，不应描述为零穿透。该轴向夹具只验证当前碰撞/数值设置，不证明任意姿态的碰撞精度或机器人能抓成功。

验证确实能识别错误：自动测试把碗替换成单个凸包，检查会失败；删掉一个方向的壁片也会失败。

## 为什么没有直接沿用默认软接触？

最初的 20 ms 接触时间常数允许快速下落物体穿入毫米级薄片，随后内部切面产生反向接触力，罐子停在碗底以下。两个失败运行保存在 `outputs/astra63_droid_checkpoint2/cp2_m2_run01`、`run02`，没有删除或伪装成通过。

当前配置使用 **0.5 ms 物理步长、2 ms 接触时间常数、阻尼比 1、多点凸接触**，配合改进后的分片；积分器 `implicitfast`、Newton 求解器、100 次迭代、容差 1e−10，重力 −9.81 m/s²。`solimp=[0.9,0.95,0.001,0.5,2]`、margin/gap=0、priority=0、solmix=1。数值设定为解决局部碰撞稳定性而声明，不代表测得的接触柔顺性；没有根据抓取结果改质量、摩擦、初态或轨迹。

**M3/M4 必须保留这些设定，或明确记录并重新验证改变后的设定**，不能加载资产后悄悄退回更软的默认值。

## 运行、恢复与下游接口

本机使用 `/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python`。该独立 venv 通过 `--system-site-packages` 继承基础 Python 包，并在自身安装了 MuJoCo/Trimesh，不修改原数据准备环境。核心版本为 Python 3.10.18、NumPy 1.26.4、SciPy 1.15.3、Trimesh 4.12.2、MuJoCo 3.5.0；其余 M1 读取依赖沿用现有环境。

在能够运行 CP2-M1 的环境中，按 [requirements-cp2.txt](requirements-cp2.txt) 安装新增依赖。不需要 GPU、图形显示服务器、Blender 或模型 API；HTML 剖面直接从 OBJ 计算。

```bash
python -m pip install -r ar2s/astra63/requirements-cp2.txt
python -m ar2s.astra63.physics_assets \
  --replay-inputs samples/droid_one_rpl/cp2_m1_replay_inputs/replay_inputs.json \
  --config ar2s/astra63/physics_baseline.json \
  --output outputs/astra63_droid_checkpoint2/cp2_m2_reproduce
```

`--output` 必须是新目录且不能位于 M1/CP1/准备数据输入目录内。若碰撞探针失败，仍保存带 `blocked` 状态的完整诊断包，CLI 非零退出；不得将失败包当成可用物理输入。

新 checkout 先恢复 CP1 完整资产，再恢复本 sample 的忽略缓存：

```bash
python -m ar2s.astra63.physics_assets \
  --restore-cache samples/droid_one_rpl/cp2_m2_physics_assets/physics_assets.json
```

恢复过程在临时目录使用已冻结的 `physics_config.json` 重新构建、编译并运行探针，逐文件核对原哈希，只补齐缺失且完全相同的文件，不覆盖已有变更，不调用模型。若实现/依赖变化导致哈希不同，会停止并要求按原版本复现；新实验应写新目录。

```python
from pathlib import Path
from ar2s.astra63.physics_assets import load_physics_assets
assets, report = load_physics_assets(
    Path('samples/droid_one_rpl/cp2_m2_physics_assets/physics_assets.json'))
assert assets['readiness']['M2_asset_checks_passed']
# M3 复用 objects[*] 的米制局部碰撞、单个 body inertial、原始位姿和 contact 配置。
# collision_scene.xml 是可检查参考，不含机器人/相机；真正场景装配仍在 M3。
```

原机器人模型、M1 控制/时间合同、CP1 相机、几何和视觉外观均未改写；CP1 `not_accepted` 继续保留。下一步为 **CP2-M3：已有机器人与 MuJoCo 完整场景装配**。
