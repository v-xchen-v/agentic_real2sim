"""Lightweight M5 run report. Real/sim video alignment belongs to M6."""
from __future__ import annotations

import html
import numpy as np


def chart(times,values,labels,unit):
    values=np.asarray(values).reshape(len(times),-1)
    indices=np.unique(np.r_[np.arange(0,len(times),max(1,len(times)//1800)),len(times)-1]).astype(int)
    lo=float(values.min());hi=float(values.max());padding=max((hi-lo)*.05,1e-6);lo-=padding;hi+=padding
    colors=['#0369a1','#c2410c','#15803d','#a21caf','#475569','#d97706','#be123c']
    lines=[]
    for i,label in enumerate(labels):
        points=' '.join(f'{55+800*times[j]/max(times[-1],1e-8):.2f},{205-170*(values[j,i]-lo)/(hi-lo):.2f}' for j in indices)
        color=colors[i%len(colors)]
        lines.append(f'<polyline fill="none" stroke="{color}" stroke-width="1.3" points="{points}"><title>{html.escape(label)}</title></polyline>')
    legend=' · '.join(f'<span style="color:{colors[i%len(colors)]}">{html.escape(label)}</span>' for i,label in enumerate(labels))
    return f'<p>{legend}；{html.escape(unit)}</p><svg viewBox="0 0 900 245"><path d="M55 20V205H870" stroke="#888" fill="none"/>'+''.join(lines)+f'<text x="55" y="235">0 → {times[-1]:.3f} 秒；纵轴 {lo:.5g} → {hi:.5g}</text></svg>'


def write_review(root,result,diagnostics,states,mapping):
    rows=''.join(f'<tr><td>{html.escape(o["object_id"])}</td><td>{o["max_origin_elevation_m"]*1000:.3f}</td><td>{o["max_origin_displacement_m"]*1000:.3f}</td><td>{o["final_linear_speed_m_s"]:.6g}</td></tr>' for o in diagnostics['objects'])
    page='''<!doctype html><meta charset="utf-8"><title>CP2-M5 首次动态回放</title><style>
body{font:16px/1.65 system-ui;max-width:1100px;margin:28px auto;padding:0 20px;background:#fafaf9;color:#222}table{border-collapse:collapse}td,th{padding:8px 18px;border:1px solid #ccc}svg{width:100%;background:white}text{font-size:13px}code{background:#eee;padding:2px 5px}</style>'''
    page+='<h1>CP2-M5：首次动态回放</h1>'
    page+=f'<p><strong>{"声明区间完整运行" if result["baseline_complete"] else "运行未完成，已保存有效日志与故障"}</strong>；最后有效时刻 {result["last_valid_time_s"]} 秒；数值诊断：{html.escape(diagnostics["numerical_budget_status"])}。</p>'
    page+='<p><a href="replay_run.json">下游入口</a> · <a href="execution.json">执行报告</a> · <a href="diagnostics.json">接触/误差/物体运动</a> · <a href="observed_robot.json">实测关节对照</a></p>'
    if result['failure']:page+=f'<pre>{html.escape(str(result["failure"]))}</pre>'
    page+='<p>原始 M3 初态、已有机器人、原时间戳动作目标。物体仅初始化一次，后续由 MuJoCo 动力学演化；没有场景位移、抓取优化或物理参数调整。运行完成不等于任务成功或高保真。真实图像精度、硬件型号、物理先验与真实控制器仍未独立验证。</p>'
    page+='<p>本页显示 M5 原始数值结果；real / sim 同步视频、接触/抬升/释放事件解释留给 M6。高度变化可能来自倾倒或推动，不能直接当成抓住。所有曲线显示抽稀，原日志保留每一物理步。</p>'
    page+='<table><tr><th>物体</th><th>最大原点升高 mm</th><th>最大原点位移 mm</th><th>末态线速度 m/s</th></tr>'+rows+'</table>'
    if len(states['time_s']):
        times=states['time_s'];poses=states['object_pose_world_xyz_wxyz'];names=[o['object_id'] for o in diagnostics['objects']]
        if names:page+='<h2>物体原点高度变化</h2>'+chart(times,poses[:,:,2]-poses[0,:,2],names,'m；相对初态')
        addresses=[a['qpos_address'] for a in mapping['arm']];aids=[a['actuator_id'] for a in mapping['arm']]
        page+='<h2>模拟关节 − 当时控制目标</h2>'+chart(times,states['qpos'][:,addresses]-states['ctrl'][:,aids],[a['joint_name'] for a in mapping['arm']],'rad；不是实测误差')
        page+='<h2>全场景最深接触距离</h2>'+chart(times,states['pair_min_distance_m'].min(axis=1),['最小距离'],'m；负值表示穿入')
    page+='<h2>实际出现的接触组</h2><table><tr><th>接触组</th><th>首次 active s</th><th>最深穿入 mm</th><th>最大采样单点法向力 N</th></tr>'
    for p in diagnostics['contacts']:
        force=p['maximum_sampled_single_contact_normal_force_N'];force_text='未知' if force is None else f'{force:.5g}'
        page+=f'<tr><td>{html.escape(" ↔ ".join(p["roles"]))}</td><td>{p["first_active_s"]}</td><td>{-p["minimum_distance_m"]*1000:.4f}</td><td>{force_text}</td></tr>'
    page+='</table><p>Active 表示接触约束已分配，不保证正接触力或稳定抓取；力是每 5 ms 采样的单点值。完整接触索引、坐标系与单位见 contact_catalogue.json。</p>'
    (root/'index.html').write_text(page)
