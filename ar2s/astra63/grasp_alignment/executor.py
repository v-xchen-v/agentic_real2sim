"""Only translate the declared scene group; run original engine from t=0."""
import copy
import mujoco
import numpy as np
from ..astra_client import write_json
from ..scene_spec import require,sha256
from ..sim_runtime import reset_scene
from ..dynamic_replay.engine import run_once
from .experiment import arrays


def translate(model,payload,physics,delta):
    delta=np.asarray(delta,float);require(delta.shape==(3,) and np.isfinite(delta).all(),'Invalid translation')
    payload=copy.deepcopy(payload);physics=copy.deepcopy(physics)
    before={k:getattr(model,k).copy() for k in dir(model) if isinstance(getattr(model,k),np.ndarray)}
    expected={k:v.copy() for k,v in before.items()}
    for name in ['beverage_can','receiving_bowl',physics['support']['object_id']]:
        bid=model.body(name).id;require(model.body_parentid[bid]==0,'Translation expects world-parented bodies')
        expected['body_pos'][bid]+=delta;model.body_pos[bid]+=delta
        if name!=physics['support']['object_id']:
            adr=int(model.joint(name+'_free').qposadr[0]);sl=slice(adr,adr+3)
            for k in ('qpos0','qpos_spring'):getattr(model,k)[sl]+=delta;expected[k][sl]+=delta
            model.key_qpos[:,sl]+=delta;expected['key_qpos'][:,sl]+=delta
            payload['initial_state']['qpos'][sl]=(np.asarray(payload['initial_state']['qpos'][sl])+delta).tolist()
    t=np.asarray(physics['support']['T_world_from_object']);t[:3,3]+=delta;physics['support']['T_world_from_object']=t.tolist()
    for k,v in expected.items():require(np.array_equal(v,getattr(model,k),equal_nan=(k=='mesh_polynormal')),'Unexpected model mutation: '+k)
    return payload,physics


def model_for(exp,delta,*,override=None):
    model=mujoco.MjModel.from_xml_path(str(exp.scene_path))
    friction = exp.override if override is None else override
    for o in friction['overrides']:
        require(np.array_equal(model.geom(o['geom']).friction,o['before']),'Friction source changed')
        model.geom(o['geom']).friction[:]=o['after']
    payload,physics=translate(model,exp.payload,exp.physics,delta)
    return model,payload,physics


def execute(exp,folder,delta,reuse_zero=False,*,override=None):
    require(not reuse_zero or override is None, 'Only the M8 working candidate can reuse zero states')
    folder.mkdir(parents=True,exist_ok=True);cache=folder/'cache';cache.mkdir(exist_ok=True)
    friction = exp.override if override is None else override
    model,payload,physics=model_for(exp,delta,override=friction)
    write_json(folder/'override.json',{'translation_world_m':list(delta),'friction':friction})
    write_json(folder/'initial_state.json',payload['initial_state'])
    data=reset_scene(model,payload['initial_state'])
    deepest=float(np.min(data.contact.dist[:data.ncon],initial=0))
    preflight={'min_initial_contact_distance_m':deepest,'passed':deepest>=-.001,'initial_time_s':float(data.time)}
    write_json(folder/'preflight.json',preflight);require(preflight['passed'],'Initial penetration exceeds 1 mm')
    # Native binary preserves exact compiled arrays and embeds meshes. Rebuild uses override + frozen M3.
    mujoco.mj_saveModel(model,str(cache/'scene.mjb'))
    reloaded=mujoco.MjModel.from_binary_path(str(cache/'scene.mjb'))
    require(np.array_equal(reloaded.key_qpos,model.key_qpos),'Saved scene keyframe differs')
    if reuse_zero:
        import shutil
        require(np.array_equal(delta,[0,0,0]),'Only zero can reuse M8 states')
        for n in ('states.npz','contacts.npz'):shutil.copyfile(exp.zero/'cache'/n,cache/n)
        execution=__import__('json').loads((exp.zero/'execution.json').read_text())
        cat=__import__('json').loads((exp.zero/'catalogue.json').read_text())
    else:
        execution,_,_,cat,dispatch=run_once(model,payload,physics['objects'],physics['support']['object_id'],cache,exp.replay_config,lambda s:print(s,flush=True))
        write_json(cache/'dispatch.json',dispatch)
    write_json(folder/'execution.json',execution);write_json(folder/'catalogue.json',cat)
    hashes = {key: sha256(cache / f'{key}.npz') for key in ('states', 'contacts')}
    if reuse_zero:
        for key, digest in hashes.items():
            if digest != exp.working[key]['sha256']:
                raise OSError(f'Changed M8 {key} during zero reuse')
    write_json(folder/'run.json', {'reuse_zero': reuse_zero, 'physics_rollouts': 0 if reuse_zero else 1,
               'states_sha256': hashes['states'], 'contacts_sha256': hashes['contacts'],
               'model_sha256': sha256(cache/'scene.mjb')})
    return model,payload,physics,execution,arrays(cache/'states.npz'),arrays(cache/'contacts.npz'),cat
