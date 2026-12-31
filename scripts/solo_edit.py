"""Two source files in. Every insert remains traceable to a word and to its material."""
from pathlib import Path
import json
import re
import tempfile
from urllib.parse import quote

import project_io as edit_session
import project_io as episode_edit
import fred_plan
import pair_render
import solo_runtime
import solo_story
from project_io import digest

STATE = 'solo-edit.json'
SCHEMA = 'ui-motion-fusion/solo/1'


def arguments(parser):
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--video','--source',type=Path,help='带原声的视频')
    for name in ('script','project','edit','words','out'):
        parser.add_argument('--'+name,type=Path)
    parser.add_argument('--materials',type=Path,action='append',help='本期可用的本地素材目录，可重复')
    parser.add_argument('--online',action='store_true',help='只按公开主题词找图，不发送原稿、声音和影片。')
    parser.add_argument('--plan-only',action='store_true',help='先校时并生成原句与动作草案')
    parser.add_argument('--collect-only',action='store_true',help='取回候选原图供核对，不渲染')
    parser.add_argument('--no-presenter',action='store_true',default=None,help='无人物画面的配音底片，连续覆盖')
    parser.add_argument('--captions',choices=('auto','source','off'),help='全程字幕 / 原片自带字幕时仅给插镜加字 / 只导出 SRT')
    parser.add_argument('--language')
    parser.add_argument('--model')
    parser.add_argument('--refresh',action='store_true',help='重新校时')
    parser.add_argument('--exclude',action='append',default=[],help='已看过并排除的图片 SHA-256')


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def read(folder):
    state=load(folder/STATE)
    if not isinstance(state,dict) or state.get('schema')!=SCHEMA:
        raise ValueError('无法识别单片工程版本，请保留原件。')
    return state


def summary(folder,state,at=None):
    result={key:state[key] for key in ('status','problems','warnings','output','review','revision','next','audit','viewer','brief') if key in state}
    result.update(project=str(folder),edit=str(folder/STATE),method=state['alignment']['method'],
                  cues=len(state['alignment']['cues']),shots=len(state['shots']),
                  materials=len(state.get('materials',{})),components=[s['component'] for s in state['shots']])
    if at is not None:
        ms=round(float(at)*1000)
        result['line']=next((c for c in state['alignment']['cues'] if c['start_ms']<=ms<c['end_ms']),None)
        result['insert']=next((s for s in state['shots'] if s['start_ms']<=ms<s['end_ms']),None)
    return result


def review_page(rev,out,cues,shots):
    items=[]
    for c in cues:
        group=[s for s in shots if s['cue']==c['id'] or any(b['cue']==c['id'] for b in s.get('beats',[]))]
        overlap=[s for s in shots if s['start_ms']<c['end_ms'] and s['end_ms']>c['start_ms']]
        parts=' · '.join(s['component'] for s in group)
        if not group and overlap:
            parts='相邻插镜 · '+' / '.join(dict.fromkeys(s['component'] for s in overlap))
        # A full-cover insert may span earlier narration. Keep each sentence separately seekable.
        details=[]
        for s in group:
            if s.get('beats'):
                details.extend(f"{b['at']/1000:.2f}s  「{b['anchor']}」" for b in s['beats'] if b['cue']==c['id'])
            else:
                details.append(f"{s['trigger_ms']/1000:.2f}s  「{s['anchor']}」 → {s['label']}")
        items.append(dict(text=c['text'],start=c['start_ms'],parts=parts,detail='  /  '.join(details)))
    template=Path(__file__).resolve().parents[1]/'assets/approved-ui/solo-review.html'
    path=rev/'review.html'
    payload=dict(items=items,movie=quote(out.name) if out.parent==rev else out.as_uri())
    data=json.dumps(payload,ensure_ascii=False).replace('<',r'\u003c')
    path.write_text(template.read_text(encoding='utf-8').replace('__SOLO_PAYLOAD__',data),encoding='utf-8')
    return str(path)


def sources(folder,old,args):
    files={}
    for name in ('video','script','words'):
        given=getattr(args,name)
        previous=old.get('files',{}).get(name)
        if not given and previous and not (name=='words' and args.refresh):
            given=folder/previous['path']
        if not given:
            if name=='words':
                continue
            raise ValueError('新建单片工程只需 --video 带声视频 --script 口播稿 --project 新目录。')
        path=given.resolve(strict=True)
        if not path.is_file() or path==folder/STATE:
            raise ValueError('请使用独立的本地输入文件。')
        info=dict(path=episode_edit.relative(folder,path),sha256=digest(path))
        if old and info!=previous and not args.refresh:
            raise ValueError('输入已改变。请核对文件，使用新目录或加 --refresh 重新识别。')
        files[name]=info
    return files


def stamp(ms):
    seconds,millis=divmod(ms,1000)
    minutes,seconds=divmod(seconds,60)
    hours,minutes=divmod(minutes,60)
    return f'{hours:02}:{minutes:02}:{seconds:02},{millis:03}'


def captions(cues):
    """Wrap on observed pauses. Do not invent evenly spaced word clocks."""
    rows=[]
    for cue in cues:
        raw=cue['text']
        base=cue.get('script_start')
        spans=[(0,cue['start_ms'])]
        if base is not None and len(raw)>14:
            for w in cue.get('words',[]):
                if 'script_start' not in w:
                    continue
                n=w['script_start']-base
                k,t=spans[-1]
                if not 0<n<len(raw) or w['start_ms']-t<680 or cue['end_ms']-w['start_ms']<620:
                    continue
                if n-k>=16 and len(raw)-n<6:
                    continue
                if n-k>=16 or (n-k>=6 and len(raw)-n>=5 and re.search(r'[，。？！；、,\n.!?]\s*$',raw[:n])) or (
                        n-k>=8 and len(raw)-n>=9 and re.search('叫$|因为$|比如$|意思是$|就是$',raw[k:n])):
                    spans.append((n,w['start_ms']))
        spans.append((len(raw),cue['end_ms']))
        for (a,start),(b,end) in zip(spans,spans[1:]):
            text=' '.join(raw[a:b].split())
            if text and end>start:
                rows.append(dict(text=text,start_ms=start,end_ms=end))
    return rows


def reconciled(alignment,edits):
    """A heard homophone can recover the ASR span, never an invented time."""
    import copy
    cues=copy.deepcopy(alignment['cues'])
    for record in edits.get('heard',[]):
        if not isinstance(record,dict) or record not in alignment.get('differences',[]) or 'start_ms' not in record:
            raise ValueError('听审校正只能引用本次识别的原始差异记录。')
        left,right=record['script'],record['heard']
        if not left or not right or max(len(left),len(right))>5 or solo_story.NEGATION.search(left+right):
            raise ValueError('请重新核对原稿和音频。')
        start,end=record['start_ms'],record['end_ms']
        choices=[]
        for i,cue in enumerate(cues):
            # An unrecognised first or last syllable may lie just outside the matched span.
            lower=cues[i-1]['end_ms'] if i else 0
            upper=cues[i+1]['start_ms'] if i+1<len(cues) else alignment.get('audio_duration_ms',cue['end_ms'])
            if (start<lower or end>upper or start<cue['start_ms']-750 or end>cue['end_ms']+750
                    or any(w['start_ms']<end and start<w['end_ms'] for w in cue['words'])):
                continue
            prev=max((w['script_end'] for w in cue['words'] if w['end_ms']<=start),default=cue['script_start'])
            nxt=min((w['script_start'] for w in cue['words'] if w['start_ms']>=end),default=cue['script_end'])
            for match in re.finditer(re.escape(left),alignment['text'][prev:nxt]):
                choices.append((cue,prev+match.start()))
        if len(choices)!=1:
            raise ValueError('识别差异未能唯一对应到原稿。')
        cue,pos=choices[0]
        cue['words'].append(dict(text=left,script_start=pos,script_end=pos+len(left),
                                 start_ms=start,end_ms=end,heard=right))
        cue['words'].sort(key=lambda w:w['start_ms'])
        cue['start_ms']=min(cue['start_ms'],start)
        cue['end_ms']=max(cue['end_ms'],end)
    return cues


def fetch(folder,shots,args,excluded):
    from solo_materials import obtain
    pool={}
    missing=[]
    slots=[slot for item in shots for slot in [item,*item.get('objects',[])]]
    for shot in slots:
        for field,target in [('query','asset'),('after_query','after_asset')]:
            name=shot.get(field)
            if not name:
                continue
            settings=dict(name) if isinstance(name,dict) else dict(query=name)
            key=json.dumps(settings,sort_keys=True,ensure_ascii=False)
            if key not in pool:
                pool[key]=obtain(**settings,folder=folder/'materials',roots=args.materials or (),
                                 online=args.online,exclude=excluded)
            asset=pool[key]
            if asset is None:
                missing.append(f"缺少「{settings['query']}」的可用素材。请查找实物、替换关键词或改用有来源的图片。")
                continue
            p=Path(asset['path']).resolve()
            if not p.is_relative_to((folder/'materials').resolve()) or digest(p)!=asset['sha256']:
                raise ValueError('素材归档或指纹不一致，请重新取材。')
            shot[target]=asset['sha256']
    return {v['sha256']:dict(v,path=Path(v['path']).resolve().relative_to(folder).as_posix())
            for v in pool.values() if v},list(dict.fromkeys(missing))


def command(args):
    if args.check:
        return solo_runtime.check(args.model,needs_asr=not args.words)
    if not args.project:
        raise ValueError('需要 --project 独立工程目录。')
    folder=args.project.resolve()
    folder.mkdir(exist_ok=True,parents=True)
    if any((folder/f).exists() for f in (episode_edit.STATE,edit_session.PLAN,'pair-edit.json')):
        raise ValueError('此目录已有旧工程或双片工程，续剪用 resume，重剪请建立子目录。')
    with edit_session.plan_lock(folder):
        return locked(folder,args)


def flat_source(source, talk):
    """Only auto-cover a demonstrably blank audio carrier, never infer faces from cuts."""
    if 'width' not in talk:
        return False
    for fraction in (.1,.35,.65,.9):
        pixels=pair_render.run('ffmpeg','-nostdin','-v','error','-ss',str(talk['duration_ms']*fraction/1000),
                               '-i',source,'-an','-frames:v','1','-vf','scale=48:28,format=gray','-f','rawvideo','pipe:1')
        if len(pixels)!=48*28 or max(pixels)-min(pixels)>4:
            return False
    return True


def locked(folder,args):
    old=read(folder) if (folder/STATE).exists() else {}
    files=sources(folder,old,args)
    reuse=bool(old and not args.refresh and not args.model and not args.language and not old['alignment']['problems'])
    report=solo_runtime.check(args.model,needs_asr=not reuse and 'words' not in files)
    if not report['ready']:
        return dict(report,status='missing-runtime')
    solo_runtime.activate(report)
    media=pair_render.check()
    if not media['ready']:
        return dict(media,status='missing-runtime')
    import narration_align
    source,script=(folder/files[k]['path'] for k in ('video','script'))
    talk=pair_render.probe(source,True)
    revision=int(old.get('revision',0))+1
    rev=folder/f'v{revision:03d}'
    while rev.exists():
        revision+=1
        rev=folder/f'v{revision:03d}'
    out=args.out.resolve() if args.out else rev/'preview.mp4'
    if not args.plan_only and (out.exists() or out.is_symlink() or out.suffix.lower()!='.mp4'):
        raise ValueError('请指定新的 .mp4 文件，保留原片和旧版。')
    if reuse:
        alignment=old['alignment']
    else:
        words=folder/files['words']['path'] if 'words' in files else None
        with tempfile.TemporaryDirectory(dir=folder,prefix='.align-') as temp:
            # A sentence-level SRT alone cannot place an action on the verb.
            if script.suffix.lower()=='.srt':
                plain=Path(temp)/'script.txt'
                plain.write_text(narration_align.read_script(script),encoding='utf-8')
                script=plain
            alignment=narration_align.align(source,script,model=report.get('model'),words=words,language=args.language)
    if args.refresh and old and old.get('edits') and not args.edit:
        raise ValueError('重新校时后句号可能改变，请传入复核后的 --edit 或空对象重新规划。')
    edits=load(args.edit) if args.edit else old.get('edits',{})
    mode=args.captions or old.get('captions','auto')
    presenter=not args.no_presenter if args.no_presenter is not None else (
        old['presenter'] if 'presenter' in old and not args.refresh else not flat_source(source,talk))
    exclusions=list(dict.fromkeys(old.get('excluded',[])+args.exclude))
    if any(not re.fullmatch(r'[a-f0-9]{64}',x) for x in exclusions):
        raise ValueError('--exclude 需要图片内容指纹 SHA-256。')
    state=dict(schema=SCHEMA,revision=revision,files=files,alignment=alignment,edits=edits,presenter=presenter,
               problems=list(alignment['problems']),warnings=[],excluded=exclusions,captions=mode,shots=[],review='pending')
    rev.mkdir()

    def save(status,next_action):
        state.update(status=status,next=next_action)
        edit_session.write_atomic(rev/'timeline.json',state)
        edit_session.write_atomic(folder/STATE,state)
        return summary(folder,state)

    if state['problems']:
        return save('alignment-blocked','核对差异与原声，修正来源后以 --refresh 重跑，禁止猜时长。')
    if not isinstance(edits,dict):
        raise ValueError('剪辑指令需要 JSON 对象。')
    cues=reconciled(alignment,edits)
    rows=captions(cues)
    with (rev/'captions.srt').open('x',encoding='utf-8') as f:
        for i,line in enumerate(rows,1):
            f.write(f"{i}\n{stamp(line['start_ms'])} --> {stamp(line['end_ms'])}\n{line['text']}\n\n")
    try:
        shots,warnings=fred_plan.plan(cues,talk['duration_ms'],edits,presenter)
    except ValueError as error:
        if args.edit:
            raise
        shots,warnings=[],[str(error)]
    state.update(shots=shots,warnings=warnings)
    # Keep the director's worksheet small, even when there are thousands of ASR tokens.
    state['brief']=str(rev/'brief.json')
    edit_session.write_atomic(rev/'brief.json',dict(differences=alignment.get('differences',[]),
        fred=fred_plan.look(),direction=fred_plan.analyze([c['text'] for c in cues]),warnings=warnings,
        chains=[dict(family=s['family'],title=s['label'],beats=s['beats']) for s in shots if 'beats' in s],
        cues=[dict(id=c['id'],text=c['text'],start_ms=c['start_ms'],end_ms=c['end_ms'],
                   proposed=[s for s in shots if s['cue']==c['id']]) for c in cues]))
    if args.plan_only:
        return save('planned','根据原声、原画和词表逐句检查草案。按需生成 --edit 后继续 solo。')
    if not shots or warnings:
        return save('needs-direction','逐条处理缺词、时序与动作警告。听审后用 --edit 的 heard 恢复同音词，或显式选择其他原词和适当镜头。')
    if (folder/'materials').is_symlink() or (folder/'materials').resolve().parent!=folder:
        raise ValueError('素材目录不能是外部链接。')
    state['materials'],state['problems']=fetch(folder,shots,args,exclusions)
    edit_session.write_atomic(rev/'sources.json',state['materials'])
    if state['problems']:
        return save('needs-material','查阅 materials/material-search.jsonl，换公开关键词或指定已核实的来源，继续 solo。')
    if args.collect_only:
        return save('collected','逐张核实画面、署名与授权后再继续 solo。错图用 --exclude 或换词。')
    seconds=talk['duration_ms']/1000
    if seconds>=12 and not state['materials'] and any(s['kind']!='native' for s in shots):
        warnings.append('本次没有取回实物素材。检查每一段操作、比喻和例证是否已有原画支持，连续纯面板须重新选材。')
    if any(s['end_ms']-s['start_ms']>8500 and not s.get('beats') for s in shots):
        warnings.append('存在较长的单个插镜，检查是否需要补拍、切换观察部位或回到人物。')
    if len(shots)>=3 and len({s['component'] for s in shots})==1:
        warnings.append('全程只用了一种组件，请核对是否把不同原意套成同一种画面。')
    if mode=='source':
        rows=[dict(row,start_ms=max(row['start_ms'],s['start_ms']),end_ms=min(row['end_ms'],s['end_ms']))
              for row in rows for s in shots
              if min(row['end_ms'],s['end_ms'])-max(row['start_ms'],s['start_ms'])>=100]
    save('rendering','按当前工程继续 solo 可重做，旧版本保留。')
    import solo_render
    try:
        state['audit']=solo_render.render(folder,rev,source,talk,shots,state['materials'],report['browser'],out,
                                          rows if mode!='off' else [])
    except (OSError,ValueError,ImportError) as error:
        state['problems'].append(str(error))
        return save('render-blocked','修正组件、构图或本机依赖后，使用同一工程重试，未通过的文件不能交付。')
    state['output']=str(out)
    state['output_sha256']=digest(out)
    state['viewer']=review_page(rev,out,cues,shots)
    return save('rendered','逐一看素材和动词前后帧，以正常速度带声复核整条试剪，检查手机可读性。')
