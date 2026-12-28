# 已实施的流程与交接

<a name="r13"></a>

## R13 · 从 CP1 场景包运行到搜索交付

在仓库根目录使用 Linux [CP2 环境](../../scripts/astra_sample.md)。新实验先按[下方示例](#r6-2)准备 `outputs/B/inputs.json` 和四项共享输入。程序使用清单所在目录保存本次产物，已有样例不会自动成为输入。CP1 场景包仍须提前准备。

```mermaid
flowchart TD
    A["rebuild · CP1 场景包"] --> M["CP2 · 装配与 M4 预检"]
    M --> RA["robot_alignment · 机器人与相机对齐"]
    RA -->|证据齐全| B["cp2 · M5 回放至 M7 粗背景"]
    RA -->|输入不匹配或缺证| X["停止，检查来源"]
    B --> C["masks · 精细标注"] -->|全部通过| D["fine · 背景构建"] --> E["motion · 运动观测"]
    C -->|仅内孔越界且整批预算充足| R["每个越界帧只修正一次"]
    R -->|全批复检通过| D
    C -->|其他错误或预算不足| S["停在 masks，保留现场"]
    R -->|修正失败| S
    E --> F["scan · 五档摩擦回放"]
    U["reuse · 已有 CP2、精细背景和运动观测"] --> F
    F --> G["publish · 发布 M8 对照和工作倍率"]
    G --> H{"有可用的工作倍率？"}
    H -->|否| I["保留 M8 诊断，停止"]
    H -->|是| J["search · M9 搜索、选取与验证"] --> K["search/index.html"]
```

**预览全流程**　不写文件，不请求模型，不执行仿真。只检查路径和已有运行的进度，完整的数据校验仍在执行阶段进行。

```bash
python scripts/astra_pipeline.py --mode rebuild --inputs outputs/B/inputs.json --dry-run
```

**一次运行到交付**　确认模型服务可用并选好预算后再执行。默认使用 `gpt-6.3-astra` 和本机 `http://127.0.0.1:4142/v1`。只有精细标注、运动观测和新提案会请求模型。

```bash
python scripts/astra_pipeline.py --mode rebuild --inputs outputs/B/inputs.json
```

<a name="robot-alignment"></a>

**只跑到机器人投影对齐**　新建实验时可在 M4 和 M5 之间停下。使用清单指定的已有实拍粗标注，零新增模型请求。查看 `cp2/robot_alignment/index.html` 和 `robot_alignment.json`。前两行是启动与查看，在本地查看器按 Ctrl+C 退出后，可用第三行继续到粗背景。

```bash
python scripts/astra_pipeline.py --mode rebuild --inputs outputs/B/inputs.json --until robot_alignment
python scripts/astra_sample.py view outputs/B/cp2/robot_alignment --port 8781
python scripts/astra_pipeline.py --mode rebuild --inputs outputs/B/inputs.json --resume --until cp2
```

[实测图示、指标含义与单独补算](./changes/R14-robot-alignment.md)。检查点会拒绝错机位、错帧、来源错配和缺失的对照图。粗标注尚无独立真值，分数只供诊断。常规 `rebuild` 会自动经过这里，`reuse` 和旧版进度保持原步骤。单独加 `--resume` 保持上次停止点。若启动时指定预算，续跑时保持相同参数。

**或先运行到粗背景**　以下为另一种启动方式，使用新目录。第一条只跑 CP2，不调用模型。第二条预览续跑命令，第三条才运行后续阶段。续跑不指定 `--until` 时会保留原来的停止点。

```bash
python scripts/astra_pipeline.py --mode rebuild --inputs outputs/B/inputs.json --until cp2
python scripts/astra_pipeline.py --mode rebuild --inputs outputs/B/inputs.json --resume --until search --dry-run
python scripts/astra_pipeline.py --mode rebuild --inputs outputs/B/inputs.json --resume --until search
```

| 方式 | 准备什么 | 首次尝试的上限 |
|---|---|---|
| `rebuild` | 清单里的回放和精细背景路径按示例填写，待程序生成 | 16 帧精细标注、最多 N 次局部修正（默认 0）、8 批运动观测、12 次提案。1 次基线、5 次扫描、最多 9 次新位移回放 |
| `reuse` | 同一实验目录内已有匹配的基线、精细背景及它们引用的完整上游文件，另有 `motion/observations.json` 及各批次记录 | 12 次提案。5 次扫描、最多 9 次新位移回放 |

两种方式都要求新建的输出位置未被占用。`reuse` 用 `--mode reuse` 替换 `--mode rebuild`，从 `scan` 开始，不能把已经有 `scan/` 或 `search/` 的历史目录当作新实验。使用 `--until publish` 可先看工作倍率，`reuse` 到此为止不会请求模型。额外摩擦补试默认关闭，需在首次运行时显式指定 [`--friction-sweep N`](./orchestration.md#friction-sweep)，续跑保持相同预算。

<a name="mask-repair-budget"></a>

**允许自动修正越界内孔**　仅适用于 `rebuild`。在新实验的启动命令中加 `--mask-repair-budget N`。默认 0，遇到越界即停。下面允许整次实验最多修正 3 帧，每帧最多追加一次模型调用。

```bash
python scripts/astra_pipeline.py --mode rebuild --inputs outputs/B/inputs.json --mask-repair-budget 3
```

全部合法时额外调用 0 次。只有 1 帧越界时追加 1 次，复检通过后自动进入 `fine`。有 4 帧越界时预算不够，追加 0 次并列出这些帧。缺原回复、发现其他错误或修正仍失败时停止。模型只能改指定的孔，外轮廓和其余帧保持原样。[实测与限制](./changes/R13.1-mask-repair-budget.md)

**续跑**　原命令加 `--resume`，保留相同的预算参数。`pipeline.json` 的 `config.mask_repair_budget` 是整次实验的上限，旧进度按 0 处理。已开始修正的帧在 `masks/repair_history/` 中各占一个名额，即使没有收到修正回复也不会再次调用。调整预算需另开实验，已有失败现场可另按 [R10.1](./changes/R10.1-fine-mask-recovery.md) 在副本处理。

<details>
<summary>本机示例 · 从已有实验准备 reuse 并预览</summary>

在仓库根目录用 Bash 执行。本例保持目录深度，使清单对共享素材和仓库机器人的相对引用仍然有效。原实验只读。只复制到新建目录，不带上旧扫描、搜索、进度或赢家。

```bash
(
  set -eu
  src=outputs/r10.2-recovery-FjMQtPcT
  dest=$(mktemp -d outputs/reuse-XXXXXXXX)
  echo "$dest"
  cp -a "$src"/{inputs.json,cp2,fine,motion} "$dest/"
  python scripts/astra_pipeline.py --mode reuse --inputs "$dest/inputs.json" --dry-run
)
```

</details>

**中断后看 `pipeline.json`**　`completed` 列出已交接的步骤，`current` 是最后启动但尚未确认完成的步骤。子进程返回非零时，`exit_code` 记录退出码。保留原清单与产物，用同一条命令加 `--resume`。不要同时在同一目录启动两个实验。

| 停在哪里 | 续跑行为 |
|---|---|
| `robot_alignment` | 报告已生成但进度未登记时，核对来源、指标和图片后直接登记。输出尚未生成时只重跑对齐，证据错配时停止 |
| CP2 其他步骤、背景构建、扫描或发布 | 跳过已经登记且仍有交接文件的步骤。当前步尚未留下正式输出目录时可再次启动，可能重新消耗该步的计算量。已有未登记的目录则保留现场并停止 |
| `masks` | 正常标注可请求缺失帧。进入[局部修正](#mask-repair-budget)后只检查已有回复并使用剩余名额，证据不完整时保留现场 |
| `motion` | 已有目录时只执行离线收尾。缺回复或回复错配即停，详见[分步排查](#r6-2) |
| `publish` 已结束但无工作倍率 | 保留 M8 诊断，不启动 M9。查看 `published/working_friction.json` |
| `search` | M9 自行核对本次实验、候选、调用历史和预算，再决定能否继续。已交付后再次续跑只核对关键交付文件，不发起新搜索 |

**怎么看结果**　打开 `search/index.html`，详情在 `search/alignment_report.json`。`pipeline.json` 的 `delivery.primary_task_success` 表示主搜索的仿真任务结果。`false` 可以伴随有效的诊断交付。补试单看 `delivery.friction_sweep`，视觉质量另行评价。[实现与验证记录](./changes/R13-pipeline.md)

<a name="r6-2"></a>

## R6.2 · 新实验如何指定输入？

**A 是历史样例 `samples/droid_one_rpl/`，B 是自己的实验目录。** 本例用 `outputs/B/`。如果只想重放已选 c008，走[固定入口](./README.md#独立复现入口)。如果要换一套输入做新实验，按下面三步走。

### 1. 给 B 写一份清单

在仓库根目录使用 [CP2 环境](../../scripts/astra_sample.md)。将下面的 JSON 保存为 `outputs/B/inputs.json`。清单内的相对路径从该文件所在目录算起。本例显式共享 A 的四份输入，材料清单和缺件处理见 [R5](#r5)。

```json
{
  "cp1_package": "../../samples/droid_one_rpl/cp1_m6_checkpoint/scene_package.json",
  "prepared": "../../samples/droid_one_rpl/prepared_episode",
  "stereo": "../../samples/droid_one_rpl/cp1_m3_measurements/rectified_stereo.json",
  "coarse_annotations": "../../samples/droid_one_rpl/cp2_m7_static_background/annotations",
  "baseline": "cp2/m5/replay_run.json",
  "background": "fine/background_package.json"
}
```

前四项可改成其他匹配的来源。共享 CP1 包时也共享包内的碗方案。最后两项是 B 的回放和精细背景，启动 CP2 时可以尚未生成。机器人和默认配置取当前仓库。除明示共享的输入和显式传入且匹配的冻结标注外，实验产物都放在 B 内。

### 2. 先预览，再按需运行

以下命令在同一 Bash 终端使用。**只看参数时，运行到 `--dry-run` 即可**，它会解析清单并打印 9 条命令，不创建实验产物。

```bash
export MUJOCO_GL=egl
b=outputs/B
inputs="$b/inputs.json"
python scripts/astra_sample.py cp2 "$b/cp2" --inputs "$inputs" --dry-run
```

实际重建会运行物理和渲染。CP2 共九步，包含机器人投影对齐，止于粗背景。M4 未通过就读 `$b/cp2/m4/preflight.json`，先解决失败原因。

```bash
python scripts/astra_sample.py cp2 "$b/cp2" --inputs "$inputs"
```

**需要新标注时才执行对应的 `--annotate-output` 命令，会请求模型。** 两种标注分别决定是否复用。已有匹配标注时跳过相应请求，将后续命令中的 `--annotations` 或 `--observations` 改为实际路径。已有 B 的精细包时也跳过构建。

```bash
# 可选，向模型请求精细标注
python -m ar2s.astra63.static_background.fine_masks --inputs "$inputs" --annotate-output "$b/masks"

# 用冻结标注构建精细背景，不请求模型
python -m ar2s.astra63.static_background.fine_masks --inputs "$inputs" --annotations "$b/masks/annotations.json" --output "$b/fine"

# 可选，向模型请求运动观测
python -m ar2s.astra63.parameter_identification --inputs "$inputs" --annotate-output "$b/motion"
```

精细背景默认取 `$b/cp2/m7/background_package.json`。目录布局不同时，该模块可以用 `--baseline` 点名 B 内的**粗包**，视频仍取清单。M8 的 `--baseline` 指 **M5 回放**，与 `--inputs` 同传会报错。精细标注绑定粗包，运动观测绑定精细包。即使是同一条视频，换包后也要核对标注来源，不能直接改摘要复用。

### 3. 扫描、发布、搜索

扫描会执行物理，发布会渲染，最后一条搜索可能发起模型请求并运行仿真。逐条检查上一步的结果。输出使用新目录，续跑同一搜索时保留原目录和输入。

**续跑时保留同一次搜索的历史和代码。** [M9 现在会检查](./changes/R06.2-pipeline-inputs.md#resume-fix) `$b/search/search_history.json` 的软链接。目标在搜索目录外或已经丢失时，程序会保留现场并停止。请找回同一次搜索的备份。若使用本次修复后的代码接手旧版实验，改用新的空目录，例如把下方最后一条命令的 `--output` 改为 `"$b/search-new"`。保留原 `experiment.json`，不要改写版本记录。

```bash
python -m ar2s.astra63.parameter_identification --inputs "$inputs" --observations "$b/motion/observations.json" --output "$b/scan"
python -m ar2s.astra63.parameter_identification --inputs "$inputs" --publish-from "$b/scan/identification.json" --output "$b/published"
python -m ar2s.astra63.grasp_alignment --inputs "$inputs" --m8 "$b/published" --output "$b/search"
```

| 要确认什么 | 先看哪里 |
| --- | --- |
| 观测是否完整 | `motion/observations.json` 和各批 `mapping.json`。本例每个机位应有 16 个不同索引，7 个拟合、9 个保留。 |
| 这次用了哪份回放和精细背景 | `published/identification.json` 的 `sources`。引用路径相对各自清单目录。 |
| 搜索实际用了什么 | `search/experiment.json` 的 `sources`、`zero_source`、`working_friction`。核对碗方案、外观、时间轴及 [R4 候选](#r4)。 |

单独传 `--m8` 会沿用历史样例模式。切换实验时要在各步都传 `--inputs`。

**中断后怎么继续？** 保留旧目录，先看下面的文件。[第一次复验](./changes/R06.2-pipeline-inputs.md#review)说明如何确认目录来源，[第二次复验](./changes/R06.2-pipeline-inputs.md#review-2)说明如何识别放错机位的回复。

| 遇到的情况 | 怎么处理 |
| --- | --- |
| 精细标注只完成了一部分 | 保留 `masks/annotations.json`、`config.json` 和各帧目录，重跑原精细标注命令。已有成功回复会被核对和复用，缺回复的帧可能发起新请求。若回复与旧轮廓冲突，先找回同版备份。 |
| 运动标注的回复都已返回，清单没写完 | 保留 `motion/observations.json` 及各批次文件，用下方收尾命令补缺项。若有回复缺失或错位，先恢复该批文件。 |
| 标定不一致 | 按报错的机位核对 CP1 场景包与 M3 的 `cameras.json`，包括 `K_left`、`T_left_camera_from_world` 和 `eye_size`。恢复同版场景或从选定的 CP1 重新构建。 |
| 搜索目录已有候选或历史 | 续跑要保留匹配的 `search/experiment.json`、输入和代码。记录丢失时从同一次运行的备份恢复，或换一个空目录重新开始。不要给旧候选补写当前实验的来源。 |
| 搜索已记录 `astra_stop`，但缺少 `selected_alignment.json` | 使用包含 [R8 修复](./changes/R08-search-budget.md#resume)的同版代码和输入重跑搜索命令，程序会从已有候选中补选。若停止记录与 `pending` 等状态冲突，保留现场、核对同版备份。旧版目录请勿修改版本记录强行续跑。 |
| 输出位置与输入冲突 | 将输出放在 B 下的独立目录，例如 `$b/search`。避免写到 M1–M7、彩色前景等上游包内，包括它们的子目录。 |
| 视频机位不匹配 | 检查精细背景和发布包的 `render.json`，保留各机位原始文件名。恢复同版包或重建，避免手改路径或摘要。 |

下面的 M8 命令只在标注目录内校验并补齐记录，不使用 `--inputs`，不请求模型。之后按第 3 步带上原清单执行扫描。

```bash
python -m ar2s.astra63.parameter_identification --finalize-observations "$b/motion"
```

<a name="r5"></a>

## R5 · 从已有 CP1 场景启动 CP2

**先确认拿到了完整场景包。** 当前样例沿用同一条 DROID 记录的动作和标注，运行到粗背景。无需重新调用模型。

```text
确认场景和末步输入在位
  → M1 整理动作 → M2 碰撞资产 → M3 装配 → M4 预检
                                          ├─ 未通过 → 停止，保留诊断
                                          └─ 通过 → robot_alignment → M5 回放 → M6 对照 → 彩色前景 → M7 粗背景
```

### 准备哪些材料？

除机器人外，路径相对 `samples/droid_one_rpl/`。版本与来源见 [R3 输入对照](./02-baseline.md#r3-inputs)。

| 输入 | 到哪里拿，缺了怎么处理 |
| --- | --- |
| CP1 场景 | [CP1-M6](../../samples/droid_one_rpl/cp1_m6_checkpoint/README.md) 提供 `scene_package.json`、`validation_report.json` 和清单中的 32 份资产。只检出 Git 还缺 22 份，见下方领取办法。 |
| 机器人 | 从同版仓库取 `assets/robot/franka_emika_panda/` 和 `assets/robot/robotiq_2f85/`，含 XML、网格及许可证。 |
| 动作与标定 | 从 Git 取完整 [prepared_episode/](../../samples/droid_one_rpl/prepared_episode/README.md)，包括 `trajectory.h5`、双机位视频、时间戳和相机内外参。M1 据此重建命令表、时间映射和 `recorded_streams.npz`。M7 另读 Git 中的 `cp1_m3_measurements/rectified_stereo.json`。 |
| 区域标注 | 从 Git 取 [CP2-M7](../../samples/droid_one_rpl/cp2_m7_static_background/README.md) 的整个 `annotations/`，含 ext1、ext2、supplemental 的原回复、请求和配置。已有 CP1 包包含外观网格，仅重做外观时才需要 [CP1 区域轮廓](../../samples/droid_one_rpl/cp1_m4_scene/appearance_m3_masks/README.md)。 |

**什么会调用模型？** 默认九步复用标注，M7 从视频重建配图。单独选择 [`--annotate-output`](../../ar2s/astra63/static_background/__main__.py#L18-L24) 才会新请求粗标注，补充遮罩还需另行取得。精细标注绑定原粗包，不会自动用于新输出。

<details>
<summary>只有 Git 文件，怎样补齐 22 份场景资产？</summary>

向样例维护者领取与本版清单匹配的 CP1-M6 包，保留相对目录。已有[固定回放输入包](./README.md#独立复现入口)时，可以在干净检出里只取 CP1 部分。下面的 Bash 命令在仓库根目录运行，仅适用于缺少这 22 份文件的情况。包在仓库外时将 `C008_INPUTS` 设为绝对路径。

```bash
(
  set -eu
  pack=${C008_INPUTS:-"$PWD/outputs/pipeline-refactoring/fresh-20261218T075807Z/c008-inputs.tar"}
  printf '%s  %s\n' 9750fc7ec43c1d78c1482e144be8ae18c2e32eebcdbb7d34f895b54d22975d6d "$pack" | sha256sum -c -
  tar --keep-old-files -xf "$pack" --wildcards 'samples/droid_one_rpl/cp1_m6_checkpoint/*'
)
```

没有同版包时，可按 [M6 恢复说明](../../samples/droid_one_rpl/cp1_m6_checkpoint/README.md)从 M5 和 Blender 重新导出并验证。重建可能改变文件摘要，应保留整套新清单和验证报告。下面的入口使用样例目录，新实验按 [R6.2](#r6-2) 指定清单。

</details>

### 怎样运行？

在仓库根目录使用 [CP2 环境](../../scripts/astra_sample.md)。预览只打印命令，不读资产。第二条命令会实际运行物理和渲染，需使用新输出目录。

```bash
python scripts/astra_sample.py cp2 outputs/my_cp2 --dry-run
python scripts/astra_sample.py cp2 outputs/my_cp2
```

[入口](../../scripts/astra_sample.py#L84-L91)先检查场景资产和末步要用的标定、标注文件是否存在。缺件时按提示补齐即可重试。内容和来源由 [M1](../../ar2s/astra63/replay_inputs.py#L99-L139)、[机器人投影对齐](#robot-alignment)和 [M7](../../ar2s/astra63/static_background/bundle.py#L85-L123)核对。M4 返回 `blocked` 时，先读 `m4/preflight.json` 的失败项，修好后换新目录运行。正常结束检查 `m7/background_package.json` 和 `m7/index.html`。[本轮验证范围](./changes/R05-cp2-inputs.md)

<a name="r4"></a>

## R4 · 扫描写出工作摩擦，搜索直接读取

**给 M9 指定 M8 发布目录即可传递工作倍率。** [M8 扫描](../../ar2s/astra63/parameter_identification/bundle.py#L168-L183)自动写出 `working_friction.json`。[发布](../../ar2s/astra63/parameter_identification/artifacts.py#L45-L92)补充视频并更新交接文件。无需手工挑候选、复制文件或先跑整包校验。

```text
M8 选出工作候选 → M9 验证交接 → 复用同一候选作为 c000 → 固定倍率，只搜索位移
```

### 为什么要留这些文件？

| 文件 | 在这次实验里起什么作用 |
| --- | --- |
| `working_friction.json` | M8 声明工作候选。历史样例选出 `mu_0p75`，[重建副本](./changes/R10.3-friction-scan.md)选出 `mu_2p00`。两者均为 `range_only`，多个倍率表现接近，真实材料系数仍未知。 |
| `cache/states.npz` 和 `cache/contacts.npz` | M9 [复用](../../ar2s/astra63/grasp_alignment/executor.py#L55-L73)所选倍率下的零位移状态和接触记录作为 c000。改变位移后，使用同一候选的垫片参数重新仿真。 |
| `experiment.json` | [首次搜索记下输入和设置](../../ar2s/astra63/grasp_alignment/experiment.py#L101-L146)，这一步叫冻结。续跑时对照这份记录。更换 M8 包或源码版本请使用新输出目录。 |
| `alignment_report.json` 和 `render.json` | 报告中的 `working_friction` 与实验记录一致。`source_M8_display_candidate` 指向对比视频中间一栏的来源。 |

初始化就是读入实验需要的资料。文件名相同，内容也可能不同，例如把 0.50 倍的接触记录复制到 0.75 倍目录。**摘要**是从文件内容算出的一小段值。程序对照 M8 清单里的摘要，就能发现文件被换过。启动搜索只核对当前候选的五份文件和必要的元数据，其他倍率的轨迹留到整包检查时再读。

### 怎么运行？

在仓库根目录的 CP2 环境运行。下面会启动真实搜索，可能调用模型和仿真。只想复核代码时用[离线测试](./changes/R04-working-friction.md#checks)。

```bash
export MUJOCO_GL=egl
m8=samples/droid_one_rpl/cp2_m8_parameter_identification
python -B -m ar2s.astra63.grasp_alignment --m8 "$m8" --output outputs/astra63_droid_checkpoint3/new_alignment
```

省略 `--m8` 时读取历史样例。仅传 `--m8` 时基线和精细背景仍须与样例匹配。切换整组输入时，请同时传 [`--inputs`](#r6-2)。发布视频必须展示交接文件指定的候选。[R10.4](./changes/R10.4-working-friction.md) 允许新搜索使用 M8 选定的倍率，固定 c008 回放仍使用历史 0.75 倍。

**可选补试**　新搜索加 `--friction-sweep 2`，只在整轮任务未成功时固定最佳合格非零位移，按 M8 拟合顺序最多再试两档，成功即停。[何时补试与何时停止](./orchestration.md#friction-sweep) · [结果与预算](./changes/R10.5-friction-sweep.md)

**交付或排查缺件时**，可单独核对全部候选、视频及上游来源。沿用上面的 `m8` 变量。

```bash
python -B -m ar2s.astra63.parameter_identification --validate "$m8/identification.json"
```

<a name="r2"></a>

## R2 · 正常执行和中断恢复共用候选结算

同一份 c004 评价，旧版在恢复后会多进入一次提案函数。重启先核对[计数与获准时的预算](./changes/R12.2-w4-contract.md#review-2)，再查[提案能否解释实际位移](./changes/R12.2-w4-contract.md#review-3)。遇到冲突就保留现场并停止。核对通过后，两条路径都由 [`settle_pending()`](../../ar2s/astra63/grasp_alignment/search.py#L177-L202) 确认候选、更新计数并清除 `pending`，随后再判断是否继续。

```text
接受提案 → 先保存 calls、attempts、pending
                    ↓
             读取 pending ← 重启时有待结算候选
                    ↓
     核对提案、候选和已有记录 ── 错配或损坏 → 报错，保留 pending，停止
                    ↓
     复用结果、重评已有执行或执行新实验
                    ↓
     有效则更新 stale，无效则保留原计数
                    ↓
     保存候选和计数，同时移除 pending
                    ↓
          判断预算与停止条件 ← 重启时已结算
```

初始 c000 单独保存，不占提案预算。这个例子中，正常、写入前恢复和已有候选的恢复都在 `stale=3` 时停止。若 c004 目录里是 c003 的评价，或评价只写了一半，程序会在结算前停下，保留 `stale=2`。[R1 基线](./02-baseline.md#r1) · [R2 对照、验证与回退](./changes/R02-search-recovery-fix.md) · [各类文件如何处理](./orchestration.md#recovery)

## 交接改动 · 固定回放 c008

**原来**　拿到脚本和历史选定方案，操作者还要从旧工作区寻找缺失资产。**现在**　提供固定输入包、校验值、[可复制的命令](./README.md)和[交付检查](./verify_c008.py)。业务逻辑保持 `079bc54`。这是交接改动，未在原脚本中增加自动下载或自动重试。

```text
核对包摘要 → 新目录检出指定版本 → 仅补包内文件 → 原入口回放
  → 成功退出后检查状态、视频、页面 → 按需人工评估
任一步失败即停，保留当前记录，不修改原样例
```

### 从诊断到复用

1. 取[正常回放](./02-baseline.md)成功打开的样例文件，与 Git 忽略项求交，得到 1,966 个文件，合计 1,918,726,495 字节。包括启动时仅用于校验的历史产物。记录 `inputs.sha256` 并生成 `c008-inputs.tar`。这是本路径验证过的一组充分输入，最小集合未知。
2. 在第二份干净 checkout 解包，只移走 `cp2_m9_grasp_alignment/candidates/c000/cache/closure.json`。`missing-one` 在 1.15 秒内退出 1，未生成结果目录。还原该文件，核对清单后同一命令 `declared` 退出 0，151.40 秒。与 `bundle` 用 `diff -rq` 比较无差异。
3. 对正常输出调用 `verify_c008.py` 通过。另在副本保留报告、状态和页面引用的其他文件，单独缺 `videos/ext2.mp4`。检查脚本退出 1，点名缺失的视频。这个对照验证的是交付检查，未重新制造渲染故障。

**本机证据**　与[基线](./02-baseline.md)同目录。`package.log`、`package.sha256`、`missing-one.log`、`declared.check.json`、`delivery-negative.log`。当前输入包保存在 Git 忽略的输出目录，外部接手者需另取。版本变化时重新核对文件清单，无法解释差异时按[决策记录](./decisions.md)回退。

### 说明里的命令能直接用吗？

从 README 原样截取 Bash 段，在第三份新 checkout 使用空 HOME、同一解释器和输入包，包含准备与检查共 181.03 秒，退出 0。三份成功结果各 44 个文件，逐文件比较相同。用 Chrome 138 在第二和第三次成功生成的页面上点击从 7 秒播放，确认两个机位均播放到 7.25 秒以后，再点击暂停并核对两路状态。

这次执行由整理说明的同一 Session 发起。它验证了命令可以直接运行。新 Session 能否仅凭说明完成，以及人工对画面质量的判断，仍待验收。

- 记录目录为 `outputs/c008-zBXzboMz/`。在本机打开 `result/index.html` 可查看结果，`check.json` 保存检查结果。
- 基线证据目录下的 `entry.sh`、`entry.time`、`entry.log`、`entry.browser.json` 保存原命令与实测结果。
