"""Cross-clock, revision, delivery and failure cases for the public pair command."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import episode_media
import paired_edit as pair
import pair_render as render


VOICE = [dict(id=1,start_ms=0,end_ms=1000,text='打开工作目录'),
         dict(id=2,start_ms=1000,end_ms=2000,text='找到全部附件')]
CUTS = [dict(line=r['id'], at_ms=r['start_ms'], in_ms=r['start_ms']+500,
             phrase=r['text'], duration_ms=1000, layout='focus',
             focus=[.1,.1,.45,.5], handoff='same', status='confirmed') for r in VOICE]


class Contract(unittest.TestCase):
    def test_one_continuous_motion(self):
        pair.validate(CUTS, VOICE, 2500, [])
        grouped = render.group(CUTS)
        self.assertEqual(1, len(grouped))
        self.assertEqual(2000, grouped[0]['duration_ms'])
        self.assertEqual(1000,CUTS[0]['duration_ms'])

    def test_reject_unsafe_edits(self):
        for change in [dict(line=3), dict(phrase='错误原话'), dict(at_ms=998), dict(in_ms=1400),
                       dict(in_ms=1600), dict(in_ms=False), dict(duration_ms=1), dict(handoff='other'),
                       dict(focus=[0,0,1.1,.85]),dict(focus=[.3,.3,.5,.5]),dict(layout='split'),
                       dict(status='matched'),dict(status='approved')]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                pair.validate([CUTS[0],dict(CUTS[1],**change)],VOICE,2500,[])

    def test_import_uses_absolute_source_time_and_distrusts_verified(self):
        files = {k:dict(sha256=k) for k in ('source','demo','srt')}
        plan = dict(inputs=dict(source=files['source'],demo=files['demo'],subtitles=files['srt']),
                    start=1.,estimated=False,subtitles=[[0,1,'找到全部附件']],
                    match=dict(line=1,text='找到全部附件',start=.1,end=.8,
                               source_start=2.,source_end=2.7,verified=True))
        cut = pair.onyx_cut(plan,files,VOICE)
        self.assertEqual((2,1100,2000,700,'review'),tuple(cut[k] for k in
                          ('line','at_ms','in_ms','duration_ms','status')))
        for path, value in [(('estimated',),True),(('start',),0),(('match','source_end'),3),
                            (('inputs','demo','sha256'),'other')]:
            damaged = deepcopy(plan)
            part = damaged
            for k in path[:-1]:
                part = part[k]
            part[path[-1]] = value
            with self.assertRaises(ValueError):
                pair.onyx_cut(damaged, files, VOICE)

    def test_no_automatic_frame_for_diffuse_change(self):
        frame = 160*90
        self.assertIsNone(render.activity_box(bytes(frame)+bytes([255])*frame))
        pixels = bytearray(frame*2)
        for y in range(10,20):
            for x in range(82,112):
                pixels[frame+y*160+x] = 255
        x,y,w,h = render.activity_box(pixels)
        self.assertTrue(x<=82/160<=112/160<=x+w and y<=10/90<=20/90<=y+h)

    def test_missing_tool(self):
        with patch.object(shutil,'which',return_value=None):
            report = render.check()
            self.assertFalse(report['ready'])
            self.assertIn('ffprobe',report['missing'])

    def test_portrait_in_existing_direct_workflow(self):
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td)
            (folder/'video').touch()
            stream=dict(codec_type='video',width=1920,height=1080,side_data_list=[dict(rotation=-90)])
            with patch('episode_media.edits.probe',return_value={'streams':[stream]}):
                self.assertEqual(episode_media.trial_size(folder,dict(source_media='video')),[540,960])
            self.assertEqual(episode_media.trial_size(folder,dict(units=[dict(trial=dict(size=[720,1280]))])),[720,1280])


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root/'双片 工程'
        self.srt = self.root/'talk.srt'
        self.srt.write_text('1\n00:00:00,500 --> 00:00:01,500\n打开工作目录\n',encoding='utf-8')
        self.demo, self.talk = self.root/'demo.mp4', self.root/'source.mp4'
        self.demo.write_bytes(b'screen')
        self.talk.write_bytes(b'speaker')
        self.parser=argparse.ArgumentParser()
        pair.arguments(self.parser)

    def invoke(self,*args):
        return pair.command(self.parser.parse_args(['--project',str(self.folder),*map(str,args)]))

    def test_no_srt_manual_review_stale_revision_and_no_revived_cuts(self):
        meta=dict(width=640,height=360,duration_ms=2100)
        with patch.object(render,'probe',return_value=meta),patch.object(render,'check',return_value=dict(ready=True)),\
             patch.object(render,'inspect_motion',return_value=None):
            self.assertEqual('needs-timing',self.invoke('--source',self.talk,'--demo',self.demo)['status'])
            self.assertEqual('needs-cuts',self.invoke('--srt',self.srt)['status'])
            result = self.invoke('--demo-srt',self.srt)
            self.assertEqual('ready',result['status'])
            bad = self.root/'import.json'
            bad.write_text(json.dumps(dict(revision=result['revision'],cuts=[])),encoding='utf-8')
            self.assertEqual('needs-cuts',self.invoke('--cuts',bad)['status'])
            self.assertEqual(0,self.invoke()['cuts'])
            with self.assertRaisesRegex(ValueError,'过期'):
                self.invoke('--cuts',bad)
            self.demo.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'素材已变化'):
                self.invoke()

    def test_escape_user_text(self):
        self.folder.mkdir()
        files = dict(source=dict(path='../source.mp4'),demo=dict(path='../demo.mp4'))
        pair.write_page(self.folder,dict(files=files,cuts=[],duration_ms=2000,demo_duration_ms=2000,
                        voice=[dict(text='</script><script>bad()</script>')],demo_cues=[],revision='r'))
        self.assertNotIn('<script>bad()', (self.folder/pair.PAGE).read_text(encoding='utf-8'))

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'Local FFmpeg integration')
    def test_real_export_preserves_voice_inserts_demo_and_rejects_frozen_frame(self):
        if not render.check()['ready']:
            self.skipTest('Missing encoders or filters')
        def ff(*args):
            return subprocess.check_output(['ffmpeg','-v','error','-nostdin','-y',*map(str,args)])
        ff('-f','lavfi','-i','color=red:size=180x320:rate=25:d=2',
           '-f','lavfi','-i','sine=frequency=360:duration=2','-c:v','libx264','-c:a','aac',self.talk)
        ff('-f','lavfi','-i','testsrc2=size=320x180:rate=25:d=2','-c:v','libx264',self.demo)
        output = self.root/'试剪.mp4'
        result = self.invoke('--source',self.talk,'--demo',self.demo,'--srt',self.srt,'--demo-srt',self.srt,
                             '--captions','--out',output)
        self.assertEqual('rendered',result['status'])
        self.assertFalse(result['output']['full_speed_review'])
        self.assertEqual(pair.summary(self.folder,pair.read_state(self.folder),'1.1')['active'][0]['demo_at_ms'],1100)
        def pixels(t):
            return ff('-ss',t,'-i',output,'-an','-frames:v',1,'-vf','scale=18:32','-pix_fmt','rgb24','-f','rawvideo','-')
        self.assertGreater(sum(abs(a-b)>15 for a,b in zip(pixels(.2),pixels(1.0))),200)
        self.assertEqual(*[ff('-i',p,'-vn','-c:a','copy','-f','adts','-') for p in (self.talk,output)])
        with self.assertRaises(ValueError):
            self.invoke('--out',output)
        self.assertIn('纯色',render.inspect_motion(self.talk,render.probe(self.talk),dict(layout='full',in_ms=0,duration_ms=1000)))


if __name__ == '__main__':
    unittest.main()
