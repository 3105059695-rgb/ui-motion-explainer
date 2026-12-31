"""Plan local host registrations separately from the portable release payload."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

from release_manifest import MANIFEST, checked_path, is_link

NAME = 'ui-motion-fusion'
FORWARD_MARKER = '<!-- ui-motion-fusion local forwarder -->'
PROMPT = """---
description: UI 口播剪辑、配图或续剪，调用 ui-motion-fusion
argument-hint: "[任务、稿件、素材路径或已有工程]"
---

请使用 $ui-motion-fusion，按技能主入口完成下列任务。保留原话、条件与否定。
仅需配图时交图，已有工程从原进度接续。没有任务时先询问要处理的内容。

$ARGUMENTS
"""


def destination(host: str) -> Path:
    home = os.environ.get(host.upper() + '_HOME') or Path.home() / ('.' + host)
    return Path(home).expanduser() / 'skills' / NAME


def forwarder(package: Path) -> str:
    root = package.as_posix()
    if any(char in root for char in '\r\n`'):
        raise ValueError('Choose an installation path without line breaks or backticks.')
    return f"""---
name: ui-motion-fusion
description: 按口播配图、剪辑带声 UI 动效视频或续剪已有工程。仅润色、翻译、配音或开发网页时不自动剪片。
---

{FORWARD_MARKER}
本机共用一个主包。直接读取 `{root}/SKILL.md` 并照其流程处理任务，不要再次调用同名技能。
剪辑时同时读取 `{root}/references/aesthetic-preferences.md`。
脚本与参考资料均以 `{root}` 为根目录。先将用户输入、素材及工程路径按原工作目录转为绝对路径。
如果主包不可读，请报告具体路径。换机后从下载包重新运行 install.py --host both --update。
"""


@dataclass(frozen=True)
class Entry:
    host: str
    kind: str
    directory: Path
    filename: str
    content: str

    def inspect(self) -> dict:
        path = checked_path(self.directory, self.filename)
        for parent in (path.parent, *path.parent.parents):
            if (parent.exists() or parent.is_symlink()) and is_link(parent):
                raise ValueError(f'Entry ancestor is a link/reparse point: {parent}')
            if parent.exists() and not parent.is_dir():
                raise ValueError(f'Entry parent is not a directory: {parent}')
        receipt = {'kind': self.kind, 'path': str(path)}
        if path.exists():
            data = self.content.encode('utf-8')
            if path.is_file() and path.stat().st_size == len(data) and path.read_bytes() == data:
                return dict(receipt, status='current')
            if self.kind == 'prompt' and path.is_file():
                return dict(receipt, status='preserved-custom',
                            warning='Existing prompt kept. Use $ui-motion-fusion to call the Skill directly.')
            raise ValueError(f'Existing entry preserved: {path}. Check its contents and back it up '
                             'outside the skills folder before changing hosts or migrating.')
        if self.kind == 'forward' and self.directory.exists() and any(self.directory.iterdir()):
            raise ValueError(f'Existing directory preserved: {self.directory}. Check it before installing.')
        return dict(receipt, status='missing')

    def register(self) -> dict:
        receipt = self.inspect()
        if receipt['status'] == 'missing':
            path = Path(receipt['path'])
            path.parent.mkdir(parents=True, exist_ok=True)
            # Exclusive creation also preserves an entry made between preflight and installation.
            with path.open('xb') as stream:
                stream.write(self.content.encode('utf-8'))
            if self.inspect()['status'] != 'current':
                raise ValueError(f'Could not verify the registered entry: {path}')
            receipt['status'] = 'created'
        return receipt


def plan(roots: dict[str, Path], slash: bool) -> tuple[Path, list[Entry]]:
    """Use one verified host root. Never follow a path taken from a Markdown file."""
    entries = []
    package = next(iter(roots.values()))
    if len(set(roots.values())) > 1:
        codex, workbuddy = roots['codex'], roots['workbuddy']
        if codex in workbuddy.parents or workbuddy in codex.parents:
            raise ValueError('CODEX_HOME and WORKBUDDY_HOME must not be inside another installed Skill.')
        existing = [path for path in roots.values() if checked_path(path, MANIFEST).is_file()]
        if len(existing) > 1:
            raise ValueError('Both hosts already have full packages. Use --host codex or --host workbuddy '
                             'to update one. Back up the redundant package before switching to one copy.')
        if existing:
            package = existing[0]
        elif checked_path(codex, 'SKILL.md').is_file():
            # A surviving lightweight entry can repair a missing WorkBuddy primary.
            if Entry('codex', 'forward', codex, 'SKILL.md', forwarder(workbuddy)).inspect()['status'] == 'current':
                package = workbuddy
        for name, path in roots.items():
            if path != package:
                entries.append(Entry(name, 'forward', path, 'SKILL.md', forwarder(package)))
    skill = checked_path(package, 'SKILL.md')
    if skill.is_file() and not checked_path(package, MANIFEST).is_file():
        with skill.open('rb') as stream:
            if FORWARD_MARKER.encode('ascii') in stream.read(1024):
                raise ValueError(f'{skill} is a shared entry. Use --host both --update with the original '
                                 'CODEX_HOME and WORKBUDDY_HOME, or back up the old entry before migrating.')
    if slash:
        entries.append(Entry('slash', 'prompt', roots['codex'].parent.parent, f'prompts/{NAME}.md', PROMPT))
    for entry in entries:
        entry.inspect()
    return package, entries
