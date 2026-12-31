import json
from pathlib import Path
import unittest
from unittest.mock import patch
import fred_plan as director
import solo_story
import ui


def cue(text,i):
    start=i*2200
    return dict(id=i,text=text,start_ms=start,end_ms=start+len(text)*127,
        script_start=0,script_end=len(text),words=[
          dict(text=ch,start_ms=start+127*n,end_ms=start+127*(n+1),script_start=n,script_end=n+1)
          for n,ch in enumerate(text) if solo_story.clean(ch)])


def compare(decision):
    return [cue(text,i) for i,text in enumerate(('选一个场地。','先看雪山。','再看海岸。',decision,'点击确定。'),1)]


class TestDirector(unittest.TestCase):
    def test_guide_is_the_same_in_all_entrypoints(self):
        report=ui.dispatch(ui.parser().parse_args([]))
        self.assertTrue(Path(report['first']).is_file())
        self.assertTrue(Path(report['film']).is_file())
        self.assertEqual([x['id'] for x in report['chapters']],['compare','booking','bill','paper','quote','desk','cutline'])
        for section in director.guide().values():
            self.assertEqual(len(section['beats']),len(section['action_seconds']))
            self.assertTrue(all(a<b for a,b in zip(section['action_seconds'],section['action_seconds'][1:])))
            self.assertTrue(0<=min(section['action_seconds'])<=max(section['action_seconds'])<section['end']-section['start'])

    def test_two_subjects_one_shot_in_a_different_domain(self):
        shots,warnings=director.plan(compare('我选第二个。'),14000,{},False)
        self.assertEqual([],warnings)
        self.assertEqual(1,len(shots))
        s=shots[0]
        self.assertFalse(s['manual'])
        self.assertEqual([v['query'] for v in s['objects']],['雪山','海岸'])
        self.assertEqual([x['action'] for x in s['beats']],['spread','focus','focus','choose','press'])
        self.assertEqual((s['beats'][3]['index'],s['beats'][3]['anchor']),(1,'第二个'))
        self.assertEqual(s['beats'][3]['at'],4*2200+2*127)
        self.assertEqual(s['end_ms'],14000)

    def test_no_silent_assumption_when_choice_changes(self):
        for d in ['我选第二个吗？','我选第二个，改成第一个。','我选第三个。']:
            with self.subTest(d=d),self.assertRaises(ValueError):
                director.plan(compare(d),14000,{},False)
        self.assertFalse(director.auto_chain(compare('不要选第二个。'),{}))

    def test_conflicting_intents_and_out_of_range(self):
        cues=compare('我选第二个。')
        for change in [dict(index=0),dict(index=2),dict(index=-1),dict(cue=9)]:
            decision=director.auto_chain(cues,{})
            decision[0]['beats'][3].update(change)
            with self.assertRaises(ValueError):
                director.plan(cues,14000,{'sequences':decision},False)
        decision=director.auto_chain(cues,{})
        decision[0]['beats'][-1].update(action='choose',index=0)
        with self.assertRaises(ValueError):
            director.plan(cues,14000,{'sequences':decision},False)

    def test_dont_stretch_one_control_over_another_story(self):
        cues=[cue('点击保存。',1),cue('路边是湖泊。',2),cue('继续向前走。',3)]
        _,problems=director.plan(cues,9000,{},False)
        self.assertTrue(problems)

    def test_clock_uses_button_press_not_demo_caption(self):
        s=dict(start_ms=450,end_ms=5300,family='quote',beats=[
          dict(at=950,source=.66),dict(at=4050,source=director.guide()['quote']['action_seconds'][-1])])
        self.assertEqual(director.local_seconds(s,950),.66)
        self.assertEqual(director.local_seconds(s,4050),8.78)
        samples=[director.local_seconds(s,i) for i in range(450,5300,30)]
        self.assertEqual(samples,sorted(samples))

    def test_dates_and_topics(self):
        for hour,subject,day in [(14,'讨论销售','周三'),(19,'讨论销售','周四'),(14,'讨论天气','周四'),(14,'讨论销售','2026-12-31')]:
            with self.assertRaises(ValueError):
                director.check_calendar(dict(hour=hour,subject=subject,date=day),'周四下午两点讨论销售')
        data=dict(hour=14,subject='讨论销售',date='周四')
        director.check_calendar(data,'周四下午两点讨论销售')
        director.check_calendar(data,'星期四 14:00 讨论销售')
        for t in ['下午两点半','下午两点三十','下午两点持续半小时','14:15','15:00']:
            with self.subTest(t=t),self.assertRaises(ValueError):
                director.check_calendar(data,'周四'+t+'讨论销售')
        director.check_calendar(dict(data,date='2026-12-31'),'2026年12月31日周四下午两点讨论销售')

    def test_schedule_across_subjects_no_guessed_time_or_search(self):
        for subject in ['修剪花园','交付图纸','讨论销售']:
            lines=['打开日历。',f'星期一上午九点，{subject}。','拖入这个位置。','检查，按下添加。']
            cues=[cue(line,i) for i,line in enumerate(lines,1)]
            shots,warnings=director.plan(cues,12000,{},False)
            self.assertFalse(warnings)
            self.assertEqual(len(shots),1)
            self.assertEqual(shots[0]['component'],'fred/quote')
            self.assertEqual(shots[0]['data']['date'],'周一')
            self.assertEqual(shots[0]['data']['subject'],subject)
            self.assertFalse(shots[0]['query'])
            cues[-1]=cue('不要按下添加。',4)
            self.assertFalse(director.auto_chain(cues,{}))

    def test_optional_check_uses_a_real_word_not_an_estimated_boundary(self):
        lines=['周五晚上七点，线上讲座。','放进日历。','检查时间，点击添加。']
        cues=[cue(line,i) for i,line in enumerate(lines,1)]
        cues[-1]['words'].pop(0)
        shots,_=director.plan(cues,10500,{},False)
        check=shots[0]['beats'][-2]
        self.assertEqual((check['anchor'],check['at']),('时间',3*2200+2*127))
        cues[-1]['words'].pop(-1)
        with self.assertRaises(ValueError):
            director.plan(cues,10500,{},False)

    def test_text_route_does_not_render(self):
        with patch('solo_edit.command',side_effect=AssertionError):
            result=ui.dispatch(ui.parser().parse_args(['options','--text','只分析：本月费用一共多少？']))
            self.assertIn('bill',[r['id']for r in result['direction'][0]['references']])
        self.assertEqual(ui.parser().parse_args(['resume','--project','.','--at','00:08.50']).at,'00:08.50')


if __name__=='__main__':
    unittest.main()
