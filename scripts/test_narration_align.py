import json
import os
from pathlib import Path
import re
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import wave
from zipfile import ZipFile

import narration_align as na


def word(text, a, b, **more):
    return dict(text=text, start_ms=a, end_ms=b, **more)


def tokens(text, start=250):
    """Fixture with independent short ASR tokens, including numbers and English."""
    values = re.findall(r"[-+]?\d+(?:\.\d+)?|[a-zA-Z]+|[\u3400-\u9fff]", text)
    return [word(v, start+i*140, start+i*140+120) for i, v in enumerate(values)]


class NarrationAlignment(unittest.TestCase):
    """The test waveform exercises audio bounds and silence checks, not ASR quality."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.script = self.base / "原稿.txt"
        self.video = self.base / "参考.wav"
        self.audio(0, 8)

    def audio(self, quiet, sound):
        with wave.open(str(self.video), "wb") as file:
            file.setparams((1, 2, 16000, 0, "NONE", "PCM"))
            file.writeframes(bytes(quiet * 32000))
            file.writeframes((b"\x10\x20\xf0\xdf" * 8000) * sound)

    def render(self, text, rows):
        self.script.write_text(text, encoding="utf-8-sig")
        return na.align(self.video, self.script, words=rows)

    def test_script_formats(self):
        self.script.write_text("第 2 章\n不要停。", encoding="utf-16")
        self.assertEqual(na.read_script(self.script), "第 2 章\n不要停。")
        md = self.base / "稿.md"
        md.write_text("# 读数\n- **不要**改成 -3.5%。", encoding="utf-8")
        self.assertEqual(na.read_script(md), "读数\n不要改成 -3.5%。")
        docx = self.base / "稿.docx"
        with ZipFile(docx, "w") as doc:
            doc.writestr("word/document.xml", '<w:document xmlns:w="urn:test"><w:body>'
                         '<w:p><w:r><w:t>先调</w:t></w:r><w:r><w:t>到 3 档。</w:t></w:r></w:p>'
                         '<w:p><w:r><w:t>不要熄火。</w:t></w:r></w:p></w:body></w:document>')
        self.assertEqual(na.read_script(docx), "先调到 3 档。\n不要熄火。")
        for file in (self.base/"缺少.docx", self.base/"错.pdf"):
            with self.assertRaises(ValueError):
                na.read_script(file)
        with self.assertRaisesRegex(ValueError, "口播文字"):
            self.render("……", [])

    def test_word_json_uses_real_clocks_and_preserves_pauses(self):
        path = self.base/"words.json"
        rows = [dict(word="开启", start=.270, end=.500, probability=.9),
                dict(word="长曝光", start=.520, end=1.810, probability=.91),
                word("观察", 3520, 4670), word("星轨", 4720, 5360)]
        path.write_text(json.dumps({"segments": [{"words": rows}]}), encoding="utf-8")
        line = "开启长曝光，观察星轨。"
        d = self.render(line, path)
        self.assertFalse(d["problems"])
        self.assertEqual(d["method"], "word-json")
        self.assertEqual("".join(c["text"] for c in d["cues"]), line)
        self.assertEqual([(c["id"], c["start_ms"], c["end_ms"]) for c in d["cues"]],
                         [(1, 270, 1810), (2, 3520, 5360)])
        self.assertEqual(d["cues"][0]["words"][1]["text"], "长曝光")
        self.assertEqual(d["cues"][0]["confidence"], .905)

    def test_short_ending_stays_with_its_sentence(self):
        d = self.render("加入冰块，轻轻摇匀，不要洒出。\n再换一个容器。",
                        [word("加入", 0, 450), word("冰块", 500, 1100), word("轻轻", 1200, 1680),
                         word("摇匀", 1700, 2380), word("不要洒出", 2490, 3330),
                         word("再换", 3710, 4100), word("一个", 4150, 4580), word("容器", 4650, 5300)])
        self.assertEqual([c["text"] for c in d["cues"]], ["加入冰块，轻轻摇匀，不要洒出。", "再换一个容器。"])

    def test_numbers_and_abbreviations(self):
        line = "将 USB 输出从十五伏调到 20 伏，误差不超过 3.5%。"
        heard = ["将", "U", "SB", "输出从", "15", "伏调到", "二十", "伏", "误差不超过", "百分之三点五"]
        d = self.render(line, [word(t, 300*i, 300*i+280) for i, t in enumerate(heard)])
        self.assertFalse(d["problems"])
        self.assertEqual(d["coverage"], 1)
        self.assertEqual(d["text"], line)
        self.assertEqual(d["cues"][0]["words"][1]["text"], "USB")
        self.assertEqual(d["cues"][0]["words"][1]["end_ms"], 880)

    def test_number_or_negation_mismatch_blocks_even_when_nearly_identical(self):
        for a, b in (("不要修改本月的库存记录", "要修改本月的库存记录"),
                     ("请选中右侧的绿色窗口", "请勿选中右侧的绿色窗口"),
                     ("等待整整十五秒然后关火", "等待整整五十秒然后关火"),
                     ("温度设为 -3.5 度", "温度设为 3.5 度"),
                     ("Do not print the entire document", "Do print the entire document")):
            with self.subTest(text=a):
                d = self.render(a, tokens(b))
                self.assertTrue(any("否定词" in p for p in d["problems"]))
                self.assertEqual(d["text"], a)
                self.assertTrue(d["differences"])

    def test_minor_asr_errors_preserve_script(self):
        text = "清理机身上的灰尘。"
        d = self.render(text, tokens("清理机身上的灰层"))
        self.assertFalse(d["problems"])
        self.assertEqual(d["cues"][0]["text"], text)
        self.assertEqual(d["differences"][0]["heard"], "层")
        self.assertLess(d["cues"][0]["confidence"], 1)

    def test_opposite_action_blocks_even_when_only_the_object_has_a_timestamp(self):
        text = "现在请打开自动备份功能"
        heard = ["现在", "请", "关闭", "自动", "备份", "功能"]
        d = self.render(text, [word(t, 1000 + i*250, 1230 + i*250) for i, t in enumerate(heard)])
        self.assertGreater(d["coverage"], .8)
        self.assertTrue(any("动作方向" in p for p in d["problems"]))
        change, = d["differences"]
        self.assertEqual(change["direction_conflict"], {"script": "打开", "heard": "关闭"})
        self.assertEqual((change["start_ms"], change["end_ms"]), (1500, 1730))
        self.assertEqual(d["text"], text)

    def test_opposite_actions_including_shared_characters_and_prefixes(self):
        for before, after in (("开启", "关闭"), ("启用", "禁用"), ("增加", "减少"),
                              ("调高", "调低"), ("上调", "下调"), ("增", "减"), ("开", "关"),
                              ("保留", "删除"), ("选中", "取消选中"), ("导入", "导出"),
                              ("允许", "禁止"), ("向左", "向右")):
            for a, b in ((before, after), (after, before)):
                with self.subTest(a=a, b=b):
                    text = f"请先找到设置面板，再选择{a}项目这一项。"
                    d = self.render(text, tokens(text.replace(a, b)))
                    self.assertGreater(d["coverage"], .75)
                    self.assertTrue(any("动作方向" in p for p in d["problems"]))
        for a, b in (("on", "off"), ("raise", "lower"), ("keep", "delete")):
            with self.subTest(a=a, b=b):
                text = f"Find the switch and select the {a} option"
                d = self.render(text, tokens(text.replace(f" {a} ", f" {b} ")))
                self.assertTrue(any("动作方向" in p for p in d["problems"]))

    def test_nearby_opposites_and_minor_errors_do_not_conflict(self):
        d = self.render("先打开界面再关闭提示，调高亮度后降低音量。",
                        tokens("先开启界面再关闭提示，调高亮度后降低音量。"))
        self.assertFalse(d["problems"])
        self.assertFalse(any("direction_conflict" in diff for diff in d["differences"]))
        d = self.render("安装滤杯，然后加水。", tokens("安装绿杯，然后加水。"))
        self.assertFalse(d["problems"])

    def test_mismatch_no_words_and_low_confidence(self):
        d = self.render("冷藏牛奶", [word("观看星空", 400, 600)])
        self.assertTrue(d["problems"])
        self.assertEqual(d["cues"], [])
        self.assertTrue(self.render("冷藏牛奶", [])["problems"])
        d = self.render("冷藏牛奶", {"words": [word("冷藏牛奶", 300, 900, confidence=.04)]})
        self.assertTrue(any("置信" in p for p in d["problems"]))

    def test_missing_middle_blocks_on_an_otherwise_long_match(self):
        left = "轻轻扣紧镜头盖，检查相机电池，确认存储卡。"
        right = "到达目的地后找好角度，展开三脚架，等待日出。"
        d = self.render(left + "这是一句漏读的口播内容。" + right,
                        tokens(left, 300) + tokens(right, 4500))
        self.assertGreater(d["coverage"], .72)
        self.assertTrue(any("连续一段" in p for p in d["problems"]))

    def test_silence_and_bounds_block(self):
        self.audio(4, 0)
        d = self.render("准备就绪", [word("准备", 100, 670), word("就绪", 770, 1700)])
        self.assertFalse(d["cues"])
        self.assertIn("静音", d["problems"][0])
        with patch.object(na, "_local_model", side_effect=AssertionError):
            self.assertTrue(na.align(self.video, self.script)["problems"])
        self.audio(3, 2)
        d = self.render("准备就绪", [word("准备", 100, 670), word("就绪", 770, 1700)])
        self.assertTrue(any("静音" in p for p in d["problems"]))
        d = self.render("准备就绪", [word("准备就绪", 4500, 5150)])
        self.assertTrue(any("超过" in p for p in d["problems"]))

    def test_bad_word_json_is_rejected(self):
        for data in ({"segments": [{"text": "开机"}]}, [{"text": "开机"}], [word("开", -10, 400)],
                     [word("开", 20, 20)], [word("开", True, 520)], [word("开", 1, float("inf"))],
                     [word("开", 0, 900), word("机", 810, 1210)]):
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.render("开机", data)

    def test_sentences_mislabelled_as_words_are_rejected(self):
        path = self.base / "误用句级时间.json"
        for data in ([word("点击发送", 110, 2050)], {"words": [word("先选取要分享的文档", 100, 950)]},
                     {"segments": [{"words": [word("Click the confirm button.", 0, 870)]}]},
                     {"granularity": "sentence", "words": [word("开灯", 150, 850)]},
                     [word("打开，继续", 50, 680)], [word("切换", 120, 820, words=[])]):
            with self.subTest(data=data), self.assertRaisesRegex(ValueError, "逐词时间"):
                path.write_text(json.dumps(data), encoding="utf-8")
                self.render("点击发送", path)

    def test_srt_uses_phrase_timestamps_no_fabricated_words(self):
        path = self.base / "口播.srt"
        rows = "1\n00:00:00,520 --> 00:00:02,100\n先放下支架。\n\n2\n00:00:03,800 --> 00:00:05,200\n接好电源。"
        path.write_text(rows, encoding="utf-8")
        d = na.align(self.video, path)
        self.assertEqual(d["method"], "srt")
        self.assertEqual(d["text"], "先放下支架。\n接好电源。")
        self.assertEqual(d["cues"][1]["words"], [word("接好电源。", 3800, 5200)])
        path.write_text(rows.replace("03,800", "01,800"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "重叠"):
            na.align(self.video, path)

    def test_local_only_missing_model_and_selection(self):
        with patch.dict(os.environ, {"HF_HUB_CACHE": str(self.base), "UI_MOTION_WHISPER_MODEL": "",
                                     "FASTER_WHISPER_MODEL": ""}):
            with self.assertRaisesRegex(ValueError, "本机"):
                na._local_model(None)
            for name in ("base", "small"):
                folder = self.base/f"models--Systran--faster-whisper-{name}"/"snapshots"/"1"
                folder.mkdir(parents=True)
                for f in ("model.bin", "config.json", "tokenizer.json"):
                    (folder / f).touch()
            self.assertEqual(na._local_model(None), folder.resolve())
            self.assertEqual(na._local_model(folder), folder.resolve())
            with self.assertRaisesRegex(ValueError, "本机"):
                na._local_model("large")

    def test_exact_two_minute_block_keeps_speech_after_quiet_boundary(self):
        # Stub the engine to check absolute timestamps and offline flags without a model.
        tone = b"\x10\x20" * 1600
        block = tone * 1190 + bytes(3200 * 4) + tone * 6
        engine = MagicMock()
        word = SimpleNamespace(word="说话", start=.1, end=.4, probability=.9)
        engine.return_value.transcribe.return_value = ([SimpleNamespace(words=[word])], None)
        modules = {"faster_whisper": SimpleNamespace(WhisperModel=engine), "numpy": MagicMock()}
        with (patch.dict("sys.modules", modules), patch.object(na, "_local_model", return_value=self.base),
              patch.object(na, "_pcm", return_value=(x for x in [block]))):
            rows, _, duration, _ = na._listen(self.video, None, "zh", True)
        self.assertEqual(duration, 120000)
        self.assertEqual([r["start_ms"] for r in rows], [100, 119400])
        self.assertTrue(engine.call_args.kwargs["local_files_only"])
        self.assertEqual(engine.call_args.kwargs["compute_type"], "int8")
        self.assertTrue(engine.return_value.transcribe.call_args.kwargs["word_timestamps"])

    def test_missing_ffmpeg_is_actionable(self):
        dummy = self.base/"test.mp4"
        dummy.touch()
        self.script.write_text("调好角度", encoding="utf-8")
        with patch.object(na.shutil, "which", return_value=None):
            with self.assertRaisesRegex(ValueError, "FFmpeg"):
                na.align(dummy, self.script, words=[])

    def test_long_scripts_preserve_order(self):
        keys = list("完整重复的口播片段") * 900
        keys[301:305] = list("灿烂星空")
        links = list(na._links(keys, keys))
        self.assertEqual(links, list(enumerate(range(len(keys)))))


if __name__ == "__main__":
    unittest.main()
