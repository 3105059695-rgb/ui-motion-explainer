"""Exercise real portable installation, safe updates and ZIP payload selection."""
from pathlib import Path
import importlib.util
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from release_manifest import MANIFEST, RUNTIME_FILES, build_manifest, validate_resources, verify_release
from package import package

spec = importlib.util.spec_from_file_location('fusion_installer', ROOT / 'install.py')
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


def write(root, relative, data='fixture'):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data) if isinstance(data, (dict, list)) else data, encoding='utf-8')


def fixture(root):
    root.mkdir(parents=True)
    for relative in ['install.py', 'Install-Windows.cmd', 'scripts/host_entries.py', 'scripts/solo_runtime.py',
                     'scripts/release_manifest.py', 'scripts/package.py',
                     'scripts/verify_package.py', 'scripts/scene_builder.py', 'scripts/scene_plan.py',
                     'scripts/style_registry.py', 'scripts/fredtalk_library.py', 'scripts/requirements.py',
                     'scripts/reference_bundle.py', 'scripts/reference_readiness.py',
                     'scripts/reference_overviews.py', 'scripts/resource_inventory.py']:
        destination = root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, destination)
    for relative in ['SKILL.md', 'agents/openai.yaml', 'scripts/ui.py', 'assets/core/source.js',
                     'references/library.md', 'references/aesthetic-preferences.md']:
        write(root, relative)
    write(root, 'references/requirements.json', {'schema_version': 1, 'documents': [
        {'id': 'fixture-entry', 'title': 'Fixture entry', 'path': 'SKILL.md'}]})
    write(root, 'references/resource-registry.json', {'modules': [
        {'id': 'core', 'path': '.', 'required': ['assets/core/source.js'],
         'commands': {'ui': 'scripts/ui.py'}, 'required_for_install': True},
        {'id': 'optional-private', 'path': 'assets/local-only',
         'required': ['missing.json'], 'required_for_install': False}]})
    # Small real images and one hash-verified source closure exercise the actual
    # release checks without copying the production media library into each test.
    pixel = base64.b64decode(
        'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a4zsAAAAASUVORK5CYII=')
    anchors = [{'frame': f'assets/fred/anchor-{i}.png'} for i in range(3)]
    for row in anchors:
        write(root, row['frame'])
        (root / row['frame']).write_bytes(pixel)
    write(root, 'references/evidence/fred-reference-approved-20261015.json', {
        'direction_contract': {'visual_calibration': {'anchors': anchors}}})
    direction_path = 'references/evidence/fred-default-correction-20261020.json'
    direction_id = 'fred-talk-default-20261020'
    write(root, direction_path, {
        'id': direction_id, 'status': 'user_selected_reference_direction',
        'direction_contract': {'summary': 'Fixture direction',
            'visual_calibration': {'view_before_design': True, 'anchors': anchors}}})
    write(root, 'references/evidence/library-entry-correction-20261020.json', {})
    write(root, 'references/profiles/registry.json', {
        'schema_version': 1, 'profiles': [], 'unified_production': {
            'enabled': True, 'profile_id': 'user-ui', 'direction_source': 'fred-talk-default',
            'guidance_path': 'references/aesthetic-preferences.md',
            'default_direction': {'id': direction_id, 'guidance_path': direction_path}}})
    library = 'assets/fredtalk-library'
    code = b'export const fixture = 1;\n'
    blob = hashlib.sha1(b'blob ' + str(len(code)).encode('ascii') + b'\0' + code).hexdigest()
    blob_path = library + '/blobs/' + blob + '.js'
    write(root, blob_path)
    (root / blob_path).write_bytes(code)
    source = {'upstream_path': 'projects/fixture/src/example.js', 'blob_path': blob_path,
              'git_blob': blob, 'sha256': hashlib.sha256(code).hexdigest(), 'bytes': len(code)}
    write(root, library + '/catalog.json', {'schema_version': 1, 'items': [{
        'id': 'fredtalk:fixture', 'reference_id': 'fixture', 'source_access': 'public',
        'archived': False, 'sources': [source], 'closure': [source]}]})
    for name in ['index.html', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'README.md',
                 'upstream-license-scope.md']:
        write(root, library + '/' + name)
    characters = ['assets/girl/identity-1.png', 'assets/girl/identity-2.png']
    scenes = [{'gallery_asset_id': str(i), 'image_path': f'assets/girl/scene-{i}.png'} for i in range(8)]
    for name in characters + [row['image_path'] for row in scenes]:
        write(root, name)
        (root / name).write_bytes(pixel)
    write(root, 'references/aigc-assets.json', {'style_sets': [{
        'id': 'qiuzhi-girl-painterly', 'character_references': characters,
        'approval': {'approved_asset_ids': [str(i) for i in range(8)]}, 'assets': scenes}]})
    # Resource validation checks presence here. Rendering uses the real distribution in the end-to-end test.
    for relative in RUNTIME_FILES:
        if not (root / relative).exists():
            write(root, relative, '{}' if relative.endswith('.json') else 'fixture')
    build_manifest(root, '1')
    return root


class InstallReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.source = fixture(self.base / 'download' / 'ui-motion-fusion')
        self.target = self.base / 'profile' / 'skills' / 'ui-motion-fusion'

    def install(self, **kwargs):
        return installer.install(self.source, self.target, **kwargs)

    def cli(self, *args, status=0, cmd=False, env=None):
        isolated = dict(os.environ, CODEX_HOME=str(self.base / '中文 Codex'),
                        WORKBUDDY_HOME=str(self.base / '中文 WorkBuddy'))
        isolated.update(env or {})
        command = ([str(self.source / 'Install-Windows.cmd')] if cmd else
                   [sys.executable, '-B', '-X', 'utf8', str(self.source / 'install.py')])
        result = subprocess.run([*command, '--brief', *args], env=isolated, cwd=self.base,
                                capture_output=True, text=True, encoding='utf-8', timeout=45)
        self.assertEqual(status, result.returncode, result.stderr + result.stdout)
        return result.stderr if status else json.loads(result.stdout)

    def test_codex_default_and_isolated_target_never_register_other_entries(self):
        other = self.base / '中文 WorkBuddy'
        codex = self.base / '中文 Codex'
        receipt = self.cli('--target', self.target)
        self.assertEqual(['custom'], list(receipt['entries']))
        self.assertFalse(codex.exists() or other.exists())
        self.cli('--target', self.target, '--slash', status=2)
        self.cli('--host', 'both', '--target', self.target, status=2)
        self.cli('--host', 'workbuddy', '--slash', status=2)
        self.assertFalse(codex.exists() or other.exists())
        receipt = self.cli()
        self.assertEqual(['codex'], list(receipt['entries']))
        self.assertFalse((codex / 'prompts').exists() or other.exists())

    def test_both_hosts_share_one_verified_package_and_prompt(self):
        args = ['--host', 'both', '--slash', '--update']
        result = self.cli(*args)
        entries = result['entries']
        primary = Path(result['target'])
        self.assertEqual('package', entries['codex']['kind'])
        self.assertEqual('forward', entries['workbuddy']['kind'])
        self.assertTrue(verify_release(primary, exact=False)['ok'])
        forward = Path(entries['workbuddy']['path'])
        self.assertEqual(['SKILL.md'], [path.name for path in forward.parent.iterdir()])
        self.assertIn(primary.as_posix() + '/SKILL.md', forward.read_text(encoding='utf-8'))
        self.assertIn('name: ui-motion-fusion', forward.read_text(encoding='utf-8'))
        prompt = self.base / '中文 Codex/prompts/ui-motion-fusion.md'
        self.assertEqual(prompt, Path(entries['slash']['path']))
        self.assertIn('$ARGUMENTS', prompt.read_text(encoding='utf-8'))
        repeat = self.cli(*args)
        self.assertEqual({'current'}, {value['status'] for value in repeat['entries'].values()})
        self.assertIsNone(repeat['backup'])
        self.assertIn('--host both', self.cli('--host', 'workbuddy', '--update', '--replace-modified', status=1))
        self.assertEqual(['SKILL.md'], [path.name for path in forward.parent.iterdir()])
        prompt.write_bytes(b'custom content')
        result = self.cli(*args)
        self.assertEqual('preserved-custom', result['entries']['slash']['status'])
        self.assertEqual(b'custom content', prompt.read_bytes())

    def test_workbuddy_first_then_join_and_upgrade(self):
        initial = self.cli('--host', 'workbuddy')
        self.assertFalse((self.base / '中文 Codex').exists())
        self.assertEqual(['workbuddy'], list(initial['entries']))
        write(self.source, 'SKILL.md', 'new revision')
        build_manifest(self.source, '2')
        both = self.cli('--host', 'both', '--update')
        self.assertEqual(initial['target'], both['target'])
        self.assertEqual('forward', both['entries']['codex']['kind'])
        self.assertEqual('updated', both['action'])
        self.assertEqual('new revision', (Path(initial['target']) / 'SKILL.md').read_text())
        self.assertFalse((self.base / '中文 Codex/prompts').exists())

    def test_preserves_custom_secondary_and_rejects_ambiguous_existing_packages(self):
        write(self.base, '中文 WorkBuddy/skills/ui-motion-fusion/SKILL.md', 'custom')
        self.assertIn('Existing entry preserved', self.cli('--host', 'both', '--slash', '--update', status=1))
        self.assertFalse((self.base / '中文 Codex').exists())
        self.assertEqual('custom', (self.base / '中文 WorkBuddy/skills/ui-motion-fusion/SKILL.md').read_text())
        other = {'WORKBUDDY_HOME': str(self.base / 'other')}
        self.cli('--host', 'workbuddy', env=other)
        self.cli('--host', 'codex')
        self.assertIn('Both hosts', self.cli('--host', 'both', '--update', env=other, status=1))

    def test_shared_homes_use_the_same_physical_entry(self):
        receipt = self.cli('--host', 'both', '--slash', env={'WORKBUDDY_HOME': str(self.base / '中文 Codex')})
        self.assertEqual(receipt['entries']['codex'], receipt['entries']['workbuddy'])
        self.assertEqual('package', receipt['entries']['codex']['kind'])

    def test_prompt_parent_link_aborts_before_install(self):
        codex = self.base / 'codex'
        root = codex / 'skills/ui-motion-fusion'
        (codex / 'prompts').mkdir(parents=True)
        with patch('release_manifest.is_link', side_effect=lambda path: path == codex / 'prompts'):
            with self.assertRaisesRegex(ValueError, 'Links/reparse'):
                installer.host_entries.plan({'codex': root}, slash=True)
        self.assertFalse(root.exists())

    def test_missing_render_tools_are_reported_and_no_home_writes_on_failure(self):
        result = self.cli('--host', 'workbuddy', env={'PATH': ''})
        self.assertEqual(['node', 'ffmpeg', 'ffprobe'], result['missing_render_tools'])
        write(self.source, 'SKILL.md', 'tampered')
        self.assertIn('hash mismatch', self.cli('--host', 'both', '--slash', '--update', status=1))
        self.assertFalse((self.base / '中文 Codex').exists())

    def test_runtime_is_opt_in_and_never_changes_isolated_installations(self):
        libraries = self.base / 'libraries'
        env = {'UI_MOTION_RUNTIME_HOME': str(libraries)}
        self.cli('--target', self.target, '--runtime', 'install', '--yes', env=env, status=2)
        self.cli('--host', 'both', '--runtime', 'check', '--yes', env=env, status=2)
        self.assertFalse(self.target.exists())
        normal = self.cli('--host', 'both', env=env)
        self.assertNotIn('runtime', normal)
        args = ['--host', 'both', '--update', '--runtime', 'check', '--model', self.base / 'missing']
        self.assertIn('Skill registered', self.cli(*args, env=env, status=3))
        self.assertFalse(libraries.exists())
        self.assertTrue(Path(normal['entries']['workbuddy']['path']).is_file())

    @unittest.skipUnless(os.name == 'nt', 'Windows launcher')
    def test_windows_cli_passes_arguments_and_exit_status_without_a_menu(self):
        result = self.cli('--host', 'workbuddy', cmd=True)
        self.assertEqual(['workbuddy'], list(result['entries']))
        self.assertIn('Use --update', self.cli('--host', 'workbuddy', cmd=True, status=1))

    @unittest.skipUnless(os.name == 'nt', 'Windows launcher')
    def test_windows_menu_can_cancel_and_register_both(self):
        env = dict(os.environ, CODEX_HOME=str(self.base / 'Codex'), WORKBUDDY_HOME=str(self.base / 'WorkBuddy'))
        def menu(choice):
            process = subprocess.run([str(self.source / 'Install-Windows.cmd')], cwd=self.base, env=env,
                                     input=choice + b'\r\n', capture_output=True, timeout=45)
            self.assertEqual(0, process.returncode, process.stdout + process.stderr)
        menu(b'Q')
        self.assertFalse((self.base / 'Codex').exists() or (self.base / 'WorkBuddy').exists())
        menu(b'3')
        self.assertTrue((self.base / 'Codex/prompts/ui-motion-fusion.md').is_file())
        self.assertTrue((self.base / 'Codex/skills/ui-motion-fusion' / MANIFEST).is_file())
        self.assertTrue((self.base / 'WorkBuddy/skills/ui-motion-fusion/SKILL.md').is_file())

    @unittest.skipUnless(os.name == 'nt', 'Windows launcher')
    def test_windows_offline_check_does_not_register_a_host(self):
        env = dict(os.environ, CODEX_HOME=str(self.base / 'Codex'), WORKBUDDY_HOME=str(self.base / 'WorkBuddy'),
                   UI_MOTION_MODEL=str(self.base / 'missing'))
        process = subprocess.run([str(self.source / 'Install-Windows.cmd')], cwd=self.base, env=env,
                                 input=b'5\r\n', capture_output=True, timeout=45)
        self.assertEqual(3, process.returncode, process.stdout + process.stderr)
        self.assertIn(b'"needs_asr": true', process.stdout)
        self.assertFalse((self.base / 'Codex').exists() or (self.base / 'WorkBuddy').exists())

    def private_pack(self):
        payload = b'private reference installation fixture'
        digest = hashlib.sha256(payload).hexdigest()
        name = 'references/private-media/' + digest + '.bin'
        write(self.source, name)
        (self.source / name).write_bytes(payload)
        write(self.source, 'references/resources.pack.json', {'schema_version': 1, 'private': True,
              'files': {'source-video:fixture': {'path': name, 'sha256': digest, 'size': len(payload)}}})
        return name, payload

    def test_private_reference_pack_installs_and_survives_public_update(self):
        name, payload = self.private_pack()
        self.install()
        self.assertEqual((self.target / name).read_bytes(), payload)
        mapping = json.loads((self.target / 'references/resources.pack.json').read_text(encoding='utf-8'))
        self.assertEqual(mapping['files']['source-video:fixture']['path'], name)
        (self.source / 'references/resources.pack.json').unlink()
        write(self.source, 'assets/core/source.js', 'updated fixture code')
        build_manifest(self.source, '2')
        self.install(update=True)
        self.assertEqual((self.target / name).read_bytes(), payload)
        self.assertEqual(json.loads((self.target / 'references/resources.pack.json').read_text(encoding='utf-8')), mapping)

    def test_tampered_private_pack_stops_before_install(self):
        name, _ = self.private_pack()
        (self.source / name).write_bytes(b'changed')
        with self.assertRaises(ValueError):
            self.install()
        self.assertFalse(self.target.exists())

    def test_release_rejects_missing_registered_requirement(self):
        manifest = {'schema_version': 1, 'documents': [
            {'id': 'current', 'title': 'Current requirement', 'path': 'references/current-only.md'}]}
        write(self.source, 'references/requirements.json', manifest)
        write(self.source, 'references/current-only.md', 'Required complete production instructions.')
        validate_resources(self.source)
        (self.source / 'references/current-only.md').unlink()
        with self.assertRaisesRegex(ValueError, 'Requirement document 1 is missing'):
            validate_resources(self.source)

    def test_release_tracks_registered_default_instead_of_historical_id(self):
        config_path = self.source / 'references/profiles/registry.json'
        config = json.loads(config_path.read_text(encoding='utf-8'))
        direction = config['unified_production']['default_direction']
        original = self.source / direction['guidance_path']
        evidence = json.loads(original.read_text(encoding='utf-8'))
        evidence['id'] = 'new-approved-body'
        direction.update(id=evidence['id'], guidance_path='references/evidence/new-body.json')
        write(self.source, direction['guidance_path'], evidence)
        write(self.source, 'references/profiles/registry.json', config)
        self.assertEqual('new-approved-body', validate_resources(self.source)['default_ui_direction'])
        # Existing history still ships; a missing current reference cannot fall back to it.
        (self.source / direction['guidance_path']).unlink()
        with self.assertRaises(ValueError):
            validate_resources(self.source)

    def test_new_install_with_spaces_and_chinese_path_and_cli(self):
        target = self.base / '中文 profile' / 'skills' / 'ui-motion-fusion'
        completed = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(self.source / 'install.py'),
                                    '--target', str(target), '--brief'], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(0, completed.returncode, completed.stderr)
        receipt = json.loads(completed.stdout)
        self.assertEqual('installed', receipt['action'])
        self.assertIn('ready', receipt['production_readiness'])
        self.assertLess(len(completed.stdout), 1000)
        self.assertTrue(verify_release(target, exact=False)['ok'])
        self.assertEqual(['ui-motion-fusion'], [p.name for p in target.parent.iterdir()])

    def test_update_requires_explicit_flag_and_does_not_change_files(self):
        self.install()
        write(self.source, 'SKILL.md', 'new rules')
        build_manifest(self.source, '2')
        with self.assertRaisesRegex(ValueError, 'Use --update'):
            self.install()
        self.assertEqual('fixture', (self.target / 'SKILL.md').read_text())

    def test_update_preserves_user_files_and_private_local_overrides(self):
        self.install()
        write(self.target, 'local-profile.json', {'private_setting': True})
        write(self.target, '.env', 'TOKEN=private_fixture_value')
        write(self.target, 'references/profiles/registry.local.json', {'schema_version': 1, 'profiles': []})
        write(self.target, 'references/resources.local.json', {'schema_version': 1, 'modules': {}, 'files': {}})
        write(self.target, 'references/profiles/local/private-account.md', 'keep local account rules')
        write(self.source, 'SKILL.md', 'new rules')
        build_manifest(self.source, '2')
        result = self.install(update=True)
        self.assertEqual('updated', result['action'])
        self.assertEqual('new rules', (self.target / 'SKILL.md').read_text())
        self.assertTrue((self.target / 'local-profile.json').is_file())
        self.assertEqual('TOKEN=private_fixture_value', (self.target / '.env').read_text())
        self.assertEqual({'schema_version': 1, 'profiles': []}, json.loads(
            (self.target / 'references/profiles/registry.local.json').read_text()))
        self.assertEqual('keep local account rules', (self.target / 'references/profiles/local/private-account.md').read_text())
        self.assertEqual({'schema_version': 1, 'modules': {}, 'files': {}}, json.loads(
            (self.target / 'references/resources.local.json').read_text()))
        backup = Path(result['backup'])
        self.assertFalse(backup.is_relative_to(self.target.parent))
        self.assertEqual('fixture', (backup / 'files/SKILL.md').read_text())
        self.assertEqual(['ui-motion-fusion'], [p.name for p in self.target.parent.iterdir()])

    def test_modified_managed_file_blocks_whole_update_then_explicit_backup(self):
        self.install()
        write(self.target, 'SKILL.md', 'user custom rules')
        write(self.source, 'SKILL.md', 'new official rules')
        write(self.source, 'added.txt', 'new file')
        build_manifest(self.source, '2')
        with self.assertRaisesRegex(ValueError, 'Modified managed files'):
            self.install(update=True)
        self.assertEqual('user custom rules', (self.target / 'SKILL.md').read_text())
        self.assertFalse((self.target / 'added.txt').exists())
        result = self.install(update=True, replace_modified=True)
        self.assertIn('SKILL.md', result['replaced_local_modifications'])
        self.assertEqual('user custom rules', (Path(result['backup']) / 'files/SKILL.md').read_text())

    def test_unmanaged_legacy_collision_is_never_silently_overwritten(self):
        self.target.mkdir(parents=True)
        write(self.target, 'SKILL.md', 'legacy customized skill')
        write(self.target, 'personal.txt', 'keep me')
        with self.assertRaisesRegex(ValueError, 'local-name collisions'):
            self.install(update=True)
        result = self.install(update=True, replace_modified=True)
        self.assertEqual('keep me', (self.target / 'personal.txt').read_text())
        self.assertEqual('legacy customized skill', (Path(result['backup']) / 'files/SKILL.md').read_text())

    def test_removed_managed_files_backup_and_modified_obsolete_files_stay(self):
        write(self.source, 'obsolete.txt', 'old release file')
        write(self.source, 'custom-obsolete.txt', 'old release file')
        build_manifest(self.source, '1')
        self.install()
        write(self.target, 'custom-obsolete.txt', 'local edits')
        (self.source / 'obsolete.txt').unlink()
        (self.source / 'custom-obsolete.txt').unlink()
        build_manifest(self.source, '2')
        result = self.install(update=True)
        self.assertFalse((self.target / 'obsolete.txt').exists())
        self.assertEqual('old release file', (Path(result['backup']) / 'files/obsolete.txt').read_text())
        self.assertEqual('local edits', (self.target / 'custom-obsolete.txt').read_text())
        self.assertEqual(['custom-obsolete.txt'], result['preserved_modified_obsolete_files'])

    def test_failed_update_restores_previous_files_and_manifest(self):
        write(self.source, 'a-change.txt', 'old')
        build_manifest(self.source, '1')
        self.install()
        manifest_before = (self.target / MANIFEST).read_bytes()
        write(self.source, 'a-change.txt', 'new')
        write(self.source, 'b-added.txt', 'new')
        write(self.source, 'z-fail.txt', 'new')
        build_manifest(self.source, '2')
        real_copy = shutil.copy2
        def failing_copy(source, destination, *args, **kwargs):
            if (Path(destination).resolve() == (self.target / 'z-fail.txt').resolve()
                    and '.ui-motion-fusion-incoming-' in str(source)):
                raise OSError('fixture simulated disk error')
            return real_copy(source, destination, *args, **kwargs)
        with patch.object(installer.shutil, 'copy2', side_effect=failing_copy):
            with self.assertRaisesRegex(RuntimeError, 'rolled_back'):
                self.install(update=True)
        self.assertEqual('old', (self.target / 'a-change.txt').read_text())
        self.assertFalse((self.target / 'b-added.txt').exists())
        self.assertEqual(manifest_before, (self.target / MANIFEST).read_bytes())
        self.assertTrue(verify_release(self.target, exact=False)['ok'])

    def test_package_excludes_caches_git_dependencies_and_installer_state(self):
        for name in ['.git/config', 'node_modules/example/index.js', '.cache/render.bin',
                     'scripts/__pycache__/test.pyc', '.venv/python.exe', 'runtime/python.exe',
                     '.install-state.json']:
            write(self.source, name)
        build_manifest(self.source)
        archive = self.base / 'release.zip'
        package(self.source, archive)
        with zipfile.ZipFile(archive) as zip_file:
            names = zip_file.namelist()
        self.assertTrue(all(name.startswith('ui-motion-fusion/') for name in names))
        self.assertFalse(any('/.git/' in name or '/node_modules/' in name or '/.cache/' in name
                             or '__pycache__' in name or '/runtime/' in name or '/.venv/' in name
                             or name.endswith('.install-state.json') for name in names))
        with self.assertRaisesRegex(ValueError, 'already exists'):
            package(self.source, archive)

    def test_manifest_rejects_private_keys_missing_visuals_and_hash_changes(self):
        write(self.source, '.env', 'TOKEN=not_real')
        with self.assertRaisesRegex(ValueError, 'Private credential'):
            build_manifest(self.source)
        (self.source / '.env').unlink()
        write(self.source, 'keys/token.txt', 'not_real')
        with self.assertRaisesRegex(ValueError, 'Private credential'):
            build_manifest(self.source)
        shutil.rmtree(self.source / 'keys')
        (self.source / 'assets/girl/identity-1.png').unlink()
        with self.assertRaisesRegex(ValueError, 'Missing approved girl image'):
            build_manifest(self.source)
        write(self.source, 'assets/girl/identity-1.png')
        write(self.source, 'SKILL.md', 'tampered')
        with self.assertRaisesRegex(ValueError, 'hash mismatch'):
            verify_release(self.source)

    def test_machine_local_account_routes_and_docs_never_enter_release_payload(self):
        local_files = ['references/resources.local.json', 'references/profiles/registry.local.json',
                       'references/profiles/local/fangmu.md',
                       'references/profiles/local/nested/account.json',
                       'references/profiles/local/keys/private-fixture.txt']
        for name in local_files:
            write(self.source, name, 'private local fixture')
        manifest = build_manifest(self.source)
        names = {row['path'] for row in manifest['files']}
        self.assertFalse(names.intersection(local_files))
        self.assertTrue(verify_release(self.source)['ok'])
        archive = self.base / 'without-local-accounts.zip'
        package(self.source, archive)
        with zipfile.ZipFile(archive) as zip_file:
            members = set(zip_file.namelist())
        self.assertFalse(any('ui-motion-fusion/' + name in members for name in local_files))
        self.install()
        self.assertTrue(all(not (self.target / name).exists() for name in local_files))

    def test_manifest_cannot_explicitly_include_a_machine_local_override(self):
        name = 'references/profiles/registry.local.json'
        write(self.source, name, 'private fixture')
        manifest_path = self.source / MANIFEST
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        manifest['files'].append({'path': name, 'size': 15, 'sha256': '0' * 64})
        write(self.source, MANIFEST, manifest)
        with self.assertRaisesRegex(ValueError, 'Forbidden or duplicate manifest path'):
            verify_release(self.source)

    def test_active_library_cannot_link_to_missing_or_external_old_skill(self):
        write(self.source, 'references/library.md', '[old](../../../old-skill/SKILL.md)')
        with self.assertRaisesRegex(ValueError, 'Broken active documentation link'):
            build_manifest(self.source)
        write(self.source, 'references/library.md', '[source](../assets/core/source.js)')
        build_manifest(self.source)
        self.assertEqual(1, verify_release(self.source)['active_document_links'])

    def test_private_profile_exclusion_does_not_bypass_parent_link_guard(self):
        write(self.source, 'references/profiles/registry.local.json', 'private fixture')
        parent = (self.source / 'references/profiles').resolve()
        # Exercise the traversal guard without requiring OS symlink privilege.
        with patch('release_manifest.is_link', side_effect=lambda path: path.resolve() == parent):
            with self.assertRaisesRegex(ValueError, 'Links/reparse'):
                build_manifest(self.source)

    def test_rejects_escaping_symlinks_when_platform_allows(self):
        outside = self.base / 'outside.txt'
        outside.write_text('private', encoding='utf-8')
        link = self.source / 'escape.txt'
        try:
            link.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest('Creating symlinks needs OS permission on this host')
        with self.assertRaisesRegex(ValueError, 'Links/reparse'):
            build_manifest(self.source)

    def test_rejects_skills_parent_as_install_target(self):
        with self.assertRaisesRegex(ValueError, 'directory itself'):
            installer.install(self.source, self.target.parent)

    def test_optional_external_module_is_not_a_portable_install_dependency(self):
        registry_path = self.source / 'references/resource-registry.json'
        registry = json.loads(registry_path.read_text(encoding='utf-8'))
        registry['modules'].append({
            'id': 'base-local', 'path': '../ui-motion-explainer',
            'required': ['scripts/render_portable.py'],
            'required_for_install': False})
        write(self.source, 'references/resource-registry.json', registry)
        self.assertEqual(['core'], validate_resources(self.source)['required_modules'])
        build_manifest(self.source)
        self.assertEqual('installed', self.install()['action'])
        registry['modules'][-1]['required_for_install'] = True
        write(self.source, 'references/resource-registry.json', registry)
        with self.assertRaisesRegex(ValueError, 'Not a portable relative path'):
            validate_resources(self.source)


if __name__ == '__main__':
    unittest.main()
