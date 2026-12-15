"""Build an offline real/sim HTML viewer from existing CP1-M6 evidence."""
import argparse
import base64
from pathlib import Path

import cv2
import numpy as np

from .astra_client import write_json
from .checkpoint_contract import load_json, local_file, verify_inventory
from .scene_spec import require, sha256


def build(package_path, output):
    package_path, output = package_path.resolve(), output.resolve()
    require(not output.exists(), 'Viewer output exists; use a fresh directory')
    root = package_path.parent
    package = load_json(package_path)
    verify_inventory(package, root)
    report_path = root/'validation_report.json'
    report = load_json(report_path)
    require(report['success'] and report['package_manifest_sha256'] == sha256(package_path), 'Missing/mismatched M6 verification')
    panel_index = load_json(local_file(root, package['evidence']['m5_image_inputs']))
    label = {o['id']:o['label'] for o in load_json(local_file(root,package['evidence']['scene_spec']))['objects']}
    views, provenance, overview_rows = [], [], []
    output.mkdir(parents=True)
    for image in package['observations']:
        role = image['camera_role']
        real_path = local_file(root,image['path'])
        # These are fresh M6 verification renders, not old M4 previews.
        sim_path = local_file(root, str(Path(report['inspection']).parent/'renders'/f'appearance_{role}.png'))
        real, sim = cv2.imread(str(real_path)), cv2.imread(str(sim_path))
        require(real is not None and sim is not None and real.shape == sim.shape, 'Invalid real/sim images')
        height,width = real.shape[:2]
        regions = [{'id':'full','label':'全景','xyxy':[0,0,width,height]}]
        for obj in package['objects']:
            match = next(p for p in panel_index if p.get('object_id') == obj['object_id'] and p['camera_role'] == role
                         and p['kind'] in {'neutral_geometry_comparison','object_comparison'})
            box = match['source_crop_xyxy']
            x0,y0,x1,y1 = box
            require(0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height, 'Invalid crop bounds')
            regions.append({'id':obj['object_id'],'label':label.get(obj['object_id'],obj['object_id']),'xyxy':box})
        boxes = np.array([r['xyxy'] for r in regions[1:]])
        task = [max(0,int(boxes[:,0].min())-25),max(0,int(boxes[:,1].min())-25),
                min(width,int(boxes[:,2].max())+25),min(height,int(boxes[:,3].max())+25)]
        regions.insert(0,{'id':'task','label':'任务区域','xyxy':task})
        def encoded(path):
            return 'data:image/png;base64,'+base64.b64encode(path.read_bytes()).decode()
        views.append({'role':role,'observation_id':image['observation_id'],'regions':regions,
                      'real':encoded(real_path),'sim':encoded(sim_path),'size':[width,height]})
        provenance.append({'camera_role':role,'observation_id':image['observation_id'],
            'real':{'path':image['path'],'sha256':sha256(real_path)},
            'sim':{'path':str(sim_path.relative_to(root)),'sha256':sha256(sim_path)},'regions':regions})
        x0,y0,x1,y1 = task
        pair = []
        for title,frame in ((role.upper()+' / REAL',real),(role.upper()+' / SIM (BLENDER)',sim)):
            crop = frame[y0:y1,x0:x1]
            crop = cv2.resize(crop,(720,round(crop.shape[0]*720/crop.shape[1])),interpolation=cv2.INTER_NEAREST)
            crop = cv2.copyMakeBorder(crop,40,0,0,0,cv2.BORDER_CONSTANT,value=(245,245,245))
            cv2.putText(crop,title,(12,27),cv2.FONT_HERSHEY_SIMPLEX,.7,(30,30,30),1)
            pair.append(crop)
        overview_rows.append(np.hstack(pair))
    overview = np.vstack(overview_rows)
    require(cv2.imwrite(str(output/'overview.jpg'),overview,[cv2.IMWRITE_JPEG_QUALITY,94]),'Cannot write comparison overview')
    data = {'episode':package['episode_uuid'],'target':package['target'],'views':views,
            'acceptance':report['acceptance'],
            'dimensions':[{'label':label.get(o['object_id'],o['object_id']),'parameters':o['parameters']} for o in package['objects']]}
    import json
    # Prevent any evidence text from terminating the embedded JSON script element.
    embedded = json.dumps(data,ensure_ascii=False,allow_nan=False).replace('<','\\u003c')
    template = Path(__file__).with_suffix('.html').read_text()
    (output/'index.html').write_text(template.replace('__VIEWER_DATA__',embedded))
    write_json(output/'viewer_manifest.json',{'module':'CP1-M6 result viewer','model_calls':0,'rerendered':False,
        'package_sha256':sha256(package_path),'validation_report_sha256':sha256(report_path),
        'source_views':provenance,'pixel_policy':'Same crop in real/sim; no registration, warping, color correction or background compositing',
        'artifacts':{name:sha256(output/name) for name in ('index.html','overview.jpg')}})
    print(output/'index.html')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package',type=Path,default=Path('samples/droid_one_rpl/cp1_m6_checkpoint/scene_package.json'))
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    build(args.package,args.output)


if __name__ == '__main__':
    main()
