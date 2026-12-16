"""Explicit four-pad material overrides and assertions on every other compiled array."""
import mujoco
import numpy as np
from ..scene_spec import require


def apply_friction(model,baseline,config,multiplier):
    require(multiplier in config['friction_multipliers'] and 0<multiplier<=2,'Multiplier outside frozen experimental grid')
    ids=[model.geom(name).id for name in config['pad_geom_names']]
    require(len(ids)==4 and len(set(ids))==4,'Expected four unique existing pad geoms')
    for gid in ids:
        require(model.geom_condim[gid]==3 and model.geom_priority[gid]==1,'Unexpected pad contact semantics')
        model.geom_friction[gid,0]=baseline.geom_friction[gid,0]*multiplier
    checked=[]
    for key in dir(baseline):
        a=getattr(baseline,key);b=getattr(model,key)
        if isinstance(a,np.ndarray):
            if key=='geom_friction':
                expected=a.copy();expected[ids,0]*=multiplier;require(np.array_equal(expected,b),'Unexpected friction changes')
            else:require(np.array_equal(a,b,equal_nan=(key=='mesh_polynormal')),'Non-friction model array changed: '+key)
            checked.append(key)
    for key in dir(baseline.opt):
        if not key.startswith('_'):
            a=getattr(baseline.opt,key)
            if isinstance(a,(int,float,np.ndarray)):require(np.array_equal(a,getattr(model.opt,key)),'Solver option changed: '+key)
    require(model.npair==baseline.npair==0,'Unexpected explicit contacts')
    return {'multiplier':multiplier,'overrides':[{'geom':model.geom(i).name,'before':baseline.geom_friction[i].tolist(),'after':model.geom_friction[i].tolist(),'priority':int(model.geom_priority[i]),'condim':int(model.geom_condim[i])} for i in ids],
            'checked_array_count':len(checked),'scope':'Sliding friction material of four pads, including any other existing contacts. No contact pair added, no priority/condim/geometry/control changes.'}
