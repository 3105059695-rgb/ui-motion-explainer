"""Optional dialogue overlay. Read the bundled variable font without any browser."""
from pathlib import Path


FONT = Path(__file__).resolve().parents[1] / 'assets/modules/director/assets/studio/fonts/NotoSansSC.ttf'


def subtitle_font(size):
    try:
        from PIL import ImageFont
    except ImportError as exc:
        raise ValueError('烧录字幕需要 Pillow。保留 SRT 时可移除 --captions。') from exc
    if not FONT.is_file():
        raise ValueError('缺少随包字体 NotoSansSC.ttf，请恢复完整技能包。')
    try:
        font = ImageFont.truetype(str(FONT), size)
        font.set_variation_by_axes([700])
        return font
    except (AttributeError, OSError, ValueError) as exc:
        raise ValueError('无法读取随包字体 NotoSansSC.ttf，请检查 Pillow 的 FreeType 支持和字体文件。') from exc


def track(folder, cues, width, height):
    scale = min(width/1080,height/1080 if width>=height else height/1920)
    def px(value):
        return max(1,round(value*scale))
    size = 60
    font = subtitle_font(px(size))
    from PIL import Image, ImageDraw
    dx,dy = px(21),px(11)
    baseline = height - px(250 if height>width else 80)
    available = width - px(160) - 2*dx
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
                if len(lines) > 2:
                    raise ValueError(f'第 {i} 句超过两行，请按真实停顿拆分字幕或保留独立 SRT。')
        image = blank.copy()
        draw = ImageDraw.Draw(image)
        body = '\n'.join(lines)
        options = dict(font=font, align='center', spacing=px(5))
        x0,y0,x1,y1 = draw.multiline_textbbox((0,0),body,**options)
        w,h = x1-x0+2*dx,y1-y0+2*dy
        left,top = (width-w)//2,band-h
        draw.rounded_rectangle((left,top,left+w,band-1), radius=px(10), fill='#0B0B0F')
        draw.multiline_text((left+dx-x0,top+dy-y0),body,fill='#FFFFFF',**options)
        filename = f'c{i}.png'
        image.save(folder/filename)
        add(filename,cue['end_ms'] - cue['start_ms'])
        t = cue['end_ms']
    add('off.png',100)
    listing = folder/'captions.ffconcat'
    listing.write_text('\n'.join(instructions)+'\n',encoding='ascii')
    return listing,baseline-band
