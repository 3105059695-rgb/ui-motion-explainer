"""Render the shipped interactive component definitions on the audio clock, offline."""
import base64
import io
import fred_plan
from fractions import Fraction
import json
import math
from pathlib import Path
import subprocess
import tempfile

import pair_render

PAGE=fred_plan.ASSETS/'stage.html'


def picture(folder,asset):
    from PIL import Image
    path=folder/asset['path']
    with Image.open(path) as im:
        mime=Image.MIME[im.format]
    if mime not in ('image/png','image/jpeg','image/webp'):
        raise ValueError('镜头仅支持已核验的 JPG、PNG 或 WebP 素材。')
    return 'data:'+mime+';base64,'+base64.b64encode(path.read_bytes()).decode('ascii')


def begin(page,folder,s,materials):
    item=dict(s)
    if s.get('objects'):
        item['objects']=[dict(obj,photo=picture(folder,materials[obj['asset']])) for obj in s['objects']]
    for ref,key in [('asset','photo'),('after_asset','after')]:
        if ref in s:
            item[key]=picture(folder,materials[s[ref]])
    return page.evaluate('s=>window.openShot(s)',item)


def native_image(s,data,ms,size):
    from PIL import Image
    from fred_native import frame
    picture=frame(s['family'],fred_plan.local_seconds(s,ms),data)
    width,height=size
    # Keep the full original composition. On a phone follow the active column in
    # a second enlarged crop, derived from the very same frame.
    if width/height<1.18:
        full=round(width*9/16)
        bird=picture.resize((width,full),Image.Resampling.LANCZOS)
        result=Image.new('RGB',size,'white')
        result.paste(bird,(0,round(.028*height)))
        top=round(.054*height)+full
        h=round(.80*height)-top
        if h>0:
            crop_h=min(1020,round(1170*h/width))
            crop_w=min(1900,round(crop_h*width/h))
            phase=fred_plan.local_seconds(s,ms)
            centers={'compare':[(0,.5),(3,.5),(4.6,.33),(6,.53),(10,.5),(12.7,.37)],
                     'paper':[(0,.5),(5,.42),(8,.62),(10,.5)],
                     'bill':[(0,.5),(5,.5),(6,.69),(8,.5)],
                     'quote':[(0,.5),(3,.37),(5,.5)]}.get(s['family'],[(0,.5)])
            import numpy as np
            center=np.interp(phase,*zip(*centers))
            x=max(0,min(1920-crop_w,round(center*1920-crop_w/2)))
            y=(1080-crop_h)//2
            result.paste(picture.crop((x,y,x+crop_w,y+crop_h)).resize((width,h),Image.Resampling.LANCZOS),(0,top))
    else:
        from PIL import ImageOps
        result=ImageOps.pad(picture,size,method=Image.Resampling.LANCZOS,color='white')
    stream=io.BytesIO()
    result.save(stream,format='JPEG',quality=94,subsampling=0)
    return stream.getvalue()


def page_for(chromium,browser,talk):
    # Use a real browser raster. Number of CPU cores and wall-clock delays cannot shift the action.
    from playwright.sync_api import Error
    import solo_runtime
    attempted=set()
    for candidate in (browser,*solo_runtime._browsers(None)):
        executable=solo_runtime._executable([candidate])
        if not executable or executable in attempted:
            continue
        attempted.add(executable)
        try:
            window=chromium.launch(executable_path=executable,headless=True,
                                  args=['--disable-background-networking','--disable-component-update'])
            break
        except Error:
            continue
    else:
        raise ValueError('无法启动本地浏览器，请用 UI_MOTION_BROWSER 指定可用的 Chromium、Chrome 或 Edge。')
    page=window.new_page(viewport=dict(width=pair_render.even(talk['width']),height=pair_render.even(talk['height'])))
    page.route('http://**/*',lambda route:route.abort())
    page.route('https://**/*',lambda route:route.abort())
    errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(PAGE.as_uri(),wait_until='load')
    if errors or not page.evaluate("typeof window.openShot==='function'&&!!window.VideoUI"):
        raise ValueError('动效摄影台加载失败 '+str(errors))
    return window,page


def valid(bounds):
    x,y,w,h=bounds
    return min(x,y)>=-.004 and x+w<=1.004 and y+h<=.845 and w>=.22 and h>=.07 and w*h>=.046


def raster(folder,talk,shots,materials,browser,demo):
    from playwright.sync_api import sync_playwright, Error
    fps=min(30,max(12,round(float(Fraction(talk['fps'])))))
    if fps==30 and float(Fraction(talk['fps']))==50:
        fps=25
    count=0
    results=[]
    cuts=[]
    cmd=['ffmpeg','-nostdin','-v','error','-xerror','-f','image2pipe','-framerate',str(fps),
         '-vcodec','mjpeg','-i','pipe:0','-an','-c:v','libx264','-preset','veryfast','-crf','14',
         '-g',str(fps),'-pix_fmt','yuv420p',str(demo)]
    try:
        with sync_playwright() as pw, tempfile.TemporaryFile(dir=demo.parent) as log:
            window,page=page_for(pw.chromium,browser,talk)
            with subprocess.Popen(cmd,stdin=subprocess.PIPE,stderr=log) as enc:
                try:
                    run=previous=None
                    for s in shots:
                        if not run or run['at_ms']+run['duration_ms']!=s['start_ms']:
                            run=dict(at_ms=s['start_ms'],duration_ms=0,in_ms=math.floor(count*1000/fps),
                                     layout='full',hard_out=shots[-1]['end_ms']==talk['duration_ms'])
                            cuts.append(run)
                            origin=count
                        run['duration_ms']=s['end_ms']-run['at_ms']
                        until=origin+math.ceil(run['duration_ms']*fps/1000)
                        native=s['kind']=='native'
                        if native:
                            data=dict(s['data'])
                            if s['objects']:
                                data['images']=[str((folder/materials[obj['asset']]['path']).resolve()) for obj in s['objects']]
                            if s['family']=='cutline' and previous and previous.get('family')=='desk' and previous.get('data'):
                                data['previous']=previous['data']
                            initial=dict(id=s['component'],ui=['fred_native.'+s['family']])
                        else:
                            initial=begin(page,folder,s,materials)
                        previous=s
                        if initial['id']!=s['component']:
                            raise ValueError('没有实际挂载选定的组件。')
                        sample=None
                        first=count
                        while count<until:
                            ms=run['at_ms']+round((count-origin)*1000/fps)
                            if native:
                                info=dict(rect=[.06,.06,.88,.70],visible=True,seq=count-first+1)
                                pixels=native_image(s,data,ms,(pair_render.even(talk['width']),pair_render.even(talk['height'])))
                            else:
                                info=page.evaluate('t=>window.seek(t)',ms)
                                pixels=page.screenshot(type='jpeg',quality=94,timeout=20000)
                            if not info['visible'] or (s['kind']!='photo' and not valid(info['rect'])):
                                raise ValueError(f"第 {s['cue']} 句组件太小或超出安全区，{ms} ms，{info['rect']}")
                            if sample is None and ms>=s['settle_ms']:
                                sample=dict(ms=ms,frame=count,rect=info['rect'])
                            enc.stdin.write(pixels)
                            count+=1
                        if not sample or not info['seq']:
                            raise ValueError(f"第 {s['cue']} 句没有可读的组件变化或稳定结果。")
                        results.append(dict(cue=s['cue'],component=initial['id'],frames=count-first,
                                            first=first,rendered_samples=info['seq'],trigger_ms=s['trigger_ms'],
                                            renderer='fred_native' if native else 'VideoUI',ui=initial['ui'],
                                            family=s['family'],anchors=[dict(word=b['anchor'],ms=b['at'],
                                                frame=origin+math.ceil((b['at']-run['at_ms'])*fps/1000),
                                                rendered_ms=run['at_ms']+round(math.ceil((b['at']-run['at_ms'])*fps/1000)*1000/fps))
                                                for b in s.get('beats',[])],**sample))
                finally:
                    enc.stdin.close()
                    code=enc.wait()
                    window.close()
                    if code:
                        log.seek(0)
                        diagnostic=log.read().decode('utf-8','replace')
                        if count and diagnostic:
                            raise ValueError('UI 编码失败 '+diagnostic[-600:])
    except Error as exc:
        raise ValueError('本地组件渲染失败 '+str(exc)[:600]) from exc
    return cuts,results,fps


def reduced(path,seconds):
    from PIL import Image
    data=pair_render.run('ffmpeg','-nostdin','-v','error','-ss',f'{seconds:.6f}','-i',path,
                         '-an','-frames:v','1','-vf','scale=240:136:flags=area,format=rgb24',
                         '-f','rawvideo','pipe:1')
    if len(data)!=240*136*3:
        raise ValueError('成片核验缺帧。')
    return Image.frombytes('RGB',(240,136),data)


def distance(a,b):
    from PIL import ImageChops,ImageStat
    diff=ImageChops.difference(a,b)
    return sum(ImageStat.Stat(diff).mean)/3


def inspect(movie,demo,records,fps):
    """Check each component's decoded region after multiplexing, above the subtitle area."""
    for rec in records:
        x,y,w,h=rec['rect']
        box=(max(0,round(x*240)),max(0,round(y*136)),min(240,round((x+w)*240)),
             min(104,round((y+h)*136)))
        a=reduced(demo,(rec['frame']-.12)/fps).crop(box)
        b=reduced(movie,rec['ms']/1000).crop(box)
        c=reduced(demo,rec['first']/fps).crop(box)
        diff,change=distance(a,b),distance(a,c)
        rec.update(mean_error=round(diff,3),change=round(change,3))
        if diff>11 or change<1.1:
            raise ValueError(f"第 {rec['cue']} 句的组件画面与成片不符或无变化，请检查该段。")
        for event in rec.get('anchors',[]):
            slip=event['rendered_ms']-event['ms']
            if slip<0 or slip>math.ceil(1000/fps):
                raise ValueError('词与画面的调度相差超过一帧。')
            # Compare actual multiplexed pixels with a nearby frame in the insert.
            # No dimension-only or file-exists approval. This does not judge semantics.
            f=event['frame']
            ref=reduced(demo,(f+.1)/fps).crop(box)
            watch=reduced(movie,event['rendered_ms']/1000).crop(box)
            error=distance(ref,watch)
            if error>14:
                for adjacent in (f-1,f+1):
                    if rec['first']<=adjacent<rec['first']+rec['frames']:
                        error=min(error,distance(reduced(demo,(adjacent+.1)/fps).crop(box),watch))
            event.update(frame_lag_ms=slip,mean_error=round(error,3))
            if error>14:
                raise ValueError('成片未显示该动作的预期画面 '+event['word'])


def render(folder,rev,source,talk,shots,materials,browser,out,rows):
    with tempfile.TemporaryDirectory(dir=rev,prefix='.motion-') as tmp:
        demo=Path(tmp)/'inserts.mp4'
        cuts,records,fps=raster(folder,talk,shots,materials,browser,demo)
        screen=pair_render.probe(demo)
        result=pair_render.render(source,demo,talk,screen,cuts,out,rows)
        log=rev/'mounts.json'
        try:
            inspect(out,demo,records,fps)
        finally:
            log.write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
    return dict(result,component_log=str(log),motion_fps=fps,checked=len(records))


def matches_frames(x,y):
    """Do not let the average over a static background hide a lost small control."""
    row=96*3
    frame=row*54
    n=min(len(x),len(y))
    if not n or len(x)%frame or len(y)%frame or abs(len(x)-len(y))>frame:
        return False
    total=0
    previous=set()
    for start in range(0,n,frame):
        delta=bytes(abs(a-b) for a,b in zip(x[start:start+frame],y[start:start+frame]))
        total+=sum(delta)
        # Require persistent local disagreement to tolerate a single frame of cut jitter.
        hot=set()
        for r in range(0,54,3):
            for c in range(0,row,18):
                i=r*row+c
                if sum(delta[i:i+18]+delta[i+row:i+row+18]+delta[i+2*row:i+2*row+18])>54*33:
                    hot.add(i)
        if previous & hot or (n==frame and hot):
            return False
        previous=hot
    return total/n<=7
