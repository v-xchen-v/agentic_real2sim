"""M8 publication, content validation and explicit deterministic restoration."""
import shutil
import tempfile
from os.path import relpath
from pathlib import Path
from ..astra_client import write_json
from ..checkpoint_contract import load_json,local_file
from ..replay_inputs import check_reference,reference
from ..scene_spec import require,sha256
from ..dynamic_replay.bundle import load_replay_run
from ..replay_review.render import check_video
from .bundle import SCHEMA, build, check_scan
from .review import render,observation_page
from .working_friction import FILENAME, check_assets, read_handoff, write_manifest


def validate(path, verify_sources=True, *, source_root=None):
    root=path.resolve().parent;m=load_json(path);require(m['schema_version']==SCHEMA,'Unsupported M8 bundle')
    names=[a['path'] for a in m['assets']]
    for key in ('config.json','identification_report.json','real_motion.json','real_observations/observations.json','search_history.json','run.json'):require(key in names,'Missing required M8 evidence')
    check_assets(root, m)
    if 'working_friction' in m or (root / FILENAME).exists():
        read_handoff(root, m)
    report=load_json(root/'identification_report.json');require(m['status']==report['status'] and not m['independent_physical_acceptance'],'Invalid identification summary')
    require(report['physics_rollouts']==len(report['candidates'])<=load_json(root/'config.json')['max_rollouts'],'Experimental budget exceeded')
    if m.get('viewer'):
        videos=load_json(root/'render.json')['videos']
        for record in videos.values():check_video(local_file(root,record['path']),616,1920,424,30)
    if verify_sources:
        # Published references are relative to the final directory, even while staging.
        base = source_root or root
        baseline = check_reference(m['sources']['baseline_run'], base)
        original, _, _ = load_replay_run(baseline)
        require(original['episode_uuid'] == m['episode_uuid'], 'Episode identity changed')
        if m['sources'].get('background_review'):
            check_reference(m['sources']['background_review'], base)
    return m


def _relative_sources(sources, origin, dest):
    # Moving a bundle only changes paths. Never replace the original digests.
    return {key: {**ref, 'path': relpath(origin / ref['path'], dest)} for key, ref in sources.items()}


def seal_review(root, background_path, *, output=None):
    path = root / 'identification.json'
    manifest = load_json(path)
    render(path, background_path, root)
    observation_page(root)
    # Both the inherited viewer and the friction panel link to this local guide.
    if not (root / 'README.md').exists():
        shutil.copyfile(Path(__file__).with_name('publication.md.in'), root / 'README.md')
    base = output or root
    manifest['sources'] = _relative_sources(manifest['sources'], root, base)
    manifest['sources']['background_review'] = reference(background_path.resolve(), base)
    manifest.update(viewer='index.html', observation_viewer='observations.html')
    # Publishing adds review files. Keep the scan's original digests for validation.
    scanned = {item['path'] for item in manifest['assets']}
    manifest['assets'].extend(reference(p, root) for p in sorted(root.rglob('*'))
                              if p.is_file() and p not in (path, root / FILENAME)
                              and str(p.relative_to(root)) not in scanned)
    write_manifest(root, manifest)
    validate(path, source_root=base)
    return manifest


def publish(source, output, background_path, *, inputs=None):
    source, output = source.resolve(), output.resolve()
    if inputs:
        require(background_path.resolve() == inputs.background, 'Unexpected publication background')
        upstream = check_scan(inputs, source)
        inputs.output(output, source.parent, *upstream.cp2_dirs)
        # Publication copies the whole scan, including files outside its inventory.
        for path in source.parent.rglob('*'):
            if path.is_symlink():
                require(path.resolve().is_relative_to(source.parent), f'Escaping scan member: {path}')
    m = validate(source)
    if 'background_review' in m['sources']:
        require(check_reference(m['sources']['background_review'], source.parent) == background_path.resolve(),
                'Publication background differs from scan')
    require(not output.exists() and not output.is_relative_to(source.parent),'Use a fresh independent publication directory')
    output.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(prefix='.cp2-m8-publish-',dir=output.parent) as tmp:
        work = Path(tmp) / 'bundle'
        shutil.copytree(source.parent, work, ignore=shutil.ignore_patterns(FILENAME))
        # Rendering reads temporary references. Bind the handoff only after finalizing paths.
        m['sources'] = _relative_sources(m['sources'], source.parent, work)
        write_json(work / 'identification.json', m)
        sealed = seal_review(work, background_path, output=output)
        work.rename(output)
    return sealed


def restore_cache(path):
    path=path.resolve();root=path.parent;stored=load_json(path)
    require(stored['schema_version']==SCHEMA,'Unsupported M8 bundle')
    if 'working_friction' in stored or (root / FILENAME).exists():
        read_handoff(root, stored)  # Check the tracked metadata before any cache repair.
    baseline=check_reference(stored['sources']['baseline_run'],root)
    # Full restore deliberately repeats the frozen physical experiments, never a model call.
    with tempfile.TemporaryDirectory(prefix='.cp2-m8-restore-',dir=root.parent) as tmp:
        dest = Path(tmp)/'bundle'
        kwargs = {}
        if 'background_review' in stored['sources']:
            kwargs['background_path'] = check_reference(stored['sources']['background_review'], root)
        build(baseline, root/'real_observations/observations.json', dest, root/'config.json', **kwargs)
        if stored.get('viewer'):
            seal_review(dest, kwargs['background_path'])
        copies=[]
        for item in stored['assets']:
            rel=Path(item['path']);target=(root/rel).resolve();require(not rel.is_absolute() and '..' not in rel.parts and target.is_relative_to(root),'Unsafe restore path')
            source = local_file(dest, item['path'])
            if item['path'] == 'run.json' and 'working_friction' not in stored and target.exists():
                # Only pre-handoff bundles need this compatibility check. Never rewrite provenance.
                original, rebuilt = load_json(target), load_json(source)
                old, new = original['source_code'], rebuilt['source_code']
                changed = {name for name in old.keys() | new.keys() if old.get(name) != new.get(name)}
                require(changed <= {'artifacts.py', 'bundle.py', 'working_friction.py', '__main__.py', 'observations.py'} and
                        {**rebuilt, 'source_code': old} == original,
                        'Rebuilt M8 run metadata differs')
                source = target
            require(source.stat().st_size==item['bytes'] and sha256(source)==item['sha256'],'Rebuilt M8 differs: '+item['path'])
            if target.exists():require(sha256(target)==item['sha256'],'Refusing to overwrite modified artifact')
            else:copies.append((source,target))
        for source,target in copies:target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
    validate(path);return len(copies)
