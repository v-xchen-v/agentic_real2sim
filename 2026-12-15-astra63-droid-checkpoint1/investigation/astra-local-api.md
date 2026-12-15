# 本地 Astra 调用验证

2026-12-15 实测：通过本机 `http://127.0.0.1:4142/v1/responses`，请求和返回的模型名均为 `gpt-6.3-astra`，文本、多图、结构化输出与工具调用往返通过。模型身份依据接口返回字段，未独立验证服务端权重。

这里的 local 指本机运行的 Copilot 代理入口，不代表 Astra 权重部署在本机 GPU 上。代理已经运行并管理上游登录，本次未修改它、Codex 配置、原 AR2S provider/default 或全局凭据。

## 调用入口

新增独立脚本：[scripts/astra_local_smoke.py](../../../scripts/astra_local_smoke.py)。仅依赖 `requests`，不导入原 pipeline、LangChain、Blender 或 ZED。使用 Responses API 的非流式 JSON 请求，不使用 Chat Completions。

从仓库根目录运行：

```bash
# 文本、结构化输出、工具调用与返回结果验证。
python -m scripts.astra_local_smoke

# 额外验证图片；--image 可以重复，每幅图附文件名标签。
python -m scripts.astra_local_smoke \
  --image outputs/astra63_droid_checkpoint1/connectivity/20261215T062709Z-inputs/24013089-frame000000-left.png \
  --image outputs/astra63_droid_checkpoint1/connectivity/20261215T062709Z-inputs/25047636-frame000000-left.png
```

默认连接 `http://127.0.0.1:4142/v1`，默认模型 `gpt-6.3-astra`。通过 `--base-url` / `ASTRA_BASE_URL` 和 `--model` / `ASTRA_MODEL` 可显式设置；不改用其他模型重试。当前本地入口无需客户端 API key。如未来启用鉴权，只从 `ASTRA_API_KEY` 读取，不在参数、日志或文档里保存密钥。

当前 GET `/v1/models` 返回 200，但列表没有 `gpt-6.3-astra`；直接 POST `/v1/responses` 仍成功。此处用实际请求判断可调用性，不以目录缺失直接拒绝，也不静默改成目录中的 `gpt-6.2-astra`。

每次默认写入新的 `outputs/astra63_droid_checkpoint1/connectivity/<UTC时间>/`。也可用 `--output` 指定一个尚不存在的目录。请求记录保留提示、schema 和工具往返内容，图片 data URL 替换为字节数与 SHA-256；响应记录保留文本、返回模型、完成状态、用量和耗时，不记录请求鉴权头、推理密文或不需要的传输 ID。

## 实际通过了什么？

首次独立文本探针约 1.88 秒，HTTP 200，返回 `ASTRA_CONNECTION_OK`。随后完整脚本验证如下：

| 检查 | 请求与判定 | 结果 | 本次耗时 |
| --- | --- | --- | --- |
| 文本 | 要求精确返回固定字符串，并检查实际内容 | HTTP 200 / completed，内容匹配 | 2.004 s |
| JSON Schema | `text.format` 使用 strict JSON schema，要求 connection=ok、value=17；客户端解析并比较 | 结构与值匹配 | 1.853 s |
| 多图 | 同一请求含一张合成图与 sample 两机位初始左眼图，使用 `input_image` + PNG data URL | 非空回答，准确读出仅出现在合成图里的随机标记 | 7.915 s |
| 工具调用 | 显式选择 `get_probe_value`，校验函数名和空参数 | 返回一条有效 function_call | 1.508 s |
| 工具结果回传 | 本地生成随机值，按 call_id 送回 `function_call_output`，让模型返回该值 | 返回值与本地结果精确一致 | 1.632 s |

五个请求合计约 14.912 秒，接口报告合计 3,118 tokens；这只是此次连通性测试，不是完整重建开销、费用或性能基准。请求均设置 `max_output_tokens=1024`，没有指定 reasoning effort；没有更改 Codex 自己的 reasoning 设置。

工具往返显式重放函数调用与结果，不依赖代理保存 `previous_response_id`。本次工具仅返回随机测试值，不执行模型生成代码，不调用 Blender，也不修改任何场景。

图片从 sample 视频重新解码 frame 0 并裁出左侧 1280×720，保留原分辨率。合成图上的随机文字未写进模型提示，客户端用它验证图片内容确实可读取；这不等于验证所有真实场景描述都正确。

模型对 sample 初始图提到了厨房台面、红色饮料罐、绿色杯子、半透明碗、咖啡机和机械夹爪。它们是本次模型输出，尚未经独立人工/几何检查，不直接升级成固定任务对象清单；后续仍须按步骤 2～3 确认对象范围、遮挡和 `t_init`。

## 证据与限制

- [可保留的验证摘要](astra-local-api-validation.json)：五次调用的模型名、状态、用量、文本与耗时。
- 本机完整请求/结果：[本次运行目录](../../../outputs/astra63_droid_checkpoint1/connectivity/20261215T062709Z)。
- 本机验证图片：[输入目录](../../../outputs/astra63_droid_checkpoint1/connectivity/20261215T062709Z-inputs)。

可以开始做多图场景理解，并用结构化结果驱动后续本地工具。尚未验证原生 MP4/视频输入、流式返回、大批图片限制、长上下文、多轮复杂建模或 Blender 工具执行。严格 schema 在本例可用，不代表已穷尽服务端对所有 JSON Schema 关键字的支持。

这是独立实验路径的接口验证，尚未把 Astra 接到原流水线的所有 agent，也未完成 B 场景重建。原方法代码和默认配置未改变。
