# -*- coding: utf-8 -*-
"""Claude 的耳朵。原本的逐字稿會漏字（聲音小、停頓多的地方整段不見），Claude 又只看得到字，所以會說「聽不到」。
listen：把指定的那幾秒重新聽一次（用兩種聽法，加上提示的名稱）→ 字、時間、哪裡有人聲。cut_audio：聽成品的某一段，確認真的有聲音。
write：把那幾秒的逐字稿換成對的，之後字幕、粗剪都用新的。holes：剛匯入時自動補聽漏掉的地方。"""
import hashlib
import os
import re
import subprocess
import sys
import wave

import studio as ST

BASE = os.path.dirname(os.path.abspath(__file__))
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SR = 16000


def _pcm(work, c, s, e):
    """原片某一段的聲音（16k 單聲道）"""
    import numpy as np
    with wave.open(os.path.join(work, f"clip{c}.wav"), "rb") as w:
        n = w.getnframes()
        a, b = max(0, int(s * SR)), min(n, int(e * SR))
        w.setpos(min(a, n))
        return np.frombuffer(w.readframes(max(0, b - a)), "<i2").copy()


def voiced(x, gap=.35, least=.2):
    """有聲音的地方 → [(起, 迄)]，單位秒"""
    import numpy as np
    k = SR // 50
    if len(x) < k * 5:
        return []
    r = np.sqrt((x[:len(x) // k * k].reshape(-1, k).astype(np.float32) ** 2).mean(1))
    thr = max(60.0, float(np.percentile(r, 15)) * 2.2, float(np.percentile(r, 95)) * .08)
    out = []
    for i in np.flatnonzero(r > thr):
        t = i / 50
        if out and t - out[-1][1] <= gap:
            out[-1][1] = t + .02
        else:
            out.append([t, t + .02])
    return [(round(a, 2), round(b, 2)) for a, b in out if b - a >= least]


JUNK = re.compile(r"謝謝(觀看|收看|大家)|字幕|訂閱|點讚|明鏡|作詞|詞・|編曲")


def _hear(model, x, hint=""):
    """→ [(聽法, [{s, e, t, p}])]。temperature 一定要 0：預設會在不確定時亂猜，整段編出沒講過的字（用真的聲音比過）"""
    import numpy as np
    import opencc
    cc = opencc.OpenCC("s2tw")
    f = x.astype(np.float32) / 32768
    top = float(np.abs(f).max()) if len(f) else 0
    f = f * min(8.0, .9 / top) if top > .003 else f              # 小聲的先放大

    def go(a, b, prompt, vad):
        a = max(0.0, a)
        y = f[int(a * SR):int(b * SR)]
        if len(y) < SR * .2:
            return []
        seg, _ = model.transcribe(y, language="zh", word_timestamps=True, beam_size=5, temperature=0.0, condition_on_previous_text=False, compression_ratio_threshold=None, log_prob_threshold=None, no_speech_threshold=None,
                                  max_new_tokens=min(220, int(12 + 9 * len(y) / SR)), initial_prompt=prompt, **(dict(vad_filter=True, vad_parameters={"threshold": .25, "min_silence_duration_ms": 600, "speech_pad_ms": 300}) if vad else {}))
        out = []
        for s in seg:
            t = re.sub(r"\W", "", s.text)
            if s.avg_logprob < -.95 or JUNK.search(s.text) or len(t) > 11 and len(set(t)) / len(t) < .3:      # 沒把握、雜音硬聽成的、一直重複的
                continue
            out += [{"s": round(a + w.start, 2), "e": round(a + w.end, 2), "t": cc.convert(w.word.strip()), "p": round(float(w.probability), 2)} for w in s.words or [] if w.word.strip()]
        return out
    n, line = len(f) / SR, "以下是台灣繁體中文的句子。"
    V = [(a - .3, b + .4) for a, b in voiced(x, .8)]
    rows = [("聽法一", go(0, n, line, True)), ("聽法二", [w for a, b in V for w in go(a, b, None, False)])]
    if hint:
        rows.append(("提示名稱再聽（名稱寫法比較準，但提示的詞可能被硬塞進去，要跟前兩種對照）", [w for a, b in V for w in go(a, b, line + "會出現：" + hint + "。", False)]))
    return rows


def _run(work, x, hint):
    """另外開一個程式聽，聽完顯示記憶體就還回去。聽過的不重聽"""
    d = os.path.join(work, "ears")
    os.makedirs(d, exist_ok=True)
    k = "2" + hashlib.md5(x.tobytes() + hint.encode()).hexdigest()[:13]
    out = os.path.join(d, k + ".json")
    if not os.path.exists(out):
        wav = os.path.join(d, k + ".wav")
        with wave.open(wav, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(x.tobytes())
        try:
            import ai_tools
            ai_tools.free_ollama()
        except Exception:  # noqa: BLE001
            pass
        r = subprocess.run([sys.executable, os.path.join(BASE, "ears.py"), "hear", wav, out, hint], cwd=BASE, stdin=subprocess.DEVNULL, capture_output=True, timeout=600, creationflags=NOWIN, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        try:
            os.remove(wav)
        except OSError:
            pass
        if not os.path.exists(out):
            raise RuntimeError("沒有聽成功：" + (r.stderr or b"").decode("utf-8", "replace")[-200:])
    return [(a, b) for a, b in ST._read(out, [])]


def _hint(more=""):
    import roughcut
    try:
        L = roughcut.known_terms()[:40]
    except Exception:  # noqa: BLE001
        L = []
    return "、".join(dict.fromkeys([t for t in re.split(r"[、,，;；\s]+", more or "") if t] + L))[:400]


def listen(work, clip, s, e, more=""):
    """→ {rows: [(聽法, 字)], voice}，時間都是那一支原片的秒數"""
    s, e = max(0.0, float(s)), float(e)
    if e - s < .3:
        raise RuntimeError("時間太短")
    e = min(e, s + 90)
    x = _pcm(work, clip, s, e)
    if not len(x):
        return {"rows": [], "voice": []}
    return {"rows": [(n, [{**w, "s": round(w["s"] + s, 2), "e": round(w["e"] + s, 2)} for w in L]) for n, L in _run(work, x, _hint(more) if more else "")], "voice": [(round(a + s, 2), round(b + s, 2)) for a, b in voiced(x)]}


def cut_audio(work, spans, mute, a, b, more=""):
    """成品的 a～b 秒聽起來是什麼（只有原片的人聲，沒有音樂和音效）"""
    import numpy as np
    import reel
    q, at, L = reel.ranges(spans, mute), 0.0, []
    for c, s, e in spans:
        lo, hi = max(a, at), min(b, at + e - s)
        if hi - lo > .02:
            x = _pcm(work, c, s + lo - at, s + hi - at)
            L.append(np.zeros_like(x) if any(u - .05 <= lo < v - .05 for u, v in q) else x)
        at += e - s
    x = np.concatenate(L) if L else np.zeros(0, np.int16)
    if not len(x) or not np.abs(x).max():
        return {"rows": [], "voice": []}
    return {"rows": [(n, [{**w, "s": round(w["s"] + a, 2), "e": round(w["e"] + a, 2)} for w in W]) for n, W in _run(work, x, _hint(more) if more else "")], "voice": [(round(u + a, 2), round(v + a, 2)) for u, v in voiced(x)]}


def say(r):
    """給 Claude 看的樣子：每一句前面是開始的秒數"""
    out = []
    for n, L in r["rows"]:
        t, last = "", None
        for w in L:
            if last is None or w["s"] - last > .45:
                t += f"\n  [{w['s']:.1f}] "
            t += w["t"] + ("(?)" if w["p"] < .35 else "")
            last = w["e"]
        out.append(f"{n}：{t or '沒有聽到話'}")
    return "\n".join(out) + "\n有聲音的時間：" + ("、".join(f"{a:.1f}～{b:.1f}" for a, b in r["voice"]) or "都沒有") + "\n(?) 是聽得不確定。幾種聽法和畫面、前後文、專有名詞對照著判斷，還是不確定就跟使用者確認，不要編。"


# ------------------------------------------------------------------ 改逐字稿
def _tokens(text):
    text = re.sub(r"\s+", " ", text).strip()
    try:
        import jieba
        L = [t for t in jieba.cut(text) if t.strip()]
    except Exception:  # noqa: BLE001
        L = re.findall(r"[A-Za-z0-9.,%]+|[^\sA-Za-z0-9]", text)
    out = []
    for t in L:                                                  # 標點黏在前一個字後面
        if out and not re.search(r"\w", t):
            out[-1] += t
        else:
            out.append(t)
    return out


def place(text, words, voice, s, e):
    """把正確的字配上時間：照剛才聽到的字的時間，比例對過去"""
    tk = _tokens(text)
    base = [(w["s"], w["e"]) for w in words if s - .05 <= w["s"] and w["e"] <= e + .05 and w["e"] > w["s"]] or [(max(s, a), min(e, b)) for a, b in voice if min(e, b) > max(s, a)] or [(s, e)]
    total = sum(b - a for a, b in base)
    size = [max(1, len(re.sub(r"\W", "", t))) for t in tk]

    def at(x):
        for a, b in base:
            if x <= b - a + 1e-6:
                return a + x
            x -= b - a
        return base[-1][1]
    out, n = [], 0
    for t, k in zip(tk, size):
        a, b = at(total * n / sum(size) + 1e-4), at(total * (n + k) / sum(size))
        out.append({"s": round(a, 3), "e": round(max(a + .04, min(b, a + .28 * k + .15)), 3), "t": t, "p": 1.0})
        n += k
    return out


def write(job_path, clip, s, e, text, more="", keep=False):
    """clip（從 0 算）的 s～e 秒，逐字稿換成 text（空的就是那裡沒有話）→ (新的句子編號, 有沒有在影片裡)"""
    import proofread as PR
    import reel
    import roughcut as RC
    work = os.path.join(os.path.dirname(os.path.abspath(job_path)), "work")
    P, ep = ST._read(os.path.join(work, "phrases.json"), []), os.path.join(work, "edl_final.json")
    edl = ST._read(ep, {})
    ST0 = edl.get("state") or {}
    status, wk = ST0.get("status") or {}, ST0.get("wkeep") or {}
    on, corr = set(edl.get("seq_on") or []), PR.load_corr(work)
    fixes = PR.merged(corr)
    hit, stay = [], []
    for p in P:
        (hit if p["c"] == clip and any(min(e, max(w["e"], w["s"] + .02)) - max(s, w["s"]) > 0 and s <= (w["s"] + w["e"]) / 2 <= e for w in p["words"]) else stay).append(p)
    W, kept = [], 0                                              # 這些句子裡、範圍外的字照舊
    for p in hit:
        k = wk.get(str(p["id"])) or p.get("wkeep") or [1] * len(p["words"])
        live = status.get(str(p["id"]), p["status"]) == "K"
        for i, w in enumerate(p["words"]):
            q = live and bool(k[i])
            if s <= (w["s"] + w["e"]) / 2 <= e:
                kept += q
            else:
                W.append(({**w, "t": fixes.get(str(p["id"]), {}).get(str(i), w["t"])}, q, f"{p['id']}:{i}" in on))
    new = []
    if text.strip():
        h = listen(work, clip, s, e, more)
        import difflib
        best = max((L for _, L in h["rows"]), key=lambda L: difflib.SequenceMatcher(None, "".join(w["t"] for w in L), text).ratio(), default=[])
        new = [{"c": clip, **w} for w in place(text, best, h["voice"], s, e)]
    seq, mute = edl.get("seq") or [], edl.get("mute") or []
    inside = lambda w: any(c == clip and a <= (w["s"] + w["e"]) / 2 < b and not reel.ranges([[c, a, b]], mute) for c, a, b in seq)  # noqa: E731
    W += [(w, inside(w) if seq else keep or bool(kept) or not hit, seq and inside(w)) for w in new]
    W.sort(key=lambda x: x[0]["s"])
    nid, ids, groups = max((p["id"] for p in P), default=-1) + 1, [], []
    for x in W:
        w = x[0]
        if groups and (w["s"] - groups[-1][-1][0]["e"] > RC.PHRASE_GAP * 1.5 or re.search(r"[。！？!?]$", groups[-1][-1][0]["t"])):
            groups.append([x])
        elif groups:
            groups[-1].append(x)
        else:
            groups.append([x])
    old = {str(p["id"]) for p in hit}
    on = {x for x in on if x.split(":")[0] not in old}
    status, wk = {k: v for k, v in status.items() if k not in old}, {k: v for k, v in wk.items() if k not in old}
    for g in groups:
        ws, k = [x[0] for x in g], [int(bool(x[1])) for x in g]
        stay.append({"id": nid, "c": clip, "s": ws[0]["s"], "e": ws[-1]["e"], "words": ws, "text": "".join(w["t"] for w in ws), "status": "K" if any(k) else "D", "why": "重新聽過", "wkeep": [True] * len(ws)})
        status[str(nid)] = "K" if any(k) else "D"
        if any(k) and not all(k):
            wk[str(nid)] = k
        on |= {f"{nid}:{i}" for i, x in enumerate(g) if x[2]}
        ids.append(nid)
        nid += 1
    stay.sort(key=lambda p: (p["c"], p["s"]))
    for n in ("memory", "glossary", "ai", "manual"):             # 舊句子的改字已經寫進去了
        if isinstance(corr.get(n), dict):
            corr[n] = {k: v for k, v in corr[n].items() if k not in old}
    PR.save_corr(work, corr)
    ia = {}
    for k, v in (edl.get("insert_after") or {}).items():
        ia.setdefault(str(ids[-1]) if k in old and ids else k, []).extend(y for i in v for y in (ids if str(i) in old and str(i) == sorted(old)[0] else [i] if str(i) not in old else []))
    ST._write(os.path.join(work, "phrases.json"), stay)
    ST._write(ep, {**edl, "_saved_by": "claude", "state": {"status": status, "wkeep": wk}, "insert_after": ia, **({"seq_on": sorted(on)} if seq else {})})
    return ids, any(x[1] for x in W if x[0] in new)


# ------------------------------------------------------------------ 剛匯入：補聽漏掉的
def _ok(L):
    """重聽的結果能不能信：不是雜音被硬聽成字"""
    t = "".join(w["t"] for w in L)
    t0 = re.sub(r"\W", "", t)
    if len(t0) < 4 or sum(w["p"] for w in L) / len(L) < .5 or JUNK.search(t):
        return False
    return len(set(t0)) / len(t0) > .3


def holes(words, clips, work, model):
    """有人聲卻沒什麼字的地方再聽一次 → 補了幾處。words 直接改"""
    n = 0
    for c in range(len(clips)):
        if not os.path.exists(os.path.join(work, f"clip{c}.wav")):
            continue
        x = _pcm(work, c, 0, 1e9)
        V, G = voiced(x, .6, .4), []
        for a, b in V:
            if G and a - G[-1][1] < 1.2 and b - G[-1][0] < 25:
                G[-1][1] = b
            else:
                G.append([a, b])
        for a, b in G:
            got = [w for w in words if w["c"] == c and a - .2 <= (w["s"] + w["e"]) / 2 <= b + .2]
            chars = len(re.sub(r"\W", "", "".join(w["t"] for w in got)))
            if b - a < 2.5 or chars / (b - a) > 1.6 or n >= 40:
                continue
            best = max((L for _, L in _hear(model, x[int(max(0, a - .2) * SR):int((b + .3) * SR)])), key=lambda L: len("".join(w["t"] for w in L)) if L and _ok(L) else 0, default=[])
            if not best or not _ok(best) or len(re.sub(r"\W", "", "".join(w["t"] for w in best))) < chars * 1.5 + 3:
                continue
            words[:] = [w for w in words if not any(w is g for g in got)] + [{"c": c, "s": round(w["s"] + max(0, a - .2), 3), "e": round(w["e"] + max(0, a - .2), 3), "t": w["t"], "p": w["p"]} for w in best]
            n += 1
    words.sort(key=lambda w: (w["c"], w["s"]))
    return n


if __name__ == "__main__" and sys.argv[1:2] == ["hear"]:
    import numpy as np_
    import roughcut as RC_
    with wave.open(sys.argv[2], "rb") as w_:
        x_ = np_.frombuffer(w_.readframes(w_.getnframes()), "<i2").copy()
    ST._write(sys.argv[3], _hear(RC_.load_model(), x_, sys.argv[4] if len(sys.argv) > 4 else ""))
