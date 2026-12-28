"""Local review page for the DROID sample. Resolve evidence relative to the report."""
from html import escape
import json
import os
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
SECTIONS = {
    'observations': ('CP1', '从双机位实拍到场景包', '复算选帧、场景规格、尺寸与修形判定，核对已有建模和导出记录。'),
    'cp2/m1': ('CP2', '还原原动作', '关注投影、控制时钟和第一次回放。这个样例预期罐子侧倒。'),
    'masks': ('M7+', '从精细背景到运动观测', '标注绑定历史粗背景。本段使用同一条录制的原始标注，未接入新生成的粗包。'),
    'scan': ('CP3', '从摩擦扫描到候选选择', '用已有五档扫描和十个候选重新做决策。没有重新请求搜索提案。'),
    'fixed': ('复演', '独立回放 c008', '沿用历史 M8 输入和已选位移。单独验证物理轨迹与交付视频。'),
}
STYLE = """
*{box-sizing:border-box}body{margin:0;color:#172f3b;background:#f2f5f5;font:16px/1.55 system-ui,sans-serif}
header{background:#123342;color:#fff;padding:34px 0 24px}header p{color:#c6dce2}main,.wrap{width:min(1120px,92%);margin:auto}
h1,h2,h3,p{margin:0 0 10px}h1{font-size:clamp(24px,4vw,38px)}h2{font-size:22px}h3{font-size:18px}
header a,header strong{color:#8befd9}a{color:#065d78;text-decoration-thickness:1px;text-underline-offset:3px}
nav{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px}nav a{color:#fff;padding:5px 12px;border:1px solid #60828d;border-radius:20px;text-decoration:none}
section{margin:32px 0 15px}section p,.muted{color:#4b6571}article{border:1px solid #dce5e7;border-radius:12px;margin:0 0 12px;padding:20px;background:white;break-inside:avoid}
.top{display:flex;justify-content:space-between;align-items:baseline;gap:10px;flex-wrap:wrap}
b,.ok{color:#096956}.status{font-weight:600;font-size:14px}.failed{border-color:#c25635;background:#fff9f6}.err{color:#a03216}
table{border-collapse:collapse;width:100%;table-layout:fixed;font-size:14px}
td,th{border-bottom:1px solid #e4ecee;padding:5px;text-align:left;vertical-align:top}th{font-weight:500;color:#516570}
.grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,42%);align-items:center;gap:22px}
img{display:block;border-radius:5px;width:100%;max-height:260px;object-fit:contain;background:#ecf1f2}
small,summary,figcaption{color:#536f79;font-size:13px}summary{cursor:pointer;padding-top:10px}figure{margin:0}figcaption{margin-top:6px}
body{overflow-wrap:anywhere}.links{margin-top:8px;font-size:14px}.links a{display:block;margin-bottom:4px}
.review{margin-top:12px;font-size:15px}.delta{background:#ffebdd;color:#8f3117}
@media(max-width:780px){.grid{grid-template-columns:100%}article{padding:14px}.top{gap:0}td,th{padding:4px 2px}}
"""


def write_page(out, report):
    def url(name):
        return quote(os.path.relpath(ROOT/name, out))

    def link(name, text):
        if not (ROOT/name).is_file():
            return '<span class="err">缺少 '+escape(name)+'</span>'
        return f'<a href="{url(name)}">{escape(text)}</a>'

    def display(value):
        if isinstance(value, bool):
            return '是' if value else '否'
        if isinstance(value, str):
            return escape(value)
        return escape(json.dumps(value, ensure_ascii=False))

    rows = report['stages']
    failures = [r for r in rows if r['errors']]
    count = f"{len(rows)-len(failures)} / {len(rows)}"
    mode = {'quick': '快速回归', 'rebuild': '离线物理回归', 'inspect': '复查已有产物'}[report['mode']]
    status = '通过' if report['passed'] else '出现差异'
    nav, parts = [], []
    for i, row in enumerate(rows, 1):
        key = row['key']
        if key in SECTIONS:
            short, title, subtitle = SECTIONS[key]
            nav.append(f'<a href="#s{i}">{short}</a>')
            parts.append(f'<section id="s{i}"><h2>{short}　{title}</h2><p>{subtitle}</p></section>')
        ok = not row['errors']
        status_text = '<b>符合基线</b>' if ok else '<span class="err">需要检查</span>'
        source = '本次重建' if report['mode'] == 'rebuild' else '指定实验'
        if row['source'] == 'fixture':
            source = '冻结样例'
        errors = ''.join(f'<p class="err">{escape(e)}</p>' for e in row['errors'])
        cells = []
        for label, expected in row['expected'].items():
            measured = row['actual'].get(label, '—')
            cls = 'delta' if measured != expected else ''
            cells.append(f'<tr class="{cls}"><td>{escape(label)}</td><td>{display(expected)}</td><td>{display(measured)}</td></tr>')
        image = ''
        if row['image'] and (ROOT/row['image'][0]).is_file():
            path = url(row['image'][0])
            image = f'<figure><a href="{path}"><img src="{path}" alt="{escape(row["title"])}"></a><figcaption>{source} · 点击放大</figcaption></figure>'
        comparison = ''
        if row.get('comparison'):
            header, *data = row['comparison']
            head = ''.join(f'<th>{escape(h)}</th>' for h in header)
            body = ''.join('<tr>'+''.join(f'<td>{display(x)}</td>' for x in record)+'</tr>' for record in data)
            comparison = f'<details open><summary>对照数据</summary><table><tr>{head}</tr>{body}</table></details>'
        links = ''.join(link(path, label+' · '+path) for label, field in [('输入','inputs'), ('输出','output')] for path in row[field])
        viewer = ''.join(link(path, '打开阶段审阅页 ↗') for path in row['viewer'])
        parts.append(f"""<article id="r{i}" class="{'okrow' if ok else 'failed'}">
<div class="top"><h3>{i:02d}　{escape(row['title'])}</h3><div class="status">{source}　{status_text}</div></div>
{errors}<div class="{'grid' if image else ''}"><div>
<table><thead><tr><th>检查项</th><th>预期</th><th>实测或记录值</th></tr></thead><tbody>{''.join(cells)}</tbody></table>
<p class="review"><b>人看什么　</b>{escape(row['question'])}</p>{viewer}{comparison}
<details><summary>输入与输出 · {escape(key)}</summary><div class="links">{links}</div></details>
</div>{image}</div></article>""")
    if failures:
        nav.insert(0, f'<a href="#r{rows.index(failures[0])+1}">首个差异 ↓</a>')
    problems = ''.join(f'<p>{escape(e)}</p>' for e in report['errors'])
    page = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>DROID · 罐子入碗 · {mode}</title><style>{STYLE}</style>
<header><div class="wrap">DROID　 /　 RPL 32cba90c　 /　 {mode}　 /　 检查版本 {escape(report['check_revision'])}
<h1>罐子入碗　<strong>{count}</strong>　{status}</h1>
<p>用同一条录制检查每次改动。只核对列出的行为和产物，视觉质量与真实物理精度未签收。</p>
{problems}<a href="result.json">查看机器报告</a><nav>{''.join(nav)}</nav></div></header>
<main>{''.join(parts)}<p><a href="#">返回顶部 ↑</a></p></main></html>"""
    (out/'index.html').write_text(page, encoding='utf-8')
