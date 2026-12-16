"""Display frame mapping, explicitly independent of source MP4 container FPS."""
import numpy as np

from ..replay_timing import video_frame_at
from ..scene_spec import require


def validate_config(config):
    require(config.get('schema_version')=='ar2s.astra63.replay_review_config.v1','Unsupported review config')
    for key in ('fps','panel_width','header_height','evidence_stride_steps'):
        require(type(config[key]) is int and config[key]>0,'Invalid integer: '+key)
    require(config['fps']<=60 and config['panel_width']%2==0 and config['header_height']%2==0,'Unsupported video dimensions/rate')
    require(type(config['video_crf']) is int and 0<=config['video_crf']<=40,'Invalid video CRF')
    for key in ('real_pair_tolerance_ms','normal_force_min_N','lift_clearance_m','sustained_duration_s','relative_hold_drift_m','final_rest_duration_s','rest_linear_speed_m_s','rest_angular_speed_rad_s'):
        require(np.isfinite(config[key]) and config[key]>0,'Invalid review criterion: '+key)
    require(0<config['tip_angle_deg']<180,'Invalid tip angle')
    require(0<=config['gripper_open_command_norm']<config['gripper_closed_command_norm']<=1,'Invalid gripper thresholds')


def nearest_index(times,t):
    require(len(times)>0 and times[0]<=t<=times[-1],'Query outside saved state coverage')
    i=int(np.searchsorted(times,t));choices=[max(0,i-1),min(i,len(times)-1)]
    # Floating-point ulps must not change the stated earlier-on-ties convention.
    a,b=choices
    return a if abs(float(times[a])-t)<=abs(float(times[b])-t)+1e-12 else b


def build_timeline(states,alignment,config):
    times=states['time_s'];require(len(times)>0 and times[0]==0 and np.all(np.diff(times)>0),'No valid monotonic run coverage')
    end=float(times[-1]);fps=config['fps'];grid=np.arange(int(np.floor(end*fps))+1)/fps
    if end-grid[-1]>1e-10:grid=np.r_[grid,end]
    else:grid[-1]=end
    frames=[]
    for i,t in enumerate(grid):
        si=nearest_index(times,float(t));views={}
        for role,source in alignment['cameras'].items():
            match=video_frame_at(source['frames'],float(t),config['real_pair_tolerance_ms'])
            if match is None:
                rows=source['frames'];reason='outside_real_coverage' if not rows or t<rows[0]['capture_time_s'] or t>rows[-1]['capture_time_s'] else 'pair_tolerance_exceeded'
                views[role]={'available':False,'reason':reason}
            else:
                views[role]={'available':True,**match,'real_minus_sim_ms':float((match['capture_time_s']-times[si])*1000)}
        frames.append({'frame_index':i,'presentation_time_s':i/fps,'review_time_s':float(t),'state_index':si,'sim_time_s':float(times[si]),
                       'sim_minus_review_ms':float((times[si]-t)*1000),'cameras':views})
    stats={role:{'real_coverage_s':[source['frames'][0]['capture_time_s'],source['frames'][-1]['capture_time_s']],
                 'paired_display_frames':sum(f['cameras'][role]['available'] for f in frames),
                 'missing_display_frames':sum(not f['cameras'][role]['available'] for f in frames),
                 'max_abs_real_minus_sim_ms':max((abs(f['cameras'][role]['real_minus_sim_ms']) for f in frames if f['cameras'][role]['available']),default=None)} for role,source in alignment['cameras'].items()}
    return {'schema_version':'ar2s.astra63.replay_review_timeline.v1','fps':fps,'frames':frames,'camera_summary':stats,
            'valid_sim_coverage_s':[0.,end],'presentation_duration_s':len(frames)/fps,
            'max_abs_sim_minus_review_ms':max(abs(f['sim_minus_review_ms']) for f in frames),
            'policy':'Common review grid, with exact terminal-state anchor appended if off-grid. Offline nearest real capture within its coverage/tolerance (may precede or follow review time); nearest saved sim tick. Repeated source frames are explicitly indexed. Missing real data is a blank panel, never endpoint extrapolation. One composite MP4 per camera locks real/sim playback; encoded presentation time is not a source capture timestamp.'}
