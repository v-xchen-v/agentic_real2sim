# Astra Pipeline · 重构进展与固定 c008 回放

<details>
<summary>只想复现时展开这里。先保存首次结果，再读后面的分析。</summary>

## 独立复现入口

从这个项目根目录用 Bash 执行。任务是用已选位移重放一次抓取，交付报告、两个机位的视频和索引页。不调用模型，不重做搜索。

- 程序版本 `079bc54`。需要本机 [CP2 仿真环境](../../scripts/astra_sample.md)、EGL、FFmpeg 和 ffprobe。实测 Python 3.10.18、MuJoCo 3.5.0、NumPy 1.26.4、OpenCV 4.12.0。换机器时用 `CP2_PYTHON` 指定等效解释器的绝对路径。
- 随本说明提供 [verify_c008.py](./verify_c008.py)。另取同一版本的 `c008-inputs.tar`。本机位置和校验值见命令，异机需由样例维护者提供同一文件并设置 `C008_INPUTS` 绝对路径。包和本说明均未包含在上述代码提交里。
- 若缺少材料、校验失败或需临时补命令，记录首个缺口后停止。预计需约 4 GB 临时空间，运行数分钟。

```bash
(
  set -eu
  root=$PWD
  py=${CP2_PYTHON:-/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python}
  pack=${C008_INPUTS:-"$root/outputs/pipeline-refactoring/fresh-20261218T075807Z/c008-inputs.tar"}
  check="$root/docs/pipeline-refactoring/verify_c008.py"
  test -x "$py" && test -f "$check" || { echo "缺少解释器或检查脚本" >&2; exit 1; }
  printf '%s  %s\n' 9750fc7ec43c1d78c1482e144be8ae18c2e32eebcdbb7d34f895b54d22975d6d "$pack" | sha256sum -c -
  mkdir -p "$root/outputs"
  run=$(mktemp -d "$root/outputs/c008-XXXXXXXX")
  work=$(mktemp -d)
  printf '记录目录 %s\n临时工作区 %s\n' "$run" "$work"
  git clone -q --local --no-checkout "$root" "$work/code"
  cd "$work/code"
  git checkout -q --detach 079bc542f59bd1cfbdd26ccf564a4c40cfeced2c
  tar --keep-old-files -xf "$pack"
  mkdir "$work/home"
  export HOME="$work/home" PATH="$(dirname "$py"):/usr/local/bin:/usr/bin:/bin"
  env -i HOME="$HOME" PATH="$PATH" MUJOCO_GL=egl PYTHONNOUSERSITE=1 \
    "$py" scripts/astra_sample.py c008 "$run/result" > "$run/replay.log" 2>&1 || {
      tail -n 20 "$run/replay.log" >&2
      exit 1
    }
  "$py" -I "$check" "$run/result" > "$run/check.json"
  cat "$run/check.json"
)
```

两个命令均成功才报告技术交付通过。打开记录目录下的 `result/index.html`，确认两路视频可以播放。若需评价视觉质量，分别记录机位、时刻和观察。独立验收请另存首次结果、退出码和任何额外操作。临时工作区仅供本次执行，核对后可清理。

</details>

## 本轮进展

**[R3 输入来源补证](./changes/R03-input-sources.md)复验通过，待人工 Review。** 新输出目录仍会读取历史工作摩擦、碗方案和展示背景。只把状态缓存换成另一候选的文件，程序就会把声明的 0.75 冻结成 0.50。

- **看证据**　[两套目录对照](./02-baseline.md#r3) · [按阶段查输入版本](./02-baseline.md#r3-inputs) · [本机与干净检出的缺件](./02-baseline.md#r3-assets)。
- **复核**　[Review 后补充的四项对照](./02-baseline.md#r3-review)已纳入[17 项 R3 检查和原有 45 项检查](./02-baseline.md#r3-checks)。全部通过，业务行为仍保持原样。
- **下一步**　[计划 R4](./decisions.md#next) 处理工作摩擦交接，尚未开始。

此前的 [R1 补证](./changes/R01-search-recovery-baseline.md)与 [R2 修复](./changes/R02-search-recovery-fix.md)解决了搜索恢复漏计，另有 [R2.1 候选错配](./changes/R02.1-candidate-identity.md)和 [R2.2 记录损坏](./changes/R02.2-recovery-errors.md)的处理。[复核修复前后](./02-baseline.md#compare-recovery)。

[整体计划与优先级](./decisions.md#backlog) · [七项判断](./decisions.md#questions) · [目标流程](./decisions.md#target) · [按阶段核对来源](./decisions.md#plan) · [固定回放独立验收](#fixed-verification)

<a name="work-item"></a>

### 按编号执行与 Review

以下用 R1、R2 举例。当前可发 **`Review R3`** 核对输入来源。包括 `git commit R1` 在内，下面四条都是发给 Codex 的消息，请勿直接粘贴到终端。

| 指令 | 在这个项目中会做什么 |
| --- | --- |
| `执行 R1` | 对照正常完成和两个中断时点。只补测试和证据，更新 [R1 变更记录](./changes/R01-search-recovery-baseline.md)与[计划](./decisions.md#r1)，保持业务逻辑不变。 |
| `Review R1` | 只读核对三组测试、实际差异与验收条件。重点检查已保存的 `calls` 和实际进入 `propose` 的次数是否分开记录。 |
| `git commit R1` | 只在本地提交 R1 的测试与文档，返回提交哈希和文件范围。保留其他工作区改动，不推送。 |
| `执行 R2` | 先看 R1 是否确认了恢复差异和复现条件。证据充分才按 [R2](./decisions.md#r2) 修复，否则说明缺口。 |

需要调整时可说“按 Review 意见调整 R1，复验并追加到原记录”。要查其他编号，从[计划表](./decisions.md#backlog)的“状态与证据”打开对应记录。固定回放的独立验收按[专用入口](#fixed-verification)另做。

1. **动手前**　核对基线版本、依赖、允许差异和验收条件。按编号查找 `changes/` 中的记录，首次才新建，文件名如 `R01-search-recovery-baseline.md`。每项一份，复验保留首次结果。
2. **验证后**　用同一输入写 Before / After。补证写原来已知和本次新证据，修复写程序行为的实际差异。链接改动的函数、测试、复现命令和阶段证据，列出限制、回退条件、对后续项的影响和一个审阅问题。
3. **交给人审阅**　记录回链计划的固定编号，计划行链接记录。分开写验收与人工 Review 状态。更新本页进展，给出下一项提示词后停下。若受阻，保留首个缺口。收到人工意见后再记决定和复验结果。

提交时将本项代码、测试和记录放在一起。用 `git log --oneline --fixed-strings --grep='(R1)'` 查该编号的提交，用记录文件的 Git 历史查对应版本。

<details>
<summary>下一项 · 仅在决定执行 R4 时使用</summary>

```text
只做 R4 工作摩擦交接。按 docs/pipeline-refactoring/README.md 的“按编号执行与 Review”执行。
读 decisions.md 的 R4 和 02-baseline.md 的“CP3 的工作摩擦是谁交给搜索的？”。
核对扫描与发布后的清单版本、报告和 working_friction.json 的消费方式。先查是否有可复用的生成入口。
用同版报告定位拟合集选出的候选，补齐可重复的交接方法，保留 range_only，不用保留集重新挑选。
核对候选 ID、倍率与五份文件的路径和摘要。正常样例 mu_0p75 应冻结 0.75。
在临时目录复用 R3 的跨候选反例。只换成 mu_0p50 的有效 states 引用也要在冻结前停止，另测缺件与摘要错配。
保留历史样例和固定回放。R6 的机位、采样和裁剪来源检查留待后续。
记录 Before / After、验证证据及回退条件，更新计划和首页。停在 R4，不实施 R5、R6。
```

</details>

### 固定 c008 的交接进度

只检出代码会在校验历史包时停止。给出匹配的样例包后，原程序能自动跑完仿真和视频交付。**新 Session 独立验收仍待完成**，可与 R1 分开安排。只把[验收提示词](#fixed-verification)和必要输入交给独立验收者。

[固定路径与入口](./01-as-is.md) · [运行对照](./02-baseline.md) · [交接材料与同机验证](./03-workflow.md) · [原决策](./decisions.md#fixed) · 本机页面 `outputs/c008-zBXzboMz/result/index.html`

## 六类记录怎么读？

**想读懂一次决定**，沿着“提出 c008 → 判断是否成功 → 看视频后修订标准”读。**想自己动手**，从下表任选一个问题，运行对应检查。

| 问题 | 记录 | 证据来源 |
| --- | --- | --- |
| 罐子最后在碗里，为什么还会失败？ | [Workflow · 筛选候选与交付](./workflows.md) | 既有评价、离线重排、实跑 |
| 恢复时怎样避免多进入一次提案函数？ | [Orchestration · 持久化、预算和恢复](./orchestration.md#patience) | R1 受控中断对照，R2 已修复 |
| 模型调用 8 次，为什么仍是固定流程？ | [固定 LLM · 选场景与量尺寸](./fixed-llm-calls.md) | 历史回复、离线重算 |
| 能修改什么，什么时候该放弃？ | [半 Agentic · 修碗和调整位移](./half-agentic.md) | 历史反馈、边界实验 |
| 能自己选机位、看新图再决定吗？ | [Agentic · 自主取景](./agentic.md) | 原 AR2S 的另一条路径，工具替身实验 |
| 用户看到了评分漏掉的什么现象？ | [Human · 改判与复核方法](./human.md) | 历史用户复核，新增复核方法 |

**范围**　当前独立验收只针对固定回放。上游场景理解和抓取搜索用于解释结果来源，没有重新请求模型。CP3-M1 工作摩擦与 CP3-M2 抓取对齐仍使用历史目录名 `cp2_m8`、`cp2_m9`。

<a name="checks"></a>

<details>
<summary>动手复核 · 9 个离线检查</summary>

在项目根目录使用 CP2 仿真环境，Python 3.10。使用随代码提交的样例和本目录 [check_extraction.py](./check_extraction.py)，无需额外回放包。只在临时目录写模拟状态。

```bash
# 激活 CP2 环境后运行全部检查
MUJOCO_GL=egl python -B docs/pipeline-refactoring/check_extraction.py

# 单独检查中断恢复，把方法名换成下方任意一项即可
MUJOCO_GL=egl python -B docs/pipeline-refactoring/check_extraction.py Extraction.test_interrupted_patience
```

- 场景与几何用 `test_scene`、`test_dimensions`、`test_edit`。
- 提案与编排用 `test_proposal`、`test_rejection`、`test_recovery`、`test_interrupted_patience`。
- 选取和工具边界用 `test_selection`、`test_views`。

R2 更新了 `test_interrupted_patience`，现在要求正常执行与中断恢复的完整历史一致。其他检查仍按原条件验证。[R1 与 R2 的完整对照和测试命令](./changes/R02-search-recovery-fix.md)。模型请求、物理计算、LangGraph 调度与实际渲染不在这些检查内。

</details>

<a name="fixed-verification"></a>

<details>
<summary>固定 c008 独立验收 · 新 Session 只发这一段</summary>

```text
只做 Phase 5。请在本项目只截取 docs/pipeline-refactoring/README.md 的“独立复现入口”
到折叠块结束，按其中说明交付固定 c008 回放。首次运行前不要读原对话、分析或旧结果。
需要临时补材料、变更命令或运行失败就停。把实际输入、命令、退出码、产物和首次介入
写入同目录 05-verification.md。保存后再看完整索引、基线和交接记录。
分别判断独立运行、可复用范围、程序与人的分工。标出未做的检查，更新索引。不改业务代码。
```

</details>

<details>
<summary>固定 c008 的阶段记录 · 2026-12-18 · 079bc54</summary>

| 阶段 | 状态 |
| --- | --- |
| 0 | 跳过。未依赖原开发对话，从提交的代码和样例重新取证。 |
| 1 | [还原固定路径](./01-as-is.md)，[六类记录](./workflows.md)补充上游决定和跨路径对照。 |
| 2 | [完成实跑与缺件对照](./02-baseline.md)。 |
| 规划 | [保留现有回放，补齐材料交接](./decisions.md#fixed)。 |
| 3 | [交接与验证](./03-workflow.md)。 |
| 4 | 跳过。当前问题没有要求改变选取策略。 |
| 5 | 待新 Session 验收。 |

</details>
