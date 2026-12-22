# R4 · 工作摩擦如何从扫描交给搜索？

[计划 R4](../decisions.md#r4) · [使用方法](../03-workflow.md#r4) · [R3 反例](../02-baseline.md#r3-review) · 基线 `5737047` · 首轮 2026-12-18 · [精简后复验](#review)通过，人工 Review 待审

**M8 直接写出 `working_friction.json`，M9 在冻结前读取并校验。** 不需要在 Codex 对话里挑候选或复制缓存。原始生成命令仍未查到，新代码保留历史文件的工作候选字段，省略人工说明和额外的诊断候选。

## Before / After

| 同一输入下的检查 | Before · R3 | After · R4 |
| --- | --- | --- |
| 正常历史样例 | 工作倍率 0.75 | 仍冻结 `mu_0p75`、0.75，并显式记录 `range_only` |
| 只把 states 引用换成同一清单中有效的 `mu_0p50` 文件 | 声明 0.75，实际冻结 0.50 | 报 `states does not match mu_0p75`，未写实验目录 |
| 扫描后再发布 | 两份清单，均无自动交接步骤 | 两个目录各有交接文件。把扫描版放到发布目录报 `mismatch in sources` |
| 缓存缺失或内容改变 | 原有文件检查会停止 | 保持停止，指出缺失或变化的路径。跨候选引用也会停止 |

[写入与核对](../../../ar2s/astra63/parameter_identification/working_friction.py)沿用 [M8 的拟合集排序](../../../ar2s/astra63/parameter_identification/scoring.py#L44-L66)复核已有报告。保留集只参与诊断，展示候选也不能改写赢家。按报告给出的候选目录核对 override、states、contacts、catalogue、score 及实际垫片倍率。[Experiment](../../../ar2s/astra63/grasp_alignment/experiment.py#L31-L81) 从已核对的候选 ID 定位零位移目录，消除了由 states 路径反推倍率的歧义。

<a name="checks"></a>

## 首轮离线验收

在仓库根目录的 CP2 环境执行以下检查，再运行 [R2 的 45 项回归与恢复对照](./R02-search-recovery-fix.md#checks)。

```bash
export MUJOCO_GL=egl
python -B -m unittest discover -s tests -p 'test_astra_input_sources.py' -v
python -B -m unittest discover -s tests -p 'test_astra_parameter_identification.py' -k holdout
```

- **干净检出**　临时检出 `5737047`，仅叠加本项源码与测试。26 项输入检查、1 项拟合集选择检查、45 项既有检查共 72 项通过。[发布测试](../../../tests/test_astra_input_sources.py#L352-L387)用替身代替渲染和上游加载。[缺件与错配](../../../tests/test_astra_input_sources.py#L423-L467)在执行和请求前截停。
- **本机完整缓存**　原样例 `--validate` 返回 `range_only`。用历史包的临时副本重写交接，五份引用与历史工作候选一致。默认样例、显式副本和新交接均用真实 `Experiment.freeze` 得到 0.75。逐份换成 0.50 候选的有效引用，五次均被拒。原始 JSON 摘要不变。
- **命令行复验**　`--m8` 指向临时发布包时，`experiment.json` 中的交接文件和零位移状态均指向该副本。首次用普通异常截停时被搜索循环记作 c000 失败。改用与测试一致的 `InterruptedError` 后，在首次执行入口截停，未进入提案函数。
- **恢复边界**　[旧包恢复测试](../../../tests/test_astra_input_sources.py#L509-L541)替代物理重建，核对旧 `run.json` 仍匹配原摘要。只对旧包允许这次交接涉及的三个源码文件摘要不同。其他源码或重建产物变化仍被拒绝。未重跑五轮扫描、搜索、渲染或固定 c008。

**回退**　保留现场，回到 `5737047` 和匹配的历史输入。源码摘要已变化，原冻结搜索不能直接用新版本续跑。R5 可独立推进，R6 仍需两项交接都通过。

<a name="review"></a>

## 12 月 22 日复验 · 日常启动能省掉哪些检查？

M9 只需一组零位移对照。现在直接读选中候选的五份文件与相关元数据，保留续跑需要的 `experiment.json`。发布、`--validate` 和固定 c008 回放仍检查完整 M8 资产清单。[文件用途和入口](../03-workflow.md#r4)

| 实验 | Review 时 | 精简后 |
| --- | --- | --- |
| 正常启动，首次执行前统计 M8 文件的 SHA-256 调用 | 251 次，涉及 213.6 MiB | 16 次，涉及 31.4 MiB。五份候选文件各一次 |
| [移走未选中的 0.50 轨迹](../../../tests/test_astra_input_sources.py#L555-L570) | 整包检查阻止搜索 | 搜索可启动。单独做整包检查仍报告缺件 |
| [校验后、冻结前换入 0.50 缓存](../../../tests/test_astra_input_sources.py#L587-L600) | 已写实验记录，混入接触记录后被当成 c000 失败 | 轨迹、接触记录分别试验，均在创建输出目录前停止 |
| [发布时换掉接触记录](../../../tests/test_astra_input_sources.py#L602-L616) | 重新计算摘要后把错配写入新清单 | 发布只新增展示资产，沿用扫描摘要。拒绝发布，未留下输出目录 |
| [同一个未发布目录](../../../tests/test_astra_input_sources.py#L543-L553) | 默认路径放行，显式路径拒绝 | 两个入口都拒绝 |
| [交接丢失或倍率错误时恢复缓存](../../../tests/test_astra_input_sources.py#L618-L632) | 先写回缓存再报错 | 重建前停止，没有写回文件 |

**实测方法**　在同一份历史发布包上调用 `search.run`，在第一次 `execute` 入口截停。只统计 M8 目录内传给摘要函数的文件次数与大小之和，重复读取重复计入。该数字不代表总运行时间。另用临时副本实际执行 c000 的缓存复用和评价，得到 `valid=true`、拟合集损失 21.654344，零次物理重跑。记录写完后再替换接触文件，[复制后检查](../../../ar2s/astra63/grasp_alignment/executor.py#L52-L70)也会拒绝。发布换件和恢复测试用替身，未跑完整扫描、渲染、模型搜索或固定 c008。

**复验命令**　在仓库根目录使用 CP2 环境。75 项单元测试与 9 项流程检查通过。[续跑测试](../../../tests/test_astra_input_sources.py#L572-L585)验证相同配置可继续，变更配置会停止并保留原记录。R2 三组恢复对照也均按预期停止。

```bash
export MUJOCO_GL=egl PYTHONPATH="$PWD:$PWD/tests"
python -B -m unittest test_astra_input_sources test_astra_parameter_identification test_astra_grasp_alignment \
  test_astra_search_integrity test_astra_search_recovery test_astra_sample_scripts
python -B docs/pipeline-refactoring/check_extraction.py
python -B docs/pipeline-refactoring/compare_search_recovery.py
```

## 请 Review

**什么结果可以交给搜索？** 本轮将 `range_only` 和 `conditional_fit` 作为暂定工作候选，其余结果保留扫描报告并写 `unavailable`，不启动搜索。当前样例的 M9 还要求发布视频对应 0.75 倍候选。[检查阻塞结果](../../../tests/test_astra_input_sources.py#L488-L507)。
