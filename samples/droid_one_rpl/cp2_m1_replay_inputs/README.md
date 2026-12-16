# CP2-M1 sample：回放输入与时间对应

Episode：`RPL+32cba90c+2023-11-30-20h-49m-27s`。本目录是已执行 M1 的完整输出；**没有执行 MuJoCo 动态回放**。

入口为 [replay_inputs.json](replay_inputs.json)。输入来自相邻的 `prepared_episode/`、`cp1_m6_checkpoint/` 及 repo 提供的 Panda + Robotiq 模型，以相对路径和哈希引用，不重复复制视频/网格。移动整个 repo 可保持引用；仅复制本目录则不足以复现。

| 实际结果 | 值 |
| --- | --- |
| H5 记录 / 有效命令 | 286 行 / 270 条 |
| 未下发动作的行 | 0～10、281～285；保留等待时间 |
| 共同零点 | CP1 `t_init = 1701398967154 ms` |
| 首条 / 末条命令 | 0.906 s / 20.117 s |
| 声明回放终点 | 20.475 s，末行 `step_end` |
| 初始实测状态 | 第 0 行，读取区间中点距零点 +66.5 ms |
| 视频 | ext1/ext2 各 284 帧，首帧左眼均与 CP1 参考 PNG 相同 |
| 视频采集覆盖 | ext1：0～20.201 s；ext2：0.005～20.206 s |
| 模型资产 | 2 XML + 67 网格 + 2 许可证，共 71 个文件 |
| 模型调用 / 仿真执行 | 0 / 未执行 |

核心功能是固定“哪些目标在什么时候交给哪个已有机器人”，并提供与真实画面的时间映射。采用记录下发时间的因果保持：新指令到来前保持上一目标；不按 MP4 标称 60 FPS 运行，不向未来目标插值。初始等待使用最近实测姿态，明确保留 66.5 ms 的近似误差。第七关节偏移和夹爪控制转换只应用一次。

- [control_schedule.json](control_schedule.json)：下游正式控制目标、初态和时间约定，应该 Git 跟踪。
- [time_alignment.json](time_alignment.json)：568 帧的时间对应及 286 行 H5 时钟，应该 Git 跟踪。
- [robot_manifest.json](robot_manifest.json)：现有模型/RobotProfile 与资产哈希，基座 identity 是待验证约定。
- [collector_semantics.json](collector_semantics.json)：跳过行含义的源码依据及历史版本限制。
- [run.json](run.json)：实际检查、环境版本与实现哈希。`success=true` 仅表示 M1 成功。
- `recorded_streams.npz`：本地完整保存、Git 忽略，可从 H5 重建；缺失不阻塞合同加载。若存在则校验其 payload 哈希。

除 NPZ 外，本目录文件均拟跟踪；`SHA256SUMS` 只覆盖这些跟踪文件。源 H5 中保留原始动作与观测，`replay_inputs.json` 另记录 NPZ 和源文件哈希。CP1 完整网格/图片本来就是可恢复缓存，运行源完整性校验前须存在，恢复方法见 [CP1-M6](../cp1_m6_checkpoint/README.md)。

零模型调用重建到新目录：

```bash
python -m ar2s.astra63.replay_inputs \
  --output outputs/astra63_droid_checkpoint2/cp2_m1_reproduce
```

程序拒绝覆盖已有目录。默认输入即本 episode 的 prepared 数据和 CP1 包；完整输入输出、控制公式、时间解释与加载示例见 [模块说明](../../../ar2s/astra63/replay_inputs.md)。CP1 仍为 `not_accepted`，机器人 FK、质量/碰撞和动态结果仍待后续模块。
