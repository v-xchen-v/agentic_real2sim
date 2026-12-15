# 单条 DROID 样例：输入与 M1 输出

Episode：`RPL+32cba90c+2023-11-30-20h-49m-27s`。任务标注为 `pnp-table-to-bowl-cans`。

```text
droid_one_rpl/
├── source_data/            本例选用的原始 SVO、metadata、轨迹及标定原件
├── prepared_episode/       数据准备结果：转换后的视频、标定、轨迹和时间映射
└── cp1_m1_observations/     检查点 1 / 模块 1 的观测输出
    ├── manifest.json      16 张预览的来源、时间、标定和像素映射
    ├── contact_sheet.jpg  双机位预览拼图
    ├── previews/          Git 跟踪的 16 张左眼 JPEG
    └── full/              Git 忽略的完整观测包，约 1.08 GB
```

- [source_data/](source_data/README.md)：约 28 MB，Git 跟踪；七个原始来源文件，含两路 SVO，未包含腕部视频。可用于重做数据准备，解码环境需另行安装。
- [prepared_episode/](prepared_episode/README.md)：约 12 MiB，Git 跟踪。原方法和 Astra 共用的已准备 episode 数据；包含解码导出、标定补充和时间对应的结果，不是 raw 完整解压目录，也不包含运行整个流程所需的全部模型/工具资源。
- [cp1_m1_observations/](cp1_m1_observations/README.md)：Git 跟踪的精简参考约 2.3 MB；本机 `full/` 内有 1,136 张完整眼图和全部索引，未跟踪。

三部分有独立的 `SHA256SUMS`，观测目录的校验表只覆盖被跟踪的精简结果。数据流为 `source_data → prepared_episode → cp1_m1_observations`。M1 已运行；M2 尚未执行，本目录没有 M2 场景理解结果。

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
