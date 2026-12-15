# 单条 DROID 样例：输入与 CP1-M1/M2/M3 输出

Episode：`RPL+32cba90c+2023-11-30-20h-49m-27s`。任务标注为 `pnp-table-to-bowl-cans`。

```text
droid_one_rpl/
├── source_data/            本例选用的原始 SVO、metadata、轨迹及标定原件
├── prepared_episode/       数据准备结果：转换后的视频、标定、轨迹和时间映射
├── cp1_m1_observations/     检查点 1 / 模块 1 的观测输出
│   ├── manifest.json      16 张预览的来源、时间、标定和像素映射
│   ├── contact_sheet.jpg  双机位预览拼图
│   ├── previews/          Git 跟踪的 16 张左眼 JPEG
│   └── full/              Git 忽略的完整观测包，约 1.08 GB
├── cp1_m2_scene_spec/      检查点 1 / 模块 2 的场景规格候选与调用证据
│   ├── scene_spec.json    初始时刻、对象范围、证据与相机信息
│   ├── summary.md         可读结果，语义仍待独立复核
│   └── inputs.json …      相对路径输入引用、原始回答、请求/响应及验证记录
└── cp1_m3_measurements/    检查点 1 / 模块 3 的尺寸候选与逐时刻筛选证据
    ├── measurements.json 尺寸中位数、初始状态及未知项
    ├── dimension_aggregation.json  可恢复缓存：各时刻估计和筛选理由
    ├── pair_000/ …        跟踪原始响应、调用与图片索引；图片/解析结果可恢复
    └── full/              Git 忽略的源 PNG 及本机已有原运行归档
```

- [source_data/](source_data/README.md)：约 28 MB，Git 跟踪；七个原始来源文件，含两路 SVO，未包含腕部视频。可用于重做数据准备，解码环境需另行安装。
- [prepared_episode/](prepared_episode/README.md)：约 12 MiB，Git 跟踪。原方法和 Astra 共用的已准备 episode 数据；包含解码导出、标定补充和时间对应的结果，不是 raw 完整解压目录，也不包含运行整个流程所需的全部模型/工具资源。
- [cp1_m1_observations/](cp1_m1_observations/README.md)：Git 跟踪的精简参考约 2.3 MB；本机 `full/` 内有 1,136 张完整眼图和全部索引，未跟踪。
- [cp1_m2_scene_spec/](cp1_m2_scene_spec/README.md)：可由 Git 跟踪的第三轮场景理解输出和调用证据；引用前两层数据，不重复复制图片。先看 [结果摘要](cp1_m2_scene_spec/summary.md)。
- [cp1_m3_measurements/](cp1_m3_measurements/README.md)：跟踪下游交付 `measurements.json` 和 8 个时刻的原始响应/输入证据；图片、重复解析的回答、筛选明细和摘要均为忽略的可恢复缓存。运行 `python -m ar2s.astra63.restore_measurements` 可离线重建，不调用 Astra。

五部分有独立的 `SHA256SUMS`，M1/M3 顶层校验表只覆盖跟踪文件。数据流为 `source_data → prepared_episode → cp1_m1_observations → cp1_m2_scene_spec → cp1_m3_measurements`。CP1-M1/M2/M3 已运行；M2 语义及 M3 尺寸仍待独立复核，尚未生成三维几何或完成检查点 1。

## 运行入口

原输入 builder 和 M1 都读取 `prepared_episode/`：

```bash
python -m ar2s.agents_visual.cli.build_raw_episode \
  samples/droid_one_rpl/prepared_episode --episode-id droid_one_rpl --camera ext1 \
  --artifact-root outputs/sample_input_check

python -m ar2s.astra63.observations \
  --sample samples/droid_one_rpl/prepared_episode \
  --output samples/droid_one_rpl/cp1_m1_observations/full
```

使用已安装对应依赖的 Python 环境。M1 默认输入现为 `samples/droid_one_rpl/prepared_episode`，拒绝覆盖已存在的 `full/`；新 checkout 可按上述命令生成，本机已有结果可直接使用。需要保留额外实验时，为 `--output` 选择 `outputs/` 下的新目录。
