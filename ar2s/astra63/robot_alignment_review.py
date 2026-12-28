"""Local, self-contained robot-to-camera review page. Cyan = labels, yellow = projection."""
import shutil

import cv2
import numpy as np

from .checkpoint_contract import local_file
from .scene_spec import require


def outline(image, reference, projected):
    out = image.copy()
    for mask, color in ((reference, (255, 237, 0)), (projected, (0, 226, 255))):
        curves, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(out, curves, -1, color, 1)
    return out


def write_frame(work, item, image, ref, sim, ref_grip, sim_grip):
    full = outline(image, ref, sim)
    grip = outline(image, ref_grip, sim_grip)
    x, y, w, h = cv2.boundingRect((ref_grip | sim_grip).astype(np.uint8))
    # Fit both masks without clipping the more distant one or changing aspect ratio.
    size = max(w, h, 96) + 32
    left, top = x + (w-size)//2, y + (h-size)//2
    inset = np.full((size, size, 3), (34, 28, 21), np.uint8)
    x0, y0 = max(0, left), max(0, top)
    crop = grip[y0:top+size, x0:left+size]
    inset[y0-top:y0-top+len(crop), x0-left:x0-left+crop.shape[1]] = crop
    identity = f"{item['camera']}_{item['video_frame']:06d}.png"
    panel = np.hstack((image, full, cv2.resize(inset, (360, 360), interpolation=cv2.INTER_NEAREST)))
    require(cv2.imwrite(str(work/identity), panel), 'Cannot save alignment comparison')
    return identity


def number(value, digits=2):
    return '—' if value is None else f'{value:.{digits}f}'


def write_page(work, report, original, root):
    views = report['views']
    cards = []
    for v in sorted(views, key=lambda v: (v['video_frame'], v['camera'])):
        g = v['gripper'] or {}
        label = f"{v['camera']} · 第 {v['video_frame']} 帧"
        timing = f"{v['capture_time_s']:.3f} s · H5 行 {v['observed_h5_row']} · {v['state_midpoint_minus_capture_ms']:+.1f} ms"
        if v['initial_nearest_state_approximation']:
            timing += ' · 初态近似'
        cards.append(f"""<article><h3>{label} <small>{timing}</small></h3>
<div class="panels"><span>实拍左眼</span><span>机器人整体</span><span>夹爪局部</span></div>
<a href="{v['image']}"><img loading="lazy" src="{v['image']}" alt="{label} 的实拍、轮廓与夹爪"></a>
<p>整体 IoU <b>{number(v['robot']['iou'],3)}</b>　边界距离 <b>{number(v['robot']['boundary_px'])} px</b>\u3000\u3000
夹爪 IoU <b>{number(g.get('iou'),3)}</b>　夹爪中心偏差 <b>{number(g.get('centroid_px'))} px</b></p></article>""")

    archive = []
    for v in original:
        path = local_file(root, v['images']['overlay'])
        name = f"m4_{v['camera']}_{v['video_frame']:06d}.png"
        shutil.copyfile(path, work/name)
        archive.append(f'<figure><figcaption>{v["camera"]} · 第 {v["video_frame"]} 帧</figcaption>'
                       f'<a href="{name}"><img loading="lazy" src="{name}" alt="M4 叠加图"></a></figure>')

    def metric(label, part, key, unit=''):
        stat = report['summary'][part][key]
        return (f'<div>{label}<strong>{number(stat["mean"], 3 if key=="iou" else 2)}{unit}</strong>'
                f'<small>{stat["count"]} / {len(views)} 组</small></div>')

    page = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>CP2 · 机器人与相机对齐</title><style>
body{{margin:0 auto;padding:24px;max-width:1350px;background:#eef3f6;color:#102f41;font:16px/1.55 system-ui}}
header,article,details{{background:white;border-radius:12px;padding:18px 24px;margin-bottom:18px}}
h1,h3,figure,p{{margin:8px 0}}small{{font-weight:400;color:#51687a}}a{{color:#126797}}img{{width:100%;display:block}}
.summary,.panels,.archive{{display:grid;gap:8px;grid-template-columns:repeat(2,1fr)}}
.summary div{{background:#eaf5f5;padding:12px}}strong{{font-size:26px;display:block}}
.panels{{grid-template-columns:640fr 640fr 360fr;gap:0;background:#132e3e;color:white;text-align:center;font-size:14px}}
summary{{cursor:pointer;font-weight:bold}}.key{{background:#132e3e;color:white;padding:8px 14px;border-radius:5px}}
@media(min-width:800px){{.summary{{grid-template-columns:repeat(4,1fr)}}}}@media(max-width:700px){{body,article,header{{padding:8px}}}}
</style><header><small>CP2　 /　 M4 预检之后　 /　 M5 动力学回放之前</small>
<h1>实拍与机器人投影重合吗？</h1>
<p>仅供诊断 · 独立对齐精度尚未验证。实拍轮廓来自保存的粗标注，含线缆等部件。模型使用实测关节状态，未模拟真实遮挡。</p>
<div class="summary">{metric('整体 IoU','robot','iou')}{metric('整体边界距离','robot','boundary_px',' px')}
{metric('夹爪 IoU','gripper','iou')}{metric('夹爪中心偏差','gripper','centroid_px',' px')}</div>
<p>各视图等权均值，按 640 × 360 计。边界距离为双向最近边界平均距离，中心取可见掩膜质心。缺少标注或无法计算时显示 —。</p>
<p>时间差为观测状态读取中点减去画面采集时间。点击任意图片查看原图。<a href="robot_alignment.json">逐帧数据</a></p></header>
<details><summary>查看 M4 原始黄色轮廓叠加图 · {len(original)} 组</summary>
<p>沿用 M4 原采样时刻。下方量化另按实拍标注的帧号逐帧匹配。</p><div class="archive">{''.join(archive)}</div></details>
<p class="key"><b style="color:#00edff">━ 实拍粗标注</b>　　 <b style="color:#ffe200">━ MuJoCo 投影</b>　　同一帧、同一机位</p>
{''.join(cards)}</html>"""
    (work/'index.html').write_text(page, encoding='utf-8')
