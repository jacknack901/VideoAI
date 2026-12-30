"""Burned-in subtitles (字幕) in the house style: 饅頭黑體, white + black outline/shadow,
whole line yellow when it contains a key point (price / number / prize tier / product / brand name).

chunks(...)   -> subtitle lines in SOURCE time (used by the editor preview and the export)
write_ass(..) -> .ass file on the EDITED timeline, burned in by finish.py with ffmpeg/libass
Per-line overrides from the editor live in work/subs.json: {"<c>_<s>": {"key": true|false, "hide": true}}
"""
import json
import os
import re
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

PUNCT = "，。、！？!?,.；;：:「」『』（）()…～~\"'"
SPLIT_AT = set("，。、！？!?,.；;：:")
KEY_RX = re.compile(r"\d|[零一二兩三四五六七八九十百千萬]+(元|塊|日幣|台幣|臺幣)|日幣|台幣|臺幣|日圓|日元|美金|價格|售價|"
                    r"(?<![A-Za-z])[A-La-l]\s*賞|最後賞|第[一二三四五六七八九十\d]+名|限定|最貴|最便宜|第一名")


def most(s=None):
    """短影音字幕一行最多幾個字（「設定」可以選 7～10）"""
    try:
        with open(os.path.join(BASE, "config", "settings.json"), encoding="utf-8") as f:
            n = int(json.load(f).get("sub_max") or 0)
    except (OSError, ValueError, AttributeError, TypeError):
        n = 0
    return min(10, max(7, n or int((s or {}).get("max_chars") or 10)))


def style_for(kind):
    st = json.load(open(os.path.join(BASE, "config", "style_profile.json"), encoding="utf-8"))
    s = st.get(kind, {}).get("subtitle", {})
    if kind == "short":                                       # 短影音：字寬是畫面寬的 6.5%，一行最多 10 個字，放在平台按鈕的上方。要調大小就在設定檔加 size_pct（6～7 之間最適合）
        s = {**s, "font_size": round(1080 * min(12, max(3, float(s.get("size_pct") or 6.5))) / 100 * LINE, 1), "max_chars_per_line": most(s), "position": {"x": 540, "y": 1185}}
    return s


LINE = 1.448                                                  # 字幕引擎的字級是整行高度，饅頭黑體的字寬＝字級÷1.448。預覽也要除，兩邊才一樣大
_FT = {}


def width(text):
    """一行字有幾個字寬（英文、數字比較窄）"""
    if "f" not in _FT:
        try:
            from PIL import ImageFont
            _FT["f"] = ImageFont.truetype(os.path.join(BASE, "fonts", "MantouSans-Regular.ttf"), 100)
        except Exception:  # noqa: BLE001
            _FT["f"] = None
    return _FT["f"].getlength(text) / 100 if _FT["f"] else sum(1 if ord(c) > 255 else .6 for c in text)


def fit(text, kind, s=None):
    """一定只有一行：太寬就把這一行縮小。→ 縮放比例"""
    import safe
    s = s or style_for(kind)
    pw = 1080 if kind == "short" else 1920
    room = pw * (safe.CW if kind == "short" else .94) - 2 * (s.get("outline") or {}).get("width", 4) - 4
    return round(min(1.0, room / max(1, width(text) * s.get("font_size", 64) / LINE)), 3)


def key_terms(job):
    terms = set()
    b = job.get("brand")
    if b:
        p = os.path.join(BASE, "brands", b, "brand.json")
        if os.path.exists(p):
            bj = json.load(open(p, encoding="utf-8"))
            terms |= {k for k in bj.get("keywords") or [] if len(k) >= 2}
    try:
        import proofread
        terms |= {t for t in proofread.memory_terms() if len(t) >= 3}
    except Exception:  # noqa: BLE001
        pass
    return sorted(terms, key=len, reverse=True)


# where a subtitle line may / should not break (Taiwanese spoken Chinese)
START_WORDS = ("然後", "所以", "但是", "可是", "因為", "如果", "而且", "不過", "還有", "那我們", "那這", "那它", "那他",
               "那如果", "結果", "接下來", "再來", "最後", "首先", "其實", "就是說", "我覺得", "你看", "像是")
END_PARTICLES = set("啦喔耶吧呢嗎啊欸呀囉唷哦嘛")
NO_END = ("的", "在", "是", "跟", "和", "與", "把", "被", "給", "讓", "對", "從", "到", "這", "那", "個", "一", "很", "最",
          "也", "就", "都", "還", "要", "會", "可以", "這個", "那個", "一個", "我們的", "他的", "它的", "了一",
          "或者", "或是", "還是", "新", "有", "不", "沒", "只", "非常", "真的", "比較", "越", "超", "太", "好", "去", "來",
          "我", "你", "他", "它", "她", "我們", "你們", "他們", "把它", "幫", "想", "說")
NO_START = ("的", "了", "嗎", "吧", "啊", "喔", "呢", "啦", "耶", "嘛", "過", "著", "得", "們", "個", "元", "塊", "日幣", "台幣",
            "臺幣", "名", "賞", "號", "月", "年", "日", "隻", "套", "萬", "千", "百", "是", "起來", "下去", "出來", "一下",
            "到", "在", "上", "裡", "完", "好")


_JB = {"mod": None, "words": set()}


def _jieba(extra_words=()):
    """free Chinese word segmentation (installed the first time) so lines never break inside a word (價|格, 浦原喜|助)."""
    if _JB["mod"] is None:
        try:
            import warnings
            warnings.filterwarnings("ignore", category=SyntaxWarning)
            try:
                import jieba
            except ImportError:
                import subprocess
                subprocess.run([sys.executable, "-m", "pip", "install", "-q", "jieba"], capture_output=True,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                import importlib
                importlib.invalidate_caches()
                import jieba
            import logging
            jieba.setLogLevel(logging.WARNING)
            _JB["mod"] = jieba
        except Exception:  # noqa: BLE001
            _JB["mod"] = False
    jb = _JB["mod"]
    if jb:
        for w in extra_words:
            if w not in _JB["words"] and len(w) >= 2:
                jb.add_word(w, freq=200000)
                try:
                    import opencc
                    jb.add_word(opencc.OpenCC("t2s").convert(w), freq=200000)
                except Exception:  # noqa: BLE001
                    pass
                _JB["words"].add(w)
    return jb


def _word_edges(txt):
    """character offsets where a real word ends (jieba). None = unknown (no segmentation available)."""
    jb = _JB["mod"]
    if not jb:
        return None
    text = "".join(txt)
    if "cc" not in _JB:
        try:
            import opencc
            _JB["cc"] = opencc.OpenCC("t2s")      # the word list is Simplified: segment a Simplified copy
        except Exception:  # noqa: BLE001
            _JB["cc"] = None
    if _JB["cc"]:
        simp = _JB["cc"].convert(text)
        if len(simp) == len(text):
            text = simp
    edges, pos = set(), 0
    for tok in jb.cut(text, HMM=True):
        pos += len(tok)
        edges.add(pos)
    return edges


# ---- 短影音斷句：一行只有幾個字，斷在哪裡更重要，多看詞性
END_BAD = {"d", "p", "c", "u", "uj", "ad", "zg"}            # 副詞、介詞、連接詞放在行尾，句子會懸著
ONE_BAD = set("很蠻滿超太最更較也都又再才就只還但而且並或及與跟和把被給讓對從向往以用為當比每各某第前近約共")
TAIL_BAD = ("這麼", "那麼", "多麼", "有點", "有一點", "一點點的", "好像", "可能", "應該", "幾乎", "已經", "一定", "突然", "大約", "差不多", "尤其", "直接", "之後的", "如果", "雖然", "因為", "所以", "但是", "可是", "然後", "而且", "就是", "或者", "包括", "關於", "相信", "覺得", "知道", "想到", "看到", "跟大家", "給大家", "還有", "其實", "那這", "這一", "那一", "要是", "話在", "是在", "真的是", "算是")
HEAD_GOOD = ("但", "不過", "雖然", "因為", "所以", "然後", "而且", "如果", "就是", "那", "其實", "像", "或者", "沒有", "真的", "是真的", "我", "你", "他", "它", "她", "這", "每", "想不到", "尤其", "可以", "換算", "大約", "台幣", "折")


def whole(txt, ks):
    """想斷在這些字前面 → 拿掉會把詞切成兩半的（除｜非）"""
    _jieba()
    e, at = _word_edges(txt), [0]
    for t in txt:
        at.append(at[-1] + len(t))
    return [k for k in ks if e is None or at[k] in e]


def _tags(text):
    """→ (每個位置結束的詞的詞性, 每個位置開始的詞的詞性)"""
    if not _JB["mod"]:
        return {}, {}
    import jieba.posseg as pg
    if _JB.get("cc"):
        t = _JB["cc"].convert(text)
        text = t if len(t) == len(text) else text
    a, b, pos = {}, {}, 0
    for x in pg.cut(text):
        b[pos] = x.flag
        pos += len(x.word)
        a[pos] = x.flag
    return a, b


def _short_cost(ca, cb, ta, tb, gap):
    """在 ca 和 cb 中間換行，短影音要另外加減多少"""
    c = 0.0
    if any(ca.endswith(x) for x in TAIL_BAD):
        c += 12
    if ca[-1:] in END_PARTICLES:                                     # 吧、喔、嘛…後面就是新的一句
        c -= 5
    if ca[-1:] in ONE_BAD:
        c += 9
    elif ta in END_BAD:
        c += 5
    if ta == "m" and not ca[-1:].isdigit() or ca[-1:].isdigit():       # 數字後面要接單位
        c += 8
    if re.search(r"(年|月)$", ca) and re.match(r"\d", cb):              # 2026年10月｜24號
        c += 7 if ca.endswith("月") else 3
    if ta in ("v", "vn") and tb in ("n", "nr", "nz", "nt", "ns", "a", "m", "l") and gap < .25:      # 動詞和受詞盡量在一起
        c += 3
    if ta in ("a", "b", "r") and tb in ("n", "nz", "nr", "q") and gap < .25:
        c += 4
    if tb in ("uj", "ul", "uz", "ud", "ug", "y", "q"):
        c += 6
    if any(cb.startswith(x) for x in HEAD_GOOD):
        c -= 2.5
    if ca.endswith("的") and gap > .15:                              # 「…上市的」說完有停一下，是正常的句尾
        c -= 6
    return c


def _len(t):
    """幾個字寬：英文字母和數字比較窄，不能一個算一個字，不然 Golf Simulator 會被拆成兩行"""
    return sum(1 if ord(x) > 255 else .3 if x == " " else .58 for x in _clean(t))


def _clean(t):
    return re.sub(f"[{re.escape(PUNCT)}]", "", t)


def _otime(spans, c, t):
    acc = 0.0
    for sc, s0, e0 in spans:
        if sc == c and s0 - 0.08 <= t < e0 + 0.02:
            return acc + max(0.0, min(t, e0) - s0)
        acc += e0 - s0
    return None


def _wmap(spans, c, s, e):
    """edited-video time where word [s,e] is heard (also when the cut trims its first silent bit)."""
    acc = 0.0
    for sc, s0, e0 in spans:
        if sc == c and s0 < e - 0.02 and e0 > s + 0.02:
            return acc + max(0.0, s - s0), acc + min(e, e0) - s0
        acc += e0 - s0
    return None


def _flows(phrases, spans=None, glue=frozenset(), scene=None):
    """runs of words that are heard one after another IN THE EDITED VIDEO (moved / deleted parts start a new run).
    Words whose text was emptied by a correction are dropped; their punctuation is kept for line breaking."""
    words = []
    for p in phrases:
        if p.get("status") != "K":
            continue
        ws = [w for w, k in zip(p["words"], p.get("wkeep") or [True] * len(p["words"])) if k]
        idx = [k for k, keep in enumerate(p.get("wkeep") or [True] * len(p["words"])) if keep]
        for i, w in enumerate(ws):
            w = dict(w)
            w["_id"] = f"{p['id']}:{idx[i]}"
            w["_end"] = i == len(ws) - 1              # last word of the recogniser's sentence
            t2 = w.get("t2", w["t"])
            if not t2.strip(PUNCT):                    # emptied by a correction → give its punctuation/time to the previous word
                if words and words[-1]["c"] == w["c"]:
                    prev = words[-1]
                    prev["e"] = max(prev["e"], w["e"])
                    prev["_punct"] = (prev.get("_punct") or "") + "".join(ch for ch in w["t"] if ch in PUNCT)
                    prev["_end"] = prev["_end"] or w["_end"]
                continue
            w["_punct"] = "".join(ch for ch in w["t"][-1:] if ch in PUNCT)
            words.append(w)
    if spans is not None:
        tagged = []
        for w in words:
            m = _wmap(spans, w["c"], w["s"], w["e"])
            if m is not None:
                w["_o"], w["_oe"] = m
                tagged.append(w)
        words = sorted(tagged, key=lambda w: w["_o"])
    flows, cur, last = [], [], None
    for w in words:
        if last is not None:
            if spans is not None:
                gap = w["_o"] - last["_oe"]
                jump = gap > 1.0 or gap < -0.3 or w["c"] != last["c"] or w["s"] < last["s"] - 0.05
                jump = jump or bool(scene) and w["s"] - last["e"] > scene      # 短影音：跳到很後面的畫面就是換鏡頭，兩邊的話不接成一行
            else:
                jump = w["c"] != last["c"] or w["s"] - last["e"] > 1.0 or w["s"] < last["s"] - 0.05
            if jump and w.get("_id") in glue and w["c"] == last["c"] and (spans is None or 0 <= w["_o"] - last["_oe"] < 6):
                jump = False                           # you merged it with the line before (Backspace) → keep together
            if jump:
                flows.append(cur)
                cur = []
        cur.append(w)
        last = w
    if cur:
        flows.append(cur)
    return flows


_SEG = {}


def _segment(ws, max_chars, target, glue=frozenset()):
    """算過的句子直接用上次的斷行，改一句字幕不用整支重算"""
    k = (max_chars, target, len(_JB.get("words") or ()), tuple((w.get("t2", w["t"]), w.get("_punct"), bool(w.get("_end")), w["s"], w["e"], w.get("_id") in glue) for w in ws))
    r = _SEG.get(k)
    if r is None:
        if len(_SEG) > 4000:
            _SEG.clear()
        out = _segment_new(ws, max_chars, target, glue)
        r = _SEG[k] = [len(x) for x in out]
        return out
    out, i = [], 0
    for n in r:
        out.append(ws[i:i + n])
        i += n
    return out


def _segment_new(ws, max_chars, target, glue=frozenset()):
    """best line breaks by dynamic programming: lines near `target` chars, never over `max_chars`,
    breaking at punctuation / pauses / before 然後·所以… / after 啦·喔…, never inside a number or after 的."""
    txt = [w.get("t2", w["t"]) for w in ws]
    ln = [_len(t) for t in txt]
    n = len(ws)
    edges = _word_edges(txt)
    cum, acc = [], 0
    for t in txt:
        acc += len(t)
        cum.append(acc)

    tight = max_chars <= 12
    ta, tb = _tags("".join(txt))

    def brk_cost(i):           # cost of breaking AFTER word i
        if i == n - 1:
            return 0.0
        a, b = txt[i] + (ws[i].get("_punct") or ""), txt[i + 1]
        ca, cb = _clean(a).strip(), _clean(b).strip()
        gap = ws[i + 1]["s"] - ws[i]["e"]
        c = 6.0
        if ws[i].get("_end"):
            c -= 4                      # the recogniser ended a sentence here
        if a and a[-1] in "。！？!?":
            c -= 9
        elif a and a[-1] in "，,、；;：:":
            c -= 6
        if gap > 0.6:
            c -= 6
        elif gap > 0.3:
            c -= 3
        if ca and ca[-1] in END_PARTICLES:
            c -= 3
        if any(cb.startswith(x) for x in START_WORDS):
            c -= 3
        if any(ca.endswith(x) for x in NO_END):
            c += 7
        if any(cb.startswith(x) for x in NO_START):
            c += 7
        if edges is not None and cum[i] not in edges:
            c += 25                     # would cut a word in half
        if ca[-1:].isdigit() and (cb[:1].isdigit() or cb[:1] in "萬千百元塊日年月號名"):
            c += 30                     # 36 | 500元 → keep numbers together
        if ca[-1:].isascii() and ca[-1:].isalpha() and cb[:1].isascii() and cb[:1].isalnum():
            c += 40                     # Golf | Simulator
        c += _short_cost(ca, cb, ta.get(cum[i], ""), tb.get(cum[i], ""), gap) * (1 if tight else .8)
        return c
    bc = [brk_cost(i) for i in range(n)]
    INF = 1e18
    best = [INF] * (n + 1)
    prev = [0] * (n + 1)
    best[0] = 0.0
    glued = [ws[i].get("_id") in glue for i in range(n)]     # word i must stay on the same line as word i-1
    for j in range(1, n + 1):
        L, g = 0, False
        for i in range(j - 1, -1, -1):          # line = words i..j-1
            L += ln[i]
            if i + 1 < j and glued[i + 1]:
                g = True
            if L > max_chars * (2 if g else 1) and i < j - 1 and not (i + 1 < n and glued[i + 1]):
                break
            short = 0.0 if L >= target * 0.45 else (target * 0.45 - L) * 3
            cost = best[i] + ((L - target) / target) ** 2 * 10 + short + bc[j - 1] + (1000 if i > 0 and glued[i] else 0)
            if L > max_chars:
                cost += 50
            if cost < best[j]:
                best[j], prev[j] = cost, i
    out, j = [], n
    while j > 0:
        out.append(ws[prev[j]:j])
        j = prev[j]
    return out[::-1]


def chunks(phrases, job, max_chars=16, spans=None, manual=None):
    """phrases after apply_edl (+ proofread.apply_to_phrases) -> [{id,c,s,e,text,key}] in source time."""
    terms = key_terms(job)
    try:
        import proofread
        names = proofread.glossary_terms(job, "")
    except Exception:  # noqa: BLE001
        names = []
    _jieba(set(terms) | set(names))
    target = max(5, round(max_chars * 0.7))
    out = []
    brk, glue = manual or (set(), set())
    pieces = []
    for fl in _flows(phrases, spans, glue, 4 if max_chars <= 12 else None):
        cur = []
        for w in fl:                                   # your Enter = always a new line here
            if cur and w.get("_id") in brk:
                pieces.append(cur)
                cur = []
            cur.append(w)
        if cur:
            pieces.append(cur)
    for fl in pieces:
        for ln in _segment(fl, max_chars, target, glue):
            text = "".join(w.get("t2", w["t"]) for w in ln)
            text = re.sub(r"(?<=\d)[,，](?=\d)", "\x00", text)          # 25,100 keeps its comma
            text = re.sub(r"(?<=\d)\.(?=\d)", "\x01", text)           # 5.5 衛
            text = re.sub(r"(?<=[A-Za-z])['’](?=[A-Za-z])", "\x02", text)      # Let's
            text = re.sub(f"[{re.escape(PUNCT)}]+", " ", text).strip().replace("\x00", ",").replace("\x01", ".").replace("\x02", "'")
            text = re.sub(r"\s{2,}", " ", text)
            if not text:
                continue
            key = False          # 預設白字黑陰影；要黃色重點字就在剪輯器按「🟨 重點黃字」
            c = ln[0]["c"]
            it = {"id": f"{c}_{ln[0]['s']:.2f}", "c": c, "s": round(ln[0]["s"], 3), "e": round(ln[-1]["e"], 3),
                  "text": text, "key": key, "w0": ln[0].get("_id")}
            if "_o" in ln[0]:
                it["o"], it["oe"] = round(ln[0]["_o"], 3), round(ln[-1]["_oe"], 3)
            out.append(it)
    return out


def breaks(work):
    """your Enter presses in the transcript: ({word ids that start a line}, {word ids glued to the line before})"""
    p = os.path.join(work, "subs.json")
    try:
        ov = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    except ValueError:
        ov = {}
    return set(ov.get("_breaks", [])), set(ov.get("_joins", []))


def overrides(work):
    p = os.path.join(work, "subs.json")
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}


def card_hides(work):
    """字卡 made from transcript words: the subtitle of those words is hidden (no double text)."""
    p = os.path.join(work, "marks.json")
    try:
        ms = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else []
    except ValueError:
        ms = []
    try:                                          # 換成動畫的那句，字幕也藏起來
        with open(os.path.join(work, "placements.json"), encoding="utf-8") as f:
            pl = [p for p in json.load(f) if p.get("source") != "removed"]
    except (OSError, ValueError):
        pl = []
    return [m["hide_sub"] for m in [x for x in ms if x.get("kind") == "text"] + pl if isinstance(m.get("hide_sub"), dict)]


def apply_overrides(ch, work, all_en=False):
    hides = card_hides(work)
    for x in ch:
        for h in hides:
            ov_ = min(x["e"], h["e"]) - max(x["s"], h["s"])
            if x["c"] == h["c"] and ov_ > 0.5 * max(0.05, min(x["e"] - x["s"], h["e"] - h["s"])):
                x["card"] = True
    ov = overrides(work)
    for x in ch:
        o = ov.get(x["id"]) or {}
        if "key" in o:
            x["key"] = bool(o["key"])
        if o.get("text"):
            x["text"] = o["text"]
        x["hide"] = bool(o.get("hide")) or bool(x.get("card"))
    if ov.get("_en_on") or all_en:                       # 英文字幕：中文改過、對不上的那行先不放，免得中英文講的不一樣
        en, zh = ov.get("_en") or {}, {}
        for e in en.values():
            zh.setdefault(e["zh"], e["en"])
        for x in ch:
            e = en.get(x.get("w0")) or {}
            x["en"] = e["en"] if e and e["zh"] == x["text"] else zh.get(x["text"], "")
    return ch


EN = {"long": (50, 962, 1020), "short": (46, 1185, 1256)}        # 英文的字級、有英文時中文的高度、英文的高度
EN_FONT = ("Noto Sans CJK TC Black", "NotoSansTC-Black.otf")


def en_fit(text, kind):
    """英文一行放得下就好，太長縮小，最小到七成"""
    if "e" not in _FT:
        try:
            from PIL import ImageFont
            _FT["e"] = ImageFont.truetype(os.path.join(BASE, "fonts", EN_FONT[1]), 100)
        except Exception:  # noqa: BLE001
            _FT["e"] = None
    w = _FT["e"].getlength(text) / 100 if _FT["e"] else len(text) * .58
    import safe
    return round(max(.6, min(1.0, (1080 * safe.CW if kind == "short" else 1920 * .92) / max(1, w * EN[kind][0] / LINE))), 3)


def _col(hexc, alpha=0):
    h = hexc.lstrip("#")
    return f"&H{alpha:02X}{h[4:6]}{h[2:4]}{h[0:2]}"


def write_ass(ch, spans, kind, path, out_time, conv=None, font=None):
    """ASS on the edited timeline. out_time(spans, c, t) maps source -> edited time (None = cut)."""
    s = style_for(kind)
    pw, ph = (1080, 1920) if kind == "short" else (1920, 1080)
    size = s.get("font_size", 134 if kind == "short" else 64)
    x, y = (s.get("position") or {}).get("x", pw // 2), (s.get("position") or {}).get("y", int(ph * 0.92))
    ol, sh = (s.get("outline") or {}).get("width", 4), (s.get("shadow") or {}).get("depth", 6)
    white = _col(s.get("color", "#FFFFFF"))
    yellow = _col(((s.get("keyword_highlight") or {}).get("colors") or ["#FFF200"])[0])
    black = _col("#000000")
    font = font or s.get("font", "Mantou Sans")
    hdr = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {pw}
PlayResY: {ph}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,{font},{size},{white},{white},{black},{black},0,0,0,0,100,100,0,0,1,{ol},{sh},2,40,40,40,1
Style: Key,{font},{size},{yellow},{yellow},{black},{black},0,0,0,0,100,100,0,0,1,{ol},{sh},2,40,40,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    def ts(t):
        t = max(0.0, t)
        return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"
    ev = []
    for it in ch:
        if it.get("hide"):
            continue
        if "o" in it:
            a, b = it["o"], it["oe"]
        else:
            a, b = out_time(spans, it["c"], it["s"]), out_time(spans, it["c"], max(it["s"], it["e"] - 0.02))
        if a is None and b is None:
            continue
        a = a if a is not None else b - 0.4
        b = b if b is not None and b > a else a + 0.6
        ev.append([a, b + 0.12, it])
    ev.sort(key=lambda z: z[0])
    for i in range(len(ev) - 1):          # close small gaps so lines don't flicker; never overlap
        nxt = ev[i + 1][0]
        if nxt - ev[i][1] < 0.35:
            ev[i][1] = nxt
        ev[i][1] = min(ev[i][1], nxt)
    two = any(it.get("en") for _, _, it in ev)            # 有英文：中文往上一點，整支同一個高度，不會跳
    es, ty, ey = EN["short" if kind == "short" else "long"]
    if two:
        y = ty
        hdr = hdr.replace("\n[Events]", f"Style: En,{EN_FONT[0]},{es},{white},{white},{black},{black},0,0,0,0,100,100,0,0,1,{ol * .75:.1f},{sh * .5:.1f},2,40,40,40,1\n\n[Events]")
    lines = [hdr]
    for a, b, it in ev:
        if b - a < 0.1:
            continue
        txt = it["text"].replace("{", "(").replace("}", ")")
        k = fit(txt, kind, s)
        big = f"\\fs{size * k:.1f}" if k < 1 else ""
        hl = it.get("hl") or ""
        txt = conv(txt) if conv else txt                      # B 站版：換成簡體。字數一樣，寬度用原本的算
        if hl and hl in txt and not conv:                     # 一行裡只有幾個字是重點色（精華短影音自己寫的字幕）
            txt = txt.replace(hl, f"{{\\1c{yellow}&}}{hl}{{\\1c{white}&}}", 1)
        lines.append(f"Dialogue: 0,{ts(a)},{ts(b)},{'Key' if it['key'] else 'Sub'},,0,0,0,,{{\\an5\\pos({x},{y}){big}}}{txt}\n")
        if it.get("en"):
            q = en_fit(it["en"], "short" if kind == "short" else "long")
            lines.append(f"Dialogue: 0,{ts(a)},{ts(b)},En,,0,0,0,,{{\\an5\\pos({x},{ey})" + (f"\\fs{es * q:.1f}" if q < 1 else "") + "}" + it["en"].replace("{", "(").replace("}", ")") + "\n")
    open(path, "w", encoding="utf-8-sig").writelines(lines)
    return len(ev)
