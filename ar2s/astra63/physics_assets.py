"""CP2-M2 optional physics assets: profile cells, explicit assumptions and probes."""
from __future__ import annotations

import argparse
import copy
from pathlib import Path
import platform
import re
import shutil
import tempfile

import mujoco
import numpy as np
import scipy
import trimesh

from .astra_client import write_json
from .checkpoint_contract import load_json, local_file, rigid_transform
from .measurements import checksum_directory
from .physics_geometry import convex_cells, export_obj, inertia_from_mesh, load_mesh, verify_profile_mesh
from .physics_probes import check_compiled_scene, contact_probes, drop_probe
from .physics_review import write_review
from .physics_xml import scene_xml
from .replay_inputs import check_reference, load_replay_inputs, reference
from .scene_spec import require, sha256

SCHEMA = 'ar2s.astra63.physics_assets.v1'
CONFIG = Path(__file__).with_name('physics_baseline.json')


def validate_config(config, ids):
    require(config['schema_version'] == 'ar2s.astra63.physics_config.v1'
            and config['collision_method'] == 'profile_convex_cells', 'Unsupported physics configuration')
    require(set(config['objects']) == set(ids), 'Physics configuration object scope mismatch')
    n = config['angular_segments']
    require(type(n) is int and 16 <= n <= 192 and n%4 == 0, 'Invalid angular segments')
    require(np.isfinite(config['max_radial_chord_error_m']) and 0 < config['max_radial_chord_error_m'] <= .001,
            'Invalid chord error budget')
    for obj in [*config['objects'].values(), config['support']]:
        for name, param in obj.items():
            require(name in ('mass','friction') and all(param.get(k) for k in ('unit','source','uncertainty','rationale')),
                    'Physical parameter requires explicit source, uncertainty and rationale')
            require(param['source'] in ('modeling_assumption','repo_default','measured'), 'Unknown parameter source')
            if param['source'] == 'measured':require(bool(param.get('evidence')), 'Measured parameter needs evidence')
            v = np.asarray(param['value'],float)
            if name == 'mass':
                require(v.shape == () and np.isfinite(v) and v > 0 and param['unit'] == 'kg', 'Invalid mass')
            else:
                require(v.shape == (3,) and np.isfinite(v).all() and np.all(v >= 0)
                        and param['unit'] == ['dimensionless','m','m'], 'Invalid friction components/units')
        require('friction' in obj, 'Missing friction')
    require(all(set(o) == {'mass','friction'} for o in config['objects'].values()), 'Missing object mass/friction')
    require(set(config['support']) == {'friction'}, 'Support is fixed; no arbitrary mass')
    probe = config['probe']
    require(set(probe) == {'sphere_radius_m','timestep_s','drop_duration_s','drop_start_gap_m',
                          'rest_height_tolerance_m','rest_speed_tolerance_m_s'}, 'Invalid probe configuration')
    require(all(np.isfinite(v) and v > 0 for v in probe.values())
            and probe['timestep_s'] <= .002 and probe['drop_duration_s'] >= .5
            and probe['drop_duration_s']/probe['timestep_s'] <= 20000,
            'Invalid probe values/duration')
    solver = config['contact_solver']
    solref, solimp = np.asarray(solver['solref']), np.asarray(solver['solimp'])
    require(solref.shape == (2,) and np.isfinite(solref).all() and solref[0] >= 2*probe['timestep_s']
            and solref[1] > 0 and solimp.shape == (5,) and np.isfinite(solimp).all()
            and 0 < solimp[0] <= solimp[1] < 1 and solimp[2] > 0 and 0 < solimp[3] < 1 and solimp[4] >= 1
            and type(solver['multiccd']) is bool and solver.get('source') and solver.get('rationale'),
            'Invalid/undocumented contact solver')
    return config


def build(replay_path, config_path, output):
    replay_path, config_path, output = (p.resolve() for p in (replay_path,config_path,output))
    require(not output.exists(), 'Physics output exists; use a fresh directory')
    replay,_ = load_replay_inputs(replay_path)
    cp1_path = check_reference(replay['sources']['cp1_package'],replay_path.parent)
    cp1 = load_json(cp1_path)
    require(not output.is_relative_to(replay_path.parent) and not output.is_relative_to(cp1_path.parent), 'Output inside input bundle')
    prepared = check_reference(replay['sources']['prepared']['trajectory.h5'],replay_path.parent).parent
    require(not output.is_relative_to(prepared), 'Output inside prepared input')
    require(cp1['units'] == 'metres', 'Physics requires metre geometry')
    plans = load_json(local_file(cp1_path.parent,cp1['evidence']['build_plan']))['objects']
    ids = [o['object_id'] for o in cp1['objects']]
    require(len(ids) == len(set(ids)) and all(re.fullmatch(r'[A-Za-z0-9_]+',x) for x in ids), 'Invalid object identifiers')
    require(set(ids) == {o['object_id'] for o in plans} and len(plans) == len(ids), 'Profile plan scope mismatch')
    config = validate_config(load_json(config_path),ids)
    require(sum(o['geometry']=='open_bowl' for o in cp1['objects']) == 1
            and sum(o['geometry']=='closed_revolution' for o in cp1['objects']) == 1,
            'First M2 probe contract requires one bowl and one closed revolution object')
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.cp2-m2-',dir=output.parent) as temp:
        work = Path(temp)/'bundle';work.mkdir()
        objects, sources, all_cells, geometry_checks = [], {}, {}, []
        for obj in cp1['objects']:
            key = obj['object_id']
            plan = next(o for o in plans if o['object_id'] == key)
            require(plan['geometry'] == obj['geometry'] and all(plan[k] == v for k,v in obj['parameters'].items()),
                    'Packaged object parameters differ from selected profile plan')
            mesh = load_mesh(local_file(cp1_path.parent,cp1['scenes']['geometry']['meshes'][key]))
            profile_error = verify_profile_mesh(plan,mesh)
            error_bound = plan['outer_diameter']['value_m']/2*(1-np.cos(np.pi/config['angular_segments']))
            require(error_bound <= config['max_radial_chord_error_m'], 'Collision chord error exceeds budget; increase segments')
            cells = convex_cells(plan,config['angular_segments'])
            entries = []
            for name,cell in cells:
                path = work/'collision'/key/(name+'.obj')
                export_obj(cell,path)
                entries.append({**reference(path,work),'volume_m3':float(cell.volume)})
            volume = sum(cell.volume for _,cell in cells)
            # Equal-angle frusta occupy disjoint slab/sector interiors. Shared faces only.
            relative_error = abs(volume-mesh.volume)/mesh.volume
            require(relative_error < .01, 'Collision/source volume discrepancy exceeds one percent')
            physical = config['objects'][key]
            item = {'object_id':key,'geometry':obj['geometry'],'dynamic':True,
                    'T_world_from_object':obj['placement']['T_world_from_object'],
                    'parameters':obj['parameters'], 'collision_pieces':entries,
                    'visual_source':reference(local_file(cp1_path.parent,cp1['scenes']['appearance']['meshes'][key]),output),
                    'geometry_source':reference(local_file(cp1_path.parent,cp1['scenes']['geometry']['meshes'][key]),output),
                    'mass':physical['mass'],'friction':physical['friction'],
                    'inertia':inertia_from_mesh(mesh,physical['mass']['value']),
                    'mass_distribution_assumption':('Homogeneous filled exterior envelope; shell/contents distribution unknown.'
                        if obj['geometry']=='closed_revolution' else 'Homogeneous modeled bowl material volume; wall/base geometry and material unmeasured.'),
                    'geom_mass_policy':'Zero on every collision/visual geom; one explicit body inertial only',
                    'contact':{'condim':6,'contype':1,'conaffinity':1,'margin_m':0.,'gap_m':0.,'priority':0,'solmix':1.,
                               'solref':config['contact_solver']['solref'],'solimp':config['contact_solver']['solimp']},
                    'inherited_unknowns':obj['unresolved']}
            rigid_transform(item['T_world_from_object'])
            objects.append(item);sources[key]=mesh;all_cells[key]=cells
            geometry_checks.append({'object_id':key,'convex_pieces':len(cells),'all_closed_convex_positive_volume':True,
                                    'source_profile_vertex_error_m':profile_error,'max_radial_chord_error_m':float(error_bound),
                                    'collision_volume_m3':volume,'source_volume_m3':float(mesh.volume),
                                    'relative_volume_difference':float(relative_error),
                                    'no_overlap_basis':'Solid core and annular skin are disjoint; disjoint z/angle cells within skin. Convex base slabs merged only when hull preserves summed volume; shared faces only.'})
        support = copy.deepcopy(cp1['support']);support_id=support['object_id']
        require(re.fullmatch(r'[A-Za-z0-9_]+',support_id) and support_id not in ids, 'Invalid support identifier')
        support_mesh = load_mesh(local_file(cp1_path.parent,cp1['scenes']['geometry']['meshes'][support_id]))
        bounds = support_mesh.bounds
        require(len(support_mesh.vertices) == 8 and np.allclose(np.sort(support_mesh.extents),
                np.sort([*load_json(local_file(cp1_path.parent,cp1['evidence']['build_plan']))['support_extent_xy_m'],support['thickness_m']]),atol=1e-9)
                and abs(bounds[1,2]) < 1e-9, 'Support must remain the original finite box')
        corners = np.array([[x,y,z] for x in bounds[:,0] for y in bounds[:,1] for z in bounds[:,2]])
        require(np.max(np.min(np.linalg.norm(corners[:,None]-support_mesh.vertices[None],axis=2),axis=1)) < 1e-9,
                'Support is not an axis-aligned local box')
        support.update({'dynamic':False,'collision_type':'box','extent_xyz_m':support_mesh.extents.tolist(),
                        'local_center_m':bounds.mean(axis=0).tolist(),'friction':config['support']['friction'],
                        'scope':'Inherited finite patch; no extra floor, no expansion or true table-edge claim'})
        write_json(work/'physics_config.json',config)
        (work/'collision_scene.xml').write_text(scene_xml(objects,support,config))
        model = mujoco.MjModel.from_xml_path(str(work/'collision_scene.xml'))
        compiled = check_compiled_scene(model,objects)
        bowl = next(o for o in objects if o['geometry']=='open_bowl')
        can = next(o for o in objects if o['geometry']=='closed_revolution')
        bowl_plan = next(o for o in plans if o['object_id']==bowl['object_id'])
        contacts = contact_probes(bowl,bowl_plan,config,work)
        drop = drop_probe(bowl,can,bowl_plan,config,work)
        success = contacts['success'] and drop['success']
        report = {'schema_version':'ar2s.astra63.physics_validation.v1','success':success,'module':'CP2-M2',
                  'geometry':geometry_checks,'compiled_objects':compiled,'contact_probes':contacts,'drop_probe':drop,
                  'scene_ngeom':model.ngeom,'scene_nq':model.nq,'scene_nv':model.nv,
                  'inherited_CP1_acceptance':replay['inherited_CP1_acceptance'],
                  'physical_parameters_measured':all(p['source']=='measured' for o in config['objects'].values() for p in o.values())
                       and config['support']['friction']['source']=='measured',
                  'robot_loaded':False,'task_replay_executed':False,
                  'scope':'Collision fixture validation only; M3 robot assembly and M4 scene preflight remain required'}
        write_json(work/'validation_report.json',report)
        write_review(work,sources,all_cells,report,config)
        files = [p for p in sorted(work.rglob('*')) if p.is_file()]
        manifest = {'schema_version':SCHEMA,'module':'CP2-M2','episode_uuid':cp1['episode_uuid'],'target':cp1['target'],
                    'units':'metres','world_frame':cp1['world_frame'],
                    'status':'physics_assets_prepared_pending_scene_assembly' if success else 'blocked_collision_validation_failed',
                    'sources':{'replay_inputs':reference(replay_path,output),'cp1_package':reference(cp1_path,output),
                               'configuration':reference(config_path,output)},
                    'objects':objects,'support':support,'collision_method':'profile_convex_cells',
                    'configuration':'physics_config.json','collision_scene':'collision_scene.xml',
                    'validation_report':'validation_report.json','review':'collision_review.html',
                    'assets':[reference(p,work) for p in files],
                    'readiness':{'M2_asset_checks_passed':success,'dynamic_replay_ready':False,'CP2_completed':False},
                    'inherited_CP1_acceptance':replay['inherited_CP1_acceptance'],
                    'limitations':['Physical mass/friction and mass distribution are explicit assumptions, not identified truth.',
                                   'CP1 bowl geometry is unaccepted; cavity probes validate this model, not the real bowl.',
                                   'Polygonal cells approximate curved geometry; finite probes do not certify every possible gap.',
                                   'Drop fixture holds bowl fixed; delivered bowl remains dynamic.',
                                   'This collision-only XML has no robot, appearance materials, cameras or replay controller.',
                                   'M3 must keep explicit inertials and zero geom mass; apply existing metre-local poses once.',
                                   'M4 must check the complete assembled scene, robot alignment, contacts and stability.']}
        write_json(work/'physics_assets.json',manifest)
        run = {'module':'CP2-M2','success':success,'model_calls':0,'mujoco_fixture_simulation_executed':True,
               'task_replay_executed':False,'collision_method':'profile_convex_cells','coacd_executed':False,
               'environment':{'python':platform.python_version(),'numpy':np.__version__,'scipy':scipy.__version__,
                              'trimesh':trimesh.__version__,'mujoco':mujoco.__version__},
               'source_code_sha256':{name:sha256(Path(__file__).with_name(name)) for name in
                   ['physics_assets.py','physics_geometry.py','physics_xml.py','physics_probes.py','physics_review.py']},
               'default_friction_reference':reference(Path(__file__).resolve().parents[1]/'droid_sim/scene/config.py',output),
               'mass_policy':'Use explicit frozen configuration. Default sample assumes unmeasured mass/friction as confirmed by user.',
               'solver_policy':config['contact_solver']}
        write_json(work/'run.json',run)
        checksum_directory(work)
        load_physics_assets(work/'physics_assets.json',verify_sources=False)
        work.rename(output)
    return report


def load_physics_assets(path, *, verify_sources=True):
    path=path.resolve();root=path.parent
    value=load_json(path)
    require(value['schema_version']==SCHEMA and value['units']=='metres','Unsupported PhysicsAssets')
    inventory=value['assets'];names=[e['path'] for e in inventory]
    require(len(names)==len(set(names)), 'Duplicate physics asset')
    for item in inventory:
        file=local_file(root,item['path'])
        require(file.stat().st_size==item['bytes'] and sha256(file)==item['sha256'],'Physics asset missing/changed: '+item['path'])
    required={value[k] for k in ('configuration','collision_scene','validation_report','review')}
    required.update(p['path'] for o in value['objects'] for p in o['collision_pieces'])
    require(required <= set(names),'Missing physics asset declaration')
    config = validate_config(load_json(local_file(root,value['configuration'])),[o['object_id'] for o in value['objects']])
    require(sha256(local_file(root,value['configuration'])) == value['sources']['configuration']['sha256'],
            'Frozen configuration differs from recorded input')
    indexed = {e['path']:e for e in inventory}
    for obj in value['objects']:
        rigid_transform(obj['T_world_from_object'])
        require(obj['dynamic'] is True and obj['mass'] == config['objects'][obj['object_id']]['mass']
                and obj['friction'] == config['objects'][obj['object_id']]['friction']
                and obj['inertia']['mass_kg'] == obj['mass']['value'],'Physics body/configuration mismatch')
        for piece in obj['collision_pieces']:
            require(all(piece[k] == indexed[piece['path']][k] for k in ('sha256','bytes')), 'Collision/inventory mismatch')
    report=load_json(local_file(root,value['validation_report']))
    require(report['success'] == value['readiness']['M2_asset_checks_passed'], 'Physics readiness/report mismatch')
    if verify_sources:
        refs=value['sources']
        replay=check_reference(refs['replay_inputs'],root)
        r,_=load_replay_inputs(replay)
        cp1=check_reference(refs['cp1_package'],root)
        require(check_reference(r['sources']['cp1_package'],replay.parent)==cp1,'M1/M2 CP1 source mismatch')
        require(value['episode_uuid']==r['episode_uuid'] and value['target']==r['target'],'M1/M2 identity mismatch')
        source = load_json(cp1)
        require(value['support']['T_world_from_object']==source['support']['T_world_from_object'], 'Support pose changed')
        for obj in value['objects']:
            original = next(o for o in source['objects'] if o['object_id']==obj['object_id'])
            require(obj['T_world_from_object']==original['placement']['T_world_from_object']
                    and obj['parameters']==original['parameters'],'CP1 object pose/parameters changed')
            check_reference(obj['visual_source'],root);check_reference(obj['geometry_source'],root)
    return value,report


def restore_cache(path):
    """Regenerate in isolation; copy only missing, hash-identical recorded assets."""
    path=path.resolve();root=path.parent
    stored=load_json(path)
    require(stored['schema_version']==SCHEMA,'Unsupported PhysicsAssets')
    replay=check_reference(stored['sources']['replay_inputs'],root)
    config=local_file(root,stored['configuration'])
    require(sha256(config)==stored['sources']['configuration']['sha256'],'Frozen configuration changed')
    with tempfile.TemporaryDirectory(prefix='.cp2-m2-restore-',dir=root.parent) as temp:
        regenerated=Path(temp)/'result'
        build(replay,config,regenerated)
        copies=[]
        for entry in stored['assets']:
            source=local_file(regenerated,entry['path'])
            require(source.stat().st_size==entry['bytes'] and sha256(source)==entry['sha256'],
                    'Regenerated asset differs; use the recorded implementation/environment: '+entry['path'])
            relative=Path(entry['path'])
            destination=(root/relative).resolve()
            require(not relative.is_absolute() and '..' not in relative.parts and destination.is_relative_to(root),
                    'Unsafe restoration destination')
            if destination.exists():
                require(destination.is_file() and sha256(destination)==entry['sha256'],
                        'Existing asset changed; restoration will not overwrite: '+entry['path'])
            else:copies.append((source,destination))
        # All comparisons pass before any missing cache is restored.
        for source,destination in copies:
            destination.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(source,destination)
    load_physics_assets(path)
    return len(copies)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--replay-inputs',type=Path,default=Path('samples/droid_one_rpl/cp2_m1_replay_inputs/replay_inputs.json'))
    parser.add_argument('--config',type=Path,default=CONFIG)
    operation=parser.add_mutually_exclusive_group(required=True)
    operation.add_argument('--output',type=Path)
    operation.add_argument('--restore-cache',type=Path,help='Existing physics_assets.json; restore missing hash-identical caches')
    args=parser.parse_args()
    if args.restore_cache:
        print(f'Restored {restore_cache(args.restore_cache)} missing CP2-M2 assets; no model calls')
        return
    report=build(args.replay_inputs,args.config,args.output)
    print(f"CP2-M2 success={report['success']}; contacts={report['contact_probes']['test_count']}, failed={report['contact_probes']['failed_count']}; {args.output}")
    if not report['success']:raise SystemExit(1)


if __name__=='__main__':main()
