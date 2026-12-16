"""Same M6 timing and saved-state renderer, with honest appearance labels and comparison stills."""
import cv2
import mujoco
import numpy as np
from ..replay_review.render import SourceFrames, Encoder, check_video, composite, set_recorded_state
from ..replay_inputs import check_reference
from ..scene_spec import require


def render_videos(model, baseline, states, catalogue, cameras, replay, replay_root, alignment,
                  timeline, events, output, config, progress=print):
    video_dir, still_dir = output / 'videos', output / 'stills'
    video_dir.mkdir(); still_dir.mkdir()
    frames = timeline['frames']
    selected = {0, len(frames) - 1}
    for event in events['events']:
        selected.add(min(range(len(frames)), key=lambda i: abs(frames[i]['review_time_s'] - event['time_s'])))
    opts = mujoco.MjvOption(); opts.geomgroup[:] = [1, 1, 1, 0, 0, 0]; opts.sitegroup[:] = 0
    data, old_data = mujoco.MjData(model), mujoco.MjData(baseline)
    videos, stills, comparisons, pixel_checks = {}, [], [], {}
    for role, camera in cameras.items():
        w, h = camera['eye_size']; source = alignment['cameras'][role]
        video = check_reference(replay['sources']['prepared'][source['video_source_key']], replay_root)
        decoder = SourceFrames(video, (w, h))
        panel_w, header = config['panel_width'], config['header_height']
        panel_h = round(h * panel_w / w)
        destination = video_dir / (role + '_real_sim.mp4')
        encoder = Encoder(destination, 2 * panel_w, panel_h + header, config['fps'], config['video_crf'])
        compared = False
        try:
            with mujoco.Renderer(model, h, w) as renderer:
                for frame in frames:
                    set_recorded_state(model, data, states, frame['state_index'], catalogue['objects'])
                    renderer.update_scene(data, camera=role, scene_option=opts)
                    sim = cv2.cvtColor(renderer.render(), cv2.COLOR_RGB2BGR)
                    match = frame['cameras'][role]
                    real = decoder.get(match['frame_index']) if match['available'] else None
                    combined = composite(real, sim, frame, role, config)
                    combined[28:header, panel_w:] = 24
                    cv2.putText(combined, 'CP1 can RGB + bowl alpha preview | same M5 states', (panel_w + 10, 43),
                                cv2.FONT_HERSHEY_SIMPLEX, .46, (230, 230, 230), 1, cv2.LINE_AA)
                    encoder.write(combined)
                    if frame['frame_index'] in selected:
                        path = still_dir / f'{role}_{frame["frame_index"]:06d}.png'
                        require(cv2.imwrite(str(path), combined), 'Cannot save still')
                        stills.append({'camera': role, 'frame_index': frame['frame_index'],
                                       'review_time_s': frame['review_time_s'], 'path': str(path.relative_to(output))})
                    if real is not None and not compared:
                        set_recorded_state(baseline, old_data, states, frame['state_index'], catalogue['objects'])
                        with mujoco.Renderer(baseline, h, w) as old_renderer:
                            old_renderer.update_scene(old_data, camera=role, scene_option=opts)
                            old = cv2.cvtColor(old_renderer.render(), cv2.COLOR_RGB2BGR)
                        triple = np.full((panel_h + header, 3 * panel_w, 3), 24, np.uint8)
                        for j, (label, im) in enumerate(zip(('REAL', 'SIM baseline uniform colors', 'SIM CP1 colored appearance'), (real, old, sim))):
                            triple[header:, j * panel_w:(j + 1) * panel_w] = cv2.resize(im, (panel_w, panel_h), interpolation=cv2.INTER_AREA)
                            cv2.putText(triple, label, (j * panel_w + 10, 28), cv2.FONT_HERSHEY_SIMPLEX, .6, (230, 230, 230), 1, cv2.LINE_AA)
                        path = still_dir / (role + '_appearance_comparison.png')
                        require(cv2.imwrite(str(path), triple), 'Cannot save appearance comparison')
                        comparisons.append({'camera': role, 'frame_index': frame['frame_index'], 'path': str(path.relative_to(output))})
                        renderer.enable_segmentation_rendering(); renderer.update_scene(data, camera=role, scene_option=opts)
                        seg = renderer.render(); renderer.disable_segmentation_rendering()
                        mask = (seg[:, :, 0] == model.geom('beverage_can_visual').id) & (seg[:, :, 1] == mujoco.mjtObj.mjOBJ_GEOM)
                        require(mask.sum() > 20, 'Can not visible in appearance evidence')
                        pixel_checks[role] = {'can_pixels': int(mask.sum()), 'colored_RGB_std': sim[mask, ::-1].std(axis=0).tolist(),
                                              'baseline_RGB_std_same_region': old[mask, ::-1].std(axis=0).tolist(),
                                              'mean_absolute_RGB_change': float(np.abs(sim[mask].astype(float) - old[mask]).mean())}
                        # Native-resolution crop with identical coordinates across all three panels.
                        yy, xx = np.where(mask); pad = 30
                        x0, x1 = max(0, xx.min() - pad), min(w, xx.max() + pad + 1)
                        y0, y1 = max(0, yy.min() - pad), min(h, yy.max() + pad + 1)
                        crops = np.concatenate([im[y0:y1, x0:x1] for im in (real, old, sim)], axis=1)
                        crop_path = still_dir / (role + '_can_detail.png')
                        require(cv2.imwrite(str(crop_path), crops), 'Cannot save can detail')
                        comparisons[-1]['can_detail'] = str(crop_path.relative_to(output))
                        comparisons[-1]['crop_source_xyxy'] = [int(x0), int(y0), int(x1), int(y1)]
                        compared = True
                    if progress and (frame['frame_index'] % 100 == 0 or frame is frames[-1]):
                        progress(f'Colored M6 {role}: {frame["frame_index"] + 1}/{len(frames)}')
        finally:
            decoder.close(); encoder.close()
        videos[role] = {'path': str(destination.relative_to(output)),
                        'probe': check_video(destination, len(frames), 2 * panel_w, panel_h + header, config['fps']),
                        'poster': f'stills/{role}_000000.png'}
    return {'videos': videos, 'stills': stills, 'comparisons': comparisons, 'pixel_checks': pixel_checks,
            'rendered_frames': len(frames) * len(cameras), 'physics_steps': 0,
            'antialiasing': 'MSAA disabled for stable transparent-surface rendering; render 1280x720 then INTER_AREA downsample to 640x360 for both baseline and colored comparison.',
            'renderer': 'MuJoCo calibrated cameras, final CP1 dense meshes, baked can vertex RGB including lid, tinted-alpha bowl approximation; no reconstructed background.',
            'state_validation': 'Every rendered object/TCP pose checked against exact original M5 state; mj_fwdPosition only.'}
