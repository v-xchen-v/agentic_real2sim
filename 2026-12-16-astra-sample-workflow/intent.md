# 当前样例的固定脚本

2026-12-16 用户要求固定逻辑有脚本，先覆盖当前样例。第一版引入统一 registry、运行记录、fingerprint、锁和自动续跑。

2026-12-17 用户反馈过重。现精简为两个脚本：`scripts/astra_sample.py` 顺序调用已有 CP2 模块并提供本地查看；`scripts/astra_replay_c008.py` 复用已有执行/评估/渲染，重放固定 c008。删除新增的 `workflow/` 包与通用调度测试。原算法、样例及其检查逻辑保持原样。

只保留新目录、出错即停和 `--dry-run`。缓存恢复直接使用原模块命令，不再复制一套完整性检查或续跑机制。

[当前使用说明](../../scripts/astra_sample.md) · [验证记录](verification.md)
