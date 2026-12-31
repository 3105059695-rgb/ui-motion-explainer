"""Offline contracts for the two-file workflow and the rendered region guard."""
import argparse
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import solo_edit as edit
import solo_story as story
import solo_render


def line(text,at=1500,i=1):
    words=[dict(text=c,start_ms=at+n*130,end_ms=at+(n+1)*130,script_start=n,script_end=n+1)
           for n,c in enumerate(text) if story.clean(c)]
    return dict(id=i,start_ms=at,end_ms=at+130*len(text),text=text,words=words,
                script_start=0,script_end=len(text))


def command(*options):
    p=argparse.ArgumentParser()
    edit.arguments(p)
    return p.parse_args(options)


class StoryTests(unittest.TestCase):
    def test_trigger_exact_word(self):
        c=line('回到左上角，点击保存')
        shots,w=story.storyboard([c],5000)
        self.assertFalse(w)
        self.assertEqual(shots[0]['component'],'button')
        self.assertEqual(shots[0]['trigger_ms'],1500+c['text'].index('点')*130)

    def test_refuse_uncertain_anchor_and_fake_word(self):
        c=line('打开备份功能')
        c['words']=c['words'][2:]
        with self.assertRaises(ValueError):
            story.match_words(c,'打开备份')
        c=line('先看左侧的数据，然后点击导出按钮')
        c['words']=[dict(text=c['text'],start_ms=1500,end_ms=3700)]
        with self.assertRaises(ValueError):
            story.match_words(c,'点击')
        self.assertRaises(ValueError,story.match_words,line('没有这句'),'开关')

    def test_negative_scope(self):
        for text in ('请勿点击授权按钮','不要输入姓名','这不是让你点击确定','如果你打开夜间模式','do not click save'):
            self.assertEqual(story.propose(text)['kind'],'keep')
        actions,warnings=story.storyboard([line('请勿'),line('点击清空',2200,2)],6000)
        self.assertFalse(actions)
        self.assertTrue(warnings)

    def test_beyond_one_topic(self):
        self.assertEqual(story.propose('先看海豚')['query'],'海豚')
        self.assertEqual(story.propose('把小麦磨成面粉')['items'],['小麦','面粉'])
        self.assertEqual(story.propose('关闭通知')['on'],False)
        self.assertEqual(story.propose('把任务交给助理')['kind'],'route')
        self.assertEqual(story.propose('turn on captions')['on'],True)
        self.assertEqual(story.propose('我很想家')['kind'],'keep')

    def test_unit_and_magnitude_are_not_truncated(self):
        self.assertEqual(story.propose('选第三页')['kind'],'keep')
        self.assertEqual(story.propose('我喜欢第二张')['kind'],'keep')
        for text,val,unit in [('三点五毫升','3.5','毫升'),('负十五克','-15','克'),
                              ('预算1,200元','1200','元'),('预算1.2万元','1.2','万元')]:
            shots,w=story.storyboard([line(text)],7000)
            self.assertEqual((shots[0]['items'][0],shots[0]['unit']),(val,unit))
        self.assertEqual(story.propose('接近三十公里左右')['kind'],'keep')
        with self.assertRaises(ValueError):
            story.storyboard([line('十五元')],5000,dict(shots=[dict(cue=1,kind='count',label='价格',
                    items=['五'],unit='元',anchor='五元')]))

    def test_refuse_fabricated_timing_and_topic(self):
        for q in ('令牌 https://example.org','客户电话1234567','内部合同','name@example.com'):
            self.assertRaises(ValueError,story.safe_query,q)
        with self.assertRaises(ValueError):
            story.storyboard([line('看到北极熊')],5000,dict(shots=[
                dict(cue=1,kind='photo',label='北极熊',anchor='北极熊',start_ms=0)]))

    def test_second_occurrence_and_denial(self):
        c=line('开灯再开灯')
        self.assertEqual(story.match_words(c,'开灯',2)[0],1890)
        self.assertRaises(ValueError,story.match_words,c,'开灯',3)
        self.assertRaises(ValueError,story.storyboard,[c],7000,dict(shots=[dict(cue=9,kind='keep')]))

    def test_choose_a_real_component_and_reject_defaults(self):
        c=line('这时切到周视图')
        a=dict(label='周期',items=['日','周'],active=0)
        spec=dict(cue=1,anchor='切到',label='周期',kind='library',component='segmented',before=a,after=dict(a,active=1))
        shots,_=story.storyboard([c],4000,dict(shots=[spec]))
        self.assertEqual(shots[0]['component'],'segmented')
        for change in (dict(component='made-up'),dict(after=a),dict(after={'active':1}),dict(after=dict(a,label='https://example.org'))):
            self.assertRaises(ValueError,story.library,dict(spec,**change))

    def test_incomplete_raw_project_is_not_a_finished_edit(self):
        self.assertFalse(story.storyboard([line('我们下次再聊')],6000)[0])
        self.assertFalse(solo_render.valid([.05,.05,.18,.05]))
        self.assertTrue(solo_render.valid([.15,.1,.7,.5]))

    def test_homophone_needs_an_observed_difference(self):
        c=line('看这里的梨')
        c['words'].pop(3)
        item=dict(script='的',heard='地',start_ms=1890,end_ms=2020)
        d=dict(cues=[c],text=c['text'],differences=[item])
        fixed=edit.reconciled(d,dict(heard=[item]))
        self.assertEqual(story.match_words(fixed[0],'的梨')[0],1890)
        self.assertRaises(ValueError,edit.reconciled,d,dict(heard=[dict(item,start_ms=500)]))
        self.assertEqual(len(c['words']),4)

    def test_observed_last_syllable_does_not_borrow_time_from_next_cue(self):
        c=line('请看门前的树')
        w=c['words'].pop()
        c['end_ms']=w['start_ms']
        info=dict(script='树',heard='数',start_ms=w['start_ms'],end_ms=w['end_ms'])
        d=dict(cues=[c],text=c['text'],differences=[info],audio_duration_ms=3000)
        fixed=edit.reconciled(d,dict(heard=[info]))
        self.assertEqual(fixed[0]['end_ms'],w['end_ms'])
        d['cues'].append(line('接下来',w['start_ms']+30,2))
        self.assertRaises(ValueError,edit.reconciled,d,dict(heard=[info]))

    def test_subtitle_keeps_whole_phrase_and_script(self):
        text='这段话主要解释的是物体和物体之间如何传递能量。'
        captions=edit.captions([line(text)])
        self.assertEqual(''.join(x['text'] for x in captions),text)
        self.assertTrue(any('之间' in x['text'] for x in captions))

    def test_local_difference_in_a_small_control(self):
        image=bytes(96*54*3)
        other=bytearray(image)
        for y in range(4,8):
            k=(96*y+5)*3
            other[k:k+54]=bytes([150])*54
        self.assertTrue(solo_render.matches_frames(image*4,image*4))
        self.assertTrue(solo_render.matches_frames(image*4,image*2+other+image))
        self.assertFalse(solo_render.matches_frames(image*4,other*4))
        self.assertFalse(solo_render.matches_frames(image*4,image))


class CommandTests(unittest.TestCase):
    def test_missing_runtime(self):
        with patch.object(edit.solo_runtime,'check',return_value={'ready':False,'missing':['browser']}) as check:
            self.assertFalse(edit.command(command('--check'))['ready'])
            check.assert_called_once_with(None,needs_asr=True)

    def test_new_source_cannot_inherit_old_words(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            for name in ('video','script','words','other'):
                (p/name).write_text(name)
            args=command('--video',str(p/'video'),'--script',str(p/'script'),'--words',str(p/'words'))
            old={'files':edit.sources(p,{},args)}
            args.video=p/'other'
            args.words=None
            self.assertRaises(ValueError,edit.sources,p,old,args)
            args.refresh=True
            self.assertNotIn('words',edit.sources(p,old,args))

    def test_two_files_alone_resume_and_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            for file in ('raw.mp4','n.txt'):
                (folder/file).write_text(file)
            args=command('--project',tmp,'--video',str(folder/'raw.mp4'),'--script',str(folder/'n.txt'),'--plan-only')
            report=dict(ready=True,model='fake')
            got=dict(method='fixture',text='打开通知',cues=[line('打开通知')],problems=[])
            with patch.object(edit.solo_runtime,'check',return_value=report),patch.object(edit.solo_runtime,'activate'),\
                 patch.object(edit.pair_render,'check',return_value=report),patch.object(edit.pair_render,'probe',return_value=dict(duration_ms=4000)),\
                 patch('narration_align.align',return_value=got) as align:
                self.assertEqual(edit.command(args)['status'],'planned')
                self.assertEqual(edit.command(command('--project',tmp,'--plan-only'))['components'],['switch'])
                self.assertEqual(align.call_count,1)
                got['problems'].append('原声未通过')
                args.refresh=True
                args.plan_only=False
                self.assertEqual(edit.command(args)['status'],'alignment-blocked')
                self.assertFalse(list(folder.glob('*/preview.mp4')))

    def test_untrusted_text_is_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            page=edit.review_page(base,base/'preview.mp4',[line('</script><script>alert(10)</script>')],[])
            self.assertNotIn('<script>alert(10)',Path(page).read_text(encoding='utf8'))

    def test_continuous_cover_keeps_the_next_sentence_seekable(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            cues=[line('这里有两件东西',0),line('先看第一件',3200,2)]
            shots=[dict(cue=2,component='fred-pins',label='第一件',anchor='先看',
                        start_ms=0,end_ms=5100,trigger_ms=3200)]
            page=edit.review_page(base,base/'preview.mp4',cues,shots)
            text=Path(page).read_text(encoding='utf8')
            items=json.loads(text.split('id="payload">',1)[1].split('</script>',1)[0])['items']
            self.assertEqual([v['start'] for v in items],[0,3200])
            self.assertIn('相邻插镜',items[0]['parts'])
