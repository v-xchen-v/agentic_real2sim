"""Conforming metric edge refinement for visual meshes, independent of masks.

Split every overlong shared edge once per pass. Red/green triangle templates
avoid cracks; all inserted points lie on the input triangulated surface. No
smoothing, displacement, decimation, or reconstruction of additional detail.
Only numpy is needed, including inside the standalone Blender worker.
"""
from __future__ import annotations

import numpy as np


def edge_data(vertices, faces, linear):
    raw = faces[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2)
    edges, inverse = np.unique(np.sort(raw, axis=1), axis=0, return_inverse=True)
    delta = (vertices[edges[:, 1]] - vertices[edges[:, 0]]) @ linear.T
    return edges, inverse.reshape(-1, 3), np.linalg.norm(delta, axis=1)


def refine_mesh(vertices, triangles, *, max_edge_m=.002, max_faces=500000, metric_linear=None):
    """Return local vertices, triangles, source triangle IDs, and density report.

    Budget exhaustion returns a valid partial mesh with target_met=False. The
    caller must surface that status, not silently report requested density.
    metric_linear maps local displacements to world metres (handles scale).
    """
    v = np.array(vertices, dtype=float, copy=True)
    f = np.array(triangles, dtype=np.int64, copy=True)
    linear = np.eye(3) if metric_linear is None else np.asarray(metric_linear, dtype=float)
    if (v.ndim != 2 or v.shape[1] != 3 or not len(v) or not np.isfinite(v).all()
            or f.ndim != 2 or f.shape[1] != 3 or not len(f) or f.min() < 0 or f.max() >= len(v)
            or linear.shape != (3, 3) or not np.isfinite(linear).all() or abs(np.linalg.det(linear)) < 1e-12
            or not np.isfinite(max_edge_m) or max_edge_m <= 0
            or not isinstance(max_faces, int) or max_faces < len(f)):
        raise ValueError("Invalid visual mesh density input or budget smaller than input triangulation")
    parents = np.arange(len(f))
    initial = {"vertices": len(v), "triangles": len(f)}
    passes, reason = 0, "target_met"
    initial_max = None
    while True:
        edges, face_edges, lengths = edge_data(v, f, linear)
        if initial_max is None:
            initial_max = float(lengths.max())
        marked = lengths > max_edge_m * (1 + 1e-9)
        count = marked[face_edges].sum(axis=1)
        if not marked.any():
            break
        # A triangle with k split edges produces exactly k+1 triangles.
        if len(f) + int(count.sum()) > max_faces:
            reason = "face_budget_reached"
            break
        if passes >= 32:
            reason = "iteration_limit_reached"
            break
        mids = np.full(len(edges), -1, dtype=np.int64)
        mids[marked] = np.arange(len(v), len(v) + int(marked.sum()))
        v = np.vstack((v, v[edges[marked]].mean(axis=1)))
        new_faces, new_parents = [], []
        for i, (face, mid) in enumerate(zip(f, mids[face_edges])):
            a, b, c = map(int, face)
            ab, bc, ca = map(int, mid)
            if count[i] == 0:
                children = [(a, b, c)]
            elif count[i] == 3:
                children = [(a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)]
            elif count[i] == 1:
                # Rotate so the split edge is a->b, preserving winding.
                k = int(np.flatnonzero(mid >= 0)[0])
                a, b, c = map(int, np.roll(face, -k))
                m = int(mid[k])
                children = [(a, m, c), (m, b, c)]
            else:
                # Rotate so a->b and b->c split, c->a stays whole.
                k = (int(np.flatnonzero(mid < 0)[0]) + 1) % 3
                a, b, c = map(int, np.roll(face, -k))
                ab, bc, _ = map(int, np.roll(mid, -k))
                children = [(ab, b, bc)]
                # Choose the shorter remaining diagonal to limit slivers.
                if np.linalg.norm(linear @ (v[a] - v[bc])) <= np.linalg.norm(linear @ (v[ab] - v[c])):
                    children += [(a, ab, bc), (a, bc, c)]
                else:
                    children += [(a, ab, c), (ab, bc, c)]
            new_faces.extend(children)
            new_parents.extend([int(parents[i])] * len(children))
        f, parents = np.asarray(new_faces, np.int64), np.asarray(new_parents, np.int64)
        passes += 1
    report = {"method": "conforming_metric_edge_midpoints", "max_edge_m_requested": max_edge_m,
              "max_faces_per_object": max_faces, "before": {**initial, "max_edge_m": initial_max},
              "after": {"vertices": len(v), "triangles": len(f), "max_edge_m": float(lengths.max()),
                        "p95_edge_m": float(np.percentile(lengths, 95)), "edges_over_target": int(marked.sum())},
              "passes": passes, "target_met": not bool(marked.any()), "stop_reason": reason,
              "surface_policy": "midpoints on original triangulated surface; no smoothing or displacement"}
    return v, f, parents, report
