# CP1-M2：场景理解与目标定义

对应检查点 1 规划中的步骤 2+3。输入是 CP1-M1 的带标签观测包；输出是 **Astra 对场景的解释**和**程序整理的初始场景规格候选**。本模块不生成深度、网格、Blender 场景或 MuJoCo 物理对象。

固定样例输出已整理到 [samples/droid_one_rpl/cp1_m2_scene_spec](../../samples/droid_one_rpl/cp1_m2_scene_spec/README.md)，包含可读摘要、SceneSpec 和实际调用证据；所有输入文件引用均为样例内部的相对路径，原运行目录保留。这份候选实际用 16,000 输出预算生成，之后代码默认值提高到 128,000，没有改写历史记录。

## 怎么运行？

从仓库根目录：

```bash
python -m ar2s.astra63.scene_spec \
  --observations samples/droid_one_rpl/cp1_m1_observations \
  --output outputs/astra63_droid_checkpoint1/astra/cp1_m2_new_run
```

需要 `requests`、`Pillow`、`numpy`、`pydantic>=2`，不需要 ZED、OpenAI SDK、Blender、cv2 或 h5py。当前机器可将 `python` 替换为 `/Data/agentic_real2sim_xichen6/envs/droid-prep/bin/python`。原项目安装配置未改动。

`--observations` 可以是精简包目录/`manifest.json`，也可以是完整 M1 包目录/`observations.json`（后一种还需要同目录的 `model_inputs.json`）。两种输入都会读取并核对所引用的 prepared_episode 源文件；本入口不把只有图片、没有来源和时间信息的目录当成观测包。

本例默认发送 M1 已选好的 **8 组、16 张左眼预览**，包括动作开始、中间、结束；不发送原生视频、不发送右眼、不自动增加全分辨率图片。完整双目图片留给 M3 测量。M1 挑选的图片并不等于 M2 最终选定的初始时刻。

模型设置只影响此入口：

| 参数 | 默认值与含义 |
| --- | --- |
| `--base-url` / `ASTRA_BASE_URL` | `http://127.0.0.1:4142/v1`，本地代理的 Responses API |
| `--model` / `ASTRA_MODEL` | `gpt-6.3-astra`；要求返回的 model 字段完全一致 |
| `ASTRA_API_KEY` | 可选，专属鉴权变量；不写入日志 |
| `--timeout` | 180 秒读取超时；连接超时 10 秒，不是端到端耗时保证 |
| `--max-output-tokens` | 128000，按用户要求设置的输出预算；可显式调低，不要求模型写满 |
| 请求次数 | 首版 1 次，无自动重试、模型替换或 episode 替换 |

`max_output_tokens` 与 `reasoning.effort` 的 medium/high/xhigh 等档位不是同一项配置。本入口当前不发送 `reasoning.effort`，不应推定代理实际采用了哪个推理档位。某些模型会把推理 token 计入输出预算，因此两项可能间接关联；但本次代理报告的 `reasoning_tokens=0` 不能单独证明模型内部没有推理，也不能据此推断档位。本次实测一轮输出正好 10,000 时截断，第三轮显式使用 `--max-output-tokens 16000 --timeout 240`，实际输出 7,928 token 后正常完成。随后按用户要求将默认输出预算提高到 128,000；先前运行记录保持原值，没有重新解释成用 128,000 预算生成的结果。

输出预算用于限制单次生成的最大长度和潜在耗时/开销；它不是输入上下文容量，也不保证回答更准确。提高预算不要求模型用完，读取超时仍是另一项独立参数。代理模型目录为 `gpt-6-astra` 和 `gpt-6.2-astra` 标注 128,000 的输出上限，但未列出 `gpt-6.3-astra`；因此目录信息不能单独证明 6.3 的硬上限。短调用可验证接口是否接受该参数，不等于已经验证能持续生成 128,000 token。

输出目录必须不存在，且不能位于观测包或 prepared_episode 内。输入只读；模型调用失败后保留已有审计记录，重跑必须另选目录。

## 内部怎么处理？

```mermaid
flowchart TD
  M1[M1 精简或完整观测包] --> V[核对源文件和图片哈希\n机位、时间差、预览内参/坐标变换]
  V --> P[构造固定提示和 JSON Schema\n逐张发送相机/帧号/实际时间标签与图片]
  P --> A[Astra：识别对象与动作\n选择初始组、形状参考、范围和待确认项]
  A --> U[scene_understanding.json\n保留模型原始结构化回答]
  U --> C[程序检查字段、对象/帧引用\n初始证据时刻、支撑环、机器人范围]
  C --> S[scene_spec.json\n拼入 M1 的实际时间、相机和坐标约定]
  S --> R[summary.md + validation.json\n独立视觉复核待完成]
  R --> M3[后续 CP1-M3 米制测量]
```

Astra 负责判断“是什么、做了什么、哪些物体需要重建、初始状态是否能看清”。程序负责不能靠猜的值：episode 身份、源文件哈希、时间、机位标定和帧索引。输入 metadata 中的任务名只作为线索；成功标注没有作为成功动作的证明塞进提示。没有人工指定物体清单或初始帧覆盖选项；运行记录会写 `manual_object_or_frame_overrides: []`。

模型回答通过 Pydantic 严格校验，禁止多余字段。未知对象/图片引用、重复对象 ID、自支撑或支撑关系成环、让机器人走 `reconstruct` 路径均被拒绝。校验能发现引用错误，不能证明同一物体是否被错误地识别成两个不同 ID，也不能证明模型对图片描述正确。

## 初始状态与后续形状参考怎样分开？

模型选择一组 `pair_id`，优先使用最早一组。程序从这组的参考机位读取共同 `t_init_estimated_capture_ms`，再记录每个机位实际帧与 `offset_from_t_init_ms`，不让模型生成时间戳。不同机位的画面仍可能有时间差；没有把最近时间配对当成同步曝光。

每对象的 `initial_state_evidence`，以及全部 `initial_relations.evidence`，必须来自所选初始组。`shape_reference_observation_ids` 和身份/动作证据可以来自后续帧。例如后续画面可以展示罐子的完整轮廓，但不能用“后来在碗里”来规定“初始也在碗里”。这项检查限制证据引用；文字是否仍混淆时刻，需要独立看图复核。

模型选了后续时刻、判定初始画面不充分，或者请求额外观测，都保留在输出中并列为待处理项。首版不会偷偷改回 frame 0，也不会自动补图重试。补图可显式重跑 M1 的 `--frames` / `--preview-width`，再用新目录重跑 M2；原记录保留以便比较。

## 对象和坐标契约

`scene_understanding.json` 的版本化模型契约见 [scene_contract.py](scene_contract.py)：

| 字段 | 内容与下游用途 |
| --- | --- |
| `task_interpretation`、`action_evidence` | 模型对动作的理解及其证据，不能替代真实成功率 |
| `target` | 候选初始组、适用性判断、原因和运动/时间不确定性 |
| `objects` | 稳定 ID、类别、角色、范围、身份/初始证据、形状参考、遮挡、建模建议、测量需求 |
| `initial_relations` | 支撑、容纳、抓持、接触、相邻关系；带初始证据及 visible/inferred/uncertain 标记 |
| `additional_observations` | 请求的对象、机位、内容和理由；记录请求不等于已经取图 |
| `unresolved_questions` | 不能从现有观测可靠确定的问题 |

对象 `scope` 有四种：`reconstruct` 重建任务物体，`support_geometry` 测量并构建支撑面，`exclude` 排除上下文，`provided_robot_asset` 要求后续提供已有机器人模型。最后一种仍是未满足的外部依赖，M2 不会自行生成机械臂几何。

`scene_spec.json`（`ar2s.astra63.scene_spec.v1`）增加 episode、来源、`target.initial_frames`、完整相机记录、坐标约定和验证状态。输出 JSON 内的文件路径均相对**本次输出目录**；`inputs.json` 保留每张已发图片的 SHA-256、像素变换、源视频和源文件身份。搬移输出后需保留相对目录结构或更新引用。

坐标保留源标定 world，不重设原点。长度单位为米；`T_left_camera_from_world` 是世界到 OpenCV 左相机的变换，OpenCV 轴为 x 右、y 下、z 前。预览使用自己的 `K_preview`，不是直接拿原图 K。Blender 坐标转换留到 M4。对象尺寸、位姿、支撑平面尚未测量，不输出假定的数值。建模建议也只是待验证的形状假设。

## 输出文件与失败记录

```text
cp1_m2_new_run/
├── inputs.json                实际发送观测的来源、哈希、时间、标定
├── request.json               精确提示、schema、模型设置；图片 data URL 换成哈希/字节数
├── response.json              返回模型名、状态、文本、用量、耗时；不含密钥/推理密文
├── scene_understanding.json   模型原始 JSON；引用校验失败时也保留
├── scene_spec.json            只有模型 JSON 和引用检查通过后才生成
├── validation.json            程序检查、独立语义复核、几何和 CP1 状态
├── summary.md                 对象、范围、初始证据、形状参考、测量需求和未决问题
├── run.json                   运行预算、代码哈希、依赖版本、完成/失败状态
└── SHA256SUMS                 本次已生成文件的校验值
```

输入检查不通过时不会创建输出目录或调用模型。HTTP 错误、超时、返回模型不符、响应截断、拒答、非 JSON 或引用校验失败时，CLI 返回非零；能保存的请求/响应证据继续保留，不生成合格的 SceneSpec。`response.success` 仅表示接口返回匹配模型的完整 JSON；`run.success` 表示模块及引用校验完成。两者均不代表场景语义已独立验收。

即使运行成功，`status` 仍为 `candidate_pending_independent_review`，`independent_semantic_review=pending`、`metric_geometry=not_run`、`checkpoint1=not_reached`。接下来先核对对象、初始状态和需补充的观测，再给 M3 提供测量目标；这不是检查点 1 已完成的信号。

## 验证

```bash
python -m unittest discover -s tests -p 'test_astra_*.py' -v
```

M2 测试包含时间/标定传递、初始与后续证据隔离、错误引用/支撑环/机器人范围、损坏输入、源文件只读与不覆盖、失败证据保留、待确认状态，以及 API 错误/模型不符/截断/拒答/超时均无自动替换。M1 的既有测试同时运行。
