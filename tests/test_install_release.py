"""Exercise real portable installation, safe updates and ZIP payload selection."""
from pathlib import Path
import importlib.util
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
from release_manifest import FRED_SCENES, MANIFEST, RUNTIME_FILES, build_manifest, verify_release
from package import package

spec = importlib.util.spec_from_file_location('fusion_installer', ROOT / 'install.py')
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


def write(root, relative, data='fixture'):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data) if isinstance(data, (dict, list)) else data, encoding='utf-8')


def refresh_manifest(root, version):
    write(root, 'VERSION', version)
    write(root, 'SKILL.md', f'---\nname: ui-motion-fusion\ndescription: Fixture\nmetadata:\n  version: "{version}"\n---\nFixture')
    return build_manifest(root, version)


def fixture(root):
    # Run the real installer and packaging code, but never duplicate production
    # media or modify any installed Skill. Fake bytes only test the manifest.
    root.mkdir(parents=True)
    for relative in RUNTIME_FILES:
        write(root, relative)
    for relative in ('install.py', 'Install-Windows.cmd', 'scripts/host_entries.py',
                     'scripts/solo_runtime.py', 'scripts/release_manifest.py',
                     'scripts/package.py', 'scripts/verify_package.py'):
        shutil.copy2(ROOT / relative, root / relative)
    write(root, 'assets/fred/showcase.json', {'scenes': [{'kind': 'fred', 'id': name} for name in FRED_SCENES]})
    write(root, 'assets/fred/guide.json', [{'id': name, 'sheet': name + '.jpg'} for name in FRED_SCENES])
    write(root, 'assets/approved-ui/style.json', {'font': 'fixture'})
    (root / 'assets/fred/showcase.mp4').write_bytes(b'\x00\x00\x00\x14ftypfixture')
    write(root, 'assets/reference-edits/pair-review.html', '<script>const data=__PAIR_JSON__</script>')
    refresh_manifest(root, '1')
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
        write(self.source, 'README.md', 'new revision')
        refresh_manifest(self.source, '2')
        both = self.cli('--host', 'both', '--update')
        self.assertEqual(initial['target'], both['target'])
        self.assertEqual('forward', both['entries']['codex']['kind'])
        self.assertEqual('updated', both['action'])
        self.assertEqual('new revision', (Path(initial['target']) / 'README.md').read_text())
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
        self.assertEqual(['ffmpeg', 'ffprobe'], result['missing_render_tools'])
        write(self.source, 'README.md', 'tampered')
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
        write(self.source, 'README.md', 'new rules')
        refresh_manifest(self.source, '2')
        with self.assertRaisesRegex(ValueError, 'Use --update'):
            self.install()
        self.assertEqual('fixture', (self.target / 'README.md').read_text())

    def test_update_preserves_user_files_and_private_local_overrides(self):
        self.install()
        write(self.target, 'local-profile.json', {'private_setting': True})
        write(self.target, '.env', 'TOKEN=private_fixture_value')
        write(self.target, 'references/profiles/registry.local.json', {'schema_version': 1, 'profiles': []})
        write(self.target, 'references/resources.local.json', {'schema_version': 1, 'modules': {}, 'files': {}})
        write(self.target, 'references/profiles/local/private-account.md', 'keep local account rules')
        write(self.source, 'README.md', 'new rules')
        refresh_manifest(self.source, '2')
        result = self.install(update=True)
        self.assertEqual('updated', result['action'])
        self.assertEqual('new rules', (self.target / 'README.md').read_text())
        self.assertTrue((self.target / 'local-profile.json').is_file())
        self.assertEqual('TOKEN=private_fixture_value', (self.target / '.env').read_text())
        self.assertEqual({'schema_version': 1, 'profiles': []}, json.loads(
            (self.target / 'references/profiles/registry.local.json').read_text()))
        self.assertEqual('keep local account rules', (self.target / 'references/profiles/local/private-account.md').read_text())
        self.assertEqual({'schema_version': 1, 'modules': {}, 'files': {}}, json.loads(
            (self.target / 'references/resources.local.json').read_text()))
        backup = Path(result['backup'])
        self.assertFalse(backup.is_relative_to(self.target.parent))
        self.assertEqual('fixture', (backup / 'files/README.md').read_text())
        self.assertEqual(['ui-motion-fusion'], [p.name for p in self.target.parent.iterdir()])

    def test_modified_managed_file_blocks_whole_update_then_explicit_backup(self):
        self.install()
        write(self.target, 'README.md', 'user custom rules')
        write(self.source, 'README.md', 'new official rules')
        write(self.source, 'docs/added.md', 'new file')
        refresh_manifest(self.source, '2')
        with self.assertRaisesRegex(ValueError, 'Modified managed files'):
            self.install(update=True)
        self.assertEqual('user custom rules', (self.target / 'README.md').read_text())
        self.assertFalse((self.target / 'docs/added.md').exists())
        result = self.install(update=True, replace_modified=True)
        self.assertIn('README.md', result['replaced_local_modifications'])
        self.assertEqual('user custom rules', (Path(result['backup']) / 'files/README.md').read_text())

    def test_unmanaged_legacy_collision_is_never_silently_overwritten(self):
        self.target.mkdir(parents=True)
        write(self.target, 'README.md', 'legacy customized skill')
        write(self.target, 'personal.txt', 'keep me')
        with self.assertRaisesRegex(ValueError, 'local-name collisions'):
            self.install(update=True)
        result = self.install(update=True, replace_modified=True)
        self.assertEqual('keep me', (self.target / 'personal.txt').read_text())
        self.assertEqual('legacy customized skill', (Path(result['backup']) / 'files/README.md').read_text())

    def test_removed_managed_files_backup_and_modified_obsolete_files_stay(self):
        write(self.source, 'docs/obsolete.md', 'old release file')
        write(self.source, 'docs/custom-obsolete.md', 'old release file')
        refresh_manifest(self.source, '1')
        self.install()
        write(self.target, 'docs/custom-obsolete.md', 'local edits')
        (self.source / 'docs/obsolete.md').unlink()
        (self.source / 'docs/custom-obsolete.md').unlink()
        refresh_manifest(self.source, '2')
        result = self.install(update=True)
        self.assertFalse((self.target / 'docs/obsolete.md').exists())
        self.assertEqual('old release file', (Path(result['backup']) / 'files/docs/obsolete.md').read_text())
        self.assertEqual('local edits', (self.target / 'docs/custom-obsolete.md').read_text())
        self.assertEqual(['docs/custom-obsolete.md'], result['preserved_modified_obsolete_files'])

    def test_failed_update_restores_previous_files_and_manifest(self):
        write(self.source, 'docs/a-change.md', 'old')
        refresh_manifest(self.source, '1')
        self.install()
        manifest_before = (self.target / MANIFEST).read_bytes()
        write(self.source, 'docs/a-change.md', 'new')
        write(self.source, 'docs/b-added.md', 'new')
        write(self.source, 'docs/z-fail.md', 'new')
        refresh_manifest(self.source, '2')
        real_copy = shutil.copy2
        def failing_copy(source, destination, *args, **kwargs):
            if (Path(destination).resolve() == (self.target / 'docs/z-fail.md').resolve()
                    and '.ui-motion-fusion-incoming-' in str(source)):
                raise OSError('fixture simulated disk error')
            return real_copy(source, destination, *args, **kwargs)
        with patch.object(installer.shutil, 'copy2', side_effect=failing_copy):
            with self.assertRaisesRegex(RuntimeError, 'rolled_back'):
                self.install(update=True)
        self.assertEqual('old', (self.target / 'docs/a-change.md').read_text())
        self.assertFalse((self.target / 'docs/b-added.md').exists())
        self.assertEqual(manifest_before, (self.target / MANIFEST).read_bytes())
        self.assertTrue(verify_release(self.target, exact=False)['ok'])

    def test_new_personal_edit_during_legacy_backup_is_not_removed(self):
        name = 'docs/retiring.md'
        write(self.source, name, 'old')
        refresh_manifest(self.source, '1')
        self.install()
        (self.source / name).unlink()
        refresh_manifest(self.source, '2')
        save = installer.write_json
        def during_backup(path, data):
            save(path, data)
            if data.get('status') == 'backup_ready':
                write(self.target, name, 'personal edit')
        with patch.object(installer, 'write_json', side_effect=during_backup):
            result = self.install(update=True)
        self.assertEqual('personal edit', (self.target / name).read_text())
        self.assertEqual([name], result['preserved_modified_obsolete_files'])
        self.assertEqual([], result['removed_unmodified_obsolete_files'])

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

    def test_active_docs_cannot_link_to_absent_old_skill(self):
        write(self.source, 'references/solo-edit.md', '[old](../../../old-skill/SKILL.md)')
        with self.assertRaisesRegex(ValueError, 'Broken active documentation link'):
            build_manifest(self.source)
        write(self.source, 'references/solo-edit.md', '[source](../assets/approved-ui/style.json)')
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

    def test_fred_only_incoming_and_schema_one_migration(self):
        # A real old ledger contains retired assets which no new release may include.
        legacy = ['SKILL.md', 'scripts/director.py', 'assets/fredtalk-library/catalog.json',
                  'references/capability-catalog.json']
        rows = []
        for name in legacy:
            write(self.target, name, 'managed old bytes')
            data = (self.target / name).read_bytes()
            rows.append({'path': name, 'sha256': hashlib.sha256(data).hexdigest(), 'size': len(data)})
        write(self.target, MANIFEST, {'schema_version': 1, 'name': 'ui-motion-fusion',
                                     'version': '2026.12.31.2', 'files': rows})
        write(self.target, legacy[2], 'user changes')
        write(self.target, legacy[3], 'personal catalog')
        write(self.target, 'references/resources.pack.json', 'local pack metadata')
        write(self.target, 'references/private-media/recording.wav', 'private bytes')
        result = self.install(update=True)
        self.assertEqual('updated', result['action'])
        self.assertFalse((self.target / legacy[1]).exists())
        self.assertEqual('managed old bytes', (Path(result['backup']) / 'files' / legacy[1]).read_text())
        self.assertEqual(set(legacy[2:]), set(result['preserved_modified_obsolete_files']))
        self.assertEqual('user changes', (self.target / legacy[2]).read_text())
        self.assertEqual('personal catalog', (self.target / legacy[3]).read_text())
        self.assertEqual('private bytes', (self.target / 'references/private-media/recording.wav').read_text())
        self.assertEqual('local pack metadata', (self.target / 'references/resources.pack.json').read_text())
        self.assertTrue(verify_release(self.target, exact=False)['ok'])
        write(self.source, legacy[2], 'forbidden old motions')
        with self.assertRaisesRegex(ValueError, 'outside the Fred release'):
            build_manifest(self.source)

    def test_release_rejects_missing_or_wrong_fred_demo(self):
        write(self.source, 'assets/fred/showcase.json', {'scenes': [{'kind': 'old-library', 'id': 'old'}]})
        with self.assertRaisesRegex(ValueError, 'seven Fred scenes'):
            build_manifest(self.source)
        (self.source / 'assets/fred/guide.json').unlink()
        with self.assertRaisesRegex(ValueError, 'Missing required release file'):
            build_manifest(self.source)

    def test_version_and_receipt_consistency(self):
        with self.assertRaisesRegex(ValueError, 'version must match'):
            build_manifest(self.source, '9')
        write(self.source, 'VERSION', '2')
        with self.assertRaisesRegex(ValueError, 'SKILL.md version'):
            build_manifest(self.source)

    def test_private_keys_cannot_ship(self):
        write(self.source, 'references/credentials.json', 'fixture')
        with self.assertRaisesRegex(ValueError, 'Private credential'):
            build_manifest(self.source)

    def test_zip_has_required_files_and_verified_bytes(self):
        archive = self.base / 'public.zip'
        report = package(self.source, archive)
        self.assertEqual(7, report['fred_scenes'])
        with zipfile.ZipFile(archive) as z:
            self.assertTrue({'ui-motion-fusion/' + p for p in RUNTIME_FILES}.issubset(set(z.namelist())))
            self.assertIn('ui-motion-fusion/' + MANIFEST, z.namelist())

    def test_zip_detects_a_file_changed_during_packaging(self):
        archive = self.base / 'changed.zip'
        save = zipfile.ZipFile.write
        def changing_file(bundle, file, name):
            if name == 'ui-motion-fusion/README.md':
                write(self.source, 'README.md', 'edited after verification')
            return save(bundle, file, name)
        with patch.object(zipfile.ZipFile, 'write', changing_file):
            with self.assertRaisesRegex(ValueError, 'Archived file differs'):
                package(self.source, archive)

    def test_new_manifest_cannot_reintroduce_unlisted_legacy_files(self):
        name = 'assets/semantic-motion/legacy.js'
        write(self.source, name, 'old')
        blob = (self.source / name).read_bytes()
        data = json.loads((self.source / MANIFEST).read_text(encoding='utf-8'))
        data['files'].append({'path': name, 'sha256': hashlib.sha256(blob).hexdigest(), 'size': len(blob)})
        write(self.source, MANIFEST, data)
        with self.assertRaisesRegex(ValueError, 'outside the Fred release'):
            self.install()
        self.assertFalse(self.target.exists())


if __name__ == '__main__':
    unittest.main()
