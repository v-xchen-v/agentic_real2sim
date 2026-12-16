"""Extend the existing exact-frame viewer with background/coverage/foreground modes."""
import html
from ..replay_review.page import write_page


def write_background_page(output,timeline,events,traces,render,run,report):
    write_page(output,timeline,events,traces,render,run)
    p=output/'index.html';s=p.read_text()
    s=s.replace('原始场景与物理参数','原物理参数与保存状态，M7 只增加静态视觉背景')
    s=s.replace('href="replay_review.json"','href="background_package.json"')
    s=s.replace('<label>机位 <select id="camera"></select></label>',
        '<label>机位 <select id="camera"></select></label><label>显示 <select id="backgroundMode"><option value="filled">背景合成（含合成补全）</option><option value="audit">背景来源检查（紫色为未知/不稳定）</option><option value="foreground">原彩色前景＋有限物理支撑</option></select></label>')
    s=s.replace("function closestTime(t)","let backgroundMode='filled';function selectedVideo(cam){return D.render.variants[backgroundMode][cam];}\nfunction closestTime(t)")
    s=s.replace('D.render.videos[role]','selectedVideo(role)').replace('D.render.videos[next]','selectedVideo(next)')
    s=s.replace('async function loadCamera(next){', "async function loadCamera(next){const cacheKey=backgroundMode+':'+next;")
    for method in ('has','get','set'):
        s=s.replace('mediaURLs.'+method+'(next','mediaURLs.'+method+'(cacheKey')
    s=s.replace('window.reviewController={',"$('backgroundMode').onchange=event=>{backgroundMode=event.target.value;loadCamera(role);};\nwindow.reviewController={getMode:()=>backgroundMode,")
    introduction='<section class="card"><h2>M7：静态背景的覆盖与限制</h2><p>背景默认不可交互。这里重建了两机位可观测的米制表面；每个机位使用自己的表面，尚未融合为完整房间，未验证新视角。没有可靠深度的像素只放在远处显示载体上，不当作三维测量。</p><p>紫色区域表示背景始终被遮挡、观测不足或颜色不稳定。合成模式使用 OpenCV 图像修补，属于视觉假设；来源检查模式显示这些缺口。原罐、碗和机械臂先从真实背景中移除，再根据同一 M5 状态绘制仿真前景。</p><p>背景几何与原假设支撑可能存在偏差；原物理支撑没有扩大。透明碗重新渲染，但仍只是 alpha 近似。前景分割、背景外观和遮挡仍待独立视觉验收。</p><p><a href="background_report.json">重建与覆盖报告</a> · <a href="physics_invariants.json">物理不变量</a> · <a href="README.md">复现说明</a></p>'
    for role,r in report['cameras'].items():
        introduction+=f'<h3>{html.escape(role)}</h3><p>有稳定观测的背景：{r["observed_fraction"]:.1%}；有可靠双目深度：{r["metric_depth_fraction"]:.1%}；表面三角面：{r["mesh"]["triangles"]:,}。</p><div class="stills">'
        for kind,label in [('filled','含修补的背景'),('audit','可观测背景与未知区域'),('depth_preview','有效深度（黑色为缺失）'),('mask_sheet','Astra 前景排除区域（紫色）')]:
            path=f'background/{role}_{kind}.png'
            introduction+=f'<figure><a href="{path}" target="_blank"><img src="{path}" alt="{label}" loading="lazy"></a><figcaption>{label}</figcaption></figure>'
        introduction+='</div>'
    introduction+='</section>'
    s=s.replace('<section class="card"><h2>结果与诊断边界</h2>',introduction+'<section class="card"><h2>结果与诊断边界</h2>')
    s=s.replace('href="config.json">诊断条件','href="config.json">背景构建配置')
    s=s.replace('<div class="summary" id="stats"></div>','<div class="summary" id="stats"></div><p>CP2-M7：局部三维背景＋同一物理回放。补全区域存在涂抹和边界伪影，视觉验收待完成；可切换来源检查查看紫色未知区。</p>')
    p.write_text(s)
