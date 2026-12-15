# CP1-M3：逐时刻尺寸估计与筛选结果

本目录保存 `cp1_m3_astra_consensus_run01` 的样例输出。模型 `gpt-6.3-astra` 分别看 8 个时间组，每组两机位双目共 4 张图，再由程序按尺寸筛选、取中位数。位置、支撑面和稀疏深度只取初始时刻。结果仍为模型估计，未通过独立尺寸验证，也没有达到 CP1。

下游直接读取已跟踪的 [measurements.json](measurements.json)。可读摘要 `summary.md` 和逐帧筛选明细 `dimension_aggregation.json` 是本地缓存，用下面的离线命令恢复，不需要再调用 Astra。

| 尺寸 | 聚合估计 | 保留 / 总时刻数 |
| --- | ---: | ---: |
| 罐高 | 10.4 cm | 4 / 8 |
| 罐外径 | 5.7 cm | 7 / 8 |
| 碗外径 | 19.8 cm | 8 / 8 |
| 碗高、口内径、内腔深度 | 未知 | 各 0 / 8 |

先排除模型判断证据不足或仅靠外观先验的值；初始参考合格时，保留与它相差严格小于 15% 的候选。参考不合格则取其他合格候选中位数。本轮没有候选因为 15% 阈值被排除，排除来自未知或证据不足。证据是否合格由模型判断，不是原方法的 mask/有效深度点检查。

```text
cp1_m3_measurements/
├── measurements.json             下游尺寸与初始状态
├── dimension_aggregation.json    可恢复缓存：逐尺寸原值、筛选理由、保留数
├── summary.md                    可恢复缓存：结果摘要
├── inputs.json                   可移植的样例输入路径与哈希
├── rectified_stereo.json          补充的左右眼校正标定
├── reference_provenance.json      原运行哈希及本次复制/路径调整说明
├── pair_000/ … pair_007/
│   ├── prediction.json           可恢复缓存：从 response.json 解析的回答
│   ├── model_call/               原请求、响应、用量及请求体积
│   ├── *_api.jpg                 可恢复缓存：实际发送的4张原分辨率 JPEG
│   ├── sent_images.json          发送图、时间和哈希
│   └── image_inputs.json         源 PNG 的时间、帧号、眼别和哈希
├── SHA256SUMS                    只覆盖 Git 跟踪文件的校验表
├── restoration.json              可恢复缓存：离线恢复报告
└── full/                         本机 PNG 缓存及已有完整归档，Git 忽略
```

**跟踪的是不可重新获得的运行证据，以及下游需要的固定交付文件。** 包括 `measurements.json`、8 份原始 `response.json`、原请求/请求体积记录、输入与图片索引、校正标定、运行/来源记录、本文及 Git/校验配置。`measurements.json` 虽然可重新计算，仍作为 M4 的固定样例直接跟踪；下游无需先恢复缓存。

**不跟踪的是可恢复文件。** `.gitignore` 排除了 32 张 `*_api.jpg`、8 份 `prediction.json`、`dimension_aggregation.json`、`summary.md`、`validation.json`、`restoration.json` 和 `full/`。已有本地文件保留，不因调整跟踪范围而删除。源 PNG 从已跟踪的 `prepared_episode` 视频按帧索引顺序解码并左右裁剪，再按 quality 90 生成 JPEG。索引保留帧号、眼别、时间与原始哈希。

## 一条命令离线恢复

在仓库根目录运行：

```bash
python -m ar2s.astra63.restore_measurements
```

使用具备 M3 依赖的 Python；本机为 `/Data/agentic_real2sim_xichen6/envs/droid-prep/bin/python`。也可用 `--sample <目录>` 指定参考包。该命令无模型调用、无网络请求，不依赖原 `outputs/` 运行目录或已有 `full/`。

恢复先核对跟踪文件、来源视频及标定，再从 `response.json` 解析逐时刻回答，调用与在线运行共用的后处理函数重建筛选结果、交付文件和摘要；从 MP4 重建 32 张 PNG 与 32 张实际 API JPEG。所有 76 个生成产物都与历史哈希比较，其中 `measurements.json` 必须与已跟踪样例逐字节一致。全部校验通过才补齐缺失文件；已存在且一致的文件不改动，不一致则报错而不覆盖。`restoration.json` 另存校验结果和 OpenCV 环境信息。

JPEG/视频解码器版本不同可能产生不同字节，此时明确失败，不能把近似图片当作原请求输入。应使用匹配的解码/编码环境。本次环境已验证可精确恢复。新的 checkout 恢复后 `full/` 只包含重新生成的 PNG；不会伪造整个历史运行归档。

数值、模型回答、请求/响应及运行设置保持原样；仅图片索引中的 PNG 位置和复制标定中的源路径做了调整。`run.json` 保留历史运行的原路径/哈希，当前可移植输入引用以 `inputs.json` 为准。原始 outputs 目录仍保留，`full/` 中原运行校验表也未改变。

本次原实验 8 次调用合计输入 67,793、输出 14,705 token，总计 82,498；API 耗时合计约 244.2 秒。每次输出预算 128,000，没有设置 reasoning effort。离线恢复不增加这些调用或 token。尺寸准确性仍待验证。

重跑到新的 outputs 目录，不覆盖此参考样例：

```bash
python -m ar2s.astra63.measurements \
  --stereo-calibration samples/droid_one_rpl/cp1_m3_measurements/rectified_stereo.json \
  --output outputs/astra63_droid_checkpoint1/astra/cp1_m3_astra_consensus_new_run \
  --timeout 300
```

实现与旧联合模式说明见 [measurements.md](../../../ar2s/astra63/measurements.md)。本次整理没有执行 git commit 或 push。
