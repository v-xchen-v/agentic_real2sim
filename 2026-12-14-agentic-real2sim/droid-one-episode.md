# 准备一条 DROID episode

核查日期：2026-12-15；本仓库代码：`880389b`。目标是为 `ar2s.run_pipeline` 准备一条真实 DROID 输入。下面选的是公开原始数据与公开相机标定的交集，未确认它属于论文 DROID-500，也未验证这条示范的重建和回放成功率。

## 选哪一条、需要多少数据？

本次核查的具体示范：

- UUID：`RPL+32cba90c+2023-11-30-20h-49m-27s`。
- 任务标注：`pnp-table-to-bowl-cans`，即从桌面取罐子放到碗里；metadata 记录 286 步。
- 外部相机：ext1 `24013089`、ext2 `25047636`；腕部相机 `17225336`。
- 原始目录：`gs://gresearch/robotics/droid_raw/1.0.1/RPL/success/2023-11-30/Thu_Nov_30_20:49:27_2023/`。

两路外部相机的 SVO 合计约 25.9 MB，`trajectory.h5` 约 1.9 MB。PointWorld 相机标定压缩包约 19.5 MB，可以只下载这一组，不需要下载它的数 TB 深度和点轨迹。下面共约 47 MB 原始下载量，另需视频导出空间、软件环境与模型权重；这是这条示范的大小，不能推广到所有 episode。

| 必需信息 | 从哪里取得 | 在流程里做什么 |
| --- | --- | --- |
| 外部双目录像 | 原始 DROID 的 `recordings/SVO/<serial>.svo` | 用 ZED SDK 导出左右眼经过校正的并排视频。至少一台外部双目相机；这里准备两台，便于换视角和修复。 |
| 动作轨迹 | 同一 episode 的 `trajectory.h5` | 当前 builder 读取 `action/joint_position` 与 `action/gripper_position`，生成后续回放输入。 |
| 任务和相机角色 | 同一 episode 的 `metadata_<UUID>.json` | 确认 ext1/ext2/wrist 对应的序列号以及任务描述。 |
| 镜头标定 | 匹配序列号的 `SN<serial>.conf` | ZED SDK 结合 SVO 导出当前分辨率的内参 K 与双目基线。 |
| 相机相对机器人基座的外参 | PointWorld 同 UUID 的 `*_cameras.json` | 将相机坐标中的物体放入机器人基座坐标系。 |

原始数据格式见 [DROID 官方说明](https://droid-dataset.github.io/droid/the-droid-dataset.html)。`droid_100` 的 RLDS 示例包只有低分辨率单眼图像，不能单独满足这里的双目输入要求。普通 `<serial>.mp4` 也是单眼视频。当前导出脚本明确从 SVO 生成视频和匹配的 K 文件，因此下面沿这条路径准备。

## 1. 下载这一条的原始文件

以下命令都从本仓库根目录执行，按顺序使用同一个 Bash 会话。需要 `curl`、支持 zstd 的 `tar`/`zstd`；视频导出另需 Linux NVIDIA GPU、ZED SDK、`pyzed`、`ffmpeg` 及仓库 Python 依赖。完整重建另需 README 中的视觉模型环境和权重。

```bash
export AR2S_DEMO_UUID='RPL+32cba90c+2023-11-30-20h-49m-27s'
export AR2S_DEMO_RAW_ID='RPL_success_2023-11-30-20-49-27'
export AR2S_DEMO_URL='https://storage.googleapis.com/gresearch/robotics/droid_raw/1.0.1/RPL/success/2023-11-30/Thu_Nov_30_20:49:27_2023'
export AR2S_DEMO_RAW="droid_data/raw/$AR2S_DEMO_RAW_ID"

mkdir -p "$AR2S_DEMO_RAW/recordings/SVO"
curl -fL "$AR2S_DEMO_URL/metadata_$AR2S_DEMO_UUID.json" \
  -o "$AR2S_DEMO_RAW/metadata_$AR2S_DEMO_UUID.json"
curl -fL "$AR2S_DEMO_URL/trajectory.h5" \
  -o "$AR2S_DEMO_RAW/trajectory.h5"
for serial in 24013089 25047636; do
  curl -fL "$AR2S_DEMO_URL/recordings/SVO/$serial.svo" \
    -o "$AR2S_DEMO_RAW/recordings/SVO/$serial.svo"
done
```

这一步保留完整 episode，不裁剪帧或改变轨迹顺序。腕部视频可辅助识别物体，但输入检查允许缺省；首次准备先下载两台外部相机。

## 2. 下载两类标定

相机外参来自 [NVIDIA PointWorld-DROID](https://huggingface.co/datasets/nvidia/PointWorld-DROID)，镜头标定可从其 [PointWorld data 分支](https://github.com/NVlabs/PointWorld/tree/data/real/droid_zed_calibrations)取得。

```bash
mkdir -p data/pointworld_download data/pointworld_restored data/zed_calib
curl -fL \
  'https://huggingface.co/datasets/nvidia/PointWorld-DROID/resolve/main/droid/cameras/package.tar.zst.part-0000' \
  -o data/pointworld_download/cameras.tar.zst
tar --zstd -xf data/pointworld_download/cameras.tar.zst \
  -C data/pointworld_restored "droid/cameras/${AR2S_DEMO_UUID}_cameras.json"

for serial in 24013089 25047636; do
  curl -fL \
    "https://raw.githubusercontent.com/NVlabs/PointWorld/data/real/droid_zed_calibrations/SN$serial.conf" \
    -o "data/zed_calib/SN$serial.conf"
done
export ZED_CALIB_DIR="$PWD/data/zed_calib"
```

**存在一个已经核对的格式差异。** 这份公开 PointWorld JSON 每台相机仅有 `optimized_extrinsics`；本仓库 `raw_episode.py` 只接受 `refined_extrinsics` 或 `vggt_extrinsics`。PointWorld 的投影代码把世界点乘以该矩阵得到相机坐标，与本仓库需要的 `T_cam_from_world` 方向一致。第 4 步在准备后的副本中增加兼容字段，保留原字段与来源，不修改原始标定。这种适配使用的是新公开标定，不能据此声称与论文当时的标定数值完全相同。[PointWorld 投影方向](https://github.com/NVlabs/PointWorld/blob/data/real/extrinsics_pipeline.py#L234) · [本仓库外参字段与方向](https://github.com/agentic-real2sim/agentic_real2sim/blob/880389bda289d2e78154c73ae1b6d23b7a650557/ar2s/agents_visual/raw_episode.py#L424)

## 3. 从 SVO 导出视频和内参

在已安装 ZED SDK、`pyzed` 和仓库依赖的 GPU 环境中执行：

```bash
python -m scripts.extract_stereo_from_svo \
  --raw_id "$AR2S_DEMO_RAW_ID" \
  --raw_root droid_data/raw \
  --output_root outputs/export_episodes_from_raw
```

输出目录为 `outputs/export_episodes_from_raw/$AR2S_DEMO_RAW_ID/`。每台外部相机生成 `<serial>-stereo.mp4` 和 `<serial>-stereo.K.txt`。K 文件第一行是 3×3 内参矩阵展平后的九个数，第二行是以米计的双目基线。缺失腕部 SVO 的跳过提示符合这份下载方案；两台外部相机必须分别确认成功，因为脚本会捕获单台相机的错误后继续执行。

## 4. 整理成主入口能读取的文件夹

不用旧的 `stage_pipeline_raw_episodes.py`：它依赖公开 checkout 中缺失的 `scripts.generate_raw_download_lists`，还依赖 processed 导出索引。单条 raw episode 可直接整理文件，使用任意合法 `--episode-id` 进入当前 builder。

```bash
python - <<'PY'
import json
import os
import shutil
from pathlib import Path
import numpy as np

uuid = os.environ['AR2S_DEMO_UUID']
raw_id = os.environ['AR2S_DEMO_RAW_ID']
raw = Path(os.environ['AR2S_DEMO_RAW'])
exported = Path('outputs/export_episodes_from_raw') / raw_id
dst = Path('data/droid_one/raw_data')
dst.mkdir(parents=True, exist_ok=True)

camera_src = Path('data/pointworld_restored/droid/cameras') / f'{uuid}_cameras.json'
cameras = json.loads(camera_src.read_text())
metadata = json.loads((raw / f'metadata_{uuid}.json').read_text())
assert cameras['uuid'] == metadata['uuid'] == uuid
assert cameras['optimization_success'] is True
for role in ['ext1', 'ext2']:
    serial = str(metadata[f'{role}_cam_serial']).zfill(8)
    entry = cameras[serial]
    matrix = np.asarray(entry['optimized_extrinsics'], dtype=float)
    assert matrix.shape == (4, 4) and np.isfinite(matrix).all()
    assert np.allclose(matrix[3], [0, 0, 0, 1])
    assert np.allclose(matrix[:3, :3].T @ matrix[:3, :3], np.eye(3), atol=1e-4)
    assert np.isclose(np.linalg.det(matrix[:3, :3]), 1, atol=1e-4)
    entry['refined_extrinsics'] = entry['optimized_extrinsics']
    for suffix in ['-stereo.mp4', '-stereo.K.txt']:
        source = exported / f'{serial}{suffix}'
        assert source.is_file() and source.stat().st_size > 0, source
        shutil.copy2(source, dst / source.name)

for filename in [f'metadata_{uuid}.json', 'trajectory.h5']:
    shutil.copy2(raw / filename, dst / filename)
(dst / f'{uuid}_cameras.json').write_text(json.dumps(cameras, indent=2))
(dst / 'preparation_provenance.json').write_text(json.dumps({
    'uuid': uuid,
    'camera_source': str(camera_src),
    'camera_dataset': 'nvidia/PointWorld-DROID',
    'adaptation': 'Copy optimized_extrinsics to refined_extrinsics; preserve w2c matrix.',
}, indent=2))
print(dst.resolve())
PY
```

最终目录的主要文件：

```text
data/droid_one/raw_data/
  metadata_RPL+32cba90c+2023-11-30-20h-49m-27s.json
  trajectory.h5
  RPL+32cba90c+2023-11-30-20h-49m-27s_cameras.json
  24013089-stereo.mp4
  24013089-stereo.K.txt
  25047636-stereo.mp4
  25047636-stereo.K.txt
  preparation_provenance.json
```

## 5. 先检查输入，再启动重建

先用固定机位构建输入，避免这一步触发自动选机位的 VLM 调用：

```bash
python -m ar2s.agents_visual.cli.build_raw_episode \
  data/droid_one/raw_data \
  --episode-id droid_one_rpl \
  --camera ext1
```

这会检查主要输入、转换 HDF5 的动作字段、生成外参 NPZ 和 `visual_droid_one_rpl.py`。两台相机都可用时仍保留另一台作为补充视角。文件检查通过之后，要查看左右画面、视频时长与动作序列是否对应，并用真实机器人状态在相机中投影或渲染，检查基座和夹爪对齐；格式通过不代表标定误差已经足够小。

配置好模型环境、权重和所选 VLM backend 的凭据后，可以先跑视觉阶段：

```bash
python -m ar2s.run_pipeline \
  --input outputs/run_pipeline/droid_one_rpl/visual_droid_one_rpl.py \
  --until visual_processing \
  --no-cleanup
```

省略 `--agent-config` 会使用默认 Anthropic 配置及相应凭据。视觉阶段完成后，可沿用同一输入，从 `--start-from geometry_prior` 继续完成场景装配与抓取回放。

## 本次实际核查到哪一步？

已读取 DROID 云端该 episode 的文件清单和 metadata，检查两份 ZED 标定链接可访问；下载并读取了约 19.5 MB 的 PointWorld 相机标定包，核对该 UUID 的两个外参及源代码中的变换方向。未下载这条示范的 SVO 和 HDF5，未解码视频、执行上述整理脚本或运行重建。当前会话的 Python 环境缺少 `pyzed`、`cv2` 和 `h5py`，因此这些命令是依据公开文件和源码核对的操作步骤，不是已经跑通的日志。

**后续执行更新（2026-12-15）：** 新的 Astra 检查点 feature 已实际完成这条数据的下载、隔离解码环境、双目导出和原输入构建检查。实际路径、可复用命令与时间差异见[执行记录](../2026-12-15-astra63-droid-checkpoint1/investigation/data-preparation.md)。尤其注意两路各导出 284 帧而动作有 286 行，以及标称 60 fps 的 MP4 播放时间不等于原采集时间；重建尚未启动。
