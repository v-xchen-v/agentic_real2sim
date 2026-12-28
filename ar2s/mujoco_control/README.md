# MuJoCo 控制台

直接加载 Real2Sim 导出的物理场景。可以用键盘手动操作，也可以让 GPT 根据每一步的实测结果决定下一步。两种方式控制同一个 MuJoCo 实例，均只在仿真中执行。

## 启动

在仓库根目录使用 [CP2 环境](../../scripts/astra_sample.md)，渲染依赖见 [requirements-cp2-render.txt](../astra63/requirements-cp2-render.txt)。网页使用 Python 标准库提供服务，需要 OpenCV 和 requests。Linux 无显示器时使用 EGL。

```bash
export MUJOCO_GL=egl PYOPENGL_PLATFORM=egl

# 已有完整实验输出时，直接传入实验目录
python -m ar2s.mujoco_control --scene outputs/r13.1-independent-2YdT1tch

# 也可单独加载已导出的物理模型
python -m ar2s.mujoco_control --scene /path/to/scene.mjb
```

两条启动命令任选一条。本地实验路径仅作示例。打开 [http://127.0.0.1:35556/](http://127.0.0.1:35556/)，可用 `--port` 换端口。远程开发时将该端口转发到本机，用 localhost 或 127.0.0.1 访问。一个进程共享一个场景，多个标签页也会看到相同的仿真状态。

如果只有仓库里的 DROID 样例，先按[样例说明](../../scripts/astra_sample.md)准备完整 CP1 输入，再用新目录生成 CP2。只需构建一次，这条路径无模型调用。

```bash
export MUJOCO_GL=egl PYOPENGL_PLATFORM=egl
python scripts/astra_sample.py cp2 outputs/my_cp2
python -m ar2s.mujoco_control --scene outputs/my_cp2
```

### 怎么选择资产

| `--scene` 输入 | 物理场景 | 自动背景 |
|---|---|---|
| 完整实验目录 | 优先读 `search/alignment_package.json` 指向的选中候选，否则读 CP2 场景 | 优先 `fine/background_package.json`，其次 `cp2/m7/background_package.json` |
| CP2 输出目录 | `m3/scene.xml` | `m7/background_package.json` |
| `alignment_package.json` 或 `sim_scene.json` | 清单中的 `loadable_scene` 或 `scene` | 需要显式指定背景 |
| `scene.mjb` 或 `scene.xml` | MJB 可独立加载，XML 要保留引用的网格和材质文件 | 需要显式指定背景 |

当前支持 Astra 导出的 **Panda + Robotiq 2F-85** 场景，依赖命名关节、执行器、`robot_tcp` 和 `cp2_initial`，网页使用 `ext1`、`ext2` 两台标定相机。其他机器人需要适配控制映射和运动学。MJB 建议使用导出时的 MuJoCo 版本，当前样例使用 3.5.0。

### 静态背景

- 默认 `--background auto`。目录中发现背景包时初始显示真实桌面和环境，按 **B** 切换，按 **V** 切换机位。未发现背景包时仍可操作仿真。
- `--background off` 跳过背景和外观资产的加载。只拿到物理模型，或背景文件缺失时可以这样启动。
- `--background /path/to/background_package.json` 显式选用同一场景的 M7 粗背景或精细背景。保留清单引用的 M3 场景、M6、彩色外观、背景网格和纹理等文件。检测到残缺或不匹配的包会报错，避免把不相干的桌面叠进场景。

背景来自每台相机对应的 M7 静态几何和纹理。渲染副本跟随当前机械臂、罐和碗的位姿，并同步选中候选的桌面偏移。开启背景时只在画面中隐藏原来的纯色支撑面，物理桌面继续参与碰撞。按 B 关闭时保留已经加载的彩色物体。切换机位或背景都不会推进仿真。

## 手动控制

| 按键 | 动作 |
|---|---|
| W / S、A / D、Q / E | 沿世界 X、Y、Z 轴正向 / 负向移动目标，每次 20 mm |
| 1–7，随后 ← / → | 选择关节，目标角度减 / 加 5° |
| O / C | 打开 / 闭合夹爪 |
| H | 保持控制目标并推进 0.5 秒 |
| R | 恢复初始关键帧并静置 0.5 秒 |
| V / B / F | 切换相机 / 切换背景 / 刷新状态 |

页面显示每个动作结束后的快照。等待输入或等待 GPT 时仿真暂停。运动命令用 0.2 秒逐步改变执行器目标，再保持 0.3 秒，让物理引擎计算运动和接触。位置跟踪误差、重力和接触都可能使实测值偏离目标。局部逆运动学没有做路径避障。

## 录制视频和动作记录

在画面下方选择录制方式。

- **随 GPT 任务录制**　先勾选，再在当前页面提交任务。任务开始后自动录制，结束、手动停止任务或达到调用上限后保留约两秒尾帧，再生成下载链接。
- **开始录制**　适合键盘操作或连续演示多个任务。点「停止录制」生成文件。停止录制不会停止 GPT，停止 GPT 也不会结束手动开启的录制。

录制结束后，点击**下载视频**和**下载记录 TXT**。请在刷新、关页或开始下一次录制前保存。视频由浏览器在本机生成，按浏览器支持的格式输出 MP4 或 WebM，无音频。无需共享桌面。录制时请保持页面在前台。

视频显示当前机位、仿真时间、在本页提交的任务文字和最新工具摘要。长任务文字每四秒翻页。切换相机和静态背景也会反映在视频中。视频按网页的实际节奏保留模型等待时间和每步结束后的画面，动作内部的 MuJoCo 子步没有单独渲染。中途开始只录后面的内容。

TXT 按录制经过时间保存任务原文、逐步摘要、结束状态和模型答复，方便搜索和复盘。如下为一条示例记录。

```text
00:42  10  close_gripper()  末端 [450.4, 82.1, 39.2] mm  ·  指垫 15.2 mm
```

## 让 GPT 根据反馈操作

默认仅开启手动控制。加 `--model` 后网页会出现任务框，按「开始任务」才发出模型请求。下面的命令使用本机项目配置的 Responses API 服务，模型名由服务提供。

```bash
python -m ar2s.mujoco_control --scene outputs/r13.1-independent-2YdT1tch \
  --model gpt-6.3-astra --base-url http://127.0.0.1:4142/v1 --max-calls 100
```

首次尝试可先按 R，再提交下面的任务。

> 将夹爪末端上移 20 mm 一次。比较初始和实际高度，只有升高至少 18 mm 才闭合夹爪一次。否则停止。最后报告实测变化。

```text
任务 + 初始观测 → GPT 决策 ── 返回文字 → 结束
                    │
                 一个工具
                    ↓
          参数与限位检查 → 执行或拒绝
                    ↓
       工具结果 + 最新观测 → GPT 再决策
```

- 每轮最多执行一个工具。超出运动限制会返回错误和未移动时的观测，GPT 可以减小步长。网页点开每条工具记录可看完整的实测状态。记录仅保存在当前服务的最近一次任务中。
- 预算按模型请求计数，包含最后的文字答复。每个任务默认最多 100 次。启动时可用 `--max-calls` 设置 1 到 100 之间的上限，网页可为单次任务调低预算。达到上限后保留最后一次工具结果。模型返回文字、用户停止或请求失败也会结束。模型自行结束并不证明物理任务成功。
- 运行时手动动作锁定，仍可查看和切换画面。停止会丢弃尚未返回的模型动作，已经执行的动作保留，已经发出的模型请求可能产生费用。
- 默认只发送任务、数值观测和工具历史。加 `--vision` 后还会每轮发送一张当前仿真 JPEG，沿用任务开始时选择的机位和背景。启用前请确认允许发送这些画面。切换网页视图不会改变正在执行的任务的视觉输入。
- 服务端访问 `<base-url>/responses`，自定义服务可通过 `ASTRA_API_KEY` 认证。使用 `--base-url https://api.openai.com/v1` 时读取 `OPENAI_API_KEY`，并选用支持 [function calling](https://developers.openai.com/api/docs/guides/function-calling/) 的可用模型。密钥留在服务端。

本机 c009 场景的一次实测中，GPT 使用数值观测，第一轮调用 `move_ee(0, 0, 20)`，实际 Z 从 380.886 升到 400.514 mm。第二轮根据升高 19.628 mm 的结果调用 `close_gripper()`，指垫中心距从 98.530 缩至 15.178 mm。第三轮返回文字并结束。这验证了反馈控制链路，未验证自主抓取。

## Python 和 HTTP 接口

```python
from ar2s.mujoco_control import Simulation

sim = Simulation("outputs/my_cp2")
before = sim.observe()
after = sim.move_ee(0, 0, 20)
print("实测上移 mm", after["tcp_mm"][2] - before["tcp_mm"][2])
print(sim.get_object_pose("beverage_can"))
sim.reset()
```

| GPT 工具与 Python 方法 | 含义 |
|---|---|
| `observe()` | 实际时间、末端位置和姿态、关节角、指垫中心距、夹爪目标以及各物体位姿 |
| `move_ee(dx, dy, dz)` | 世界坐标系下的末端目标增量，单位 mm，向量长度最大 50 mm，保持目标姿态 |
| `rotate_joint(joint_id, angle)` | 关节编号 1–7，带符号的目标增量，最大 ±15° |
| `open_gripper()` / `close_gripper()` | 设置夹爪目标并测量执行结果，指垫中心距不代表已经抓牢 |
| `get_object_pose(object_id)` | 从 `observe()["objects"]` 选择 ID。返回世界系下的刚体原点坐标和 `quaternion_wxyz`。原点可能在底部 |
| `reset()` | 恢复初态并静置，返回此时的观测 |

`observe` 和 `get_object_pose` 不推进时间。所有运动工具返回执行后的观测。网页额外提供 `hold`，它仅供手动使用。GPT 的七个函数定义与分发见 [tools.py](tools.py)，模型与工具结果的多轮交互见 [agent.py](agent.py)。Python 直接构造的实例和另一个进程里的网页各自独立。要控制已打开的网页，请使用 HTTP。

```bash
curl http://127.0.0.1:35556/state
curl -H 'Content-Type: application/json' -d '{"name":"move_ee","arguments":{"dx":0,"dy":0,"dz":20}}' \
  http://127.0.0.1:35556/step
```

`GET /frame.jpg?camera=ext1&background=1` 读取背景开启的画面，省略 background 时使用加载状态。向 `POST /agent` 发送 JSON 对象 `{"goal":"读取罐子的位置并报告","max_calls":3}` 可启动任务。轮询 `GET /state` 查看 `agent.status` 和 `agent.events`。向 `POST /stop` 发送 `{}` 停止。仅在本机使用控制台。

## 回归测试

```bash
# 用 Git 中的机器人和 M1 初态构建临时模型，无需历史输出和模型服务
python -m unittest discover -s tests -p 'test_mujoco_control.py' -v

# 再用真实导出目录测试双机位背景开关、画面跟随和物理状态一致性
MUJOCO_CONTROL_SCENE=outputs/my_cp2 \
  python -m unittest discover -s tests -p 'test_mujoco_control.py' -v
```
