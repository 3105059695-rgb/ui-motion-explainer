"""Inventory, validate and hash a portable ui-motion-fusion release (stdlib only)."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
from urllib.parse import unquote

MANIFEST = 'release-manifest.json'
STATE = '.install-state.json'
VERSION = '2026.12.31.3'
EXCLUDED_DIRS = {'.git', 'node_modules', '__pycache__', '.cache', 'cache', 'caches',
                 '.venv', 'venv', '.pytest_cache', '.mypy_cache', '.ruff_cache',
                 'runtime', 'runtimes', 'browser-cache'}
PRIVATE_NAMES = {'.env', 'keys', 'credentials', 'credentials.json', 'secrets.json',
                 'id_rsa', 'id_ed25519', '.npmrc', '.pypirc'}
PRIVATE_SUFFIXES = {'.pem', '.key', '.pfx', '.p12'}
# Keep migration support for schema 1 (including releases with thousands of old assets).
# The Fred-only policy is applied to the incoming payload, never to the old install ledger.
ENTRY_DOCUMENTS = ('SKILL.md', 'README.md', 'docs/install.md', 'references/solo-edit.md',
                   'references/paired-edit.md', 'references/aesthetic-preferences.md')
FRED_SCENES = ('compare', 'booking', 'bill', 'paper', 'quote', 'desk', 'cutline')
FONT_DIR = 'assets/modules/director/assets/studio/fonts/'
RUNTIME_FILES = (
    'VERSION', 'README.md', 'LICENSE', 'SKILL.md', 'agents/openai.yaml', 'docs/install.md',
    'install.py', 'Install-Windows.cmd', 'index.html',
    'scripts/ui.py', 'scripts/project_io.py', 'scripts/narration_align.py',
    'scripts/host_entries.py', 'scripts/release_manifest.py', 'scripts/verify_package.py', 'scripts/package.py',
    'scripts/solo_runtime.py', 'scripts/solo_edit.py', 'scripts/solo_render.py',
    'scripts/solo_materials.py', 'scripts/solo_story.py', 'scripts/fred_plan.py',
    'scripts/fred_native/__init__.py', 'scripts/paired_edit.py', 'scripts/pair_render.py',
    *(f'scripts/fred_native/{name}.py' for name in (*FRED_SCENES, 'ink', 'ledger', 'paint')),
    'scripts/pair_captions.py', 'scripts/pair_alignment.py',
    'references/aesthetic-preferences.md', 'references/solo-edit.md', 'references/paired-edit.md',
    'assets/reference-edits/pair-review.html', 'assets/approved-ui/solo-review.html',
    'assets/approved-ui/style.json', 'assets/approved-ui/ui-components.js',
    'assets/approved-ui/ui-definitions.js', 'assets/approved-ui/theme.js',
    FONT_DIR + 'NotoSansSC.ttf', FONT_DIR + 'NotoSansSC-OFL.txt',
    'assets/fred/showcase.mp4', 'assets/fred/showcase.json', 'assets/fred/guide.json', 'assets/fred/exhibition.json',
    *(f'assets/fred/{name}.jpg' for name in FRED_SCENES),
    'assets/fred/first.gif', 'assets/fred/first.jpg', 'assets/fred/stage.html', 'assets/fred/stage.js', 'assets/fred/SOURCE-NOTICES.txt',
    'assets/approved-ui/catalog.json', 'references/script-visual-planning.md',
    'references/material-choice-and-photo-direction.md',
)


def check_public_file(name: str) -> None:
    """Fail closed on stale motion packs and unreviewed media in the public tree."""
    path = PurePosixPath(name)
    if name in RUNTIME_FILES:
        return
    if name in {'.gitattributes', '.gitignore', '.github/workflows/validate-release.yml'}:
        return
    if name.startswith(('scripts/', 'tests/')) and path.suffix == '.py' and path.name.startswith('test_'):
        return
    if name.startswith(('assets/fred/', 'assets/approved-ui/')) and path.suffix in {
            '.json', '.js', '.css', '.html', '.md', '.txt', '.svg'} and path.name != 'live.html':
        return
    if name.startswith(('docs/', 'references/', 'licenses/')) and path.suffix in {'.md', '.txt'}:
        return
    if len(path.parts) == 1 and path.name in {'AGENTS.md', 'AI-START.md', 'START-HERE.md',
                                              'CREDITS.md', 'PROMPT.md', 'CHANGELOG.md', 'NOTICE'}:
        return
    raise ValueError(f'File outside the Fred release inventory: {name}')


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def is_link(path: Path) -> bool:
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_file_attributes', 0) & 0x400)


def relative_path(value: str) -> str:
    if not isinstance(value, str) or not value or '\\' in value or ':' in value:
        raise ValueError(f'Not a portable relative path: {value!r}')
    p = PurePosixPath(value)
    if p.is_absolute() or '..' in p.parts or str(p) != value or value in {'.', ''}:
        raise ValueError(f'Not a portable relative path: {value!r}')
    if any(part.endswith((' ', '.')) for part in p.parts):
        raise ValueError(f'Ambiguous Windows path: {value!r}')
    return value


def checked_path(root: Path, value: str) -> Path:
    value = relative_path(value)
    path = root / value
    cursor = root
    for component in PurePosixPath(value).parts:
        cursor = cursor / component
        if cursor.exists() or cursor.is_symlink():
            if is_link(cursor):
                raise ValueError(f'Links/reparse points are not portable: {value}')
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError(f'Path escapes release root: {value}')
    return path


def classify(value: str) -> str:
    parts = PurePosixPath(relative_path(value)).parts
    lower = [part.lower() for part in parts]
    # Author-machine account routes/documents are never release payload. Exclude
    # before traversing their contents; parent links still get checked_path checks.
    if (lower in (['references', 'resources.local.json'], ['references', 'resources.pack.json'])
            or lower[:2] == ['references', 'private-media']
            or lower == ['references', 'profiles', 'registry.local.json']
            or lower[:3] == ['references', 'profiles', 'local']):
        return 'excluded'
    for name in lower:
        if (name in PRIVATE_NAMES or name.startswith('.env.')
                or Path(name).suffix in PRIVATE_SUFFIXES):
            raise ValueError(f'Private credential/key path must be removed before release: {value}')
    if any(name in EXCLUDED_DIRS for name in lower):
        return 'excluded'
    if lower[-1] in {MANIFEST, STATE} or lower[-1].endswith(('.pyc', '.pyo')):
        return 'excluded'
    return 'included'


def inventory(root: Path) -> list[Path]:
    root = root.resolve()
    files = []
    for current, directories, names in os.walk(root, followlinks=False):
        base = Path(current)
        kept = []
        for name in sorted(directories):
            path = base / name
            relative = path.relative_to(root).as_posix()
            if classify(relative) == 'excluded':
                continue
            checked_path(root, relative)
            kept.append(name)
        directories[:] = kept
        for name in sorted(names):
            if name.lower() in {'.ds_store', 'desktop.ini', 'thumbs.db'}:
                continue
            path = base / name
            relative = path.relative_to(root).as_posix()
            if classify(relative) == 'excluded':
                continue
            checked_path(root, relative)
            if not path.is_file():
                raise ValueError(f'Unsupported release entry: {relative}')
            check_public_file(relative)
            files.append(path)
    return sorted(files, key=lambda p: p.relative_to(root).as_posix())


def read_json(path: Path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def validate_entry_links(root: Path) -> int:
    """Active docs must not send a fresh installation to absent sibling skills."""
    root = root.resolve()
    count = 0
    for name in ENTRY_DOCUMENTS:
        document = root / name
        if not document.is_file():
            continue
        for match in re.finditer(r'\[[^\]\n]*\]\(([^)\n]+)\)', document.read_text(encoding='utf-8-sig')):
            target = match.group(1).strip().strip('<>')
            if re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*://|^#|^mailto:', target):
                continue
            target = unquote(target.split('#', 1)[0])
            if not target:
                continue
            resolved = (document.parent / target).resolve()
            if not resolved.is_relative_to(root) or not resolved.exists():
                raise ValueError(f'Broken active documentation link: {name} -> {target}')
            count += 1
    return count


def validate_resources(root: Path, managed=None) -> dict:
    """Check the actual portable entry points, review views and Fred-only demonstration."""
    for name in RUNTIME_FILES:
        path = checked_path(root, name)
        if (managed is not None and name not in managed) or not path.is_file() or not path.stat().st_size:
            raise ValueError(f'Missing required release file: {name}')
    version = (root / 'VERSION').read_text(encoding='utf-8-sig').strip()
    skill = (root / 'SKILL.md').read_text(encoding='utf-8-sig')
    header = re.match(r'\A---\n(.*?)\n---(?:\n|$)', skill, re.S)
    if not header or not re.search(r'^name:[ \t]*ui-motion-fusion[ \t]*$', header[1], re.M):
        raise ValueError('SKILL.md must declare name: ui-motion-fusion')
    match = re.search(r'^[ \t]*version:[ \t]*["\']?([0-9.]+)["\']?[ \t]*$', header[1], re.M)
    if not match or match[1] != version:
        raise ValueError('SKILL.md version must match VERSION')
    if not read_json(root / 'assets/approved-ui/style.json'):
        raise ValueError('Empty UI style data')
    guide = read_json(root / 'assets/fred/guide.json')
    if (not isinstance(guide, list) or len(guide) != len(FRED_SCENES)
            or any(not isinstance(row, dict) or row.get('id') != name or row.get('sheet') != name + '.jpg'
                   for row, name in zip(guide, FRED_SCENES))):
        raise ValueError('Fred guide and scene sheets must match the seven supported scenes.')
    demo = read_json(root / 'assets/fred/showcase.json')
    scenes = demo.get('scenes', []) if isinstance(demo, dict) else []
    if (not isinstance(scenes, list) or len(scenes) != len(FRED_SCENES)
            or any(not isinstance(s, dict) or s.get('kind') != 'fred' or s.get('id') != name
                   for s, name in zip(scenes, FRED_SCENES))):
        raise ValueError('The showcase must cover the seven Fred scenes exactly once.')
    with (root / 'assets/fred/showcase.mp4').open('rb') as stream:
        if stream.read(8)[4:] != b'ftyp':
            raise ValueError('Invalid Fred showcase MP4 header')
    if (root / 'assets/reference-edits/pair-review.html').read_text(encoding='utf-8-sig').count('__PAIR_JSON__') != 1:
        raise ValueError('Missing paired review template placeholder')
    return {'skill_version': version, 'fred_scenes': len(scenes),
            'active_document_links': validate_entry_links(root)}


def read_manifest(root: Path) -> dict:
    data = read_json(checked_path(root, MANIFEST))
    if not isinstance(data, dict) or data.get('schema_version') != 1 or data.get('name') != 'ui-motion-fusion':
        raise ValueError('Unsupported release manifest')
    if not data.get('version') or not isinstance(data.get('files'), list) or not data['files']:
        raise ValueError('Incomplete release manifest')
    names = set()
    for row in data['files']:
        if not isinstance(row, dict):
            raise ValueError('Malformed release manifest entry')
        name = relative_path(row.get('path'))
        if classify(name) != 'included' or name.casefold() in names:
            raise ValueError(f'Forbidden or duplicate manifest path: {name}')
        names.add(name.casefold())
        if (type(row.get('size')) is not int or row['size'] < 0 or not isinstance(row.get('sha256'), str)
                or not re.fullmatch('[0-9a-f]{64}', row['sha256'])):
            raise ValueError(f'Invalid manifest metadata: {name}')
    return data


def verify_release(root: Path, *, exact: bool = True) -> dict:
    root = root.resolve()
    data = read_manifest(root)
    for row in data['files']:
        check_public_file(row['path'])
        path = checked_path(root, row['path'])
        if not path.is_file() or path.stat().st_size != row['size'] or sha256(path) != row['sha256']:
            raise ValueError(f'Release file hash mismatch: {row["path"]}')
    expected = {row['path'] for row in data['files']}
    if exact:
        actual = {path.relative_to(root).as_posix() for path in inventory(root)}
        if actual != expected:
            raise ValueError('Release inventory differs: ' + json.dumps({
                'unmanaged': sorted(actual - expected), 'missing': sorted(expected - actual)}, ensure_ascii=False))
    resources = validate_resources(root, expected)
    if data['version'] != resources['skill_version']:
        raise ValueError('Manifest version must match VERSION')
    return {'ok': True, 'version': data['version'], 'managed_files': len(data['files']),
            'bytes': sum(row['size'] for row in data['files']), **resources,
            'scope': 'Managed file integrity and portable required resources; not aesthetic or full A/V approval.'}


def build_manifest(root: Path, version: str | None = None) -> dict:
    root = root.resolve()
    resources = validate_resources(root)
    if version is None:
        version = resources['skill_version']
    if version != resources['skill_version']:
        raise ValueError('Requested version must match VERSION')
    files = inventory(root)
    if len({p.relative_to(root).as_posix().casefold() for p in files}) != len(files):
        raise ValueError('Release contains a case-insensitive filename collision')
    result = {'schema_version': 1, 'name': 'ui-motion-fusion', 'version': version,
              'resources': resources,
              'files': [{'path': path.relative_to(root).as_posix(), 'size': path.stat().st_size,
                         'sha256': sha256(path)} for path in files]}
    checked_path(root, MANIFEST).write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--version', default=VERSION)
    parser.add_argument('--write', action='store_true', help='Create/refresh after the release payload is finalized')
    args = parser.parse_args()
    if args.write:
        build_manifest(args.root, args.version)
    print(json.dumps(verify_release(args.root), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
