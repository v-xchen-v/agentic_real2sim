# R13 · 给定一份输入清单，程序能否接手到 M9 交付？

2026-12-25 · [计划](../decisions.md#r13) · [使用指南](../03-workflow.md#r13) · [代码](../../../scripts/astra_pipeline.py) · [测试](../../../tests/test_astra_pipeline.py)

**范围**　从当前 DROID 实验已有的 CP1 场景、录制、标定及粗标注开始。人选择是否重建、运行到哪里和允许多少补试。程序负责交接。沿用现有模型、物理算法和验收标准。基线为 `94dd753` 加工作区的 R12 补修。

## Before / After

| 同一份 `inputs.json` | 之前 | 现在 |
|---|---|---|
| 从 CP1 重建 | CP2 执行 8 步，后面还要手工依次启动 6 条命令 | [`steps`](../../../scripts/astra_pipeline.py#L20) 复用同一份 CP2 配方，随后按顺序执行标注、背景构建、运动观测、扫描、发布与搜索 |
| 复用 CP2 | 人分别指定扫描目录、发布包和搜索目录 | `reuse` 从 `motion/observations.json` 和选定的 CP2 交付开始，固定使用本轮 `scan/`、`published/` 和 `search/` |
| 中断或分批执行 | 依赖终端记录判断哪些命令执行过 | `pipeline.json` 保存输入路径、方式、预算、停止点、已完成步骤和未完成步骤。阶段退出成功且有交接文件才推进。再次执行须显式 `--resume` |
| 看交付 | 打开报告确认任务结果和补试 | [`delivery`](../../../scripts/astra_pipeline.py#L75) 对照报告、选择、验证与清单，检查选中场景、状态、接触、页面和两个视频。分别报告主搜索和补试 |

**为什么需要这一份进度记录？** 运动观测开始时就会创建 `observations.json`，即使模型还没返回。仅凭文件存在会提前进入扫描。反过来，每次都从第一步启动又会重复消耗算力。程序在启动步骤前和确认交接后分别替换进度文件，避免写到一半留下截断的 JSON。临时中断时可能仍显示当前步未完成，保留现场优先。M9 的提案、候选和剩余预算仍由原模块管理。

**为什么限制同时启动？** 进度文件只能描述先后顺序。两个进程读到同一个中断点时都可能发起模型请求。新入口在执行期间占用本地实验目录的排他锁，子进程继承它。预览不占用锁。直接调用单项模块的用户仍需自己避免并发写入。

## 验证记录

以下是同一条 DROID 录制的分段验证，外部 Astra 请求为 0 次。原始记录在 `outputs/r10.2-recovery-FjMQtPcT/`。新产物只保存在本机 `outputs/` 下。

| 运行范围 | 实际执行和依据 |
|---|---|
| `r13-rebuild-yRoMaXrW/` | 用原四项输入，从 CP1 执行到 `--until cp2`。八步完成。与原记录相比，控制表、时间对齐、M5 状态和接触数据逐字节一致。M6 仍为 `can_tipped_and_not_in_bowl`。粗背景包通过校验。原停止点续跑 0 步，预览延伸到搜索共 6 步 |
| `r13-reuse-4E3FUvHJ/` | 仅复制原 `inputs.json`、`cp2/`、`fine/` 和 `motion/` 到同层新目录。`--until scan` 重新跑五档，报告内容、状态与接触均与原记录一致。`--resume --until publish` 只执行发布。两路视频各 616 帧，M9 的来源检查和工作倍率交接通过。仍为 `range_only`，工作倍率 2。再次续跑执行 0 步，预览延伸到 `search` 只有 M9 一条命令 |
| `r13-test-only-rebuild-oe5zlxtt/` | 用已有 CP2 输出代替前八步。模型替身按原请求提供 16 帧已修正轮廓，按图像匹配 8 批运动观测。仅在替身回复中将不可见点改用当前格式的零不确定度。实际构建和渲染精细背景，32 条观测通过扫描前检查 |
| `r13-test-only-reuse-_txqju55/` | 用已有扫描和发布包代替 M8。首轮提示词与证据图一致后，替身返回原 c001 提案，第二轮按测试设计返回 `stop`。实际执行 1 次新位移回放。状态、接触及评价与原 c001 逐字节一致。选中 c001，交付双机位视频。重复续跑未启动子进程 |

**两份 `test-only` 记录仅用于测试。** 提案停止由测试指定，不能推断在线模型会在同一时刻停止。上述两条局部联调未串成一次在线模型全程验收。原 R10 的首次失败记录不变。未验证新 episode、跨机器恢复或真机真实性，人工未签收。

本机 `outputs/pipeline-refactoring/r13-verification-fV2ppUvW/` 保存对照结果、测试日志和离线替身脚本。对现有历史交付另行只读核对，0.75 倍的 c007 和 2 倍的 c009 均能读出各自的选择与任务结果。没有硬编码赢家。

**从本机已发布结果接手**　先打开 `outputs/r13-reuse-4E3FUvHJ/published/index.html`。下方命令只预览 M9。移除 `--dry-run` 会启动在线提案和物理回放，补试预算沿用 0。

```bash
python scripts/astra_pipeline.py --mode reuse --inputs outputs/r13-reuse-4E3FUvHJ/inputs.json --resume --until search --dry-run
```

## 复验和回退

在仓库根目录进入 CP2 环境。以下检查无新增模型请求。359 项 Astra 测试通过，其中 12 项覆盖新入口。另有 9 项流程检查通过。

```bash
export MUJOCO_GL=egl
python -B -m unittest discover -s tests -p 'test_astra_pipeline.py'
python -B -m unittest discover -s tests -p 'test_astra*.py'
python -B docs/pipeline-refactoring/check_extraction.py
```

新入口覆盖预览、暂停与显式延伸、异常退出、缺交接文件、输入或预算变更、目录冲突、两类标注恢复、无工作倍率、搜索中断和交付错配。用[同一份清单](../03-workflow.md#r6-2)可回退到分步命令，保留原记录。已由模块生成但尚未登记完成的普通输出目录需要先排查，程序不会覆盖，也不会仅凭目录存在接手。

**Review 时重点看**　如果 `scan` 刚结束，接手者只输入 `--resume`，会不会启动发布或消耗搜索预算？在原停止点应执行 0 条命令。显式扩到 `publish` 应只执行一次发布。

<a name="online"></a>

## 新 Session 在线验收 · 2026-12-25

**`4bda74e` 首轮独立重建失败。** 加做的一次恢复实验完成交付。两份记录分别保留，以下路径相对本机 `outputs/`。验收使用同一条 DROID 录像、默认预算、`gpt-6.3-astra` 和 [R13 入口](../03-workflow.md#r13)。

| 实验 | 实际观察 | 证据 |
|---|---|---|
| 隔离环境尝试 | EGL 初始化失败，停在 CP2 M3，0 次模型请求 | `r13-independent-dPs0RlGS/first.md` |
| 正常 GPU 环境，新 Session 独立启动 | CP2 完成。16 次标注都收到 HTTP 200，15 帧轮廓合法，索引只登记 8 帧。`ext2/000000` 的 `polygons[4].holes[0]` 有 4 个顶点越界。程序退出，未进入精细背景 | `r13-independent-0msvT1Ux/{first.md,run.log,pipeline.json}` |
| 保留原现场，在副本授权一次修正 | 手工运行 [R10.1](./R10.1-fine-mask-recovery.md) 的 `--repair-holes 1`，只删除与外部相通的孔，15 帧及全部外轮廓不变。再用 `--resume --until search` 自动交付，无需重跑 CP2 | `r13-recovery-bX974Bpj/{recovery.md,repair-check.log,counts.log,selection-check.log,delivery-check.log}` |

**恢复后的结果**　M8 给出工作倍率 0.75×（`range_only`）。9 个新位移中 5 个通过仿真任务门槛，本轮 c008 为 `[-7.125, -10, 0]` mm，合格举起 8.72 秒，拟合损失从 23.0878 降至 2.2777。含零位移的 10 个配置用完，停止原因为 `budget_exhausted`。候选编号只在本次目录有效。两阶段共 34 次模型调用、15 次完整回放。273 项交付文件和两路各 616 帧的视频通过核对与解码。见 `r13-recovery-bX974Bpj/search/index.html`。

此次人工决定是允许额外花一次请求，校验标准没有改变。[R13.1](../decisions.md#r13-1) 将授权移到启动时。人工视觉质量、真实物理保真度和跨 episode 泛化均未验收。
