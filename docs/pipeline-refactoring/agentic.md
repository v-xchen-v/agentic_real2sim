# Agentic · 抓取失败后，模型能自己再看一眼吗？

**在 Astra 的 c008 路径里不能，在原 AR2S 的抓取诊断循环里可以。** 这两条实现同在 `079bc54`。下面用原 AR2S 的选视角任务说明工具权限，未把这条路径算作 c008 的实际运行。

| 场景 | 图片从哪里来 | 模型下一步能做什么 |
| --- | --- | --- |
| [固定回放](../../scripts/astra_replay_c008.py) | 程序生成双机位视频和对照图 | 没有模型参与 |
| [Astra 位移搜索](../../ar2s/astra63/grasp_alignment/proposer.py#L52-L73) | 程序提供实拍、零偏移、最佳和最新有效候选的对照图，去掉重复项 | 换父候选、调位移或停下。`max_extra_views=0` |
| [原 AR2S 选视角](../../ar2s/agents_sysid/agents/grasp_loop/view_sufficiency_agent.py#L453-L526) | 程序先给基准图，模型可再要自选机位的新图 | 看结果后可再次渲染或提交已有视角。它不负责改位移 |

## 一次工具选择怎样进入下一轮？

沿实际调用者 [`grasp_loop`](../../ar2s/agents_sysid/grasp_loop.py#L268-L302) 阅读。函数注释中有“第 0 轮”的旧说法。当前外层第 0 轮先用接触信息做确定性修正，[第 1 轮仍失败](../../ar2s/agents_sysid/grasp_loop.py#L357-L403)才进入选视角 Agent。若探测已成功，会提前退出。

```text
程序从帧缓存渲染基准图 → Agent A 判断是否看清
                           ├─ 仍有遮挡 → render_view → 看新图或错误 → 再判断
                           └─ 足够 → submit_sufficient → 记录提交状态
Agent A 调用返回 → 程序保存机位 → Agent B 看图提出位移
下一轮仍失败 → 从新的物理状态按已选机位重渲染 → Agent B 再判断
```

- **可见信息**　[基准图生成](../../ar2s/agents_sysid/agents/grasp_loop/view_sufficiency_agent.py#L170-L204)默认使用接触帧及其后 30、60 帧，越界时截到最后一帧并去重。双机位 × 全场景与仅目标物体 × 3 个时刻，通常 12 张，并非总是 12 张。
- **工具权限**　[`render_view`](../../ar2s/agents_sysid/agents/grasp_loop/view_sufficiency_agent.py#L348-L431) 可选轨迹帧、相机位置、朝向目标、视场角和是否隐藏其他物体。相机距离限制在 0.2–1.5 m，高度 0–1.5 m，纵向视场角 20–80°。没有物理参数编辑权。
- **反馈和复用**　成功后返回带说明的图片，将 `PoseRecord` 和图片路径交还外层。`agent_a_trace.json` 记录结果，`poses_chosen.yaml` 让后续比较沿用相同视角。重新渲染使用新状态，不能把旧帧当成新一轮观察。

## 三次预算究竟限制什么？

[test_views](./README.md#checks) 直接执行工具函数和计数逻辑，用替身代替框架装饰器、模型及渲染引擎。以下是受控输入，未运行真实 ReAct 对话。

| 操作 | 实际观察 |
| --- | --- |
| 接触帧 10，轨迹共 45 帧 | 选 10、40、44 三个时刻 |
| 相机离目标 0.1 m | 拒绝，计数仍为 0 |
| 连续三次合法渲染，再请求第四次 | 前三次返回图片，第四次返回上限提示。此时 `submitted` 仍为假 |
| 调用 `submit_sufficient` | `submitted` 变为真。该工具写入标志，外层等图调用返回后再处理 |
| 给 `agent.invoke` 注入普通运行错误 | 返回的 `terminated_by` 同样标为 `recursion_limit` |

**复用时要留意**　3 限制自定义渲染次数，图调用另有默认递归上限 15。当前[异常处理](../../ar2s/agents_sysid/agents/grasp_loop/view_sufficiency_agent.py#L508-L526)把多种退出合并为一个标签。建议保留真实异常种类、是否主动提交和可用图片数，再决定降级使用基准图或转人工。尚未实施。

**何时值得移植到 Astra？** 先找一例现有对照图确实遮住接触点的失败，固定场景和后续决策模型，对照“只看原图”和“最多追加三张图”。同时记录有效诊断、任务完成、额外调用与耗时。当前 c008 回放不需要新增此权限。
