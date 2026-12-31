"""Build word-anchored actions. No topic, footage or clock is built into the rules."""
import json
from pathlib import Path
import re
from functools import lru_cache
import narration_align

COMPONENTS = {'input': 'text-field', 'toggle': 'switch', 'count': 'statistic',
              'compare': 'steps', 'route': 'steps', 'transform': 'steps',
              'press': 'button', 'photo': 'fred-pins', 'steps': 'steps', 'library': None}
NUMBER = narration_align._NUM.removesuffix('%?')
MEASURE = re.compile(r'(?<![\d.点负\-十百千万亿])(' + NUMBER + r')\s*(万元|亿元|公里|千克|毫升|分钟|小时|毫秒|厘米|毫米|千米|秒|克|米|升|元|岁|年|月|天|页|次|个|张|倍|人|件|%|％|kg|km|cm|GB|MB|g|ml|px)', re.I)
NEGATION = re.compile(r'并非|不|未|没|禁止|别|避免|勿|如果|假如|可能|除非|\b(?:never|no|not|without|don.t|cannot)\b', re.I)
CUT = re.compile(r'[，。！？、；：;:!?\n]|,(?!\d{3})|(?<=\D)\.(?=\s|$)')
PUBLIC = re.compile(r'^[\w \-·]{2,54}$', re.UNICODE)
CLEAN = re.compile(r'[^\w%]+', re.UNICODE)
SWITCH = re.compile(r'开启|关闭|关掉|打开|启用|禁用|\bturn\s+(?:on|off)\b', re.I)
PRESS = re.compile(r'点击|点一下|按下|\bclick\b', re.I)
CONTROL = re.compile(SWITCH.pattern + '|' + PRESS.pattern + r'|请输入|输入|填写|填入|键入|填(?=\s*[\w])|\b(?:type|enter)\b', re.I)
RETRACT = re.compile(r'改口|说错|更正|撤销|反选|改成|改为|还是|重新选|(?:[，,]|随后|然后|再)\s*取消|\b(?:instead|rather|undo)\b', re.I)
QUESTION = re.compile(r'[?？]|是否|能否|要不要|吗[，。！,\s]*$|\b(?:should|could|would|why|how)\b', re.I)
PRIOR_DENIAL = re.compile(
    r'(?:不要|不许|不必|不能|禁止|避免|切勿|请勿|(?<!识)(?<!分)(?<!区)别|'
    r'\b(?:do not|don[’\x27]t|never|avoid))[\s，,。.!！?？：:；;…“”]*$', re.I)
CONDITION = re.compile(r'如果|假如|假设|除非|倘若|要是|若是|\b(?:if|unless)\b', re.I)


def number(raw):
    if not re.fullmatch(NUMBER,raw) or raw.startswith('百分之'):
        raise ValueError('读数需要原稿里的完整数字。')
    val=narration_align._number(raw)[1:]
    if not re.fullmatch(r'-?\d{1,10}(?:\.\d{1,5})?',val) or len(val)>11:
        raise ValueError('这个读数需要单独选用能够完整显示它的组件。')
    return val


@lru_cache(maxsize=1)
def catalog():
    path=Path(__file__).resolve().parents[1]/'assets/approved-ui/catalog.json'
    return {c['id']:c['example'] for c in json.loads(path.read_text(encoding='utf-8'))['components']}


def library(spec):
    name=spec.get('component')
    if name not in catalog() or name in ('video-player','wave-seek'):
        raise ValueError('请选择本库的可逐帧定位组件，实录音视频请用 pair。')
    example=catalog()[name]
    before,after=spec.get('before'),spec.get('after')
    if not isinstance(before,dict) or not isinstance(after,dict) or before==after:
        raise ValueError('自选组件要有两个不同的、完整的状态。')
    for props in (before,after):
        if set(props)!=set(example):
            raise ValueError(f'{name} 请完整替换示例参数 '+', '.join(example))
        data=json.dumps(props,ensure_ascii=False,allow_nan=False)
        if len(data)>6000 or re.search(r'://|data:|blob:|javascript:|file:|__proto__|\.webp\b|\.mp4\b',data,re.I):
            raise ValueError('组件只能使用本期内容。图片使用 @asset 或 @after_asset。')
        for field in ('asset','after_asset'):
            if '@'+field in data and not spec.get('query' if field=='asset' else 'after_query'):
                raise ValueError('请绑定组件图像素材。')
    return name


def clean(s):
    return CLEAN.sub('', s).casefold()


def _span(cue, phrase, occurrence):
    if not isinstance(phrase, str) or not phrase.strip() or not clean(phrase):
        raise ValueError('动作必须引用原句中的触发词。')
    hits = list(re.finditer(re.escape(phrase), cue['text'], re.I))
    if type(occurrence) is not int or not 1 <= occurrence <= len(hits):
        raise ValueError(f"第 {cue['id']} 句找不到第 {occurrence} 次「{phrase}」。")
    return hits[occurrence-1].span()


def match_words(cue, phrase, occurrence=1):
    """Bind an exact substring to ASR tokens, never distribute by sentence length."""
    text = cue['text']
    a, b = _span(cue, phrase, occurrence)
    base = cue.get('script_start')
    words = cue.get('words', [])
    if not words or cue.get('granularity')=='phrase':
        raise ValueError('缺少词级时间，不能以句长推算动作。')
    if base is not None and all('script_start' in w and 'script_end' in w for w in words):
        selected = [w for w in words if w['script_start'] < base+b and w['script_end'] > base+a]
    else:
        index = [i for i,w in enumerate(words) for _ in clean(w['text'])]
        line = ''.join(clean(w['text']) for w in words)
        m = list(re.finditer(re.escape(clean(phrase)), line))
        selected = [] if len(m)<occurrence else words[index[m[occurrence-1].start()]:index[m[occurrence-1].end()-1]+1]
    if base is not None and selected and 'script_start' in selected[0]:
        covered=''.join(text[max(a,w['script_start']-base):min(b,w['script_end']-base)] for w in selected)
        if clean(covered)!=clean(phrase):
            raise ValueError(f"第 {cue['id']} 句「{phrase}」在原声里没有完整匹配。")
    if not selected:
        raise ValueError(f"第 {cue['id']} 句「{phrase}」缺少直接的词级时间。")
    for w in selected:
        term=clean(w['text'])
        if term not in clean(phrase) and (len(term)>5 or w['end_ms']-w['start_ms']>950):
            raise ValueError('输入只有长句时间，无法绑定其中的词。请从原声识别。')
    return selected[0]['start_ms'], selected[-1]['end_ms']


def _pending(previous):
    """A subtitle boundary need not end a prohibition or conditional clause."""
    if PRIOR_DENIAL.search(previous):
        return True
    last = re.split(r'[。！？!?；;]', previous.rstrip('。！？!?；; \t\n'))[-1]
    return bool(CONDITION.search(last) and
                (re.search(r'[，,:：]\s*$', previous) or not re.search(r'[，,:：]', last)))


def _control_issue(text):
    verbs = list(CONTROL.finditer(text))
    if not verbs:
        return ''
    if len(verbs) > 1 or RETRACT.search(text):
        return '同句有多次操作或改口，请按真实动词拆镜并核对最终状态。'
    if QUESTION.search(text):
        # A "why does it ask for a password?" example can show a masked field.
        if (not SWITCH.search(text) and not PRESS.search(text) and
                re.search(r'为什么|为何|\bwhy\b', text, re.I) and
                re.search(r'密码|密钥|口令|api[ _-]?key|password|token', text, re.I)):
            return ''
        return '疑问句不能直接当作已经执行的操作。'
    return ''


def _verify_control(cue, spec):
    """The selected occurrence must name the same action and object as the picture."""
    text, kind = cue['text'], spec['kind']
    anchor = spec.get('anchor')
    a, b = _span(cue, anchor, spec.get('occurrence',1))
    if 'occurrence' not in spec and len(re.findall(re.escape(anchor), text, re.I)) > 1:
        raise ValueError('同一触发词重复出现，请用 occurrence 指明本次操作。')
    start = max((m.end() for m in CUT.finditer(text) if m.end() <= a), default=0)
    end = next((m.start() for m in CUT.finditer(text) if m.start() >= b), len(text))
    controls = list(CONTROL.finditer(text,start,end))
    crossing = [v for v in controls if v.start() < b and v.end() > a]
    if len(crossing) > 1 or (not crossing and len(controls) != 1):
        raise ValueError('请把触发词绑定到本次操作的单个动词。')
    verb = (crossing or controls)[0]
    target_end = next((v.start() for v in controls if v.start() >= verb.end()), end)
    target = clean(text[verb.end():target_end])
    label = clean(spec['label'])
    if kind == 'toggle' and not target:
        front = re.search(r'(?:把|将)\s*(.+?)\s*$', text[start:verb.start()])
        target = clean(front.group(1)) if front else ''
    if not label or label not in target or re.search(r'取消|撤销|反选|关闭|禁用',target.partition(label)[0]):
        raise ValueError('按钮或开关名称应来自本次操作的原词。')
    if kind == 'toggle':
        direction = re.sub(r'\s+', ' ', verb.group().casefold())
        if not SWITCH.fullmatch(direction) or (direction in ('开启','打开','启用','turn on')) != spec['on']:
            raise ValueError('开关方向与原词不符。')
    elif not PRESS.fullmatch(verb.group()):
        raise ValueError('按钮操作缺少对应的点击原词。')


def _verify_measure(cue, spec, value, index):
    text = cue['text']
    anchor, occurrence = ('second','second_occurrence') if index else ('anchor','occurrence')
    start, stop = _span(cue, spec.get(anchor), spec.get(occurrence,1))
    unit = spec['unit']
    found = [m for m in re.finditer(NUMBER, text)
             if start <= m.start() and m.end() <= stop and m.group() == value
             and text[m.end():].lstrip().startswith(unit)]
    if len(found) != 1:
        raise ValueError('每个读数和单位必须在绑定的原词处相连，不能挪用本句别处的单位。')


def propose(text):
    """Conservative offline pass. Uncertain claims stay with the speaker for the director."""
    if NEGATION.search(text):
        return {'kind':'keep'}
    issue = _control_issue(text)
    if issue:
        return {'kind':'keep', 'warning':issue}
    chunks = [s.strip() for s in CUT.split(text) if s.strip()]
    for s in chunks:
        if NEGATION.search(s):
            continue
        for pattern, kind in [
                (r'(?:请输入|输入|填写|填入|填|键入|type |enter )\s*([A-Za-z][\w. -]{0,25}|[\u4e00-\u9fff]{2,9})', 'input'),
                (r'(开启|关闭|关掉|打开|启用|禁用|turn on |turn off )\s*(.{2,12})$', 'toggle'),
                (r'(?:点击|点一下|按下|click )\s*[「“"]?([^「」“”"]{1,12})[」”"]?$', 'press')]:
            m = re.search(pattern, s, re.I)
            if m:
                label = m.groups()[-1].strip()
                if kind == 'toggle' and m[1] == '打开' and not re.search('开关|权限|模式|功能|选项|字幕|通知', label):
                    continue
                return dict(kind=kind, label=label, anchor=m[0], **(
                    {'on':m[1].strip().casefold() in ('开启','打开','启用','turn on')} if kind=='toggle' else {}))
        m = re.search(r'(?:将|把)?([^的]{1,6}?)(交给|传到|传给|发给|送到|倒进|放进|注入|磨成|变成|做成|转成|转换成|流入)(.{1,6})$', s)
        if m:
            kind = 'transform' if m[2].endswith('成') else 'route'
            return dict(kind=kind,items=[m[1],m[3]],anchor=m[2],second=m[3],label=m[2])
        m = re.search(r'([\u4e00-\u9fff]{2,5})[和与]\1之间(沟通|交换|传递|连接|通信)',s)
        if m:
            return dict(kind='route', items=[m[1]+' A',m[1]+' B'], label=m[2],
                        anchor=m[0],second=m[2],bidirectional=True)
    for s in chunks:
        if NEGATION.search(s) or re.search(r'[−约多几]|至少|不到|近似|大概|百分之|小于|超过|左右|差不多|\d[-~—]\d|\d[.点]\d+[千万亿](?!元)', s):
            continue
        measures = list(MEASURE.finditer(s))
        if len(measures) in (1,2):
            a,b = measures[0],measures[-1]
            if any(s[:m.start()].rstrip().endswith('第') for m in measures):
                # Ordinals select an object or a step. They do not report a measurement.
                continue
            if a[2] != b[2] or (a != b and not re.search('到|至|为|变成|改成|to ',s[a.end():b.start()])):
                continue
            if a[2] in ('个','人','件','次','张') and a[1] in ('一','两'):
                continue
            return dict(kind='count',label='用量' if a[2] in ('克','毫升','千克','升') else '读数',
                        items=[m[1] for m in measures],unit=b[2],anchor=a[0],second=b[0])
    for s in chunks:
        if NEGATION.search(s):
            continue
        m = re.search(r'(?:先看|再看|看到|看一看|认识一下|观察|拍摄|面前的|这里是|look at |this is )\s*(?:这[一只个张件杯台辆座]+)?(.{2,20})$|(?:就用|拿|用)(.{2,7}?)的(?:例子|原理|逻辑|故事|照片|方法)|(?:做|拍|喝|吃)(.{2,8})$',s,re.I)
        if m:
            obj = next(v for v in m.groups() if v)
            obj = re.sub(r'^(?:点|一杯|一只|一份|一张|一个|一下)','',obj).strip()
            if PUBLIC.fullmatch(obj) and not re.search(r'这|那|什么|怎么|为什么|就|一下|数字|字母|我的|手机号|住址|密码|账号|姓名',obj):
                return dict(kind='photo',label=obj,anchor=obj,query=obj)
    return {'kind':'keep'}


def safe_query(q):
    if not isinstance(q,str) or not PUBLIC.fullmatch(q) or re.search(
            r'\d{5}|password|token|secret|api.?key|密钥|口令|电话|住址|身份证|合同|客户|内部|机密',q,re.I):
        raise ValueError('检索词必须是简短公开的事物名称。私有内容请改用本地素材。')
    return q.strip()


def storyboard(cues, duration, edits=None, presenter=True, continuous=True):
    edits = edits or {}
    if not isinstance(edits,dict) or set(edits)-{'shots','queries','heard'}:
        raise ValueError('剪辑指令支持 shots、queries、heard。')
    changes, queries = edits.get('shots',[]), edits.get('queries',{})
    if not isinstance(changes,list) or not isinstance(queries,dict):
        raise ValueError('shots 是数组，queries 是对象。')
    index = {c['id']:c for c in cues}
    custom = {}
    for e in changes:
        if not isinstance(e,dict) or e.get('cue') not in index:
            raise ValueError('剪辑指令须指向现有句号。')
        custom.setdefault(e['cue'],[]).append(e)
    shots, warnings = [], []
    for cue in cues:
        i = cue['id']
        specs = custom.get(i,[propose(cue['text'])])
        for spec in specs:
            kind = spec.get('kind')
            if kind == 'keep':
                if i not in custom and spec.get('warning'):
                    warnings.append(f"第 {i} 句{spec['warning']}")
                continue
            if kind not in COMPONENTS or set(spec)-{'cue','kind','anchor','second','occurrence','second_occurrence','label','items','on','unit','bidirectional','query','after_query','point','hold_ms','value','reason','pre_ms','component','before','after'}:
                raise ValueError(f'第 {i} 句有未知动作或字段。')
            label = spec.get('label','')
            items = spec.get('items',[])
            if not isinstance(label,str) or not 1<=len(label)<=26 or not isinstance(items,list) or any(
                    not isinstance(v,str) or not v or len(v)>20 for v in items):
                raise ValueError(f'第 {i} 句需要简短、可读的对象和标签。')
            if kind in ('compare','route','transform','steps') and len(items)!=2:
                raise ValueError('关系变化需要两个有原句依据的对象。')
            if kind=='toggle' and type(spec.get('on')) is not bool:
                raise ValueError('开关必须有明确方向。')
            if kind in ('press','toggle') and i in custom:
                _verify_control(cue, spec)
            if kind=='input' and spec.get('value'):
                if spec['value'] not in cue['text'] or re.search('密|key|密码|secret|token',label,re.I):
                    raise ValueError('输入值必须引用原话，私密字段一律掩码。')
            if kind=='count':
                unit=spec.get('unit')
                if not isinstance(unit,str) or not unit.strip() or len(items) not in (1,2):
                    raise ValueError('数值和单位须来自原句。')
                for n, value in enumerate(items):
                    _verify_measure(cue,spec,value,n)
                items = [number(v) for v in items]
            previous=index.get(i-1)
            if previous and _pending(previous['text']) and not spec.get('reason'):
                warnings.append(f'第 {i} 句承接否定或条件，保留原片。')
                continue
            if kind not in ('photo','compare') and NEGATION.search(cue['text']) and not spec.get('reason'):
                warnings.append(f'第 {i} 句有否定或条件，保留原片，需核实动作方向。')
                continue
            try:
                a,b = match_words(cue,spec['anchor'],spec.get('occurrence',1))
                z,y = match_words(cue,spec['second'],spec.get('second_occurrence',1)) if spec.get('second') else (a,b)
                if z<a:
                    raise ValueError('第二落点必须晚于第一落点。')
            except ValueError as exc:
                if i in custom:
                    raise
                warnings.append(str(exc))
                continue
            impact = z if kind in ('route','transform','steps','compare') else a
            pre = spec.get('pre_ms',420 if kind!='photo' else 200)
            hold = spec.get('hold_ms',700)
            if not isinstance(pre,int) or not 0<=pre<=2000 or not isinstance(hold,int) or not 250<=hold<=3000:
                raise ValueError('请使用毫秒整数设置准备和停留时间。')
            start = max(0,a-pre)
            end = min(duration, max(y+hold,min(cue['end_ms']+180,y+1550),a+1100))
            if presenter:
                start=max(start,850)
                if a<start:
                    warnings.append(f'第 {i} 句触发过早，保留人物开头。')
                    continue
            query = spec.get('query','')
            if kind=='photo' and not query:
                query=label
            if query:
                query=safe_query(query)
            def resolve(name):
                if not name:
                    return ''
                source=queries.get(safe_query(name),name)
                if isinstance(source,str):
                    return safe_query(source)
                if not isinstance(source,dict) or set(source)-{'query','url','source_url','credit','license_name'}:
                    raise ValueError('不支持的素材来源字段。')
                return dict(source,query=safe_query(source.get('query',name)))
            source=resolve(query)
            after=resolve(spec.get('after_query'))
            point=spec.get('point',[50,50])
            if not isinstance(point,list) or len(point)!=2 or not all(isinstance(v,(float,int)) and 0<=v<=100 for v in point):
                raise ValueError('定位点是图上的横纵百分比。')
            component=library(spec) if kind=='library' else COMPONENTS[kind]
            shots.append(dict(cue=i,kind=kind,component=component,label=label,items=items,
                              before=spec.get('before'),afterProps=spec.get('after'),
                              start_ms=start,end_ms=end,trigger_ms=a,impact_ms=impact,anchor_end_ms=b,
                              settle_ms=min(end-250, max(y,impact+300)),anchor=spec['anchor'],
                              second=spec.get('second',''),query=source,unit=spec.get('unit',''),
                              on=spec.get('on'),value=spec.get('value',''),bidirectional=bool(spec.get('bidirectional')),
                              point=point,after_query=after,reason=spec.get('reason',''),manual=i in custom))
    shots.sort(key=lambda s:s['trigger_ms'])
    if not continuous:
        return shots,warnings
    if shots and not presenter:
        shots[0]['start_ms']=0
        shots[-1]['end_ms']=duration
    for last,nxt in zip(shots,shots[1:]):
        if not presenter or nxt['start_ms']-last['end_ms']<280:
            split=min(nxt['trigger_ms'],max(nxt['start_ms'],last['settle_ms']+270))
            last['end_ms']=nxt['start_ms']=split
    for s in shots:
        if s['end_ms']-s['start_ms']<760 or s['end_ms']-s['settle_ms']<200:
            raise ValueError(f"第 {s['cue']} 句动作过密，合并同一过程，或保留主讲。")
    return shots,warnings
