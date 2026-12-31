"""Conservative subtitle suggestions. The two media clocks stay independent."""

from collections import Counter, defaultdict
import math
import re
import unicodedata


def validate_cues(rows, duration_ms, label):
    """Validate caption_edit.parse_srt rows without sorting or retiming them."""
    if (type(duration_ms) not in (int, float) or duration_ms <= 0
            or (type(duration_ms) is float and not math.isfinite(duration_ms))):
        raise ValueError(f"{label} 媒体时长无效")
    if not isinstance(rows, (list, tuple)) or not rows:
        raise ValueError(f"{label} 字幕为空")
    last_id = last_end = 0
    for index, row in enumerate(rows, 1):
        where = f"{label} 第 {index} 条字幕"
        if not isinstance(row, dict) or any(type(row.get(k)) is not int for k in ("id", "start_ms", "end_ms")):
            raise ValueError(f"{where} 缺少有效的整数编号或毫秒时间")
        if row["id"] <= last_id:
            raise ValueError(f"{where} 编号须为严格递增的正整数")
        start, end = row["start_ms"], row["end_ms"]
        if start < 0 or end <= start or end > duration_ms:
            raise ValueError(f"{where} 起止时间无效或超出媒体时长")
        if start < last_end:
            raise ValueError(f"{where} 时间倒序或与上一条重叠")
        if not isinstance(row.get("text"), str) or not row["text"].strip():
            raise ValueError(f"{where} 缺少文字")
        last_id, last_end = row["id"], end
    return rows


_HAN = r"[\u3400-\u9fff]"
_MAX_POSTINGS = 48
_SPACE = re.compile(rf"(?<={_HAN})\s+(?={_HAN})")
_RISK = re.compile(
    r"[?？]|不|没|未|勿|禁止|切忌|避免|(?<!识)(?<!分)(?<!区)别|"
    r"说错|更正|改口|改成|改为|应该是|其实是|重新说|撤回|"
    r"如果|假如|假设|只有|只要|除非|要是|一旦|否则|的话|能否|是否|吗|若|"
    r"\b(?:no|not|never|cannot|avoid|without|unless|if|whether|would|could|"
    r"instead|rather|correction|wrong|i mean|i meant|only when)\b|n['’]t\b"
)
_TRAILING = re.compile(r"(?:不要|先别|别|没有|不|勿|禁止|如果|假如|只有|除非|若|\b(?:do not|not|never|if|unless)|n['’]t)[,， ]*$")
_CORRECTION = re.compile(r"^(?:说错|更正|改口|不对|错了|应该是|其实是|sorry\b|i meant?\b|correction\b)")
_FILLER = re.compile(
    r"下一步|接下来|然后|请看|看一下|看看|这里|那里|这个|那个|一下|我们|大家|现在|继续|"
    r"点击|点开|选择|打开|确定|完成|好的|谢谢|这样|可以了|往下看|按钮|操作|如果|不要|先去|请|再|"
    r"\b(?:please|click|here|next|step|ok|okay|then|now|the|a|and|this|that|it|done|thanks|"
    r"you|we|go|to|one|button|select|continue|open)\b"
)
_NUMBER = re.compile(r"[-+]?\d+(?:[.,]\d+)*%?|[零〇一二两三四五六七八九十百千万亿]+")
_QUANTITY = re.compile(rf"(?:{_NUMBER.pattern})(?:\s*[a-zA-ZμΩµ]+)?")


def _key(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    return _SPACE.sub("", " ".join(text.split())).rstrip(".。! ")


def _risk(keys, rows, i):
    if _RISK.search(keys[i]):
        return True
    # Caption boundaries can split a negation or a correction from its object.
    if i and rows[i]["start_ms"] - rows[i - 1]["end_ms"] <= 800 and _TRAILING.search(keys[i - 1]):
        return True
    return (i + 1 < len(rows) and rows[i + 1]["start_ms"] - rows[i]["end_ms"] <= 800
            and bool(_CORRECTION.search(keys[i + 1])))


def _features(key):
    """Return (has signal, long enough for auto-match, search trigrams)."""
    content = _FILLER.sub(" ", key)
    signal = "".join(re.findall(rf"{_HAN}|[a-z]+", _NUMBER.sub(" ", content)))
    if len(signal) < 2 or signal == "文件":
        return False, False, set()
    han = len(re.findall(_HAN, key))
    words = re.findall("[a-z]+", key)
    letters = sum(map(len, words))
    long_enough = han >= 4 or (han >= 2 and letters >= 3) or (len(words) >= 2 and letters >= 7)
    # Ignore formatting and numeric values only for *retrieval*, never for acceptance.
    shape = re.sub(r"[^a-z#\u3400-\u9fff]", "", _NUMBER.sub("#", content))
    return True, long_enough, {shape[i:i+3] for i in range(len(shape) - 2)}


def suggest(voice, demo):
    """Suggest at most one source cue per narration cue. Inputs must be validated."""
    vk, dk = ([_key(row["text"]) for row in rows] for rows in (voice, demo))
    freq = Counter(vk)
    exact, postings = defaultdict(list), defaultdict(list)
    sizes = []
    for j, key in enumerate(dk):
        exact[key].append(j)
        grams = _features(key)[2]
        sizes.append(len(grams))
        for gram in grams:
            # Cap common postings, keeping exact lookups available even for long scripts.
            if len(postings[gram]) <= _MAX_POSTINGS:
                postings[gram].append(j)

    result = []
    for i, key in enumerate(vk):
        signal, enough, grams = _features(key)
        if not signal:
            continue
        reasons = []
        if key in exact:
            j = exact[key][0]
            if len(exact[key]) > 1 or freq[key] > 1:
                reasons.append("同句出现多次")
        else:
            counts = Counter(j for gram in grams if len(postings.get(gram, ())) <= _MAX_POSTINGS
                             for j in postings.get(gram, ()))
            short_number = len(grams) == 1 and "#" in next(iter(grams))
            candidates = [j for j, hits in counts.items()
                          if (hits >= 2 and 2 * hits >= min(len(grams), sizes[j]))
                          or (short_number and sizes[j] == 1)]
            if not candidates:
                continue
            j = max(candidates, key=lambda n: (counts[n] / (len(grams) + sizes[n]), -n))
            reasons.append("仅部分文字相同")
            if len(candidates) > 1:
                reasons.append("多个候选")
        v, d = voice[i], demo[j]
        # Compatibility normalization and casefold can collapse 10²/102 and mW/MW.
        if _QUANTITY.findall(v["text"]) != _QUANTITY.findall(d["text"]):
            reasons.append("数值或单位需核对")
        duration = min(r["end_ms"] - r["start_ms"] for r in (v, d))
        if not enough or duration < 600:
            reasons.append("文字或展示时间过短")
        if _risk(vk, voice, i) or _risk(dk, demo, j):
            reasons.append("有否定、改口或条件语境")
        result.append({
            "line": v["id"], "demo_line": d["id"], "phrase": v["text"].strip(),
            "at_ms": v["start_ms"], "in_ms": d["start_ms"], "duration_ms": duration,
            "status": "review" if reasons else "matched",
            "reason": "，".join(reasons) if reasons else "两边字幕逐句唯一匹配",
        })
    uses = Counter(item["demo_line"] for item in result)
    for item in result:
        if uses[item["demo_line"]] > 1:
            item["reason"] = ((item["reason"] + "，") if item["status"] == "review" else "") + "演示段重复使用"
            item["status"] = "review"
    return result
