"""FredTalk shot selection and time binding. Only local source words become cue times."""
from pathlib import Path
from functools import lru_cache
from bisect import bisect_right
import json
import re
import solo_story as story

ASSETS = Path(__file__).resolve().parents[1]/'assets'/'fred'
FAMILY = dict(photo='paper',library='paper',compare='compare',input='compare',count='bill',
              toggle='booking',press='booking',route='desk',transform='desk',steps='desk')
INTENT = {
 'compare':r'对比|比较|版本|方案|挑选|先看|再看|第二|哪个|compare|versus|rather',
 'booking':r'点击|点一下|选中|购买|确认|开启|提交|关闭|按钮|切换|设置|click|apply|select',
 'bill':r'费用|预算|账单|合计|金额|一共|扣掉|除以|每月|增加到|\d+\s*(?:元|克|%|[mkg]l)|price|cost|total',
 'paper':r'图中|数据显示|来源|报告|证据|原文|文章|截图|看到|页面|仔细看|show|according',
 'quote':r'周[一二三四五六日天]|星期|上午|下午|点整|日历|安排|计划|预约|calendar|schedule',
 'desk':r'然后|接着|同时|交给|发送|传给|做成|变成|转成|第一步|第二步|流程|步骤|workflow|then',
 'cutline':r'剪掉|片段|播放|停顿|裁剪|前后|压缩|吸合|去除|删除|删掉|cut|trim|remove'
}


@lru_cache(maxsize=1)
def guide():
    return {s['id']:s for s in json.loads((ASSETS/'guide.json').read_text(encoding='utf8'))}


def look():
    return dict(film=str(ASSETS/'showcase.mp4'),first=str(ASSETS/'compare.jpg'),
                visual_index=str(ASSETS/'guide.json'),chapters=[
                    dict(id=s['id'],at=s['start'],use=s['use'],sheet=str(ASSETS/s['sheet']),
                         direction=s['direction']) for s in guide().values()])


def analyze(lines):
    rows=[]
    for n,text in enumerate(lines,1):
        guessed=story.propose(text)
        picks=[key for key,pattern in INTENT.items() if re.search(pattern,text,re.I)]
        basic=FAMILY.get(guessed['kind'])
        if basic and basic not in picks:
            picks.append(basic)
        rows.append(dict(cue=n,text=text,conditional=bool(story.NEGATION.search(text)),
            references=[dict(id=k,frame=guide()[k]['sheet'],observe=guide()[k]['direction']) for k in picks[:3]],
            subject=guessed.get('query') or guessed.get('label') or None,
            anchor=guessed.get('anchor'),suggestion=guessed,
            check='复核条件、否定与实际结果' if story.NEGATION.search(text) else
                  ('找可见原物和前后两态' if picks else '看原片，明确本句需要观众看见的事实或保留人物')))
    return rows


ORDINAL=re.compile(r'第\s*([一二三四1234])(?:张|个|款|版|种|份|号|只|幅|项)?')
UNRESOLVED=re.compile(r'[？?]|吗[。！!…]?$|改成|改选|改为|算了|等等|还是选|说错|换成|更正|改口|重新选|反悔|也许')


def selected_index(word):
    return int(word)-1 if word.isdigit() else '一二三四'.index(word)


def auto_chain(cues, edits):
    """Consecutive examples + explicit selection. Preserve identity across later controls."""
    if edits.get('shots') or edits.get('sequences'):
        return []
    plans = [story.propose(c['text']) for c in cues]
    for i,first in enumerate(plans):
        if first['kind']!='photo':
            continue
        j=i
        items=[]
        beats=[]
        while j<len(plans) and plans[j]['kind']=='photo' and j<i+4:
            p=plans[j]
            items.append(dict(name=p['label'],query=p['query']))
            beats.append(dict(cue=cues[j]['id'],anchor=p['anchor'],action='focus',index=j-i))
            j+=1
        if j==len(plans) or len(set(x['name'] for x in items))<2 or len(items)<2:
            continue
        selection=cues[j]['text']
        m=re.search(r'(?:选用|选中|选择|喜欢|我选|就用|保留|我要)(?:了|这|的是|第)*([一二三四1234])(?:张|个|款|版|种|份|号)',selection)
        if not m or story.NEGATION.search(selection):
            continue
        if (UNRESOLVED.search(selection) or len(ORDINAL.findall(selection))>1 or
                len({x['name'] for x in items})!=len(items) or
                (j+1<len(cues) and re.search('改成|改选|算了|更正|说错|换成|还是选',cues[j+1]['text']))):
            raise ValueError('选项含疑问、改口或重名。根据完整语境明确最终选择后再确认。')
        pick=selected_index(m[1])
        if pick>=len(items):
            raise ValueError('原话里的选择超出了已出现的选项。')
        start=i
        if i and re.search(r'选|挑|对比|找|比较|看看',cues[i-1]['text']) and not story.NEGATION.search(cues[i-1]['text']):
            start-=1
        title=cues[start]['text'].strip('。？！?，,、… \n')
        if start<i:
            beats.insert(0,dict(cue=cues[start]['id'],anchor=title,action='spread'))
        beats.append(dict(cue=cues[j]['id'],anchor=selection[max(m.start(),m.start(1)-int(selection[m.start(1)-1]=='第')):m.end()],action='choose',index=pick))
        j+=1
        for kind in ('toggle','press'):
            if j<len(plans) and plans[j]['kind']==kind:
                p=plans[j]
                beats.append(dict(cue=cues[j]['id'],anchor=p['anchor'],action=kind,
                                  label=p['label'],on=p.get('on')))
                j+=1
        return [dict(family='compare',title=title[:28],items=items,beats=beats)]
    return calendar_chain(cues)


CLOCK=r'(凌晨|上午|下午|晚上|中午|早上)?([一二三四五六七八九十两零〇\d]{1,3})[点时](?!间|候)'


def clock_hour(period,word):
    hour=int(story.number(word))
    if period in ('下午','晚上','中午') and hour<12:
        hour+=12
    return hour


def calendar_chain(cues):
    """Bind the description, placement and confirmation only for an explicit workflow."""
    for i,c in enumerate(cues):
        line=c['text'].strip('。，！! \n')
        source=re.fullmatch(r'(?:周|星期)([一二三四五六日天])\s*'+CLOCK+
                            r'(?:整)?[，,、：: ]+([^，,。！？:：、]{1,12})',line)
        if not source:
            continue
        day,period,word,what=source.groups()
        day=day.replace('天','日')
        hour=clock_hour(period,word)
        if (not period and hour<=12) or hour not in range(1,22):
            continue
        final=next((j for j in range(i+1,min(len(cues),i+8))
                    if re.search(r'(?:点击|按下|点一下|点按|选择)(?:确认)?添加',cues[j]['text'])),None)
        if final is None:
            continue
        first=i-1 if i and re.search('日程|安排|排期|日历',cues[i-1]['text']) else i
        block=''.join(item['text'] for item in cues[first:final+1])
        if (story.NEGATION.search(block) or UNRESOLVED.search(block) or
                re.search(r'取消|撤销|推迟|暂缓|延后|改期|小时|分钟|直到|截止|结束时间|持续',block)):
            continue
        # Use the words already in the recording. Never invent a calendar date or a duration.
        title=cues[first]['text'].strip('，。！？,!? \n') if first<i else '日程安排'
        if not 1<=len(title)<=17:
            continue
        after=[s.strip() for row in cues[i+1:final+1] for s in
               re.split(r'[，,。！!]',row['text']) if s.strip()]
        if len(after)<2 or any(len(v)>30 for v in after[:2]):
            continue
        data=dict(title=title,intro='日程',date='周'+day,hour=hour,subject=what,
                  after=[v+'。' for v in after[:2]])
        beats=[]
        if first<i:
            beats.append(dict(cue=cues[first]['id'],anchor=title,phase=0))
        beats.extend([dict(cue=c['id'],anchor=line[:source.end(1)],phase=1),
                      dict(cue=c['id'],anchor=what,phase=2)])
        tags=[(3,r'(?:周|星期)'+('[日天]' if day=='日' else day)),
              (4,CLOCK),(5,r'放进|放入|拖进|拖入|排进|填入|放到|移入|拖到|排到|落在|放在|写入'),
              (6,r'核对|检查|确认时间|查看'),(7,r'(?:点击|按下|点一下|点按|选择)(?:确认)?添加')]
        for row in cues[i+1:final+1]:
            for phase,pattern in tags:
                m=re.search(pattern,row['text'])
                if m and phase>beats[-1]['phase']:
                    anchor=m[0]
                    # An optional inspection can land on its object. Do not infer a missing
                    # verb's onset. Never substitute the subject, date or final click.
                    if phase==6:
                        try:
                            story.match_words(row,anchor)
                        except ValueError:
                            found=re.match(r'\s*(时间|日期|事项|日程|安排)',row['text'][m.end():])
                            if not found or row['text'].count(found[1])!=1:
                                raise
                            anchor=found[1]
                    beats.append(dict(cue=row['id'],anchor=anchor,phase=phase))
        if {5,7}.issubset({b['phase'] for b in beats}):
            return [dict(family='quote',title=title,data=data,beats=beats)]
    return []


def check_calendar(data,text):
    from fred_native.quote import day_column
    day,col=day_column(data['date'])
    weekdays=re.findall(r'(?:周|星期)([一二三四五六日天])',text)
    if any('一二三四五六日'.index(v.replace('天','日'))!=col for v in weekdays):
        raise ValueError('日历日期与口播星期不符。')
    if day and not (day.isoformat() in text or re.search(fr'{day.year}年0?{day.month}月0?{day.day}[日号]',text)):
        raise ValueError('具体年月日没有原文依据，只有星期时 date 直接填周几。')
    if not day and not weekdays:
        raise ValueError('缺少明确的星期。')
    times=re.findall(CLOCK,text)
    iso_times=re.findall(r'(?<!\d)([01]?\d|2[0-3])[:：](\d{2})(?!\d)',text)
    if (not (times or iso_times) or re.search(CLOCK+r'\s*(?:半|一刻|三刻|[一二三四五六七八九十两零〇\d])',text)
            or any(minute!='00' for _,minute in iso_times) or re.search(r'小时|分钟|持续|半天|一整天',text)):
        raise ValueError('请按原话选择支持该时间精度的画面，不能推测或取整。')
    if any(int(hour)!=data['hour'] for hour,_ in iso_times):
        raise ValueError('日历时间与口播不符。')
    for period,word in times:
        if data['hour']!=clock_hour(period,word):
            raise ValueError('日历时间与口播不符。')
    if story.clean(data['subject']) not in story.clean(text):
        raise ValueError('事项必须能在本段原话中找到。')


def material(name, queries):
    v=queries.get(story.safe_query(name),name)
    if isinstance(v,str):
        return story.safe_query(v)
    if not isinstance(v,dict) or set(v)-{'query','url','source_url','credit','license_name'}:
        raise ValueError('素材只能绑定公开查询名或带出处的图源。')
    return dict(v,query=story.safe_query(v.get('query',name)))


def sequence(spec,cues,duration,presenter,queries):
    if not isinstance(spec,dict) or set(spec)-{'family','title','items','beats','data','reason','pre_ms','hold_ms'}:
        raise ValueError('检查连续镜头的字段。')
    group=spec.get('family')
    if group not in guide():
        raise ValueError('仅支持 FredTalk 的七种连续镜头。')
    title=spec.get('title')
    if not isinstance(title,str) or not 1<=len(title.strip())<=32:
        raise ValueError('请给连续镜头一个可读的本期主题。')
    native='data' in spec
    if native:
        data=spec['data']
        if not isinstance(data,dict) or set(data)-set(guide()[group]['fields']):
            raise ValueError('原生分镜只收本期数据。图片通过 items 绑定，不能直接传文件路径。')
        if len(json.dumps(data,ensure_ascii=False,allow_nan=False))>12000:
            raise ValueError('分镜数据过长。')
        if data==next(s['data'] for s in json.loads((ASSETS/'showcase.json').read_text(encoding='utf-8-sig'))['scenes'] if s['id']==group):
            raise ValueError('演示数据不可直接用作本期内容。请据原稿换题。')
        from fred_native import validate
        validate(group,data)
    items=[]
    for item in spec.get('items',[]):
        if not isinstance(item,dict) or set(item)-{'name','query'} or not isinstance(item.get('name'),str) or not 1<=len(item['name'])<=18:
            raise ValueError('每项需要简短的 name，可选 query 查找本期图片。')
        items.append(dict(name=item['name'],query=material(item['query'],queries) if item.get('query') else ''))
    if native and items and (group!='compare' or len(items) not in (3,4) or any(not x['query'] for x in items)):
        raise ValueError('原生 compare 需要三或四张实际图，其余原生镜头使用 data。')
    if not native and (group!='compare' or not 2<=len(items)<=4 or any(not x['query'] for x in items)):
        raise ValueError('实物比较需提供 2–4 件有原图依据的对象。其他七镜使用 data。')
    if len({x['name'] for x in items})!=len(items):
        raise ValueError('请给每个选项单独的名称。')
    by_id={c['id']:c for c in cues}
    beats=[]
    pick=None
    for event in spec.get('beats',[]):
        if not isinstance(event,dict) or set(event)-{'cue','anchor','occurrence','action','index','label','on','phase'}:
            raise ValueError('分镜事件含未知字段。')
        c=by_id.get(event.get('cue'))
        if not c or not event.get('anchor'):
            raise ValueError('每个变化都要引用原句和原词。')
        a,b=story.match_words(c,event['anchor'],event.get('occurrence',1))
        if beats and (a-beats[-1]['at']<180 or c['id']<beats[-1]['cue']):
            raise ValueError('动作时间倒序或过密，请合并动词。')
        if (story.NEGATION.search(c['text']) or UNRESOLVED.search(c['text'])) and not spec.get('reason') and event.get('action')!='spread':
            raise ValueError('否定或假设语境请说明真实动作方向。')
        if native:
            phase=event.get('phase')
            if type(phase)!=int or not 0<=phase<len(guide()[group]['beats']) or (beats and phase<=beats[-1]['phase']):
                raise ValueError('phase 须按 guide.json 的局部拍点顺序递增，从 0 起算。')
            event=dict(event,source=guide()[group]['action_seconds'][phase])
        else:
            act=event.get('action')
            if act not in ('spread','focus','choose','toggle','press'):
                raise ValueError('未知的比较事件。')
            order=['spread','focus','choose','toggle','press']
            if beats and (order.index(act)<order.index(beats[-1]['action']) or
                          (act!='focus' and beats[-1]['action']==act)):
                raise ValueError('不要重复确认或反向执行，按最终选择划分动作。')
            if act in ('focus','choose'):
                if type(event.get('index'))!=int or not 0<=event['index']<len(items):
                    raise ValueError('选中的对象不存在。')
                if act=='choose':
                    numbers=ORDINAL.findall(event['anchor']) or ORDINAL.findall(c['text'])
                    if numbers and (len(numbers)!=1 or selected_index(numbers[0])!=event['index']):
                        raise ValueError('原话里的序号与选中的对象不符。')
                    if not numbers and items[event['index']]['name'] not in c['text'] and not spec.get('reason'):
                        raise ValueError('请核实最终选择并说明依据。')
                    pick=event['index']
                if act=='focus' and items[event['index']]['name'] not in c['text'] and not spec.get('reason'):
                    raise ValueError('聚焦对象必须与口播一致。')
            if act in ('toggle','press'):
                if pick is None or not isinstance(event.get('label'),str) or not 1<=len(event['label'])<=14:
                    raise ValueError('操作需绑定已选对象。')
                if event['label'] not in c['text'] and not spec.get('reason'):
                    raise ValueError('控件标签须对应本句原词。')
                if act=='toggle' and (type(event.get('on'))!=bool or
                        re.search('关闭|关掉|禁用|开启|打开|启用',event['anchor']) and
                        bool(re.search('开启|打开|启用',event['anchor']))!=event['on']):
                    raise ValueError('开关方向与原词不符。')
        beats.append(dict(event,at=a,until=b))
    if len(beats)<2:
        raise ValueError('连续镜头需要两个或更多真实原词。')
    pre,hold=spec.get('pre_ms',360),spec.get('hold_ms',700)
    if type(pre)!=int or type(hold)!=int or not 0<=pre<=2000 or not 250<=hold<=3000:
        raise ValueError('请检查连续镜头的准备和停留时间。')
    first,last=beats[0],beats[-1]
    if native and group=='quote':
        check_calendar(data,''.join(c['text'] for c in cues if first['cue']<=c['id']<=last['cue']))
    start=max(850 if presenter else 0,first['at']-pre)
    if start>first['at']:
        start=first['at']
    end=min(duration,max(by_id[last['cue']]['end_ms']+180,last['until']+hold))
    if end-last['at']<350:
        raise ValueError('最后一个动作缺少结果停留时间。')
    return dict(cue=first['cue'],last_cue=last['cue'],kind='native' if native else 'sequence',
                family=group,component='fred/'+group,label=title,objects=items,beats=beats,
                start_ms=start,end_ms=end,trigger_ms=first['at'],impact_ms=last['at'],anchor_end_ms=first['until'],
                settle_ms=min(end-120,max(last['until'],last['at']+460)),anchor=first['anchor'],
                query='',after_query='',data=spec.get('data'),reason=spec.get('reason',''),manual=True)


def plan(cues,duration,edits,presenter):
    if not isinstance(edits,dict):
        raise ValueError('剪辑指令需要 JSON 对象。')
    seqs=edits.get('sequences',auto_chain(cues,edits))
    if not isinstance(seqs,list):
        raise ValueError('sequences 必须是数组。')
    singles={k:v for k,v in edits.items() if k!='sequences'}
    shots=[]
    consumed=set()
    for spec in seqs:
        s=sequence(spec,cues,duration,presenter,edits.get('queries',{}))
        ids=set(range(s['cue'],s['last_cue']+1))
        if ids & consumed:
            raise ValueError('两个连续镜头覆盖了同一句。')
        consumed |= ids
        s["manual"]="sequences" in edits
        shots.append(s)
    if consumed:
        if any(e['cue'] in consumed for e in singles.get('shots',[])):
            raise ValueError('同一句已经属于连续镜头。')
        singles['shots']=list(singles.get('shots',[]))+[dict(cue=i,kind='keep') for i in sorted(consumed) if any(c['id']==i for c in cues)]
    extras,warnings=story.storyboard(cues,duration,singles,presenter,continuous=False)
    for s in extras:
        s['family']=FAMILY[s['kind']]
    shots.extend(extras)
    shots.sort(key=lambda s:s['trigger_ms'])
    if shots and not presenter:
        shots[0]['start_ms']=0
        shots[-1]['end_ms']=duration
    for left,right in zip(shots,shots[1:]):
        if not presenter or right['start_ms']-left['end_ms']<280:
            split=min(right['trigger_ms'],max(right['start_ms'],left['settle_ms']+230))
            left['end_ms']=right['start_ms']=split
    for s in shots:
        if s['end_ms']-s['settle_ms']<100 or s['end_ms']-s['start_ms']<550:
            raise ValueError('镜头交叠，需合并动作或回到主讲。')
    if not presenter:
        linked={s['cue'] for s in shots}|{b['cue'] for s in shots for b in s.get('beats',[])}
        uncovered=[]
        run=[]
        for c in cues:
            if c['id'] in linked:
                run=[]
                continue
            run.append(c)
            if len(run)>=2 or c['end_ms']-run[0]['start_ms']>2800:
                uncovered.extend(x['id'] for x in run if x['id'] not in uncovered)
        if uncovered:
            warnings.append(f'第 {uncovered} 句没有对应素材，不能用上句静帧覆盖。请补充连续镜头。')
    return shots,warnings


def local_seconds(s,ms):
    """Piecewise mapping keeps every user-supplied word exactly on its chosen phase."""
    marks=[(b['at'],b['source']) for b in s['beats']]
    if marks[0][0]>s['start_ms']:
        marks.insert(0,(s['start_ms'],0.0))
    ref=guide()[s['family']]
    marks.append((s['end_ms'],ref['end']-ref['start']-.002))
    i=max(0,min(len(marks)-2,bisect_right([a for a,_ in marks],ms)-1))
    (a,b),(c,d)=marks[i:i+2]
    return b+(d-b)*max(0,min(1,(ms-a)/max(c-a,1)))
