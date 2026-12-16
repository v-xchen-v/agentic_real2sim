"""Append visual-only background surfaces; preserve named physical geoms and state layout."""
import xml.etree.ElementTree as ET
import mujoco
import numpy as np
from ..scene_spec import require
from ..textured_review.model import add_can_material, build_model


def physical_invariants(base,model,background_names):
    require((base.nq,base.nv,base.nu,base.na,base.nbody)==(model.nq,model.nv,model.nu,model.na,model.nbody),'Dynamic layout changed')
    checked=[]
    for key in dir(base):
        if key.startswith(('jnt_','dof_','actuator_','tendon_','eq_','key_','cam_','site_')) or key in ('qpos0','qpos_spring','body_mass','body_inertia','body_ipos','body_iquat','body_pos','body_quat','body_parentid','exclude_signature'):
            a=getattr(base,key);b=getattr(model,key)
            if isinstance(a,np.ndarray):
                require(np.array_equal(a,b),'Physical array changed: '+key);checked.append(key)
    for key in dir(base.opt):
        if not key.startswith('_'):
            a=getattr(base.opt,key)
            if isinstance(a,(int,float,np.ndarray)):require(np.array_equal(a,getattr(model.opt,key)),'Option changed: '+key)
    fields=('type','bodyid','contype','conaffinity','condim','priority','friction','solref','solimp','solmix','margin','gap','pos','quat','size')
    for i in range(base.ngeom):
        name=base.geom(i).name;require(name,'Unnamed original geom cannot be checked')
        j=model.geom(name).id
        for key in fields:require(np.array_equal(getattr(base,'geom_'+key)[i],getattr(model,'geom_'+key)[j]),'Geom changed: '+name+'/'+key)
    for name in background_names:
        geom=model.geom(name)
        require(int(geom.bodyid[0])==0 and int(geom.contype[0])==0 and int(geom.conaffinity[0])==0,'Background became interactive')
    return {'passed':True,'original_geoms_checked':base.ngeom,'background_geoms':background_names,
            'state_dimensions':[model.nq,model.nv,model.na,model.nu], 'checked_arrays':checked,
            'policy':'Original physical scene and states retained; background on world body, mass=0, contype=conaffinity=0. Support visibility changes only in render data.'}


def make_model(scene_path,visual,appearance,output,roles):
    _,base,_=build_model(scene_path,visual,visual/'receiving_bowl.obj',appearance['receiving_bowl']['tint_srgb'],appearance['receiving_bowl']['preview_alpha'])
    root=ET.parse(scene_path).getroot();asset=root.find('asset');world=root.find('worldbody')
    for node in asset:
        if node.get('file'):node.set('file',str((scene_path.parent/node.get('file')).resolve()))
    for name in ('beverage_can','receiving_bowl'):
        asset.find(f"mesh[@name='{name}_visual']").set('file',str((visual/(name+'.obj')).resolve()))
    add_can_material(asset,visual)
    ET.SubElement(asset,'material',name='cp1_bowl_tint_preview',rgba=' '.join(map(str,[*appearance['receiving_bowl']['tint_srgb'],appearance['receiving_bowl']['preview_alpha']])),specular='.3',shininess='.3')
    for name,material in [('beverage_can_visual','cp1_can_appearance'),('receiving_bowl_visual','cp1_bowl_tint_preview')]:
        geom=root.find(f".//worldbody//geom[@name='{name}']");geom.attrib.pop('rgba',None);geom.set('material',material)
    names=[]
    for index,role in enumerate(roles):
        for mode in ('filled','audit'):
            tex=f'bg_{role}_{mode}'
            ET.SubElement(asset,'texture',name=tex,type='2d',file=str((output/'background'/f'{role}_{mode}.png').resolve()),vflip='false',colorspace='linear')
            ET.SubElement(asset,'material',name=tex,texture=tex,rgba='1 1 1 1',emission='1',specular='0',shininess='0')
        for kind in ('surface','backdrop'):
            name=f'bg_{role}_{kind}';names.append(name)
            ET.SubElement(asset,'mesh',name=name,file=str((output/'background'/f'{role}_{kind}.obj').resolve()),inertia='shell')
            ET.SubElement(world,'geom',name=name,type='mesh',mesh=name,material=f'bg_{role}_filled',mass='0',contype='0',conaffinity='0',group=str(4+index))
    model=mujoco.MjModel.from_xml_string(ET.tostring(root,encoding='unicode'))
    model.dof_length[:]=base.dof_length;model.vis.quality.offsamples=0
    for name in ('extent','meansize','meanmass','meaninertia'):setattr(model.stat,name,getattr(base.stat,name))
    model.stat.center[:]=base.stat.center
    return model,physical_invariants(base,model,names)


def set_background_mode(model,role,mode):
    for kind in ('surface','backdrop'):model.geom(f'bg_{role}_{kind}').matid=model.material(f'bg_{role}_{mode}').id


def scene_options(role,roles):
    options=mujoco.MjvOption();options.geomgroup[:]=[1,1,1,0,0,0];options.geomgroup[4+list(roles).index(role)]=1;options.sitegroup[:]=0
    return options


def hide_support(scene,model,support_id):
    # Render-only removal avoids coplanar uniform support over the photographed table.
    # The model's support collision shape and all saved states remain untouched.
    for i in range(scene.ngeom):
        geom=scene.geoms[i]
        if geom.objtype==mujoco.mjtObj.mjOBJ_GEOM and model.geom_bodyid[geom.objid]==support_id:
            geom.rgba[3]=0
