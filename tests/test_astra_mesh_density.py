"""Refinement must bound edges without cracks, shape changes or hidden overruns."""
import unittest
from collections import Counter

import numpy as np

from ar2s.astra63.mesh_density import refine_mesh


class MeshDensityTests(unittest.TestCase):
    def test_closed_mesh_keeps_winding_volume_and_shared_edges(self):
        v = np.array([[0, 0, 0], [.01, 0, 0], [0, .02, 0], [0, 0, .03]])
        f = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
        out, faces, parents, report = refine_mesh(v, f, max_edge_m=.004, max_faces=20000)
        self.assertTrue(report["target_met"])
        self.assertLessEqual(report["after"]["max_edge_m"], .004000001)
        np.testing.assert_array_equal(out[:len(v)], v)
        directed = Counter((int(a), int(b)) for face in faces for a, b in zip(face, np.roll(face, -1)))
        self.assertTrue(all(n == 1 and directed[(b, a)] == 1 for (a, b), n in directed.items()))
        def volume(p, t):
            return np.einsum('ij,ij->i', p[t[:, 0]], np.cross(p[t[:, 1]], p[t[:, 2]])).sum()/6
        self.assertAlmostEqual(volume(v, f), volume(out, faces), places=14)
        # Every child stays on the plane of its recorded source triangle.
        source = v[f[parents]]
        normal = np.cross(source[:, 1]-source[:, 0], source[:, 2]-source[:, 0])
        for corner in range(3):
            np.testing.assert_allclose(np.sum((out[faces[:, corner]]-source[:, 0])*normal, axis=1), 0, atol=1e-15)

    def test_long_narrow_faces_refine_along_length_and_respect_scale(self):
        v = [[0, 0, 0], [.001, 0, 0], [.001, 0, .08], [0, 0, .08]]
        out, faces, _, report = refine_mesh(v, [[0, 1, 2], [0, 2, 3]], max_edge_m=.002,
                                          metric_linear=np.diag([1, 1, 2]))
        self.assertTrue(report["target_met"])
        self.assertGreaterEqual(len(np.unique(out[:, 2])), 81)
        self.assertLessEqual(report["after"]["max_edge_m"], .002000001)
        np.testing.assert_allclose(np.ptp(out, axis=0), [.001, 0, .08])

    def test_budget_stops_cleanly_and_does_not_claim_target_met(self):
        v = [[0, 0, 0], [1, 0, 0], [0, 1, 0]]
        out, faces, _, report = refine_mesh(v, [[0, 1, 2]], max_edge_m=.01, max_faces=4)
        self.assertEqual(len(faces), 4)
        self.assertFalse(report["target_met"])
        self.assertEqual(report["stop_reason"], "face_budget_reached")
        self.assertGreater(report["after"]["edges_over_target"], 0)
        for limit in (0., float('nan'), -1.):
            with self.assertRaises(ValueError):
                refine_mesh(v, [[0, 1, 2]], max_edge_m=limit)


if __name__ == "__main__":
    unittest.main()
