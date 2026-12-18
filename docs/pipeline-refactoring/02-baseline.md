# 改动前 · 同一条命令，样例从哪来？

**首次失败在历史包校验。** 当前提交的 [样例命令](../../scripts/astra_sample.md) 能启动程序，但 Git 没有提供运行所需的全部资产。补齐已核对的样例后，同版入口才完整交付。下表沿一次排障过程逐行保留第一次失败。

2026-12-18 · `079bc542f59bd1cfbdd26ccf564a4c40cfeced2c` · 独立 checkout 根目录 · CP2 环境版本见[复现入口](./README.md)。使用 `env -i`，保留 HOME、指定 PATH、`PYTHONNOUSERSITE=1` 和 `MUJOCO_GL=egl`。命令为 `python scripts/astra_sample.py c008 <每次全新输出路径>`。

| 尝试 | 在前一次基础上改变什么 | 退出码 / 秒 | 实际停止位置 |
| --- | --- | --- | --- |
| `git-only` | 仅取提交内容，使用已有仿真环境 | 1 / 1.06 | `alignment` 校验 M9 抛出 `Missing/escaping package asset`。按清单顺序核对，312 项缺 109，首缺 `candidates/c000/cache/closure.json`。 |
| `m9` | 补 M9 清单缺件 109 项 | 1 / 5.39 | 进入 `Experiment`，M8 缺 `candidates/mu_0p50/cache/contacts.npz`。 |
| `m8` | 再补 M8 清单 243 项中的 156 项 | 1 / 5.99 | 进入 `load_replay_run`，M5 的回放资产不全。 |
| `bundle` | 从本机冻结样例补余下 3,882 项，核对已有文件，保留符号链接 | 0 / 188.30 | 复用零偏移，实际重放 c008，发布两路视频和页面。 |

前三次均未创建结果目录。补件由开发时 Codex 执行，程序没有自动恢复。最后一次启用了 `strace -f -e trace=openat` 记录文件访问，耗时不能用来做性能比较。样例副本中共有 4,147 个 Git 忽略项。复制后的全量校验将目录符号链接按链接目标比对，常规文件按 SHA-256 比对。

### 交付要查到哪一步？

- **进程中途**　08:02:46 UTC 的 `partial.json` 记录任务已经通过，但 `render.json` 和 `index.html` 仍不存在。此时程序还在执行。
- **退出以后**　c000 未完成任务，c008 被判 `lifted_and_placed_in_bowl`。读回 `states.npz` 与历史 SHA-256 一致，状态摘要为 `d083515426e3b266df216433a5ce729239a381736e554c158585bcd7f530ba4e`。两路视频各 616 帧，H.264，1920×424，30 fps。页面 10 个不同的本地引用全部可读。
- **范围**　模型调用 0 次，新增物理回放 1 次。没有新搜索或保留集验证。文件检查不能代替人工视觉复核。

<a name="proposal"></a>

### c008 的来源只作离线核对

保持 `calls/007/proposal.json` 不变，对 `calls/007` 和 `calls/008` 的 `memory.json` 分别调用 `validate(proposal, memory["candidates"])`。前者得到 `[-7, -7, 3] mm`，后者报 `Duplicate candidate`。输出见 `check_proposal.log`，解释见[半 Agentic](./half-agentic.md)。

### 证据在哪里？

根目录下 `outputs/pipeline-refactoring/fresh-20261218T075807Z/` 保存本机原始证据，Git 不包含这些文件。各尝试用同名前缀的 `.meta`、`.time`、`.log` 记录版本、退出和日志。`m9.json`、`m8.json`、`bundle.json` 记录每批补件。`bundle.check.json` 记录交付检查。`tests.log` 记录已提交的 `test_astra_sample_scripts.py` 和 `test_astra_grasp_alignment.py` 共 8 个测试通过，未使用工作区未提交的测试。

[改动与对照](./03-workflow.md) · [设计判断](./decisions.md)

<a name="r1"></a>

## R1 · 已有 c004 评价时，从两个时点恢复会怎样？

2026-12-18 · 业务代码与样例 `53eea87` · CP2 环境 Python 3.10.18 · [变更记录](./changes/R01-search-recovery-baseline.md) · [计划 R1](./decisions.md#r1)

**正常路径会停止。两个恢复路径都保留了完整候选，却少算一次未改善，准备再取提案。** 本次只观察搜索循环。固定 c008 回放的结果不参与本对照。

### 固定条件与中断点

从 [第 4 次提案前的记忆](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/calls/003/memory.json)取 c000–c003 和前三条尝试。使用[保存的提案](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/calls/003/proposal.json)和 [c004 评价](../../samples/droid_one_rpl/cp2_m9_grasp_alignment/candidates/c004/evaluation.json)。c004 有效，加入前后最佳候选均为 c003。人工设 `calls=3`、`stale=2`，停止阈值为 3。

每组使用新的临时目录，预先放入相同评价。R1 测试运行真实的 `search.run`，用替身隔离实验环境、展示、提案与物理执行。在旧版 `search.py` 第 42 行候选写回前或写回完成后抛出异常，先读取磁盘，再对同一目录重新调用 `run`。没有模拟文件写到一半的损坏或实际进程崩溃。

| 场景 | 中断时磁盘上的候选 | 中断时 `pending` | 中断时 `calls / stale` |
| --- | --- | --- | --- |
| A 正常 | 无中断 | — | — |
| B 候选写回前 | c000–c003 | c004 | 4 / 2 |
| C 候选写回后 | c000–c004 | c004 | 4 / 2 |

B、C 中断时均有完整的 `evaluation.json`。两组都已记入第 4 条尝试，尚无 `stop_reason`。中断前已进入一次 `propose`。

### 最后一次截停时的实测结果

| 场景 | 已保存 `calls` | `stale` | 进入 `propose` 的次数及索引 | `execute` 次数 | 停止原因与截停位置 |
| --- | ---: | ---: | --- | ---: | --- |
| A 正常 | 4 | 3 | 1 次，`[3]` | 0 | 已写 `no_improvement_patience`，写入选取文件前截停 |
| B 写回前恢复 | 4 | 2 | 2 次，`[3, 4]` | 0 | 未产生，进入下一次提案时截停 |
| C 写回后恢复 | 4 | 2 | 2 次，`[3, 4]` | 0 | 未产生，进入下一次提案时截停 |

三组均为 c000–c004，c004 只有一条。四条 `attempts` 均为 `accepted`，索引 0–3 依次对应 c001–c004。`pending` 均已清除。测试逐项比对候选与尝试的完整内容。

`calls` 是累计写入的计数，提案次数只统计本次对照，含恢复前后。[循环](../../ar2s/astra63/grasp_alignment/search.py#L186-L196)先进入 `propose`，返回或处理请求失败后才增加计数。B、C 的替身在第二次进入时就截停。三组真实模型请求、物理重跑、渲染均为零。无法据此判断历史实验发生过中断或产生了额外费用。

### 复核

R1 当时在仓库根目录激活 CP2 环境。原对照 1 项和新增 3 项测试均通过，退出码 0。[R2](./changes/R02-search-recovery-fix.md) 已将相同命令下的断言改为检查正确的停止行为。再次运行会验证当前代码。

```bash
MUJOCO_GL=egl python -B docs/pipeline-refactoring/check_extraction.py Extraction.test_interrupted_patience
MUJOCO_GL=egl python -B -m unittest discover -s tests -p 'test_astra_search_recovery.py' -v
```

另从 `53eea87` 取相关源码、原检查和上述三份样例文件，加入新增测试，在临时目录用独立 HOME 和同一解释器复跑，两条命令均通过。工作区原有 9 项离线检查也全部通过。**这里的通过表示旧行为可以重复观察，修复验收见 [R2](./decisions.md#r2)。**

<a name="compare-recovery"></a>

### 怎样重新看到修复前的两个失败？

R1 的三项原始测试保存在提交 `0f1310e`，业务代码与 `53eea87` 相同。R2 将它们改为回归测试。要复核旧行为，在仓库根目录激活 CP2 环境，确保本地 Git 有 `53eea87`，运行以下命令。

```bash
MUJOCO_GL=egl python -B docs/pipeline-refactoring/compare_search_recovery.py
```

[对照脚本](./compare_search_recovery.py)在临时目录导出旧版依赖和三份样例，用[同一组中断条件](../../tests/test_astra_search_recovery.py#L47-L108)先跑旧版，再只换入工作区的 `search.py`。C 按旧版写入顺序构造仍带 `pending` 的历史。两版分别启动独立 Python 进程，不切换工作区分支。

| 2026-12-18 实测 | A 正常 | B 写回前恢复 | C 写回后恢复 |
| --- | --- | --- | --- |
| `53eea87` | `stale=3`，`[3]` | `stale=2`，`[3, 4]` | `stale=2`，`[3, 4]` |
| 当前 `search.py` | `stale=3`，`[3]` | `stale=3`，`[3]` | `stale=3`，`[3]` |

六行均为 `calls=4`。方括号是实际进入 `propose` 的索引。脚本退出码 0 表示旧版两处漏计均已复现，当前版三组都按预期停止。它没有重跑真实搜索，也没有绕过真实实验目录的版本检查。
