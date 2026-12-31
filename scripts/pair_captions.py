"""Optional timed dialogue, using the same type and spacing as the UI gallery."""
import json
from pathlib import Path


STYLE = Path(__file__).resolve().parents[1] / 'assets/approved-ui/style.json'


def track(folder, cues, width, height):
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as error:
        raise ValueError('烧录字幕需要 Pillow。也可保留 SRT，移除 --captions 后导出。') from error
    style = json.loads(STYLE.read_text(encoding='utf-8'))
    fonts, colors, frame = style['字体'],style['颜色'],style['竖屏']
    scale = min(width/1080,height/1080 if width>=height else height/1920)
    def px(value):
        return max(1,round(value*scale))
    size, weight = fonts['字幕'][1], fonts['字幕'][0]
    font = ImageFont.truetype(str(STYLE.parent/fonts['文件']), px(size))
    if hasattr(font, 'set_variation_by_axes'):
        try:
            font.set_variation_by_axes([weight])
        except (OSError,ValueError):
            pass
    dx,dy = (px(style['字幕'][name]) for name in ('左右内边距','上下内边距'))
    baseline = height - (px(frame['字幕距底']) if height>width else px(80))
    available = width - px(2*frame['左右留白']) - 2*dx
    instructions = ['ffconcat version 1.0']
    def add(name, ms):
        instructions.extend([f'file {name}', 'option framerate 1000', f'duration {ms/1000:.3f}'])
    band = px(size*3+40)
    blank = Image.new('RGBA', (width,band))
    blank.save(folder/'off.png')
    t = 0
    for i,cue in enumerate(cues,1):
        if cue['start_ms'] > t:
            add('off.png',cue['start_ms'] - t)
        lines = []
        for raw in cue['text'].splitlines():
            text = raw.strip()
            while text:
                n = 1
                while n < len(text) and font.getlength(text[:n+1]) <= available:
                    n += 1
                if n < len(text):
                    punct = '，。、！：？, .?!'
                    possible = [k for k in range(1,n+1) if text[k] not in punct
                                and font.getlength(text[k:]) <= available] if len(text)<=2*n+12 else []
                    if possible:
                        n = min(possible, key=lambda k:(text[k-1] not in punct, abs(k*2-len(text))))
                    elif n > 1 and text[n] in punct:
                        n -= 1
                lines.append(text[:n].strip())
                text = text[n:].lstrip()
                if len(lines) > style['字幕']['行数上限']:
                    raise ValueError(f'第 {i} 句超过两行，请按真实停顿拆分字幕或保留独立 SRT。')
        image = blank.copy()
        draw = ImageDraw.Draw(image)
        body = '\n'.join(lines)
        options = dict(font=font, align='center', spacing=px(style['字幕']['行间距']))
        x0,y0,x1,y1 = draw.multiline_textbbox((0,0),body,**options)
        w,h = x1-x0+2*dx,y1-y0+2*dy
        left,top = (width-w)//2,band-h
        draw.rounded_rectangle((left,top,left+w,band-1), radius=px(style['线框']['字幕圆角']),
                               fill=colors['主字和外框'])
        draw.multiline_text((left+dx-x0,top+dy-y0),body,fill=colors['白底'],**options)
        filename = f'c{i}.png'
        image.save(folder/filename)
        add(filename,cue['end_ms'] - cue['start_ms'])
        t = cue['end_ms']
    add('off.png',100)
    listing = folder/'captions.ffconcat'
    listing.write_text('\n'.join(instructions)+'\n',encoding='ascii')
    return listing,baseline-band
