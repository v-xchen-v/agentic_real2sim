"""Physical assets must preserve an open bowl, declared mass and upstream inputs."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
import numpy as np

try:
    import mujoco
    import trimesh
    from ar2s.astra63.physics_assets import CONFIG, validate_config, load_physics_assets
    from ar2s.astra63.physics_geometry import convex_cells, export_obj, inertia_from_mesh, verify_profile_mesh
    from ar2s.astra63.physics_probes import contact_probes, drop_probe, check_compiled_scene
    from ar2s.astra63.physics_xml import scene_xml
    from ar2s.astra63.checkpoint_contract import load_json
    from ar2s.astra63.astra_client import write_json
    from ar2s.astra63.replay_inputs import reference
    from ar2s.astra63.physics_assets import SCHEMA
    from ar2s.astra63.scene_geometry import revolution_mesh
    HAS_PHYSICS = True
except ImportError:
    HAS_PHYSICS = False


def plan(kind):
    p = lambda x: {'value_m':x}
    bowl = kind == 'open_bowl'
    return {'object_id':'receiving_bowl' if bowl else 'beverage_can','geometry':kind,
            'height':p(.1 if bowl else .08),'outer_diameter':p(.2 if bowl else .05),
            'inner_opening_diameter':p(.19 if bowl else None),'cavity_depth':p(.09 if bowl else None),
            'outer_profile_zr': [[0.,.6],[.2,.8],[1.,1.]] if bowl else [[0.,.85],[.02,.9],[.1,1.],[.9,1.],[1.,.85]]}


def mesh_from_plan(p):
    v,f = revolution_mesh(p)
    triangles = [[face[0],face[i],face[i+1]] for face in f for i in range(1,len(face)-1)]
    return trimesh.Trimesh(v,triangles,process=True)


def object_fixture(p, output, config):
    mesh = mesh_from_plan(p)
    pieces = []
    for name,cell in convex_cells(p,config['angular_segments']):
        path = output/(p['object_id']+'_'+name+'.obj')
        export_obj(cell,path)
        pieces.append({'path':path.name})
    return {'object_id':p['object_id'],'T_world_from_object':np.eye(4).tolist(),
            'collision_pieces':pieces,'inertia':inertia_from_mesh(mesh,config['objects'][p['object_id']]['mass']['value']),
            'friction':config['objects'][p['object_id']]['friction']}


@unittest.skipUnless(HAS_PHYSICS,'Install optional CP2 physics dependencies')
class PhysicsGeometryTests(unittest.TestCase):
    def test_cells_closed_convex_volume_and_no_center_cap(self):
        for kind in ('open_bowl','closed_revolution'):
            p=plan(kind);mesh=mesh_from_plan(p);cells=convex_cells(p,48)
            self.assertTrue(all(c.is_convex and c.is_watertight and c.volume>0 for _,c in cells))
            self.assertLess(abs(sum(c.volume for _,c in cells)/mesh.volume-1),.01)
            self.assertLess(verify_profile_mesh(p,mesh),1e-10)
        p=plan('closed_revolution');cells=dict(convex_cells(p,48))
        self.assertIn('core',cells)
        self.assertAlmostEqual(cells['core'].extents[2],.08)
        # Prevent profile drift from silently rebuilding an older shape.
        old=deepcopy(p);old['outer_profile_zr'][1][1]=.95
        with self.assertRaisesRegex(ValueError,'profile'):verify_profile_mesh(old,mesh_from_plan(p))

    def test_inertia_is_total_mass_not_visual_plus_collision_mass(self):
        mesh=trimesh.creation.box(extents=[.2,.3,.4])
        result=inertia_from_mesh(mesh,.5)
        expected=.5/12*np.array([.3**2+.4**2,.2**2+.4**2,.2**2+.3**2])
        np.testing.assert_allclose(np.diag(result['tensor_com_local_kg_m2']),expected)
        np.testing.assert_allclose(result['center_of_mass_local_m'],[0,0,0],atol=1e-15)
        for mass in (0,-1,float('nan')):
            with self.assertRaises(ValueError):inertia_from_mesh(mesh,mass)

    def test_physical_assumptions_require_units_provenance_and_valid_values(self):
        c=load_json(CONFIG);ids=list(c['objects'])
        validate_config(c,ids)
        for key,value in [('value',-.1),('unit','g'),('source','guessed_by_video'),('uncertainty','')]:
            bad=deepcopy(c);bad['objects']['beverage_can']['mass'][key]=value
            with self.assertRaises(ValueError):validate_config(bad,ids)
        bad=deepcopy(c);bad['objects']['beverage_can']['mass']['source']='measured'
        with self.assertRaisesRegex(ValueError,'evidence'):validate_config(bad,ids)
        bad=deepcopy(c);bad['objects']['beverage_can']['friction']['value']=[1,-1,.1]
        with self.assertRaises(ValueError):validate_config(bad,ids)


@unittest.skipUnless(HAS_PHYSICS,'Install optional CP2 physics dependencies')
class PhysicsMujocoTests(unittest.TestCase):
    def fixture(self, output):
        config=load_json(CONFIG);config['angular_segments']=16
        b,c=plan('open_bowl'),plan('closed_revolution')
        return config,b,object_fixture(b,output,config),object_fixture(c,output,config)

    def test_open_cavity_contacts_and_actual_can_drop(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d);cfg,p,b,c=self.fixture(out)
            contacts=contact_probes(b,p,cfg,out)
            self.assertTrue(contacts['success'],[v for v in contacts['checks'] if not v['passed']][:3])
            result=drop_probe(b,c,p,cfg,out)
            self.assertTrue(result['success'],result)

    def test_single_convex_hull_bowl_is_rejected_by_real_contact_probes(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d);cfg,p,b,_=self.fixture(out)
            export_obj(mesh_from_plan(p).convex_hull,out/'sealed.obj')
            b['collision_pieces']=[{'path':'sealed.obj'}]
            result=contact_probes(b,p,cfg,out)
            self.assertFalse(result['success'])
            self.assertTrue(any(x['name'].startswith('open_axis') and not x['passed'] for x in result['checks']))

    def test_missing_wall_sector_is_detected(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d);cfg,p,b,_=self.fixture(out)
            b['collision_pieces']=[v for v in b['collision_pieces'] if '_sector_000' not in v['path']]
            result=contact_probes(b,p,cfg,out)
            self.assertFalse(result['success'])
            self.assertTrue(any(x['name'].startswith('wall') and not x['passed'] for x in result['checks']))

    def test_compiled_mass_inertia_dynamic_bowl_and_fixed_finite_support(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d);cfg,p,b,c=self.fixture(out)
            support={'object_id':'support','T_world_from_object':np.eye(4).tolist(),
                     'local_center_m':[0,0,-.01],'extent_xyz_m':[.4,.6,.02],
                     'friction':cfg['support']['friction']}
            (out/'scene.xml').write_text(scene_xml([b,c],support,cfg))
            model=mujoco.MjModel.from_xml_path(str(out/'scene.xml'))
            check_compiled_scene(model,[b,c])
            self.assertEqual(model.nq,14)
            self.assertAlmostEqual(model.body_mass.sum(),.3)
            self.assertEqual(sum(model.geom_type==mujoco.mjtGeom.mjGEOM_PLANE),0)
            self.assertTrue(np.all(model.geom_condim==6))

    def test_contract_rejects_missing_inventory_and_corrupt_collision_file(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d);cfg,p,b,c=self.fixture(out)
            write_json(out/'physics_config.json',cfg)
            (out/'scene.xml').write_text('<mujoco/>')
            (out/'review.html').write_text('fixture')
            write_json(out/'validation.json',{'success':True})
            assets=[reference(f,out) for f in out.iterdir() if f.is_file()]
            indexed={x['path']:x for x in assets}
            for obj in (b,c):
                obj['dynamic']=True
                obj['mass']=cfg['objects'][obj['object_id']]['mass']
                obj['collision_pieces']=[indexed[x['path']] for x in obj['collision_pieces']]
            value={'schema_version':SCHEMA,'units':'metres','assets':assets,'objects':[b,c],
                   'configuration':'physics_config.json','collision_scene':'scene.xml',
                   'review':'review.html','validation_report':'validation.json',
                   'readiness':{'M2_asset_checks_passed':True},
                   'sources':{'configuration':indexed['physics_config.json']}}
            path=out/'physics_assets.json';write_json(path,value)
            load_physics_assets(path,verify_sources=False)
            bad=deepcopy(value);bad['assets']=[x for x in assets if x['path'] != b['collision_pieces'][0]['path']]
            write_json(path,bad)
            with self.assertRaisesRegex(ValueError,'declaration'):load_physics_assets(path,verify_sources=False)
            write_json(path,value)
            (out/b['collision_pieces'][0]['path']).write_text('changed')
            with self.assertRaisesRegex(ValueError,'changed'):load_physics_assets(path,verify_sources=False)


if __name__=='__main__':unittest.main()
