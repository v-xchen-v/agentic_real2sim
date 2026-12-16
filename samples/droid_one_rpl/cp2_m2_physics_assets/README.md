# CP2-M2 sample：碰撞资产与物理先验

Episode：`RPL+32cba90c+2023-11-30-20h-49m-27s`。已生成并验证物理资产；**尚未装配机器人或执行真机动作回放**。

入口：[physics_assets.json](physics_assets.json)。输入为相邻的 CP2-M1 合同和 CP1-M6 完整场景，按原米制坐标与初态引用。视觉网格保持不变，另生成碰撞分片；原 AR2S/CoACD 路径未修改。

| 实际结果 | 值 |
| --- | --- |
| 罐 / 碗凸分片 | 433 / 337；圆周 48 段 |
| 局部支撑 | 原 0.46 × 0.68 × 0.025 m 盒子，固定，无额外地面 |
| 动态物体 | 罐与碗均为 free body |
| 质量假设 | 罐 50 g、碗 250 g，用户确认无实测值 |
| 摩擦基线 | `[1.0, 0.005, 0.0001]`，原 repo 默认，未测量 |
| 最大弦误差界 | 罐约 0.061 mm，碗约 0.212 mm；不等于实物精度 |
| 接触探针 | 1,042 项全部通过 |
| 独立落入试验 | 实际罐碰撞资产落入固定的碗夹具，1.5 s，无 MuJoCo 警告 |
| 罐底轴心最终高度 | 约 7.999983 mm；模型碗内底 8 mm |
| 瞬态最低底部轴心 | 约 6.988136 mm，存在约 1.012 mm 软接触穿入 |
| 数值配置 | 步长 0.5 ms、接触时间常数 2 ms、多点凸接触 |
| 模型调用 / 机器人任务回放 | 0 / 未执行 |

质量和摩擦是可替换的基线假设。惯量由 CP1 几何体积分布归一到指定总质量计算，罐采用均匀填充外包络近似，不声称恢复空罐壁或内容物分布；不能用金属密度乘罐外包络来决定质量。每个 body 只有一份显式惯量，geom mass=0，避免重复计重。

查看 [碰撞剖面对照 HTML](collision_review.html)：黑线为 CP1 源网格，彩线为碰撞分片，可开关比较。该页面与 OBJ/XML/轨迹缓存本地完整保存、Git 忽略；新 checkout 需先恢复。

- [physics_config.json](physics_config.json)：冻结的质量、摩擦、来源、不确定性、数值设置及探针阈值。
- [validation_report.json](validation_report.json)：全部几何检查、接触位置/预期/结果和落入记录。
- [run.json](run.json)：实现哈希、运行环境与原默认摩擦的来源。
- `collision_scene.xml`：两动态物体与有限支撑的可编译碰撞场景，不含机器人、相机或视觉材质。
- `collision/`、`probe_*.xml`、`probe_drop_trace.npz`：可恢复碰撞网格和独立试验夹具/轨迹。

**固定碗只用于局部落入测试；正式交付中的碗仍然动态。** 探针通过不表示实际抓取成功，也不能验证真实碗的未知尺寸、物理参数或任意姿态。CP1 `not_accepted` 原样继承。

本目录 JSON、README、Git 规则与 `SHA256SUMS` 拟跟踪；校验表只覆盖跟踪文件，入口 manifest 另记录完整缓存资产哈希。恢复缓存（先确保 CP1 完整资产存在）：

```bash
python -m ar2s.astra63.physics_assets \
  --restore-cache samples/droid_one_rpl/cp2_m2_physics_assets/physics_assets.json
```

独立新运行：

```bash
python -m ar2s.astra63.physics_assets \
  --config samples/droid_one_rpl/cp2_m2_physics_assets/physics_config.json \
  --output outputs/astra63_droid_checkpoint2/cp2_m2_reproduce
```

用安装了 [CP2 物理依赖](../../../ar2s/astra63/requirements-cp2.txt)及 M1 读取依赖的 Python 运行。本机环境是 `/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python`。恢复会先独立重建并验证原哈希，只补齐缺失文件；不同实现/依赖产生不同哈希时停止，不覆盖结果。

完整输入输出、凸分片设计、参数公式、薄片接触问题与数值选择见 [模块说明](../../../ar2s/astra63/physics_assets.md)。下一模块是 CP2-M3 场景与已有机器人装配。
