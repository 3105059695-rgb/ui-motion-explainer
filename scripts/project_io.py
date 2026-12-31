"""Local project files and clocks shared by the solo and paired editors."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

# Guard prior project folders, even when the old editors are not installed.
PLAN = 'reference-cut-plan.json'
STATE = 'episode-edit.json'
_CLOCK = re.compile(r'\d+:\d{2}:\d{2}[,.]\d{3}')


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def signature(value):
    # Preserve the canonical form used by existing pair-edit.json revisions.
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def relative(folder, path):
    # A Windows library or a redirected TEMP may be a junction. Compare both real paths.
    folder = Path(folder).resolve()
    path = Path(path).resolve()
    try:
        return os.path.relpath(path, folder).replace(os.sep, '/')
    except ValueError:  # Separate Windows volumes have no relative path.
        return str(path)


def write_atomic(path, value):
    path = Path(path)
    if path.is_symlink():
        raise ValueError('不覆盖链接指向的工程文件：' + str(path))
    temp = None
    try:
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', newline='\n', dir=path.parent,
                                         delete=False, prefix='.edit-', suffix='.tmp') as stream:
            temp = Path(stream.name)
            json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write('\n')
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


@contextmanager
def plan_lock(folder):
    path = Path(folder) / '.reference-plan.lock'
    if path.is_symlink():
        raise ValueError('工程锁不能是链接。')
    with path.open('a+b') as handle:
        if os.name == 'nt':
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)


def milliseconds(text):
    """Accept seconds, MM:SS or HH:MM:SS, with at most three fraction digits."""
    parts = str(text).replace(',', '.').split(':')
    if not 1 <= len(parts) <= 3 or any(not p.isdecimal() for p in parts[:-1]):
        raise ValueError('请使用秒数或 00:39.40 这样的时间码。')
    tail = re.fullmatch(r'(\d+)(?:\.(\d{1,3}))?', parts[-1])
    if not tail or (len(parts) > 1 and int(tail[1]) >= 60) or (len(parts) == 3 and int(parts[1]) >= 60):
        raise ValueError('字幕时间码无效。')
    seconds = sum(int(p) * 60 ** (len(parts)-i-1) for i, p in enumerate(parts[:-1])) + int(tail[1])
    return seconds * 1000 + int((tail[2] or '').ljust(3, '0'))


def parse_srt(file):
    raw = Path(file).read_bytes()
    codec = 'utf-16' if raw.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig'
    body = raw.decode(codec).replace('\r\n', '\n').replace('\r', '\n').strip()
    cues = []
    for index, block in enumerate(re.split(r'\n[ \t]*\n', body), 1):
        lines = block.splitlines()
        clock_line = 1 if lines and lines[0].strip().isdigit() else 0
        if len(lines) < clock_line + 2:
            raise ValueError(f'第 {index} 条字幕缺少时间或对白。')
        clocks = [p.strip() for p in lines[clock_line].split('-->')]
        if len(clocks) != 2 or not all(_CLOCK.fullmatch(p) for p in clocks):
            raise ValueError(f'第 {index} 条字幕时间格式错误。')
        start, end = map(milliseconds, clocks)
        text = '\n'.join(lines[clock_line+1:])
        if end <= start or not text.strip():
            raise ValueError(f'第 {index} 条字幕时长或对白无效。')
        cues.append(dict(id=index, start_ms=start, end_ms=end, text=text))
    return cues
