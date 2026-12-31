"""Offline script alignment. Only observed word or phrase intervals become clocks."""
from bisect import bisect_left
from difflib import SequenceMatcher
from itertools import chain
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import unicodedata
import wave
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from project_io import parse_srt


def _script(path):
    path = Path(path)
    suffix = path.suffix.lower()
    cues = []
    try:
        if suffix == ".srt":
            cues = parse_srt(path)
            text = "\n".join(row["text"] for row in cues)
        elif suffix == ".docx":
            with ZipFile(path) as doc:
                root = ElementTree.fromstring(doc.read("word/document.xml"))
            paragraphs = []
            for para in root.iterfind(".//{*}p"):
                parts = []
                for node in para.iter():
                    tag = node.tag.rsplit("}", 1)[-1]
                    if tag == "t":
                        parts.append(node.text or "")
                    elif tag in ("br", "cr", "tab"):
                        parts.append("\t" if tag == "tab" else "\n")
                paragraphs.append("".join(parts))
            text = "\n".join(paragraphs)
        elif suffix in (".txt", ".md", ".markdown"):
            raw = path.read_bytes()
            text = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
            if suffix != ".txt":
                text = re.sub(r"(?m)^[ \t]*(?:#{1,6}|>|[-*+])[ \t]+", "", text)
                text = re.sub(r"!?\[([^]\n]+)\]\([^)]+\)", r"\1", text)
                text = re.sub(r"(\*\*|__|\x60)([^\n]+?)\1", r"\2", text)
        else:
            raise ValueError("请提供 TXT、Markdown、DOCX 或 SRT 口播原稿。")
    except (OSError, KeyError, BadZipFile, ElementTree.ParseError, ValueError) as exc:
        raise ValueError(f"无法读取原稿 {path.name}，请核对文件、字幕时间码或另存为 UTF-8 TXT。{exc}") from exc
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text or not any(c.isalnum() for c in text):
        raise ValueError("原稿没有可定位的口播文字，请提供实读稿。")
    return text, cues


def read_script(path):
    return _script(path)[0]


def _local_model(model):
    """Resolve complete local snapshots before importing any model runtime."""
    requested = model or os.getenv("UI_MOTION_WHISPER_MODEL") or os.getenv("FASTER_WHISPER_MODEL")
    if requested and Path(requested).expanduser().is_dir():
        choices = [Path(requested).expanduser()]
    else:
        home = Path(os.getenv("HF_HOME", Path(os.getenv("XDG_CACHE_HOME", Path.home()/".cache"))/"huggingface"))
        cache = Path(os.getenv("HF_HUB_CACHE") or os.getenv("HUGGINGFACE_HUB_CACHE") or home/"hub")
        choices = []
        for name in ([str(requested)] if requested else ("small", "medium", "base", "tiny")):
            if re.fullmatch(r"[a-zA-Z0-9._-]+", name):
                folder = cache / f"models--Systran--faster-whisper-{name}" / "snapshots"
                choices.extend(sorted(folder.glob("*")))
    for path in choices:
        if all((path/name).is_file() for name in ("model.bin", "config.json", "tokenizer.json")):
            return path.resolve()
    raise ValueError("未找到完整的本机 faster-whisper 模型。用 UI_MOTION_WHISPER_MODEL 指向"
                     "含 model.bin、config.json 和 tokenizer.json 的目录，或提供真实词时间戳 JSON / SRT。")


def _pcm(video):
    """Stream mono 16 kHz PCM. The WAV branch also works on minimal installations."""
    if video.suffix.lower() == ".wav":
        try:
            with wave.open(str(video), "rb") as reader:
                if (reader.getnchannels(), reader.getsampwidth(), reader.getframerate()) == (1, 2, 16000):
                    while block := reader.readframes(16000 * 120):
                        yield block
                    return
        except (wave.Error, EOFError):
            pass
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ValueError("需要 FFmpeg 解码原声音轨。请安装并加入 PATH，或使用单声道 16 kHz 16 位 WAV。")
    cmd = [ffmpeg, "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file",
           "-i", str(video.resolve()), "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        try:
            while block := process.stdout.read(32000 * 120):
                yield block
            if process.wait():
                raise ValueError("无法解码首条原声音轨，请检查文件及音轨或改用可播放的母带。")
        finally:
            if process.poll() is None:
                process.terminate()


def _active(block):
    """100 ms bins for rejecting silence, not estimates of spoken word timing."""
    samples = memoryview(block).cast("h")
    return [any(abs(x) >= 65 for x in samples[i:i+1600]) for i in range(0, len(samples), 1600)]


def _listen(video, model, language, recognize):
    observed, active = [], []
    cursor, carry, engine = 0, b"", None
    method = "faster-whisper"
    stream = _pcm(video)
    try:
        for block in chain(stream, (b"",)):
            block = carry + block
            if not block:
                break
            bins = _active(block)
            carry = b""
            if recognize and len(block) >= 32000 * 120:
                # Prefer a quiet boundary in the final five seconds of each chunk.
                cut = next((i for i in range(len(bins)-1, len(bins)-50, -1)
                            if not bins[i-1] and not bins[i]), len(bins))
                carry, block, bins = block[cut*3200:], block[:cut*3200], bins[:cut]
            active.extend(bins)
            if recognize and any(bins):
                if engine is None:
                    path = _local_model(model)
                    try:
                        import numpy as np
                        from faster_whisper import WhisperModel
                        engine = WhisperModel(str(path), device="cpu", compute_type="int8",
                                              cpu_threads=min(os.cpu_count() or 1, 4),
                                              local_files_only=True)
                    except Exception as exc:
                        raise ValueError("请检查本机 faster-whisper、NumPy、CPU int8 支持与模型完整性，"
                                         "或传入已校时的词 JSON / SRT。") from exc
                    method += "/" + (path.parent.parent.name.split("--")[-1]
                                     if path.parent.name == "snapshots" else "local")
                try:
                    segments, _ = engine.transcribe(
                        np.frombuffer(block, dtype="<i2").astype(np.float32) / 32768,
                        language=language, word_timestamps=True, vad_filter=True,
                        initial_prompt="以下是简体中文的转写内容。" if language == "zh" else None,
                        condition_on_previous_text=False, beam_size=3)
                    for segment in segments:
                        for word in segment.words or ():
                            a, b = (round(cursor / 32 + t * 1000) for t in (word.start, word.end))
                            if word.word.strip() and b > a:
                                observed.append(dict(text=word.word, start_ms=a, end_ms=b,
                                                     probability=float(word.probability)))
                except Exception as exc:
                    raise ValueError("本机识别失败，请检查模型与语言代码，或改传带词时间戳的 JSON。") from exc
            cursor += len(block)
    finally:
        stream.close()
    return observed, active, round(cursor / 32), method


def _coarse(data):
    return str(data.get("granularity", "")).lower() in ("sentence", "segment", "phrase", "cue", "line")


def _check_word(item, text, duration, index):
    # Short multi-character words and spoken numbers can share a real timestamp.
    # A whole caption cannot safely time an action in the middle of that caption.
    tokens = _tokens(text)
    boundary = any(re.search(r"[。！？，、；：!?,;:\n]", text[left[2]:right[1]])
                   for left, right in zip(tokens, tokens[1:]))
    latin = sum(bool(re.fullmatch("[a-z']+", t[0])) for t in tokens)
    if (_coarse(item) or "words" in item or boundary or latin >= 3 or len(tokens) > 5
            or (len(tokens) >= 4 and duration > 1000) or (len(tokens) > 1 and duration > 1800)):
        raise ValueError(f"第 {index} 项像整句字幕，不能代替逐词时间。请导出真实 words 或移除 --words 从原声识别。")


def _words(data, *, external=True):
    if isinstance(data, (str, Path)):
        try:
            data = json.loads(Path(data).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise ValueError("词时间戳文件无法读取，请使用 UTF-8 JSON。") from exc
    if isinstance(data, dict):
        if external and _coarse(data):
            raise ValueError("整句时间不能代替逐词时间，请提供真实 words 或从原声识别。")
        if "words" in data:
            data = data["words"]
        elif isinstance(data.get("segments"), list):
            parts = data["segments"]
            if not all(isinstance(s, dict) and isinstance(s.get("words"), list) for s in parts):
                raise ValueError("需要真实词时间戳，请导出 segments[].words 或改用校时 SRT。")
            data = [w for part in parts for w in part["words"]]
    if not isinstance(data, list):
        raise ValueError("需要词时间戳数组，或包含 words 数组的 JSON。")
    rows = []
    for index, item in enumerate(data, 1):
        try:
            text = item.get("word") or item["text"]
            p = item.get("probability", item.get("confidence", 1.0))
            ms = "start_ms" in item or "end_ms" in item
            start, end = (item[k] for k in (("start_ms", "end_ms") if ms else ("start", "end")))
            if (not isinstance(text, str) or not text.strip() or
                    any(type(x) not in (float, int) or not math.isfinite(x) for x in (start, end, p))
                    or not 0 <= p <= 1 or start < 0):
                raise ValueError
            a, b = (round(x if ms else 1000*x) for x in (start, end))
            if b <= a or (rows and a < rows[-1]["end_ms"]):
                raise ValueError
        except (TypeError, KeyError, AttributeError, OverflowError, ValueError) as exc:
            raise ValueError(f"第 {index} 个词需原文、递增且不重叠的 start/end 秒或 start_ms/end_ms 毫秒，"
                             "置信度须在 0 到 1 之间。") from exc
        if external:
            _check_word(item, text, b-a, index)
        rows.append(dict(text=text, start_ms=a, end_ms=b, probability=p))
    return rows


_DIGITS = str.maketrans("零〇一二两三四五六七八九", "001223456789")
_UNITS = {"十": 10, "百": 100, "千": 1000, "万": 10000, "亿": 100000000}
_NUM = r"(?:百分之)?[负+-]?(?:\d{1,3}(?:,\d{3})+|\d+|[零〇一二两三四五六七八九十百千万亿]+)(?:[.点][\d零〇一二两三四五六七八九]+)?%?"
_TOKEN = re.compile(rf"(?P<number>{_NUM})|[\u3400-\u9fff]|[^\W\d_\u3400-\u9fff]+(?:['’][a-z]+)?")
_NEG = {"不", "没", "勿", "未", "无", "别", "非", "not", "never", "no", "without", "cannot"}
_STOP = re.compile(r"[。！？!?；;\n]|\.(?:\s|$)")
_OPPOSITES = (
    ("打开 开启 启用 开 open enable on", "关闭 关掉 禁用 停用 关 close disable off"),
    ("增加 增长 增大 上升 上涨 上调 调高 提高 升高 提升 放大 增 加 升 increase raise higher",
     "减少 减小 下降 下跌 下调 调低 降低 降级 缩小 减 降 decrease lower reduce"),
    ("保留 保存 留下 添加 新增 留 keep retain save add", "删除 移除 清除 删掉 丢弃 删 delete remove discard"),
    ("开始 启动 继续 恢复 start resume", "停止 暂停 终止 中止 stop pause"),
    ("允许 授权 同意 允许访问 allow approve", "禁止 拒绝 撤销授权 deny forbid reject"),
    ("勾选 选中 select check", "取消勾选 取消选中 取消选择 deselect uncheck"),
    ("导入 输入 import", "导出 输出 export"),
    ("向左 左 left", "向右 右 right"),
    ("向上 上 up", "向下 下 down"),
    ("高", "低"),
    ("大", "小"),
)
_ACTIONS = {
    ((term,) if term.isascii() else tuple(term)): (sign * axis, term)
    for axis, pair in enumerate(_OPPOSITES, 1)
    for sign, terms in zip((1, -1), pair)
    for term in terms.split()
}
_ACTION_WIDTH = max(map(len, _ACTIONS))


def _number(raw):
    """Compare ordinary spoken Chinese numbers without changing displayed text."""
    raw = raw.translate(_DIGITS).replace(",", "").replace("点", ".")
    percent = raw.startswith("百分之") or raw.endswith("%")
    raw = raw.removeprefix("百分之").rstrip("%")
    sign = "-" if raw.startswith(("-", "负")) else ""
    whole, _, fraction = raw.lstrip("负-+").partition(".")
    if not whole.isdigit():
        total = section = digit = 0
        for ch in whole:
            if ch.isdigit():
                digit = int(ch)
            elif _UNITS[ch] < 10000:
                section += (digit or 1) * _UNITS[ch]
                digit = 0
            else:
                total += (section + digit or 1) * _UNITS[ch]
                section = digit = 0
        whole = str(total + section + digit)
    return "#" + sign + whole + ("." + fraction if fraction else "") + ("%" if percent else "")


def _tokens(text):
    # Preserve the source offsets even for compatibility characters such as ㎡.
    clean = "".join(n if len(n := unicodedata.normalize("NFKC", c).lower()) == 1 else c for c in text)
    return [(_number(m.group()) if m.lastgroup else m.group().replace("’", "'"), m.start(), m.end())
            for m in _TOKEN.finditer(clean)]


def _heard(rows):
    chunks, owners = [], []
    for i, row in enumerate(rows):
        token = row["text"]
        if (chunks and re.search("[a-zA-Z]$", chunks[-1]) and re.match("[a-zA-Z]", token)
                and not (re.fullmatch("[A-Z]+", token) and re.search("[A-Z]$", chunks[-1])
                         and (len(token) == 1 or len(chunks[-1].strip()) == 1))):
            token = " " + token
        chunks.append(token)
        owners.extend([i] * len(token))
    text = "".join(chunks)
    return _tokens(text), owners, text


def _links(left, right):
    """Find ordered unique six-token anchors, then diff only the gaps."""
    def singles(keys):
        index = {}
        for i in range(len(keys)-5):
            key = tuple(keys[i:i+6])
            index[key] = None if key in index else i
        return index

    lindex, rindex = singles(left), singles(right)
    pairs = [(i, rindex[k]) for k, i in lindex.items() if i is not None and rindex.get(k) is not None]
    tails, nodes, parent = [], [], []
    for n, (_, j) in enumerate(pairs):
        p = bisect_left(tails, j)
        parent.append(nodes[p-1] if p else -1)
        if p == len(tails):
            tails.append(j)
            nodes.append(n)
        else:
            tails[p], nodes[p] = j, n
    anchors = []
    node = nodes[-1] if nodes else -1
    while node != -1:
        anchors.append(pairs[node])
        node = parent[node]
    a = b = 0
    for i, j in chain(reversed(anchors), [(len(left), len(right))]):
        if i < a or j < b:
            continue
        if a < i and b < j:
            part, heard = left[a:i], right[b:j]
            if part == heard:
                yield from zip(range(a, i), range(b, j))
            else:
                diff = SequenceMatcher(None, part, heard, autojunk=max(i-a, j-b) > 512)
                for x, y, size in diff.get_matching_blocks():
                    yield from ((a+x+d, b+y+d) for d in range(size))
        if i < len(left):
            yield from ((i+d, j+d) for d in range(6))
        a, b = i+6, j+6


def _critical(tokens, matched, text):
    missing = []
    for i, (key, a, b) in enumerate(tokens):
        if i in matched:
            continue
        if key in _NEG or key.endswith("n't"):
            if key == "别" and a and text[a-1] in "识区分":
                continue
            missing.append(text[a:b])
        elif key.startswith("#") and (text[a:b] != "一" or
                                      re.match(r"[元人次天年月日秒分时万亿条份个件张倍]", text[b:])):
            missing.append(text[a:b])
    return missing


def _directions(tokens, start, stop):
    """Include shared characters in e.g. 启用/禁用 but ignore unrelated nearby verbs."""
    actions = {}
    # A prefix alone can reverse an action, as in 选中 vs 取消选中.
    lo = start if start == stop else max(0, start - _ACTION_WIDTH + 1)
    for i in range(lo, max(stop, start+1)):
        for j in range(max(start, i)+1, min(len(tokens), i+_ACTION_WIDTH)+1):
            found = _ACTIONS.get(tuple(t[0] for t in tokens[i:j]))
            if found:
                axis, term = found
                if len(term) == 1 and stop-start != 1:
                    continue
                if len(term) > len(actions.get(axis, "")):
                    actions[axis] = term
    return actions


def _cues(text, source, rows, heard, owners, links):
    # One ASR word may contain several Chinese characters. Never divide its duration.
    spans = []
    for i, j in links:
        a, b = owners[heard[j][1]], owners[heard[j][2]-1]
        if spans and a <= spans[-1][3]:
            spans[-1][1], spans[-1][3] = i, b
        else:
            spans.append([i, i, a, b])
    words = []
    for i, k, a, b in spans:
        words.append(dict(text=text[source[i][1]:source[k][2]],
                          start_ms=rows[a]["start_ms"], end_ms=rows[b]["end_ms"],
                          confidence=round(min(w["probability"] for w in rows[a:b+1]), 4),
                          script_start=source[i][1], script_end=source[k][2]))
    groups, first = [], 0
    for i, word in enumerate(words):
        if i+1 == len(words):
            groups.append((first, i))
            break
        nxt = words[i+1]
        gap = nxt["start_ms"]-word["end_ms"]
        elapsed = word["end_ms"]-words[first]["start_ms"]
        punctuation = text[word["script_end"]:nxt["script_start"]]
        end = _STOP.search(punctuation)
        comma = bool(re.search(r"[,，、:：]", punctuation))
        size = word["script_end"]-words[first]["script_start"]
        full = size >= (28 if re.search(r"[\u3400-\u9fff]", text[words[first]["script_start"]:word["script_end"]]) else 70)
        if (gap >= 600 or nxt["end_ms"]-words[first]["start_ms"] > 5000
                or (end and (elapsed >= 1200 or gap >= 300))
                or (elapsed >= 1300 and (gap >= 350 or full or (comma and elapsed >= 2100)))):
            groups.append((first, i))
            first = i+1
    # Keep a short sentence ending with its lead-in instead of attaching it to a new idea.
    merged = []
    for first, last in groups:
        if (merged and words[last]["end_ms"]-words[first]["start_ms"] < 1300
                and words[first]["start_ms"]-words[first-1]["end_ms"] < 450
                and words[last]["end_ms"]-words[merged[-1][0]]["start_ms"] <= 5000
                and not _STOP.search(text[words[first-1]["script_end"]:words[first]["script_start"]])):
            merged[-1] = (merged[-1][0], last)
        else:
            merged.append((first, last))
    out = []
    matched = {i for i, _ in links}
    # Keep a missed opening syllable on its own side of the sentence boundary.
    # This adjusts only the source span. Its time still requires an observed word.
    def boundary(where):
        if not where:
            return 0
        k=spans[where][0]
        prev=spans[where-1][1]
        for j in range(k,prev,-1):
            if _STOP.search(text[source[j-1][2]:source[j][1]]):
                return j
        return k

    for index, (first, last) in enumerate(merged, 1):
        start = boundary(first)
        stop = boundary(last+1) if last+1 < len(spans) else len(source)
        begin, end = source[start][1] if start else 0, source[stop][1] if stop < len(source) else len(text)
        begin += len(text[begin:end])-len(text[begin:end].lstrip())
        selected = words[first:last+1]
        coverage = sum(i in matched for i in range(start, stop)) / (stop-start)
        confidence = coverage * sum(w["confidence"] for w in selected) / len(selected)
        out.append(dict(id=index, start_ms=selected[0]["start_ms"], end_ms=selected[-1]["end_ms"],
                        text=text[begin:end].strip(), words=selected, confidence=round(confidence, 4),
                        coverage=round(coverage, 4), script_start=begin, script_end=end))
    return out


def _align_words(text, rows, result):
    source = _tokens(text)
    heard, owners, spoken = _heard(rows)
    problems = result["problems"]
    if not source or not heard:
        problems.append("未识别到可定位的口播词，请检查原声、语言或提供真实时间戳。")
        return
    links = list(_links([x[0] for x in source], [x[0] for x in heard]))
    match = {i for i, _ in links}
    heard_match = {j for _, j in links}
    coverage, recall = len(links)/len(source), len(links)/len(heard)
    result.update(coverage=round(coverage, 4), speech_coverage=round(recall, 4),
                  matched_tokens=len(links), script_tokens=len(source), heard_tokens=len(heard))
    differences = result["differences"] = []
    conflicts = []
    a = b = 0
    for i, j in chain(links, [(len(source), len(heard))]):
        if a < i or b < j:
            change = dict(script=text[source[a][1]:source[i-1][2]] if a < i else "",
                          heard=spoken[heard[b][1]:heard[j-1][2]] if b < j else "")
            if b < j:
                change.update(start_ms=rows[owners[heard[b][1]]]["start_ms"],
                              end_ms=rows[owners[heard[j-1][2]-1]]["end_ms"])
            expected, actual = _directions(source, a, i), _directions(heard, b, j)
            for axis, term in expected.items():
                if -axis in actual:
                    change["direction_conflict"] = {"script": term, "heard": actual[-axis]}
                    conflicts.append(f"原稿「{term}」、识别「{actual[-axis]}」")
                    break
            differences.append(change)
        a, b = i+1, j+1
    if conflicts:
        problems.append("动作方向相反，请听原声核对：" + "；".join(conflicts[:4]))
    if coverage < .72 or recall < .55:
        problems.append(f"原稿与原声匹配不足（原稿 {coverage:.0%}、识别词 {recall:.0%}），"
                        "请核对母带、稿件版本和语言，不能用整段时长均分。")
    for label, tokens, matched, raw in (("原稿", source, match, text), ("识别", heard, heard_match, spoken)):
        important = _critical(tokens, matched, raw)
        if important:
            problems.append(f"{label}中的数字或否定词未对上「{'、'.join(important[:6])}」，请听原声核对。")
        last = -1
        for index in chain(sorted(matched), [len(tokens)]):
            if index-last-1 >= 8:
                phrase = raw[tokens[last+1][1]:tokens[index-1][2]]
                problems.append(f"{label}连续一段没有对应内容「{phrase[:40]}」，请校对或补充词时间。")
                break
            last = index
    cues = result["cues"] = _cues(text, source, rows, heard, owners, links)
    uncertain = [str(c["id"]) for c in cues if c["confidence"] < .45]
    if uncertain:
        problems.append("以下句子的定位置信度过低，请听原声校时：" + "、".join(uncertain[:8]))


def align(video: Path, script: Path, *, model=None, words=None, language=None) -> dict:
    """Return a draft and blocking problems. Times are integer milliseconds, end exclusive."""
    text, timed = _script(script)
    video = Path(video)
    if not video.is_file():
        raise ValueError("请提供含真实原声音轨的本地视频或音频文件。")
    rows = _words(words) if words is not None else None
    if timed:
        for i, row in enumerate(timed):
            if i and timed[i-1]["end_ms"] > row["start_ms"]:
                raise ValueError(f"SRT 第 {i+1} 条时间倒序或重叠，请先校时。")
    if language:
        language = language.lower().replace("_", "-").split("-")[0]
    elif re.search(r"[\u3400-\u9fff]", text):
        language = "zh"
    try:
        raw, active, duration, method = _listen(video, model, language, rows is None and not timed)
    except OSError as exc:
        raise ValueError("原声读取失败，请确认本机文件和 FFmpeg 可用。") from exc
    result = dict(text=text, cues=[], problems=[], method=method, audio_duration_ms=duration)
    if rows is not None:
        result["method"] = "word-json"
    elif timed:
        result.update(method="srt", granularity="phrase")
    if not any(active):
        result["problems"].append("原声为空或接近静音，请核对音轨。无法从无声画面推断口播时间。")
        return result
    if rows is None and timed:
        rows = timed
        for row in timed:
            phrase = {k: row[k] for k in ("text", "start_ms", "end_ms")}
            result["cues"].append(dict(row, words=[phrase], confidence=1.0, granularity="phrase"))
    else:
        if rows is None:
            rows = _words(raw, external=False)
        _align_words(text, rows, result)
    if rows and rows[-1]["end_ms"] > duration:
        result["problems"].append("词或字幕结束时间超过原声音轨，请核对时间单位、母带和结尾。")
    quiet = [str(c["id"]) for c in result["cues"]
             if not any(active[c["start_ms"]//100:(c["end_ms"]+99)//100])]
    if quiet:
        result["problems"].append("这些字幕落在静音区间，请重新校时：" + "、".join(quiet[:8]))
    return result
