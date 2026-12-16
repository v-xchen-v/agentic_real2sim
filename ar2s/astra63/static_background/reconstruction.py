"""Conservative temporal backgrounds and metric stereo surfaces; missing depth stays missing."""
import warnings
import cv2
import numpy as np
from ..measurement_geometry import GeometryConfig, stereo_depth, epipolar_report, points_from_depth
from ..scene_spec import require


def scaled_calibration(calibration, width):
    import copy
    c=copy.deepcopy(calibration)
    scale=width/calibration['left']['image_size'][0]
    for eye in ('left','right'):
        k=np.asarray(c[eye]['K'],float);k[:2,:2]*=scale
        k[:2,2]=(k[:2,2]+.5)*scale-.5
        c[eye]['K']=k.tolist();c[eye]['image_size']=[width,round(calibration[eye]['image_size'][1]*scale)]
    return c


def exclusion_mask(frame, shape, dilation):
    mask=np.zeros(shape,np.uint8)
    for polygon in frame['polygons']:
        points=np.asarray(polygon['points'],float)
        require(points.ndim==2 and points.shape[1]==2 and len(points)>=3 and np.isfinite(points).all(),'Invalid exclusion polygon')
        cv2.fillPoly(mask,[np.rint(points).astype(np.int32)],255)
    if dilation:
        mask=cv2.dilate(mask,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*dilation+1,2*dilation+1)))
    return mask>0


def masked_median(values):
    with warnings.catch_warnings():
        warnings.simplefilter('ignore',RuntimeWarning)
        return np.nanmedian(values,axis=0)


def temporal_background(images, masks, config):
    require(images.ndim==4 and images.shape[:3]==masks.shape,'Image/mask dimensions differ')
    values=images.astype(np.float32);values[masks]=np.nan
    count=(~masks).sum(0);median=masked_median(values)
    mad=masked_median(np.max(np.abs(values-median),axis=3))
    observed=(count>=config['min_observations']) & np.isfinite(mad) & (mad<=config['temporal_mad_limit'])
    clean=np.rint(np.nan_to_num(median)).clip(0,255).astype(np.uint8)
    clean[~observed]=[72,56,72]
    require(observed.mean()>.25,'Insufficient observed static background')
    # Synthetic display fill only. It never becomes observed color or metric depth.
    filled=cv2.inpaint(clean,(~observed).astype(np.uint8)*255,config['inpaint_radius_px'],cv2.INPAINT_TELEA)
    yy,xx=np.indices(observed.shape);audit=clean.copy()
    checker=np.where(((xx//12+yy//12)%2)[...,None],np.array([100,50,100]),np.array([45,25,45]))
    audit[~observed]=checker[~observed]
    return {'clean':clean,'filled':filled,'audit':audit,'observed':observed,'count':count,'mad':mad}


def stability_report(images,masks):
    sift=cv2.SIFT_create(nfeatures=2500)
    a,da=sift.detectAndCompute(cv2.cvtColor(images[0],cv2.COLOR_BGR2GRAY),(~masks[0]).astype(np.uint8)*255)
    results=[]
    for i,im in enumerate(images[1:],1):
        b,db=sift.detectAndCompute(cv2.cvtColor(im,cv2.COLOR_BGR2GRAY),(~masks[i]).astype(np.uint8)*255)
        good=[] if da is None or db is None or len(db)<2 else [p[0] for p in cv2.BFMatcher().knnMatch(da,db,k=2) if len(p)==2 and p[0].distance<.7*p[1].distance]
        if len(good)<20:
            results.append({'index':i,'matches':len(good),'status':'insufficient_matches'});continue
        pa=np.array([a[m.queryIdx].pt for m in good]);pb=np.array([b[m.trainIdx].pt for m in good])
        cv2.setRNGSeed(0);homography,inlier=cv2.findHomography(pa,pb,cv2.RANSAC,1.5)
        if homography is None:
            results.append({'index':i,'matches':len(good),'status':'insufficient_matches'});continue
        shift=np.linalg.norm(pb[inlier.ravel()>0]-pa[inlier.ravel()>0],axis=1)
        stable=len(shift)>=20 and np.median(shift)<1 and np.quantile(shift,.9)<2
        results.append({'index':i,'inliers':len(shift),'median_raw_displacement_px':float(np.median(shift)),
                        'p90_raw_displacement_px':float(np.quantile(shift,.9)),'status':'stable' if stable else 'camera_motion_or_bad_matches'})
    require(sum(r['status']=='stable' for r in results)>=3 and not any(r['status']=='camera_motion_or_bad_matches' for r in results),
            'Fixed-camera temporal background assumption failed')
    return {'passed':True,'method':'Masked SIFT + homography RANSAC rejects bad matches; RAW displacement tested, no image warping.', 'pairs':results}


def reconstruct(frames,reply,calibration,camera,config,progress=print):
    cv2.setNumThreads(1);cv2.setRNGSeed(0)
    indices=config['frame_indices'];images=np.stack([frames[i][0] for i in indices])
    masks=np.stack([exclusion_mask(f,images.shape[1:3],config['mask_dilation_px']) for f in reply['frames']])
    background=temporal_background(images,masks,config)
    stability=stability_report(images,masks)
    scaled=scaled_calibration(calibration,config['width'])
    cfg=GeometryConfig(num_disparities=config['disparities'],lr_tolerance_px=config['lr_tolerance_px'],
                       min_depth_m=config['depth_range_m'][0],max_depth_m=config['depth_range_m'][1])
    depths=[];reports=[]
    for j,index in enumerate(indices):
        left,right=[cv2.cvtColor(im,cv2.COLOR_BGR2GRAY) for im in frames[index]]
        epi=epipolar_report(left,right);require(epi['passed'],'Stereo epipolar validation failed')
        arrays,stats=stereo_depth(left,right,scaled,cfg)
        depth=arrays['depth_m'].copy();depth[masks[j]]=np.nan;depths.append(depth)
        reports.append({'frame_index':index,'epipolar':epi,'stereo':stats})
        if progress:progress(f'Background stereo {index}: {stats["valid_fraction"]:.1%} valid')
    depths=np.stack(depths);depth=masked_median(depths);n=np.isfinite(depths).sum(0)
    mad=masked_median(np.abs(depths-depth));valid=background['observed'] & (n>=config['min_depth_observations'])
    valid &= np.isfinite(depth) & (mad<=config['depth_relative_mad']*depth)
    # Trim noise around invalid/depth boundaries before meshing, without filling holes.
    valid=cv2.erode(valid.astype(np.uint8),np.ones((3,3),np.uint8))>0
    depth[~valid]=np.nan
    require(valid.sum()>1000,'Too few supported metric background pixels')
    return {**background,'depth':depth,'depth_valid':valid,'depth_count':n,'depth_mad':mad,'masks':masks,
            'images':images,'K':np.array(scaled['left']['K']),'stereo_reports':reports,'stability':stability}


def mesh_from_depth(depth,k,world_from_camera,stride,edge_limit):
    h,w=depth.shape;ys=np.arange(0,h,stride);xs=np.arange(0,w,stride)
    z=depth[np.ix_(ys,xs)];xx,yy=np.meshgrid(xs,ys)
    p=np.stack(((xx-k[0,2])*z/k[0,0],(yy-k[1,2])*z/k[1,1],z),axis=-1).reshape(-1,3)
    valid=np.isfinite(p).all(1);ids=np.full(len(p),-1,int);ids[valid]=np.arange(valid.sum())
    vertices=p[valid]@world_from_camera[:3,:3].T+world_from_camera[:3,3]
    uv=np.stack(((xx+.5)/w,1-(yy+.5)/h),axis=-1).reshape(-1,2)[valid]
    index=np.arange(len(p)).reshape(z.shape)
    candidates=np.concatenate((np.stack((index[:-1,:-1],index[1:,:-1],index[:-1,1:]),axis=-1).reshape(-1,3),
                               np.stack((index[:-1,1:],index[1:,:-1],index[1:,1:]),axis=-1).reshape(-1,3)))
    # A coarse cell must not bridge unobserved pixels between its sampled corners.
    cells=cv2.erode(np.isfinite(depth).astype(np.uint8),np.ones((stride+1,stride+1),np.uint8),anchor=(0,0))
    covered=cells[np.ix_(ys[:-1],xs[:-1])].ravel()>0
    candidates=candidates[np.tile(covered,2)]
    candidates=candidates[valid[candidates].all(1)]
    zz=p[candidates,2]
    candidates=candidates[np.ptp(zz,axis=1)<=edge_limit*np.min(zz,axis=1)]
    faces=ids[candidates]
    require(len(faces)>100,'Insufficient continuous metric surface triangles')
    return vertices,uv,faces


def write_obj(path,vertices,uv,faces):
    require(len(vertices)==len(uv) and np.isfinite(vertices).all(),'Invalid mesh vertices')
    with path.open('w') as stream:
        stream.write('# metric world vertices; standard OBJ UV; MuJoCo PNG vflip=false\n')
        for p in vertices:stream.write('v '+' '.join(format(float(x),'.12g') for x in p)+'\n')
        for p in uv:stream.write('vt '+' '.join(format(float(x),'.12g') for x in p)+'\n')
        for f in faces:stream.write('f '+' '.join(f'{int(x)+1}/{int(x)+1}' for x in f)+'\n')


def backdrop(k,world_from_camera,size,z):
    w,h=size;uv=np.array([[0,1],[0,0],[1,1],[1,0]],float)
    xy=np.array([[-.5,-.5],[-.5,h-.5],[w-.5,-.5],[w-.5,h-.5]])
    points=np.c_[(xy[:,0]-k[0,2])*z/k[0,0],(xy[:,1]-k[1,2])*z/k[1,1],np.full(4,z)]
    # Tiny back point makes the pure display carrier noncoplanar for MuJoCo's hull builder.
    points=np.vstack([points,[0,0,z+.001]]);uv=np.vstack([uv,[.5,.5]])
    faces=np.array([[0,1,2],[2,1,3]])
    return points@world_from_camera[:3,:3].T+world_from_camera[:3,3],uv,faces


def cross_view_check(a,b,camera_a,camera_b):
    points=points_from_depth(a['depth'],a['K'],np.asarray(camera_a['T_left_camera_from_world']))
    yy,xx=np.where(a['depth_valid']);yy,xx=yy[::8],xx[::8]
    p=points[yy,xx];t=np.asarray(camera_b['T_left_camera_from_world']);q=p@t[:3,:3].T+t[:3,3]
    uv=q@b['K'].T;uv=uv[:,:2]/uv[:,2:];px=np.rint(uv).astype(int);h,w=b['depth'].shape
    inside=(q[:,2]>0)&(px[:,0]>=0)&(px[:,0]<w)&(px[:,1]>=0)&(px[:,1]<h)
    q,px=q[inside],px[inside];other=b['depth'][px[:,1],px[:,0]];valid=np.isfinite(other)
    error=q[valid,2]-other[valid];agree=np.abs(error)<np.maximum(.03,.04*other[valid])
    return {'sampled_overlap_points':int(valid.sum()),'depth_agreement_fraction':float(agree.mean()) if len(agree) else None,
            'median_abs_depth_difference_m':float(np.median(np.abs(error))) if len(error) else None,
            'interpretation':'Diagnostic overlap agreement, not independent ground truth. Occlusion/calibration/stereo errors can disagree; per-view surfaces are not fused.'}
