# R10 · 新 Session 能接手到哪一步？

2026-12-23 · [计划 R10](../decisions.md#r10) · `reuse` 首次 `08c9dc9` · [页面修复](#page-links) `66200ee` · `rebuild` 首次 `959fe27`

**[重建 CP2](#rebuild-first)**　八步完成，精细标注因内孔越界停止。技术交付未完成，CP3 任务未评估，人工未复核。

**[复用 CP2](#reuse-first)**　接手同版 CP2 和冻结运动观测，在新目录重新扫描、发布与搜索。独立运行与技术交付通过，仿真任务成功，人工未复核。两次验收均从现成 CP1 场景开始，均未指定赢家。

| 本次要验证的能力 | 固定调用上限 | 提案上限 | 新物理回放上限 |
| --- | ---: | ---: | ---: |
| `reuse` · 接手已有基线，重新执行 CP3 | 0 | 12 | 14 |
| `rebuild` · 从 CP1 导出包重跑 CP2 和 CP3 | 24 | 12 | 15 |

两项预算分别对应一次全新运行，不能在失败后自动换路。首次验收仅授权 `reuse`，随后单独授权 `rebuild`。**只把[接续指令](../README.md#r10-session)交给新 Session**，让它先读[独立复现入口](../R10-entry.md)，保存首次结果后再看本记录。

## Before / After · 为什么不能只复制两份标注？

此前 [R6.3](./R06.3-input-isolation.md#recheck) 验证了输入隔离，[R7](./R07-fixed-llm-calls.md#r10) 核对了历史回复。两者都没有证明新 CP2 包可直接使用旧标注。

**首个缺口在粗背景交给精细标注时。** 旧精细标注绑定整份粗包。按[八步命令](../../../scripts/astra_sample.py#L17-L31)重建，彩色前景引用从 `../cp2_m6_textured_review/textured_review.json` 变成 `../colored/textured_review.json`，立体标定的相对路径也变了。[构建入口](../../../ar2s/astra63/static_background/fine_masks/bundle.py#L40-L48)要求粗包摘要完全相同。

| 只改变清单里的引用路径 | 原摘要前 12 位 | 临时对照摘要 | 后果 |
| --- | --- | --- | --- |
| 粗包中的两处彩色前景引用和立体标定引用改为预览路径 | `161e5823fb73` | `03281208787f` | 已不满足精细标注的 `baseline_sha256` |
| 精细包中的粗包引用改为 `../cp2/m7/background_package.json` | `c998dc6f766f` | `7f1fc8829a86` | [frozen_batches](../../../ar2s/astra63/parameter_identification/observations.py#L139-L150) 实际拒绝旧观测，报 `Observation crop source changed` |

对照使用原清单副本和项目的 JSON 写法，未重建背景。临时摘要仅用于说明来源差异。保留原引用和检查规则。准备脚本将相互引用的旧包一起复制，或为重建预留全新输出目录。

## 输入和交接位置

下表中 A 为 `samples/droid_one_rpl/`，B 为[准备脚本](../prepare_r10.sh)创建的本次目录。两者的深度相同，旧包可以继续引用仓库的 `assets/robot/`。

| 交接 | A 的来源与本机核对结果 | B 的去向 |
| --- | --- | --- |
| CP1 → CP2 | [场景](../../../samples/droid_one_rpl/cp1_m6_checkpoint/scene_package.json) `b70897ea074b`，技术验证就绪，独立几何验收仍为 `not_accepted`。录制目录 `prepared_episode/`，立体标定 `cp1_m3_measurements/rectified_stereo.json` | `reuse` 按原相对路径复制，`rebuild` 在 `inputs.json` 明示共享。机器人取同版仓库 |
| 回放和粗标注 | M5 `replay_run.json` 为 `21d04377a2fd`。M7 `cp2_m7_static_background/annotations/` 下主标注 `c20417cb0968`，补标 `dedd20060c84` | 复用时复制 M1–M7 含对照与彩色前景。重建时读取原粗标注及补标，写 `cp2/m1…m6`、`cp2/colored`、`cp2/m7`。M4 阻断则不进 M5 |
| 精细背景 | `cp2_m7_static_background_fine_masks/annotations/annotations.json` 为 `c5bd0ccc48a2`，绑定上述粗包 | 复用整个精细包。重建时两个机位各 8 帧，新标注写 `masks/`，背景写 `fine/` |
| 运动观测 | [原观测](../../../samples/droid_one_rpl/cp2_m8_parameter_identification/real_observations/observations.json) `7ea7372ad449` 绑定时间表 `f54bb052aa4a` 和精细包 `c998dc6f766f` | 只复制原 `real_observations/` 或新做两机位各 4 批，均用 `motion/`。不复制历史 M8 结果和 M9 搜索 |
| 新扫描 → 发布 → 搜索 | 只用本次输入与原机器人命令 | `scan/` → `published/` → `search/`。由 [M8](../../../ar2s/astra63/parameter_identification/working_friction.py#L49-L77) 产生工作候选。原独立验收版本要求 0.75 倍，[R10.4](./R10.4-working-friction.md) 起新搜索使用 M8 已验证的倍率 |

**预算依据**　重建新增 [16 次精细标注](../../../ar2s/astra63/static_background/fine_masks/observations.py#L264-L292)和 [8 次运动观测](../../../ar2s/astra63/parameter_identification/observations.py#L193-L217)。[摩擦扫描](../../../ar2s/astra63/parameter_identification/config.json)跑 5 次，发布只渲染。搜索最多 [12 次提案、10 个配置](../../../ar2s/astra63/grasp_alignment/experiment.py#L19-L25)，其中零位移复用扫描结果，最多执行 9 个新配置。连续 3 次有效执行未改善时停止。[拒绝与停止](./R08-search-budget.md#comparison)也消耗提案机会。调用次数上限无法直接换算费用。

**人工介入**　运行前选方式和预算。若回复缺失、精细标注几何校验失败或需要额外修正，先留证再决定是否追加。跑完按[双机位方法](../human.md#review)单独复核本次结果，不能套用固定回放的候选、页面或意见。

## 验收前的准备记录

- [资产核对](../check_input_assets.py)的 7 组本机输入均无缺失或变化，CP1 的 32 份资产中 22 份在 Git 之外。两种方式均核对了 CP1 包、验证报告和录制文件。
- 本机 `outputs/r10-reuse-Wdlf92ps/` 核对了 CP2 来源、精细包和 8 批共 32 条运动观测。约 414 MiB。没有把历史赢家带入搜索。
- 本机 `outputs/r10-rebuild-GASk2N1x/` 仅生成清单和预览，8 条命令的顺序、输出、标定和粗标注路径符合预期。无效方式退出 2。脚本不会生成扫描、发布或搜索结果。
- 准备阶段未发模型请求，未运行新仿真或渲染，未修改样例。下方独立运行另建目录。回退准备工具后可按 [R6.2](../03-workflow.md#r6-2) 手动声明来源，须重新核对整套相对引用。

<a name="reuse-first"></a>

## 2026-12-23 · `reuse` 首次独立验收

本机首次记录为 `outputs/r10-reuse-cTBy3o0e/first.md`，先落盘再读计划和历史。SHA-256 为 `9be0a5d20bd484dc36023175ce0e4be08602ae6fadc313d128a0b0ea0f5acc25`。下文路径相对于该目录，输出只保存在本机。

**离开旧 Session 后，谁在跑？** 本次由未继承聊天记录的 Codex 子代理在同一台机器上执行。它按[独立入口](../R10-entry.md)逐条启动命令，核对发布来源和倍率后再启动搜索。原对话无需补充操作，但跨命令的交接仍由执行者负责。程序、样例和验收标准均未改动。

搜索内部，模型根据反馈提出下一步，Python 检查提案、执行回放、评分、选取和停止。例如，模型从 `c001` 提议沿 X、Y 各加 3 mm，得到的 `c002` 未持续抓持。下一次它重新从 `c001` 出发，各加 1 mm，`c003` 恢复持续抓持。可对照 `search/calls/001/proposal.json`、`search/calls/002/proposal.json` 和 `search/search_history.json`。

| 结论 | 证据 |
| --- | --- |
| 独立运行通过 | 程序 `08c9dc9`，准备、扫描、发布、搜索各一次且均退出 0。无缺件、临时补步骤、手选候选、重试或切换方式。命令与时间见 `commands.log`。 |
| 技术交付通过 | `selected_alignment.json`、`alignment_report.json`、`validation.json`、`alignment_package.json` 同指 `c007`。交付清单 273/273 项大小和 SHA-256 一致，包含状态、场景、视频和页面。 |
| 仿真任务成功 | [V2 规则](../../../ar2s/astra63/grasp_alignment_review/selection.py#L24-L53)选中世界坐标整体平移 `[-7.5, -7.5, 0]` mm。`selection_status=accepted_task_result` 且 `task_success_demonstrated=true`。持续抓持约 8.715 秒，末 0.5 秒满足容纳、静止、碗支撑和夹爪释放条件。 |
| 人工未复核 | 本次未收到视觉或物理质量意见。CP1 技术包就绪，几何仍为 `not_accepted`。未验证 CP2 重建、跨 episode 表现或真实物性。 |

**交接与预算**

- `inputs.log`、`input-assets.log` 记录 CP1、CP2 资产与冻结观测。运动观测共 8 批 32 条。新增固定调用 0 次。扫描前 `scan/`、`published/`、`search/` 均不存在。
- `scan-publish-check.log` 记录五档扫描和发布的输入、状态摘要。基线精确复现。发布沿用五份缓存，保留 `range_only`，近等效倍率 0.5、0.75、2。程序给出 `provisional_working_candidate` 和 0.75，核对来源和倍率后启动一次搜索。
- `search/experiment.json` 中 15 份来源均在本次目录且摘要匹配。`c000` 状态与发布的 `mu_0p75` 相同。新增完整回放 14/14 次，扫描 5、发布 0、搜索 9。10 个配置达到上限，`stop_reason=budget_exhausted`。
- `search/search_history.json` 的 `calls=9`，使用 9/12 次提案，9 次均接受。`search/calls/000` 至 `008` 共 9 份回复，9 份有有效请求证据。HTTP 200、模型、完成状态、用量、传输摘要和字节数均核对，自动重试 0 次。明细见 `delivery-check.log`。
- 拟合损失从 21.6543 降到 2.1527。选中后读取同一 episode 的保留点，32 个可用点的中位残差 7.47 px。该验证只属于本次 `c007`，观测已用于 M8，不能作为独立验证，也不能证明历史反馈相对其他策略的收益。

<a name="c007"></a>

### 在哪里看 c007？

在本机打开 `outputs/r10-reuse-cTBy3o0e/search/index.html`。两个机位从左到右依次为实拍、零位移 c000 和本次选中的 **c007**。页面下方点 c007 可查看 `candidates/c007/evaluation.json`。页面 35 处引用均指向本次交付，状态摘要以 `b05875a7427e` 开头。FFmpeg 全片解码 `videos/ext1.mp4` 和 `videos/ext2.mp4` 均退出 0，各 616 帧。

| 时段 | 本次仿真证据 | 人工复核 |
| --- | --- | --- |
| 7–10 s | 稳定抓持区间为 8.575–17.290 s | 未复核。看提起时是否滑落 |
| 16–19 s | 17.341 s 首次记录到罐与碗接触，17.620 s 最后一次记录到夹爪对罐的正接触力 | 未复核。看释放、入碗和回弹 |
| 19 s 至末帧 | 末段符合仿真静止与容纳条件 | 未复核。两路实拍只到展示帧 606，607–615 只能看仿真 |

帧号从 0 开始。`published/timeline.json` 显示两路在展示帧 520、521 分别复用各自的实拍帧 243，无法从实拍判定首次接触的精确时刻。意见按[运行、机位和时段](../human.md#review)记录。

**首次记录后追加的技术核对**　M2 配置和搜索记录中 8 个源文件及选取程序的摘要与本机版本一致。Chrome 138 离线打开本次页面，按钮可从 7 秒启动双路、在 7.3 秒后暂停双路，定位 16 秒和 19 秒均可解码。

<a name="page-links"></a>

## Review · 两处页面链接修复

从 9 份请求、对应图片与历史记录还原了提案输入。重算 10 个候选的拟合损失并按 V2 排序，6 个通过任务条件，仍选中 c007。只保留未通过的候选时，程序给出诊断结果。首次目录与 `first.md` 均保持原样。

| 修复前 | 修复后 · `66200ee` |
| --- | --- |
| 首次运行的 `published/index.html` 中“方法和限制”“复现说明”都指向缺失的 `README.md` | [发布时](../../../ar2s/astra63/parameter_identification/artifacts.py#L45-L61)补齐[随包说明](../../../ar2s/astra63/parameter_identification/publication.md.in)，一并纳入清单。保留已有说明，扫描目录不变 |
| 模拟执行异常时只有 `failure.json`，搜索页仍链接 `evaluation.json`。首次实跑未触发 | [搜索页](../../../ar2s/astra63/grasp_alignment/review.py#L152-L160)链接实际失败文件。未完成但已写评价的候选仍可查看 `evaluation.json` |

**离线复验**　在临时目录复用本次扫描、视频和帧数据，重新生成页面并校验清单。摩擦页 15 处、观测页 65 处、说明 8 处引用均可打开。清单仅多出 `README.md`，交接候选不变。重新生成的搜索页与首次页面逐字节一致，35 处引用可用。未新增模型请求或完整物理回放。

262 项 Astra 测试和 9 项离线流程检查通过。两种方式均已复验输入准备，`rebuild` 在此只预览 CP2 八步。在仓库根目录使用 CP2 环境可单独运行[发布清单检查](../../../tests/test_astra_input_sources.py#L365-L386)和[候选链接对照](../../../tests/test_astra_input_sources.py#L650-L666)。

```bash
PYTHONPATH=tests python -B -m unittest \
  test_astra_input_sources.InputSelection.test_publication_rebinds_handoff_to_final_manifest_before_search \
  test_astra_input_sources.InputSelection.test_search_page_links_each_candidate_to_its_saved_result
```

**版本与回退**　新验收入口对照 `66200ee`，每次另建目录。核对首次结果时使用 `08c9dc9` 的程序与原目录。若选取或交付内容出现预期外差异，保留两份结果，按各自版本核查来源。修复未改评分、搜索预算或历史视频。固定 c008 的独立验收与 CP2 重建另行记录。

<a name="rebuild-first"></a>

## 2026-12-23 · `rebuild` 首次独立验收

**首次结果**　未继承原对话的执行者按[独立入口](../R10-entry.md)在本机运行，先保存 `outputs/r10-rebuild-VHLdux2a/first.md`，再查计划和历史。SHA-256 为 `7c56034398c0cde716214e15e2f0203c386b928f253fc81cac1ca2d66d5b8223`。以下阶段文件相对于该目录。

此前只预览了八步。这次在 `959fe27` 上核对程序基线 `66200ee`，复用 CP1 包、录制、标定和粗标注（含 supplemental），重建至 M7 粗背景。CP1 技术包就绪，独立几何验收仍为 `not_accepted`。未复用精细标注或运动观测。

| 结论 | 本次证据 |
| --- | --- |
| 独立运行受阻 | `commands.log` 记录准备和 CP2 各退出 0，精细标注退出 1。`masks.log` 首个错误为 `ValueError: Hole outside outer polygon`。未重试、补标、切换方式或追加步骤。 |
| 技术交付未完成 | `masks/annotations.json` 绑定新粗包，`cameras` 为空。没有精细背景包、运动观测、扫描、发布或搜索结果。无页面、视频或交付清单可供 CP3 验收，也没有本次 `published/timeline.json` 可确认实拍覆盖范围。 |
| CP3 仿真任务未评估 | `cp2/m5/replay_run.json` 标记完整回放 20.475 秒，数值诊断通过。`cp2/m6/replay_review.json` 的基线结果为 `can_tipped_and_not_in_bowl`。本次没有搜索候选。 |
| 人工未复核 | 未收到本次视觉或物理质量意见。此前 `reuse` 的 c007 只属于那次运行。 |

**预算**　`masks/` 两机位各 8 帧。精细标注请求 16/16，回复 16 份，有效请求证据 16 份。HTTP 200、完成状态、模型、用量、传输摘要和字节数均核对，自动重试 0 次。运动观测 0/8，固定请求共 16/24。搜索提案 0/12，无配置、回复或 `search_history.json`，`calls` 和 `stop_reason` 不适用。完整回放 1/15，只有基线。

### 首次记录后追加的只读核对

`preview.log` 与 `cp2.log` 的八步命令顺序、参数一致，CP2 清单内 1,930 条资产记录的大小和 SHA-256 均相符。**16 份回复中，13 份写出了 `polygons.json`。** [标注函数](../../../ar2s/astra63/static_background/fine_masks/observations.py#L358-L395)并发提交各帧，保存回复后才校验几何。单帧通过后写出多边形，主线程取回结果后才更新索引。因此，索引为空时仍需核对各帧实际请求与文件。

把 16 份原始回复分别传给 [validate_reply](../../../ar2s/astra63/static_background/fine_masks/masks.py#L17-L50) 离线复验，13 份通过。没有写出多边形的三帧都在 `robot_detail` 裁剪图中出现内孔越界。下表序号从 0 开始，分母是该内孔的顶点数。日志未注明最先抛错的帧。

| 原始回复 | 标签 | 内孔 | 外轮廓以外的顶点 |
| --- | --- | --- | ---: |
| `masks/ext1/000000/response.json` | gripper | `polygons[4].holes[0]` | 13/13 |
| `masks/ext2/000200/response.json` | gripper | `polygons[6].holes[0]` | 4/10 |
| `masks/ext2/000240/response.json` | robot | `polygons[2].holes[0]` | 4/4 |

本机对照图位于仓库下的 `outputs/pipeline-refactoring/R10-rebuild-VHLdux2a-mask-check.png`。它使用当次原图与回复顶点绘制，保存在首次目录以外。

**下一步建议**　[原命令续跑](../../../ar2s/astra63/static_background/fine_masks/observations.py#L293-L311)会先校验已有回复，遇到同一越界仍会停止。建议在副本中保留通过的 13 帧，只为失败的 3 帧申请补标预算，记录每帧原回复、失败位置和修订结果。沿用同一几何标准，全部通过后再构建精细背景。

**审阅问题**　是否接受以三帧补标作为单独的恢复实验？本次只记录缺口，程序、样例与验收条件均未改动。保留原目录，后续另行授权的复验单独记录。本次停在 R10。

**后续处理**　[R10.1](./R10.1-fine-mask-recovery.md) 已在另一目录复用 13 帧、修正 3 帧并构建精细包。原目录和首次结果保持不变。[R10.2](./R10.2-motion-observation-recovery.md)已离线恢复 8 批运动观测。[R10.3](./R10.3-friction-scan.md)完成五档扫描，选出 2 倍。[R10.4](./R10.4-working-friction.md)已生成本机 M8 发布包并离线核对 M9 交接。[R10.5](./R10.5-friction-sweep.md#run) 从该发布包完成 2 倍搜索，c009 通过仿真验收，技术交付通过，未触发换档。接续记录见本机 `outputs/r10.2-recovery-FjMQtPcT/r10.5-check-o0GVHOSx/first.md`。首次独立重建仍记为受阻。
