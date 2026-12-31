"""Exercise the offline planner and simulate opt-in downloads. No real install or network."""
from contextlib import redirect_stderr
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import solo_runtime as runtime


class SoloRuntimeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.cache = self.root / 'HF hub'
        self.tools = self.root / 'local tools'
        self.browser = self.root / 'browser'
        env = {'UI_MOTION_RUNTIME_HOME': str(self.root / 'runtime'),
               'HF_HUB_CACHE': str(self.cache), 'UI_MOTION_BROWSER': str(self.browser),
               'PLAYWRIGHT_BROWSERS_PATH': str(self.root / 'ms-playwright'),
               'UI_MOTION_FFMPEG': str(self.tools / 'ffmpeg'),
               'UI_MOTION_FFPROBE': str(self.tools / 'ffprobe'), 'PATH': ''}
        self.available = {'PIL', 'numpy', 'playwright', 'faster_whisper', 'pip'}
        self.stderr = io.StringIO()
        discover = runtime._browsers
        def fixture_browsers(playwright):
            return (p for p in discover(playwright) if p and self.root in Path(p).parents)
        for context in (patch.dict(os.environ, env, clear=True), patch.object(Path, 'home', return_value=self.root),
                        patch.object(runtime.shutil, 'which', return_value=None),
                        patch.object(runtime, '_browsers', side_effect=fixture_browsers),
                        patch.object(runtime, '_package', side_effect=self.package),
                        patch.object(runtime.subprocess, 'run', side_effect=AssertionError('unexpected process')),
                        redirect_stderr(self.stderr)):
            context.__enter__()
            self.addCleanup(context.__exit__, None, None, None)
        for path in (self.tools / 'ffmpeg', self.tools / 'ffprobe', self.browser):
            self.executable(path)

    def package(self, name, libraries):
        return libraries / name if name in self.available else None

    def executable(self, path):
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(b'fixture')
        path.chmod(0o700)

    def model(self, size):
        path = self.cache / f'models--Systran--faster-whisper-{size}/snapshots/reference'
        path.mkdir(exist_ok=True, parents=True)
        for name in ('config.json', 'tokenizer.json', 'vocabulary.txt'):
            (path / name).write_text('{}', encoding='utf-8')
        (path / 'model.bin').write_bytes(b'0' * 2048)
        return path

    def test_read_only_cache_selection_and_explicit_local_model(self):
        tiny = self.model('tiny')
        self.assertEqual(str(tiny), runtime.check()['model'])
        small = self.model('small')
        self.assertEqual(str(small), runtime.check()['model'])
        self.assertEqual(str(tiny), runtime.check('tiny')['model'])
        self.assertEqual(str(tiny), runtime.check(tiny)['model'])
        (small / 'tokenizer.json').unlink()
        self.assertEqual(str(tiny), runtime.check()['model'])
        bad = runtime.prepare(small, yes=True)
        self.assertIn('model', bad['missing'])
        self.assertIsNone(bad['plan']['model'])
        self.assertTrue(bad['plan']['blocked'])
        self.assertFalse((self.root / 'runtime').exists())

    def test_timed_input_omits_speech_and_model(self):
        self.available.remove('faster_whisper')
        with patch.object(runtime, '_model', side_effect=AssertionError('should not look for ASR')):
            receipt = runtime.prepare(needs_asr=False, yes=True)
        self.assertTrue(receipt['ready'])
        self.assertEqual([], receipt['plan']['pip'])
        self.assertEqual(0, receipt['plan']['estimated_download_mb'])
        self.assertIsNone(receipt['model'])

    def test_numpy_is_required_for_native_motion_even_with_word_timing(self):
        self.available.remove('numpy')
        receipt = runtime.check(needs_asr=False)
        self.assertEqual(['numpy'], receipt['missing'])
        self.assertEqual(['numpy>=1.24,<3'], receipt['plan']['pip'])

    def test_pair_exposes_tools_without_browser_or_model(self):
        runtime._libraries().mkdir(parents=True)
        with patch.object(sys, 'path', sys.path.copy()), patch.object(runtime, '_model',
                side_effect=AssertionError('unexpected ASR')), patch.object(runtime, '_browsers',
                side_effect=AssertionError('unexpected browser request')):
            report = runtime.activate_media_tools()
            self.assertEqual(str(self.tools / 'ffmpeg'), report['ffmpeg'])
            self.assertEqual(str(self.tools / 'ffprobe'), report['ffprobe'])
            self.assertIn(str(self.tools), os.get_exec_path())
            self.assertIn(str(runtime._libraries()), sys.path)

    def test_interactive_confirmation_does_not_claim_success_until_files_exist(self):
        with patch.object(sys, 'stdin', io.StringIO('yes')) as user, patch.object(user, 'isatty', return_value=True):
            with patch.object(runtime, '_run') as simulated:
                result = runtime.prepare()
        simulated.assert_called_once()
        self.assertEqual('incomplete', result['status'])
        self.assertFalse(result['ready'])
        self.assertIn('490 MB', self.stderr.getvalue())

    def test_offline_setting_or_refused_prompt_causes_no_writes(self):
        with patch.dict(os.environ, {'HF_HUB_OFFLINE': '1'}):
            self.assertTrue(runtime.prepare(yes=True)['plan']['blocked'])
        for answer, tty in [('n', True), ('y', False)]:
            with patch.object(sys, 'stdin', io.StringIO(answer)) as user, patch.object(user, 'isatty', return_value=tty):
                self.assertEqual('not-authorized', runtime.prepare()['status'])
        self.assertIn('490 MB', self.stderr.getvalue())
        self.assertFalse((self.root / 'runtime').exists())

    def test_opt_in_only_requests_missing_items_and_rechecks(self):
        self.available.remove('faster_whisper')
        calls = []
        def simulate(args, libraries):
            self.assertIn('MB', self.stderr.getvalue())
            calls.append(args)
            if args[:2] == ['-m', 'pip']:
                self.assertIn('--target', args)
                self.assertFalse(any('playwright' in arg or 'Pillow' in arg for arg in args))
                self.available.add('faster_whisper')
            else:
                self.assertEqual('tiny', args[-1])
                self.model('tiny')
        with patch.object(runtime, '_run', side_effect=simulate):
            result = runtime.prepare('tiny', yes=True)
            self.assertEqual('installed', result['status'])
            self.assertTrue(result['ready'])
            self.assertTrue(runtime.prepare('tiny', yes=True)['ready'])
        self.assertEqual(2, len(calls))

    def test_failed_browser_download_reports_failure_and_can_retry(self):
        self.browser.unlink()
        with patch.object(runtime, '_run', side_effect=subprocess.CalledProcessError(1, ['fixture'])):
            result = runtime.prepare(needs_asr=False, yes=True)
        self.assertFalse(result['ready'])
        self.assertEqual('chromium', result['failed_step'])
        self.assertEqual(['browser'], result['missing'])
        pattern = ('chrome-win64/chrome.exe' if os.name == 'nt' else
                   'chrome-mac/Chromium.app/Contents/MacOS/Chromium' if sys.platform == 'darwin'
                   else 'chrome-linux64/chrome')
        new_browser = self.root / 'ms-playwright/chromium-123' / pattern
        self.executable(new_browser)
        self.assertEqual(str(new_browser), runtime.check(needs_asr=False)['browser'])

    def test_wheel_binaries_and_process_local_activation(self):
        self.available.add('ffmpeg_binaries')
        library = runtime._libraries()
        for name in ('ffmpeg', 'ffprobe'):
            (self.tools / name).unlink()
            self.executable(library / 'ffmpeg_binaries/bin' / (name + ('.exe' if os.name == 'nt' else '')))
        result = runtime.check(needs_asr=False)
        self.assertTrue(result['ready'])
        with patch.object(sys, 'path', sys.path.copy()):
            runtime.activate(result)
            runtime.activate(result)
            self.assertEqual(1, sys.path.count(str(library)))
            self.assertEqual(str(library / 'ffmpeg_binaries/bin'), os.get_exec_path()[0])
            self.assertEqual(1, os.environ['PYTHONPATH'].split(os.pathsep).count(str(library)))

    def test_missing_pip_and_bad_local_model_never_start_install(self):
        self.available.clear()
        result = runtime.prepare(model='organization/repo', yes=True)
        self.assertFalse(result['ready'])
        self.assertIsNone(result['plan']['model'])
        self.assertTrue(any('pip' in item for item in result['plan']['blocked']))


if __name__ == '__main__':
    unittest.main()
