"""Persistent script-led edit decisions, shared by the built-in and external renderers."""
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile

import editing_library as lib
import episode_visual
import motion_lookup
from edit_session import plan_lock, write_atomic
from reference_edits import digest, read
from selection import source_segments
from style_registry import ROOT, confirmed_workflow

STATE = 'episode-edit.json'
JOBS = ('keep', *lib.FUNCTIONS)


def words(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('请填写'+label)
    return value.strip()


def signature(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode('utf8')).hexdigest()


def local(folder, path):
    p = Path(path).expanduser()
    return (folder/p).resolve(strict=True)


def relative(folder, path):
    path = Path(path).resolve()
    try:
        return os.path.relpath(path, folder).replace(os.sep,'/')
    except ValueError:  # Windows resources on another drive
        return str(path)


def interval(value):
    if (not isinstance(value,(list,tuple)) or len(value)!=2 or not all(type(x) in (int,float) and math.isfinite(x) for x in value)
            or not 0 <= value[0] < value[1]):
        raise ValueError('需要真实、递增的入出点秒数。')
    return list(value)


def initialise(folder, script, presenter=None):
    folder, script = Path(folder).resolve(), Path(script).resolve(strict=True)
    folder.mkdir(exist_ok=True,parents=True)
    with plan_lock(folder):
        ensure_project_entry(folder)
        if (folder/STATE).exists():
            existing = read(folder/STATE)
            if existing['script_sha256'] != digest(script):
                raise ValueError('工程已有另一版口播。保留原工程并为新稿指定目录。')
            return
        units = source_segments(script.read_text(encoding='utf-8-sig'))
        if not units:
            raise ValueError('口播稿为空。')
        board = {'schema':'ui-motion-fusion/episode@1','script_sha256':digest(script),'script':relative(folder,script),
                 'visual_direction':1,'synopsis':None,'units':[{**u,'revision':0} for u in units], 'outputs':[], 'references':{},
                 'source_media':relative(folder,presenter) if presenter else None}
        write_atomic(folder/STATE,board)


def ensure_project_entry(folder):
    """Leave the continuation command where an editor opening only the project will look."""
    folder=Path(folder).resolve()
    guide=folder/'AGENTS.md'
    body=('# 续剪本期口播\n\n本目录的 episode-edit.json 是本期剪辑记录。修改现有镜头先在本目录运行 '
          '`python -B -X utf8 continue_edit.py resume --at 00:09.00`（换成本期时码），或使用 --shot 2。'
          '保留旧母版，将本次源码、变更的镜头和新母版写回此工程。\n\n'
          '内置剪法只改该镜 inputs，按返回的 revision 运行 trial，再 deliver 到新文件。'
          '外部工具只渲染目标镜头；取得修订母版后，将改过的源码存回这里，运行 '
          '`python -B -X utf8 continue_edit.py revise --unit U002 --media 修订母版.mp4 --implementation 实际改过的源码`。'
          '该命令核对其余画面与原声，更新这一镜及其观看缺口。最后重新 resume 核对新版本。'
          '需要给用户一份单独的 MP4 时，可另复制已登记的母版。\n')
    if guide.exists() and guide.read_text(encoding='utf-8-sig',errors='replace')!=body:
        guide=folder/'继续剪辑.md'
    if not guide.exists():
        with guide.open('x',encoding='utf8') as f:f.write(body)
    runner=folder/'continue_edit.py'
    if runner.is_symlink():
        raise ValueError('续剪入口是外部链接，请保留它并检查本工程的来源。')
    if not runner.exists() or runner.stat().st_size==0:
        # Read the complete release resource before creating an entry at its final path.
        content=(lib.ROOT/'assets/reference-edits/continue_edit.py').read_bytes()
        if not content:raise ValueError('Skill 中的续剪模板为空。请修复安装后重试。')
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(dir=folder,prefix='.continue-',suffix='.tmp',delete=False) as f:
                tmp=Path(f.name)
                f.write(content)
            os.replace(tmp,runner)
        finally:
            if tmp is not None:tmp.unlink(missing_ok=True)
    hint=folder/'editorial'/'skill-location.json'
    if not hint.exists():
        hint.parent.mkdir(exist_ok=True,parents=True)
        write_atomic(hint,{'skill':relative(folder,lib.ROOT)})


def unit_for(board, key):
    found = next((u for u in board['units'] if u['id']==key),None)
    if not found:
        raise ValueError('未知原句编号 '+str(key))
    return found


def whole_read(board):
    return bool(board['synopsis']) and all(u.get('decision') for u in board['units'])


def guarded(board, key, rev=None):
    u = unit_for(board,key)
    if rev is not None and rev != u['revision']:
        raise ValueError('这镜已更新。请 resume 后按新 revision 修改。')
    return u


def join_units(board, groups, script):
    if not isinstance(groups, list) or not script or digest(script) != board['script_sha256']:
        raise ValueError('合镜需要本工程已登记的原稿和一组相邻原句编号。')
    original = Path(script).read_text(encoding='utf-8-sig')
    used = set()
    for ids in groups:
        if not isinstance(ids, list) or len(ids) < 2 or not all(isinstance(k,str) for k in ids):
            raise ValueError('join 每组填写两个或更多相邻原句编号。')
        first = unit_for(board, ids[0])
        start = board['units'].index(first)
        units = board['units'][start:start+len(ids)]
        if [u['id'] for u in units] != ids or used.intersection(ids) or any(u.get('decision') for u in units):
            raise ValueError('请在选材前按原文顺序合并连续原句，每条原句仅用一次。')
        for left, right in zip(units,units[1:]):
            if original[left['span']['end']:right['span']['start']].strip():
                raise ValueError('两段之间含独立的标记或其他文字，请保留各自的原句范围。')
        used.update(ids)
        end = units[-1]['span']['end']
        board['units'][start:start+len(ids)] = [{**first, 'quote':original[first['span']['start']:end],
            'span':{'start':first['span']['start'],'end':end}}]


def decide(board, data, script=None):
    synopsis = words(data.get('synopsis') or board['synopsis'],'整段的核心问题和回答')
    if data.get('join'):
        join_units(board, data['join'], script)
    for key, parts in data.get('split',{}).items():
        u=unit_for(board,key)
        if (u.get('decision') or not isinstance(parts,list) or len(parts)<2 or
                any(not isinstance(p,str) or not p.strip() for p in parts) or ''.join(parts)!=u['quote']):
            raise ValueError('仅可在选材前按原文连续拆句；拼合后须逐字相同。')
        start=u['span']['start'];new=[]
        for i,quote in enumerate(parts,1):
            new.append({'id':f'{key}.{i}','quote':quote,'span':{'start':start,'end':start+len(quote)},'revision':0})
            start+=len(quote)
        index=board['units'].index(u)
        board['units'][index:index+1]=new
    rows = data.get('units')
    if not isinstance(rows,list) or not rows or len({r['id'] for r in rows})!=len(rows):
        raise ValueError('每条原句标一次用途。')
    for row in rows:
        u = guarded(board,row['id'],row.get('revision'))
        why = words(row.get('why'),'这句话要让观众看懂什么')
        if row.get('job') not in JOBS:
            raise ValueError('job 应为 '+', '.join(JOBS))
        d = {'job':row['job'],'why':why}
        visual = row.get('visual', (u.get('decision') or {}).get('visual') if row['job'] != 'keep' else None)
        if visual is not None or (board.get('visual_direction') and row['job'] != 'keep'):
            d['visual'] = episode_visual.direction(visual, u['quote'])
        if 'seconds' in row:d['seconds']=interval(row['seconds'])
        if row.get('proof'):d['proof']=True
        if d!=u.get('decision'):
            if u.get('decision') and row.get('revision')!=u['revision']:
                raise ValueError('修改已有判断需要该镜当前 revision。')
            for key in ('candidates','motion_lookup','choice','trial','review'):
                u.pop(key,None)
            u.update(decision=d, revision=u['revision']+1)
    board['synopsis'] = synopsis


def choices(board, u, ident=None, offset=0, query=None, folder=None, recipes_only=False):
    if not whole_read(board):
        raise ValueError('先读完全稿，给每条原句登记观众问题或留真人的理由。')
    if offset<0:
        raise ValueError('offset 不能为负数。')
    lookup=motion_lookup.search(u,query,folder)
    numbered=[r['id'] for r in lookup['matches']]
    if folder and ident and ident not in numbered and ident!='original':
        raise ValueError('该编号不在指定分类中。')
    # A lookup without a visual match must not silently substitute unrelated recipes.
    inspect_recipe=ident and ident!='original' and not lib.numbered_motions.number(ident)
    recipes=lib.options(u) if recipes_only or inspect_recipe else []
    ids=recipes if recipes_only or inspect_recipe else numbered
    keys = [ident] if ident else ids[offset:offset+3]+['original']
    if any(k!='original' and k not in ids and not lib.numbered_motions.number(k) for k in keys):
        raise ValueError('该条目没有可调用的投稿剪法。')
    result = [lib.card(k) for k in keys]
    evidence={r['id']:r for r in lookup['matches']}
    for card in result:
        if card['id'] in evidence:card['lookup_evidence']=evidence[card['id']]
    u['motion_lookup']={**lookup,'matches':lookup['matches'][:3],
                        'candidate_count':len(numbered),'shown_ids':[k for k in keys if lib.numbered_motions.number(k)]}
    u['candidates'] = sorted(set(u.get('candidates',[]))|set(keys))
    return {'unit':u['id'],'quote':u['quote'][:720],'quote_length':len(u['quote']),'decision':u['decision'],'cards':result,
            'motion_lookup':u['motion_lookup'],
            'next_offset':offset+3 if not ident and offset+3<len(ids) else None,
            'choose':'对照整句原意和已看素材，比较候选动作的起态、触发和结果。原画面已讲清可选 original，采用库内动作时选完整编号，由 trial 调用。用 --query 或 --folder 细查，其他既有剪法可用 --recipes 浏览。'}


def check_motion_order(unit,card):
    if card.get('verified_order'):
        actions = [c['action'] for c in unit['decision'].get('visual', {}).get('cues', [])]
        for text in (unit['quote'], unit['decision']['why'], '，然后'.join(actions)):
            if not text:
                continue
            conflict=motion_lookup.reversed_order(motion_lookup.requested_order(text),card['verified_order'])
            if conflict:
                raise ValueError('本句需要'+' → '.join(conflict['requested'])+'，编号 '+card['id']+' 的实际顺序为'+' → '.join(conflict['implemented'])+'。可继续查库或记录缺少的动作。')


def choose(board, u, ident, alternative, why, rev, aspect='motion'):
    if not whole_read(board):
        raise ValueError('整稿仍有未判断的原句。')
    if u.get('choice') and rev!=u['revision']:
        raise ValueError('修改已选手法需要当前 revision。')
    why = words(why,'取舍理由和本期材料能证明什么')
    if ident!='original' or alternative:
        if ident not in u.get('candidates',[]) or alternative not in u.get('candidates',[]):
            raise ValueError('先用 options 看所比较的两个候选，再记录取舍。')
        if lib.card(ident)['mechanism']==lib.card(alternative)['mechanism']:
            raise ValueError('两种候选用了同一剪法。比较不同动作或原画面。')
    if ident=='original' and u['decision']['job']!='keep' and not alternative:
        raise ValueError('这句需要解释。记录比较过的素材和决定保留原画面的原因。')
    if 'motion_lookup' not in u and u['decision']['job']!='keep':
        lookup=motion_lookup.search(u)
        u['motion_lookup']={**lookup,'candidate_count':len(lookup['matches']),
                            'matches':lookup['matches'][:3],'shown_ids':[]}
    selected=lib.card(ident)
    if aspect=='motion':check_motion_order(u,selected)
    c = {'id':ident,'alternative':alternative,'why':why,'implementation':selected['implementation'],
         'aspect':'original' if ident=='original' else aspect}
    if u.get('choice')!=c:
        u.update(choice=c,revision=u['revision']+1)
        u.pop('trial',None)
        u.pop('review',None)
    return c


def reference_for(board, source, u=None):
    latest=board['references'].get(source,{})
    if latest.get('kind')=='stills':
        return latest
    return (u or {}).get('auditions',{}).get(source) or latest


def current_reference(folder, board, source, u=None):
    import episode_media as media
    ref = reference_for(board,source,u)
    if not ref:
        return 'unseen'
    if ref.get('kind')=='stills':
        return 'layout-color-only' if media.matches(folder,ref['files']) else 'reference-changed'
    if not media.reference_intact(folder,ref):
        return 'reference-changed'
    scope = ref.get('observation',{}).get('mode','unseen')
    return scope


def gaps(folder, board, u):
    import episode_media as media
    if not u.get('decision'):
        return ['read-script']
    choice = u.get('choice')
    if not choice:
        return ['select']
    missing=[]
    if choice['id']!='original':
        observed=current_reference(folder,board,choice['id'],u)
        if choice.get('aspect','motion')=='motion' and observed!='continuous-observed':
            missing.append('motion-unverified')
        elif choice.get('aspect') in ('layout','color') and observed not in ('continuous-observed','frames','layout-color-only'):
            missing.append('appearance-unverified')
    trial=u.get('trial')
    if not trial or not media.trial_intact(folder,trial):
        return missing+['current-material-trial']
    if trial.get('route')=='custom' and choice['id']!='original' and not (trial.get('adaptation') or '').strip():
        missing.append('custom-borrow-untraced')
    review=u.get('review',{})
    if (review.get('trial')!=trial['sha256'] or review.get('result')!='pass' or
        review.get('reference_key')!=reference_for(board,choice['id'],u).get('key')):
        missing.append('trial-review' if review.get('result')!='revise' else 'revise-trial')
    return missing


def reading_page(units, offset, quote_offset):
    if quote_offset<0 or (offset<len(units) and quote_offset>=len(units[offset]['quote'])):
        raise ValueError('原句续读位置超出范围。')
    rows=[];budget=2300
    for i in range(offset,min(offset+12,len(units))):
        u=units[i];start=quote_offset if i==offset else 0
        snippet=u['quote'][start:start+budget]
        rows.append({'id':u['id'],'quote':snippet,**({'decision':u['decision']} if u.get('decision') else {})})
        if start+len(snippet)<len(u['quote']):return rows,i,start+len(snippet)
        budget-=len(snippet)
        if not budget:break
    next_unit=offset+len(rows)
    return rows,next_unit if next_unit<len(units) else None,0


def status(folder, board, shot=None, at=None, offset=0, quote_offset=0):
    import episode_media as media
    if offset<0:
        raise ValueError('offset 不能为负数。')
    out={'project':str(folder),'state':STATE,'synopsis':board['synopsis'],
         'confirmed_workflow':confirmed_workflow()}
    if (folder/'materials-plan.json').is_file():
        out['materials']={'plan':str(folder/'materials-plan.json'),
                          'bindings':str(folder/'materials-bindings.json') if (folder/'materials-bindings.json').is_file() else None,
                          'guide':str(ROOT/'references/material-choice-and-photo-direction.md'),
                          'next':'通读后按同一段原句并行查动作和材料。按可见细节选择来源，实看后按原句入库，有原声时码就一并登记。'}
    if shot is not None or at is not None:
        if at is not None:
            from caption_edit import milliseconds
            t=milliseconds(at)/1000
            matched=[u for u in board['units'] if u.get('trial') and u['trial']['seconds'][0]<=t<u['trial']['seconds'][1]]
            if not matched:
                raise ValueError('该时间没有已绑定的镜头。')
            u=matched[0]
        else:
            if str(shot).isdigit():
                n=int(shot)
                if not 1<=n<=len(board['units']):raise ValueError('该镜头序号不存在。')
                u=board['units'][n-1]
            else:u=unit_for(board,shot)
        src=(u.get('choice') or {}).get('id')
        shot={k:v for k,v in u.items() if k not in ('auditions','review_history','prior_trials')}
        parts,_,continuation=reading_page([u],0,quote_offset)
        shot['quote']=parts[0]['quote'];shot['next_quote_offset']=continuation or None
        return {**out,'shot':shot,'reference':reference_for(board,src,u),'remaining':gaps(folder,board,u)}
    if not whole_read(board):
        rows,following,continuation=reading_page(board['units'],offset,quote_offset)
        last=board['outputs'][-1] if board['outputs'] else None
        exported=bool(last and media.matches(folder,[last['media']]))
        return {**out,'stage':'exported' if exported else 'read-script','total_units':len(board['units']),
                'exported':exported,'completed':False,'pending':['read-script','select','current-material-trial'],
                'original_voice':'有可用的听审工具时实际听原声。只支持文字或图像的窗口使用原始音轨、已对齐字幕与播放器继续剪，交付登记听审受限。直接把音频送入不支持音频的模型会中断该窗口。',
                'units':rows,'next_offset':following,'next_quote_offset':continuation,
                'next':'读完整稿再 decide。每个解释段在 visual 里写本期主体、可见细节，以及需要时的原话与动作；留人物原声可用 keep。格式见 references/edit-an-episode.md。'}
    issues={u['id']:gaps(folder,board,u) for u in board['units']}
    pending={k:v for k,v in issues.items() if v}
    last=board['outputs'][-1] if board['outputs'] else None
    exported=bool(last and media.matches(folder,[last['media']]))
    bound=bool(exported and last.get('cut')==cut_signature(board))
    from episode_proofs import current
    proof_ok=(current(board) and (board['proofs'].get('inspection') or {}).get('scope')=='normal-sound')
    completed=bool(bound and not pending and proof_ok and last.get('conform') and last.get('full_review',{}).get('mode')=='normal-sound')
    first=next(iter(pending),None)
    return {**out,'stage':'complete' if completed else ('exported' if exported else ('edit' if pending else 'assemble')),
            'exported':exported,'current_cut_exported':bound,'completed':completed,'full_review':(last or {}).get('full_review'),
            'current_shot':first, 'proof_first':proof_units(board), 'proofs_reviewed':proof_ok,
            'pending':dict(list(pending.items())[offset:offset+12]),'pending_count':len(pending),
            'next':'按 current_shot 用 resume --shot 定位。按本句所需的可见变化并行用 options 查动作、找本期素材。结合原声和实际画面决定留人物、实拍或用 UI。用 watch 查看动作，choose 记取舍，trial 对齐原声，review 记录返修。' if pending else
            '用 deliver 合成，或 register 登记外部成片。原速带声看过整片后用 finish-review。'}


def cut_signature(board):
    return signature([[u['id'],u.get('decision'),u.get('choice'),u.get('trial',{}).get('sha256'),
                       u.get('trial',{}).get('seconds')] for u in board['units']])


def proof_units(board):
    rows=board['units']
    opening=[u['id'] for u in rows if (u.get('decision') or {}).get('seconds',[99])[0]<10] or [rows[0]['id']]
    explicit=[u for u in rows if u.get('decision',{}).get('proof')]
    if explicit:
        hardest=explicit
    else:
        priority=('handoff','cause','compare','operate','hierarchy','focus')
        candidates=[u for job in priority for u in rows if u.get('decision',{}).get('job')==job]
        hardest=candidates[:1]
    for u in hardest:
        i=rows.index(u)
        opening.append(u['id'])
        if u['decision']['job']=='handoff':
            opening.extend(x['id'] for x in rows[max(0,i-1):i+2])
    return list(dict.fromkeys(opening))
