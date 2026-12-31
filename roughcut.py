"""VideoAI rough cut: transcribe -> auto-edit (pauses, restarts, stutters) -> wait for review -> render.

usage: python roughcut.py <project_dir> <source_dir_or_file> [<more sources> ...]
project_dir/work/   transcript + review files      project_dir/output/  rough cut + srt
"""
import difflib
import glob
import json
import os
import re
import shutil
import site
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = os.path.dirname(os.path.abspath(__file__))
FF, FP = shutil.which("ffmpeg"), shutil.which("ffprobe")
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".m4v", ".mts"}
HW = []

# ---- tunables -------------------------------------------------------------
PHRASE_GAP = 0.30      # word gap (s) that splits phrases
CUT_GAP = 0.40         # pauses longer than this are removed
PAD_IN, PAD_OUT = 0.10, 0.14
SNAP = 0.08            # snap cut points to the quietest 10ms within +-SNAP
TIGHT_KEEP = 0.07      # silence kept on each side of a tightened pause
MERGE_GAP = 0.06
FILLERS = {"嗯", "呃", "啊", "欸", "誒", "噢", "喔", "哦", "唉", "額", "蛤", "恩"}
RETAKE_CUES = ["重來", "再來一次", "重講", "剛剛那個不要", "剛剛那段不要", "等一下我重", "NG", "卡卡卡"]
PROMPT = "以下是台灣中文的影片口白，內容是一番賞與公仔的介紹。"


def sh(cmd):
    return subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def probe(p):
    j = json.loads(sh([FP, "-v", "error", "-show_format", "-show_streams", "-of", "json", p]).stdout or "{}")
    v = next((s for s in j.get("streams", []) if s.get("codec_type") == "video"), {})
    n, d = (v.get("avg_frame_rate") or "30/1").split("/")
    # 手機直拿橫拿是寫在「旋轉」裡，畫面本身沒有轉。寬高一律用轉好之後的，不然躺著的影片會被當成直式
    rot = next((round(float(x["rotation"])) for x in v.get("side_data_list") or [] if x.get("rotation") is not None), 0) % 360
    w, h = v.get("width"), v.get("height")
    if rot in (90, 270):
        w, h = h, w
    return {"duration": float(j["format"]["duration"]), "w": w, "h": h,
            "fps": round(float(n) / float(d or 1), 3), "codec": v.get("codec_name"), "rot": rot, "hdr": v.get("color_transfer") == "arib-std-b67"}


def fix_rot(clips, work):
    """舊專案沒記旋轉：補上，寬高不對的改好，工作檔重做。→ 改了幾支"""
    def look(c):
        try:
            return probe(c["path"]) if "rot" not in c and os.path.exists(c["path"]) else None
        except (KeyError, ValueError, OSError):
            return None
    if all("rot" in c for c in clips):
        return 0
    with ThreadPoolExecutor(6) as ex:
        got = list(ex.map(look, clips))
    n = [i for i, q in enumerate(got) if q and q["rot"]]
    for f_ in [f"proxy_c{i}.mp4" for i in n] + (["proxy.json"] if n else []):
        try:
            os.remove(os.path.join(work, f_))
        except OSError:
            pass
    for c, q in zip(clips, got):
        if q:
            c.update({k: q[k] for k in ("rot", "w", "h")})
    p = os.path.join(work, "clips.json")
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(clips, f, ensure_ascii=False, indent=1)
    os.replace(p + ".tmp", p)
    return len(n)


_STATUS = {"work": None, "data": {}}
_SLOCK = __import__("threading").Lock()


def status(**kw):
    """progress for the workbench (work/status.json)."""
    if not _STATUS["work"]:
        return
    with _SLOCK:
        _STATUS["data"].update(kw, t=time.time())
        p = os.path.join(_STATUS["work"], "status.json")
        try:
            with open(p + ".tmp", "w", encoding="utf-8") as f:
                json.dump(_STATUS["data"], f, ensure_ascii=False)
            os.replace(p + ".tmp", p)
        except OSError:
            pass


def norm(t):
    return re.sub(r"[\s，。、！？!?,.…~～「」『』：:；;\"'()（）-]", "", t)


# ---- 1. transcribe ---------------------------------------------------------
def load_model():
    for sp in site.getsitepackages():
        for d in glob.glob(os.path.join(sp, "nvidia", "*", "bin")):
            os.add_dll_directory(d)
            os.environ["PATH"] = d + os.pathsep + os.environ["PATH"]
    from faster_whisper import WhisperModel
    mp = os.path.join(BASE, "models", "large-v3-turbo")
    try:
        return WhisperModel(mp, device="cuda", compute_type="float16")
    except Exception:  # noqa: BLE001
        return WhisperModel(mp, device="cpu", compute_type="int8")


def known_terms():
    """correct spellings to bias recognition: words the user fixed before + brand keywords/names."""
    terms = []
    try:
        import proofread
        terms += proofread.read_glossary() + proofread.memory_terms()
    except Exception:  # noqa: BLE001
        pass
    for bj in glob.glob(os.path.join(BASE, "brands", "*", "brand.json")):
        try:
            b = json.load(open(bj, encoding="utf-8"))
            terms += [k for k in b.get("keywords") or [] if len(k) >= 2] + [p.get("name", "") for p in b.get("people") or []]
        except (OSError, ValueError):
            pass
    seen, out = set(), []
    for t in terms:
        if t and t not in seen and t != "品牌名稱":
            seen.add(t)
            out.append(t)
    return out


def transcribe(clips, work):
    out = os.path.join(work, "words.json")
    if os.path.exists(out):
        return json.load(open(out, encoding="utf-8"))
    import opencc
    cc = opencc.OpenCC("s2tw")
    status(stage="asr", pct=0, msg="載入語音模型…")
    model = load_model()
    data = []
    total = sum(c["duration"] for c in clips) or 1
    done_before = 0.0
    for ci, c in enumerate(clips):
        wav = os.path.join(work, f"clip{ci}.wav")
        if not os.path.exists(wav):
            status(stage="asr", pct=round(100 * done_before / total), msg=f"擷取聲音 {ci + 1}/{len(clips)}")
            sh([FF, "-y", "-loglevel", "error", "-i", c["path"], "-vn", "-ac", "1", "-ar", "16000", wav])
        print(f"  語音辨識第 {ci + 1}/{len(clips)} 段（{c['duration'] / 60:.1f} 分鐘）…", flush=True)
        terms = known_terms()
        prompt = PROMPT + (("常出現的詞：" + "、".join(terms[:40]) + "。") if terms else "")
        kw = dict(language="zh", word_timestamps=True, vad_filter=True,
                  vad_parameters={"min_silence_duration_ms": 300},
                  condition_on_previous_text=False, initial_prompt=prompt)
        try:
            segs, _ = model.transcribe(wav, hotwords=" ".join(terms[:60]) or None, **kw)
        except TypeError:                      # older faster-whisper without hotwords
            segs, _ = model.transcribe(wav, **kw)
        for s in segs:
            status(stage="asr", pct=round(100 * (done_before + min(s.end, c["duration"])) / total),
                   msg=f"語音辨識 {ci + 1}/{len(clips)}")
            for w in s.words or []:
                t = cc.convert(w.word.strip())
                if t:
                    data.append({"c": ci, "s": round(w.start, 3), "e": round(w.end, 3), "t": t,
                                 "p": round(w.probability, 2)})
        done_before += c["duration"]
    try:                                                         # 有人聲卻沒字的地方，換個聽法再聽一次
        import ears
        status(stage="asr", pct=100, msg="補聽漏掉的地方…")
        n = ears.holes(data, clips, work, model)
        if n:
            print(f"  補聽了 {n} 處漏掉的話", flush=True)
    except Exception as e:  # noqa: BLE001
        print("  補聽略過：", repr(e), flush=True)
    json.dump(data, open(out, "w", encoding="utf-8"), ensure_ascii=False)
    return data


def fix_times(words, work):
    """語音辨識偶爾把一整句擠在零點幾秒裡，真正的聲音算到前一個字頭上（剪掉那個字，整句就沒聲音）。看音量把時間攤回去。→ 修了幾處"""
    n, i = 0, 1
    while i < len(words):
        j = i
        while j < len(words) and words[j]["c"] == words[i]["c"] and words[j]["e"] - words[j]["s"] <= 0.07 and words[j]["s"] - words[j - 1]["e"] < 0.1:
            j += 1
        p, run = words[i - 1], words[i:j]
        if len(run) < 3 or p["c"] != run[0]["c"] or p["e"] - p["s"] < 1.0 or run[-1]["e"] - run[0]["s"] > 0.12 * len(run):
            i = max(j, i + 1)
            continue
        i = j
        wav = os.path.join(work, f"clip{p['c']}.wav")
        rms = load_rms(wav) if os.path.exists(wav) else None
        if rms is None:
            continue
        end = run[-1]["e"]
        hole = next(((a, b) for a, b in silence_runs(rms) if a > p["s"] + 0.05 and b < end - 0.1 * len(run)), None)      # 前一個字講完後的第一個停頓
        if not hole:
            continue
        a, room = hole[1], end - hole[1]
        if room > 0.6 * sum(len(re.sub(r"\W", "", w["t"])) or 1 for w in run) + 1:       # 空太多，不像是這句
            continue
        p["e"] = round(hole[0], 3)
        size = [len(re.sub(r"\W", "", w["t"])) or 1 for w in run]
        t, unit = a, room / sum(size)
        for w, k in zip(run, size):
            w["s"], w["e"] = round(t, 3), round(t + unit * k, 3)
            t += unit * k
        n += 1
    return n


def fix_phrases(work):
    """已經辨識好的專案也修一次（打開剪輯器和輸出時）"""
    path = os.path.join(work, "phrases.json")
    ph = json.load(open(path, encoding="utf-8"))
    try:
        words = [w for p in ph for w in p["words"]]
        if fix_times(words, work):
            for p in ph:
                p["s"], p["e"] = p["words"][0]["s"], p["words"][-1]["e"]
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(ph, f, ensure_ascii=False)
            os.replace(tmp, path)
    except Exception as e:  # noqa: BLE001
        print("字的時間沒有校正：", e, flush=True)
    return ph


# ---- 2. auto edit ----------------------------------------------------------
def build_phrases(words):
    phrases, cur = [], []
    for w in words:
        if cur and (w["c"] != cur[-1]["c"] or w["s"] - cur[-1]["e"] > PHRASE_GAP
                    or re.search(r"[。！？!?]$", cur[-1]["t"])):
            phrases.append(cur)
            cur = []
        cur.append(w)
    if cur:
        phrases.append(cur)
    return [{"id": i, "c": p[0]["c"], "s": p[0]["s"], "e": p[-1]["e"], "words": p,
             "text": "".join(w["t"] for w in p)} for i, p in enumerate(phrases)]


def drop_stutters(ph):
    """remove back-to-back repeated 1-3 word n-grams inside a phrase (e.g. 這個這個 -> 這個)."""
    ws, keep = ph["words"], [True] * len(ph["words"])
    for n in (3, 2, 1):
        i = 0
        while i + 2 * n <= len(ws):
            a = norm("".join(w["t"] for w in ws[i:i + n]))
            b = norm("".join(w["t"] for w in ws[i + n:i + 2 * n]))
            if a and a == b and len(a) >= 2 and all(keep[i:i + 2 * n]):
                for k in range(i, i + n):
                    keep[k] = False
                i += n
            else:
                i += 1
    return keep


def auto_edit(phrases):
    try:
        import learn
        rules = learn.load_rules()
    except Exception:  # noqa: BLE001
        rules = {}
    fillers = FILLERS | set(rules.get("extra_fillers", []))
    cues = RETAKE_CUES + rules.get("retake_cues", [])
    start_fillers = set(rules.get("start_fillers", []))
    repeat_ratio = rules.get("repeat_ratio", 0.65)
    for p in phrases:
        p["status"], p["why"] = "K", ""
        t = norm(p["text"])
        if not t or all(ch in fillers for ch in t) or t in fillers:
            p["status"], p["why"] = "D", "filler"
        elif any(cue in p["text"] for cue in cues):
            p["status"], p["why"] = "D", "retake-cue"
        p["wkeep"] = drop_stutters(p)
        if not all(p["wkeep"]):
            p["why"] = (p["why"] + " stutter").strip()
        if len(p["words"]) > 1 and norm(p["words"][0]["t"]) in start_fillers and p["status"] == "K":
            p["wkeep"][0] = False
            p["why"] = (p["why"] + " learned").strip()
    # restarts / repeated takes: keep the LAST complete version
    for i, p in enumerate(phrases):
        if p["status"] == "D":
            continue
        a = norm(p["text"])
        if len(a) < 3:
            continue
        for q in phrases[i + 1:i + 5]:
            if q["c"] != p["c"] or q["s"] - p["e"] > 20:
                break
            b = norm(q["text"])
            if not b:
                continue
            ratio = difflib.SequenceMatcher(None, a, b).ratio()
            prefix = len(a) >= 3 and b.startswith(a[: max(3, int(len(a) * 0.6))]) and len(b) >= len(a) * 0.8
            if ratio >= repeat_ratio or prefix:
                p["status"], p["why"] = "D", f"repeat->#{q['id']}"
                break
    # flag low-confidence phrases for review
    for p in phrases:
        lowp = sum(w["p"] < 0.4 for w in p["words"]) / max(len(p["words"]), 1)
        p["flag"] = "?" if lowp > 0.4 else ""
    return phrases


def apply_edl(phrases, edl):
    """apply review/editor decisions. 'state' (written by the transcript editor) is a full override."""
    byid = {p["id"]: p for p in phrases}
    st = edl.get("state")
    if st:
        for i, v in st.get("status", {}).items():
            if int(i) in byid:
                byid[int(i)]["status"] = v
                if v == "D" and not byid[int(i)]["why"]:
                    byid[int(i)]["why"] = "editor"
        for i, wk in st.get("wkeep", {}).items():
            p = byid.get(int(i))
            if p and len(wk) == len(p["words"]):
                p["wkeep"] = [bool(x) for x in wk]
        return phrases
    for i in edl.get("drop", []):
        byid[i]["status"], byid[i]["why"] = "D", "review"
    for i in edl.get("keep", []):
        byid[i]["status"] = "K"
    for i, idx in edl.get("drop_words", {}).items():
        for k in idx:
            byid[int(i)]["wkeep"][k] = False
    return phrases


def write_review(phrases, work):
    with open(os.path.join(work, "review.txt"), "w", encoding="utf-8") as f:
        f.write("# id status(K keep/D drop) clip start-end | text | reason   (? = low confidence)\n")
        for p in phrases:
            txt = "".join(w["t"] if k else f"[{w['t']}]" for w, k in zip(p["words"], p["wkeep"]))
            f.write(f"{p['id']} {p['status']}{p['flag']} c{p['c']} {p['s']:.1f}-{p['e']:.1f} | {txt} | {p['why']}\n")


# ---- 3. spans + render -----------------------------------------------------
_RMS = {}


def load_rms(wav):
    if wav in _RMS:
        return _RMS[wav]
    _RMS[wav] = _load_rms(wav)
    return _RMS[wav]


def _load_rms(wav):
    import numpy as np
    r = subprocess.run([FF, "-loglevel", "error", "-i", wav, "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                       capture_output=True)
    a = np.frombuffer(r.stdout, np.int16).astype(np.float32)
    n = len(a) // 160
    return np.sqrt((a[: n * 160].reshape(n, 160) ** 2).mean(1))  # 10 ms frames


def snap(rms, t, lo, hi):
    a, b = max(int((t - SNAP) * 100), int(lo * 100)), min(int((t + SNAP) * 100), int(hi * 100))
    a = max(a, 0)                       # speech from the very first frame: never look before 0
    if rms is None or b <= a or b > len(rms):
        return max(t, 0.0)
    return (a + int(rms[a:b].argmin())) / 100.0


def build_spans(phrases, clips, work, insert_after=None):
    """spans in output order. insert_after = {anchor_id: [ids to move right after anchor]}"""
    insert_after = {int(k): v for k, v in (insert_after or {}).items()}
    moved = {i for v in insert_after.values() for i in v}
    byid = {p["id"]: p for p in phrases}
    order = []
    for p in phrases:
        if p["id"] in moved:
            continue
        order.append(p)
        order += [byid[i] for i in insert_after.get(p["id"], [])]
    import bisect
    # every word that will NOT be played (deleted words + words of deleted sentences), per clip
    dele = {}
    for p in phrases:
        for w, k in zip(p["words"], p["wkeep"]):
            if p["status"] != "K" or not k:
                dele.setdefault(w["c"], []).append((w["s"], w["e"]))
    for c in dele:
        dele[c].sort()
    d_starts = {c: [x[0] for x in v] for c, v in dele.items()}

    def limits(w):
        """a kept word may not reach into a neighbouring deleted word."""
        c, lo, hi = w["c"], 0.0, 1e9
        v = dele.get(c, [])
        i = bisect.bisect_left(d_starts.get(c, []), w["s"])
        for x in v[max(0, i - 3):i]:                 # deleted words starting before this word
            if x[1] <= w["e"]:
                lo = max(lo, min(x[1], w["s"]))
        for x in v[i:i + 3]:                         # deleted words starting after this word
            if x[0] >= w["s"]:
                hi = min(hi, max(x[0], w["e"]))
        return lo, hi

    rms_cache = {}

    def voiced(c, a, b):
        """speech the recogniser didn't time-stamp (often long numbers like 三萬六千五百) — don't cut it."""
        if b - a <= 0:
            return False
        if c not in rms_cache:
            rms_cache[c] = load_rms(os.path.join(work, f"clip{c}.wav"))
        r = rms_cache[c]
        if r is None or not len(r):
            return False
        import numpy as np
        if "_loud" not in rms_cache:
            rms_cache["_loud"] = {}
        if c not in rms_cache["_loud"]:
            rms_cache["_loud"][c] = float(np.percentile(r, 90))
        seg = r[int(a * 100):int(b * 100)]
        return int((seg > 0.3 * rms_cache["_loud"][c]).sum()) >= 8

    spans = []                                       # [clip, start, end, lo, hi]
    brk = True
    for p in order:
        for w, k in zip(p["words"], p["wkeep"]):
            if p["status"] != "K" or not k:
                brk = True                           # never bridge over a deleted word
                continue
            lo, hi = limits(w)
            s, e = max(w["s"] - PAD_IN, lo), min(w["e"] + PAD_OUT, hi)
            last = spans[-1] if spans else None
            same = last is not None and last[0] == w["c"] and s >= last[1] - 0.01
            if same and not brk and (s - last[2] <= CUT_GAP or (s - last[2] <= 2.5 and voiced(w["c"], last[2], s))):
                last[2], last[4] = max(last[2], e), hi        # neighbouring kept words (or un-timed speech between): one piece
            elif same and s < last[2]:
                last[2], last[4] = max(last[2], e), hi        # overlapping timestamps: never split/replay
            else:
                spans.append([w["c"], s, e, lo, hi])
            brk = False
    out = []
    for c, s, e, lo, hi in spans:
        if c not in rms_cache:
            rms_cache[c] = load_rms(os.path.join(work, f"clip{c}.wav"))
        dur = clips[c]["duration"]
        s = max(0.0, lo, snap(rms_cache[c], s, s - SNAP, s + 0.04))
        e = min(dur, hi, snap(rms_cache[c], e, e - 0.04, e + SNAP))
        if out and out[-1][0] == c and out[-1][1] - 0.01 <= s < out[-1][2]:
            s = out[-1][2]  # never play the same audio twice
        if e - s > 0.12:
            out.append([c, round(s, 3), round(e, 3)])
    return out


def silence_runs(rms, min_len=0.30):
    import numpy as np
    floor, loud = np.percentile(rms, 10), np.percentile(rms, 90)
    if loud <= max(floor, 1.0) * 4:      # no real quiet parts (music bed, constant noise) -> don't cut
        return []
    thr = min(max(floor * 3.0, loud * 0.06), loud * 0.35)
    q = rms < thr
    runs, i, n = [], 0, len(q)
    while i < n:
        if q[i]:
            j = i
            while j < n and q[j]:
                j += 1
            if (j - i) / 100 >= min_len:
                runs.append((i / 100, j / 100))
            i = j
        else:
            i += 1
    return runs


def tighten(spans, work, keep=TIGHT_KEEP):
    """cut every pause > 0.30 s inside/at the edges of spans down to ~2*keep, using the real waveform."""
    import bisect
    cache = {}
    out = []
    for c, s, e in spans:
        if c not in cache:
            r = silence_runs(load_rms(os.path.join(work, f"clip{c}.wav")))
            cache[c] = (r, [a for a, _ in r])
        runs, starts = cache[c]
        pieces, cur = [], s
        k = max(bisect.bisect_left(starts, s) - 1, 0)
        while k < len(runs) and runs[k][0] < e:
            a, b = runs[k]
            k += 1
            if b <= s:
                continue
            a2, b2 = max(a, s), min(b, e)
            lead, tail = a2 == s, b2 == e
            cut_a = a2 if lead else a2 + keep
            cut_b = b2 if tail else b2 - keep
            if cut_b - cut_a <= 0.05:
                continue
            if cut_a > cur:
                pieces.append([c, cur, cut_a])
            cur = cut_b
        if e > cur:
            pieces.append([c, cur, e])
        out += [[c, round(x, 3), round(y, 3)] for c, x, y in pieces if y - x > 0.12]
    return out


def add_extra(spans, extra):
    """put back raw ranges the user restored in the editor (「補回」) — never shortened by tighten()."""
    spans = [list(x) for x in spans]
    for c, s, e in sorted(tuple(x) for x in (extra or []) if x[2] - x[1] > 0.04):
        hit = [i for i, x in enumerate(spans) if x[0] == c and x[1] <= e + 0.05 and x[2] >= s - 0.05]
        if hit:
            run = [hit[0]]
            for j in hit[1:]:
                if j == run[-1] + 1:
                    run.append(j)
            lo = min([s] + [spans[j][1] for j in run])
            hi = max([e] + [spans[j][2] for j in run])
            spans[run[0]] = [c, round(lo, 3), round(hi, 3)]
            for j in reversed(run[1:]):
                del spans[j]
            continue
        prev = [i for i, x in enumerate(spans) if x[0] == c and x[2] <= s]
        if prev:
            i = max(prev, key=lambda i: spans[i][2])
            spans.insert(i + 1, [c, round(s, 3), round(e, 3)])
        else:
            nxt = [i for i, x in enumerate(spans) if (x[0] == c and x[1] >= e) or x[0] > c]
            spans.insert(min(nxt) if nxt else len(spans), [c, round(s, 3), round(e, 3)])
    return spans


def nocut_spans(phrases, clips):
    """「已剪好」mode: keep the whole video; only words the user deleted in the editor are removed."""
    cut = {}
    for p in phrases:
        for w, k in zip(p["words"], p.get("wkeep") or [True] * len(p["words"])):
            if p["status"] != "K" or not k:
                cut.setdefault(w["c"], []).append((w["s"] - 0.03, w["e"] + 0.03))
    out = []
    for c, cl in enumerate(clips):
        cur = 0.0
        for a, b in sorted(cut.get(c, [])):
            if a > cur + 0.05:
                out.append([c, round(cur, 3), round(a, 3)])
            cur = max(cur, b)
        if cl["duration"] > cur + 0.05:
            out.append([c, round(cur, 3), round(cl["duration"], 3)])
    return out


def seq_spans(phrases, edl):
    """照風格剪好的（edl.seq）：照順序播的原片範圍。之後刪掉的字扣掉、補回的字接回去、移動的句子換位置"""
    spans, on, cut, back = [list(x) for x in edl["seq"]], set(edl.get("seq_on") or []), {}, []
    for p in phrases:
        run = None
        for i, (w, k) in enumerate(zip(p["words"], p.get("wkeep") or [True] * len(p["words"]))):
            keep, was = p["status"] == "K" and bool(k), f"{p['id']}:{i}" in on
            if was and not keep:
                L = cut.setdefault(w["c"], [])
                if L and 0 <= w["s"] - L[-1][1] < .4:            # 連著刪的字，中間的停頓一起拿掉
                    L[-1][1] = w["e"] + .03
                else:
                    L.append([w["s"] - .03, w["e"] + .03])
            if keep and not was:
                if run and w["c"] == run[0] and w["s"] - run[2] < .6:
                    run[2] = w["e"] + .06
                else:
                    run = [w["c"], max(0, w["s"] - .06), w["e"] + .06]
                    back.append(run)
            else:
                run = None
    spans = sub_cuts(spans, [[c, a, b] for c, L in cut.items() for a, b in L])
    spans = add_extra(spans, back) if back else spans
    byid = {p["id"]: p for p in phrases}
    rng = lambda p: (p["words"][0]["c"], p["words"][0]["s"] - .06, p["words"][-1]["e"] + .06)  # noqa: E731
    hit = lambda x, r: x[0] == r[0] and min(x[2], r[2]) - max(x[1], r[1]) > .02  # noqa: E731
    for k, ids in (edl.get("insert_after") or {}).items():
        a, mv = byid.get(int(k)), []
        for i in ids:
            if i in byid and byid[i]["words"]:
                r = rng(byid[i])
                mv += [[x[0], max(x[1], r[1]), min(x[2], r[2])] for x in spans if hit(x, r)]
                spans = sub_cuts(spans, [list(r)])
        n = max((j for j, x in enumerate(spans) if a and a["words"] and hit(x, rng(a))), default=len(spans) - 1)
        spans[n + 1:n + 1] = mv
    return [[c, round(s, 3), round(e, 3)] for c, s, e in spans if e - s > .04]


def final_spans(phrases, clips, work, edl):
    """what is actually played/rendered: kept words → pauses tightened → restored ranges added back."""
    if edl.get("seq"):
        base = seq_spans(phrases, edl)
        base = add_extra(base, edl.get("extra")) if edl.get("extra") else base
    elif edl.get("nocut") or not phrases:                          # 沒有人講話的素材：整段都留
        base = nocut_spans(phrases, clips)
        base = add_extra(base, edl.get("extra")) if edl.get("extra") else base
    else:
        base = add_extra(tighten(build_spans(phrases, clips, work, edl.get("insert_after")), work), edl.get("extra"))
    return sub_cuts(base, edl.get("cuts"))


def sub_cuts(spans, cuts):
    """時間軸上手動剪掉的範圍 [clip, 開始, 結束]：最後才扣，剪在哪一格就是哪一格"""
    by = {}
    for c, a, b in cuts or []:
        by.setdefault(c, []).append((a, b))
    if not by:
        return spans
    out = []
    for c, s, e in spans:
        cur = s
        for a, b in sorted(by.get(c, [])):
            if b <= cur or a >= e:
                continue
            if a - cur > 0.03:
                out.append([c, round(cur, 3), round(a, 3)])
            cur = max(cur, b)
        if e - cur > 0.03:
            out.append([c, round(cur, 3), round(e, 3)])
    return out


# ---- working copy (proxy) for the editor ------------------------------------
PROXY_SHORT = 540


def find_lrf(path):
    """DJI cameras write a low-res copy next to each clip (same name, .LRF)."""
    base = os.path.splitext(path)[0]
    for ext in (".LRF", ".lrf"):
        if os.path.exists(base + ext):
            return base + ext
    return None


def _dims(p):
    try:
        w, h = sh([FP, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", p]).stdout.strip().split(",")[:2]
        return int(w), int(h)
    except ValueError:
        return None


def _hlg(p):
    return "arib-std-b67" in sh([FP, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=color_transfer", "-of", "csv=p=0", p]).stdout


def _dur(path):
    try:
        return float(sh([FP, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path]).stdout)
    except ValueError:
        return 0.0


def build_proxy(clips, work, progress=None, stale_only=False):
    """540p working copy of all clips in one file + exact offsets. Tries, per clip:
    DJI .LRF (seconds) -> full-GPU decode+scale (fast) -> CPU decode (slow, clips in parallel).
    Every result is length-checked; returns {"offsets":[...], "total":s}."""
    import threading
    meta_p, out = os.path.join(work, "proxy.json"), os.path.join(work, "proxy.mp4")
    import frame
    drop = lambda: ([os.path.exists(x) and os.remove(x) for x in (os.path.join(work, f) for f in ("strip.jpg", "strip.json", "faces.json", "faces.bin", "reel_x.json", "reel_face.json"))], shutil.rmtree(os.path.join(work, "_frames"), ignore_errors=True))  # noqa: E731
    if not stale_only and fix_rot(clips, work):
        drop()
    expect = sum(c["duration"] for c in clips)
    tall = frame.tall(clips, work=work)                     # 每一段都放進同一個畫面大小，橫直混拍才不會一直換框
    remake = False
    need = ("tall" if tall else "wide") if any(frame.odd(c, tall) for c in clips) else None
    if os.path.exists(meta_p) and os.path.exists(out):
        meta = json.load(open(meta_p))
        if abs(meta.get("total", 0) - expect) < 1.5 * len(clips):
            if meta.get("frame") == need:
                return meta
            for f_ in ("proxy.json", "strip.jpg", "strip.json", "faces.json", "faces.bin", "reel_x.json", "reel_face.json"):      # 看工作檔算出來的都重做
                try:
                    os.remove(os.path.join(work, f_))
                except OSError:
                    pass
            shutil.rmtree(os.path.join(work, "_frames"), ignore_errors=True)
            remake = True
    elif stale_only:
        return None
    if stale_only and os.path.exists(meta_p):
        return None
    lock = os.path.join(work, "proxy.lock")
    while os.path.exists(lock) and time.time() - os.path.getmtime(lock) < 20:   # someone else is building
        if progress:
            progress(None, "工作用影片準備中（另一個程式正在處理）")
        time.sleep(2)
        if os.path.exists(meta_p):
            return json.load(open(meta_p))
    nv = has_nvenc()
    enc = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "28", "-b:v", "0"] if nv else \
          ["-c:v", "libx264", "-preset", "veryfast", "-crf", "28"]
    common = [*enc, "-g", "15", "-bf", "0", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2"]
    frac = [0.0] * len(clips)
    how = [""] * len(clips)
    stop = threading.Event()

    def toucher():
        while not stop.is_set():
            try:
                with open(lock, "w") as f:
                    f.write(str(os.getpid()))
            except OSError:                               # Windows 上別的程式剛好在看這個檔，下一秒再寫
                pass
            if progress:
                progress(sum(frac) / len(clips), "工作用影片準備中 " + f"{int(100 * sum(frac) / len(clips))}%")
            stop.wait(1.0)

    def one(i):
        c = clips[i]
        p = os.path.join(work, f"proxy_c{i}.mp4")
        W, H = frame.size(tall, PROXY_SHORT)
        if os.path.exists(p) and abs(_dur(p) - c["duration"]) <= 1.5 and (not (need or remake) or _dims(p) == (W, H)) and not (c.get("hdr") and _hlg(p)):
            frac[i] = 1.0
            return
        sw_scale, odd = frame.fit(c, tall, W, H), frame.odd(c, tall)
        cu_scale = f"scale_cuda={W}:{H}:format=yuv420p"
        attempts = []
        lrf = find_lrf(c["path"])
        if lrf:
            attempts.append(("LRF", ["-i", lrf, "-map", "0:v:0", "-map", "0:a:0?",
                                     "-vf", f"{sw_scale},fps=30,format=yuv420p"]))
        spin = frame.turn(c)
        if nv and (odd or spin or c.get("hdr")):
            k = min(1.0, max(W / c["w"], H / c["h"]))            # 顯示卡先縮小，CPU 只處理小畫面，4K 直式素材才不會慢
            a_, b_ = round(c["w"] * k / 2) * 2, round(c["h"] * k / 2) * 2
            if c.get("rot") in (90, 270):
                a_, b_ = b_, a_
            pre = f"scale_cuda={a_}:{b_}:format=yuv420p,hwdownload,format=yuv420p" + ("," + spin if spin else "")
            attempts.append(("GPU", ["-noautorotate", "-hwaccel", "cuda", "-hwaccel_output_format", "cuda", "-i", c["path"], "-map", "0:v:0", "-map", "0:a:0?", "-vf", f"{pre},fps=30,{sw_scale},format=yuv420p"]))
            attempts.append(("GPU", ["-hwaccel", "cuda", "-i", c["path"], "-map", "0:v:0", "-map", "0:a:0?", "-vf", f"fps=30,{sw_scale},format=yuv420p"]))
        elif nv:
            attempts.append(("GPU", ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda", "-i", c["path"],
                                     "-map", "0:v:0", "-map", "0:a:0?", "-vf", cu_scale, "-r", "30"]))
        attempts.append(("CPU", ["-i", c["path"], "-map", "0:v:0", "-map", "0:a:0?",
                                 "-vf", f"{sw_scale},fps=30,format=yuv420p"]))
        part = f"{p}.{os.getpid()}.part.mp4"                      # 剪輯器重開時，舊的轉檔可能還在寫，不要用同一個檔名
        for name, a in attempts:
            cmd = [FF, "-y", "-loglevel", "error", "-nostats", "-progress", "pipe:1", *a, *common, part]
            pr = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                  encoding="utf-8", errors="replace")
            for line in pr.stdout:
                if line.startswith(("out_time_us=", "out_time_ms=")):
                    try:
                        frac[i] = min(int(line.split("=")[1]) / 1e6 / max(c["duration"], 1), 0.999)
                    except ValueError:
                        pass
            if pr.wait() == 0 and abs(_dur(part) - c["duration"]) <= 1.5:
                os.replace(part, p)
                frac[i], how[i] = 1.0, name
                return
            frac[i] = 0.0
        raise RuntimeError(f"could not build working copy for {c['path']}")

    for f_ in glob.glob(os.path.join(work, "proxy_c*.part.mp4")):      # 上次沒做完留下的；還在用的刪不掉，沒關係
        try:
            os.remove(f_)
        except OSError:
            pass
    t = threading.Thread(target=toucher, daemon=True)
    t.start()
    try:
        with ThreadPoolExecutor(min(3, len(clips))) as ex:
            list(ex.map(one, range(len(clips))))
        parts = [os.path.join(work, f"proxy_c{i}.mp4") for i in range(len(clips))]
        offsets, tt = [], 0.0
        for p in parts:
            offsets.append(round(tt, 4))
            tt += _dur(p)
        lst = os.path.join(work, "proxy_list.txt")
        with open(lst, "w", encoding="utf-8") as f:
            for p in parts:
                f.write(f"file '{p}'\n")
        sh([FF, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
            "-movflags", "+faststart", out])
        meta = {"offsets": offsets, "total": round(tt, 3), "how": how, **({"frame": need} if need else {})}
        json.dump(meta, open(meta_p, "w"))
        return meta
    finally:
        stop.set()
        try:
            os.remove(lock)
        except OSError:
            pass


_HW = {}


def hw():
    """這台電腦能用哪種顯示卡編碼：nvenc（NVIDIA）、mf（Windows 內建，驅動比較舊也能用）、cpu。
    → {"use", "why"}；結果也寫進 config\\hw.json，查問題用"""
    if _HW:
        return _HW
    why = {}
    t = ["-f", "lavfi", "-i", "color=s=1280x720:r=30:d=0.3", "-pix_fmt", "yuv420p"]
    tries = [("nvenc", ["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "20", "-b:v", "0"])]
    if os.name == "nt":
        tries.append(("mf", ["-c:v", "h264_mf", "-hw_encoding", "true", "-rate_control", "u_vbr", "-b:v", "20M"]))
    use = "cpu"
    for k, a in tries:
        r = sh([FF, "-hide_banner", "-v", "error", *t, *a, "-f", "null", "-"])
        if r.returncode == 0:
            use = k
            break
        why[k] = r.stderr.strip()[:700]
    drv = ""
    if use != "nvenc":
        try:
            drv = sh(["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"]).stdout.strip().splitlines()[0]
        except (OSError, IndexError):
            pass
    _HW.update(use=use, why=why, driver=drv)
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "config", "hw.json"), "w", encoding="utf-8") as f:
            json.dump(_HW, f, ensure_ascii=False, indent=1)
    except OSError:
        pass
    return _HW


def hw_note():
    """給使用者看的一行"""
    h = hw()
    if h["use"] == "nvenc":
        return "顯示卡編碼：有在用"
    m = re.search(r"driver for nvenc is ([\d.]+)", h["why"].get("nvenc", ""))
    tip = f"NVIDIA 驅動{"現在是 " + h["driver"] + "，" if h.get("driver") else "太舊，"}要 {m.group(1)} 版以上才能用顯示卡編碼。剛更新過的話，要重新開機才會生效" if m else ""
    if h["use"] == "mf":
        return "顯示卡編碼：用 Windows 內建的方式" + (f"。{tip}" if tip else "")
    return "⚠ 顯示卡編碼不能用，改用 CPU，會慢很多" + (f"。{tip}" if tip else "")


def has_nvenc():
    return hw()["use"] == "nvenc"


def venc_for(cq, side, fps, mid=False):
    """編碼參數。cq 是品質（越小越好）；mid 是中間檔：求快、檔案大一點沒關係"""
    u = hw()["use"]
    if u == "nvenc":
        if mid and side >= 1800:                             # 4K 的點很小，中間檔不用壓得這麼細：檔案小一半，讀寫都快
            return ["-c:v", "h264_nvenc", "-preset", "p3", "-cq", str(cq + 3), "-b:v", "0"]
        return ["-c:v", "h264_nvenc", "-preset", "p4" if mid or side >= 1800 else "p5", "-cq", str(cq + (4 if side >= 1800 else 0)), "-b:v", "0",
                *(["-maxrate", "60M" if fps > 40 else "42M", "-bufsize", "120M"] if side >= 1800 else [])]        # YouTube 建議 4K 60 格 53～68 Mbps，再大只是檔案大
    if u == "mf":
        m = side * side * 16 / 9 * fps * (.16 if mid else .12) * 2 ** ((18 - cq) / 6) / 1e6
        return ["-c:v", "h264_mf", "-hw_encoding", "true", "-rate_control", "u_vbr", "-b:v", f"{max(8, min(200, m)):.0f}M"]
    if mid:
        return ["-c:v", "libx264", "-preset", "ultrafast", "-crf", str(cq - 3), "-threads", "3"]
    return ["-c:v", "libx264", "-preset", "veryfast" if side >= 1800 else "medium", "-crf", str(cq - 1 if side >= 1800 else cq)]


def _exact_wav(f, d):
    """片段的聲音，長度剛好 d 秒"""
    o = f + ".wav"
    r = sh([FF, "-y", "-loglevel", "error", "-i", f, "-vn", "-af", f"aresample=48000,apad,atrim=0:{d:.6f}", "-ac", "2", "-c:a", "pcm_s16le", o])
    if r.returncode != 0:                # 這段沒有聲音也要占位置，後面才不會往前跑
        sh([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", f"{d:.6f}", "-c:a", "pcm_s16le", o])
    return o


XF = .03                                                     # 剪接點前後各多拿幾秒，兩邊交疊


def _joined(spans, frames, fps, clips, out, gain=None):
    """整條人聲：每個接點前後各 XF 秒交疊。直接相接（各自淡出、淡入）環境聲會斷一下，聽起來像被剪斷。每段長度跟畫面一樣，不會越差越多"""
    import wave

    import numpy as np
    sr, x = 48000, round(XF * 48000)

    def pcm(i):
        (c, s, _), n = spans[i], round(sum(frames[:i + 1]) / fps * sr) - round(sum(frames[:i]) / fps * sr)
        a = max(0.0, s - XF)
        r = subprocess.run([FF, "-loglevel", "error", "-ss", f"{a:.4f}", "-i", clips[c]["path"], "-t", f"{n / sr + 2 * XF + .05:.4f}", "-map", "0:a:0", "-vn", "-ac", "2", "-ar", str(sr), "-f", "s16le", "-"],
                           stdin=subprocess.DEVNULL, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=300)
        y = np.frombuffer(r.stdout[:len(r.stdout) // 4 * 4], np.int16).reshape(-1, 2).astype(np.float32) * 10 ** ((gain or {}).get(c, 0) / 20)
        y = np.concatenate([np.zeros((x - round((s - a) * sr), 2), np.float32), y])[:n + 2 * x]
        return np.concatenate([y, np.zeros((n + 2 * x - len(y), 2), np.float32)])
    k = (np.arange(2 * x, dtype=np.float32) + .5)[:, None] / (2 * x)
    with wave.open(out, "wb") as f, ThreadPoolExecutor(3) as ex:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(sr)
        put = lambda y: f.writeframes(np.clip(np.rint(y), -32768, 32767).astype(np.int16).tobytes())  # noqa: E731
        tail = None
        for i, y in enumerate(ex.map(pcm, range(len(spans)))):
            if tail is None:
                head = y[x:2 * x] * np.minimum(1, np.arange(x, dtype=np.float32)[:, None] / (.012 * sr))
            else:
                p, q = spans[i - 1], spans[i]
                same = p[0] == q[0] and abs(q[1] - p[2]) < .005        # 原本就連著：兩邊一樣，照比例加就好
                mix = tail * (1 - k if same else np.cos(k * np.pi / 2)) + y[:2 * x] * (k if same else np.sin(k * np.pi / 2))
                put(mix[:x])
                head = mix[x:]
            put(head)
            put(y[2 * x:-2 * x])                                 # 最後 x 個留著跟下一段交疊
            tail = y[-2 * x:]
        put(tail[:x] * np.minimum(1, np.arange(x, 0, -1, dtype=np.float32)[:, None] / (.012 * sr)))
    return out


def render(spans, clips, outdir, work, height=1080, out_name=None, cq=21, face=None, fps=None, tick=None, split=False, pre=None):
    """split：不接成一個大檔（4K 長片會有好幾 GB，光是搬就要好幾分鐘），回傳 (畫面清單 concat.txt, 聲音檔, [(片段, 秒數)])
    pre：先把片段從原片切出來時的進度（做到幾成）"""
    segdir = os.path.join(work, "segs" if height == 1080 else f"segs{height}")
    os.makedirs(segdir, exist_ok=True)
    nv = has_nvenc()
    global HW
    HW = ["-hwaccel", "cuda"] if nv else []
    fps = fps or clips[0]["fps"]
    soft = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", str(cq - 3), "-threads", "3"]
    venc = venc_for(cq, height, fps, True)
    import frame
    vert = frame.tall(clips, work=work)
    tag = "_" + "wt"[vert] if any(frame.odd(c, vert) for c in clips) else ""      # 橫直混拍：不要沿用以前切成別的大小的片段

    def size(c):                                             # 每一段都切成一樣大，短邊是 height
        return frame.size(vert, height)
    # 每段剛好幾格：從整支的累計時間算，不是一段一段進位。不然每剪一刀多出不到一格，越後面字幕和聲音差越多
    edge, at = [0], 0.0
    for _, s, e in spans:
        at += e - s
        edge.append(max(edge[-1] + 1, round(at * fps)))
    frames = [b - a for a, b in zip(edge, edge[1:])]

    ready = {}

    def one(i_span):
        i, (c, s, e) = i_span
        if i in ready:
            return ready[i]
        n = frames[i]
        w_, h_ = size(c)
        out = os.path.join(segdir, f"c{c}_{int(s * 1000)}_{int(e * 1000)}_f{n}{tag}.mp4")
        d = n / fps
        if os.path.exists(out):
            try:
                got = float(sh([FP, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", out]).stdout)
                if abs(got - d) < 0.25:
                    return out
            except ValueError:
                pass
        tmp = out + ".part.mp4"
        cmd = [FF, "-y", "-loglevel", "error", *HW, "-ss", f"{s:.3f}", "-i", clips[c]["path"], "-frames:v", str(n), "-t", f"{d + .5 / fps:.4f}",
               "-vf", f"fps={fps},{frame.fit(clips[c], vert, w_, h_)},tpad=stop_mode=clone:stop_duration=1,format=yuv420p",
               "-af", f"aresample=48000,apad=pad_dur=1,atrim=0:{d:.5f},afade=t=in:d=0.012,afade=t=out:st={max(d - 0.012, 0):.3f}:d=0.012",
               *venc, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", tmp]
        import onejob
        limit, on = 90 + d * 15, (lambda k: moved(i, k)) if pre else None
        code, why = onejob.run(cmd, limit, on)
        if code != 0 and HW:                                     # 顯示卡解碼不行或停住：改用 CPU 解碼
            code, why = onejob.run([x for x in cmd if x not in HW], limit, on)
        if code != 0 and hw()["use"] != "cpu":                   # 顯示卡編碼也不行：整段都用 CPU
            k = cmd.index(venc[1]) - 1
            code, why = onejob.run([x for x in cmd[:k] if x not in HW] + soft + cmd[k + len(venc):], limit * 4, on)
        if code != 0:
            raise RuntimeError(f"第 {i + 1} 段切不出來（{os.path.basename(clips[c]['path'])} 第 {int(s // 60)}:{s % 60:04.1f}）：{why.strip()[-200:]}")
        os.replace(tmp, out)
        return out

    if pre:                              # 先切好：手機 HDR 要轉色、橫直混拍要放進畫面的，4K 一段要幾十秒，以前一段一段等而且沒有進度，看起來像當掉
        first = [i for i, (c, _, _) in enumerate(spans) if not face or frame.odd(clips[c], vert) or clips[c].get("hdr")]
        got, all_ = {}, max(1, sum(frames[i] for i in first))

        def moved(i, k):
            got[i] = min(k, frames[i])
            pre(sum(list(got.values())) / all_)

        def cut(i):
            one((i, spans[i]))
            moved(i, frames[i])
        if first:
            pre(0)
            with ThreadPoolExecutor(2 if os.environ.get("VIDEOAI_CALM") else 3) as ex:
                list(ex.map(cut, first))
    if face:                             # 美顏：有臉的片段直接從原片切，切和美顏一次做完
        ready = face(frames, [size(c) for c, _, _ in spans], fps, venc, HW, lambda i: one((i, spans[i])) if frame.odd(clips[spans[i][0]], vert) or clips[spans[i][0]].get("hdr") else None)

    total = len(spans)
    done = 0
    files = []
    with ThreadPoolExecutor(3) as ex:
        for f_ in ex.map(one, enumerate(spans)):
            files.append(f_)
            done += 1
            if tick:
                tick(done / total)
            if done % 25 == 0 or done == total:
                print(f"  已輸出 {done}/{total} 個片段", flush=True)
    old, use = time.time() - 3 * 86400, set(files)
    for f_ in os.listdir(segdir):        # 改過剪接後用不到的片段，放 3 天就清掉（要用會重新切）
        p_ = os.path.join(segdir, f_)
        try:
            if p_ not in use and f_.endswith(".mp4") and os.path.getmtime(p_) < old:
                os.remove(p_)
        except OSError:
            pass
    wavs = []
    with ThreadPoolExecutor(3) as ex:    # 聲音另外接：AAC 每段頭尾會多一點點，直接相接也會累積
        try:
            if min(frames) / fps < 4 * XF:
                raise ValueError("有太短的片段")
            import voicecut
            wavs = [_joined(spans, frames, fps, clips, os.path.join(work, "_joined.wav"), voicecut.gains(work, spans))]
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            print(f"  聲音改用原本的接法：{e}", flush=True)
            wavs = list(ex.map(lambda x: _exact_wav(x[1], frames[x[0]] / fps), enumerate(files)))
    lst = os.path.join(work, "concat.txt")
    with open(lst, "w", encoding="utf-8") as f:
        for f_, n in zip(files, frames):
            f.write(f"file '{f_}'\nduration {n / fps:.6f}\n")
    lsa = os.path.join(work, "concat_a.txt")
    with open(lsa, "w", encoding="utf-8") as f:
        for f_ in wavs:
            f.write(f"file '{f_}'\n")
    final = os.path.join(outdir, out_name or f"粗剪_預覽_{height}p.mp4")
    if split:
        final = os.path.splitext(final)[0] + ".wav"
        r = sh([FF, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lsa, "-c:a", "copy", "-rf64", "auto", final])
    else:
        r = sh([FF, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-f", "concat", "-safe", "0", "-i", lsa, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
        "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", final])
    if r.returncode != 0:
        raise RuntimeError("片段接不起來：" + r.stderr.strip()[-200:])
    for f_ in wavs:
        if os.path.exists(f_):
            os.remove(f_)
    if split:
        return lst, final, [(f_, n / fps) for f_, n in zip(files, frames)]
    return final


def write_srt(phrases, spans, outdir):
    """subtitle timeline of the cut (kept words mapped to new times) - for review and later captioning."""
    offs, t = [], 0.0
    for c, s, e in spans:
        offs.append((c, s, e, t))
        t += e - s

    def remap(c, x):
        for cc, s, e, o in offs:
            if cc == c and s - 0.001 <= x <= e + 0.001:
                return o + (x - s)
        return None

    def ts(x):
        h, m = int(x // 3600), int(x % 3600 // 60)
        return f"{h:02d}:{m:02d}:{x % 60:06.3f}".replace(".", ",")
    items = []
    try:   # same line breaks as the burned-in subtitles
        import importlib
        import subtitles
        m_ = os.path.getmtime(subtitles.__file__)
        if getattr(subtitles, "_va_mtime", m_) != m_:
            subtitles = importlib.reload(subtitles)
        subtitles._va_mtime = m_
        for ch in subtitles.chunks(phrases, {}, 16, spans, subtitles.breaks(os.path.join(outdir, "..", "work"))):
            a, b = (ch["o"], ch["oe"]) if "o" in ch else (remap(ch["c"], ch["s"] + 0.02), remap(ch["c"], max(ch["s"], ch["e"] - 0.02)))
            if a is not None and b is not None:
                items.append((a, b, ch["text"]))
    except Exception:  # noqa: BLE001
        items = []
    for p in ([] if items else phrases):
        if p["status"] != "K":
            continue
        ws = [w for w, k in zip(p["words"], p["wkeep"]) if k]
        st = [remap(w["c"], (w["s"] + w["e"]) / 2) for w in ws]
        st = [x for x in st if x is not None]
        if st:
            items.append((st[0], st[-1], "".join(w.get("t2", w["t"]) for w in ws)))
    items.sort()
    with open(os.path.join(outdir, "粗剪_逐字稿.srt"), "w", encoding="utf-8") as f:
        for n, (a, b, txt) in enumerate(items, 1):
            f.write(f"{n}\n{ts(max(a - 0.15, 0))} --> {ts(b + 0.25)}\n{txt}\n\n")
    return t


def _safe_proxy(clips, work):
    try:
        m = build_proxy(clips, work, lambda f, msg: status(proxy_pct=round(100 * f)) if f is not None else None)
        status(proxy_pct=100)
        print(f"  剪輯器影片準備完成（{'、'.join(x for x in m.get('how', []) if x) or '沿用先前的'}）", flush=True)
    except Exception as e:  # noqa: BLE001
        print("  剪輯器影片準備失敗：", e, flush=True)
        status(proxy_error=str(e)[:300])


def detect_brand(job_path):
    """guess the brand once; never overrides a brand the user already chose."""
    try:
        import brand_id
        job = json.load(open(job_path, encoding="utf-8"))
        if job.get("brand"):
            return
        g = brand_id.detect(job_path)
        job["brand_guess"] = {k: g[k] for k in ("brand", "confidence", "sure")}
        if g["sure"]:
            job["brand"] = g["brand"]
            job["brand_auto"] = True
        json.dump(job, open(job_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"  品牌：{g['brand'] or '無法判斷'}（{'自動判斷' if g['sure'] else '請在剪輯器確認'}）", flush=True)
    except Exception as e:  # noqa: BLE001
        print("  品牌判斷略過：", e, flush=True)


def set_title(t):
    """Chinese window title for the black console window (Windows)."""
    try:
        import ctypes
        ctypes.windll.kernel32.SetConsoleTitleW(t)
    except Exception:  # noqa: BLE001
        pass


def main():
    if sys.argv[1].lower().endswith(".json"):
        job = json.load(open(sys.argv[1], encoding="utf-8"))
        proj = os.path.dirname(os.path.abspath(sys.argv[1]))
        sources = job["sources"]
    else:
        proj, sources = sys.argv[1], sys.argv[2:]
    work, outdir = os.path.join(proj, "work"), os.path.join(proj, "output")
    os.makedirs(work, exist_ok=True)
    os.makedirs(outdir, exist_ok=True)
    auto = "--auto" in sys.argv
    set_title("VideoAI 粗剪中（請勿關閉）")
    _STATUS["work"] = work
    status(stage="start", pct=0, msg="讀取影片資訊…", proxy_pct=0, running=True, error="")
    paths = []
    for s in sources:
        paths += sorted(glob.glob(os.path.join(s, "*"))) if os.path.isdir(s) else [s]
    paths = [p for p in paths if os.path.splitext(p)[1].lower() in VIDEO_EXT]
    if not paths:
        status(stage="error", running=False, error="找不到影片檔")
        sys.exit(1)
    clips = [{"path": p, **probe(p)} for p in paths]
    json.dump(clips, open(os.path.join(work, "clips.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    raw_total = sum(c["duration"] for c in clips)
    print(f"共 {len(clips)} 段影片，原始長度 {raw_total / 60:.1f} 分鐘", flush=True)

    t0 = time.time()
    print("[1/3] 語音辨識中…", flush=True)
    words = transcribe(clips, work)
    fix_times(words, work)
    import threading
    proxy_t = threading.Thread(target=lambda: _safe_proxy(clips, work), daemon=False)
    proxy_t.start()   # editor working copy is prepared while you review -> editor opens instantly
    if sys.argv[1].lower().endswith(".json"):
        detect_brand(sys.argv[1])
    status(stage="edit", pct=100, msg="整理逐字稿…")
    phrases = auto_edit(build_phrases(words))
    nocut = sys.argv[1].lower().endswith(".json") and json.load(open(sys.argv[1], encoding="utf-8")).get("mode") == "nocut"
    if nocut:   # 已剪好的影片：不刪任何東西，只用逐字稿上字幕／字卡／音效／素材
        for p in phrases:
            p["status"], p["why"], p["wkeep"] = "K", "", [True] * len(p["words"])
        print("  已剪好模式：不剪任何內容", flush=True)
    json.dump(phrases, open(os.path.join(work, "phrases.json"), "w", encoding="utf-8"), ensure_ascii=False)
    write_review(phrases, work)
    open(os.path.join(work, "READY_FOR_REVIEW"), "w").write(f"{time.time() - t0:.0f}s\n")
    fin = os.path.join(work, "edl_final.json")
    if sys.argv[1].lower().endswith(".json"):
        try:
            import proofread
            status(stage="proof", pct=0, msg="AI 校對字幕…")
            print("[2/3] 校對字幕錯字…", flush=True)
            if json.load(open(sys.argv[1], encoding="utf-8")).get("claude"):
                proofread.quick(sys.argv[1])                  # 只套詞庫和專有名詞，其他交給 Claude
            else:
                proofread.run(sys.argv[1], lambda f: status(stage="proof", pct=round(100 * f)))
        except Exception as e:  # noqa: BLE001
            print("  字幕校對略過：", e, flush=True)
        try:
            adir = os.path.join(os.path.dirname(os.path.abspath(sys.argv[1])), "素材")
            if os.path.isdir(adir) and any(fs for _, _, fs in os.walk(adir)):
                import assets
                status(stage="proof", pct=0, msg="辨識素材、自動配位…")
                print("[2/3] 辨識素材並自動配位…", flush=True)
                r = assets.run(sys.argv[1], lambda f, m: status(stage="proof", pct=round(100 * f), msg=m))
                print(f"  素材 {r['assets']} 個，配好 {r['placed']} 個，還缺 {len(r['missing'])} 項", flush=True)
        except Exception as e:  # noqa: BLE001
            print("  素材分析略過：", e, flush=True)
    if auto:
        if not os.path.exists(fin):
            json.dump({"_auto": True, "nocut": nocut}, open(fin, "w", encoding="utf-8"))
        jp = sys.argv[1]
        if jp.lower().endswith(".json") and json.load(open(jp, encoding="utf-8")).get("claude"):
            try:
                import claude_pack
                status(stage="proof", pct=30, msg="Claude 修字幕…" if nocut else "Claude 粗剪、修字幕…")
                print("[2/3] Claude 粗剪、修字幕…", flush=True)
                r, use = claude_pack.run(jp, "fix" if nocut else "first", [])
                note = "、".join(f"{k} {v}" for k, v in r["count"].items()) or "看過了，沒有要改的"
                print(f"  Claude 完成：{note}（用了約 {use['in'] + use['out']:,} token）", flush=True)
                claude_note = {"ok": True, "msg": note}
            except Exception as e:  # noqa: BLE001
                print("  Claude 沒有完成，先用本機的粗剪：", e, flush=True)
                claude_note = {"ok": False, "msg": str(e)[:200]}
            json.dump(claude_note, open(os.path.join(work, "claude_auto.json"), "w", encoding="utf-8"), ensure_ascii=False)
        if jp.lower().endswith(".json") and (jb := json.load(open(jp, encoding="utf-8"))).get("claude") and jb.get("style") and not nocut:
            try:                                                 # 照使用者的風格剪：剛匯入就做，打開剪輯器就是剪好的
                import autocut
                import longcut
                has = autocut.ready(jp)[1] or longcut.fits(jp)
                if has:
                    say = lambda m: status(stage="proof", pct=0, msg="照你的風格剪：" + m)  # noqa: E731
                    say("準備中…")
                    print("[2/3] 照你的風格剪…", flush=True)
                    proxy_t.join()
                    r = autocut.headless(jp, jb["style"], say)
                    print("  剪好了：" + "、".join(f"{k} {v}" for k, v in ((r or {}).get("applied") or {}).get("count", {}).items()), flush=True)
                    claude_note = {"ok": True, "msg": "照你的風格剪好了"}
            except Exception as e:  # noqa: BLE001
                print("  照風格剪沒有完成，先用一般粗剪：", e, flush=True)
                claude_note = {"ok": False, "msg": "照風格剪沒有完成，先用一般粗剪：" + str(e)[:160]}
            json.dump(claude_note, open(os.path.join(work, "claude_auto.json"), "w", encoding="utf-8"), ensure_ascii=False)
        status(stage="proxy", msg="準備剪輯器影片…")
        print("[2/3] 自動剪輯完成，準備剪輯器影片…", flush=True)
        proxy_t.join()
        status(stage="ready", msg="可以開始剪輯", running=False)
        print(f"[3/3] 完成！花了 {time.time() - t0:.0f} 秒，可以開始剪輯了。", flush=True)
        return
    print("[2/3] 等待審稿（work\\edl_final.json）…", flush=True)

    while not os.path.exists(fin):
        time.sleep(5)
    time.sleep(2)
    edl = json.load(open(fin, encoding="utf-8"))
    apply_edl(phrases, edl)
    write_review(phrases, work)

    print("[3/3] 輸出粗剪影片中…", flush=True)
    spans = final_spans(phrases, clips, work, edl)
    json.dump(spans, open(os.path.join(work, "spans.json"), "w"), indent=0)
    try:
        import proofread
        proofread.apply_to_phrases(phrases, work)
    except Exception:  # noqa: BLE001
        pass
    cut_len = write_srt(phrases, spans, outdir)
    import studio
    box = studio.outdir(proj)
    os.makedirs(box, exist_ok=True)
    final = render(spans, clips, box, work)
    shutil.copy(os.path.join(work, "review.txt"), os.path.join(outdir, "剪輯對照表.txt"))
    msg = (f"粗剪完成：原始 {raw_total / 60:.1f} 分鐘 → 剪後 {cut_len / 60:.1f} 分鐘，{len(spans)} 個片段，"
           f"花了 {time.time() - t0:.0f} 秒\n檔案：{final}\n")
    open(os.path.join(work, "DONE.txt"), "w", encoding="utf-8").write(msg)
    proxy_t.join()
    status(stage="ready", msg="可以開始剪輯", running=False)
    print(msg, flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        status(stage="error", running=False, error=str(e)[:300])
        sys.exit(1)
