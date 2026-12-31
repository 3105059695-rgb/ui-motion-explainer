"""Build a checked portable ZIP from an explicitly finalized release manifest."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

from release_manifest import MANIFEST, checked_path, read_manifest, sha256, verify_release


def package(root: Path, output: Path) -> dict:
    if output.is_symlink():
        raise ValueError('Archive destination cannot be a symbolic link')
    root, output = root.resolve(), output.resolve()
    if output.exists():
        raise ValueError('Output already exists; select a new archive name')
    if output.is_relative_to(root):
        raise ValueError('Archive must be outside the skill directory')
    report = verify_release(root)
    rows = read_manifest(root)['files']
    expected = {row['path']: row['sha256'] for row in rows}
    expected[MANIFEST] = sha256(root / MANIFEST)
    with output.open('xb') as stream:
        with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for name in expected:
                archive.write(checked_path(root, name), 'ui-motion-fusion/' + name)
    with zipfile.ZipFile(output) as archive:
        if archive.namelist() != ['ui-motion-fusion/' + name for name in expected]:
            raise ValueError('Unexpected archive contents')
        for name, wanted in expected.items():
            digest = hashlib.sha256()
            with archive.open('ui-motion-fusion/' + name) as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(block)
            if digest.hexdigest() != wanted:
                raise ValueError('Archived file differs from the verified payload: ' + name)
    return {**report, 'archive': str(output), 'archive_bytes': output.stat().st_size}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(package(args.root, args.out), ensure_ascii=False, indent=2))
    except (ValueError, OSError, zipfile.BadZipFile) as error:
        parser.exit(1, str(error) + '\n')

if __name__ == '__main__':
    main()
