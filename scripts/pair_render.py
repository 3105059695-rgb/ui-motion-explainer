"""Render a talk and timed inserts. The talk owns the clock and the only audio track."""
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


TEMPLATE = Path(__file__).resolve().parents[1] / 'assets/reference-edits/pair-review.html'
FILTERS = {'overlay', 'split', 'scale', 'crop', 'boxblur', 'setsar', 'fps', 'setpts',
           'fade', 'drawbox', 'format', 'trim', 'pad'}


def _program(name):
    custom = os.getenv('UI_MOTION_' + name.upper())
    if custom:
        path = Path(custom).expanduser()
        if path.is_file() and os.access(path, os.X_OK):
            return str(path.absolute())
    return shutil.which(name)


def run(*args):
    if args[0] in ('ffmpeg', 'ffprobe'):
        executable = _program(args[0])
        if not executable:
            raise ValueError(f'未找到 {args[0]}，请检查 PATH 或 UI_MOTION_{args[0].upper()}。')
        args = (executable, *args[1:])
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
    if p.returncode:
        raise ValueError(p.stderr.decode('utf-8', 'replace')[-1000:] or f'{args[0]} 运行失败')
    return p.stdout


def check(captions=False):
    missing = [name for name in ('ffmpeg', 'ffprobe') if not _program(name)]
    if sys.version_info < (3, 10):
        missing.append('Python 3.10+')
    if not TEMPLATE.is_file():
        missing.append(TEMPLATE.name)
    if captions:
        from pair_captions import subtitle_font
        try:
            subtitle_font(42)
        except ValueError as exc:
            missing.append(str(exc))
    if 'ffmpeg' not in missing:
        for flag, required in [('-encoders', {'libx264', 'aac'}), ('-filters', FILTERS)]:
            rows = run('ffmpeg', '-hide_banner', flag).decode(errors='replace').splitlines()
            available = {r.split()[1] for r in rows if len(r.split()) > 1}
            missing.extend(sorted(required - available))
    if 'ffprobe' not in missing:
        run('ffprobe', '-version')
    return {'ready': not missing, 'missing': missing, 'next': (
        '补齐列出的工具或还原完整安装包，确认 ffmpeg、ffprobe 可用。' if missing else
        '可用 pair 传入口播原片、演示和对白字幕。查看两条时间线后再决定剪点。')}


def probe(path, talk=False):
    report = json.loads(run('ffprobe', '-v', 'error', '-protocol_whitelist', 'file',
                            '-show_streams', '-show_format', '-of', 'json', path))
    streams = report.get('streams', [])
    videos = [s for s in streams if s['codec_type'] == 'video' and not s.get('disposition', {}).get('attached_pic')]
    if len(videos) != 1:
        raise ValueError('请提供只含一个有效视频轨的文件。')
    video = videos[0]
    audio = next((s for s in streams if s['codec_type'] == 'audio'), None)
    if not video or (talk and not audio):
        raise ValueError('主片需视频和原声音轨，演示需视频。请检查 ' + path.name)
    w, h = video['width'], video['height']
    angle = next((v['rotation'] for v in video.get('side_data_list', []) if 'rotation' in v),
                 video.get('tags', {}).get('rotate', 0))
    if float(angle) % 90:
        raise ValueError('请先将非直角旋转写入视频画面。')
    if int(angle) % 180:
        w, h = h, w
    if video.get('sample_aspect_ratio', '1:1') not in ('1:1', '0:1', 'N/A'):
        raise ValueError('请先将非方形像素素材按显示比例转为方形像素。')
    rate = video.get('avg_frame_rate')
    if rate in ('0/0', None):
        rate = video['r_frame_rate']
    if rate == '0/0' or not 1 <= float(Fraction(rate)) <= 240 or min(w, h) < 32:
        raise ValueError('请检查源片帧率与尺寸。')
    first = float(report['format'].get('start_time', 0))
    if any(abs(float(stream.get('start_time',first)) - first) > .08 for stream in ([video, audio] if talk else [video])):
        raise ValueError('音画起点相差超过 80 毫秒，请先检查原片时间轴。')
    if not video.get('duration') and audio and not talk:
        raise ValueError('无法确定演示视频轨的独立时长，请先将演示画面转封装为 MP4。')
    duration = float(video.get('duration') or report['format']['duration'])
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('无法确定视频时长。')
    if talk and audio.get('duration') and abs(float(audio['duration']) - duration) > .3:
        raise ValueError('口播原声音轨与画面长度相差超过 300 毫秒，请先检查母带。')
    return dict(width=w, height=h, duration_ms=round(duration * 1000),
                fps=str(Fraction(rate).limit_denominator(1001)), video=video['index'],
                audio=audio['index'] if audio else None, codec=audio['codec_name'] if audio else None)


def activity_box(pixels):
    """Enclose a local change with context. Scrolling or diffuse motion needs the full frame."""
    n = 160*90
    first = pixels[:n]
    points = set()
    for off in range(n, len(pixels), n):
        points.update(j for j,(a,b) in enumerate(zip(first,pixels[off:off+n])) if abs(a-b) > 25)
        if len(points) > n*.21:
            return None
    if len(points) < 12:
        return None
    def bounds(values, dimension, minimum):
        left, right = min(values)/dimension, (max(values)+1)/dimension
        size = min(1., max(minimum,(right-left)+.09))
        return round(max(0., min(1.-size,(left+right-size)/2)), 5), round(size, 5)
    x, width = bounds([p%160 for p in points],160,.34)
    y, height = bounds([p//160 for p in points],90,.27)
    if width < .79 and height < .8:
        return [x,y,width,height]


def inspect_motion(demo, info, cut, reframe=False):
    """Look for actual changes inside the selected region, not motion of our overlays."""
    roi = cut.get('focus') if cut['layout'] == 'focus' else None
    filters = []
    if roi:
        x, y, w, h = roi
        filters.append(f"crop='max(2,iw*{w})':'max(2,ih*{h})':iw*{x}:ih*{y}")
    # Bound sampling cost even on long demos. Changes in a small control still count.
    duration = cut['duration_ms'] / 1000
    filters.extend([f'fps={min(10, 160/duration)}', 'scale=160:90', 'format=gray'])
    pixels = run('ffmpeg', '-v', 'error', '-nostdin', '-protocol_whitelist', 'file',
                 '-ss', str(cut['in_ms']/1000), '-t', str(duration), '-i', demo,
                 '-map', f"0:{info['video']}", '-vf', ','.join(filters), '-f', 'rawvideo', '-')
    n = 160 * 90
    if len(pixels) < 2*n:
        return '演示可解码的帧不足'
    if max(pixels) - min(pixels) < 10:
        return '演示区间接近纯色'
    first = pixels[:n]
    for i in range(n, len(pixels), n):
        if sum(abs(a-b) > 15 for a, b in zip(first, pixels[i:i+n])) >= 6:
            if reframe:
                box = activity_box(pixels)
                if box:
                    cut.update(layout='focus', focus=box, framing='activity',
                               reason=cut['reason']+'，已按画面变化试框，请核对操作对象')
            return None
    return '演示区间抽样未见明显变化，检查是否选中了等待画面或错误的区域'


def even(n):
    return max(2, int(n)//2*2)


def framing(demo, width, height, cut):
    """Fit the entire evidence area. Never crop it to fill the target."""
    w, h = demo['width'], demo['height']
    if cut['layout'] != 'focus':
        return (0, 0, w, h), ''
    x, y, a, b = cut['focus']
    rw, rh = a*w, b*h
    zoom = min(width/(rw*1.26), height/(rh*1.26), 3.5)
    # Avoid turning a small landscape region into a whole desktop inside a phone.
    cw = min(w, even(min(width/zoom, max(rw*1.45, w*.28))))
    ch = min(h, even(min(height/zoom, max(rh*1.34, h*.24))))
    left = max(0, min(w-cw, round(x*w+(rw-cw)/2)))//2*2
    top = max(0, min(h-ch, round(y*h+(rh-ch)/2)))//2*2
    # A brief accent locates the real control, leaving the result unobstructed.
    mark = (f",drawbox=x={round(x*w)-left}:y={round(y*h)-top}:w={round(rw)}:h={round(rh)}"
            f":t={max(2, round(cw/390))}:color=0xD6C2FF@0.92:enable='between(t,0.10,0.52)'")
    return (left, top, cw, ch), mark


def group(cuts):
    groups = []
    for cut in cuts:
        if groups and cut.get('handoff') and cut['handoff'] == groups[-1].get('handoff'):
            groups[-1]['duration_ms'] += cut['duration_ms']
        else:
            groups.append(dict(cut))
    return groups


def detail_view(filters, key, source, width, height, rate, demo, rect, focus):
    """Phone composition: keep spatial context above the enlarged moving evidence."""
    dw,dh = demo['width'],demo['height']
    left,top,cw,ch = rect
    x,y,w,h = focus
    small = even(min(width*.86, height*.30*dw/dh))
    small_h = even(small*dh/dw)
    large = even(min(width, height*.402*cw/ch))
    large_h = even(large*ch/cw)
    gap = even(height*.035)
    a = even((height*.772-small_h-large_h-gap)/2)
    b = a+small_h+gap
    filters.extend([
        f'{source}setpts=PTS-STARTPTS,fps={rate},setsar=1,split=2[{key}ctx][{key}detail]',
        f'[{key}ctx]scale={small}:{small_h},setsar=1,'
        f'drawbox=x={int(small*x)}:y={int(small_h*y)}:w={int(small*w)}:h={int(small_h*h)}:'
        f't={max(2,small//160)}:color=0xB995FF,pad={width}:{height}:(ow-iw)/2:{a}:color=0x0B0B0F,'
        f'drawbox=x={int((width-small)/2+small*(x+w/2))}:y={a+small_h}:w={max(2,width//320)}:h={gap}:'
        f'color=0xD6C2FF:t=fill[{key}map]',
        f'[{key}detail]crop={cw}:{ch}:{left}:{top},scale={large}:{large_h},setsar=1[{key}roi]',
        f"[{key}map][{key}roi]overlay=x=(W-w)/2:y='{b}+{height*.025}*pow(max(0,1-t/0.2),3)':"
        f'shortest=1[{key}fit]'])


def graph(talk, demo, cuts, offset=0, next_start=None):
    width, height, rate = even(talk['width']), even(talk['height']), talk['fps']
    filters = [f"[0:{talk['video']}]fps={rate},scale={width}:{height},setsar=1[base0]"]
    host_index = len(cuts)
    for i, cut in enumerate(cuts, 1):
        start, length = cut['at_ms']/1000-offset, cut['duration_ms']/1000
        end = start + length
        rect, accent = framing(demo, width, height, cut)
        left, top, cw, ch = rect
        split = cut['layout'] == 'split'
        vertical = height > width
        # Preserve a centred presenter in the remaining space during split view.
        w = width if not split or vertical else even(width*.62)
        h = height if not split or not vertical else even(height*.5)
        if split and vertical:
            h = min(h, even(w*ch/cw))
        if split and not vertical:
            w = min(w, even(h*cw/ch))
        layers = [(f'[{i}:{demo["video"]}]', w, h, width-w, height-h,
                   f'setpts=PTS-STARTPTS,crop={cw}:{ch}:{left}:{top}{accent}')]
        base = f'base{i-1}'
        if split:
            # Seek a separate short input instead of buffering the entire presenter up to this line.
            host_index += 1
            layers.insert(0, (f'[{host_index}:{talk["video"]}]', width if vertical else width-w,
                              height-h if vertical else height, 0, 0, 'setpts=PTS-STARTPTS'))
        for k, (source, sw, sh, x, y, pre) in enumerate(layers):
            key = f'x{i}_{k}'
            ratio = (cw/ch if k == len(layers)-1 else width/height)
            fit = (f'scale={sw}:{sh}:force_original_aspect_ratio=decrease:'
                   'force_divisible_by=2,setsar=1')
            seq = f'{source}{pre},fps={rate},setsar=1'
            if cut['layout']=='focus' and vertical and demo['width'] >= demo['height'] and width/ratio < height*.7:
                detail_view(filters,key,source,width,height,rate,demo,rect,cut['focus'])
            elif abs(ratio/(sw/sh)-1) < .005:
                filters.append(f'{seq},scale={sw}:{sh}[{key}fit]')
            else:
                # The blurred surround is sampled from this same moving shot.
                filters.extend([f'{seq},split=2[{key}a][{key}b]',
                    f'[{key}a]scale={sw}:{sh}:force_original_aspect_ratio=increase,'
                    f'crop={sw}:{sh},setsar=1,boxblur={max(1, min(sw,sh)//20)}:2,'
                    f'drawbox=color=0x0b0b0f@0.72:t=fill[{key}bg]',
                    f'[{key}b]{fit}[{key}fg]',
                    f'[{key}bg][{key}fg]overlay=(W-w)/2:(H-h)/2:shortest=1[{key}fit]'])
            fade = min(.12, length*.14)
            nxt = f'base{i}' if k == len(layers)-1 else f'under{i}'
            # Two contiguous inserts must not flash the presenter between them.
            enter = i == 1 or cut['at_ms']-(cuts[i-2]['at_ms']+cuts[i-2]['duration_ms']) > 180
            following = cuts[i]['at_ms'] if i < len(cuts) else next_start
            leave = following is None or following-cut['at_ms']-cut['duration_ms'] > 180
            fade_in = f'fade=t=in:st=0:d={fade}:alpha=1,' if enter and start > 0 else ''
            fade_out = f'fade=t=out:st={length-fade}:d={fade}:alpha=1,' if leave and not cut.get('hard_out') else ''
            filters.extend([f'[{key}fit]format=yuva420p,{fade_in}{fade_out}'
                            f'setpts=PTS-STARTPTS+ceil({start}/TB-0.000001)[{key}timed]',
                            f"[{base}][{key}timed]overlay=x={x}:y={y}:"
                            f"enable='gte(t,{start})*lt(t,{end})'[{nxt}]"])
            base = nxt
    return ';\n'.join(filters)


def render_video(tmp,source,demo,talk,screen,runs,captions,batch=8):
    """Bound the number of simultaneous decoders. Split only between complete actions."""
    rate = float(Fraction(talk['fps']))
    script = tmp/'graph.txt'
    parts = []
    frame = 0
    for index in range(0,len(runs),batch):
        block = runs[index:index+batch]
        next_start = runs[index+batch]['at_ms'] if index+batch<len(runs) else None
        end = math.ceil(next_start*rate/1000) if next_start is not None else None
        offset = frame/rate
        filters = graph(talk,screen,block,offset,next_start)
        args = ['ffmpeg','-nostdin','-v','error','-xerror','-filter_complex_threads','2',
                '-protocol_whitelist','file','-ss',f'{offset:.9f}','-i',source]
        for cut in block:
            args.extend(['-protocol_whitelist', 'file', '-threads', '1',
                         '-ss', str(cut['in_ms']/1000), '-t', str(cut['duration_ms']/1000), '-i', demo])
        for cut in block:
            if cut['layout'] == 'split':
                args.extend(['-protocol_whitelist', 'file', '-threads', '1',
                             '-ss', str(cut['at_ms']/1000), '-t', str(cut['duration_ms']/1000), '-i', source])
        label = f'base{len(block)}'
        if captions:
            from pair_captions import track
            lo = round(offset*1000)
            hi = round(end*1000/rate) if end else talk['duration_ms']
            cues = [dict(c,start_ms=max(lo,c['start_ms'])-lo,end_ms=min(hi,c['end_ms'])-lo)
                    for c in captions if c['start_ms']<hi and c['end_ms']>lo]
            if cues:
                listing, y = track(tmp,cues,even(talk['width']),even(talk['height']))
                number = 1 + len(block) + sum(c['layout']=='split' for c in block)
                args.extend(['-protocol_whitelist','file','-f','concat','-safe','0','-i',listing])
                filters += f';\n[{label}][{number}:v]overlay=x=0:y={y}:eof_action=pass[captioned]'
                label = 'captioned'
        script.write_text(filters, encoding='utf-8')
        part = tmp/f'v{index}.mp4'
        limit = ['-frames:v', str(end-frame)] if end is not None else []
        run(*args, '-filter_complex_script', script, '-map', f'[{label}]', '-an',
            '-map_metadata','-1','-map_chapters','-1',*limit,
            '-c:v','libx264','-pix_fmt','yuv420p','-crf','17','-preset','fast',part)
        parts.append('file '+part.name)
        if end is not None:
            parts.append(f'duration {(end-frame)/rate:.9f}')
            frame = end
    listing = tmp/'shots.ffconcat'
    listing.write_text('ffconcat version 1.0\n'+'\n'.join(parts)+'\n',encoding='ascii')
    return listing


def render(source, demo, talk, screen, cuts, output, captions=None):
    if output.suffix.lower() != '.mp4' or output.exists() or output.is_symlink():
        raise ValueError('请选择尚不存在的 MP4 输出文件，保留旧版和原片。')
    output.parent.mkdir(parents=True, exist_ok=True)
    runs = group(cuts)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix='.pair-') as tmp:
        movie = Path(tmp)/'preview.mp4'
        listing=render_video(Path(tmp), source, demo, talk, screen, runs, captions)
        copy = talk['codec'] == 'aac'
        run('ffmpeg','-nostdin','-v','error','-xerror','-protocol_whitelist','file','-i',source,
            '-protocol_whitelist','file','-f','concat','-i',listing,'-map','1:v:0',
            '-map', f"0:{talk['audio']}", '-map_metadata', '-1', '-map_chapters', '-1',
            '-c:v', 'copy',
            '-c:a', 'copy' if copy else 'aac', *([] if copy else ['-b:a', '192k']),
            '-movflags', '+faststart', movie)
        result = probe(movie, talk=True)
        if (abs(result['duration_ms'] - talk['duration_ms']) > max(85, 1100/float(Fraction(talk['fps'])))
                or [result['width'],result['height']] != [even(talk['width']),even(talk['height'])]):
            raise ValueError('导出长度或画幅异常，请检查原片时间基。')
        run('ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-i', movie, '-map', '0:v:0',
            '-map', '0:a:0', '-f', 'null', '-')
        # Exclusive creation never clobbers an unrelated file created during export.
        try:
            os.link(movie, output)
        except FileExistsError:
            raise
        except OSError:
            with movie.open('rb') as src, output.open('xb') as dst:
                shutil.copyfileobj(src, dst)
    return dict(decoded=True, duration_ms=result['duration_ms'], runs=len(runs), captions=bool(captions),
                audio='source-copy' if copy else 'source-aac', full_speed_review=False)
