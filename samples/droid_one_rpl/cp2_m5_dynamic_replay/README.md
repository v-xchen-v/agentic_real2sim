# CP2-M5 sample：首次动态回放

已从原 M3 `cp2_initial` 完整回放 **0～20.475 秒**。`baseline_complete=true`，无 MuJoCo warning；接触/闭环误差在声明的诊断预算内。**这不表示抓取成功**：日志显示罐子发生约 7.4 cm 位移、旋转约 91°，最终仍接触台面，期间没有罐—碗接触。行为与侧倒相符，机器结果仍留待 M6 视频/事件复核。

入口：[replay_run.json](replay_run.json)。查看：[index.html](index.html)，提供物体原点高度、关节目标误差、穿透和接触统计。**这是 M5 数值页面；real / sim 同步视频属于 M6。** M6 必须从本包实际仿真状态渲染，不另给对象做动画。

首次结果在 `outputs/astra63_droid_checkpoint2/cp2_m5_baseline_001`；本目录通过 `--publish-from` 复制同一次结果，只调整源引用，没有再次模拟或挑选成功试验。机器人、场景位置、质量/摩擦、控制器和动作均未修改。

## 实际结果

| 项目 | 本次值 |
| --- | --- |
| 物理步长 / 步数 | 0.5 ms / 40,950 次 `mj_step` |
| 完整状态样本 | 40,951 个，含初态与末态 |
| 有效命令 | 270 条，16 个 skip 行保持时间与旧目标 |
| 具体接触日志 | 每 5 ms，共 4,096 次采样、206,694 条接触记录 |
| 警告 / 数值故障 | 无 / 无 |
| 最大接触穿入 | 0.7634 mm，预算 3 mm |
| 最大 connect / joint 残差 | 0.6402 mm / 0.0004157 rad，预算 1 mm / 0.001 rad |
| 最大关节目标误差 | 0.09356 rad；超过 0.03 rad 目标误差预算的合计时长 6.7425 s，单独记录 |
| 与实测关节对照 | 286 行全部配对，最大误差 0.10626 rad，约 6.09°，joint4 |
| 罐：首次左/右夹爪接触 | 7.6425 / 7.6700 s；active 接触约束不等于夹住 |
| 罐：最大位移 / 旋转 | 74.131 mm / 91.295° |
| 罐：最大原点升高 | 28.576 mm；侧倒也会提高原点，不能作为抓取证据 |
| 碗：最大原点位移 | 0.0818 mm |
| 罐—碗接触 | 未记录到 |
| 采样单点法向力峰值 | 约 144.5 N，仿真求解值而非测量，不能据此认定真实力准确 |
| 模型调用 / 渲染调用 | 0 / 0 |
| 测试 | 10 个新增测试，107 个 Astra 相关测试全部通过 |

接触/闭环预算通过与目标跟踪误差超限可以同时发生，两个结果独立保存。真机控制器和现有 MuJoCo 位置伺服并未辨识等价；CP1 几何未验收、物理先验、零初速、精确硬件与真实图像精度等限制仍保留。

## 文件与下游接口

- [execution.json](execution.json)：运行覆盖、步数、警告、故障与末态可信状态。
- [diagnostics.json](diagnostics.json)：接触组时间区间、每步穿入/闭环预算、关节目标误差、物体运动事实；任务结果保持 `unclassified_pending_M6_review`。
- [observed_robot.json](observed_robot.json)：按真实状态读取中点配对的模拟关节 − 观测关节误差；不是相对控制目标的误差。
- [command_dispatch.json](command_dispatch.json)：逐指令实际物理步和是否已执行。
- [contact_catalogue.json](contact_catalogue.json)：geom/body/角色、关节地址、接触坐标/单位；active 只表示存在约束，不保证正力或稳固夹持。
- [config.json](config.json)、[run.json](run.json)：固定阈值、运行版本和实现哈希。
- `cache/states.npz`：每 0.5 ms 的完整 qpos/qvel/act/ctrl/执行器力、TCP 与物体位姿、自由关节速度、接触统计和闭环残差。
- `cache/contacts.npz`：每 5 ms 的原始接触点、geom 对、距离、frame 和局部 6D wrench；用 `sample_state_index + offsets` 索引。
- `cache/terminal_state.npz`：引擎完整 integration state，另存 qpos/qvel/ctrl/time；不能把它换作原 CP1 初态。

M6 先调用 `ar2s.astra63.dynamic_replay.bundle.load_replay_run` 校验全部源与资产、长度、索引和初态。渲染使用原 M3 相机以及本次状态，按 M1 视频采集时间配对。实拍分别只覆盖到约 20.201/20.206 s，末尾缺实拍不能填成“有对应画面”。失败运行也可诊断，但仅能在其有效日志覆盖范围内渲染配对。

## Git、重建和命令

JSON、README、Git 规则及顶层 `SHA256SUMS` 拟跟踪。三个 NPZ 和 HTML 可重算，完整保留本机但 Git 忽略。本包约 30.7 MB（十进制）；顶层校验表只覆盖跟踪文件，manifest 另记录全部运行资产哈希。

使用本机 `/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python` 或同等 [CP2 环境](../../../ar2s/astra63/requirements-cp2.txt)。M5 不渲染，无需 EGL；上游 M3/M4 的渲染缓存恢复仍需 EGL。

```bash
# 固定配置重新运行到新目录，不覆盖首次基线。
python -m ar2s.astra63.dynamic_replay \
  --output outputs/astra63_droid_checkpoint2/cp2_m5_reproduce

# 先恢复上游，再只补齐哈希相同的缺失缓存。
python -m ar2s.astra63.dynamic_replay \
  --restore-cache samples/droid_one_rpl/cp2_m5_dynamic_replay/replay_run.json
```

恢复在临时目录重新执行相同配置，逐资产比较哈希后才补齐缺失文件；不同代码或数值环境导致不一致时停止，不覆盖旧结果。操作与状态字段的完整解释见 [模块说明](../../../ar2s/astra63/dynamic_replay.md)。
