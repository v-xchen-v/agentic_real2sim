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
