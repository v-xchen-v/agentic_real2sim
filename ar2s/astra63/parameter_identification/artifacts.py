"""M8 publication, content validation and explicit deterministic restoration."""
import shutil
import tempfile
from pathlib import Path
from ..astra_client import write_json
from ..checkpoint_contract import load_json,local_file
from ..replay_inputs import check_reference,reference
from ..scene_spec import require,sha256
from ..dynamic_replay.bundle import load_replay_run
from ..replay_review.render import check_video
from .bundle import SCHEMA,build
from .review import render,observation_page


def validate(path,verify_sources=True):
    root=path.resolve().parent;m=load_json(path);require(m['schema_version']==SCHEMA,'Unsupported M8 bundle')
    names=[a['path'] for a in m['assets']];require(len(names)==len(set(names)),'Duplicate M8 asset')
    for key in ('config.json','identification_report.json','real_motion.json','real_observations/observations.json','search_history.json','run.json'):require(key in names,'Missing required M8 evidence')
    for item in m['assets']:
        p=local_file(root,item['path']);require(p.stat().st_size==item['bytes'] and sha256(p)==item['sha256'],'Changed M8 artifact: '+item['path'])
    report=load_json(root/'identification_report.json');require(m['status']==report['status'] and not m['independent_physical_acceptance'],'Invalid identification summary')
    require(report['physics_rollouts']==len(report['candidates'])<=load_json(root/'config.json')['max_rollouts'],'Experimental budget exceeded')
    if m.get('viewer'):
        videos=load_json(root/'render.json')['videos']
        for record in videos.values():check_video(root/record['path'],616,1920,424,30)
    if verify_sources:
        baseline=check_reference(m['sources']['baseline_run'],root);original,_,_=load_replay_run(baseline);require(original['episode_uuid']==m['episode_uuid'],'Episode identity changed')
        if m['sources'].get('background_review'):check_reference(m['sources']['background_review'],root)
    return m


def seal_review(root,background_path):
    path=root/'identification.json';manifest=load_json(path)
    render(path,background_path,root);observation_page(root)
    manifest['sources']['background_review']=reference(background_path.resolve(),root.resolve());manifest['viewer']='index.html';manifest['observation_viewer']='observations.html'
    manifest['assets']=[{'path':str(p.relative_to(root)),'bytes':p.stat().st_size,'sha256':sha256(p)} for p in sorted(root.rglob('*')) if p.is_file() and p!=path]
    write_json(path,manifest);validate(path);return manifest


def publish(source,output,background_path):
    source=source.resolve();output=output.resolve();m=validate(source)
    require(not output.exists() and not output.is_relative_to(source.parent),'Use a fresh independent publication directory')
    refs={k:check_reference(v,source.parent) for k,v in m['sources'].items()}
    output.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(prefix='.cp2-m8-publish-',dir=output.parent) as tmp:
        work=Path(tmp)/'bundle';shutil.copytree(source.parent,work);m['sources']={k:reference(v,output) for k,v in refs.items()};write_json(work/'identification.json',m)
        # Review reads source references while still in the temporary directory.
        interim={**m,'sources':{k:reference(v,work) for k,v in refs.items()}};write_json(work/'identification.json',interim)
        sealed=seal_review(work,background_path)
        sealed['sources']={**m['sources'],'background_review':reference(background_path.resolve(),output)};write_json(work/'identification.json',sealed);work.rename(output)
    validate(output/'identification.json');return sealed


def restore_cache(path):
    path=path.resolve();root=path.parent;stored=load_json(path)
    require(stored['schema_version']==SCHEMA,'Unsupported M8 bundle')
    baseline=check_reference(stored['sources']['baseline_run'],root)
    # Full restore deliberately repeats the frozen physical experiments, never a model call.
    with tempfile.TemporaryDirectory(prefix='.cp2-m8-restore-',dir=root.parent) as tmp:
        dest=Path(tmp)/'bundle';build(baseline,root/'real_observations/observations.json',dest,root/'config.json')
        if stored.get('viewer'):seal_review(dest,check_reference(stored['sources']['background_review'],root))
        copies=[]
        for item in stored['assets']:
            source=local_file(dest,item['path']);require(source.stat().st_size==item['bytes'] and sha256(source)==item['sha256'],'Rebuilt M8 differs: '+item['path'])
            rel=Path(item['path']);target=(root/rel).resolve();require(not rel.is_absolute() and '..' not in rel.parts and target.is_relative_to(root),'Unsafe restore path')
            if target.exists():require(sha256(target)==item['sha256'],'Refusing to overwrite modified artifact')
            else:copies.append((source,target))
        for source,target in copies:target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
    validate(path);return len(copies)
