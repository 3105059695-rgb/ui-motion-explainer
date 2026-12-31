"""Offline regression tests for image discovery. No remote images or keys needed."""
import hashlib
import io
import json
import socket
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

import solo_materials as materials

try:
    from PIL import Image
except ImportError:
    Image = None


def photo(color):
    buf = io.BytesIO()
    Image.new('RGB', (720, 480), color).save(buf, 'PNG')
    return buf.getvalue()


def provided():
    return dict(url='https://cdn.example.org/one.png', source_url='https://example.org/gallery/1',
                credit='Example Studio', license_name='CC BY 4.0')


def provider_image(title, tag='cc0'):
    return {'title': title, 'license': tag, 'license_version': '1.0', 'creator': 'Author',
            'url': 'https://cdn.example.org/'+title.replace(' ', '-')+'.jpg',
            'foreign_landing_url': 'https://example.org/source',
            'license_url': 'https://creativecommons.org/publicdomain/zero/1.0/'}


class NetworkTests(unittest.TestCase):
    def setUp(self):
        cool = patch.dict(materials._cooldown, clear=True)
        cool.start()
        self.addCleanup(cool.stop)

    def test_private_input_never_reaches_provider(self):
        with patch.object(materials, '_get') as fetch:
            for q in ['我的地址是北京', '今天给大家介绍一个工具', 'Our private notes', 'https://a.example',
                      'person@example.org', '813 123 1234', 'D:/project/个人照片', '会议记录.txt',
                      'A long script sent as raw prose from this session', 'alice\nbob']:
                self.assertFalse(materials.search_candidates(q, online=True), q)
            self.assertFalse(materials.search_candidates('waterfall'))
            fetch.assert_not_called()

    def test_nonpublic_destinations_and_redirects(self):
        for url in ['file:///etc/hosts', 'http://host.example', 'https://foo.local/img',
                    'https://some.example:8080/data', 'https://10.0.0.1', 'https://[::1]/x',
                    'https://user:pass@host.example/', 'https://localhost', 'https://user@cdn.example',
                    'https://cdn.example/p?token=hidden']:
            with self.assertRaises(ValueError, msg=url):
                materials._url(url)
        for invalid in ['127.0.0.1', '169.254.169.254', '10.1.2.3', '::1', 'fe80::1',
                        '::ffff:127.0.0.1', '224.1.2.3']:
            answers = [(2, 1, 6, '', ('8.8.8.8', 443)), (2, 1, 6, '', (invalid, 443))]
            with patch.object(socket, 'getaddrinfo', return_value=answers), \
                    patch.object(socket, 'create_connection') as connect:
                with self.assertRaises(ValueError):
                    materials._get('https://media.example/1')
                connect.assert_not_called()
        with self.assertRaises(ValueError):
            materials._NoRedirect().redirect_request(None, None, 302, '', {}, 'https://another.example')

    def test_bounded_reads_reject_chunked_and_truncated_data(self):
        for size, content in [(100, b'1234'), (4, b'12'), (0, b''), (None, b'12345')]:
            stream = io.BytesIO(content)
            stream.status = 200
            stream.headers = {'Content-Length': str(size)} if size is not None else {}
            with self.assertRaises(ValueError):
                materials._body(stream, 4)
        stream = io.BytesIO(b'1234')
        stream.status, stream.headers = 200, {}
        self.assertEqual(materials._body(stream, 4), b'1234')

    def test_public_domain_title_and_metadata_ranking(self):
        responses = [provider_image('waterfall', 'by'), provider_image('Waterfall map'),
                     provider_image('Waterfall sign'), provider_image('Waterfall', 'by-nc'),
                     provider_image('Waterfall Logo'), provider_image('Waterfall in spring'),
                     dict(provider_image('Waterfall at dawn'), creator=None)]
        with patch.object(materials, '_json', return_value={'results': responses}):
            hits = materials.search_candidates('waterfall', online=True)
        self.assertEqual([h['title'] for h in hits], ['Waterfall in spring', 'waterfall'])
        self.assertTrue(materials._incidental('willow', "Willow's car"))
        self.assertEqual(materials._rank('cat', 'vacation photos'), 0)
        self.assertFalse(materials._incidental('road sign', 'red road sign'))

    def test_rate_limit_falls_back_to_independent_sources(self):
        error = urllib.error.HTTPError('https://api.openverse.org/', 429, '', {'Retry-After':'120'}, None)
        page = {'imageinfo':[{'url':'https://upload.wikimedia.org/1.jpg', 'mime':'image/jpeg',
                 'descriptionurl':'https://commons.wikimedia.org/wiki/File:Bridge.jpg',
                 'extmetadata':{'LicenseShortName':{'value':'Public domain'},
                                'Artist':{'value':'<b>Author</b>'}, 'ObjectName':{'value':'Bridge'}}}]}
        def fake(host, path, **kwargs):
            if host == 'api.openverse.org':
                raise error
            return {'query':{'pages':[page]}}
        events = []
        with patch.object(materials, '_json', side_effect=fake) as call:
            for _ in range(2):
                hit = materials.search_candidates('bridge', online=True, attempts=events)[0]
                self.assertEqual((hit['kind'], hit['credit']), ('commons', 'Author'))
        self.assertEqual(sum(c.args[0]=='api.openverse.org' for c in call.call_args_list), 1)
        self.assertEqual(events[0]['error'], 'HTTP 429')


@unittest.skipIf(Image is None, 'Image validation requires Pillow')
class ArchiveTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.out = self.root/'archive'

    def latest(self):
        return json.loads((self.out/materials.LOG).read_text(encoding='utf-8').splitlines()[-1])

    def test_rejected_prose_is_absent_from_receipt(self):
        with patch.object(materials, '_get') as get:
            self.assertIsNone(materials.obtain('我的地址是私人信息', self.out, online=True))
            get.assert_not_called()
        record = self.latest()
        self.assertEqual(record['query'], '')
        self.assertEqual(record['attempts'][-1]['step'], 'topic')

    def test_local_aliases_precedence_deduplication_and_resume(self):
        sub = self.root/'assets'/'电器'
        sub.mkdir(parents=True)
        image = photo('cyan')
        (sub/'00_laptop.JPG').write_bytes(image)
        (sub/'01_laptop.PNG').write_bytes(image)
        (sub/'02_laptop.png').write_bytes(photo('green'))
        with patch.object(materials, '_get') as fetch:
            item = materials.obtain('笔记本电脑', self.out, roots=self.root/'assets', online=True)
            self.assertEqual(item['kind'], 'local')
            self.assertTrue(item['source_url'].startswith('file:'))
            self.assertEqual(item['sha256'], hashlib.sha256(image).hexdigest())
            self.assertEqual((item['width'], item['height']), (720, 480))
            self.assertEqual(Path(item['path']).read_bytes(), image)
            self.assertEqual(materials.obtain('笔记本电脑', self.out), item)
            self.assertEqual(self.latest()['status'], 'cached')
            second = materials.obtain('laptop', self.out, roots=[sub], exclude=[item])
            self.assertNotEqual(item['sha256'], second['sha256'])
            self.assertEqual(len(list(self.out.glob('*.png'))), 2)
            fetch.assert_not_called()

    def test_bad_images_and_symlinks_are_skipped(self):
        path = self.root/'mountain.png'
        path.write_bytes(b'<html>not a photograph</html>')
        broken = self.root/'mountain-2.jpg'
        broken.write_bytes(photo('grey')[:80])
        self.assertIsNone(materials.obtain('mountain', self.out, roots=[self.root]))
        self.assertIn('error', self.latest()['attempts'][1])
        self.assertFalse(list(self.out.glob('*.png')))
        with patch.object(materials, 'MAX_PIXELS', 1024), self.assertRaises(ValueError):
            materials._inspect(photo('white'))
        with patch.object(materials, '_linked', return_value=True), self.assertRaises(ValueError):
            materials._read(path)

    def test_explicit_source_requires_permission_and_full_attribution(self):
        args = provided()
        with patch.object(materials, '_get') as get, patch.object(materials, '_resolve') as resolve:
            self.assertIsNone(materials.obtain('shoes', self.out, **args))
            for key in ('source_url', 'license_name', 'credit'):
                incomplete = dict(args)
                del incomplete[key]
                self.assertIsNone(materials.obtain('shoes', self.out, online=True, **incomplete))
            get.assert_not_called()
            resolve.assert_not_called()

    def test_explicit_record_cache_and_integrity(self):
        args = provided()
        with patch.object(materials, '_get', return_value=photo('red')) as call, \
                patch.object(materials, '_resolve', return_value='8.8.8.8'):
            record = materials.obtain('shoes', self.out, online=True, **args)
            self.assertEqual(record['source_url'], args['source_url'])
            self.assertEqual(record['license'], args['license_name'])
            self.assertEqual(materials.obtain('shoes', self.out), record)
            self.assertEqual(call.call_count, 1)
            self.assertIsNone(materials.obtain('shoes', self.out, exclude=[record['sha256']]))
            Path(record['path']).write_bytes(photo('green'))
            self.assertIsNone(materials.obtain('shoes', self.out))
            self.assertIsNone(materials.obtain('shoes', self.out, online=True, **args))
            self.assertEqual(Path(record['path']).read_bytes(), photo('green'))

    def test_failed_candidate_continues_and_records_reason(self):
        candidate = dict(provided(), kind='openverse', title='Palm', license='CC0')
        del candidate['license_name']
        hits = [candidate, dict(candidate, url='https://cdn.example.org/2.jpg')]
        with patch.object(materials, 'search_candidates', return_value=hits), \
                patch.object(materials, '_resolve', return_value='8.8.8.8'), \
                patch.object(materials, '_get', side_effect=[TimeoutError(), photo('yellow')]):
            result = materials.obtain('palm', self.out, online=True)
        self.assertEqual(result['url'], hits[1]['url'])
        self.assertEqual(self.latest()['attempts'][-1]['error'], 'TimeoutError')


if __name__ == '__main__':
    unittest.main()
