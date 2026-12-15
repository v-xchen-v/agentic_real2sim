# Source data：本条样例选用的原始来源文件

这里保存准备 `prepared_episode/` 所使用的七个原始文件，均从已下载的原件逐字节复制并按原下载哈希验证。约 28 MB，使用普通 Git 跟踪真实文件，无需 Git LFS 或本机数据盘链接。

这是本次选用的来源子集，包含两个外部机位，**不是完整 DROID episode 的全部相机记录**：未下载/包含腕部视频，也未包含整批 PointWorld 外参归档。

```text
source_data/
├── droid/RPL_success_2023-11-30-20-49-27/
│   ├── metadata_RPL+32cba90c+2023-11-30-20h-49m-27s.json
│   ├── trajectory.h5
│   └── recordings/SVO/
│       ├── 24013089.svo
│       └── 25047636.svo
├── calibration/
│   ├── zed/SN24013089.conf、SN25047636.conf
│   └── pointworld/RPL+32cba90c+2023-11-30-20h-49m-27s_cameras.json
├── licenses/
├── source_manifest.json
└── SHA256SUMS
```

`droid/` 下沿用原导出器所需的 episode/recordings/SVO 关系。相机标定来自单独的上游来源，放在 `calibration/`，不伪装成 DROID episode 自带的全部文件。

## 与 prepared_episode 的区别

| 本目录原件 | 数据准备之后 |
| --- | --- |
| 两路原始 SVO | 解码为左右并排 MP4，并导出左眼 K 与基线 |
| metadata、trajectory.h5 | 原样复制；与 prepared_episode 中的副本哈希相同 |
| SVO 与 H5 内的时间信息 | 逐帧对照后新增时间 CSV |
| ZED 标定配置 | 由 ZED SDK 在导出时读取 |
| PointWorld 外参 JSON | 准备副本新增兼容字段 refined_extrinsics；本目录原件未改动 |

本目录的原始 PointWorld JSON 仍使用 `optimized_extrinsics`。不要直接将它冒充已适配的 prepared 输入。准备过程和时间差异见 [prepared_episode 说明](../prepared_episode/README.md)。SVO、metadata、H5 和标定原件应保持固定，不因某次重建结果而修改。

## 校验与导出入口

在本目录运行：

```bash
sha256sum -c SHA256SUMS
```

重新解码需要安装匹配的 ZED SDK、pyzed 和可用的 CUDA GPU。在已配置这些依赖的环境中，从仓库根执行原导出器：

```bash
ZED_CALIB_DIR="$PWD/samples/droid_one_rpl/source_data/calibration/zed" \
python -m scripts.extract_stereo_from_svo \
  --raw_id RPL_success_2023-11-30-20-49-27 \
  --raw_root samples/droid_one_rpl/source_data/droid \
  --output_root outputs/source_episode_export
```

导出器会跳过缺少的腕部 SVO，输出两个外部机位的 MP4 与 K。这一步**不会自动生成完整 prepared_episode**：还需要保留 metadata/H5、适配外参、构建时间 CSV 并校验。SDK、解码环境、模型权重和机器人模型不属于本目录。仅使用已有 prepared_episode 或运行 M1 时无需重新解码 SVO。

本次只做原件复制和字节校验，没有再次运行 SVO 导出；已有导出结果保持不变。

## 来源与许可

[source_manifest.json](source_manifest.json)记录七个文件的上游 URL、下载时 SHA-256/体积和本目录相对路径；外参来自归档的具体成员，完整归档未打包进来。

- DROID 原件来自 [DROID 数据集](https://droid-dataset.github.io/) 的公开 raw `1.0.1`。感谢作者和采集团队；本次使用的官方数据说明页未找到明确的原始数据许可声明，保留来源，不把本仓库代码许可当作数据许可。
- PointWorld 外参来自 [NVIDIA PointWorld-DROID](https://huggingface.co/datasets/nvidia/PointWorld-DROID)。随附 [NVIDIA License](licenses/PointWorld-DROID-LICENSE.pdf)和[上游数据卡](licenses/PointWorld-DROID-dataset-card.md)；按许可条款使用和分发，用途限于非商业研究或评估。
- ZED 配置来自 [NVlabs/PointWorld data 分支](https://github.com/NVlabs/PointWorld/tree/data/real/droid_zed_calibrations)，随附该项目的 [Apache 2.0 许可](licenses/PointWorld-code-LICENSE.txt)。
