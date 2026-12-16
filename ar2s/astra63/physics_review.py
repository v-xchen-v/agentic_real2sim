"""Standalone geometry cross-sections drawn from actual source and collision meshes."""
from __future__ import annotations

import html
import json
import numpy as np
import trimesh


def section_svg(source, pieces, normal, origin, axes, title):
    bounds = source.bounds[:,axes]
    center = bounds.mean(axis=0)
    scale = min(660/max(np.ptp(bounds[:,0]),1e-4),340/max(np.ptp(bounds[:,1]),1e-4))
    def project(p):
        x,y = (p[axes]-center)*scale
        return f'{360+x:.2f},{205-y:.2f}'
    def lines(mesh, color, width, opacity=1):
        segments = trimesh.intersections.mesh_plane(mesh, normal, origin)
        return ''.join(f'<polyline points="{project(a)} {project(b)}" fill="none" stroke="{color}" stroke-width="{width}" opacity="{opacity}"/>' for a,b in segments)
    colors = ['#d94801','#238b45','#2171b5','#984ea3']
    contents = ''.join(lines(mesh,colors[i%4],2,.7) for i,(_,mesh) in enumerate(pieces))
    contents = '<g class="collision">'+contents+'</g><g class="source">'+lines(source,'#111',1)+'</g>'
    return f'<figure><figcaption>{html.escape(title)}</figcaption><svg viewBox="0 0 720 410" role="img">{contents}</svg></figure>'


def write_review(output, sources, cells, report, config):
    panels = []
    for key,source in sources.items():
        panels.append(f'<h2>{html.escape(key)}</h2>')
        panels.append(section_svg(source,cells[key],[0,1,0],[0,0,0],[0,2],'纵剖面：黑色 CP1 几何；彩色凸分片实际边界'))
        z = source.bounds[1,2]-.001
        panels.append(section_svg(source,cells[key],[0,0,1],[0,0,z],[0,1],f'距最高点 1 mm 的横剖面，z={z:.4f} m'))
    document = '''<!doctype html><meta charset="utf-8"><title>CP2-M2 碰撞资产检查</title>
+<style>body{font:16px/1.6 system-ui;max-width:1100px;margin:32px auto;padding:0 20px;background:#fafafa;color:#222}figure{display:inline-block;width:47%;margin:1%;background:white}svg{width:100%}figcaption{padding:10px;font-size:14px}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#eee;padding:16px}label{margin-right:20px}</style>
+<h1>CP2-M2 碰撞资产检查</h1><p>从实际 OBJ 截取的剖面，不是实拍，也不是机器人回放。黑线是继承的 CP1 几何；彩线是送给 MuJoCo 的凸分片。碗口应保持空心，碗底应闭合。</p>
+<label><input type="checkbox" checked onchange="document.querySelectorAll('.source').forEach(x=>x.style.display=this.checked?'':'none')">CP1 几何</label>
+<label><input type="checkbox" checked onchange="document.querySelectorAll('.collision').forEach(x=>x.style.display=this.checked?'':'none')">碰撞分片</label>
+'''.replace('\n+','\n')
    document += ''.join(panels)
    summary = {k:v for k,v in report.items() if k not in ('contact_probes',)}
    summary['contact_probes'] = {k:v for k,v in report['contact_probes'].items() if k != 'checks'}
    document += '<h2>验证结果与边界</h2><p>落入试验固定碗，只用于验证碰撞内腔；正式交付中罐和碗均为动态刚体。质量与摩擦未实测，CP1 独立几何验收仍未通过。</p><pre>'+html.escape(json.dumps(summary,ensure_ascii=False,indent=2))+'</pre>'
    document += '<h2>冻结的基线假设</h2><pre>'+html.escape(json.dumps(config,ensure_ascii=False,indent=2))+'</pre>'
    (output/'collision_review.html').write_text(document)
