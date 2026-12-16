"""Pure-Astra fine masks: source/crop geometry, holes, uncertainty and inputs."""
from pathlib import Path
import copy
import tempfile
import unittest
import numpy as np

try:
    import cv2
    from ar2s.astra63.static_background.fine_masks.masks import to_source, raster_masks, validate_reply
    from ar2s.astra63.static_background.fine_masks.observations import image_specs, sent_images
    HAS_DEPS = True
except ImportError:
    HAS_DEPS = False


def poly(label, points, **kw):
    return {'label': label, 'image_id': 'full', 'points': points, 'holes': [], 'uncertainty': 'low', 'notes': '', **kw}


@unittest.skipUnless(HAS_DEPS, 'Install optional CP2 image dependencies')
class FineMaskTests(unittest.TestCase):
    def setUp(self):
        self.images = [{'id': 'full', 'crop_xywh': [0, 0, 64, 48], 'sent_size': [64, 48]}]
        self.config = {'source_size': [64, 48], 'dilation_native_px': {'low': 0, 'medium': 2, 'high': 4}}
        self.reply = {'polygons': [poly('robot', [[3,3],[23,3],[23,23],[3,23]], holes=[[[9,9],[17,9],[17,17],[9,17]]]),
                                   poly('bowl', [[40,20],[50,20],[50,30],[40,30]])]}

    def test_crop_and_resize_mapping_uses_pixel_centers(self):
        image = {'sent_size': [200, 100], 'crop_xywh': [100, 200, 100, 50]}
        np.testing.assert_allclose(to_source([[0,0],[199,99],[20.5,30.5]], image),
                                   [[99.75,199.75],[199.25,249.25],[110,215]])
        np.testing.assert_allclose(to_source([[10,20]], self.images[0]), [[10,20]])

    def test_holes_are_preserved_and_shadows_separated(self):
        self.reply['polygons'].append(poly('moving_shadow', [[30,3],[35,3],[35,8],[30,8]]))
        result = raster_masks(self.reply, self.images, self.config)
        self.assertTrue(result['tight'][5,5]); self.assertFalse(result['tight'][13,13])
        self.assertTrue(result['shadows'][5,32]); self.assertFalse(result['tight'][5,32])
        self.assertTrue(result['exclusion'][5,32]); self.assertFalse(result['exclusion'][13,13])
        self.assertTrue(result['tight'][25,45])  # Entire bowl interior remains excluded.

    def test_uncertainty_is_applied_in_native_pixels_not_magnified_crop(self):
        self.images.append({'id': 'crop', 'crop_xywh': [20,10,20,20], 'sent_size': [40,40]})
        self.reply['polygons'] = [poly('robot', [[10,10],[20,10],[20,20],[10,20]], image_id='crop', uncertainty='medium'), self.reply['polygons'][1]]
        result = raster_masks(self.reply, self.images, self.config)
        self.assertFalse(result['tight'][17,23]); self.assertTrue(result['exclusion'][17,23])
        self.assertFalse(result['exclusion'][17,21])
        # Any native excluded pixel must survive the 2x2 conservative downsample.
        expected = result['exclusion'].reshape(24,2,32,2).any(axis=(1,3))
        np.testing.assert_array_equal(result['reconstruction'], expected)

    def test_bad_image_ids_points_and_holes_rejected(self):
        for change in ('image', 'bounds', 'nan', 'hole', 'bowl_hole', 'missing_bowl'):
            reply = copy.deepcopy(self.reply)
            if change == 'image': reply['polygons'][0]['image_id'] = 'wrong'
            if change == 'bounds': reply['polygons'][0]['points'][0] = [64,0]
            if change == 'nan': reply['polygons'][0]['points'][0] = [np.nan,0]
            if change == 'hole': reply['polygons'][0]['holes'] = [[[30,30],[35,30],[35,35]]]
            if change == 'bowl_hole': reply['polygons'][1]['holes'] = [[[42,22],[46,22],[46,26],[42,26]]]
            if change == 'missing_bowl': reply['polygons'] = reply['polygons'][:1]
            with self.assertRaises(ValueError, msg=change): validate_reply(reply, self.images)

    def test_native_image_and_crops_regenerate_exact_jpeg_inputs(self):
        rng = np.random.default_rng(42); frame = rng.integers(0,256,(720,1280,3),dtype=np.uint8)
        config = {'source_size':[1280,720], 'crop_padding_native_px':40, 'crop_magnification':2,
                  'crop_max_dimension':1280, 'jpeg_quality':94}
        coarse = {'polygons':[poly('robot',[[10,10],[50,10],[50,50]]), poly('bowl',[[200,200],[220,200],[220,220]])]}
        specs = image_specs(coarse, [], config)
        self.assertEqual(specs[0]['sent_size'], [1280,720])
        self.assertGreater(specs[2]['sent_size'][0], specs[2]['crop_xywh'][2])
        with tempfile.TemporaryDirectory() as temp:
            a, _ = sent_images(frame, specs, Path(temp)/'a', config)
            b, _ = sent_images(frame, specs, Path(temp)/'b', config)
            self.assertEqual(a,b)
            for record in a:
                image=cv2.imread(str(Path(temp)/'a'/Path(record['path']).name))
                self.assertEqual(list(image.shape[1::-1]),record['sent_size'])


if __name__ == '__main__': unittest.main()
