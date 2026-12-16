"""Build a portable, illustrated demo from saved artifacts; no model/physics calls."""
from pathlib import Path
import base64
import hashlib
import html
import json
import shutil
import subprocess
import zipfile
import cv2
import numpy as np
from PIL import Image,ImageDraw,ImageFont

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
S=ROOT/'samples/droid_one_rpl'
A=HERE/'assets'
FONT='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
BOLD='/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'
SOURCES={}

def source(rel):
 p=S/rel
 assert p.is_file(),p
 SOURCES[str(p.relative_to(ROOT))]=hashlib.sha256(p.read_bytes()).hexdigest()
 return p

def load(rel):return json.loads(source(rel).read_text())
def im(rel):return Image.open(source(rel)).convert('RGB')
def font(n,bold=False):return ImageFont.truetype(BOLD if bold else FONT,n)
def text(img,xy,s,size=24,color='#142e3d',bold=False):ImageDraw.Draw(img).text(xy,s,font=font(size,bold),fill=color)
def fit(img,size):
 img=img.copy();img.thumbnail(size,Image.Resampling.LANCZOS)
 out=Image.new('RGB',size,'#eef2f2');out.paste(img,((size[0]-img.width)//2,(size[1]-img.height)//2));return out

def panels(left,right,labels,out):
 img=Image.new('RGB',(1280,408),'#132b3a');img.paste(fit(left,(640,360)),(0,48));img.paste(fit(right,(640,360)),(640,48))
 for x,label in zip((18,658),labels):text(img,(x,8),label,23,'#ffffff',True)
 img.save(A/out,quality=91)
 return img

def frame(path,n):
 cap=cv2.VideoCapture(str(path));assert cap.isOpened()
 cap.set(cv2.CAP_PROP_POS_FRAMES,n);ok,bgr=cap.read();cap.release();assert ok
 return Image.fromarray(cv2.cvtColor(bgr,cv2.COLOR_BGR2RGB))

def figure(images):
 # Self-contained SVG: thumbnails embedded so it can also be sent as one file.
 def label(x,y,s,size=26,color='#142e3d',weight=400):
  return f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{color}">{html.escape(s)}</text>'
 out=['<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1320" viewBox="0 0 1920 1320"><defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#20857c"/></marker></defs><rect width="1920" height="1320" fill="#f5f4ef"/><g font-family="Noto Sans CJK SC, Noto Sans CJK JP, sans-serif">']
 out+=[label(64,78,'Astra × Agentic Real2Sim',48,weight=700),label(64,125,'一个 DROID 样例：从双机位观测，到罐子入碗的物理回放',30),label(64,182,'CP1 · 建立初始三维场景',25,'#087f8c',700)]
 titles=['整理真实观测','Astra 理解与估尺','Astra 方案 + Blender','MuJoCo 装配与回放','静态背景与首次基线','参数辨识 + Astra 闭环']
 subs=[['双机位双目视频 + 已有标定','机器人状态/命令 → 对齐观测包'],['识别罐、碗、支撑关系与任务','多时刻估计尺寸，保留未知项'],['参数化网格 + 实拍取色','双视角渲染、检查并局部修形'],['接入已有 Panda + Robotiq 模型','加碰撞/质量/惯量，回放原命令'],['Astra 标轮廓；程序重建背景','仅显示，不改变原回放物理'],['先扫描摩擦，再固定工作参数','Astra 基于历史平移场景再回放']]
 for i in range(6):
  x=64+(i%3)*608;y=210 if i<3 else 750
  out.append(f'<rect x="{x}" y="{y}" width="568" height="365" rx="20" fill="white" stroke="#d7e2df" stroke-width="2"/>')
  out.append(f'<circle cx="{x+38}" cy="{y+40}" r="22" fill="#087f8c"/>')
  out.append(label(x+31,y+49,str(i+1),25,'white',700));out.append(label(x+74,y+49,titles[i],28,weight=700))
  raw=base64.b64encode((A/images[i]).read_bytes()).decode()
  out.append(f'<image x="{x+20}" y="{y+76}" width="528" height="180" preserveAspectRatio="xMidYMid meet" href="data:image/jpeg;base64,{raw}"/>')
  for j,line in enumerate(subs[i]):out.append(label(x+24,y+298+j*38,line,24))
 for y in (392,932):
  for x in (640,1248):out.append(f'<path d="M{x} {y}h24" stroke="#20857c" stroke-width="3" marker-end="url(#arrow)"/>')
 out.append('<path d="M1564 583V636H348V730" fill="none" stroke="#20857c" stroke-width="3" marker-end="url(#arrow)"/>')
 out+=[label(720,625,'输出：带尺寸、初始位姿和标定相机的场景',23,'#087f8c'),label(64,708,'CP2 · 首次回放与背景',25,'#087f8c',700),label(1280,708,'CP3 · 反馈校正',25,'#b96834',700)]
 out.append('<path d="M1564 1124V1192H348V1128" fill="none" stroke="#20857c" stroke-width="3" stroke-dasharray="8 5" marker-end="url(#arrow)"/>')
 out.append('<rect x="610" y="1169" width="700" height="46" fill="#f5f4ef"/>')
 out+=[label(634,1200,'固定机器人命令；平移罐、碗和支撑，再从头回放',24,'#087f8c',700),label(64,1265,'本例 c008：稳定夹持 8.72 秒，释放后静止在碗内。',27,weight=700),label(64,1302,'单条样例的仿真结果；几何、质量和摩擦仍含建模假设。静态视觉背景不参与碰撞。',23,'#586c75')]
 out.append('</g></svg>');(A/'pipeline.svg').write_text(''.join(out))


def build():
 A.mkdir(exist_ok=True)
 selection=load('cp2_m9_grasp_alignment/selected_alignment.json');assert selection['candidate_id']=='c008','Update story explicitly before showcasing a different candidate'
 render=load('cp2_m9_grasp_alignment/render.json');assert render['selected_candidate']=='c008'
 header=Image.new('RGB',(1280,48),'#132b3a');text(header,(20,7),'REAL · 真实机器人',24,'#ffffff',True);text(header,(660,7),'SIM · MuJoCo 回放（c008）',24,'#ffffff',True);header.save(A/'video_header.png')
 videos={}
 for role in ('ext1','ext2'):
  src=source('cp2_m9_grasp_alignment/'+render['videos'][role]['path']);assert hashlib.sha256(src.read_bytes()).hexdigest()==render['video_sha256'][role]
  dest=A/f'final_{role}.mp4'
  subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-i',str(src),'-i',str(A/'video_header.png'),'-filter_complex','[0:v]split=2[a][b];[a]crop=640:360:0:64[l];[b]crop=640:360:1280:64[r];[l][r]hstack=inputs=2,pad=1280:408:0:48:color=0x132b3a[body];[body][1:v]overlay=0:0:repeatlast=1[v]','-map','[v]','-frames:v','616','-an','-c:v','libx264','-preset','fast','-crf','20','-threads','2','-pix_fmt','yuv420p','-movflags','+faststart',str(dest)],check=True)
  frame(dest,360).save(A/f'poster_{role}.jpg',quality=92)
  probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-select_streams','v:0','-show_entries','stream=width,height,nb_read_frames,avg_frame_rate,duration','-of','json',str(dest)]))['streams'][0]
  assert (probe['width'],probe['height'],probe['nb_read_frames'])==(1280,408,'616')
  videos[role]={'file':dest.name,'sha256':hashlib.sha256(dest.read_bytes()).hexdigest(),'probe':probe,'source_sha256':hashlib.sha256(src.read_bytes()).hexdigest()}
 raw1=im('cp1_m1_observations/previews/ext1_000000_left.jpg');raw2=im('cp1_m1_observations/previews/ext2_000000_left.jpg')
 panels(raw1,raw2,['输入：外部机位 1 · 左眼','输入：外部机位 2 · 左眼'],'01_observations.jpg')
 estimate=Image.new('RGB',(1280,720),'#edf3f0');estimate.paste(fit(raw1,(920,600)),(0,65))
 for i,(line,size,b) in enumerate([('Astra 尺寸候选',29,True),('罐高 10.4 cm',29,False),('罐外径 5.7 cm',29,False),('碗外径 19.8 cm',29,False),('8 个时刻 → 筛选/中位数',20,False),('碗高/内腔：建模假设',20,False),('以上不是实测尺寸',20,False)]):text(estimate,(925,100+i*70),line,size,bold=b)
 estimate.save(A/'02_measurements.jpg',quality=91)
 panels(im('cp1_m5_refinement/round_01/evidence/ext1_real.jpg'),im('cp1_m5_refinement/round_01/evidence/ext1_render.jpg'),['初始真实画面','Blender 场景：彩色罐 + 带内腔的碗'],'03_modeling.jpg')
 first_render=load('cp2_m6_textured_review/render.json')
 first_frame=frame(source('cp2_m6_textured_review/'+first_render['videos']['ext1']['path']),360)
 panels(first_frame.crop((0,64,640,424)),first_frame.crop((640,64,1280,424)),['真实动作：已经拿起','首次回放：未稳定抓起'],'04_replay.jpg')
 panels(im('cp2_m7_static_background_fine_masks/background/ext1_filled.png'),im('cp2_m7_static_background_fine_masks/background/ext1_depth_preview.png'),['静态背景颜色（含修补）','程序计算的背景深度预览'],'05_background.jpg')
 src=source('cp2_m9_grasp_alignment/videos/ext1.mp4');f=frame(src,360)
 panels(f.crop((640,64,1280,424)),f.crop((1280,64,1920,424)),['零偏移：工作摩擦保持不变','Astra 调整场景后：c008'],'06_feedback.jpg')
 figure([f'{i:02d}_{name}.jpg' for i,name in enumerate(['observations','measurements','modeling','replay','background','feedback'],1)])
 records=['source_data/source_manifest.json','cp1_m2_scene_spec/scene_spec.json','cp1_m3_measurements/measurements.json','cp1_m5_refinement/refinement_report.json','cp2_m8_parameter_identification/working_friction.json','cp2_m9_grasp_alignment/alignment_report.json','cp2_m9_grasp_alignment/selection_revision.json','cp2_m9_grasp_alignment/candidates/c008/evaluation.json']
 for rel in records:source(rel)
 (HERE/'sources.json').write_text(json.dumps({'selected_candidate':'c008','source_files':SOURCES,'videos':videos,'transformation':'Crop only the real and c008 panels from existing synchronized videos; remove the diagnostic baseline panel; replace headers. Preserve all 616 frames, original missing-real-frame displays and source timing; no interpolation, retiming or simulation.',
  'sample_replay_duration_s':20.475,'video_duration_s':616/30,'new_model_calls':0,'new_physics_rollouts':0,'stage_images':'Derived from actual saved sample artifacts; labels are explanatory, not new annotations.'},ensure_ascii=False,indent=2)+'\n')
 print('Built videos, stage images, standalone SVG and source manifest.',flush=True)


def package():
 target=HERE/'astra-real2sim-demo.zip'
 with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
  for name in ['index.html','README.md','sources.json','build.py','render_figure.cjs','check_browser.cjs','verification.json']:
   p=HERE/name
   if p.exists():
    if name=='index.html':
     page=p.read_text().replace('<a href="astra-real2sim-demo.zip" download>下载完整介绍包</a>','')
     z.writestr('astra-real2sim-demo/'+name,page)
    else:z.write(p,'astra-real2sim-demo/'+name)
  for p in sorted(A.iterdir()):
   if p.is_file():z.write(p,'astra-real2sim-demo/assets/'+p.name)
 print('Share package:',target)

if __name__=='__main__':
 import sys
 if '--figure-only' in sys.argv:
  figure([f'{i:02d}_{name}.jpg' for i,name in enumerate(['observations','measurements','modeling','replay','background','feedback'],1)])
 elif '--package' in sys.argv:package()
 else:build()
