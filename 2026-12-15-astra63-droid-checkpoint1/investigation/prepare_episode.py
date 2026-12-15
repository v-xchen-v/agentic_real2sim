"""Validate already-exported stereo videos and assemble a shared episode.

Run from the repo root with the isolated droid-prep launcher described in
data-preparation.md. Reads original data without changing it; writes only
prepared data, audit reports, timestamps and preview images.
"""
import csv
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

import cv2
import h5py
import numpy as np
import pyzed.sl as sl

REPO = Path.cwd()
sys.path.insert(0, str(REPO))
from scripts.svo_reader import SVOReader

UUID = 'RPL+32cba90c+2023-11-30-20h-49m-27s'
RAW_ID = 'RPL_success_2023-11-30-20-49-27'
RAW = REPO / 'droid_data/raw' / RAW_ID
EXPORTED = REPO / 'outputs/data_preparation/exported' / RAW_ID
PREPARED = REPO / 'droid_data/prepared/droid_one_rpl/raw_data'
AUDIT = REPO / 'outputs/data_preparation/audit'
CAMERA_SOURCE = REPO / 'droid_data/pointworld_cam_extrinsics' / f'{UUID}_cameras.json'


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def unchanged_copy(source, destination):
    if destination.exists():
        assert sha(source) == sha(destination), f'Existing input differs: {destination}'
    else:
        shutil.copy2(source, destination)


def main():
    PREPARED.mkdir(parents=True, exist_ok=True)
    AUDIT.mkdir(parents=True, exist_ok=True)
    metadata = json.loads((RAW / f'metadata_{UUID}.json').read_text())
    cameras = json.loads(CAMERA_SOURCE.read_text())
    assert metadata['uuid'] == cameras['uuid'] == UUID
    assert cameras['optimization_success'] is True
    with h5py.File(RAW / 'trajectory.h5', 'r') as h5:
        q = h5['action/joint_position'][:]
        g = h5['action/gripper_position'][:]
        assert q.shape == (metadata['trajectory_length'], 7)
        assert g.shape == (q.shape[0],)
        assert np.isfinite(q).all() and np.isfinite(g).all()
        camera_times = {
            str(metadata[f'{role}_cam_serial']): h5[f'observation/timestamp/cameras/{metadata[f"{role}_cam_serial"]}_estimated_capture'][:]
            for role in ['ext1', 'ext2']
        }
        received_times = {
            str(metadata[f'{role}_cam_serial']): h5[f'observation/timestamp/cameras/{metadata[f"{role}_cam_serial"]}_frame_received'][:]
            for role in ['ext1', 'ext2']
        }
        control_times = h5['observation/timestamp/control/step_start'][:]
    report = {'uuid': UUID, 'raw_id': RAW_ID, 'task': metadata['current_task'],
              'action_frames': len(q), 'action_joint_shape': list(q.shape),
              'action_gripper_range': [float(g.min()), float(g.max())],
              'sdk_version': sl.Camera.get_sdk_version(),
              'cameras': {}, 'initial_reference': {'frame_index': 0, 'status': 'candidate_pending_visual_review'},
              'warnings': []}
    timestamps_by_camera = {}
    preview_rows = []
    for role in ['ext1', 'ext2']:
        serial = str(metadata[f'{role}_cam_serial'])
        video = EXPORTED / f'{serial}-stereo.mp4'
        intrinsics = video.with_suffix('.K.txt')
        assert video.stat().st_size > 0 and intrinsics.is_file()
        lines = intrinsics.read_text().splitlines()
        K = np.fromstring(lines[0], sep=' ').reshape(3, 3)
        baseline = float(lines[1])
        assert np.isfinite(K).all() and K[0, 0] > 0 and K[1, 1] > 0 and baseline > 0
        T = np.asarray(cameras[serial]['optimized_extrinsics'], dtype=float)
        assert T.shape == (4, 4) and np.isfinite(T).all()
        assert np.allclose(T[3], [0, 0, 0, 1])
        assert np.allclose(T[:3, :3].T @ T[:3, :3], np.eye(3), atol=1e-4)
        assert np.isclose(np.linalg.det(T[:3, :3]), 1, atol=1e-4)
        cameras[serial]['refined_extrinsics'] = cameras[serial]['optimized_extrinsics']

        reader = SVOReader(str(RAW / 'recordings/SVO' / f'{serial}.svo'), serial)
        times = []
        try:
            declared_count = reader._cam.get_svo_number_of_frames()
            nominal_fps = float(reader._cam.get_camera_information().camera_configuration.fps)
            while True:
                result = reader._cam.grab()
                if result == sl.ERROR_CODE.END_OF_SVOFILE_REACHED:
                    break
                if result != sl.ERROR_CODE.SUCCESS:
                    raise RuntimeError(f'{serial}: unexpected SVO read error: {result}')
                times.append(reader.get_image_timestamp_ns())
        finally:
            reader.disable_camera()
        times = np.asarray(times, dtype=np.int64)
        assert len(times) > 0 and np.all(np.diff(times) > 0)
        if len(times) != declared_count:
            report['warnings'].append(f'{serial}: SDK reports {declared_count} frames, but only {len(times)} grabs return SUCCESS; preserve unmodified exporter behavior and record EOF discrepancy.')
        nearest = np.abs(times[:, None] / 1e6 - received_times[serial][None, :]).argmin(axis=1)
        received_delta_ms = times / 1e6 - received_times[serial][nearest]
        assert len(np.unique(nearest)) == len(times), 'Ambiguous frame-to-observation alignment'
        assert np.max(np.abs(received_delta_ms)) < 1.1, 'SVO timestamps do not match HDF5 frame_received within millisecond rounding'
        timestamps_by_camera[serial] = times
        csv_path = AUDIT / f'{serial}-timestamps.csv'
        with csv_path.open('w') as f:
            writer = csv.writer(f)
            writer.writerow(['frame_index', 'video_time_seconds', 'capture_relative_seconds', 'svo_timestamp_ns', 'h5_row', 'h5_frame_received_ms', 'h5_estimated_capture_ms', 'control_step_start_ms'])
            for i, t in enumerate(times):
                row = int(nearest[i])
                writer.writerow([i, i / nominal_fps, float((camera_times[serial][row] - camera_times[serial][0]) / 1000), int(t), row, int(received_times[serial][row]),
                                 int(camera_times[serial][row]), int(control_times[row])])
        shutil.copy2(csv_path, PREPARED / csv_path.name)

        probe = json.loads(subprocess.check_output([
            'ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
            'stream=width,height,r_frame_rate,nb_frames,duration', '-of', 'json', str(video)], text=True))['streams'][0]
        cap = cv2.VideoCapture(str(video))
        assert cap.isOpened()
        samples = set(np.linspace(0, len(times) - 1, 4, dtype=int).tolist())
        thumbs = []
        count = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            width = frame.shape[1]
            assert width % 2 == 0
            if count == 0:
                cv2.imwrite(str(AUDIT / f'{serial}-frame000000-left.png'), frame[:, :width//2])
                cv2.imwrite(str(AUDIT / f'{serial}-frame000000-right.png'), frame[:, width//2:])
            if count in samples:
                thumb = cv2.resize(frame[:, :width//2], (480, 270))
                thumb = cv2.copyMakeBorder(thumb, 28, 0, 0, 0, cv2.BORDER_CONSTANT)
                cv2.putText(thumb, f'{role} {serial} frame {count}', (8, 20), cv2.FONT_HERSHEY_SIMPLEX, .5, (255,255,255), 1)
                thumbs.append(thumb)
            count += 1
        cap.release()
        assert count == len(times), (serial, count, len(times))
        if count != len(q):
            report['warnings'].append(f'{serial}: {count} exported frames versus {len(q)} action rows; preserve full actions and explicit frame-to-row mapping, without padding or trimming.')
        preview_rows.append(np.concatenate(thumbs, axis=1))
        delta_ms = times / 1e6 - camera_times[serial][nearest]
        report['cameras'][serial] = {
            'role': role, 'video': str(video.relative_to(REPO)), 'video_probe': probe,
            'decoded_frames': count, 'sdk_declared_frames': declared_count,
            'K': K.tolist(), 'baseline_m': baseline, 'T_cam_from_world': T.tolist(),
            'timestamps_csv': str(csv_path.relative_to(REPO)),
            'svo_first_timestamp_ns': int(times[0]), 'svo_last_timestamp_ns': int(times[-1]),
            'capture_span_seconds': float((times[-1] - times[0]) / 1e9),
            'svo_minus_h5_capture_ms': {'min':float(delta_ms.min()),'max':float(delta_ms.max()),'median':float(np.median(delta_ms))},
            'svo_minus_h5_received_ms': {'min':float(received_delta_ms.min()),'max':float(received_delta_ms.max()),'median':float(np.median(received_delta_ms))},
            'h5_rows_without_exported_frames': sorted(set(range(len(q))) - set(nearest.tolist())),
            'frame_index_equals_h5_row': bool(np.array_equal(nearest, np.arange(count))),
            'inter_frame_ms': {'min':float(np.diff(times).min()/1e6),'max':float(np.diff(times).max()/1e6),'median':float(np.median(np.diff(times))/1e6)},
        }
        report['warnings'].append(f'{serial}: exported MP4 uses SDK nominal {probe["r_frame_rate"]} fps; use timestamp sidecar rather than playback seconds for capture/control timing.')
        unchanged_copy(video, PREPARED / video.name)
        unchanged_copy(intrinsics, PREPARED / intrinsics.name)
    cv2.imwrite(str(AUDIT / 'two-view-contact-sheet.jpg'), np.concatenate(preview_rows, axis=0), [cv2.IMWRITE_JPEG_QUALITY, 90])
    serials = list(timestamps_by_camera)
    pair_delta = (timestamps_by_camera[serials[1]] - timestamps_by_camera[serials[0]]) / 1e6
    report['same_index_ext2_minus_ext1_ms'] = {'min':float(pair_delta.min()),'max':float(pair_delta.max()),'median':float(np.median(pair_delta)), 'frame0':float(pair_delta[0])}
    for filename in [f'metadata_{UUID}.json', 'trajectory.h5']:
        unchanged_copy(RAW / filename, PREPARED / filename)
    camera_out = PREPARED / f'{UUID}_cameras.json'
    camera_out.write_text(json.dumps(cameras, indent=2) + '\n')
    provenance = {
        'uuid': UUID, 'camera_source': str(CAMERA_SOURCE.relative_to(REPO)),
        'camera_source_sha256':sha(CAMERA_SOURCE),
        'adaptation':'Copy optimized_extrinsics to refined_extrinsics; preserve both fields and w2c direction.',
        'exporter':'Unmodified scripts.extract_stereo_from_svo at 880389b',
        'sdk':'4.2.5 / CUDA 12.1 build; local extracted runtime, depth disabled',
        'files':[{'name':f.name,'bytes':f.stat().st_size,'sha256':sha(f)} for f in sorted(PREPARED.iterdir()) if f.is_file() and f.name!='preparation_provenance.json'],
        'audit_report':str((AUDIT/'validation.json').relative_to(REPO)),
    }
    (PREPARED/'preparation_provenance.json').write_text(json.dumps(provenance, indent=2)+'\n')
    (AUDIT/'validation.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report, indent=2), flush=True)
    print('Prepared shared input:', PREPARED, flush=True)


if __name__ == '__main__':
    main()
