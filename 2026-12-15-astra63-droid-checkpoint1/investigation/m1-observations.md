# M1 实现与本条 episode 的运行结果

2026-12-15：M1 已实现并在固定 sample 上完成全量运行。它只准备观测，不调用 Astra；M2 场景理解尚未执行。代码：[observations.py](../../../ar2s/astra63/observations.py)，接口及字段说明：[使用文档](../../../ar2s/astra63/README.md)。

## 观测包为什么“可追溯”？

它是图片加 JSON 对应表。每张图片都记录源 episode、相机和左右眼、原视频帧号、H5 行、时间戳、对应标定、图像路径与哈希。预览还记录缩放和逆变换；模型指出某个图像区域后，可以回到原分辨率图进行测量。

例如本次选择的 ext1 第 81 帧，其条目可定位源视频 `24013089-stereo.mp4`、左眼 PNG、H5 行 81 和对应相机 K；其 640×360 预览可以换算回 1280×720 原图。同组 ext2 是按 estimated_capture 时间寻找的最近帧，本例也是第 81 帧；两者估计采集时间相差 5 ms，SVO 时间相差约 4.505 ms，并未声称同步曝光。

## 实际运行

```bash
# 本机已有的隔离准备环境；M1 本身不需要 ZED SDK 启动器。
/Data/agentic_real2sim_xichen6/envs/droid-prep/bin/python \
  -m ar2s.astra63.observations \
  --sample samples/droid_one_rpl/prepared_episode \
  --output outputs/astra63_droid_checkpoint1/astra/m1_default
```

从仓库根执行。该输出目录已经存在，再次运行应换目录名；入口拒绝覆盖旧结果。运行时 `outputs/astra63_droid_checkpoint1/astra` 为数据盘链接；随后按用户要求，完整包实际移至 `samples/droid_one_rpl/cp1_m1_observations/full/`，旧 `m1_default` 路径通过兼容软链接继续访问。默认 Python 未安装 OpenCV，使用上述环境或已安装模块所需依赖的项目环境。

## 实际产物

| 项目 | 本次结果 |
| --- | --- |
| 原始 sample | `RPL+32cba90c+2023-11-30-20h-49m-27s`，输入内容哈希通过 |
| 完整观测 | 两机位 × 284 帧 = 568 条双目观测 |
| 完整图片 | 568 × 两眼 = 1,136 张 1280×720 PNG |
| M2 预览 | 8 组双机位左眼图 = 16 张 640×360 JPEG |
| ext1 参考帧 | `0, 40, 81, 121, 162, 202, 242, 283`，按估计采集时间均匀选取 |
| ext2 匹配 | 本次八组恰好同帧号；算法按时间最近匹配，没有硬编码同帧号 |
| 选中组时间差 | ext2−ext1 estimated_capture 为 4～5 ms；同时另存每组 SVO 时间差 |
| 动作缺少画面的行 | 两机位都是 H5 行 284、285，完整动作保留，无补图或裁剪 |
| 原生成输出体积 | 1,080,794,541 字节，约 1.08 GB / 1.01 GiB；随后搬入本地 `cp1_m1_observations/full/`，不进入 Git |

- [双机位预览拼图](../../../outputs/astra63_droid_checkpoint1/astra/m1_default/contact_sheet.jpg)
- [完整观测 manifest](../../../outputs/astra63_droid_checkpoint1/astra/m1_default/observations.json)
- [拟送入 M2 的图片与标签](../../../outputs/astra63_droid_checkpoint1/astra/m1_default/model_inputs.json)
- [可保留的验证摘要](m1-validation.json)

### 纳入 Git 的精简参考

用户确认后，另存 [samples/droid_one_rpl/cp1_m1_observations](../../../samples/droid_one_rpl/cp1_m1_observations/README.md)：16 张原样复制的 JPEG 预览、拼图、可移植 manifest 和独立 SHA256SUMS。随后用户要求把完整包也移到这里但不跟踪，因此完整 1,136 张 PNG 和索引现位于 `cp1_m1_observations/full/`，使用真实文件，由该目录的 `.gitignore` 排除。

参考 manifest 只引用随仓库保存的预览、相邻 sample 中九个数据输入和生成代码，包含时间、相机标定、图像变换与软件版本；不引用本机绝对路径或未附带的完整 PNG。已复制到一个独立临时目录验证全部路径、图片/源数据/生成代码哈希与两份校验表，确认不依赖原运行目录或软链接。源数据文件未改动；父目录 README 与其哈希条目更新以提供参考入口。

参考包、M1 代码及测试加入主仓库暂存区；尚未 commit 或 push。参考状态仍为 `proposed_inputs_not_sent_to_model`，并非完成 M2 的场景解释。

完整包搬迁时先复制并逐文件比对哈希，再移除原数据盘副本，以旧输出路径的软链接保持已有文档链接可用。随后按用户确认的命名，将源输入集中为 `prepared_episode/`、输出集中为 `cp1_m1_observations/`。完整包 `observations.json` 的源输入引用现为 `../../prepared_episode`，精简 manifest 的源输入为 `../prepared_episode`。

目录整理只修改默认输入路径与文档/manifest 引用，没有重新生成图片。原运行代码哈希与源文件校验记录另行保留，当前入口代码及源目录校验值同步更新；九个数据输入的字节保持不变。参考目录校验表只覆盖被 Git 跟踪的精简文件，完整包不计入该校验表，也没有被加入暂存区。

## 验证与边界

6 项自动测试通过，覆盖不规则时间下的抽帧和不同帧号匹配、左右眼像素一致性、预览内参/坐标变换、源文件不改动、旧目录不覆盖，以及错误输入的拒绝和失败产物清理。测试命令：

```bash
/Data/agentic_real2sim_xichen6/envs/droid-prep/bin/python \
  -m unittest discover -s tests -p test_astra_observations.py -v
```

真实运行后重新核对了所有输出图片的哈希和源 sample 的校验值，并对两机位第 0、94、188、283 帧的左右眼共 16 张 PNG，与原 MP4 重新解码后的半图逐像素比较，全部一致。

校验中发现 sample README 对 `capture_relative_seconds` 的描述错误：实际字段来自 H5 estimated_capture 相对该机位首帧的时间。已修正 README 及其 SHA256SUMS 条目；九个数据输入文件原样保留。M1 分别保存播放时间、共同原点的估计采集时间、单机位相对采集时间、SVO 时间与 control 时间，避免混用。

右眼 K 和外参没有由 prepared K.txt/camera JSON 显式提供，M1 不自行构造。源标定矩阵的结构检查通过，不代表已验证投影精度。对象/遮挡、初始场景选择和标定投影仍待 M2 或独立检查；本次没有用模型判断场景内容。

原方法代码与默认配置未改变。新增代码仅位于 `ar2s/astra63/`，配套测试位于 `tests/test_astra_observations.py`。后续 M2 从 `model_inputs.json` 读取带标签的预览，必要时按 `observations.json` 取其他时间的原分辨率图。
