"""Cross-topic checks for source-bound controls, units, and split sentences."""
import unittest

import solo_story as story


def cue(text, index=1):
    start = 1100 + (index-1)*5200
    words = [dict(text=ch, start_ms=start+i*135, end_ms=start+i*135+130,
                  script_start=i, script_end=i+1)
             for i, ch in enumerate(text) if story.clean(ch)]
    return dict(id=index, text=text, start_ms=start, end_ms=start+len(text)*135,
                script_start=0, script_end=len(text), words=words)


def direct(text, **shot):
    return story.storyboard([cue(text)], 12000, dict(shots=[dict(cue=1, **shot)]))


class ControlSafety(unittest.TestCase):
    def test_denial_and_conditions_cross_subtitle_boundaries(self):
        for prefix, action in (("千万别。", "点击发送。"), ("请勿！", "开启同步功能。"),
                               ("如果只是演练，", "点击删除记录。"), ("假如对方同意。", "输入姓名。"),
                               ("Do not.", "Click send"), ("If testing,", "turn on backups")):
            with self.subTest(prefix=prefix):
                shots, warnings = story.storyboard([cue(prefix),cue(action,2)],14000)
                self.assertFalse(shots)
                self.assertTrue(warnings)

    def test_explanatory_input_and_following_photo_survive(self):
        intro = cue("为什么现在好用的AI工具，一上来都要你填API Key？")
        condition = cue("如果你刚接触AI，每次看到这几个字母就头大，千万别划走。",2)
        detail = cue("今天咱们就用点奶茶的逻辑，把API的原理和用法给你扒得明明白白。",3)
        shots, warnings = story.storyboard([intro,condition,detail],18600)
        self.assertEqual(warnings,[])
        self.assertEqual([s['kind'] for s in shots],['input','photo'])
        self.assertEqual((shots[0]['label'],shots[0]['value']),('API Key',''))
        self.assertEqual(shots[1]['query'],'奶茶')

    def test_one_sentence_needs_more_than_one_action(self):
        for text in ("开启自动备份，然后关闭自动备份。", "点击发送，点击发送。", "点击发送，撤销发送。",
                     "可以点击确认吗？", "点击应用还是取消？", "Should I click publish?", "要填地址吗？",
                     "turn on reminders then turn off reminders"):
            with self.subTest(text=text):
                shots, warnings = story.storyboard([cue(text)], 11000)
                self.assertFalse(shots)
                self.assertTrue(warnings)

    def test_two_explicit_beats_and_repeated_anchor(self):
        c=cue('点击保存。等图标变绿，再点击保存。')
        spec=dict(cue=1,kind='press',anchor='点击',label='保存')
        with self.assertRaisesRegex(ValueError,'occurrence'):
            story.storyboard([c],10000,dict(shots=[spec]))
        shots,warnings=story.storyboard([c],10000,dict(shots=[dict(spec,occurrence=i) for i in (1,2)]))
        self.assertFalse(warnings)
        self.assertEqual([s['trigger_ms'] for s in shots],
                         [c['start_ms'],c['start_ms']+c['text'].rindex('点击')*135])

    def test_label_and_switch_direction_belong_to_one_action(self):
        for text, spec in (
            ("请关闭自动备份。",dict(kind='toggle',anchor='关闭',label='自动备份',on=True)),
            ("turn off subtitles",dict(kind='toggle',anchor='subtitles',label='subtitles',on=True)),
            ("开启夜间模式。",dict(kind='toggle',anchor='开启',label='夜间模式',on=False)),
            ("点击保存。",dict(kind='press',anchor='点击',label='删除')),
            ("点击取消发送。",dict(kind='press',anchor='点击',label='发送')),
            ("点击保存，再点击删除。",dict(kind='press',anchor='点击',occurrence=1,label='删除')),
            ("开启声音，然后关闭通知。",dict(kind='toggle',anchor='开启',label='通知',on=True)),
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                direct(text,**spec)
        shots, warnings=direct("请关闭自动备份。",kind='toggle',anchor='关闭',label='自动备份',on=False)
        self.assertFalse(shots[0]['on'])
        self.assertFalse(warnings)
        shots, _ = direct("请把接收通知关掉。",kind='toggle',anchor='关掉',label='接收通知',on=False)
        self.assertFalse(shots[0]['on'])

    def test_measure_bound_to_its_own_number_and_occurrence(self):
        for text, anchor, value, unit in (
            ('5份黄豆共有20克。','5份','5','克'),
            ('每张图缩短15秒，共计5张。','15秒','15','张'),
            ('容量500毫升。','500毫升','500','升'),
            ('这件商品需要十五元。','五元','五','元'),
            ('运费20元，装入20克。','20','20','克'),
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                direct(text,kind='count',label='读数',anchor=anchor,items=[value],unit=unit)
        shots, warnings=direct('运费20元，装入20克。',kind='count',label='用量',
                               anchor='20',occurrence=2,items=['20'],unit='克')
        self.assertEqual((shots[0]['items'],shots[0]['unit']),(['20'],'克'))
        self.assertFalse(warnings)


if __name__ == '__main__':
    unittest.main()
