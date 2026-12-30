"""字幕順一遍 ＋ 英文字幕：Claude 把整支的話照意思重新斷行，每一行配一句英文，放在中文下面。
存在 work\\subs.json：_breaks（每行開頭的字）、_joins（要跟前一個字同一行）、_en（{開頭的字: {zh, en}}）、_en_on（要不要顯示）。
字幕改過之後 zh 對不上的那一行英文會先不顯示，按「補上缺的」或輸出時再翻。"""
import difflib
import json
import os
import re

import studio as ST
import subtitles as SB

norm = lambda t: re.sub(r"[\s，。、！？!?,.；;：:「」『』（）()…～~\"'’]", "", t).lower()  # noqa: E731


def _work(job_path):
    return os.path.join(os.path.dirname(os.path.abspath(job_path)), "work")


def _path(job_path):
    return os.path.join(_work(job_path), "subs.json")


def lines(job_path):
    """現在的字幕行（跟畫面上一樣）→ [{w0, text, c, s, o, en, hide}]"""
    ctx = ST.context(job_path)
    kind = ctx["kind"]
    ch = SB.chunks(ctx["phrases"], ctx["job"], (SB.style_for(kind) or {}).get("max_chars_per_line", 16), ctx["spans"], SB.breaks(ctx["work"]))
    return SB.apply_overrides(ch, ctx["work"], True), ctx


def state(job_path):
    ch, _ = lines(job_path)
    ch = [x for x in ch if not x["hide"]]
    ov = ST._read(_path(job_path), {})
    return {"on": bool(ov.get("_en_on")), "n": len(ch), "done": sum(bool(x.get("en")) for x in ch), "lines": [{k: x.get(k) for k in ("w0", "id", "c", "s", "text", "en")} for x in ch]}


def apply(job_path, L, on=True, only=None):
    """L：[(中文, 英文)]，照順序、加起來就是整支的話。中文只拿來決定斷在哪裡，字不會改。→ 幾行
    only：只補這些行的英文，不動斷行"""
    p = _path(job_path)
    ov = ST._read(p, {})
    if only is not None:
        en = ov.setdefault("_en", {})
        for w0, zh, t in only:
            en[w0] = {"zh": zh, "en": t}
        ov["_en_on"] = on
        ST._write(p, ov)
        return len(only)
    ctx = ST.context(job_path)
    ws = [w for fl in SB._flows(ctx["phrases"], ctx["spans"]) for w in fl]
    heads = {fl[0]["_id"] for fl in SB._flows(ctx["phrases"], ctx["spans"]) if fl}
    own, text = [], ""                                           # 每個字屬於第幾個詞
    for i, w in enumerate(ws):
        t = norm(w.get("t2", w["t"]))
        own += [i] * len(t)
        text += t
    want, at = "", []
    for zh, _ in L:
        at.append(len(want))
        want += norm(zh)
    ops = difflib.SequenceMatcher(None, want, text, autojunk=False).get_matching_blocks()

    def where(k):
        for a, b, n in ops:
            if a <= k < a + n:
                return b + k - a
            if k < a:
                return b
        return len(text)
    starts, en = {}, {}
    for (zh, t), k in zip(L, at):
        j = where(k)
        if j >= len(text):
            continue
        i = own[j]
        if j and own[j - 1] == i:                                # 斷在一個詞的中間：移到詞的後面
            i += 1
        if i < len(ws) and i not in starts:
            starts[i] = t
    ids = {w["_id"] for w in ws}
    br = {ws[i]["_id"] for i in starts} | heads
    ov["_breaks"] = sorted((set(ov.get("_breaks", [])) - ids) | br)
    ov["_joins"] = sorted((set(ov.get("_joins", [])) - ids) | (ids - br))
    ov["_en_on"] = on
    ST._write(p, ov)
    by = {ws[i]["_id"]: t for i, t in starts.items()}
    ch, _ = lines(job_path)
    ov["_en"] = {x["w0"]: {"zh": x["text"], "en": by[x["w0"]]} for x in ch if by.get(x["w0"])}
    ST._write(p, ov)
    return len(ch)


RULE = """你是資深字幕編輯和中翻英譯者。下面是影片裡講的話，照時間順序，一行一段（現在的斷行常常斷錯）。空一行代表中間換了畫面，不可以接在一起。
請重新斷行，每一行配一句英文，讓不懂中文的觀眾也看得懂。

斷行：
- 一行是一個完整的意思，照說話的語氣斷，{lo}～{hi} 個字，英文字算半個字。
- 絕對不可以拆開：詞（除非、環抱型、屋主）、英文詞組和品牌（Golf Simulator、Toll Brothers、4th of July）、數字和單位（5.5 衛、三個廚房）。
- 「的、了、呢、嗎、啊」不可以放在一行的開頭；「所以、但是、因為、如果、那」不可以放在一行的結尾；「的」後面還有名詞就不要斷在「的」。
- 中文一個字都不可以改、不可以刪、不可以加，順序也不可以動。只決定在哪裡換行。
英文：
- 自然的口語英文，翻意思不要逐字翻。這一行的英文要對到這一行的中文，讀起來前後接得起來。
- 每行最多 {en} 個字母（含空格）。語助詞、口頭禪不用翻。品牌、地名、人名用正確的英文。不可以加他沒講的內容。
只輸出 ``` 包起來的內容，一行一個，格式：中文|英文
{more}
影片：{title}

{text}"""


def _ask(job, text, kind, what, more=""):
    import claude_call as CC
    lo, hi, en = (5, SB.most(), 34) if kind == "short" else (6, 18, 60)
    t, u = CC.call(RULE.replace("{lo}", str(lo)).replace("{hi}", str(hi)).replace("{en}", str(en)).replace("{more}", more).replace("{title}", job.get("title", "")).replace("{text}", text), what, system="你是字幕編輯。只輸出要求的清單，不要解釋。")
    m = re.search(r"```[^\n]*\n(.*?)```", t, re.S)
    out = []
    for ln in (m.group(1) if m else t).splitlines():
        if "|" in ln:
            a, b = ln.split("|", 1)
            if norm(a):
                out.append((a.strip(), b.strip().strip("|").strip()))
    return out, u


def _groups(ch, n=110):
    """換畫面的地方空一行；太長分批，在換畫面的地方切"""
    out, cur = [], []
    for i, x in enumerate(ch):
        far = i and (x["c"] != ch[i - 1]["c"] or (x.get("o") or 0) - (ch[i - 1].get("oe") or 0) > 1)
        if far and len(cur) >= n or len(cur) >= n * 1.6:
            out.append(cur)
            cur = []
        elif far:
            cur.append("")
        cur.append(x["text"])
    return out + [cur] if cur else out


def make(job_path, say=lambda m: None, alive=lambda: True, missing=False):
    """→ {n, use}。missing：只補沒有英文的那幾行，不動斷行"""
    import brain
    from concurrent.futures import ThreadPoolExecutor
    brain.need()
    ch, ctx = lines(job_path)
    ch = [x for x in ch if not x["hide"]]
    use = {"in": 0, "out": 0, "sec": 0}

    def add(u):
        use.update({k: use[k] + (u.get(k) or 0) for k in use})
    if not ch:
        raise ValueError("還沒有字幕")
    if missing:
        L = [x for x in ch if not x.get("en")]
        if not L:
            return {"n": 0, "use": use}
        say(f"Claude 正在補 {len(L)} 行英文…")
        got, u = _ask(ctx["job"], "\n".join(x["text"] for x in L), ctx["kind"], "英文字幕：補缺的", "這次只要翻譯：每一行的斷行照舊，一行對一行。\n")
        add(u)
        by = {norm(a): b for a, b in got if b}
        n = apply(job_path, None, only=[(x["w0"], x["text"], by[norm(x["text"])]) for x in L if by.get(norm(x["text"]))])
        return {"n": n, "use": use}
    G = _groups(ch)
    say("Claude 正在順字幕、翻英文…")

    def one(g):
        t = "\n".join(g)
        for k in range(2):
            L, u = _ask(ctx["job"], t, ctx["kind"], "字幕順一遍、英文字幕", "" if not k else "上一次的中文跟原文不一樣。這次中文請原封不動。\n")
            add(u)
            if difflib.SequenceMatcher(None, norm("".join(a for a, _ in L)), norm(t), autojunk=False).ratio() > .985:
                return L
        raise ValueError("Claude 改到中文的字，先不動你的字幕，請再按一次")
    with ThreadPoolExecutor(3) as ex:
        L = [x for r in ex.map(one, G) for x in r]
    if not alive():
        return None
    import claude_pack as CP
    CP.backup(_work(job_path), "字幕順一遍、英文字幕")
    return {"n": apply(job_path, L), "use": use}


def set_line(job_path, w0, en):
    """自己改一行英文（空的就是這行不要）"""
    ch, _ = lines(job_path)
    x = next((x for x in ch if x["w0"] == w0), None)
    if x:
        ov = ST._read(_path(job_path), {})
        ov.setdefault("_en", {})[w0] = {"zh": x["text"], "en": en.strip()[:160]}
        ST._write(_path(job_path), ov)


def show(job_path, on):
    ov = ST._read(_path(job_path), {})
    ov["_en_on"] = bool(on)
    ST._write(_path(job_path), ov)
