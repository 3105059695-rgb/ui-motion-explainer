"""Bind what the audience should see to the actual words, material and trial clock."""
import math


def text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('请填写' + label)
    return value.strip()


def direction(value, quote):
    if not isinstance(value, dict) or value.get('source') not in ('material', 'graphic'):
        raise ValueError('解释镜头需填写 visual。实际素材用 material，自绘关系或数据图用 graphic；留原画面口播可用 job: keep。')
    result = {
        'source': value['source'],
        'subject': text(value.get('subject'), '画面中可辨认的具体主体'),
        'detail': text(value.get('detail'), '观众从主体的哪个细节能看出这句的意思'),
        'cues': [],
    }
    cues = value.get('cues', [])
    if not isinstance(cues, list):
        raise ValueError('visual.cues 应为按口播顺序排列的变化列表。')
    offset = 0
    for cue in cues:
        if not isinstance(cue, dict):
            raise ValueError('每个变化需填写原声短语 phrase 与可见动作 action。')
        phrase = text(cue.get('phrase'), '本段原话中的触发短语')
        start = quote.find(phrase, offset)
        if start < 0:
            raise ValueError('触发短语须按顺序出现在本段原话中：' + phrase)
        offset = start + len(phrase)
        result['cues'].append({'phrase': phrase, 'action': text(cue.get('action'), '该词落下时的可见变化')})
    if value.get('handoff'):
        result['handoff'] = text(value['handoff'], '与下一镜共用的对象或剪点')
    return result


def search_terms(visual):
    if not visual:
        return []
    return [visual['subject'], visual['detail'], *(cue['action'] for cue in visual['cues'])]


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def trial_points(visual, supplied, duration, native):
    """Use actual seconds within the shot; an external clip has its own motion clock."""
    planned = visual['cues'] if visual else []
    if not planned and not supplied:
        return []
    if not isinstance(supplied, list) or len(supplied) != len(planned):
        raise ValueError('在试剪表 cues 里把分镜的每次变化对到本句内的实际原声秒数。')
    points = []
    previous = -1
    for cue, row in zip(planned, supplied):
        if not isinstance(row, dict) or row.get('phrase') != cue['phrase']:
            raise ValueError('试剪触发短语与本镜分镜不同，请用当前的试剪表。')
        at = row.get('at')
        if not finite(at) or not 0 <= at < duration or at <= previous:
            raise ValueError('触发点 at 使用本镜内递增的秒数，须位于可播放区间。')
        point = {**cue, 'at': at}
        if native:
            progress = row.get('progress')
            if (not finite(progress) or not 0 <= progress <= 1 or
                    (points and progress < points[-1]['progress']) or (at == 0 and progress != 0)):
                raise ValueError('内置动作的 progress 取 0 到 1，按动作顺序推进；相同进度可停留。')
            point['progress'] = progress
        points.append(point)
        previous = at
    return points


def motion_clock(points, duration):
    if not isinstance(points, list):
        raise ValueError('beats 需要一组动作进度与本镜秒数。')
    clock = [[0, 0]]
    for pair in points:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2 or not all(finite(x) for x in pair):
            raise ValueError('每个动作落点都需要数值进度与秒数。')
        progress, at = pair
        if len(clock) == 1 and [progress, at] == [0, 0]:
            continue
        if not clock[-1][0] <= progress <= 1 or not clock[-1][1] < at < duration:
            raise ValueError('动作进度在 0 到 1 之间，原声秒数须在本镜内递增。')
        clock.append([progress, at])
    return {'duration': duration, 'anchors': [*clock, [1, duration]]}


def check_picture(visual, actual_material, still):
    if not visual:
        return
    if visual['source'] == 'material' and not actual_material:
        raise ValueError('这镜要展示本期材料，请在所选实现的真实素材槽绑定原图、录屏或已取得的材料。')
    if visual['cues'] and still:
        raise ValueError('这镜设计了可见变化，单张循环图无法表现。请接入连续画面或调用已绑定素材的动作。')


def review_prompt(visual, points):
    if not visual:
        return ''
    parts = ['看' + visual['subject'], '核对' + visual['detail']]
    parts.extend(f"本镜 {point['at']:g} 秒听到「{point['phrase']}」时，观察{point['action']}" for point in points)
    if visual.get('handoff'):
        parts.append('连看下一镜：' + visual['handoff'])
    return '。'.join(parts)
