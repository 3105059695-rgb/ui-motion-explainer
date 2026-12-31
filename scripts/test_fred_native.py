"""Offline tests for the seven independent Onyx 16.6 drawing scenes."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from fred_native import frame, validate
from fred_native.bill import monthly


ASSETS = Path(__file__).resolve().parents[1] / 'assets' / 'fred'


def scenes(name):
    plan = json.loads((ASSETS / (name + '.json')).read_text(encoding='utf-8-sig'))
    return {s['id']: s['data'] for s in plan['scenes']}


def digest(key, t, data):
    image = frame(key, t, data)
    if not isinstance(image, Image.Image) or image.size != (1920, 1080) or image.mode != 'RGB':
        raise AssertionError('Unexpected drawing canvas')
    return sha256(image.tobytes()).hexdigest()


class FredNativeTests(unittest.TestCase):
    def setUp(self):
        self.scenes = scenes('showcase')

    def test_each_scene_reacts_to_edited_content_and_can_seek_back(self):
        edits = {
            'compare': scenes('exhibition')['compare'],
            'booking': {'price': 791, 'pick': 2},
            'bill': {'months': 7},
            'paper': {'quote': '新计划已排进日程。'},
            'quote': {'date': '2028-02-29', 'subject': '勘察展厅'},
            'desk': {'tasks': ['整理图纸', '拼接展墙', '核对编号']},
            'cutline': {'phrases': ['先打开图纸，', '标出入口。'], 'seconds': [1.9, 0.7, 2.3]},
        }
        self.assertEqual(set(self.scenes), set(edits))
        for key, data in self.scenes.items():
            with self.subTest(scene=key):
                pristine = deepcopy(data)
                self.assertIsNone(validate(key, data))
                end = 14.6 if key == 'compare' else 10.4
                original = digest(key, end, data)
                self.assertNotEqual(original, digest(key, 1.8, data))
                self.assertNotEqual(original, digest(key, end, dict(data, **edits[key])))
                self.assertEqual(original, digest(key, end, data))
                self.assertEqual(data, pristine)

    def test_rejects_missing_fields_and_private_state(self):
        for key, data in self.scenes.items():
            for field in data:
                with self.subTest(scene=key, missing=field), self.assertRaisesRegex(ValueError, field):
                    validate(key, {k:v for k, v in data.items() if k != field})
            with self.assertRaises(ValueError):
                validate(key, dict(data, _previous={}))
        with self.assertRaises(ValueError):
            validate('../paint', {})
        for t in [-1, 11.1, float('nan'), float('inf'), True, '0']:
            with self.assertRaises(ValueError):
                frame('desk', t, self.scenes['desk'])

    def test_invalid_values_do_not_become_visible_claims(self):
        for key, change in [('compare', {'labels': ['a', 'b']}), ('booking', {'price': -3}),
                            ('bill', {'months': 0}), ('paper', {'pick': 99}),
                            ('quote', {'date': '2025-02-29'}), ('desk', {'envelope': [2]*40}),
                            ('cutline', {'seconds': [1.0, 0, 1.0]})]:
            with self.subTest(scene=key), self.assertRaises(ValueError):
                validate(key, dict(self.scenes[key], **change))
        self.assertEqual(monthly(5760, 12), ('480', False))
        self.assertEqual(monthly(100, 3), ('33.33', True))

    def test_attached_waveform_and_chapter_handoff(self):
        previous = dict(self.scenes['desk'], number='07', envelope=[0.2, 0.6, 0.9, 0.4] * 20)
        cutline = dict(self.scenes['cutline'], previous=previous)
        self.assertEqual(digest('desk', 11, previous), digest('cutline', 0, cutline))
        self.assertNotEqual(digest('cutline', 2.9, cutline), digest('cutline', 2.9, self.scenes['cutline']))
        with self.assertRaises(ValueError):
            validate('cutline', dict(cutline, previous={}))

    def test_real_page_replacement_and_three_way_compare(self):
        with tempfile.TemporaryDirectory() as temp:
            paths = []
            colors = [(215, 25, 42), (12, 96, 39), (111, 65, 228), (255, 188, 7)]
            for i, color in enumerate(colors):
                path = Path(temp) / f'页面 {i}.png'
                Image.new('RGB', (320, 180), color).save(path)
                paths.append(str(path.resolve()))
            data = dict(self.scenes['compare'], images=paths)
            self.assertEqual(frame('compare', 15, data).getpixel((960, 525)), colors[-1])
            self.assertEqual(frame('compare', 9, data).getpixel((960, 525)), colors[1])
            three = dict(data, compare_only=True, images=paths[:3])
            last = frame('compare', 15, three)
            self.assertEqual([last.getpixel((375+585*i, 475)) for i in range(3)], colors[:3])
            with self.assertRaises(ValueError):
                validate('compare', dict(data, images=paths[:3]))
            with self.assertRaises(ValueError):
                validate('compare', dict(data, images=['https://example.org/p.png']*4))
            self.assertNotIn('_pages', data)


if __name__ == '__main__':
    unittest.main()
