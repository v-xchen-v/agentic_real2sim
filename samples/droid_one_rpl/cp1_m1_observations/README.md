# CP1-M1：检查点 1 的观测准备输出

目录名 `cp1_m1_observations` 对应 Checkpoint 1 / Module 1 / Observations。

这是相邻 `prepared_episode/` 中固定 episode 的 M1 输出，用于审阅画面、固定 M2 的候选图片输入和后续方法对比。M2 尚未执行。

Git 跟踪的精简部分包含 16 张预览、拼图和 manifest；图片从实际 M1 输出原样复制，没有重新编码。完整观测包位于 `full/`，由 `.gitignore` 排除，不随 checkout 下载。

- [双机位预览拼图](contact_sheet.jpg)：每行一组按时间匹配的两个外部机位。
- [manifest.json](manifest.json)：有序预览、标签、源视频帧号/H5 行、时间戳、标定、像素变换及源文件/图片哈希。
- `previews/`：8 组、每组两个机位的左眼 JPEG，共 16 张 640×360 图。
- `SHA256SUMS`：本目录被跟踪文件的校验表，不包含 `full/`。
- `full/`（仅本地）：完整的 `frames/`、`observations.json`、`model_inputs.json`、预览与拼图，约 1.08 GB，包含 1,136 张完整眼图，使用真实文件。

精简 manifest 中的图片路径相对本目录；源视频、标定、时间 CSV 和轨迹引用 `../prepared_episode/`。没有数据盘、用户名或本机输出目录依赖。`manifest.images` 带对应源视频、帧号、左眼裁剪区域和时间信息，不依赖未跟踪的完整 PNG 或 `observations.json`。

本次 ext1 参考帧为 `0, 40, 81, 121, 162, 202, 242, 283`。ext2 按 H5 estimated_capture 时间最近匹配，本例恰好同帧号；估计采集时间差为 4～5 ms，不表示同步曝光。SVO 时间另存，不能与 MP4 播放时间或估计采集时间混用。

## 校验与重新生成完整包

在本目录运行 `sha256sum -c SHA256SUMS`；输入目录有自己的校验表。

在仓库根目录、具有 numpy/OpenCV/h5py 的环境中运行：

```bash
python -m ar2s.astra63.observations \
  --sample samples/droid_one_rpl/prepared_episode \
  --output samples/droid_one_rpl/cp1_m1_observations/full \
  --num-frames 8 --reference-camera ext1 --preview-width 640
```

输出目录必须尚不存在。本机已有 `full/`，无需重新生成；需要额外实验时选择 `outputs/` 下的新目录。完整包的源输入引用为相对 `full/` 的 `../../prepared_episode`。M1 拒绝写入固定输入目录，但可写入与其并列的观测目录。

接口见 [M1 使用文档](../../../ar2s/astra63/README.md)。manifest 保留原运行的软件版本和生成代码哈希 `original_run_source_sha256`，以及路径整理后当前入口代码的 `sha256`。此次代码变化仅更新默认输入路径，图片未重新生成。不同解码器/编码器版本可能影响派生图片字节，因此保留本次原始输出字节作为参考。

manifest 的源文件哈希涵盖九个实际数据输入，避免把文档或派生参考自身作为生成依赖。本机原路径 `outputs/astra63_droid_checkpoint1/astra/m1_default` 通过软链接指向当前 `full/`，旧结果链接仍可访问。

## 验证范围与使用约定

源数据和输出图像哈希检查、M1 完整解码及时间/矩阵格式检查已通过。预览尚未送入 M2，未完成对象、遮挡或标定投影精度的独立验收；frame 0 仍是初始场景候选，观测参考不是人工真值。

M2 可按 `manifest.images` 顺序读取图片与标签；真正发送的图片、提示和模型设置仍需另存调用记录。若参考帧或采样策略改变，应保留变更依据，不能悄悄替换旧实验输入。

图片派生自 DROID 视频，标定包含 PointWorld-DROID 外参。来源、转换说明和上游许可沿用 [prepared_episode 说明](../prepared_episode/README.md#来源转换和许可)及其 `provenance/` 材料，不因作为 Git 样例而获得新的许可。
