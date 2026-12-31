"""剪完的收尾。除了 mend 都在本機算，不用 AI。
tighten  講話中間停太久的收短（只動 edl.seq 的影片；看音量，不看逐字稿，字的時間常常不準）
recheck  把成品從頭聽一次，跟字幕逐字比：多出來的（重複、沒剪乾淨）、少掉的（剪到字）都列出來
mend     重複和口誤請 Claude 判斷後自己剪掉，剪在停頓上，每一刀再聽一次，變差就退回去"""
import difflib
import json
import os
import re
import wave

import studio as ST

MOST, LEFT = .9, .5                                              # 半秒左右的停頓是講話本來的節奏，每個都剪會很碎、很趕。 停超過幾秒要收、收完剩幾秒
FILL = set("呢啊嘛的了喔哦吧啦那就啦欸誒哎呃也所以話是有個一這")          # 辨識本來就會漏掉或多聽的
HAN = re.compile(r"[\u4e00-\u9fff]")


def _rms(work, c, cache):
    if c not in cache:
        import numpy as np
        with wave.open(os.path.join(work, f"clip{c}.wav"), "rb") as w:
            sr, x = w.getframerate(), np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768
        n = sr // 100
        k = len(x) // n
        r = np.sqrt((x[:k * n].reshape(k, n) ** 2).mean(1)) if k else np.zeros(1)
        cache[c] = r, max(float(np.percentile(r, 10)) * 2.2, float(np.percentile(r, 85)) * .09)
    return cache[c]


def quiet(work, c, a, b, cache, least=.02):
    """第 c 支 a～b 秒裡沒人講話的地方 → [[起, 迄]]。不到 0.06 秒的聲音（嘴巴、碰到麥克風）不算講話"""
    r, th = _rms(work, c, cache)
    on, out, k = [bool(v > th) for v in r[int(a * 100):int(b * 100)]], [], 0
    for want, short in ((True, 6), (False, 0)):
        k = 0
        while k < len(on):
            j = k
            while j < len(on) and on[j] == on[k]:
                j += 1
            if on[k] and want and j - k < short:
                on[k:j] = [False] * (j - k)
            elif not on[k] and not want and (j - k) / 100 >= least:
                out.append([round(a + k / 100, 3), round(min(b, a + j / 100), 3)])
            k = j
    return out


def tighten(work, most=MOST, left=LEFT):
    """→ {處, 秒}。沒聲音的實景（mute）不動；拿掉的地方如果有字的起迄，移到旁邊"""
    import reel
    ep, pp = os.path.join(work, "edl_final.json"), os.path.join(work, "phrases.json")
    edl, ph = ST._read(ep, {}), ST._read(pp, [])
    seq, mute, cache, gone, out, at = edl.get("seq") or [], edl.get("mute") or [], {}, [], [], []
    if not seq:
        return {"處": 0, "秒": 0}
    talk = [not reel.ranges([q], mute) and os.path.exists(os.path.join(work, f"clip{q[0]}.wav")) for q in seq]
    gaps = [quiet(work, *q, cache) if t else [] for q, t in zip(seq, talk)]
    n, sec = 0, 0.0
    drop = {i: [] for i in range(len(seq))}
    for i, (q, g) in enumerate(zip(seq, gaps)):
        for a, b in g:
            tail, head = b >= q[2] - .015, a <= q[1] + .015
            if head and i and talk[i - 1] and gaps[i - 1] and gaps[i - 1][-1][1] >= seq[i - 1][2] - .015:
                continue                                         # 跟上一段的尾巴一起算過了
            nx = gaps[i + 1][0] if tail and i + 1 < len(seq) and talk[i + 1] and gaps[i + 1] and gaps[i + 1][0][0] <= seq[i + 1][1] + .015 else None
            d = b - a + (nx[1] - nx[0] if nx else 0)
            if d < most:
                continue
            n, sec = n + 1, sec + d - left
            if nx:                                               # 停頓跨過接點：兩邊各留一半
                k1, k2 = min(b - a, left * .55), min(nx[1] - nx[0], left * .45)
                k1 = min(b - a, left - k2)
                drop[i].append((a + k1, b))
                drop[i + 1].append((nx[0], nx[1] - min(nx[1] - nx[0], left - k1)))
            elif tail:
                drop[i].append((a + left, b))
            elif head:
                drop[i].append((a, b - left))
            else:
                drop[i].append((a + left * .55, b - left * .45))
    zoom, mu = edl.get("zoom") or [], [list(x) for x in mute]
    for i, q in enumerate(seq):
        cur, parts = q[1], []
        for a, b in sorted(drop[i]):
            if b - a > .02:
                parts.append([q[0], round(cur, 3), round(a, 3)])
                gone.append((q[0], a, b))
                cur = b
        parts.append([q[0], round(cur, 3), q[2]])
        parts = [p for p in parts if p[2] - p[1] > .04]
        out += parts
        if q in zoom:
            zoom = [z for z in zoom if z != q] + parts
    for p in ph:
        for w in p.get("words") or []:
            for c, a, b in gone:
                if w["c"] == c and a - .001 <= w["s"] < b and w["e"] > b:
                    w["s"] = round(b, 3)
                elif w["c"] == c and w["s"] < a < w["e"] <= b + .001:
                    w["e"] = round(a, 3)
    if gone:
        ST._write(pp, ph)
        ST._write(ep, {**edl, "seq": out, "zoom": zoom, "mute": mu})
    return {"處": n, "秒": round(sec, 1)}


def breathe(work, low=.1, want=.18):
    """兩句話接得太緊（接點前後加起來不到 low 秒沒聲音）聽起來很生硬：旁邊的原片如果剛好是停頓，拿一點回來，湊到 want 秒。
    只拿沒聲音的，不會帶到剪掉的字 → 幾處"""
    import reel
    ep = os.path.join(work, "edl_final.json")
    edl = ST._read(ep, {})
    seq, mute, zoom, cache, n = [list(q) for q in edl.get("seq") or []], edl.get("mute") or [], edl.get("zoom") or [], {}, 0
    old = [list(q) for q in seq]
    talk = [not reel.ranges([q], mute) and os.path.exists(os.path.join(work, f"clip{q[0]}.wav")) for q in seq]

    def free(q, a, b):                                       # a～b 沒有被別段用到
        return not any(x is not q and x[0] == q[0] and min(x[2], b) - max(x[1], a) > .001 for x in seq)
    for i in range(len(seq) - 1):
        p, q = seq[i], seq[i + 1]
        if not (talk[i] and talk[i + 1]) or p[0] == q[0] and 0 <= q[1] - p[2] < .05:
            continue
        g, h = quiet(work, *p, cache), quiet(work, *q, cache)
        have = (p[2] - g[-1][0] if g and g[-1][1] >= p[2] - .015 else 0) + (h[0][1] - q[1] if h and h[0][0] <= q[1] + .015 else 0)
        if have >= low:
            continue
        a = next((y for x, y in quiet(work, p[0], p[2], p[2] + .6, cache) if x <= p[2] + .03), p[2]) - p[2] - .03
        b = q[1] - next((x for x, y in quiet(work, q[0], max(0, q[1] - .6), q[1], cache) if y >= q[1] - .03), q[1]) - .03
        need = want - have
        a, b = max(0, a), max(0, b)
        a = min(a, max(need * .6, need - b))
        b = min(b, need - a)
        if a + b < .05:
            continue
        if a > .01 and free(p, p[2], p[2] + a):
            p[2] = round(p[2] + a, 3)
        if b > .01 and free(q, q[1] - b, q[1]):
            q[1] = round(q[1] - b, 3)
        n += 1
    if n:
        new = {tuple(o): s for o, s in zip(old, seq)}
        ST._write(ep, {**edl, "seq": seq, "zoom": [new.get(tuple(z), z) for z in zoom]})
    return n


def _num(t):
    return re.sub(r"\d", lambda m: "零一二三四五六七八九"[int(m.group())], t)


def compare(chars, heard, a, b, edge=1.2):
    """chars：[(字, 成品秒)]，heard：幾種聽法 [[(字, 秒)]] → [(秒, 多／少, 字, 前後文)]。每一種聽法都這樣才算"""
    import fuzzy
    want = [(c, t) for c, t in chars if a <= t < b]
    ws, votes = [fuzzy.syl(c) for c, _ in want], []
    for H in heard:
        V, hs = {}, [fuzzy.syl(c) for c, _ in H]
        for op, i, j, k, l in difflib.SequenceMatcher(None, ws, hs, False).get_opcodes():
            if op == "equal":
                continue
            t = want[min(i, len(want) - 1)][1] if want else a
            lost, more = "".join(c for c, _ in want[i:j]), "".join(c for c, _ in H[k:l])
            if not a + edge < t < b - edge:
                continue
            if j - i > l - k and len(set(lost) - FILL) and (op == "delete" or j - i - (l - k) > 1):
                V[("少", i)] = (t, "少", lost)
            elif l - k > j - i and len(set(more) - FILL) and (op == "insert" or l - k - (j - i) > 1):
                V[("多", i)] = (t, "多", more)
        votes.append(V)
    out = []
    for key, v in (votes[0] if votes else {}).items():
        if all(any(k[0] == key[0] and abs(k[1] - key[1]) <= 2 for k in V) for V in votes[1:]):
            i = key[1]
            out.append((*v, "".join(c for c, _ in want[max(0, i - 6):i]) + "｜" + "".join(c for c, _ in want[i:i + 6])))
    for n in (1, 2, 3, 4, 5):                                    # 連著講兩次的：字幕也跟著錯的時候，上面比不出來
        for i in range(len(want) - 2 * n + 1):
            x = ws[i:i + n]
            if x == ws[i + n:i + 2 * n] and n > 1 and a + edge < want[i][1] < b - edge:
                out.append((want[i][1], "重複", "".join(c for c, _ in want[i:i + 2 * n]), ""))
    return out


def recheck(job_path, say=lambda m: None, alive=lambda: True, step=24, at=None):
    """整支重聽（at 有值時只聽那幾秒附近）。→ [(成品秒, 多／少／重複, 字, 前後文)]"""
    import bilingual
    import ears
    ch, ctx = bilingual.lines(job_path)
    work, edl = ctx["work"], ST._read(os.path.join(ctx["work"], "edl_final.json"), {})
    chars = []
    for x in ch:
        T = [c for c in _num(x["text"]) if HAN.match(c)]
        chars += [(c, x["o"] + (x["oe"] - x["o"]) * (i + .5) / len(T)) for i, c in enumerate(T)]
    total, out, t, W_ = sum(e - s for _, s, e in ctx["spans"]), [], 0.0, []
    if at is None:
        while t < total:
            W_.append((t, min(total, t + step + 3)))
            t += step
    else:
        W_ = [(max(0, x - 7), min(total, x + 7)) for x in at]
    for a, b in W_:
        if not alive():
            break
        if any(a <= q < b for _, q in chars):
            say(f"重聽剪好的影片… {int(a // 60)}:{int(a % 60):02d}")
            rows = ears.cut_audio(work, ctx["spans"], edl.get("mute"), a, b)["rows"]
            H = [[(c, w["s"]) for w in W for c in _num(w["t"]) if HAN.match(c)] for _, W in rows]
            if H:
                out += compare(chars, H, a, b)
    keep = []
    for x in sorted(out):
        if not any(abs(x[0] - y[0]) < 1 and x[1] == y[1] for y in keep):
            keep.append(x)
    return keep


MEND = """這支影片剪好後重聽了一遍，下面這幾處可能是重複講、講錯沒剪乾淨。每一處都有聽到的字，前面是成品的第幾秒。
判斷要不要剪：
- 同一個詞或同一句連講兩次、講到一半改口、卡住的字（足、足足夠）：剪掉講得不順的那一次，留順的。
- 本來就是這樣講的不要剪：疊字和加強語氣（慢慢、非常非常、看看）、聽錯的、專有名詞。拿不準就不要剪。
- from、to 是要剪掉的範圍（成品秒數），從一個字的開頭剪到下一個要留的字的開頭。
只輸出 JSON 陣列：[{"i": 編號, "from": 秒, "to": 秒}]，都不用剪就 []。"""


def _snap(work, c, t, cache, r=.3):
    """剪在沒聲音的地方：t 附近最近的停頓；沒有就回 None，不可以剪在字上"""
    L = [min(max(t, a + .02), b - .02) for a, b in quiet(work, c, max(0, t - r), t + r, cache, .04)]
    return min(L, key=lambda x: abs(x - t)) if L else None


def cut_out(work, a, b, cache):
    """成品的 a～b 秒拿掉（同一段裡）。→ 剪了沒。字的去留一起改，字幕才不會留著"""
    ep, at = os.path.join(work, "edl_final.json"), 0.0
    edl = ST._read(ep, {})
    seq = [list(q) for q in edl.get("seq") or []]
    for i, (c, s, e) in enumerate(seq):
        if at <= a and b <= at + e - s + .01:
            x, y = _snap(work, c, s + a - at, cache), _snap(work, c, s + b - at, cache)
            if x is None or y is None or y - x < .08:
                return False
            seq[i:i + 1] = [q for q in ([c, s, round(x, 3)], [c, round(y, 3), e]) if q[2] - q[1] > .05]
            on, wk = set(edl.get("seq_on") or []), (edl.get("state") or {}).get("wkeep") or {}
            ph = ST._read(os.path.join(work, "phrases.json"), [])
            W = [(w, x < (w["s"] + w["e"]) / 2 < y) for p in ph for k, w in enumerate(p["words"]) if w["c"] == c and f"{p['id']}:{k}" in on and x - 5 < (w["s"] + w["e"]) / 2 < y + 5]
            lost, near = [c_ for w, z in W if z for c_ in _num(w["t"]) if HAN.match(c_) and c_ not in FILL], "".join(_num(w["t"]) for w, z in W if not z)
            if lost and sum(c_ in near for c_ in lost) < .75 * len(lost):      # 剪掉的字，旁邊要還留著一份才是重複；沒有就是真的內容
                return False
            for p in ph:
                for k, w in enumerate(p["words"]):
                    if w["c"] == c and x < (w["s"] + w["e"]) / 2 < y:
                        on.discard(f"{p['id']}:{k}")
                        wk.setdefault(str(p["id"]), [bool(q) for q in p.get("wkeep") or [True] * len(p["words"])])[k] = False
            edl.pop("_saved_by", None)
            ST._write(ep, {**edl, "seq": seq, "seq_on": [q for q in edl.get("seq_on") or [] if q in on], "zoom": [z for z in edl.get("zoom") or [] if list(z) != [c, s, e]]})
            return True
        at += e - s
    return False


def mend(job_path, L, say=lambda m: None, most=16):
    """重聽發現的重複、沒剪乾淨的，請 Claude 判斷後剪掉，每一刀都再聽一次，變差就退回去 → (修好的, 剩下的)"""
    import bilingual
    import brain
    import ears
    T = [x for x in L if x[1] in ("重複", "多")][:most]
    if not T or not brain.usable():
        return [], L
    ctx = bilingual.lines(job_path)[1]
    work = ctx["work"]
    ep, cache = os.path.join(work, "edl_final.json"), {}
    edl = ST._read(ep, {})
    if not edl.get("seq") or edl.get("cuts") or edl.get("extra"):   # 使用者自己動過的不要碰
        return [], L
    say("Claude 正在看哪些要剪掉…")
    B = []
    for i, x in enumerate(T, 1):
        rows = ears.cut_audio(work, ctx["spans"], edl.get("mute"), max(0, x[0] - 5), x[0] + 5)["rows"]
        B.append(f"{i}. {x[0]:.1f} 秒附近，{'連講兩次' if x[1] == '重複' else '字幕沒有、但聽得到'}「{x[2]}」\n" + "\n".join("  聽法：" + " ".join(f"[{w['s']:.2f}]{w['t']}" for w in W) for _, W in rows[:2]))
    m = re.search(r"\[.*\]", brain.ask(MEND + "\n\n" + "\n".join(B), "剪完檢查：修重複和口誤"), re.S)
    try:
        C = sorted(((int(q["i"]), float(q["from"]), float(q["to"])) for q in (json.loads(m.group(0)) if m else [])), key=lambda q: -q[1])
    except (ValueError, KeyError, TypeError):
        C = []
    good = []
    for i, a, b in C:                                            # 從後面往前剪，前面的秒數才不會跑掉
        if not 1 <= i <= len(T) or not .08 <= b - a <= 8 or abs(a - T[i - 1][0]) > 6:
            continue
        was = [(p, open(p, "rb").read()) for p in (ep,)]
        if not cut_out(work, a, b, cache):
            continue
        bad = [y for y in recheck(job_path, say, at=[a]) if y[1] == "少" or y[1] == T[i - 1][1] and y[2] == T[i - 1][2]]
        if bad:
            for p, x in was:
                with open(p + ".tmp", "wb") as f:
                    f.write(x)
                os.replace(p + ".tmp", p)
            continue
        good.append(T[i - 1])
    if good:
        import longcut
        longcut.smooth(work)
        gone = {id(x) for x in good}
        L = [(x[0] - sum(b - a for i, a, b in C if 1 <= i <= len(T) and id(T[i - 1]) in gone and a < x[0]), *x[1:]) for x in L if id(x) not in gone]
    return sorted(good), L


def check_all(job_path, say=lambda m: None, alive=lambda: True):
    """重聽 → 修 → 給使用者看的話"""
    L = recheck(job_path, say, alive)
    try:
        good, L = mend(job_path, L, say) if alive() else ([], L)
    except Exception as e:  # noqa: BLE001                       沒登入、用量到上限：照樣列出來給他看
        print("自動修略過：", repr(e)[:200], flush=True)
        good = []
    return ("重聽後自己修掉 " + str(len(good)) + " 處：" + "、".join(f"{int(x[0] // 60)}:{int(x[0] % 60):02d}「{x[2]}」" for x in good) + "\n" if good else "") + (tell(L) if L or not good else "其他地方都跟字幕一樣。")


def shaky(job_path, say=lambda m: None):
    """用到的實景和蓋上去的畫面，哪些會晃 → [(成品秒, 幾倍)]"""
    import reel
    import steady
    ctx = ST.context(job_path)
    work, edl, out, at = ctx["work"], ST._read(os.path.join(ctx["work"], "edl_final.json"), {}), [], 0.0
    if not edl.get("seq"):
        return []
    steady.scan(work, len(ctx["clips"]), say)
    for c, s, e in ctx["spans"]:
        if reel.ranges([[c, s, e]], edl.get("mute")):
            k, t = steady.shaky(work, c, s, e)
            if k > 1.15:
                out.append((at + t - s, k))
        at += e - s
    A = ST._read(os.path.join(work, "assets.json"), {})
    for p in ST._read(os.path.join(work, "placements.json"), []):
        a, o = A.get(p.get("key")) or {}, ST.mark_time(ctx["spans"], p["c"], p["t"]) if p.get("mode") == "full" and p.get("c") is not None else None
        if o is None or a.get("type") != "video" or a.get("alpha") or "並排" in str(a.get("title")):       # 並排畫面本來就會滑進來
            continue
        n, pv = "a" + p["key"], os.path.join(work, "asset_pv", p["key"] + ".mp4")
        src = pv if os.path.exists(pv) else a.get("path") or ""
        if not os.path.exists(steady._path(work, n)) and os.path.exists(src):
            say("找晃到的畫面…")
            steady._scan(src, steady._path(work, n))
        k, t = steady.shaky(work, n, 0, float(p["dur"]))
        if k > 1.15:
            out.append((o + t, k))
    return sorted(out)


def tell_shaky(L):
    return "" if not L else f"\n畫面會晃的有 {len(L)} 處，換掉或剪短：" + "、".join(f"{int(t // 60)}:{int(t % 60):02d}" for t, _ in L[:20])


def tell(L):
    if not L:
        return "剪完重聽了一遍，跟字幕一樣，沒有重複也沒有剪到字。"
    return f"剪完重聽了一遍，這 {len(L)} 處請你聽一下：\n" + "\n".join(f"{int(t // 60)}:{int(t % 60):02d} " + {"多": "多了", "少": "少了", "重複": "講了兩次"}[k] + f"「{x}」" + (f"（{c}）" if c else "") for t, k, x, c in L[:20])


def run(job_path, say=lambda m: None, alive=lambda: True):
    """收停頓 → 接點修順 → 重聽"""
    import claude_pack
    import longcut
    work = os.path.join(os.path.dirname(os.path.abspath(job_path)), "work")
    say("收掉停太久的地方…")
    claude_pack.backup(work, "收停頓之前")
    r, br = tighten(work), breathe(work)
    if r["處"] or br:
        longcut.smooth(work)
    else:
        claude_pack.merge_top(work)
    return (f"收掉 {r['處']} 處停頓，短了 {r['秒']} 秒。\n" if r["處"] else "沒有停太久的地方。\n") + (f"接得太緊的 {br} 處補了換氣。\n" if br else "") + check_all(job_path, say, alive) + tell_shaky(shaky(job_path, say))
