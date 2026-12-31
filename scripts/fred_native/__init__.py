"""Onyx UI Cut 16.6.0 (WorkBuddy/Codex) · FredTalk 七镜绘制移植。

原始绘制来自用户提供的 Onyx UI Cut 16.6.0 包。各模块标明对应的原文件。
本移植保留原作归属，未将 Onyx 代码重新授权为 MIT。字体依随包 OFL 条款。
改动包括隔离七镜与必需的绘制函数，移除旧题材默认数据、入口和外部资源依赖，
统一使用 Noto Sans SC，补充完整字段校验、截图尺寸约束和时间换算。

frame 的 t 按分镜模板秒数计。compare 为 0 到 15 秒，其他镜头为 0 到 11 秒。
调用方负责把已授权的比较截图解析为本地绝对路径，按实际片长调整 t。
"""
from functools import lru_cache
import json
from pathlib import Path

from PIL import Image, ImageOps

from . import bill, booking, compare, cutline, desk, paper, quote

__all__ = ['frame', 'validate']
_MODULES = {module.__name__.split('.')[-1]: module for module in
            (compare, booking, bill, paper, quote, desk, cutline)}
_REQUIRED = {
    'compare': 'chapter prompt revision brand wordmark subhead cta nav labels detail result slots artists',
    'booking': 'brand wordmark nav cta chapter result venue dates times pick price',
    'bill': 'title year months groups items',
    'paper': 'title source sections intro headers rows pick note context quote after sources',
    'quote': 'title intro date hour subject after',
    'desk': 'number chapter kicker title tasks tracks lead punch',
    'cutline': 'chapter phrases seconds',
}
_OPTIONAL = {'compare': {'images', 'compare_only'}, 'desk': {'envelope'}, 'cutline': {'previous'}}


def _image_key(value):
    if (not isinstance(value, str) or value.startswith(('//', '\\\\'))
            or not Path(value).is_absolute()):
        raise ValueError('compare 只接收已授权的本地截图绝对路径')
    path = Path(value)
    try:
        if path.is_symlink() or not path.is_file():
            raise ValueError('compare 截图缺失或为链接')
        info = path.stat()
    except OSError as exc:
        raise ValueError('无法读取 compare 截图') from exc
    if not 0 < info.st_size <= 32 * 1024 * 1024:
        raise ValueError('compare 截图为空或超过 32 MiB')
    return path, info.st_size, info.st_mtime_ns


@lru_cache(maxsize=2)
def _pages(files):
    result = []
    try:
        for path, _, _ in files:
            with Image.open(path, formats=('PNG', 'JPEG', 'WEBP')) as im:
                if im.width * im.height > 36_000_000 or getattr(im, 'is_animated', False):
                    raise ValueError('compare 需要不超过 3600 万像素的静态截图')
                image = ImageOps.exif_transpose(im).convert('RGB')
                result.append(ImageOps.pad(image, (1440, 810), Image.Resampling.LANCZOS, color=compare.W))
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError('无法解码 compare 截图，请提供有效的 PNG、JPEG 或 WebP') from exc
    return tuple(result)


def _check(scene_id, data):
    if not isinstance(scene_id, str) or scene_id not in _MODULES:
        raise ValueError('未知 FredTalk 镜头，请选用 ' + '、'.join(_MODULES))
    if not isinstance(data, dict) or any(not isinstance(k, str) for k in data):
        raise ValueError(f'{scene_id} 的 data 必须是 JSON 对象')
    required = set(_REQUIRED[scene_id].split())
    missing = required - data.keys()
    if missing:
        raise ValueError(f'{scene_id} 缺少字段 ' + '、'.join(sorted(missing)))
    extra = data.keys() - required - _OPTIONAL.get(scene_id, set())
    if extra:
        raise ValueError(f'{scene_id} 不支持字段 ' + '、'.join(sorted(extra)))
    _MODULES[scene_id].validate(data)
    if scene_id == 'bill' and any(set(item) - {'name', 'value', 'motif'} for item in data['items']):
        raise ValueError('bill 条目仅支持 name、value 和可选的 motif')
    if scene_id == 'cutline' and 'previous' in data:
        validate('desk', data['previous'])
    if scene_id == 'compare' and 'images' in data:
        return _pages(tuple(_image_key(path) for path in data['images']))


def validate(scene_id, data):
    """检查一个完整场景，不读取示例分镜或填充演示内容。"""
    _check(scene_id, data)


@lru_cache(maxsize=2)
def _designs(serialized):
    """Keep expensive vector artwork private and invalidate it on every data edit."""
    d = json.loads(serialized)
    return tuple(compare.base(i, d) for i in range(3))


def frame(scene_id, t, data):
    """Return an RGB Pillow image at the template time without modifying data."""
    duration = 15 if scene_id == 'compare' else 11
    if type(t) not in (int, float) or not 0 <= t <= duration:
        raise ValueError(f'本镜局部时间应为 0 至 {duration} 秒')
    pages = _check(scene_id, data)
    d = data.copy()
    if scene_id == 'compare':
        # Onyx's compare plan has a 15 s label track over an 11 s drawing clock.
        t = t * 11 / 15
        if pages:
            d['_pages'] = pages
        else:
            d['_art'] = _designs(json.dumps(d, ensure_ascii=False, sort_keys=True))
    elif scene_id == 'cutline' and 'previous' in d:
        d['_previous'] = d.pop('previous')
    image = _MODULES[scene_id].frame(t, d)
    if image.size != (1920, 1080):
        raise ValueError('FredTalk 画布尺寸异常')
    return image if image.mode == 'RGB' else image.convert('RGB')
