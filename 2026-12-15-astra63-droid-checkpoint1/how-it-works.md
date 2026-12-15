# Astra 路径：当前已经实现的部分

本文件记录已有代码和实际产物。到检查点 1 的 A/B 方案、8 个步骤、6 个模块以及兼容约束已集中移到[checkpoint1-implementation-plan.md](checkpoint1-implementation-plan.md)，后续实现讨论更新该文件。

## 检查点 1 范围内当前有哪些入口？

| 部分 | 实际状态 | 代码/说明 |
| --- | --- | --- |
| 本机 Astra 接口验证 | 文本、多图、JSON Schema、工具调用与返回结果均已实测；视频和 Blender 执行仍待验证 | [独立脚本](../../scripts/astra_local_smoke.py) · [验证记录](investigation/astra-local-api.md) |
| M1 观测准备 | 已生成完整眼图、时间/标定索引和供 M2 使用的预览；6 项测试与真实输入验证通过 | [M1 代码](../../ar2s/astra63/observations.py) · [使用说明](../../ar2s/astra63/README.md) · [运行记录](investigation/m1-observations.md) |
| M2～M6 | 尚未实现；没有场景规格、深度或重建场景结果 | [实现规划](checkpoint1-implementation-plan.md#modules) |

## M1 读什么、输出什么？

从原始来源文件生成 prepared_episode 的流程、设计和执行分工见[数据准备说明](source-to-cp1-m1-input.md)。其中视频导出沿用 AR2S 原逻辑，时间 CSV、外参兼容与打包由我们补充。

输入是 [samples/droid_one_rpl/prepared_episode](../../samples/droid_one_rpl/prepared_episode/README.md)：两机位双目 MP4、内外参、基线、时间 CSV、H5 轨迹及来源/校验信息。

M1 校验文件和时间对应，拆分并保存两机位的全部左右眼图片；按估计采集时间选参考画面，并为另一机位寻找最近时间的匹配。它记录实际时间差，不把同帧号当作同步曝光。没有调用模型，也没有识别物体或生成深度。

本次得到 1,136 张完整眼图、8 组/16 张预览。每张图可查明源机位、左右眼、帧号、H5 行、时间戳、标定和哈希；预览另带缩放与逆变换。这就是“可追溯观测包”。

当前目录：

```text
samples/droid_one_rpl/
├── source_data/            本例选用的七个原始来源文件，Git 跟踪
├── prepared_episode/                  固定输入，Git 跟踪
└── cp1_m1_observations/
    ├── manifest.json       可移植的精简观测索引
    ├── previews/          Git 跟踪的 16 张预览
    ├── contact_sheet.jpg  Git 跟踪的拼图
    └── full/              仅本地：完整眼图、observations.json、model_inputs.json
```

[观测输出说明](../../samples/droid_one_rpl/cp1_m1_observations/README.md)给出文件接口和重新生成命令。M1 默认输入为 `samples/droid_one_rpl/prepared_episode`，拒绝覆盖既有输出。原输出路径通过软链接仍可访问；完整包被 Git 忽略。

## 当前还没确认什么？

M1 的矩阵检查不代表标定投影准确，预览生成不代表物体清单或初始时刻已确定。对象、遮挡与初始状态仍需核查。接下来按[实现规划中的 M2（步骤 2+3）](checkpoint1-implementation-plan.md#modules)读取观测并形成场景规格。
