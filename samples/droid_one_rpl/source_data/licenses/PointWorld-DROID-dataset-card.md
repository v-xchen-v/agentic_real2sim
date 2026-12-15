# **PointWorld-DROID**

## **Dataset Description:**

PointWorld-DROID is the packaged DROID-derived annotation release used for training and evaluating the 3D world model, PointWorld. It contains precomputed 3D annotations derived from the official DROID dataset, including episode-level 3D point trajectories, optimized camera metadata, optional downsampled depth, and the released expert confidence artifact used by the PointWorld DROID evaluation pipeline.

This dataset is for research and development only.

This Hugging Face repository hosts the packaged release, not the original raw DROID scenes and not prebuilt WebDataset shards. After download, users should restore the packaged archives to the canonical HDF5/JSON layout. From there, they can either use the files directly as 3D annotations or follow the PointWorld repository workflow for integrity checking, conversion, training, and evaluation.

## **Dataset Owner(s):**

NVIDIA Corporation

## **Dataset Creation Date:**

04/15/2026

## **License/Terms of Use:**

NVIDIA License

## **Intended Usage:**

Research and development for world modeling, 3D vision, and robotic manipulation.

This release is intended for two common use cases:

1. Using the restored data with the released PointWorld codebase, and  
2. Using the restored 3D annotations directly, for example to access depth, camera poses, visibility masks, or tracked 3D point trajectories without using the PointWorld training pipeline.

## **Dataset Characterization**

Data Collection Method

* Hybrid: Human, Automatic/Sensors

Labeling Method

* Automatic/Sensors

## **Dataset Format**

The release is distributed in two layers:

1. packaged Hugging Face download artifacts:  
   * split compressed archives package.tar.zst.part-\*  
   * restore helper script recover\_dataset\_from\_parts.sh  
2. restored dataset contents:  
   * episode-level HDF5 files (.h5)  
   * camera metadata JSON sidecars (.json)  
   * one auxiliary confidence HDF5 file for released DROID evaluation

Restored canonical layout:

```
droid/
  cameras/
    *_cameras.json
  confidence/
    expert_confidence-seed=42.h5
  depth_320x180/
    *_depth.h5
  flows-fs-optimized/
    *_flows.h5
```

Local conversion to WebDataset train/test shards is supported by the PointWorld repository tooling.

## **Dataset Quantification**

Current release package counts inspected from the restored release tree:

* 42,935 episode-level \*\_flows.h5 files  
* 42,935 episode-level \*\_depth.h5 files  
* 42,935 camera JSON sidecars  
* 1 released expert-confidence HDF5 file  
* restored size on disk: about 4.65 TB  
* packaged download size: about 3.91 TB

Each \*\_flows.h5 file contains multiple clip groups keyed as "{start}:{end}", so the corpus contains substantially more clips than files.

Measurement of Total Data Storage: 3.91 TB

## **Reference(s):**

* Project Website: [https://point-world.github.io/](https://point-world.github.io/)  
* Paper: [https://arxiv.org/abs/2601.03782](https://arxiv.org/abs/2601.03782)  
* Code: [https://github.com/NVlabs/PointWorld](https://github.com/NVlabs/PointWorld)  
* Original DROID Dataset: [https://droid-dataset.github.io/](https://droid-dataset.github.io/)  
* Planned release location: NVIDIA Hugging Face PointWorld-DROID

## **Ethical Considerations:**

NVIDIA believes Trustworthy AI is a shared responsibility and we have established policies and practices to enable development for a wide array of AI applications. When downloaded or used in accordance with the applicable terms of service, developers should work with their internal developer teams to ensure this dataset meets requirements for the relevant industry and use case and addresses unforeseen product misuse.

Please report quality, risk, security vulnerabilities or NVIDIA AI Concerns [here](https://www.nvidia.com/en-us/support/submit-security-vulnerability/).  

## **Packaged Release Layout**

Archive groups in the packaged release:

* droid/flows-fs-optimized/package.tar.zst.part-\*  
* droid/depth\_320x180/package.tar.zst.part-\*  
* droid/cameras/package.tar.zst.part-\*  
* droid/confidence/package.tar.zst.part-\*

In the inspected packaged build, these resolved to:

* 545 parts for flows-fs-optimized  
* 252 parts for depth\_320x180  
* 1 part for cameras  
* 1 part for confidence

## **Restoring The Packaged Release**

```shell
huggingface-cli download nvidia/PointWorld-DROID \
  --repo-type dataset \
  --local-dir /path/to/PointWorld-DROID

cd /path/to/PointWorld-DROID

bash recover_dataset_from_parts.sh \
  --packages . \
  --out /path/to/pointworld_droid_restored \
  --threads 0
```

After restoration, the canonical dataset root is:

```
/path/to/pointworld_droid_restored/droid
```

## **Use With The Released PointWorld Code**

For end-to-end instructions on integrity checking, HDF5-to-WebDataset conversion, training, and evaluation, please use the [PointWorld GitHub repository](https://github.com/NVlabs/PointWorld).

## **Direct Use Of The 3D Annotations**

If you only want the annotations and do not plan to use the PointWorld training code, the restored files can be read directly.

### \*\_flows.h5

Each DROID flow file is an episode-level HDF5 file. Clip groups are stored under keys of the form "{start}:{end}".

Per-clip robot-state datasets typically include:

* gripper\_open: (T, 1\) bool  
* gripper\_pose: (T, 7\) float32  
* gripper\_positions: (T,) float32  
* joint\_positions: (T, 7\) float32  
* optional arrays such as joint\_velocities and joint\_torques

Each camera group, such as camera\_20103212\_ext, contains:

* initial\_rgb: (1,) HDF5 object dataset containing JPEG bytes  
* initial\_depth: (180, 320\) uint16 depth in millimeters  
* intrinsic: (3, 3\) float32  
* extrinsic: (4, 4\) float32  
* scene\_flows: (T, N, 3\) float16  
* scene\_colors: (T, N, 3\) uint8  
* scene\_normals: (T, N, 3\) int8  
* scene\_visibility: (T, N) bool  
* scene\_depth\_valid\_mask: (T, N) bool

Important notes:

* DROID flow camera names ending in \_ext are external cameras.  
* wrist-camera depth may exist in \*\_depth.h5, but wrist-camera point flows are not annotated in flows-fs-optimized  
* in these files, scene\_flows stores tracked 3D point positions over time

### \*\_depth.h5

Each depth file stores per-frame downsampled depth at 320x180. Camera groups typically contain:

* depth: (F, 180, 320\) uint16  
* timestamps: (F,) int64

The optional depth package is useful for analysis and downstream research. It is not intended to replace the full raw-to-annotation generation pipeline if your goal is to reproduce PointWorld's annotation generation from raw DROID data.

### \*\_cameras.json

Each JSON sidecar stores optimized camera metadata for one episode and includes fields such as:

* uuid  
* scene\_path  
* optimization\_success  
* optimization\_summary  
* one entry per camera serial containing optimized\_extrinsics

The released camera JSONs are retained for optimization-success episodes only.

### expert\_confidence-seed=42.h5

This file is an auxiliary DROID evaluation artifact used by the released PointWorld DROID test pipeline. If you are not reproducing the PointWorld filtered DROID metrics, you can ignore it.

## **Reading The Files In Python**

```py
import io
import h5py
import numpy as np
from PIL import Image


def decode_jpeg_object(entry) -> np.ndarray:
    if isinstance(entry, np.ndarray):
        jpeg_bytes = entry.astype(np.uint8, copy=False).tobytes()
    elif isinstance(entry, (bytes, bytearray, memoryview)):
        jpeg_bytes = bytes(entry)
    elif hasattr(entry, "tobytes"):
        jpeg_bytes = entry.tobytes()
    else:
        jpeg_bytes = bytes(entry)
    return np.array(Image.open(io.BytesIO(jpeg_bytes)).convert("RGB"))


path = "/path/to/pointworld_droid_restored/droid/flows-fs-optimized/example_flows.h5"

with h5py.File(path, "r") as f:
    clip_key = sorted([k for k in f.keys() if ":" in k])[0]
    clip = f[clip_key]
    cam_key = sorted([k for k in clip.keys() if k.startswith("camera_")])[0]
    cam = clip[cam_key]

    rgb = decode_jpeg_object(cam["initial_rgb"][0])
    depth_m = cam["initial_depth"][:].astype(np.float32) / 1000.0
    scene_flows = cam["scene_flows"][:].astype(np.float32)
    scene_colors = cam["scene_colors"][:]
    scene_normals = cam["scene_normals"][:].astype(np.float32) / 127.0
    scene_visibility = cam["scene_visibility"][:]
    scene_depth_valid_mask = cam["scene_depth_valid_mask"][:]
```

## **Data Notes**

* initial\_rgb decodes to standard RGB image values in \[0, 255\].  
* initial\_depth and depth stacks are stored as uint16 millimeters. Convert to meters with depth\_mm.astype(np.float32) / 1000.0.  
* in tested DROID samples, initial\_depth included zero-valued pixels, so downstream code should treat zero as potentially missing depth where appropriate  
* scene\_normals are stored as int8 using \[-127, 127\] quantization. A typical decode is normals\_i8.astype(np.float32) / 127.0.

## **Citation**

If you use this dataset, please cite the PointWorld paper and the original DROID dataset.

```
@article{huang2026pointworld,
  title={PointWorld: Scaling 3D World Models for In-The-Wild Robotic Manipulation},
  author={Huang, Wenlong and Chao, Yu-Wei and Mousavian, Arsalan and Liu, Ming-Yu and Fox, Dieter and Mo, Kaichun and Li, Fei-Fei},
  journal={arXiv preprint arXiv:2601.03782},
  year={2026}
}
```

