"""M7 review videos, including provenance display and untouched foreground baseline."""
import shutil
import cv2
import mujoco
import numpy as np
from ..replay_review.render import SourceFrames,Encoder,check_video,composite,set_recorded_state
from ..replay_inputs import check_reference
from ..scene_spec import require
from .model import scene_options,set_background_mode,hide_support


def render_videos(model,states,catalogue,cameras,replay,replay_root,alignment,timeline,events,output,config,colored_root,colored_render,support_id,progress=print):
    (output/'videos').mkdir();(output/'stills').mkdir()
    frames=timeline['frames'];selected={0,len(frames)-1}
    for event in events['events']:selected.add(min(range(len(frames)),key=lambda i:abs(frames[i]['review_time_s']-event['time_s'])))
    variants={mode:{} for mode in ('filled','audit','foreground')};stills=[];data=mujoco.MjData(model)
    for role,cam in cameras.items():
        options=scene_options(role,cameras);w,h=cam['eye_size'];source=alignment['cameras'][role]
        video=check_reference(replay['sources']['prepared'][source['video_source_key']],replay_root)
        decoder=SourceFrames(video,(w,h));encoders={}
        for mode in ('filled','audit'):
            path=output/'videos'/f'{role}_{mode}.mp4'
            encoders[mode]=Encoder(path,1280,424,config['fps'],config['video_crf'])
        try:
            with mujoco.Renderer(model,h,w) as renderer:
                for frame in frames:
                    set_recorded_state(model,data,states,frame['state_index'],catalogue['objects'])
                    match=frame['cameras'][role];real=decoder.get(match['frame_index']) if match['available'] else None
                    for mode in ('filled','audit'):
                        set_background_mode(model,role,mode)
                        renderer.update_scene(data,camera=role,scene_option=options);hide_support(renderer.scene,model,support_id)
                        sim=cv2.cvtColor(renderer.render(),cv2.COLOR_RGB2BGR)
                        combined=composite(real,sim,frame,role,{**config,'panel_width':640,'header_height':64})
                        combined[28:64,640:]=24
                        text='M7: static surface + synthetic fill' if mode=='filled' else 'M7: purple = unobserved/unstable background'
                        cv2.putText(combined,text,(650,43),cv2.FONT_HERSHEY_SIMPLEX,.46,(230,230,230),1,cv2.LINE_AA)
                        encoders[mode].write(combined)
                        if frame['frame_index'] in selected:
                            path=output/'stills'/f'{role}_{mode}_{frame["frame_index"]:06d}.png'
                            require(cv2.imwrite(str(path),combined),'Cannot write background still')
                            if mode=='filled':stills.append({'camera':role,'frame_index':frame['frame_index'],'review_time_s':frame['review_time_s'],'path':str(path.relative_to(output))})
                    if progress and frame['frame_index']%150==0:progress(f'M7 {role}: {frame["frame_index"]+1}/{len(frames)}')
        finally:
            decoder.close()
            for encoder in encoders.values():encoder.close()
        for mode in ('filled','audit'):
            path=output/'videos'/f'{role}_{mode}.mp4'
            variants[mode][role]={'path':str(path.relative_to(output)),'poster':f'stills/{role}_{mode}_000000.png',
                                  'probe':check_video(path,len(frames),1280,424,config['fps'])}
        old=colored_render['videos'][role];target=output/'videos'/f'{role}_foreground.mp4';shutil.copyfile(colored_root/old['path'],target)
        poster=output/'stills'/f'{role}_foreground.png';shutil.copyfile(colored_root/old['poster'],poster)
        variants['foreground'][role]={'path':str(target.relative_to(output)),'poster':str(poster.relative_to(output)),'probe':old['probe']}
    return {'videos':variants['filled'],'variants':variants,'stills':stills,'physics_steps':0,
            'rendered_frames':2*len(frames)*len(cameras),'copied_foreground_frames':len(frames)*len(cameras),
            'representation':'Per-view calibrated metric surface meshes; display-only far carrier where no reliable depth; no fused room or novel-view validation.',
            'transparency':'Original tinted alpha bowl is freshly rendered over background, not cut from old RGB. No physical refraction.',
            'support':'Original finite support collision stays in model; only its raster alpha is hidden in background modes. Foreground mode shows original support.',
            'state_validation':'Every object/TCP pose checked against original M5; no mj_step.',
            'antialiasing':'1280x720 to 640x360 INTER_AREA; MSAA disabled for reproducible transparent rendering.'}
