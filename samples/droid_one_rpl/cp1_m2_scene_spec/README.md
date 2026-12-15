# CP1-M2 样例输出：场景理解与初始重建规格

这是固定 episode `RPL+32cba90c+2023-11-30-20h-49m-27s` 的第三轮 Astra 场景理解结果，来自 `cp1_m2_run03`。此目录作为可由 Git 跟踪的完整轻量参考，包含模型回答、场景规格及调用证据；不重复复制 M1 的图片或原始数据。

**先看 [summary.md](summary.md)**，程序消费 [scene_spec.json](scene_spec.json)。目前是 `candidate_pending_independent_review`：schema 和引用检查通过，独立看图复核待完成，尺寸/位姿未测量，检查点 1 尚未到达。

## 本例输出了什么？

模型列出 8 个对象/上下文条目，实际需要几何的为：

- `beverage_can`：饮料罐，任务物体。
- `receiving_bowl`：半透明接收碗，任务物体。
- `countertop`：局部台面，支撑几何。

绿色杯子、海绵、机械臂、水槽及厨房背景列为排除范围。对象身份和范围仍是模型判断。机器人如需加入，须提供已有模型资产；本模块不重建机器人。

初始组是 `pair_000`，对应两个机位第 0 帧。共同参考时间为 `1701398967154 ms`，ext1/ext2 相对偏移为 0/+5 ms；未验证严格曝光同步。后续帧可用于辨认形状，初始关系证据限定在初始组。

## 文件怎么分工？

| 文件 | 内容 |
| --- | --- |
| [scene_understanding.json](scene_understanding.json) | Astra 原始结构化回答：对象、动作、证据、关系、形状参考、测量需求和补图请求 |
| [scene_spec.json](scene_spec.json) | 程序整理的场景规格，加入真实初始时间、相机标定、坐标约定、范围和验证状态 |
| [summary.md](summary.md) | 可读摘要，保留对象细节、初始证据、建模建议和未决问题 |
| [inputs.json](inputs.json) | 实际发送的 16 张预览及来源、时间、像素映射、标定和哈希 |
| [request.json](request.json) | 实际提示、JSON Schema、模型和预算；图片 data URL 替换为字节数/哈希 |
| [response.json](response.json) | 实际模型返回、文本、用量、耗时和完成状态 |
| [run.json](run.json) | 历史运行的预算、代码哈希与依赖版本 |
| [validation.json](validation.json) | 程序检查、独立语义复核、几何和 CP1 状态 |
| [reference_provenance.json](reference_provenance.json) | 原运行来源、原始文件哈希和此次路径整理说明 |
| [SHA256SUMS](SHA256SUMS) | 此目录文件的当前校验值，不包括校验表本身 |

`inputs.json` 和 `scene_spec.json` 中的文件路径均相对此目录：观测引用 `../cp1_m1_observations/`，数据引用 `../prepared_episode/`。只需保留 `samples/droid_one_rpl/` 的相对结构，即可访问这些文件；不依赖本机 `/Data/` 或 `outputs/`。引用的 M1 预览和 prepared 数据已随样例保存，M1 的 `full/` 仍为未跟踪的本地完整包。

原运行目录保留原样。这里只修改了两份 JSON 中的文件路径；模型回答、调用记录、验证状态和历史运行配置没有改写。`reference_provenance.json` 的 `source_run` 是历史来源标签，不是读取样例所必需的依赖。

## 使用的是哪个模型和预算？

实际请求/返回模型为 `gpt-6.3-astra`，API 报告 HTTP 200、completed；耗时 101.023 秒，输入 9,621、输出 7,928、总计 17,549 token。本轮的输出预算为 **16,000**、读取超时 240 秒，没有显式指定 reasoning effort。

随后按用户要求，代码默认输出预算已改为 **128,000**，并用另一次短请求验证接口接受该参数。该变更没有重跑或改写这里的场景候选，`run.json` 和代码哈希保留真实历史值。

## 怎样复查和重新生成？

在此目录执行 `sha256sum -c SHA256SUMS` 可核对本目录字节。图片和源文件的校验值见 `inputs.json`；程序引用检查与语义正确性是不同的检查。

从仓库根目录运行以下命令，以本轮的预算重新调用模型，并写入新的运行目录：

```bash
python -m ar2s.astra63.scene_spec \
  --observations samples/droid_one_rpl/cp1_m1_observations \
  --output outputs/astra63_droid_checkpoint1/astra/cp1_m2_new_run \
  --timeout 240 --max-output-tokens 16000
```

省略 `--max-output-tokens` 则使用当前默认 128,000。重新调用模型的内容可能不同，不保证复现完全相同的 JSON。不要覆盖这个固定参考；新结果通过审阅后再显式替换，并记录来源。

完整实现说明见 [CP1-M2 使用说明](../../../ar2s/astra63/scene_spec.md)。
