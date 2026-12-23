# R7 · 固定模型调用留下的证据够用吗？

2026-12-23 · [计划 R7](../decisions.md#r7) · [调用清单](../fixed-llm-calls.md#inventory) · `5458e08` 加工作区 R6 改动 · **离线通过，待人工复核**

**能用旧回复复核判断，重新发请求要另记实验条件。** 44 份 Git 样例回复均为 HTTP 200、`completed`，都符合各自请求中的 JSON Schema。其中一份精细标注未通过几何校验。用同一批图显式修正后才写入最终标注。本轮零新请求，未改业务代码或历史样例。

## Before / After

| 问题 | Before · 已知 | After · 本次实测 |
| --- | --- | --- |
| 场景和尺寸可以直接信模型吗？ | 有原始结果和两项离线检查 | 从原回复核对初态。把罐的证据换为真实存在的 `ext1_000040`，程序拒绝错时刻引用。8 组估尺重算出罐高 104 mm、碗外径 198 mm。碗高 0 组保留，结果为 `unknown` 和 `null` |
| 为什么建模里有碗高？ | M4 方案写了 98 mm | [方案校验](../../../ar2s/astra63/scene_geometry.py#L69-L80)只接受明确标注的建模假设。[新增复用测试](../../../tests/test_astra_scene_builder.py#L38-L55)用真实样例走 `--plan-file` 分支，0 次请求，到达编译入口后截停 |
| 为什么光看成功状态不够？ | 可见 16 份精细标注成品 | 还原 [ext2/000200 的失败和修正](../fixed-llm-calls.md#repair)。原回复被拒，修正请求携带原文和同一组 5 张图。新轮廓只删除夹爪的一个越界孔。粗背景两次筛查和精细背景 ext2 筛查仍未通过 |
| 用当前代码发一遍能复现吗？ | 场景预算已发现变化 | 逐一核对原 Prompt、图片、结构和传输记录。取色对罐盖高光的要求变了，多组读超时未记录。不能由耗时、重跑示例或当前默认值推定历史实参 |

<a name="checks"></a>

## 如何复验

在项目根目录用 CP2 环境运行。本机使用 Python 3.10.18。[检查脚本](../check_fixed_calls.py)只读样例，逐条输出路径、模型、输出上限、自动重试、图片、传输及模板对照。保留逐条检查是为了发现调换图片、使用错误修正版等问题，汇总成功次数看不出这些差异。无须启动模型、Blender 或完整仿真。

```bash
py=${CP2_PYTHON:-/Data/agentic_real2sim_xichen6/envs/cp2-sim/bin/python}
export MUJOCO_GL=egl
report=$(mktemp)
"$py" -B docs/pipeline-refactoring/check_fixed_calls.py > "$report" && tail -n 6 "$report"
"$py" -B docs/pipeline-refactoring/check_extraction.py -v
"$py" -B -m unittest discover -s tests -p 'test_astra*.py'
```

| 同一组 44 份请求 | 图片标签、顺序及清单摘要 | 能读到图片并验证原字节 | 能重建并验证请求体 |
| --- | ---: | ---: | ---: |
| 本机含已有图片 | 271 / 271 | 271 / 271 | 42 / 42 |
| 仅导出 `git archive 5458e08 samples/droid_one_rpl` 的样例 | 271 / 271 | 18 / 271 | 0 / 42 |

- 计数含重复图片。Git 直接提供 16 张场景预览和 2 张早期筛查图。其余图片需要匹配的本机文件或单独恢复。脚本对已有文件核对字节，缺失时只核对清单。在临时导出中交换 `pair_000` 前两张左右眼图片，再单独给被拒回复加一个换行。两次分别因图片顺序和原回复摘要不符被拦截。建模复用测试在该导出中也通过。
- `transport` 为 `verified` 表示按[客户端编码](../../../ar2s/astra63/astra_client.py#L45-L63)重建请求体后，字节数及 SHA-256 一致。`metadata` 仅核对图片数、字节数记录和 4,800,000 字节上限。场景与早期区域两份为 `unrecorded`。旧回复没有独立记录请求体摘要，无法单凭体积排除同大小的替换。[当前复用检查](../../../ar2s/astra63/pipeline_sources.py#L28-L48)还核对已有产物和登记的回复摘要。
- 9 项流程检查、255 项 Astra 测试均通过。包含[故障替身](../../../tests/test_astra_scene_spec.py#L159-L225)验证失败留痕、不自动重试，以及[精细标注与运动观测续用](../../../tests/test_astra_pipeline_inputs.py)。这些测试的模拟故障单独计，真实历史见下节。

<details>
<summary>补查 44 份回复的完整 JSON Schema</summary>

主脚本检查顶层字段并调用项目校验器。完整嵌套结构另用装有 `jsonschema` 的 Python 复核，本机为 4.24.0。使用上一步的 `$report`，无需改动 CP2 环境。

```bash
python3 - "$report" <<'PY'
import json, sys
from pathlib import Path
import jsonschema

calls = json.loads(Path(sys.argv[1]).read_text())["calls"]
for call in calls:
    folder = Path("samples/droid_one_rpl") / call["directory"]
    request = json.loads((folder / "request.json").read_text())
    response = json.loads((folder / "response.json").read_text())
    jsonschema.validate(json.loads(response["text"]), request["text"]["format"]["schema"])
print(len(calls), "valid")
PY
```

</details>

<a name="local"></a>

## 两次更早的失败在哪里？

以下目录相对本机 `outputs/astra63_droid_checkpoint1/astra/`，未随 Git 样例交付。表内是另查的 5 份回复，与上面 44 份分开计。各次记录均为 `gpt-6.3-astra`、HTTP 200、自动重试 0 次。一次失败后另开运行，不计作客户端自动重试。

| 本机目录 | 复验结果 |
| --- | --- |
| `cp1_m2_run01`、`cp1_m2_run02` | 同一组 16 张预览，读超时 180 秒、输出上限 10,000。第一次完成，第二次输出用满上限，`response.json` 的 `status=incomplete`，JSON 字符串截断，未发布场景。第三次是 [Git 样例](../../../samples/droid_one_rpl/cp1_m2_scene_spec/reference_provenance.json)，改为 240 秒、16,000 并增补精简描述的指令。无法把结果归因于单个变量 |
| `cp1_m3_direct_astra_run01` | 初始时刻 4 张 PNG，输出上限 128,000，超时未知。`cp1_m3_astra_direct_run01/adoption.json` 记录直接采用，前后请求和回复逐字节相同 |
| `cp1_m3_astra_multitime_run01`、`…run02` | 各一次打包 18 张图，输出上限 128,000，超时未知。首轮 PNG 请求返回的 `pixel_depths` 为空。[当前校验器](../../../ar2s/astra63/astra_metric.py#L121-L146)复现 `Missing or duplicate probe IDs`，原 `run.json` 只记 `ValueError`，无测量交付。第二轮用 JPEG，18 条探针通过。无法确认服务端实际看到了哪些图。这两轮都不属于最终八组估尺 |

定位失败时，在 `cp1_m2_run02/` 和 `cp1_m3_astra_multitime_run01/` 内分别执行 `sha256sum -c SHA256SUMS`，再对照 `run.json` 和回复。两份失败回复分别在 `response.json` 与 `model_call/response.json`，SHA-256 前 12 位为 `d6d98c6eaf08`、`6d98d978d358`。

另核对 `cp1_m3_run01/region_call/` 的请求和回复，均与 [Git 旧区域原件](../../../samples/droid_one_rpl/cp1_m4_scene/appearance_m3_masks/region_inputs/region_call/request.json)逐字节一致。原 `cp1_m3_run01/run.json` 给出读超时 240 秒。Git 中随区域附带的 [run.json](../../../samples/droid_one_rpl/cp1_m4_scene/appearance_m3_masks/region_inputs/run.json)是零调用复用记录。

<a name="r10"></a>

## 对 R10 的影响

**建议先声明复用项。** 选择已交付的 CP1 包、粗标注、精细背景和运动观测时，按 [R6 交接步骤](../03-workflow.md#r6-2)逐项确认来源。精细标注要匹配粗包，运动观测要匹配时间表和精细包。匹配后可跳过相应请求。若新运行产生不同的包，先停在不匹配的步骤，找同版输入或另定新请求预算。M9 搜索预算单列。

**若要求从原图重新生成**，还要明确新预算、取色 Prompt、粗背景补标与单帧修正由谁发起。未找到历史补标、粗筛及单帧修正的同名生成入口。保留未知参数，按新实验验收。ext2 视觉问题仍需人工判断。本轮未执行 R10、新 Session 验收或完整场景重建。

**回退**　如样例版本改变，保留本次结果，按新版本重核清单。撤回本项只需移除检查脚本、建模复用测试和相应文档改动。

**待复核**　R10 首轮是否接受复用来源匹配的冻结标注，并将重新标注与视觉质量验收分开记录？
