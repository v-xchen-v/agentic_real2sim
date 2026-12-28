# Astra 从观测到交付 · 目标架构与重构计划

**[R13 · 按清单执行新实验](./changes/R13-pipeline.md)**　[运行指南](./03-workflow.md#r13)涵盖从已有 CP1 重建、复用 CP2、按阶段停止和续跑。历史固定回放与 R10 首次验收记录独立保留。

[项目首页](./README.md) · [七项判断](#questions) · [目标流程](#target) · [实施顺序](#backlog) · [R1 与 R2 联合审阅](./changes/R02-search-recovery-fix.md) · [R3 输入来源](./changes/R03-input-sources.md) · [R4 工作摩擦](./changes/R04-working-friction.md) · [R5 场景交接](./changes/R05-cp2-inputs.md) · [R6 分工与进展](#next) · [固定回放原决策](#fixed)

**[R10.5 · 固定位移，按需补试摩擦](./changes/R10.5-friction-sweep.md#run)**　重建副本从 2 倍 M8 发布包接续，M9 选中 c009，仿真任务和技术交付通过。整轮已有 8 个成功位移，未触发换档。人工未复核。[首次独立重建](./changes/R10-independent-handoff.md#rebuild-first)在精细标注处停止的结果保持不变。

**[R10 · `reuse` 首次验收](./changes/R10-independent-handoff.md#reuse-first)独立运行与技术交付通过，仿真任务成功，人工未复核。** 接手同版 CP2 后重新扫描、发布并搜索，选中 [c007](./changes/R10-independent-handoff.md#c007)。[两处链接修复已通过离线复验](./changes/R10-independent-handoff.md#page-links)。

**[R9 双机位交接](./changes/R09-visual-review.md)已核对版本，人工未复核。** 旧版 ext2 能通过规格检查，R9 对照已有清单拦截了错版。实拍只对照到第 606 展示帧。

**[R8 停止后续跑修复](./changes/R08-search-budget.md#resume)已离线通过，待人工复核。** 选择结果写入前后中断，重启均沿用已保存的停止决定。越界拒绝仍按剩余预算继续。

**[R7 固定调用补证](./changes/R07-fixed-llm-calls.md)已离线通过，待人工复核。** 44 份 Git 记录可核对，复用前仍须确认产物来源。[R10 的运行选择](./changes/R07-fixed-llm-calls.md#r10)。

[R6.3 双目录隔离复验](./changes/R06.3-input-isolation.md#recheck)已通过，按用户要求跳过本轮 Review，未签收。 [R6.2](./changes/R06.2-pipeline-inputs.md#resume-fix) 补修后，M9 拒绝外部历史和断链。[旧版搜索目录处理方法](./03-workflow.md#r6-2)。固定 c008 的新 Session 独立验收另行安排。

**整条流程做到什么程度？** 给定这条 DROID 样例、声明的外部资产和运行方式，接手者能从指定检查点继续，知道每步读了哪次运行的结果。程序能拦住混用输入、漏检和重复操作，留下完成或失败的依据。技术交付、仿真任务成功、独立质量判断分别报告。

**先发现可复用的决策，再选择实现。** [R12](./workflow-discovery.md) 列出 W1–W6 六项候选。[R12.1](#r12-1) 追溯 W4 的历史决策，[R12.2 W4](#r12-2-w4) 核对当前程序。人选定实验方向后，程序可以在预算内组织搜索。[第五轮续跑补修](./changes/R12.2-w4-contract.md#recheck-5)通过技术复核。

<a name="plan"></a>

## 目标架构与重构计划

2026-12-18 · 初始规划依据代码 `079bc542f59bd1cfbdd26ccf564a4c40cfeced2c`、配置、测试和已有证据。各项最新进度及版本见[实施顺序](#backlog)。

<details>
<summary>五条路径的现状与证据范围 · 点开查看每段已验证到哪里</summary>

沿用[检查点定义](../astra-checkpoints.md)。输入从 `prepared_episode` 开始。原始数据下载、任意新视频泛化、真机验证和修改原 AR2S 均在本轮范围外。历史 `cp2_m8`、`cp2_m9` 分别对应 CP3-M1、CP3-M2。

| 路径 | 已有证据 | 尚未证明 |
| --- | --- | --- |
| CP1 观测 → 场景包 | [观测导出](../../ar2s/astra63/observations.py#L224)核对采集时间和标定。[场景理解与估尺](./fixed-llm-calls.md)有保存的回复和离线检查。[建模](../../samples/droid_one_rpl/cp1_m4_scene/README.md)、[局部修正](./half-agentic.md#edit)和[导出](../../samples/droid_one_rpl/cp1_m6_checkpoint/README.md)有历史记录。 | 新环境能否备齐 Blender、几何与外观所需的区域标注。碗高仍是建模假设，技术导出后 CP1 仍为 `not_accepted`。 |
| CP2 场景包 → 原动作基线 | [`cp2`](../../scripts/astra_sample.py#L19-L36) 串联九个模块，含 [R14 投影对齐](#r14)，依赖已有机器人、动作、标定和标注。[脚本测试](../../tests/test_astra_sample_scripts.py#L19-L30)检查参数传递。[历史首次回放](../../samples/droid_one_rpl/cp2_m5_dynamic_replay/README.md)与 [R10 重建](./changes/R10-independent-handoff.md#rebuild-first)均执行完整，罐侧倒。 | 首次重建在精细标注处停止。[R10.1 副本](./changes/R10.1-fine-mask-recovery.md)已生成精细包。[R10.2](./changes/R10.2-motion-observation-recovery.md#review)已恢复 8 批观测，通用来源校验待补。 |
| CP3-M1 基线 → 工作摩擦 | [`build`](../../ar2s/astra63/parameter_identification/bundle.py#L105-L183)核对观测、重跑基线和预定网格。[R4 交接](./03-workflow.md#r4)直接写出工作候选。[R10 `reuse`](./changes/R10-independent-handoff.md#reuse-first) 自动发布 0.75 倍。[R10.3 重建副本](./changes/R10.3-friction-scan.md)选出 2 倍。两次均为 `range_only`，[R10.4](./changes/R10.4-working-friction.md) 已验证两档交接。 | [历史交接文件](../../samples/droid_one_rpl/cp2_m8_parameter_identification/working_friction.json)的原生成命令未确认，真实材料系数未辨识。 |
| CP3-M2 反馈搜索 → 选取 | [历史提案](./half-agentic.md#proposal)、[恢复对照](./orchestration.md#patience)和[人工改判](./human.md#selection)可查。历史样例按 V2 重排后从 c009 改为 c008。[R10 `reuse`](./changes/R10-independent-handoff.md#reuse-first) 按 V2 从头搜索选中 c007。[重建副本](./changes/R10.5-friction-sweep.md#run)用 2 倍选中该次的 c009。 | 两次新搜索的保留点均来自同一 episode，未验证泛化。历史样例中 c009 的验证只属于该候选，[固定 c008 保留集状态](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/validation.json)为 `not_evaluated`。 |
| 已选 c008 → 固定交付 | [同机实跑](./03-workflow.md)使用匹配的外部输入包，复用 c000，只重算 c008。三次各 44 个文件一致，两路视频可播放。[缺件对照](./02-baseline.md)保留首次失败。 | 待新 Session 独立验收。没有重做候选搜索，画面质量和物理真实性仍需各自的证据。 |

</details>

**最容易误判的交接点**　`--output` 选择输出位置，单独传 `--m8` 仍沿用历史样例的碗方案和背景。切换整组输入时，[指定同一份清单](./03-workflow.md#r6-2)，再用 `--m8` 选择本实验发布目录。实际来源见搜索目录的 `experiment.json`。

<a name="questions"></a>

### 七项判断

| 问题 | 当前依据与建议 | 如何检验 |
| --- | --- | --- |
| 1. 哪些 Workflow 要显式化？ | **调整交接，保留检查。** 按 [CP1 导出](../../ar2s/astra63/checkpoint.py#L101)、[CP2 预检](../../tests/test_astra_preflight.py#L29-L36)、CP3 [选取](../../ar2s/astra63/grasp_alignment_review/selection.py#L17-L53)分别报告场景导出、回放基线、任务完成三种结果。失败保留原因。 | R3–R6、R10。预检失败不能进入动态回放。首次抓取失败仍可留下基线。只给 c009 只能返回诊断结果。 |
| 2. 哪些 Orchestration 要统一？ | **调整。** 统一检查点之间的输入选择、来源校验和失败出口。保留已有 CP2 顺序。搜索循环自己管理恢复和预算（12 次调用、含零偏移在内共 10 个配置），[固定回放](../../scripts/astra_replay_c008.py#L28-L70)保持独立入口。 | R1–R6。新输出配旧来源要显式拒绝或明确声明复用。固定回放必须零模型调用，搜索恢复不能多发一次提案。 |
| 3. 哪些 State 要持久化？ | **调整。** [R2 已统一候选与计数写回](../../ar2s/astra63/grasp_alignment/search.py#L177-L202)。同一条结果只结算一次，恢复前先核对提案与保存的结果。 | R1、R2。比较中断前后候选、`calls`、`stale`、`pending`、停止原因及后续调用。只比较最终候选会漏掉差异。 |
| 4. 哪些固定 LLM 调用要规范化？ | **保留分工，补证记录。** [场景一次、尺寸逐组](./fixed-llm-calls.md)，[建模方案](../../ar2s/astra63/scene_builder.py#L266-L279)、[背景标注](../../ar2s/astra63/static_background/__main__.py)与[运动标注](../../ar2s/astra63/parameter_identification/observations.py#L191-L224)分别区分新请求和复用。逐调用核对图片身份、实际模型、Prompt、输出结构、超时、失败与重试来源。 | R7。错时刻引用应拒绝，尺寸证据不足保留未知。复用回复不应发新请求。历史模型参数不能用当前默认值补写。 |
| 5. 哪些半 Agentic 决策要重设？ | **保留动作限制，澄清停止条件。** [修形](./half-agentic.md#edit)只允许局部编辑，程序复检各视角。搜索只允许按反馈选父候选、位移或停止。[校验](../../ar2s/astra63/grasp_alignment/proposer.py#L38-L49)接受部分非零停止值，调用者停止而不执行。 | R8。对比零值停止、合法非零停止、越界提案的调用与执行次数。优先保持已有合法停止行为，若改为拒绝须另评估预算变化。 |
| 6. 哪里值得引入 Agent？ | **暂不引入。** [Astra 配置](../../ar2s/astra63/grasp_alignment/experiment.py#L16-L24)额外取景次数为 0。原 [AR2S 取景 Agent](./agentic.md)仅作对照。目前没有足够证据表明固定视角阻碍了这次决策。 | R11。若出现遮挡导致的诊断失败，再对照固定视角与最多三次只读渲染。限制成本，禁止改物理和评分，证据不足交给人。 |
| 7. 哪些 Human 判断要保留？ | **保留。** 人决定是否接受几何假设、视觉对齐、释放与碰撞表现及标准变更。程序按[既定任务规则](./workflows.md)评分。复核者记录候选、状态版本、机位与时间窗。 | R9。按[人工复核办法](./human.md#review)通过则登记相应版本，退回则带证据定位，遮挡或无回复保留未复核，不升级质量结论。 |

<details>
<summary>State 的读写责任与失效条件</summary>

- **来源**　各阶段发布时保留输入和输出清单、版本与摘要。下游启动前核对 episode、标定、时间、机器人指令和资产。场景、控制或冻结配置变化时重新取证。[`Experiment.freeze`](../../ar2s/astra63/grasp_alignment/experiment.py#L101-L146)已检查多项来源和代码变化。保留旧目录，新实验另开目录。
- **搜索**　调用前保存模型当时看到的记忆与图像引用。接受提案后保存调用计数、尝试和 `pending`。评价后由同一处提交候选、更新连续未改善次数并清除 `pending`。恢复先读已提交状态和对应评价。[已记录的停止](./changes/R08-search-budget.md#resume)在选择结果写入前也生效。来源冲突或文件损坏时停止并保留现场。`pending` 不能直接等同于“还没有执行”。
- **可重算与临时状态**　最佳候选和剩余预算可从同版历史与规则推导。渲染器实例和进程内数组可重建。保留原始状态、接触、评价、已用回复和选择版本。重新评分时另存结论，旧候选的验证不随新选择迁移。

</details>

<a name="target"></a>

### 目标流程

实线表示已有模块或已记录的数据流，虚线表示要补的交接和恢复约束。图中各阶段仍可单独运行。

```mermaid
flowchart TD
    obs["准备好的观测、时间和标定"] --> scene["CP1 固定模型调用与建模<br/>局部修形后程序复检"]
    scene --> package["技术导出的场景包"]
    package -.-> inputs["明确本轮场景、机器人、动作和标注来源"]
    inputs -.-> check["CP2 装配与预检"]
    check -->|不通过| fail["保留原因，停止依赖该结果的步骤"]
    check -->|通过| baseline["首次回放，保存状态与接触"]
    baseline --> coarse["诊断与粗背景"]
    coarse -.-> bg["核对精细背景与本轮来源"]
    baseline --> grid["CP3 冻结观测并扫描摩擦"]
    bg -.->|新标注时使用| grid
    grid --> handoff["扫描与发布写出 working_friction.json"]
    handoff -->|发布包校验通过| search["受限提案、执行、评价"]
    handoff -->|候选或缓存错配| fail
    bg -.-> search
    search -.-> state["一次提交候选和计数"]
    state -.->|仍有预算且需要继续| search
    search -->|主动停止或预算已尽| select["程序按任务门槛选取"]
    state -.->|停止| select
    select -->|无合格对齐候选| fail
    select -->|仅诊断| diag["留存失败证据"]
    diag -->|已启用且有合格位移与备选倍率| sweep["固定一个位移，按拟合排序补试摩擦，首次通过即停"]
    sweep --> evidence["单列补试结果，保留主搜索的选择和验证"]
    select -->|通过| review["交付检查与人工复核"]
    review -->|交付齐全| done["分别报告技术交付、任务与人工结论"]
    archive["历史选定的 c008 与匹配输入包"] --> fixed["独立入口固定回放"]
    fixed --> review
    review -->|缺件| fail
```

[`parameter_identification`](../../ar2s/astra63/parameter_identification/__main__.py#L9-L26)的新标注需要背景和时间对应关系。使用冻结观测时，[`save_observations`](../../ar2s/astra63/parameter_identification/bundle.py#L35-L52)按[采样规则](../../ar2s/astra63/parameter_identification/observations.py)复核 episode、配置、机位、视频、时间、裁剪与批次。背景服务于标注或展示，不能据此认定摩擦已经辨识。

<a name="backlog"></a>

### 实施顺序

**工程线**　[R10.5 第三轮](./changes/R10.5-friction-sweep.md#review-3-recheck)与 [R10.2 旧请求补修](./changes/R10.2-motion-observation-recovery.md#request-check)已做离线复核。视觉意见在 [R9](#r9) 和 [R10](#r10) 单独记录。R11 仍缺明确的遮挡失败样例与实验预算。

**发现线**　[W1–W6](./workflow-discovery.md#next) 均有记录和反例。[R12.3](#r12-3) 选出的两处缺口已有对应修复。下一次验证迁移应另选有任务标准的 episode，从 [W1](#r12-2-w1) 核对输入，不复用本例赢家或阈值作为答案。

P0 影响执行正确性或阻断新结果交接，P1 解决可复现性与维护问题，P2 是有条件的探索。每次核对当前版本和依赖，若已有能力满足条件就引用证据并取消对应改动。

| 编号与类型 | 优先级及理由 | 前置项编号 | 改动与边界 | 验收条件 | 状态与证据 |
| --- | --- | --- | --- | --- | --- |
| R1 补证 | P0，重启改变停止决定 | 无 | 用保存的 c004 评价对照正常执行和两个中断时点，仅增加测试证据 | 三组均能说明调用数、计数、候选唯一性和停止原因。全程零真实请求、零物理重跑 | [补证通过，人工待审](./changes/R01-search-recovery-baseline.md) · [两处均复现](./02-baseline.md#r1)<a name="r1"></a> |
| R2 缺陷修复 | P0，避免多请求或重复结算 | R1 确认差异和复现条件 | 共用一次候选结算，保留正常路径、排序和预算 | 同一输入三条路径均 `stale=3`、`calls=4`，c004 仅一条，均以 `no_improvement_patience` 停止。改善时清零，无效候选不改变该计数 | [离线验收通过，人工待审](./changes/R02-search-recovery-fix.md) · [两项补充](#r2-review) · [恢复流程](./03-workflow.md#r2)<a name="r2"></a> |
| R3 补证 | P0，新输出可能仍读历史输入 | 无 | 追溯 CP1 外观标注、CP2 粗细背景、CP3 工作摩擦及时间映射的提供者与消费者 | 给定一次新运行目录，列出每份输入的实际解析路径、来源版本、生成或领取方式。用替身记录混入旧来源时的现有行为，不写历史样例 | [复验通过，人工待审](./changes/R03-input-sources.md) · [输入版本与对照](./02-baseline.md#r3) · [Review 补证](./changes/R03-input-sources.md#review)<a name="r3"></a> |
| R4 交接 | P0，参数扫描与搜索之间缺少明示步骤 | R3 查清工作摩擦的来源 | 复用或补齐从辨识报告交接工作候选的方法，保留原始结果 | 同版报告仅按拟合集选出 `mu_0p75`，倍率 0.75，保留 `range_only`。五份引用的路径与摘要同属该候选。缺件、摘要错配或混入另一候选的有效缓存均在冻结搜索前停止 | [精简后复验通过，人工待审](./changes/R04-working-friction.md#review) · [交接流程](./03-workflow.md#r4) · [原反例](./02-baseline.md#r3-review)<a name="r4"></a> |
| R5 交接 | P0，明确 CP1 到 CP2 的可复现前提 | R3 列全外部依赖 | 提供当前样例的准备步骤，分清原始标注、可重建资产及新增模型调用 | 从声明材料能定位场景、机器人、命令、标定和区域标注。举一项缺件能定位提供者。检查相同输入仍走原八步，预检失败不回放 | [交接验证通过，人工待审](./changes/R05-cp2-inputs.md) · [准备与运行](./03-workflow.md#r5) · [缺件对照](./02-baseline.md#r3-assets)<a name="r5"></a> |
| R6 编排接口 | P0，防止新旧基线混用 | R3 来源核清、R4 和 R5 交接核对通过 | 新实验可显式指定输入清单，使用新目录。保留原固定入口及校验 | 指定 B 只消费 B 及明示共享项。按时间表和配置核对机位与采样索引。在请求或仿真前拒绝缺机位、索引缺失或重复、输入摘要错配（含指定精细背景与裁剪来源）。原固定回放仍只接收 c008 | [R6.1 设计](./changes/R06.1-input-selection.md) · [R6.2 续跑修复](#r6-2) · [R6.3 离线通过，本轮跳过 Review](./changes/R06.3-input-isolation.md#recheck)<a name="r6"></a> |
| R7 补证 | P1，历史回复与当前配置有差异 | 无 | 从已有请求核对场景、尺寸、建模与标注的调用记录，缺项先列明 | 离线区分实际参数和默认值，错时刻引用被拒，证据不足不补造尺寸。失败回复可追溯，零新请求 | [离线通过，待人工复核](./changes/R07-fixed-llm-calls.md) · [调用清单](./fixed-llm-calls.md#inventory)<a name="r7"></a> |
| R8 补证与恢复修复 | P1，停止含义影响预算 | 无 | 保留原提案契约，修复已停止的搜索在重启后再次提案的问题 | 已有合法父候选时，记录零与非零停止的返回值、停止原因和预算。11 mm 提案不执行，只扣调用。保存停止后，在选择写入前后中断，恢复均不新增提案或配置 | [预算对照](./changes/R08-search-budget.md#comparison) · [补修通过，待人工复核](./changes/R08-search-budget.md#resume)<a name="r8"></a> |
| R9 人工交接 | P1，避免画面与任务结论混用 | 无 | 对一份指定版本的双机位交付记录人工判断 | 在 7、16、19 秒附近记录机位、动作与证据。未复核、无法判断或冲突均不能标通过。不得改写历史验证归属 | [双机位版本核对通过，人工未复核](./changes/R09-visual-review.md#observations) · [错版对照](./changes/R09-visual-review.md#checks)<a name="r9"></a> |
| R10 独立验收 | P1，确认新链路能交接 | R2、R4、R5、R6 已验证，R7 关键缺口已处理 | 新 Session 按选定运行方式走 CP1 → CP2 → CP3，先声明复用项和运行预算 | 每次交接可回查版本。无临时补步骤。失败停在对应模块，诊断候选不报成功。成功交付需报告、状态、视频和页面。另列人工状态，不预设赢家 | [`rebuild` 受阻于精细标注](./changes/R10-independent-handoff.md#rebuild-first)，交付未完成，CP3 未评估。[`reuse` 独立运行与技术交付通过](./changes/R10-independent-handoff.md#reuse-first)，仿真任务成功。两次均未人工复核。[页面修复通过](./changes/R10-independent-handoff.md#page-links) · [独立入口](./R10-entry.md)<a name="r10"></a> |
| R10.1 精细标注失败恢复 | P1，三帧阻塞交接 | [R10 重建现场](#r10) | 在副本中重用有效帧，只让模型修正越界内孔，每个失败帧最多一次 | 保留原回复和有效帧，修正须对应同一份原回答，禁止修改外轮廓。全部通过才构建精细包。重复运行零新增调用，仍失败转人工 | [精细包已生成](./changes/R10.1-fine-mask-recovery.md)，13 帧复用、3 帧修正。[第一轮](./changes/R10.1-fine-mask-recovery.md#review-fix)和[第二轮](./changes/R10.1-fine-mask-recovery.md#review-prior)补修通过离线复验，[已接续 M8](./changes/R10.1-fine-mask-recovery.md#handoff)<a name="r10-1"></a> |
| R10.2 运动观测恢复 | P1，一批未通过校验 | [R10.1](#r10-1) 副本 | 明确不可见点的表示，保留原回复，离线补齐索引 | 8 批 32 条可读，不可见点不评分，有坐标的点仍要求正不确定度。零新请求、零回放 | [离线恢复通过](./changes/R10.2-motion-observation-recovery.md#recovery)，14 条拟合、18 条保留。[旧格式例外已核对原请求](./changes/R10.2-motion-observation-recovery.md#request-check)，错配不补写、不回放<a name="r10-2"></a> |
| R10.3 五档摩擦扫描 | P1，验证重建后的观测能否交给 CP3 | [R10.2](#r10-2) 已核对的副本 | 只改四块垫片的滑动摩擦，按冻结的五档各回放一次。零模型请求，本项不发布、不搜索 | 1 倍精确复现 M5，逐档核对评分和数值状态。按拟合集选取，保留集验证。交接文件与报告一致，候选不可用或不符合 M9 条件时记录原因 | [扫描通过，待 Review](./changes/R10.3-friction-scan.md)。选出 2 倍，`range_only`，原 M9 入口拒绝，后续见 R10.4<a name="r10-3"></a> |
| R10.4 工作倍率交接 | P1，原 M9 固定为 0.75 倍 | [R10.3](#r10-3)、[R4](#r4) | 新实验从 M8 读取已验证的工作倍率，搜索期间固定。同步提示词、报告和画面标签。保留固定 c008 入口及历史结果 | 离线对照 0.75 与 2 倍，确认参数、零位移状态、显示和提案上下文同源。拒绝不可用和错配候选，零新请求、零新回放 | [两档交接与三处错配补修通过离线检查](./changes/R10.4-working-friction.md#review)，待复核<a name="r10-4"></a> |
| R10.5 条件摩擦补试 | P2，多档拟合接近，换档收益未知 | [R10.4](#r10-4) | [主搜索未成功后固定一个位移](./orchestration.md#friction-sweep)，只试同次扫描中的近似等效倍率。额外回放单列预算 | 任一主候选成功则跳过。备选按拟合排序，首次通过或预算用尽就停。无额外模型请求，原搜索保持独立 | [第三轮补修复核](./changes/R10.5-friction-sweep.md#review-3-recheck)已离线拦截交付错配、任务判断冲突和提前停止。[2 倍 c009 和技术交付通过](./changes/R10.5-friction-sweep.md#run)，补试 0/2，换档分支仅离线验证。待人工复核<a name="r10-5"></a> |
| R11 策略实验 | P2，取景收益未知 | 无，需已有遮挡失败样例和实验预算 | 原 AR2S 只作设计对照。先评估 Astra 是否需要局部取景 | 固定输入、后续模型和验收，比较有效诊断、任务结果、调用与耗时。越权或超预算停止，未见可复核收益则保持关闭 | [暂缓](./agentic.md)，尚缺对应失败样例<a name="r11"></a> |
| R12 Workflow 发现 | P1，避免只固化成功答案、遗漏决策过程 | 已有探索记录 | 提取 W1–W6，区分开发时 Codex、运行时模型、程序和人，逐项关联实现与缺口 | 成功、失败和人工介入均有证据。明确每项输入、触发、规则、输出、异常、停止、适用范围和验证方法 | [六项记录与反例](./workflow-discovery.md#next)已核对，见 [R12.3 取舍](#r12-3)<a name="r12"></a> |
| R12.1 W4 历史决策链 | P1，分清实验选择、模型提案与程序验收 | [R12](#r12) 的 W4 初稿，M5–M9 原始记录 | 核验版本、每轮可见信息、决策者、替代动作和停止依据。只改文档 | 能追溯扫描、候选成功与失败的任务结果、人工改判和两版选择。标出缺证据的自动分支 | [五次转折](./workflow-discovery.md#w4)与[八个反例](./changes/R12.1-w4-decision-trace.md#review-fix)已复核，已补连续未改善停止条件<a name="r12-1"></a> |
| R12.2 W4 当前合同 | P1，确认哪些环节可以独立接手 | [R12.1](#r12-1)，R2、R4、R6、R8、R10.4–5 | 核对抓取失败后的诊断、搜索和补试。按 Review 核对 M9 计数、预算、请求与回复的对应关系、提案、拒绝记录、评价位移与停止指令 | 输入、权限、预算、停止、交付与恢复可定位。最后一次合法提案只结算一次。计数、预算、回复来源、提案或停止记录冲突时无写入、无提案、无回放 | [记录卡](./workflow-discovery.md#w4-contract)及[第五轮补修](./changes/R12.2-w4-contract.md#review-5)已更新，[技术复核通过](./changes/R12.2-w4-contract.md#recheck-5)，人工未签收<a name="r12-2-w4"></a> |
| R12.2 W5 验收与选取 | P1，拟合更好也可能没完成任务 | [W4](#r12-2-w4) | 核对 V1、事后改判与当前 V2，检查保留集归属 | 去掉赢家仍能选，区分仅诊断与无法选取 | [三组原件重排通过，恢复反例已留证](./changes/R12.2-w5-selection.md#gap)<a name="r12-2-w5"></a> |
| R12.2 W1 输入就绪 | P1，识别隐式依赖 | R3–6 | 默认样例与明示输入对照 | 撤走样例，检查读取和中断 | [8 组一致，20 组对照通过](./changes/R12.2-w1-inputs.md)<a name="r12-2-w1"></a> |
| R12.2 W3 诊断基线 | P1，区分完成和成功 | W1、R5 | 追踪预检、执行与任务判断 | 阻断时不回放，任务失败仍留诊断 | [16 项通过，两组历史符合](./changes/R12.2-w3-baseline.md)<a name="r12-2-w3"></a> |
| R12.2 W2 场景 | P1，区分假设和观测 | R3、R7 | 核对证据、估尺和局部修形 | 错帧拒绝，未知保留，局部退化可阻断更新 | [3 组提取与 30 项测试通过](./changes/R12.2-w2-scene.md)<a name="r12-2-w2"></a> |
| R12.2 W6 交付 | P1，避免旧版混用 | W5、R9–10 | 固定回放和搜索分别核对 | 可追溯到选中结果，区分缺件与任务失败 | [8 项通过，3 组交付已核对](./changes/R12.2-w6-delivery.md)<a name="r12-2-w6"></a> |
| R12.3 缺口排序 | P1，只改有反例的环节 | 上述六项 | 排优先级，定义最小改动、验收、回退 | 逐项有去向，保留实验边界 | [两项需要修复，其余保留](./changes/R12.3-priorities.md)<a name="r12-3"></a> |
| R12.4 M9 评价一致性 | P0，错误排名改变下一步 | W4、W5、R12.3 | 用既有明细核对拟合、对齐及搬运结论 | 矛盾不结算、不提案、不补试。原始 30 项排名不变 | [三种冲突已拦截，原排名不变](./changes/R12.4-ranking-evidence.md)<a name="r12-4"></a> |
| R13 端到端编排 | P1，实验交接仍靠人逐条发命令 | R6、R10.1–5、W1–W6 | 从同一份清单重建或复用，串联到 M9 交付，保留现有模块的预算与校验 | 预览无写入，错误即停，续跑不重复已完成阶段，无工作倍率不搜索，诊断交付与仿真成功分开 | [在线首轮失败，人工补修后交付](./changes/R13-pipeline.md#online)，待人工复核<a name="r13"></a> |
| R13.1 精细标注自动修正 | P1，首轮重建被已知错误阻塞 | [R13](#r13)、[R10.1](#r10-1) | 在 rebuild 启动时授权最多 N 帧局部修正，默认 0 | 原回复齐全、仅内孔越界且预算足够才修正，每帧最多一次，续跑不重置。全部通过才自动进入 fine。缺证、预算不足或修正失败即停 | [离线复验与首轮在线验收通过](./changes/R13.1-mask-repair-budget.md#online)，自动修正 2 帧，人工视觉质量未签收<a name="r13-1"></a> |
| R14 机器人与相机对齐 | P1，原投影图缺少可比较的指标 | [R13](#r13)、M4、已有双机位粗标注 | M4 后新增可停止的 `robot_alignment`，保持 M5 初态、物理与原交付编号 | 按实拍同帧计算整体和夹爪指标，错配时不进入回放，保留旧版进度 | [重建与独立补算结果一致](./changes/R14-robot-alignment.md)，仅诊断，未独立验收精度<a name="r14"></a> |
| R15 单条样例回归 | P1，阶段证据分散，代码变化后难以定位首个差异 | [R14](#r14)、冻结的 DROID 样例 | 每阶段列出输入、交付、可读材料与回归预期，沿用 unittest 和现有物理入口 | 仅跟踪文件可跑快速检查，能发现缺图和候选错配，原动作和固定 c008 的物理结果可复核 | [快速 21 项、物理复核 22 项通过](./changes/R15-droid-case.md)，视觉未签收<a name="r15"></a> |

**更新规则**　[按编号执行与 Review](./README.md#work-item)，每次只推进一项。保留各行的固定锚点（如 `#r1`），在“状态与证据”链接对应的变更记录，分别标明验收和人工 Review 状态。依据结果更新受影响的后续项。改变验收标准要另记原标准、理由和适用版本。新路径无法说明数据来源时先补证，不得放宽已有的校验要求。

<a name="r2-review"></a>

### R2 联合 Review 后的补充

| 子项 | 优先级和依赖 | 验收条件 | 状态与证据 |
| --- | --- | --- | --- |
| R2.1 核对候选身份<a name="r2-1"></a> | P0，依赖 R2 | 提案、历史和本次结果的编号或位移冲突，或评分冲突时，保留 `pending` 和现场，不发起下一轮 | [离线通过，人工待审](./changes/R02.1-candidate-identity.md) |
| R2.2 区分读取错误与实验失败<a name="r2-2"></a> | P0，依赖 R2.1 | 损坏的评价不算一次失败，保留现场。普通失败仍占一格，已保存的失败不重跑 | [离线通过，人工待审](./changes/R02.2-recovery-errors.md) |

<a name="next"></a>

### R6 · 新实验如何只使用选定的一组输入？

[R3 的来源对照](./02-baseline.md#r3)与[观测反例](./02-baseline.md#r3-review)已复核。[R4](#r4) 交接候选，[R5](#r5) 核对场景。两项均已离线验证。下列分工保留 [R6 总验收](#r6)，设计完成不代表新实验已隔离。

| 工作项 | 依赖 | 验收条件 | 进度 |
| --- | --- | --- | --- |
| R6.1 调查与设计<a name="r6-1"></a> | P0 · R3、R4、R5 | 追踪 CP1 场景包到展示各处隐式输入，复现指定 B 后仍读 A 的例子。说明共享边界、最小接口、检查时点及回退 | [六个结果](./02-baseline.md#r6-1)已复现，[设计与 Review 补充](./changes/R06.1-input-selection.md)已用于 R6.2 |
| R6.2 实现与回归<a name="r6-2"></a> | P0 · R6.1 | 让检查与执行使用同一组输入。按[接口设计](./changes/R06.1-input-selection.md#inputs)统一标注、扫描、发布、搜索、评分和展示。补缺机位、错批次、错背景及跨实验引用的回归测试。保留固定入口 | [首轮结果](./changes/R06.2-pipeline-inputs.md#checks) · [第一次复验](./changes/R06.2-pipeline-inputs.md#review) · [第二次复验](./changes/R06.2-pipeline-inputs.md#review-2) · [续跑补修通过，本轮跳过 Review](./changes/R06.2-pipeline-inputs.md#resume-fix) |
| R6.3 隔离验收<a name="r6-3"></a> | P0 · R6.2 | [双目录对照](./changes/R06.1-input-selection.md#checks)追踪实际读取。移走未共享 A 不影响 B，错配时相关请求与仿真次数均为 0。固定 c008 仍拒绝其他候选。记录结果后再判断 R6 和 R10 的依赖状态 | [首次失败](./changes/R06.3-input-isolation.md#resume) · [复验通过，本轮跳过 Review](./changes/R06.3-input-isolation.md#recheck) |

### R1 与 R2 · 中断恢复

[原始三组对照](./02-baseline.md#r1) · [补证记录](./changes/R01-search-recovery-baseline.md) · [修复与联合审阅](./changes/R02-search-recovery-fix.md) · [当前流程](./03-workflow.md#r2)

<details>
<summary>R1 原补测计划 · 当时的已知证据与未测假设</summary>

**Phase 2，限定为测试和记录。** 现有 [`Extraction.test_interrupted_patience`](./check_extraction.py#L133-L174) 使用真实搜索循环，替代模型和物理。在 R1 当时，通过意味着第一处差异仍在。R2 已改为回归断言。

**固定输入**　使用 [`calls/003/memory.json`](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/calls/003/memory.json)、同轮提案和 [c004 评价](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/candidates/c004/evaluation.json)，人为设 `calls=3`、`stale=2`，阈值为 3。只改变 [`search.run` 的历史写入中断点](./02-baseline.md#r1)。该例验证控制流，不推断历史搜索真的发生过中断。

| 路径 | 中断时磁盘上的事实 | 目前证据 |
| --- | --- | --- |
| A 正常 | 评价完成，候选与计数都写回 | 既有离线对照。一次提案后 `stale=3`，触发停止。 |
| B 写候选前 | 已有评价和 `pending`，历史只有 c000–c003 | 既有离线对照。恢复后 `stale=2`，第二次进入 `propose` 时被替身截停。 |
| C 写候选后 | 历史已有 c004，仍有 `pending`，最终计数尚未写回 | **仅源码推断**。在旧版 `53eea87` 的 `search.py` 第 42 行的 `save()` 完成后中断，核对恢复时是否跳过计数。 |

1. 在 `tests/` 新增独立的搜索恢复测试，用临时目录复用上述输入。保留 [原检查](./check_extraction.py)和现有[抓取测试](../../tests/test_astra_grasp_alignment.py)。从磁盘重新加载历史，B 在保存前中断，C 先完成保存再中断。这里不模拟文件写到一半的损坏。
2. 激活 CP2 环境后，从仓库根运行 `MUJOCO_GL=egl python -B docs/pipeline-refactoring/check_extraction.py Extraction.test_interrupted_patience`。新增测试建议命名为 `tests/test_astra_search_recovery.py`，用 `MUJOCO_GL=egl python -B -m unittest discover -s tests -p 'test_astra_search_recovery.py'` 运行。命令留给下一轮，本轮未执行。
3. 在下一次请求或发布前截停。记录实际进入 `propose` 的次数与已保存的 `calls`，分别核对候选和尝试列表、`pending`、`stale`、停止原因及物理执行次数。截停时还未记录的原因标未产生。R1 的通过条件是三条路径各自有可重复的证据。修复后三条路径的结算结果和停止决定一致，才算 R2 通过。
4. 只允许测试输出目录和故障注入时点不同。遇到真实外部调用、样例写入、现有基线不符或无法隔离时停止，保留差异，撤去本轮新增的测试改动即可回退。若未复现，先核对版本与注入时点，暂停 R2。将对照追加到[基线](./02-baseline.md)，在 [R1 变更记录](./changes/R01-search-recovery-baseline.md)填写新证据和审阅问题，更新本表和首页后停止。

</details>

### 决策变更记录

2026-12-25 · [R13.1](#r13-1) 将修正授权前移。独立重建时，仍需人单独批准一次已知几何错误的修正。新实验可以提前限制可修正帧数，运行中不追加预算，几何标准保持不变。默认预算 0，旧进度仍按原授权处理。

2026-12-25 · [六项 Workflow 核对](./workflow-discovery.md#next)完成。保留模型提案与程序验收分工。[R12.4](#r12-4) 修复 M9 评价明细矛盾，[R10.2](#r10-2) 核对允许旧版缺失值的原始请求。保留样例目录与真实运行，未改变动作预算和成功标准。

2026-12-24 · [R12.2 W4 第五轮](./changes/R12.2-w4-contract.md#review-5) M9 复用 `saved_response()` 核对已有请求大小、摘要和模型。两次实跑的第 3 轮回复曾可互换并改变位移，现在错配会在登记尝试前停止。早期回复没有摘要时保留大小和模型检查。

2026-12-24 · [R12.2 W4 第四轮](./changes/R12.2-w4-contract.md#review-4) 把读取已有回复移到发送请求和记录失败之前。原始回复、已保存提案和历史不符时保留现场，避免错误位移、重复请求或提前补试。复用现有文件。

2026-12-24 · [R12.2 W4 第三轮](./changes/R12.2-w4-contract.md#review-3) 修复同一候选 ID 下提案与实际评价可能冲突的问题。用当轮历史重算位移，核对已有提案文件，避免将错误动作交给下一轮或摩擦补试。未新增存储。

2026-12-24 · [R12.2 W4 第二轮](./changes/R12.2-w4-contract.md#review-2) 在恢复时按每次提案前的历史判断停止条件，核对 `pending` 与最后一次批准记录，重验 `stop`。沿用原预算和提案规则，未增加持久化文件。

2026-12-24 · [R12.2 W4](./changes/R12.2-w4-contract.md) 保留主搜索与摩擦补试各自的停止规则。首次核对发现调用次数和连续未改善次数均可与历史冲突。按 Review 补修后，[两类冲突](./changes/R12.2-w4-contract.md#review-fix)都在继续执行前停止，正常中断对照仍通过。

2026-12-24 · [R12.1](./changes/R12.1-w4-decision-trace.md) 核对历史运行。五档摩擦均未稳定抓起，转入平移实验的自动触发条件仍缺证据。暂保留人选择方向、Astra 提议受限位移、程序执行和独立评价的分工。V2 按完整任务重排属于事后修订。

2026-12-24 · [R10.5](./changes/R10.5-friction-sweep.md) 按用户选择，只在主搜索未成功时复用最佳合格非零位移，固定其他条件换倍率。按候选的拟合损失排序，保留集不参与决策。该分支单独启用，默认额外预算为零。

2026-12-24 · [R10.4](./changes/R10.4-working-friction.md) 让 M8 决定工作倍率，M9 在一次搜索中保持该倍率不变。0.75 倍限制只保留在固定 c008 回放脚本。没有修改扫描排序、原有辨识结果、搜索预算或抓取验收标准。

2026-12-24 · [R10.3](./changes/R10.3-friction-scan.md#comparison) 保留拟合集自动选出的 2 倍。两套观测在相同轨迹上重算，名次有变化，近似等效的三档相同。记录 M9 对 0.75 倍的依赖，暂不改变历史实验条件。

2026-12-24 · [R10.2](./changes/R10.2-motion-observation-recovery.md#recovery) 区分新请求与旧回复。新请求的不可见点使用空坐标和零占位。只有旧格式回复中明确不可见且无坐标的点可兼容 `-1`。保留原始测量和评分规则。

2026-12-23 · [R10.1 视觉检查改为可选抽查](./changes/R10.1-fine-mask-recovery.md#handoff)。三处机械臂内孔修正对 M8 的 32 个裁剪框没有影响。几何、来源和精细包校验通过即可接续运动观测。视觉质量保留未确认状态，校验失败仍停止交接。

2026-12-23 · [R10.1 第二轮补修](./changes/R10.1-fine-mask-recovery.md#review-prior)。同一请求可能得到不同回答。续跑和构建先将修正请求中的原回答与归档逐项核对，防止把另一批次的修正应用到同一帧。复用现有证据，无需新增状态文件。

2026-12-23 · [R10.1 Review 补修](./changes/R10.1-fine-mask-recovery.md#review-fix)。按实际图片还原并核对请求，先验证全部原始轮廓再收集越界孔。错配与混合错误在写入和请求前停止。原精细包保持不变，视觉验收待定。

2026-12-23 · [R10.1 精细标注恢复](./changes/R10.1-fine-mask-recovery.md)。只为已定位的越界孔开放显式修正，保留原回复和几何校验。副本新增 3 次请求、0 次物理回放。保留首次失败记录，接续实验另记。

2026-12-23 · [R10 `rebuild` 首次独立验收](./changes/R10-independent-handoff.md#rebuild-first)。本机记录 `outputs/r10-rebuild-VHLdux2a/first.md`。CP2 八步退出 0，精细标注因 `Hole outside outer polygon` 退出 1。精细标注 16/16、运动观测 0/8、搜索提案 0/12、完整回放 1/15。保留原回复，未补标或重试。

2026-12-23 · [R10 Review 补修](./changes/R10-independent-handoff.md#page-links)。摩擦发布包补齐说明，失败的搜索候选链接到实际记录。新验收基线更新为 `66200ee`，增加中间页面、失败候选链接和实拍覆盖范围核对。保留首次目录及原程序版本，人工意见另记。

2026-12-23 · [R10 首次独立验收](./changes/R10-independent-handoff.md#reuse-first)。用户选定 `reuse`。本机记录 `outputs/r10-reuse-cTBy3o0e/first.md`。新增固定请求 0 次、搜索提案 9/12 次、完整物理回放 14/14 次。含复用零位移在内共 10 个配置，按 `budget_exhausted` 停止。保留 CP1 几何未验收和人工未复核状态。

2026-12-23 · [R10 准备](./changes/R10-independent-handoff.md)。新粗包的路径引用会改变标注所绑定的摘要。保留 [R6.3](#r6-3) 的来源检查和 [R7](./changes/R07-fixed-llm-calls.md#r10) 的复用要求，分为复用同版 CP2 与从 CP1 包重建 CP2 两种验收范围。两者都重新扫描和搜索。当时只核对准备步骤，尚未执行独立验收。

2026-12-23 · [R9 双机位交接](./changes/R09-visual-review.md#checks)。只换成 V1 c009 的 ext2，原交付检查仍通过。为固定复核页复用 V2 清单核对视频与状态。展示帧 520、521 各机位复用同一张实拍，607–615 缺实拍。保留未复核，不改评分或历史验证归属。R10 需另记当次交付和意见。

2026-12-23 · [R8 Review 补修](./changes/R08-search-budget.md#resume)。首轮只核对正常停止与拒绝。Review 复现已保存停止但未写入选择时多进入一次提案。按用户确认，在 R8 内增加同版重启对照，保留原验收条件和提案规则。四组中断对照通过，三组冲突均拦截。

2026-12-23 · [R8](./changes/R08-search-budget.md#comparison) 复验到选定候选。合法非零停止保留原候选，11 mm 越界会先被拒绝，即使回复写了停止。连续五次拒绝用尽剩余提案机会，仍余两个配置名额。未改契约。

2026-12-23 · 按用户要求跳过 R6 Review，进入 [R7](./changes/R07-fixed-llm-calls.md)。保留历史参数与当前入口的差异。R10 若复用冻结产物，按来源和版本匹配。若重发，明确新预算、取色模板和补标修正方式。本轮没有执行 R10。

2026-12-23 · [R6.2 补修](./changes/R06.2-pipeline-inputs.md#resume-fix)后，搜索只续用本次目录的历史。[R6.3 原条件复验](./changes/R06.3-input-isolation.md#recheck)通过。R10 的 R6 前提已满足，仍待 R7。新 Session 贯通与固定回放独立验收均未执行。

2026-12-23 · 按用户要求新增R12专门发现步骤，初始清单与W4拆解见[workflow-discovery.md](./workflow-discovery.md)。依据当前HEAD `5458e08116c3b24eba270f4d5d40b19568cb1c1c`及未提交工作区文档，保留各项原验证状态。本轮只写文档；下一发现项为R12.1。工程线仍先修R6.2、复验R6.3，未把早期D18候选重新设为首改。

2026-12-23 · [R6.3 首次隔离验收](./changes/R06.3-input-isolation.md#resume)发现 M9 根据外部历史或断链决定下一步。恢复记录也受 R6 的输入范围约束。交回 R6.2，保留原验收条件，R10 继续等待 R6 和 R7。

2026-12-23 · [R6.2 第二次复验](./changes/R06.2-pipeline-inputs.md#review-2) M7 续跑和 M8 收尾先核对全部旧回复，保留已登记的摘要。新回复沿用请求记录中的摘要，以便中断后核对来源。M3 逐机位对照 CP1 的内参、外参和单眼尺寸。

2026-12-23 · [R6.2 复验](./changes/R06.2-pipeline-inputs.md#review) 在原工作项补齐四项检查。搜索和精细标注只续跑来源匹配的结果。沿实际引用保护上游目录，在 M7、M8 核对展示视频的机位。保留原实验记录，缺来源时换空目录或恢复同一次运行的备份。

2026-12-23 · [R6.2](./changes/R06.2-pipeline-inputs.md) 将选源接入现有入口。精细背景同样沿清单取视频，发布先核对引用再读上游。用实际批次复原观测，拒绝总条数正确但覆盖错误的输入。保留 R6.3 和 R10 的独立验收。

2026-12-22 · [R6.1](#r6-1) 复现跨目录读取和批次重复，将 R6 分为设计、实现、隔离验收。保留原优先级及验收条件。R10 依赖整个 R6 通过。

2026-12-22 · [R5](./changes/R05-cp2-inputs.md) 复用了已有预检，只在启动前提示场景和末步输入缺件。R6 的两项交接依赖均已离线核对，验收条件不变。

2026-12-22 · [R4 复验](./changes/R04-working-friction.md#review)将日常搜索与整包检查分开。启动搜索核对所选候选的五份文件与必要元数据。未选候选和展示资产的完整性由发布、`--validate` 和固定回放检查。保留原验收条件。

2026-12-18 · [R4](./changes/R04-working-friction.md) 采用目录内直接写入、读取的交接方式。扫描和发布各自绑定最终清单，搜索在冻结前核对。R5 独立推进，R6 仍需两项交接都通过。

2026-12-18 · [R3 Review 补证](./changes/R03-input-sources.md#review)后，R4 增加同一候选的五份引用核对，R6 增加机位、采样和裁剪来源检查。优先级、依赖和固定回放范围不变。

2026-12-18 · [R3 输入来源对照](./changes/R03-input-sources.md)确认三处独立选源和一处交接缺口。R4、R5 的来源调查已完成，R6 仍需两项交接通过。依赖和验收条件未变。

2026-12-18 · 联合 Review 发现候选错配、读取错误会影响结算，追加 [R2.1 与 R2.2](#r2-review)。保留 R2 原有三组对照和通过条件，新增异常输入与普通执行失败的对照。R1 新增[旧版复核入口](./02-baseline.md#compare-recovery)。其余工作项依赖不变。

2026-12-18 · [R2](./changes/R02-search-recovery-fix.md) 统一候选结算，保留 R1 的两个中断状态作回归输入。R10 的 R2 前提已满足，其他依赖和验收标准未变。下一项为独立的 R3。

2026-12-18 · [R1 结果](./changes/R01-search-recovery-baseline.md)确认两个恢复时点都需要覆盖。R2 解除补证依赖，R10 仍需等待修复和其他前置项。验收标准未变。

2026-12-18 · 从固定回放扩展到 Astra 整体规划。保留原交接与独立验收安排。原搜索恢复问题拆为 R1 和 R2，停止提案归入 R8。原 AR2S 的异常标签问题留在对照记录，未列为 Astra 的实施工作。

<a name="fixed"></a>

## 固定 c008 回放 · 保留原决策

[同机交接验证](./03-workflow.md)已完成，[新 Session 独立验收](./README.md#fixed-verification)待做。以下原始记录中的“本轮”指此前的固定回放任务。

<details>
<summary>原始决策、回退条件与三项后续建议</summary>

### 为什么先补交接材料？

**本轮决策 · 交接固定回放所需的样例包。** 在干净 checkout 中，程序没能进入物理。补齐样例后，原入口就能完成回放和发布。[四次对照](./02-baseline.md)支持保留当前 Workflow 与 Orchestration。

#### 当时的目标架构与重构计划

```text
维护者提供匹配版本的样例包 → 操作者核对摘要并在新工作区解包
  → 原程序执行固定回放 → 交付检查读取状态、视频与页面 → 按需人工复核
```

| 优先处理的判断 | 采用的做法 | 哪种结果会改变决定 |
| --- | --- | --- |
| 每次都靠 Codex 在本机找样例吗？ | 固定代码版本，独立提供输入包与校验值。样例变更由维护者重新取证和验证。 | 仅凭输入包不能交付，就先定位还读了哪个未声明资源。 |
| 任务通过能否直接交付？ | 等入口成功退出，再由[检查脚本](./verify_c008.py)核对真实文件。 | 缺一路视频仍显示交付成功，就修正交付检查。 |
| 需要重新设计模型或编排吗？ | 此任务已有确定入口，保留[当前分工](./orchestration.md)。搜索提案单列为[上游证据](./half-agentic.md)。 | 只有出现新的运行时决策需求，再设计相应对照。 |

#### 当时的实施边界

只变更交接材料及交付检查，保留脚本接口、校验顺序、历史资产、任务标准和策略。接受运行时间和输出位置不同。状态、任务或视频出现无法解释的差异，停止分发该包，保留记录并回到输入对照。旧样例和原入口仍可用。

**下一项**　[同机复跑](./03-workflow.md)后由新 Session 验收。仅当需要跨机器分发时，再决定长期存储位置与依赖环境的打包方式。

#### 原始候选改动

这些条目属于其他任务，尚未实施。固定回放仍按原计划独立验收。若接下来改进搜索，建议先做第一项，它已能在本地复现，且会改变下一次调用。

| 任务与证据 | 建议的责任边界 | 怎样证明改对了 |
| --- | --- | --- |
| [中断恢复后多请求一次提案](./orchestration.md#patience) | 让正常执行和恢复共用同一段候选落盘与计数逻辑。重复恢复同一候选时，只计一次。 | 把现有中断对照改为要求两条路径都以 3 次未改善停止，候选、调用预算和停止原因相同。另测候选已写入但尚未清除 pending 的窗口。 |
| [停止提案带非零位移](./half-agentic.md#proposal) | 先决定要拒绝还是明确忽略。拒绝会改变调用预算，不能作为无行为变化的重构。 | 分别给出零和非零停止提案，核对是否再次提案、调用次数、执行次数和停止原因。 |
| [取景异常被记成递归上限](./agentic.md) | 在原 AR2S 的取景环节分开记录主动提交、步数耗尽和运行错误。是否允许缺图继续需另定。 | 对三种退出分别注入输入，核对退出标签、可用图片和后续是否请求位移。 |

当前不建议把额外取景工具加入 Astra，也不把视觉复核直接替换成自动阈值。两个决定都需要各自的失败样例和验收标准。

</details>
