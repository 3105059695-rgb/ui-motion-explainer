import unittest

from pair_alignment import suggest, validate_cues


def cues(*lines, offset=0, length=900):
    rows = [{"id": i + 1, "start_ms": offset + i * 1000,
             "end_ms": offset + i * 1000 + length, "text": text}
            for i, text in enumerate(lines)]
    return validate_cues(rows, offset + len(lines) * 1000, "测试")


class CueValidation(unittest.TestCase):
    def test_touching_cues_and_skipped_ids(self):
        rows = cues("切到侧面", "对齐边缘", length=1000)
        rows[1]["id"] = 11
        self.assertIs(validate_cues(rows, 2000, "演示"), rows)

    def test_malformed_or_empty(self):
        for rows in (None, [], [None], [{}]):
            with self.subTest(rows=rows), self.assertRaisesRegex(ValueError, "演示"):
                validate_cues(rows, 1000, "演示")
        for duration in (None, 0, -10, True, float("inf"), float("nan"), "1000"):
            with self.subTest(duration=duration), self.assertRaisesRegex(ValueError, "口播"):
                validate_cues(cues("单行"), duration, "口播")

    def test_bad_ranges_and_types(self):
        for edits in ({"id": 0}, {"id": 1}, {"id": True}, {"start_ms": -100},
                      {"start_ms": 899}, {"start_ms": 1900}, {"end_ms": 800},
                      {"end_ms": 2001}, {"end_ms": 1500.5}, {"start_ms": "1000"},
                      {"text": "  \n"}, {"text": None}):
            rows = cues("取下镜头盖", "旋转对焦环")
            rows[1].update(edits)
            with self.subTest(edits=edits), self.assertRaisesRegex(ValueError, "口播 第 2"):
                validate_cues(rows, 2000, "口播")


class PairSuggestions(unittest.TestCase):
    def test_multiple_topics_different_clocks_and_order(self):
        voice = cues("旋转 对焦环。", "路过的行人", "Export the invoice!", "切换卫星图", offset=210)
        demo = cues("切换卫星图", "旋转对焦环", "EXPORT THE INVOICE", offset=640, length=720)
        pairs = suggest(voice, demo)
        self.assertEqual([(p["line"], p["demo_line"]) for p in pairs], [(1, 2), (3, 3), (4, 1)])
        self.assertTrue(all(p["status"] == "matched" for p in pairs))
        first = pairs[0]
        self.assertEqual(first["phrase"], "旋转 对焦环。")
        self.assertEqual((first["at_ms"], first["in_ms"], first["duration_ms"]), (210, 1640, 720))
        self.assertEqual(pairs[1]["phrase"], "Export the invoice!")

    def test_short_text_and_flash(self):
        voice = cues("调焦环", "对比历史账目", "导出PDF")
        demo = cues("调焦环", "对比历史账目", "导出PDF")
        voice[1]["end_ms"] = 1350
        pairs = suggest(voice, demo)
        self.assertEqual([p["status"] for p in pairs], ["review", "review", "matched"])
        self.assertEqual(pairs[1]["duration_ms"], 350)

    def test_no_signal(self):
        filler = cues("下一步", "请点击这里", "Click here", "OK", "20%", "……", "我们来看一下",
                      "点击这个按钮", "一百二十三", "Go to next step", "click here to continue")
        self.assertEqual(suggest(filler, filler), [])
        self.assertEqual(suggest(cues("请点击退款记录"), cues("请点击星空相册")), [])

    def test_negation_correction_condition_even_if_identical(self):
        for text in ("不是历史订单", "请勿删除样式", "别导出这份文件", "如果仍有库存",
                     "更正为原始照片", "要导出明细吗？", "Don't hide the layers",
                     "Turn it off instead", "If the indicator flashes"):
            with self.subTest(text=text):
                item, = suggest(cues(text), cues(text))
                self.assertEqual(item["status"], "review")
                self.assertIn("语境", item["reason"])

    def test_risk_can_cross_a_cue_boundary(self):
        target = "复用默认配置"
        for voice, demo in ((cues("千万不要", target), cues(target)),
                            (cues(target), cues(target, "更正一下"))):
            item, = suggest(voice, demo)
            self.assertEqual(item["status"], "review")

    def test_numeric_disagreements_and_decimals(self):
        for a, b in (("镜头焦距50毫米", "镜头焦距85毫米"), ("打开第2页", "打开第3页"),
                     ("实验参数10²", "实验参数102"), ("额定功率10mW", "额定功率10MW"),
                     ("月度增长1.5%", "月度增长15%"),
                     ("运费应该是五十元", "运费应该是十五元")):
            with self.subTest(a=a):
                item, = suggest(cues(a), cues(b))
                self.assertEqual(item["status"], "review")
                self.assertIn("数值", item["reason"])

    def test_near_matches_are_review_only(self):
        for a, b in (("整理门店订单", "不要整理门店订单"), ("Print the report", "Print weekly reports"),
                     ("展开绘图工具箱", "展开绘图工具箱并选中直线")):
            with self.subTest(a=a):
                item, = suggest(cues(a), cues(b))
                self.assertEqual(item["status"], "review")
                self.assertEqual(item["phrase"], a)

    def test_duplicate_on_either_timeline(self):
        text = "按距离排序"
        for voice, demo in ((cues(text), cues(text, text + "。")),
                            (cues(text, text), cues(text, text)), (cues(text, text), cues(text))):
            pairs = suggest(voice, demo)
            self.assertEqual(len(pairs), len(voice))
            self.assertTrue(all(p["status"] == "review" for p in pairs))

    def test_reuse_including_one_partial_candidate(self):
        pairs = suggest(cues("确认航班时间", "确认航班时间之后"), cues("确认航班时间"))
        self.assertEqual(len(pairs), 2)
        self.assertTrue(all("重复使用" in p["reason"] and p["status"] == "review" for p in pairs))

    def test_frequent_words_do_not_suppress_exact_lookups(self):
        rows = cues(*(f"回放录像片段{i}" for i in range(1024)))
        pairs = suggest(rows, rows)
        self.assertEqual(len(pairs), len(rows))
        self.assertTrue(all(p["status"] == "matched" for p in pairs))


if __name__ == "__main__":
    unittest.main()
