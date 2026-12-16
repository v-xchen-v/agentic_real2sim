# CP2-M6 sample：双机位 real / sim 对照与任务诊断

**首次回放及诊断材料已经交付；仿真结果为罐子侧倒、未进入碗中。** M6 读取同一份 M5 保存状态，物理 rollout 为 0，没有优化场景/动作/物理参数。

入口：[replay_review.json](replay_review.json)。打开：[index.html](index.html)。页面支持机位切换、暂停/逐帧、慢放、放大/全屏、事件跳转和点击诊断曲线跳时刻。每路视频把 real 与 sim 预合成在同一帧中，播放不会互相漂移。

`CP2_baseline_review_complete=true` 表示完整基线与可检查的对照材料已交付；`physical_fidelity_accepted=false` 与真实事件未独立标注保持不变。任务失败也属于本次已确认的交付范围。

## 实际材料

| 项目 | 本例结果 |
| --- | --- |
| 来源 | 原 M5 的 0～20.475 s、40,951 个保存状态；不重新运行物理 |
| 视频 | ext1 / ext2 两路左右合成 H.264 / yuv420p MP4 |
| 每路尺寸 / 编码帧率 / 帧数 | 1280×424 / 30 FPS / 616 帧 |
| 编码时长 | 20.5333 s；任务时间按 `timeline.json`，末尾包含精确 20.475 s 状态锚点 |
| 实拍配对 | ext1 607 帧有效、9 帧缺失；ext2 606 帧有效、10 帧缺失 |
| 最大实拍—仿真时间差 | ext1 35.0 ms；ext2 39.5 ms，保留主机时间代理与曝光同步未知项 |
| 最大展示时间—仿真 tick 差 | 约 0.167 ms |
| 关键画面 | 16 张 PNG，来自同一展示时间轴 |
| 新物理步 / 模型调用 | 0 / 0 |
| 验证 | 116 个 Astra 相关测试通过；Chrome 实测解码、逐帧、机位切换、慢放/暂停、放大、跳转及缺帧显示通过 |

实拍来源是原 SBS MP4 的左眼。实拍与仿真均在原 1280×720 下取图/渲染，再等比例缩为 640×360 两面板，附带时间标签。仿真沿用 M3 均匀物体配色、机器人材质和局部支撑，没有写实纹理或真实背景；画面外观差异不能单独当成几何误差。

真实数据分别覆盖至 20.201 / 20.206 s，尾段显示空白；ext2 首次实拍晚于时间零点 5 ms，因此初始展示帧也留空。没有复制末帧冒充真实画面。网页实际播放使用本地 MP4 Blob，以兼容 Python 简单 HTTP 服务的逐帧定位；没有外部上传。

## 如何判断这次结果？

- 罐底原点最高升高 **28.576 mm**，但质心最高仅升高 **5.610 mm**，网格底部最高间隙仅 **1.522 mm**。
- 没有同时满足底部离台、无支撑约束、双侧正法向力、持续时间及相对 TCP 稳定性条件的抬起/夹持候选。
- 从约 **8.3345 s** 起持续侧倾超过 60°，最终罐轴相对支撑法线约 **90°**；末尾保持接触台面且速度很低。
- 末态罐包围盒到碗轴的径向下界约 **319.083 mm**，大于碗最大外半径 **99 mm**，可以在当前几何假设下证明位于碗外。全程没有罐—碗接触约束。

这些证据给出 `simulated_task_outcome=can_tipped_and_not_in_bowl`。原点升高与位移不等于抓住；闭合/张开命令和真实夹持/释放也分别记录。规则是看到固定基线后的描述性检查，不是预注册成功率基准，没有用于调优物理参数。

最大模拟—实测关节偏差约 **0.10626 rad / 6.09°**。几何位置、控制响应、模型或接触参数都可能影响结果，现有单次运行不能独立确认因果。真实视频事件保持 `unannotated`，没有真实物体的整段 3D 轨迹或编造的轨迹误差。

## 文件与 Git 策略

- [events.json](events.json)：模拟事件、抬起/侧倾/碗外判据、原始数值和未知项。
- [timeline.json](timeline.json)：每个编码帧的任务时刻、M5 状态索引、每机位真实帧及配对差。
- [config.json](config.json)：展示与描述性检查条件。
- [render.json](render.json)：视频/关键帧索引、实际解码验证结果、零物理步声明。
- [run.json](run.json)：实现哈希、MuJoCo/OpenCV/FFmpeg 环境与零模型调用记录。
- `evidence_traces.json`：曲线数组，可由 M5 重算，忽略。
- `videos/ext1_real_sim.mp4`、`videos/ext2_real_sim.mp4`：可直接下载的合成视频，忽略。
- `stills/*.png` 与 `index.html`：关键帧与完整页面，忽略。

合同、配置、结果、逐帧映射、README 和 Git 规则拟跟踪；曲线、视频、图片与页面本地完整保留但不跟踪。顶层 `SHA256SUMS` 覆盖跟踪文件，manifest 另列全部缓存哈希。原 M5 与上游输出未修改。

## 运行与恢复

使用既有 CP2 渲染环境（本机 `/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python`），系统需 `ffmpeg` 和 `ffprobe`：

```bash
# 先恢复上游，再只读同一次 M5 状态重建 M6。
MUJOCO_GL=egl python -m ar2s.astra63.replay_review \
  --restore-cache samples/droid_one_rpl/cp2_m6_replay_review/replay_review.json

# 新配置/环境应写到新目录，不覆盖已有交付。
MUJOCO_GL=egl python -m ar2s.astra63.replay_review \
  --output outputs/astra63_droid_checkpoint2/cp2_m6_reproduce

python -m http.server 8770 --bind 127.0.0.1 \
  --directory samples/droid_one_rpl/cp2_m6_replay_review
```

恢复只在重新生成的哈希一致后补齐缺失文件；不同代码、渲染/编码环境造成差异时停止，不覆盖旧结果。不会为恢复 M6 而再跑 M5 物理。`load_review` 校验源身份、全部资产、视频参数以及从源时间戳重新计算的逐帧映射。

浏览器回归脚本为 `tests/check_cp2_review_browser.cjs`，需 Playwright 和 Chrome，可用 `CP2_REVIEW_URL`、`CP2_PLAYWRIGHT_MODULE`、`CP2_CHROME_PATH` 指定本机环境。完整模块说明见 [replay_review.md](../../../ar2s/astra63/replay_review.md)。
