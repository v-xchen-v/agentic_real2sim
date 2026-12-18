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

- **目标**　让接手者能从 Astra 的观测输入一路追到最终交付，分清本次运行、历史复用和需要人判断的部分。
- **已知**　固定 c008 回放已有技术交付证据。重新搜索仍可能出现两个问题。新输出目录会继续读取历史样例，搜索中断后还可能多请求一次模型。详见[七项判断](./decisions.md#questions)和[目标流程](./decisions.md#target)。
- **下一步**　只做 [R1 搜索恢复补测](./decisions.md#next)。已有离线对照可复现一次差异，先补第二处中断的证据。无需模型、真实仿真或改动业务逻辑。

[整体计划与优先级](./decisions.md#backlog) · [按阶段核对来源](./decisions.md#plan) · [固定回放独立验收](#fixed-verification)

<details>
<summary>下一轮 · 只做 R1，复制这段到项目 Session</summary>

```text
只做 Phase 2 的 R1 搜索恢复补测。读 docs/pipeline-refactoring/decisions.md 的“下一项 R1”、
orchestration.md 第 4 节、check_extraction.py 的 test_interrupted_patience 和
ar2s/astra63/grasp_alignment/search.py 的 run。核对版本和已有基线。
用保存的 c004 评价、临时目录和替身，对比正常完成、候选写入历史前中断、写入后仍有 pending 时中断。
分别记录恢复前磁盘状态、最终候选与计数、模型提案函数进入次数、物理执行次数、停止原因。
只新增独立测试，在 02-baseline.md 追加脱敏结果，按编号更新 decisions.md 和 README.md。
不改业务代码、历史样例、原离线检查和固定回放入口，不调用真实模型、仿真或渲染。
无法隔离或原始基线不符时记录缺口后停下。三组证据齐备后给出下一步，不实施 R2。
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
| 中断恢复后，候选完全相同，为什么还要再问一次模型？ | [Orchestration · 持久化、预算和恢复](./orchestration.md#patience) | 新发现，受控中断对照 |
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

版本 `079bc54` 的 9 项检查均复现预期观察。部分检查专门复现缺口，通过不代表缺口已修复。模型请求、物理计算、LangGraph 调度与实际渲染不在这些检查内。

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
