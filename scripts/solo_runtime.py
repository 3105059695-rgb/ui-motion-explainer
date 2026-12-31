"""Offline discovery and explicit, per-user setup for one narrated video."""
from __future__ import annotations

import argparse
from importlib.machinery import PathFinder
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import sysconfig


# Approximate download budgets in decimal MB, including typical dependencies.
MODELS = {'small': 490, 'base': 150, 'tiny': 80, 'medium': 1540}
PACKAGES = {
    'Pillow': ('PIL', 'Pillow>=10,<13', 15),
    'numpy': ('numpy', 'numpy>=1.24,<3', 25),
    'playwright': ('playwright', 'playwright>=1.50,<2', 60),
    'faster-whisper': ('faster_whisper', 'faster-whisper>=1.1,<2', 200),
}
FFMPEG_WHEEL = 'ffmpeg-binaries-compat==1.1.0'


def _libraries() -> Path:
    home = os.getenv('UI_MOTION_RUNTIME_HOME')
    if not home:
        data = os.getenv('LOCALAPPDATA') or os.getenv('XDG_DATA_HOME') or Path.home() / '.local/share'
        home = Path(data) / 'ui-motion-fusion' / 'solo'
    return Path(home).expanduser().absolute() / (sys.implementation.cache_tag + '-' + sysconfig.get_platform())


def _package(name: str, libraries: Path) -> Path | None:
    # Inspect package locations without importing a browser driver or an ASR library.
    spec = PathFinder.find_spec(name, [str(libraries), *sys.path])
    if spec and spec.origin and spec.submodule_search_locations:
        return Path(spec.origin).resolve().parent
    return None


def _executable(candidates) -> str | None:
    for value in candidates:
        if value:
            path = Path(value).expanduser()
            if path.is_file() and os.access(path, os.X_OK):
                return str(path.absolute())
    return None


def _media_tools(libraries: Path) -> dict:
    names = ('ffmpeg', 'ffprobe')
    found = {name: _executable([os.getenv('UI_MOTION_' + name.upper()), shutil.which(name)])
             for name in names}
    if all(found.values()):
        return found
    folders = [Path(path).parent for path in found.values() if path]
    for package in ('ffmpeg_binaries', 'ffmpeg'):
        root = _package(package, libraries)
        if root:
            folders.extend(p.parent for p in root.rglob('ffmpeg.exe' if os.name == 'nt' else 'ffmpeg')
                           if p.is_file())
    for name in names:
        filename = name + ('.exe' if os.name == 'nt' else '')
        found[name] = found[name] or _executable(folder / filename for folder in folders)
    return found


def _browsers(playwright: Path | None):
    yield os.getenv('UI_MOTION_BROWSER')
    custom = os.getenv('PLAYWRIGHT_BROWSERS_PATH')
    if custom == '0' and playwright:
        cache = playwright / 'driver/package/.local-browsers'
    elif custom and custom != '0':
        cache = Path(custom).expanduser()
    elif os.name == 'nt':
        cache = Path(os.getenv('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'ms-playwright'
    elif sys.platform == 'darwin':
        cache = Path.home() / 'Library/Caches/ms-playwright'
    else:
        cache = Path(os.getenv('XDG_CACHE_HOME') or Path.home() / '.cache') / 'ms-playwright'
    if os.name == 'nt':
        patterns = ('chrome-win*/chrome.exe', 'chrome-win*/headless_shell.exe',
                    'chrome-headless-shell-win*/chrome-headless-shell.exe')
    elif sys.platform == 'darwin':
        patterns = ('chrome-mac*/Chromium.app/Contents/MacOS/Chromium',
                    'chrome-mac*/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing',
                    'chrome-headless-shell-mac*/chrome-headless-shell')
    else:
        patterns = ('chrome-linux*/chrome', 'chrome-linux*/headless_shell',
                    'chrome-headless-shell-linux*/chrome-headless-shell')
    for prefix in ('chromium-', 'chromium_headless_shell-'):
        versions = [p for p in cache.glob(prefix + '*') if p.name[len(prefix):].isdigit()]
        for version in sorted(versions, key=lambda p: int(p.name[len(prefix):]), reverse=True):
            for pattern in patterns:
                yield from version.glob(pattern)
    for name in ('chromium', 'chromium-browser', 'google-chrome', 'microsoft-edge', 'msedge', 'chrome'):
        yield shutil.which(name)
    if os.name == 'nt':
        for variable in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA'):
            if os.getenv(variable):
                for name in ('Microsoft/Edge/Application/msedge.exe', 'Google/Chrome/Application/chrome.exe'):
                    yield Path(os.environ[variable]) / name
    if sys.platform == 'darwin':
        for base in (Path('/Applications'), Path.home() / 'Applications'):
            for name in ('Google Chrome', 'Microsoft Edge', 'Chromium'):
                yield base / f'{name}.app/Contents/MacOS/{name}'


def _complete_model(path: Path) -> bool:
    def present(name):
        file = path / name
        return file.is_file() and file.stat().st_size > 0
    try:
        return (all(present(n) for n in ('model.bin', 'config.json', 'tokenizer.json'))
                and (present('vocabulary.txt') or present('vocabulary.json'))
                and (path / 'model.bin').stat().st_size > 1024
                and isinstance(json.loads((path / 'config.json').read_text(encoding='utf-8')), dict))
    except (OSError, ValueError):
        return False


def _model(requested) -> str | None:
    if requested and requested not in MODELS:
        path = Path(requested).expanduser()
        return str(path.resolve()) if _complete_model(path) else None
    xdg = Path(os.getenv('XDG_CACHE_HOME') or Path.home() / '.cache')
    hf = Path(os.getenv('HF_HOME') or xdg / 'huggingface')
    caches = [os.getenv('HF_HUB_CACHE'), os.getenv('HUGGINGFACE_HUB_CACHE'), hf / 'hub',
              Path.home() / '.cache/huggingface/hub']
    for size in ([requested] if requested else MODELS):
        for cache in dict.fromkeys(Path(c).expanduser() for c in caches if c):
            for owner in ('Systran', 'guillaumekln'):
                snapshots = cache / f'models--{owner}--faster-whisper-{size}/snapshots'
                for path in sorted(snapshots.glob('*'), reverse=True):
                    if _complete_model(path):
                        return str(path.resolve())
    return None


def check(model=None, needs_asr=True) -> dict:
    """Read local paths only. An explicit local model never becomes an online repository ID."""
    libraries = _libraries()
    requested = str(model or os.getenv('UI_MOTION_MODEL') or '') if needs_asr else ''
    packages = {name: _package(module, libraries) for name, (module, _, _) in PACKAGES.items()
                if needs_asr or name != 'faster-whisper'}
    tools = _media_tools(libraries)
    browser = _executable(_browsers(packages['playwright']))
    model_path = _model(requested) if needs_asr else None
    missing = [key for key, value in {**packages, **tools, 'browser': browser}.items() if not value]
    blocked = []
    if sys.version_info < (3, 10):
        missing.append('python>=3.10')
        blocked.append('Use Python 3.10 or newer.')
    wheels = [requirement for name, (_, requirement, _) in PACKAGES.items() if name in missing]
    budget = sum(mb for name, (_, _, mb) in PACKAGES.items() if name in missing)
    if not all(tools.values()):
        supported = (sys.platform == 'darwin' or (platform.machine().lower() in ('amd64', 'x86_64')
                     and (os.name == 'nt' or sys.platform.startswith('linux'))))
        if supported and not _package('ffmpeg_binaries', libraries):
            wheels.append(FFMPEG_WHEEL)
            budget += 95
        else:
            blocked.append('Provide ffmpeg and ffprobe on PATH for this platform.')
    if wheels and not _package('pip', libraries):
        blocked.append('Use an interpreter with pip to install missing packages.')
    if not browser:
        budget += 220
    download_model = None
    if needs_asr and not model_path:
        missing.append('model')
        if requested and requested not in MODELS:
            blocked.append('Local model incomplete. Supply a CTranslate2 directory with model.bin, '
                           'config.json, tokenizer.json and vocabulary.txt or vocabulary.json.')
        else:
            download_model = requested or 'small'
            budget += MODELS[download_model]
            if os.getenv('HF_HUB_OFFLINE', '').lower() in ('1', 'true', 'yes', 'on'):
                blocked.append('HF_HUB_OFFLINE is set. Supply a local model or real word timestamps via --words JSON.')
    return {'ready': not missing, 'missing': missing, 'needs_asr': needs_asr,
            'python': sys.executable, 'libraries': str(libraries),
            'python_packages': {k: str(v) if v else None for k, v in packages.items()},
            **tools, 'browser': browser, 'model': model_path,
            'plan': {'pip': wheels, 'chromium': not browser, 'model': download_model,
                     'estimated_download_mb': budget, 'blocked': blocked},
            'scope': 'Offline file discovery. Import, launch and media processing are checked during use.'}


def activate(report: dict) -> None:
    """Expose existing tools to this process and its children only."""
    libraries = report['libraries']
    if Path(libraries).is_dir():
        if libraries not in sys.path:
            sys.path.insert(0, libraries)
        previous = os.environ.get('PYTHONPATH', '').split(os.pathsep)
        if libraries not in previous:
            os.environ['PYTHONPATH'] = os.pathsep.join(filter(None, [libraries, *previous]))
    locations = [str(Path(report[key]).parent) for key in ('ffmpeg', 'ffprobe') if report.get(key)]
    if locations:
        previous = os.get_exec_path()
        os.environ['PATH'] = os.pathsep.join(dict.fromkeys([*locations, *previous]))
    if report.get('browser'):
        os.environ['UI_MOTION_BROWSER'] = report['browser']


def activate_media_tools() -> dict:
    """Expose FFmpeg and installed Python libraries for pair, without requiring ASR or a browser."""
    libraries = _libraries()
    report = {'libraries': str(libraries), **_media_tools(libraries)}
    activate(report)
    return report


def _run(args, libraries):
    env = dict(os.environ, HF_HUB_DISABLE_TELEMETRY='1', HF_HUB_DISABLE_IMPLICIT_TOKEN='1',
               PLAYWRIGHT_SKIP_BROWSER_GC='1', DO_NOT_TRACK='1')
    if Path(libraries).is_dir():
        env['PYTHONPATH'] = os.pathsep.join(filter(None, [libraries, env.get('PYTHONPATH')]))
    subprocess.run([sys.executable, '-B', '-X', 'utf8', *args], env=env, check=True,
                   stdout=sys.stderr, stdin=subprocess.DEVNULL)


def prepare(model=None, needs_asr=True, yes=False) -> dict:
    """Print a bounded plan before any download. Non-interactive callers must opt in."""
    report = check(model, needs_asr)
    plan = report['plan']
    if report['ready'] or plan['blocked']:
        return report
    print(f"将补齐 {', '.join(report['missing'])}，预计下载约 {plan['estimated_download_mb']} MB。"
          "实际大小取决于平台与缓存。只下载所需工具和模型，无需提交素材。", file=sys.stderr, flush=True)
    print(json.dumps({'plan': plan, 'libraries': report['libraries']}, ensure_ascii=False),
          file=sys.stderr, flush=True)
    if not yes:
        if sys.stdin and sys.stdin.isatty():
            print('允许联网安装以上缺项吗？[y/N] ', file=sys.stderr, end='', flush=True)
            yes = sys.stdin.readline().strip().lower() in ('y', 'yes')
        if not yes:
            return dict(report, status='not-authorized')
    libraries = report['libraries']
    phase = 'pip'
    try:
        if plan['pip']:
            _run(['-m', 'pip', '--disable-pip-version-check', '--no-input', 'install',
                  '--only-binary=:all:', '--no-compile', '--target', libraries, *plan['pip']], libraries)
        if plan['chromium']:
            phase = 'chromium'
            _run(['-m', 'playwright', 'install', '--no-shell', 'chromium'], libraries)
        if plan['model']:
            phase = 'model'
            script = ("import sys; from huggingface_hub import snapshot_download; "
                      "snapshot_download('Systran/faster-whisper-' + sys.argv[1], token=False, "
                      "allow_patterns=['config.json','preprocessor_config.json','model.bin',"
                      "'tokenizer.json','vocabulary.*'])")
            _run(['-c', script, plan['model']], libraries)
    except (OSError, subprocess.CalledProcessError) as exc:
        return dict(check(model, needs_asr), ready=False, status='failed', failed_step=phase,
                    reason=type(exc).__name__)
    result = check(model, needs_asr)
    return dict(result, status='installed' if result['ready'] else 'incomplete')


def add_options(parser):
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--model', help='Local CTranslate2 directory or small, base, tiny, medium')
    group.add_argument('--no-asr', action='store_true',
                       help='Solo only: use real word timestamps via --words JSON. Sentence SRT still needs ASR.')
    parser.add_argument('--yes', action='store_true', help='Approve only the displayed missing downloads')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('check', 'install'))
    add_options(parser)
    args = parser.parse_args()
    if args.action == 'check' and args.yes:
        parser.error('--yes requires install.')
    result = (prepare(args.model, not args.no_asr, args.yes) if args.action == 'install'
              else check(args.model, not args.no_asr))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['ready'] else 3


if __name__ == '__main__':
    raise SystemExit(main())
