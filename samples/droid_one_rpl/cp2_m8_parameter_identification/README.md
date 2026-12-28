# CP2-M8 sample：垫片摩擦的有边界辨识

已完成五组完整回放，结果为 **`range_only`：多个参数近似等价，尚未辨识出真实摩擦。所有候选均未复现抓起并放入碗中。** 原 CP2-M5 及 M6/M7 显示结果保留。

- [real / 原基线 / 候选对比](index.html)：双机位、逐帧、缩放和事件跳转；候选是拟合损失最低的 0.75 倍。
- [真实测量点](observations.html)：两机位共 32 张原分辨率图，查看罐顶/底中心、碗口参考及像素不确定性。
- [辨识报告](identification_report.json)、[全部搜索历史](search_history.json)、[冻结配置](config.json)、[交付合同](identification.json)。

## 输入 → 处理 → 输出

```text
原视频 + M1真实采集时间
  → Astra提出双机位16时刻的测量点与不确定性
  → 冻结7个拟合时刻、9个保留时刻
原M5模型/初态/命令 + 接触记录
  → 接触点滑动、有效摩擦、预接触几何/关节检查
  → 四垫片共用5个摩擦倍率，各自完整回放20.475秒
  → 拟合损失选参数，保留时刻验证
  → 全部候选 + 辨识结论 + real/原基线/候选对照
```

M7 只提供真实图像裁剪参考和网页显示资产，背景颜色不参与损失。Astra 看真实原图与局部裁剪，八次调用完成观测；不让模型根据仿真结果直接猜“正确摩擦”。观测仍是模型提议，不是独立真值。

## 实际结果

| 垫片倍率 | 拟合损失 | 保留损失 | 最长双侧受力 | 最大底部离桌间隙 | 仿真结果 |
| --- | ---: | ---: | ---: | ---: | --- |
| 1（原基线） | 24.955 | 31.014 | 0.270 s | 1.52 mm | 侧倒、未入碗 |
| 0.5 | 22.341 | 26.726 | 0.290 s | 0.75 mm | 未入碗 |
| 0.75 | 21.654 | 26.075 | 0.360 s | 2.10 mm | 未入碗 |
| 1.5 | 24.419 | 29.130 | 0.245 s | 6.60 mm | 侧倒、未入碗 |
| 2 | 21.705 | 27.456 | 0.385 s | 9.47 mm | 未入碗 |

损失是罐顶/底中心像素误差按 sigma 归一化的 Huber 值，不是成功率。仅用拟合集选取 **0.75 倍**，拟合损失下降 **13.23%**，保留损失下降 **15.92%**。但按预先固定的 5% 拟合损失容差，**{0.5, 0.75, 2}** 都近似等价。这是离散网格候选集合，不能推断中间所有数值有效，也不是置信区间。

0.75 倍没有复现真实搬运；它主要减少侧倒，让部分图像投影更接近真实。其实际 pad1/pad2 系数为 0.525/0.45，只用于独立候选，未写回原配置。不能据此认定“原来只是摩擦太小”。

## 为什么调垫片，怎样保证可比？

垫片优先级高于罐子，接触实际用 pad1=0.7、pad2=0.6。单改罐子的摩擦不会改变这些接触。每次只改四个 pad geom 的滑动摩擦，逐接触检查生效值；保留原优先级、`condim=3`、求解器和步长，未新增接触对。

原质量/惯量（罐子 50 g，未实测）、几何、控制、动作时钟和初态全部冻结。垫片材料变化理论上影响它与其他物体的接触；本轮五组审计均无垫片—非罐角色接触。每组从原初态跑完整 20.475 秒，不使用旧基线的中途状态，也不在运行中写回估计的物体位姿。倍率 1 的状态与接触 NPZ 和原 M5 逐字节相同。

## 滑动是否是主因？

原基线中，正力接触行约 94.50% 有至少 1 cm/s 的切向滑动，但只有约 24.75% 达到声明的摩擦利用率门槛。最长双侧受力 0.270 秒，双侧受力且有滑动 0.235 秒。这是仿真内力/速度统计，不能当作实测力或证明曾稳定抓住。

原仿真约 8.08 秒失去夹爪接触；稀疏真实图像标注约在 8.6 秒仍贴桌、9 秒左右可见离桌。接触位置、相对姿态、实际闭合响应与硬件等效性仍需核查。预接触投影和关节门槛通过，也不足以验证这些抓取局部因素。

原 H5 力矩完成有限值/形状审核，但尚无可靠指尖力映射，未用于拟合。同一条演示中的保留时刻仅作内部验证；真实质量、摩擦与可迁移性仍未知。

## 文件与界面约定

| 文件 | 用途 | 保存方式 |
| --- | --- | --- |
| `identification.json`、`identification_report.json`、`search_history.json` | 全资产哈希、结论和全部候选摘要 | 跟踪 |
| `config.json`、`pre_search.json`、`features.json`、`torque_audit.json` | 冻结配置、观测身份、投影特征及限制 | 跟踪 |
| `real_motion.json`、`real_observations/` 中的 JSON | 真实测量、采集帧映射、原始请求/回答和图片哈希 | 跟踪 |
| `candidates/*/override.json`、`score.json`、`events.json`、`execution.json`、`numerical.json` | 实际参数、误差、物理事件和数值结果 | 跟踪 |
| `baseline_contact_diagnosis.json` | 原基线接触行、有效摩擦与滑动诊断 | 跟踪 |
| `candidates/*/cache/`、重复接触/曲线/机器人/命令详情 | 完整状态、详细接触及可重新计算的逐帧数据 | 本地缓存，忽略 |
| 原图/叠加图、视频、HTML、重复时间轴 | 可恢复的审阅材料 | 本地缓存，忽略 |

网页左/中面板来自 M7 精细 mask 的同帧实拍/原基线视频，右面板按候选独立状态重新渲染；每帧核对物体和 TCP 状态，显示过程不执行物理。每机位 616 帧、1920×424、30 FPS。缺失实拍仍明确标记，不补造尾部。

页面事件按钮与底部旧诊断属于**原基线**，候选结果以 M8 表格和 `candidates/*/events.json` 为准。候选事件沿用 M6 诊断规则与字段命名，其中 `M5 state log` 指复用的状态日志格式，不代表读取了原基线的物体运动。背景仍有 M7 已记录的补全失真，不以背景相似度评判摩擦。

## 重建和恢复

```bash
# 本机环境：/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python
# 保留已有观测，运行新的独立实验目录（五次物理回放，零模型调用）
MUJOCO_GL=egl python -m ar2s.astra63.parameter_identification \
  --observations samples/droid_one_rpl/cp2_m8_parameter_identification/real_observations/observations.json \
  --output outputs/astra63_droid_checkpoint2/my_m8_run

# 复制已完成实验并渲染对比，不再次执行物理
MUJOCO_GL=egl python -m ar2s.astra63.parameter_identification \
  --publish-from outputs/astra63_droid_checkpoint2/my_m8_run/identification.json \
  --output outputs/astra63_droid_checkpoint2/my_m8_review

# 恢复本sample缺失缓存：重复五次冻结回放并重渲染，不调用模型
MUJOCO_GL=egl python -m ar2s.astra63.parameter_identification \
  --restore-cache samples/droid_one_rpl/cp2_m8_parameter_identification/identification.json

python -m http.server 8774 --bind 127.0.0.1 \
  --directory samples/droid_one_rpl/cp2_m8_parameter_identification
```

CP1 场景随 Git 提供。先恢复 CP2 上游缓存，包括 M7 背景。恢复会先比较全部构建资产哈希，再补缺失项，拒绝覆盖已修改文件。`--validate <identification.json>` 校验交付与源引用。`SHA256SUMS` 覆盖拟跟踪文件，manifest 另包含忽略缓存。

正式实验五次；开发期间另有一次完成物理但后处理失败的基线回放，见 [开发记录](development/record.json)，没有额外参数候选。恢复验证的重复执行单独计数，见 [验证记录](verification.json)。完整方法见 [实现说明](../../../ar2s/astra63/parameter_identification/README.md)。

## 已完成验证

142项测试通过；Chrome检查双机位三方视频、逐帧/事件/播放/缩放及32张原图测量材料，页面错误与资源失败均为0。最终243项交付资产及上游引用校验通过，原M5的51个源码哈希和M7粗/细版源码哈希保持不变。

实际移走一张观测JPEG，重复五组冻结物理回放，188项核心实验资产全部重建哈希一致，补回1份文件。该验证发生在最后一次仅显示文案的调整之前；调整后的页面由正式代码重新生成，哈希与浏览器验证版本一致，原实验源码快照及变更记录保留。**没有另做包含全部视频重渲染的完整sample恢复试验**。物理合计执行11次：5次正式网格、1次后处理失败的开发基线、5次恢复验证；仅探索4个新参数配置。

## 给CP2-M9的工作摩擦

[working_friction.json](working_friction.json)记录0.75倍暂定工作配置（pad1约0.525、pad2约0.45），绑定原报告、实际override与状态/接触文件哈希。原1倍是历史基线，0.5/2倍保留作未平移状态的敏感性对照。原评分、搜索历史与`range_only`状态不变；这个选择不是实测摩擦。

下游已重设计为 **CP2-M9 `grasp_alignment`**：[统一抓取对齐闭环规划](../../../notes/2026-12-15-astra63-droid-checkpoint2/checkpoint2-m9-grasp-alignment-plan.md)。实验准备、每候选诊断/评分、候选策略、场景执行器、搜索调度、保留验证与交付六个模块共用合同。Astra loop最多10个配置含零偏移，数值sweep默认40候选加基线；两者只更换提议方式，共用执行和评估。

现有0.75倍回放用于M9零偏移基线；平移罐/碗/有限支撑后，固定机器人记录命令与工作摩擦，从新初态完整动态回放。按拟合集锁定候选，再做一次保留验证，不将验证结果反馈到原搜索。

`next_module_design`与`planned_alignment`仅描述未来M9接口，当前未实现/运行。交接更新未新增模型调用或物理回放，未改M2/M3默认参数或M8冻结资产；`working_friction.json`独立于原实验manifest，由`SHA256SUMS`覆盖。后续几何/控制变化后再复查摩擦，不能复用旧位置状态冒充新动态结果。

M9的Astra loop默认利用全部尝试历史：程序汇总真实拟合分数、接触/姿态/闭合变化及失败原因，模型提出下一项假设与偏移，并在下一轮对照实际结果。可回到较好的历史父候选、缩小步长或换方向；这属于运行时试验决策，不需要训练Astra，当前尚未实现或验证收益。
