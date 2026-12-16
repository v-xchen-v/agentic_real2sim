"""Render frozen M5 states and encode synchronized real/sim composites; no mj_step."""
from pathlib import Path
import json
import subprocess
import tempfile

import cv2
import mujoco
import numpy as np

from ..replay_inputs import check_reference
from ..scene_spec import require


def set_recorded_state(model,data,states,index,objects):
    mujoco.mj_resetData(model,data)
    for key in ('qpos','qvel','act','ctrl'):getattr(data,key)[:]=states[key][index]
    data.time=float(states['time_s'][index]);mujoco.mj_fwdPosition(model,data)
    for j,name in enumerate(objects):
        body=data.body(name);expected=states['object_pose_world_xyz_wxyz'][index,j]
        require(np.allclose(body.xpos,expected[:3],rtol=0,atol=1e-8) and abs(float(np.dot(body.xquat,expected[3:])))>1-1e-8,'Render object pose differs from M5 log')
    require(np.allclose(data.site('robot_tcp').xpos,states['tcp_pose_world_xyz_wxyz'][index,:3],rtol=0,atol=1e-8),'Render TCP differs from M5 log')


class SourceFrames:
    def __init__(self,path,eye_size):
        self.capture=cv2.VideoCapture(str(path));require(self.capture.isOpened(),'Cannot open real video')
        self.index=-1;self.last=None;self.width,self.height=eye_size

    def get(self,index):
        require(index>=self.index,'Real decoder must advance monotonically')
        while self.index<index:
            ok,frame=self.capture.read();require(ok,'Real source ended before declared frame')
            require(frame.shape==(self.height,2*self.width,3),'Unexpected SBS dimensions')
            self.index+=1;self.last=frame[:,:self.width].copy()
        require(self.last is not None,'Missing real frame');return self.last

    def close(self):self.capture.release()


class Encoder:
    def __init__(self,path,width,height,fps,crf):
        self.log=tempfile.TemporaryFile()
        self.args=['ffmpeg','-hide_banner','-loglevel','error','-y','-f','rawvideo','-pix_fmt','bgr24',
                   '-s',f'{width}x{height}','-r',str(fps),'-i','pipe:0','-an','-c:v','libx264','-preset','fast',
                   '-crf',str(crf),'-threads','1','-pix_fmt','yuv420p','-map_metadata','-1','-fflags','+bitexact',
                   '-flags:v','+bitexact','-movflags','+faststart',str(path)]
        self.process=subprocess.Popen(self.args,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=self.log)
        self.width=width;self.height=height;self.count=0

    def write(self,frame):
        require(frame.shape==(self.height,self.width,3) and frame.dtype==np.uint8,'Invalid encoded frame')
        self.process.stdin.write(frame.tobytes());self.count+=1

    def close(self):
        try:
            if not self.process.stdin.closed:self.process.stdin.close()
            code=self.process.wait();self.log.seek(0);error=self.log.read().decode(errors='replace')
            require(code==0,'Video encoder failed: '+error)
        finally:self.log.close()


def check_video(path,frames,width,height,fps):
    result=subprocess.run(['ffprobe','-v','error','-count_frames','-select_streams','v:0','-show_entries',
                           'stream=codec_name,width,height,avg_frame_rate,nb_read_frames,duration,pix_fmt','-of','json',str(path)],check=True,capture_output=True,text=True)
    streams=json.loads(result.stdout)['streams'];require(len(streams)==1,'Expected one composite video stream')
    s=streams[0];rate=[int(x) for x in s['avg_frame_rate'].split('/')]
    require(s['codec_name']=='h264' and s['width']==width and s['height']==height and int(s['nb_read_frames'])==frames
            and abs(rate[0]/rate[1]-fps)<1e-9 and abs(float(s['duration'])-frames/fps)<.002,'Encoded video does not match timeline')
    return s


def composite(real,sim,frame,role,config):
    width=config['panel_width'];height=round(sim.shape[0]*width/sim.shape[1]);header=config['header_height']
    require(height%2==0,'Panel height must be even for yuv420p')
    image=np.full((height+header,2*width,3),24,np.uint8);match=frame['cameras'][role]
    if real is not None:image[header:,:width]=cv2.resize(real,(width,height),interpolation=cv2.INTER_AREA)
    else:
        cv2.putText(image,'NO REAL FRAME IN COVERAGE',(22,header+height//2),cv2.FONT_HERSHEY_SIMPLEX,.65,(180,180,255),1,cv2.LINE_AA)
    image[header:,width:]=cv2.resize(sim,(width,height),interpolation=cv2.INTER_AREA)
    def label(text,x,y,color=(230,230,230)):cv2.putText(image,text,(x,y),cv2.FONT_HERSHEY_SIMPLEX,.46,color,1,cv2.LINE_AA)
    label(f'REAL {role} | review={frame["review_time_s"]:.3f}s',10,20)
    if match['available']:
        label(f'src f={match["frame_index"]} capture={match["capture_time_s"]:.3f}s delta(real-sim)={match["real_minus_sim_ms"]:+.1f}ms',10,43)
    else:label(match['reason'],10,43,(180,180,255))
    label(f'SIM {role} | M5 state={frame["state_index"]} t={frame["sim_time_s"]:.4f}s',width+10,20)
    label('Recorded physics state | simplified materials | no reconstructed background',width+10,43)
    return image


def render_videos(model,states,catalogue,cameras,replay,replay_root,alignment,timeline,events,output,config,progress=print):
    video_dir=output/'videos';video_dir.mkdir();still_dir=output/'stills';still_dir.mkdir()
    frames=timeline['frames'];selected={0,len(frames)-1}
    for event in events['events']:selected.add(min(range(len(frames)),key=lambda i:abs(frames[i]['review_time_s']-event['time_s'])))
    opts=mujoco.MjvOption();opts.geomgroup[:]=[1,1,1,0,0,0];opts.sitegroup[:]=0
    data=mujoco.MjData(model);videos={};stills=[]
    for role,camera in cameras.items():
        w,h=camera['eye_size'];source=alignment['cameras'][role]
        video=check_reference(replay['sources']['prepared'][source['video_source_key']],replay_root)
        decoder=SourceFrames(video,(w,h));panel_h=round(h*config['panel_width']/w);width=config['panel_width']*2;height=panel_h+config['header_height']
        destination=video_dir/(role+'_real_sim.mp4');encoder=Encoder(destination,width,height,config['fps'],config['video_crf'])
        try:
            with mujoco.Renderer(model,h,w) as renderer:
                for frame in frames:
                    set_recorded_state(model,data,states,frame['state_index'],catalogue['objects'])
                    renderer.update_scene(data,camera=role,scene_option=opts);sim=cv2.cvtColor(renderer.render(),cv2.COLOR_RGB2BGR)
                    match=frame['cameras'][role];real=decoder.get(match['frame_index']) if match['available'] else None
                    combined=composite(real,sim,frame,role,config);encoder.write(combined)
                    if frame['frame_index'] in selected:
                        path=still_dir/f'{role}_{frame["frame_index"]:06d}.png'
                        require(cv2.imwrite(str(path),combined),'Cannot save evidence still')
                        stills.append({'camera':role,'frame_index':frame['frame_index'],'review_time_s':frame['review_time_s'],'path':str(path.relative_to(output))})
                    if progress and (frame['frame_index']%100==0 or frame['frame_index']==len(frames)-1):progress(f'M6 {role}: {frame["frame_index"]+1}/{len(frames)} frames')
        finally:
            decoder.close();encoder.close()
        probe=check_video(destination,len(frames),width,height,config['fps'])
        videos[role]={'path':str(destination.relative_to(output)),'probe':probe,'poster':f'stills/{role}_000000.png'}
    return {'videos':videos,'stills':stills,'rendered_frames':len(frames)*len(cameras),'physics_steps':0,
            'renderer':'MuJoCo original native camera at 1280x720, then equal real/sim panel resize; original M3 uniform object colors and robot materials, collision meshes hidden.',
            'state_validation':'Every rendered object/TCP position checked against selected M5 state; wxyz orientation agreement checked. mj_fwdPosition only, no dynamics rollout.',
            'codec':'libx264, yuv420p, single encoder thread, no audio, MP4 faststart',
            'ffmpeg_version':subprocess.run(['ffmpeg','-version'],capture_output=True,text=True,check=True).stdout.splitlines()[0]}
