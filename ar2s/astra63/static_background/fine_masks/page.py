"""Native-resolution old/new mask comparison, with explicit provenance limitations."""
import json
from ..page import write_background_page


def write_pages(output, timeline, events, traces, render, run, report, comparison):
    write_background_page(output, timeline, events, traces, render, run, report)
    path = output / 'index.html'
    s = path.read_text().replace('CP2-M7：局部三维背景＋同一物理回放。',
        'CP2-M7 纯 Astra 精细 mask 候选：局部三维背景＋同一物理回放。')
    s = s.replace('<div class="summary" id="stats"></div>',
        '<div class="summary" id="stats"></div><p><a href="mask_comparison.html">查看原图、旧 mask、新 mask 和背景对照</a></p>')
    path.write_text(s)
    payload = json.dumps(comparison, ensure_ascii=False).replace('<', '\\u003c')
    html = '''<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>CP2-M7：Astra 精细 mask 对照</title><style>
body{font:16px/1.6 system-ui;margin:0;background:#f4f6f7;color:#20303a}main{max-width:1600px;margin:auto;padding:24px}a{color:#075e74}.card{background:white;border:1px solid #dce3e6;padding:20px;margin-top:18px;border-radius:10px}.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}.background{grid-template-columns:repeat(2,minmax(0,1fr))}figure{margin:0}img{width:100%;display:block;cursor:zoom-in}select{font:inherit;margin:8px;padding:5px}figcaption{font-size:14px}pre{white-space:pre-wrap} @media(max-width:850px){.grid{grid-template-columns:1fr}}
</style><main><h1>纯 Astra：粗 mask 与精细 mask 对照</h1>
<p><a href="index.html">动态 real / sim</a> · <a href="comparison.json">量化差异</a> · <a href="README.md">复现与限制</a></p>
<p>同一原图、同一时刻。旧版在640×360上标注并扩张8像素；新版看1280×720原图和放大裁剪，在原图上按不确定性扩张2/4/6像素。点击图像查看原尺寸。Astra多边形仍需审阅，mask变小或覆盖增加不代表更准确。</p>
<section class="card"><label>机位<select id="camera"><option>ext1</option><option>ext2</option></select></label>
<label>原视频帧<select id="frame"></select></label><label>新版显示<select id="layer"><option value="exclusion">实际排除区域（紫色）</option><option value="tight">紧贴物体轮廓（青色）</option><option value="shadows">单独阴影/倒影（黄色）</option><option value="difference">差异：青色=旧遮新保留，橙色=新增排除</option></select></label>
<div class="grid"><figure><a id="sourceLink" target="_blank"><img id="source"></a><figcaption>原始左眼图</figcaption></figure>
<figure><a id="oldLink" target="_blank"><img id="old"></a><figcaption>旧版实际排除区域</figcaption></figure>
<figure><a id="fineLink" target="_blank"><img id="fine"></a><figcaption>新版：可切换物体/阴影/实际排除</figcaption></figure></div><p id="stats"></p></section>
<section class="card"><h2>背景对照</h2><p>此处比较同机位8个时刻共同恢复的背景。来源检查中的紫色为未知/不稳定；填补区域可能失真。</p>
<label>显示<select id="background"><option value="filled">含合成填补</option><option value="audit">来源检查</option></select></label>
<div class="grid background"><figure><a id="oldBackgroundLink" target="_blank"><img id="oldBackground"></a><figcaption>旧 mask 背景</figcaption></figure>
<figure><a id="newBackgroundLink" target="_blank"><img id="newBackground"></a><figcaption>精细 mask 背景候选</figcaption></figure></div><p id="coverage"></p></section>
<p>透明碗排除整个投影区域；全程不可见的背景仍无法恢复真值。本实验保留原M5运动/物理及原深度、时间聚合和填补算法。</p></main>
<script>const D=__DATA__;const $=id=>document.getElementById(id);for(const n of D.frame_indices){const o=document.createElement('option');o.value=n;o.textContent=n;$('frame').append(o);}
function image(id,path){$(id).src=path;$(id+'Link').href=path;}
function update(){const role=$('camera').value;const frame=Number($('frame').value);const c=D.cameras[role];const f=c.frames.find(f=>f.frame_index===frame);image('source',f.images.source);image('old',f.images.old);image('fine',f.images[$('layer').value]);
$('stats').textContent='旧排除 '+(f.old_excluded_fraction*100).toFixed(2)+'% · 新排除 '+(f.new_excluded_fraction*100).toFixed(2)+'% · 旧遮新保留 '+(f.released_fraction*100).toFixed(2)+'% · 新增排除 '+(f.newly_excluded_fraction*100).toFixed(2)+'%（均非准确率）';
image('oldBackground','comparison/'+role+'_old_'+$('background').value+'.png');image('newBackground','background/'+role+'_'+$('background').value+'.png');
$('coverage').textContent='稳定颜色覆盖：旧 '+(c.old_observed_fraction*100).toFixed(2)+'% → 新 '+(c.new_observed_fraction*100).toFixed(2)+'%；有效深度：旧 '+(c.old_metric_depth_fraction*100).toFixed(2)+'% → 新 '+(c.new_metric_depth_fraction*100).toFixed(2)+'%。这些数字不验证分割真值。';}
for(const id of ['camera','frame','layer','background'])$(id).onchange=update;update();window.maskComparison={update,data:D};</script></html>'''
    (output / 'mask_comparison.html').write_text(html.replace('__DATA__', payload))
