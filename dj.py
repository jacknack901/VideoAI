"""DJ 混音：把章節配樂混成一條連續的音樂（work\\mix\\*.m4a），預覽和輸出都用這一條。全部在本機算，不花用量。
聽歌  study()   抓每一拍、每小節第一拍、調性、能量、可以無縫重播的位置（記在 config\\dj_index.json）
選歌  arrange() 從 Claude 給的候選裡，挑拍速和調性接得起來的順序；章節比歌長很多就再接一首
排程  layout()  換歌點落在小節第一拍；拍速差不多的歌拉到同一個速度
混音  render()  接歌時兩首對拍重疊，低音在換歌點交接；拍速差太多或要停音樂時，前一首用回音收掉
"""
import glob
import hashlib
import os
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor

import studio as ST

IDX = os.path.join(ST.BASE, "config", "dj_index.json")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
VER, SR, AR, HOP = 5, 44100, 22050, 256
LOUD = -20.0                     # 混好的音樂一律這個響度，輸出和預覽再調音量
MAXS = .07                       # 最多變速 7%，聽不出來
MAJ, MIN = (6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88), (6.33, 2.68, 3.52, 5.38, 2.6, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17)
LOCK = threading.Lock()


def pcm(path, sr, ch, af=None, t=None):
    import numpy as np
    c = [ST.FF, "-v", "error", *(["-t", str(t)] if t else []), "-i", path, "-vn", *(["-af", af] if af else []), "-ac", str(ch), "-ar", str(sr), "-f", "f32le", "-"]
    r = subprocess.run(c, capture_output=True, creationflags=NOWIN)
    x = np.frombuffer(r.stdout, np.float32)
    if len(x) < sr * ch * 2:
        raise ValueError("讀不到聲音：" + os.path.basename(path) + " " + r.stderr.decode("utf-8", "replace")[-200:])
    return x[:len(x) // ch * ch].reshape(-1, ch) if ch > 1 else x


# ------------------------------------------------------------------ 聽歌
def spec(y, n, hop):
    import numpy as np
    m = (len(y) - n) // hop
    w = np.hanning(n).astype(np.float32)
    v = np.lib.stride_tricks.sliding_window_view(y, n)[::hop][:m]
    return np.concatenate([np.abs(np.fft.rfft(v[i:i + 2000] * w, axis=1)).astype(np.float32) for i in range(0, m, 2000)])


def study(path):
    """→ {bpm, beats, down 第一個小節第一拍是第幾拍, sure 拍子穩不穩, key 0~11, minor, ks, lufs, en 每拍能量, loop [從第幾拍, 到第幾拍], d}"""
    import numpy as np
    y = pcm(path, AR, 1, t=260)
    dur, fps = len(y) / AR, AR / HOP
    S = spec(np.pad(y, (512, 512)), 1024, HOP)
    f = np.fft.rfftfreq(1024, 1 / AR)
    L = np.log1p(S * 8)
    dif = np.maximum(0, np.diff(L, axis=0, prepend=L[:1]))
    on, lo = dif.mean(1), dif[:, f < 160].mean(1)
    k = np.ones(65) / 65
    on = np.maximum(0, on - np.convolve(on, k, "same"))
    lo = np.maximum(0, lo - np.convolve(lo, k, "same"))
    g = np.hanning(7)
    env = np.convolve(on / (on.std() + 1e-9) + .6 * lo / (lo.std() + 1e-9), g / g.sum(), "same")
    # 拍速：自相關，加上兩倍、四倍的位置一起看
    n = len(env)
    F = np.fft.rfft(env - env.mean(), 2 * n)
    ac = np.fft.irfft(F * np.conj(F))[:n]
    ac = ac / (np.arange(n, 0, -1) + 1e-9)
    ac /= ac[0]
    bp = np.exp(np.linspace(np.log(62), np.log(185), 900))
    lag = 60 * fps / bp
    at = lambda q: np.interp(q, np.arange(n), ac)  # noqa: E731
    sc = (at(lag) + .7 * at(lag * 2) + .5 * at(lag * 4) + .25 * at(lag * 8)) * np.exp(-.5 * (np.log2(bp / 115) / .75) ** 2)
    per = float(lag[int(np.argmax(sc))])
    # 一拍一拍追
    D, bk = env.copy(), np.full(n, -1)
    a, b = int(round(per * .6)), int(round(per * 1.6))
    off = np.arange(-b, -a + 1)
    pen = -28 * np.log(-off / per) ** 2
    for i in range(b, n):
        q = D[i + off] + pen
        j = int(np.argmax(q))
        D[i] = env[i] + q[j]
        bk[i] = i + off[j]
    i = int(n - b + np.argmax(D[-b:]))
    bt = []
    while i >= 0:
        bt.append(i)
        i = bk[i]
    bt = np.array(bt[::-1], float)
    for q in range(len(bt)):                                    # 影格之間再對準一點
        i = int(bt[q])
        if 0 < i < n - 1:
            u, v, w = env[i - 1], env[i], env[i + 1]
            bt[q] += np.clip(.5 * (u - w) / (u - 2 * v + w - 1e-9), -.5, .5)
    bt /= fps
    # 大部分的歌拍速固定：整首一起對出最準的速度和起點，誤差不會累積；再一小段一小段檢查真的對得上
    tm, e0 = np.arange(n) / fps, np.maximum(0, env - np.median(env))
    e0 = np.minimum(e0, np.percentile(e0, 98))
    fs = fps / per * np.linspace(.965, 1.035, 1401)
    W = np.exp(-2j * np.pi * np.outer(fs, tm)) @ e0
    W2 = np.exp(-4j * np.pi * np.outer(fs, tm)) @ e0
    f0 = float(fs[np.argmax(np.abs(W) + .5 * np.abs(W2))])
    ph = (tm * f0) % 1
    fold = np.convolve(np.tile(np.bincount((ph * 48).astype(int), e0, 48), 3), [.25, .5, .25], "same")[48:96]
    p0 = (int(np.argmax(fold)) + .5) / 48
    hit, w = [], max(1, int(8 * fps / f0))
    for i in range(0, n - w // 2, w // 2):
        q = e0[i:i + w]
        if q.sum() < .25 * e0.mean() * w:
            continue
        fo = np.convolve(np.tile(np.bincount((ph[i:i + w] * 24).astype(int), q, 24), 3), [.25, .5, .25], "same")[24:48]
        d = np.abs((np.arange(24) + .5) / 24 - p0)
        d = np.minimum(d, 1 - d)
        hit.append(fo[d < .09].max() > .8 * fo.max())
    sure = float(np.mean(hit)) if hit else 0.0
    if sure >= .7:                                              # 重拍還是反拍：大鼓和貝斯在哪邊，哪邊就是重拍（鈸常常在反拍，會騙人）
        v = 0.0
        for a_, b_, w_ in ((0, 130, 2), (130, 400, .4), (400, 2000, .3)):
            e = dif[:, (f >= a_) & (f < b_)].mean(1)
            e = np.maximum(e, np.maximum(np.append(e[1:], 0), np.append(0, e[:-1])))
            q = [np.interp((np.arange(1, int(dur * f0) - 1) + p0 + h) / f0 * fps, np.arange(n), e[:n]).mean() + 1e-9 for h in (0, .5)]
            v += w_ * np.log(q[0] / q[1])
        if v < -.25:
            p0 = (p0 + .5) % 1
        bt = (np.arange(int(np.ceil(-p0)), int(dur * f0) + 1) + p0) / f0
    bt = bt[(bt >= 0) & (bt < dur - .02)]
    if len(bt) < 12:
        raise ValueError("太短")
    bpm = 60 * f0 if sure >= .7 else 60 / float(np.median(np.diff(bt)))
    # 每一拍的特徵：和弦、頻段、能量
    S2 = spec(np.pad(y, (2048, 2048)), 4096, 1024)
    f2 = np.fft.rfftfreq(4096, 1 / AR)
    C = np.zeros((len(S2), 12), np.float32)
    for i in np.where((f2 > 110) & (f2 < 2200))[0]:
        C[:, int(round(12 * np.log2(f2[i] / 440) + 69)) % 12] += np.sqrt(S2[:, i])
    ed = np.concatenate([[0], np.searchsorted(f, (110, 220, 450, 900, 1800, 3600, 7200)), [len(f)]])
    B = np.stack([L[:, u:v].mean(1) for u, v in zip(ed[:-1], ed[1:])], 1)
    cut = np.append(bt, min(dur, 2 * bt[-1] - bt[-2]))
    m = lambda X, r: np.stack([X[int(u * r):max(int(u * r) + 1, int(v * r))].mean(0) if int(u * r) < len(X) else X[-1] for u, v in zip(cut[:-1], cut[1:])])  # noqa: E731
    ch, ba = m(C, AR / 1024), m(B, fps)
    rm = np.array([np.sqrt((y[int(u * AR):int(v * AR)] ** 2).mean() + 1e-12) for u, v in zip(cut[:-1], cut[1:])])
    db = 20 * np.log10(rm)
    ch = ch - ch.mean(1, keepdims=True)
    ch /= np.linalg.norm(ch, axis=1, keepdims=True) + 1e-9
    bn = (ba - ba.mean(0)) / (ba.std(0) + 1e-6)
    # 小節第一拍：低音重、和弦在這裡換
    at_ = lambda e: np.array([e[max(0, int(t * fps) - 2):int(t * fps) + 3].max() for t in bt])  # noqa: E731
    chg = np.append(0, 1 - (ch[1:] * ch[:-1]).sum(1))
    z = lambda q: (q - q.mean()) / (q.std() + 1e-9)  # noqa: E731
    w = z(at_(lo)) + .35 * z(at_(on)) + 1.3 * z(chg)
    down = int(np.argmax([w[i::4].mean() for i in range(4)]))
    # 調性
    P = np.sqrt(S2).mean(0)
    H = np.zeros(12)
    for i in np.where((f2 > 100) & (f2 < 2000))[0]:
        H[int(round(12 * np.log2(f2[i] / 440) + 69)) % 12] += P[i]
    al = sorted(((float(np.corrcoef(np.roll(t, i), H)[0, 1]), i, mi) for mi, t in ((0, MAJ), (1, MIN)) for i in range(12)), reverse=True)
    # 可以用的範圍（去掉開頭空白、結尾淡出），找重播時最像的兩個位置
    ok = np.where(db > np.median(db) - 9)[0]
    u0, u1 = int(ok[0]), int(ok[-1]) + 1
    X = np.concatenate([ch * 1.4, bn * .35], 1)
    best = None
    ds = [i for i in range(down, len(bt) + 1, 4) if u0 <= i <= u1]
    for e in ds:
        for s in ds:
            ln = e - s
            if ln < 16 or ln < .4 * (u1 - u0):
                break
            dd = [np.linalg.norm(X[s + q] - X[e + q]) for q in range(-4, 4) if s + q >= 0 and e + q < len(X)]
            if len(dd) < 3:
                continue
            v = float(np.mean(dd)) - .5 * ln / max(1, u1 - u0) - (.25 if ln % 32 == 0 else .15 if ln % 16 == 0 else .06 if ln % 8 == 0 else 0) + abs(db[s] - db[e - 1]) * .03
            if best is None or v < best[0]:
                best = (v, s, e)
    if best is None:
        s = ds[0] if ds else u0
        best = (9, s, max(s + 4, s + (u1 - s) // 4 * 4))
    r = subprocess.run([ST.FF, "-hide_banner", "-nostats", "-t", "260", "-i", path, "-vn", "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NOWIN).stderr
    try:
        lu = float(r[r.rindex("I:") + 2:].split()[0])
    except (ValueError, IndexError):
        lu = -14.0
    return {"d": round(float(dur), 2), "bpm": round(float(bpm), 3), "sure": round(sure, 2), "down": down, "use": [u0, u1], "loop": [int(best[1]), int(best[2])], "ls": round(float(best[0]), 2), "key": al[0][1], "minor": al[0][2],
            "ks": round(al[0][0], 2), "lufs": max(-40.0, lu), "beats": [round(float(t), 4) for t in bt], "en": [round(float(q), 1) for q in db]}


def know(paths, root, say=lambda m: None):
    """→ {歌: 特徵}。聽過的不再聽"""
    with LOCK:
        al = ST._read(IDX, {})
        out, todo = {}, []
        for p in dict.fromkeys(paths):
            fp = ST.sound_path(root, p)
            if not p or not os.path.exists(fp):
                continue
            k = f"{VER}|{p}|{os.path.getsize(fp)}"
            if k in al:
                out[p] = al[k]
            else:
                todo.append((p, k, fp))

        def one(x):
            try:
                return x, study(x[2])
            except Exception as e:  # noqa: BLE001   太短、讀不到
                return x, {"bad": str(e)[:80]}
        if todo:
            with ThreadPoolExecutor(3) as ex:
                for i, (x, v) in enumerate(ex.map(one, todo)):
                    say(f"聽節拍和調性 {i + 1}/{len(todo)}（只有第一次）")
                    al[x[1]] = out[x[0]] = v
            os.makedirs(os.path.dirname(IDX), exist_ok=True)
            ST._write(IDX, {k: v for k, v in al.items() if k.startswith(f"{VER}|")})
    return {p: v for p, v in out.items() if "bad" not in v}


def wheel(x, sh=0):
    """五度圈的位置：相鄰的調混在一起好聽"""
    return ((x["key"] + sh + (3 if x["minor"] else 0)) * 7) % 12, x["minor"]


def clash(a, sa, b, sb):
    (p, m), (q, n) = wheel(a, sa), wheel(b, sb)
    d = min((p - q) % 12, (q - p) % 12)
    return d + (.5 if m != n else 0)


def near(a, b):
    """兩首的拍速差幾 %（一首是另一首的兩倍也算）→ (差, 倍率)"""
    return min(((abs(a["bpm"] / (b["bpm"] * k) - 1), k) for k in (1, .5, 2)), key=lambda x: x[0] + (.02 if x[1] != 1 else 0))


# ------------------------------------------------------------------ 選歌
def alike(al, info, n=5):
    """素材庫裡和候選最像的歌（拍速、大小調、調性），候選不夠輪的時候用"""
    x = info[al[0]]
    c = [(near(x, y)[0] * 8 + (.6 if y["minor"] != x["minor"] else 0) + clash(x, 0, y, 0) * .08, p) for p, y in info.items() if p not in al and y["sure"] >= .7 and y["d"] >= 24 and near(x, y)[0] <= 1.5 * MAXS]
    return [p for _, p in sorted(c)[:n]]


def arrange(segs, sents, total, info):
    """從候選挑接得順的組合。章節比歌長很多時，在句子開頭再接一首，不會一直重播同一段"""
    rows = []
    for i, s in enumerate(segs):
        end = segs[i + 1]["o"] if i + 1 < len(segs) else total
        al = [p for p in s["alts"] if p in info] or ([s["p"]] if s["p"] in info else [])
        if not s["p"] or not al:
            rows.append((s, al))
            continue
        cap = max(45.0, 1.9 * sum(info[p]["d"] for p in al[:3]) / len(al[:3]))
        n = min(6, max(1, int(-(-(end - s["o"]) // cap))))
        rows.append((s, al))
        last = s["o"]
        for k in range(1, n):
            want = s["o"] + (end - s["o"]) * k / n
            c = [x for x in sents if last + 20 < x["o"] < end - 20]
            if not c:
                break
            x = min(c, key=lambda q: abs(q["o"] - want))
            last = x["o"]
            rows.append(({**s, "c": x["c"], "t": round(x["t"], 2), "o": x["o"], "name": f"{s['name']} {k + 1}"[:14]}, al))
    # 動態規劃：候選順位、拍速、調性、不要重複，一起算
    prev = {None: (0.0, [])}
    for s, al in rows:
        cur, more = {}, alike(al, info) if al and s["p"] else []
        for p in al + more if s["p"] else [""]:
            for q, (c, path) in prev.items():
                w = c
                if p:
                    w += (.22 * al.index(p) if p in al else 1.0 + .08 * more.index(p)) + (.5 if info[p]["sure"] < .7 else 0) + 1.8 * (p in path[-4:]) + .7 * (p in path[:-4])
                    if q:
                        d = near(info[q], info[p])[0]
                        w += 1.1 if d > 2 * MAXS else d * 5
                        w += .16 * min(clash(info[q], 0, info[p], h) + .5 * abs(h) for h in (-1, 0, 1))
                if p not in cur or w < cur[p][0]:
                    cur[p] = (w, path + [p])
        prev = cur
    best = min(prev.values(), key=lambda x: x[0])[1]
    keep = [i for i, p in enumerate(best) if not i or p != best[i - 1] or rows[i][0]["name"][-2:-1] != " "]       # 接出來的如果還是同一首，就不用多列一段
    rows, best = [rows[i] for i in keep], [best[i] for i in keep]
    return [{**s, "p": p, "alts": ([p] + [x for x in al if x != p])[:6] if p else []} for (s, al), p in zip(rows, best)]


# ------------------------------------------------------------------ 排程
def cue(x):
    """進歌的位置：前面留得下重疊、後面有力的小節第一拍"""
    u0, u1 = x["use"]
    en, ds = x["en"], [i for i in range(x["down"], u1, 4) if i >= u0]
    if not ds:
        return u0
    lim = u0 + max(8, (x["loop"][1] - u0) * .45)
    m = lambda a: sum(a) / len(a) if a else -60  # noqa: E731
    c = [i for i in ds if i - u0 >= 8 and i <= lim] or [i for i in ds if i - u0 >= 4 and i <= lim] or ds[:1]
    return max(c, key=lambda i: min(6, m(en[i:i + 8]) - m(en[max(0, i - 8):i])) * .5 - (i - u0) * .04 + (.8 if (i - u0) % 16 == 0 else 0))


class Track:
    """一首歌放在時間軸上：從第 q 拍開始、放在 t0，必要時在接得起來的地方重播"""

    def __init__(self, x, q, t0, spd):
        self.x, self.q, self.t0, self.spd, self.b = x, q, t0, spd, x["beats"]
        a, e = x["loop"]
        self.a, self.e = a, e
        if q >= e - 4:
            self.q = q = a
        self.T = lambda i: self.b[i] if i < len(self.b) else self.b[-1] + (i - len(self.b) + 1) * 60 / x["bpm"]

    def pieces(self, t_from, t_to):
        """[(時間軸開始, 結束, 歌裡的秒數)]，涵蓋 t_from~t_to"""
        out, t, s = [], self.t0, self.T(self.q)
        back = max(0.0, min(s, (self.t0 - t_from) * self.spd))
        t, s = t - back / self.spd, s - back
        while t < t_to and len(out) < 400:
            e = self.T(self.e)
            out.append((t, t + (e - s) / self.spd, s))
            t, s = out[-1][1], self.T(self.a)
        return out

    def downs(self, t_to):
        out, t, i = [], self.t0, self.q
        while t < t_to + 8 and len(out) < 4000:
            if (i - self.x["down"]) % 4 == 0:
                out.append(t)
            t += (self.T(i + 1) - self.T(i)) / self.spd
            i += 1
            if i >= self.e:
                i = self.a
        return out


def layout(parts, total, info):
    """parts [(開始, 結束, 歌)] → [{p, tr, sh 升降半音, S 換歌點, end, how 怎麼接進來, L 前重疊, R 後重疊, beat}]"""
    seq = [{"o": a, "p": p if p in info else ""} for a, _, p in parts]
    out = [seq[0]] if seq else []
    for s in seq[1:]:                                           # 前後同一首（或都不放）就連著播
        if s["p"] != out[-1]["p"]:
            out.append(s)
    seq = out
    i = 0
    while i < len(seq):                                         # 拍速合得來的連成一組，用同一個速度
        if not seq[i]["p"]:
            i += 1
            continue
        x = info[seq[i]["p"]]
        lo, hi, js, seq[i]["k"] = x["bpm"] * (1 - MAXS), x["bpm"] * (1 + MAXS), [i], 1
        j = i + 1
        while x["sure"] >= .7 and j < len(seq) and seq[j]["p"]:
            y = info[seq[j]["p"]]
            if y["sure"] < .7:
                break
            ok = [k for k in (1, .5, 2) if max(lo, y["bpm"] * k * (1 - MAXS)) <= min(hi, y["bpm"] * k * (1 + MAXS))]
            if not ok:
                break
            k = min(ok, key=lambda k: abs((lo + hi) / 2 / (y["bpm"] * k) - 1) + (.03 if k != 1 else 0))
            lo, hi, seq[j]["k"] = max(lo, y["bpm"] * k * (1 - MAXS)), min(hi, y["bpm"] * k * (1 + MAXS)), k
            js.append(j)
            j += 1
        es = [info[seq[q]["p"]]["bpm"] * seq[q]["k"] for q in js]
        T = min(hi, max(lo, sum(es) / len(es)))
        for q, e in zip(js, es):
            seq[q].update(spd=T / e, beat=60 / T, g=i)
        i = j if j > i else i + 1
    S, prev = 0.0, None
    for i, s in enumerate(seq):
        o = 0.0 if i == 0 else s["o"]
        if prev and prev["p"]:                                  # 換歌點：前一首離這句最近的小節第一拍
            ds = [t for t in prev["tr"].downs(o) if t > prev["S"] + 2]
            c = min(ds, key=lambda t: abs(t - o + .1)) if ds else o
            S = c if abs(c - o) <= max(1.3, 2.1 * prev["beat"]) and c < total - 1 else o
        else:
            S = o
        s["S"] = S
        if prev:
            prev["end"] = S
        if s["p"]:
            x = info[s["p"]]
            s["sh"] = 0
            q = cue(x)
            if prev and prev["p"]:
                y = info[prev["p"]]
                cs = {h: clash(y, prev["sh"], x, h) for h in (0, 1, -1)}
                h = min(cs, key=lambda h: cs[h] + (1.2 if h else 0))
                s["sh"] = h if x["ks"] > .6 and y["ks"] > .6 else 0
                same = prev.get("g") == s.get("g")
                s["how"] = "beat" if same else "soft" if min(x["sure"], y["sure"]) < .7 else "echo"
                s["clash"] = cs[s["sh"]]
            else:
                s["how"], s["clash"] = "start", 0
                if i == 0:
                    ds = [k for k in range(x["down"], x["use"][1], 4) if k >= x["use"][0]]
                    q = ds[0] if ds else x["use"][0]
            s["tr"] = Track(x, q, S, s["spd"])
        else:
            s["how"] = "stop"
        prev = s
    if seq:
        seq[-1]["end"] = total
    for i, s in enumerate(seq):                                 # 每個接點重疊多久
        a, b = (seq[i - 1]["end"] - seq[i - 1]["S"] if i else 0), s["end"] - s["S"]
        bt = s.get("beat") or .5
        if s["how"] == "beat":
            pre = (s["tr"].T(s["tr"].q) - s["tr"].T(s["tr"].x["use"][0])) / s["spd"]
            n = 16 if s["clash"] <= 1.5 and a > 40 * bt and b > 40 * bt else 8 if s["clash"] <= 3 else 4
            n = next((k for k in (n, 8, 4, 2) if k <= n and k * bt <= pre + .02 and k * bt < a * .45), 1)
            s["L"], s["R"] = n * bt, min(max(4, n / 2 if n == 16 else n) * bt, b * .45)
        elif s["how"] == "soft":
            pre = s["tr"].T(s["tr"].q) / s["spd"]
            s["L"], s["R"] = min(3.0, pre, a * .4), min(2.0, b * .4)
        else:
            s["L"], s["R"] = 0.0, 0.0
    return seq


# ------------------------------------------------------------------ 混音
def bands(x, lo, hi):
    """拆成低、中、高，三個加起來等於原本"""
    import numpy as np
    n = len(x)
    N = 1 << int(np.ceil(np.log2(n + 4096)))
    F = np.fft.rfft(x, N, axis=0)
    f = np.fft.rfftfreq(N, 1 / SR)
    g = lambda c: (1 / (1 + (f / c) ** 6)).astype(np.float32)[:, None]  # noqa: E731
    a = np.fft.irfft(F * g(lo), N, axis=0)[:n].astype(np.float32)
    b = np.fft.irfft(F * g(hi), N, axis=0)[:n].astype(np.float32)
    return a, b - a, x - b


_RB = None


def stretched(fp, spd, sh, gain, x):
    """變速（不變調）、升降半音、調到同樣響度、讓出人聲的頻段"""
    global _RB
    import numpy as np
    if _RB is None:
        _RB = " rubberband " in subprocess.run([ST.FF, "-hide_banner", "-filters"], capture_output=True, text=True, creationflags=NOWIN).stdout
    af = [f"aresample={SR}", "aformat=channel_layouts=stereo"]
    mv = abs(spd - 1) > .0005 or sh
    if mv:
        af.append(f"rubberband=tempo={spd:.6f}:pitch={2 ** (sh / 12):.6f}:pitchq=quality" if _RB else f"atempo={spd:.6f}")
    y = pcm(fp, SR, 2, ",".join([*af, f"volume={gain:.2f}dB", "equalizer=f=2200:t=o:w=1.6:g=-2.5"]), t=262).copy()
    if mv:                                                      # 變速濾鏡會讓聲音晚一點點：和原本的對一下
        r = 200
        e = lambda z, s: np.maximum(0, np.diff(np.log1p(np.abs(z[:len(z) // (s // r) * (s // r)]).reshape(-1, s // r).mean(1) * 30)))  # noqa: E731
        a = e(pcm(fp, AR, 1, f"volume={gain:.2f}dB", t=60)[:, None][:, 0], 22000)
        b = e(y[:int(SR * 60 / spd)].mean(1), 44000)
        n = int(min(len(a) / spd * 22000 / AR * AR / 22000, len(b)))
        ta = np.arange(n) * (44000 / r) / SR * spd * AR / (22000 // r) - 0
        a2 = np.interp(ta, np.arange(len(a)), a)
        F = np.fft.irfft(np.conj(np.fft.rfft(a2 - a2.mean(), 2 * n)) * np.fft.rfft(b[:n] - b[:n].mean(), 2 * n))
        m = 40
        c = np.concatenate([F[-m:], F[:m]])
        d = int(np.argmax(c)) - m
        d = int(round(d * (44000 // r)))
        y = y[d:] if d > 0 else np.pad(y, ((-d, 0), (0, 0)))
    return y


def play(tr, y, t0, t1):
    """把這首歌從 t0 到 t1 的聲音排出來，重播的接縫用短的交叉淡化"""
    import numpy as np
    n = int(round((t1 - t0) * SR))
    out = np.zeros((n, 2), np.float32)
    f = int(.05 * SR)
    x4 = int((tr.T(tr.a) - tr.T(tr.a - 4)) / tr.spd * SR) if tr.x["ls"] > .35 and tr.a >= 4 else 0       # 前後不太像的，就用一整個小節慢慢換過去
    ps = tr.pieces(t0, t1)
    for k, (a, b, s) in enumerate(ps):
        i0, src = int(round((a - t0) * SR)), int(round(s / tr.spd * SR))
        ln = int(round((b - t0) * SR)) - i0
        h = min(x4 or f, src) if k else 0
        tail = f * 6 if k + 1 < len(ps) and not x4 else 0
        g = y[src - h:src + ln + tail]
        if not len(g):
            continue
        w = np.ones(len(g), np.float32)
        if h:
            w[:h] = np.sin(np.linspace(0, np.pi / 2, h))
        if len(g) > ln + h:                                     # 前一輪的尾音留一點，不會突然斷掉
            m = len(g) - ln - h
            w[ln + h:] = np.cos(np.linspace(0, np.pi / 2, m)) ** 2 * .8
            z = min(f, ln)
            w[ln + h - z:ln + h] *= np.linspace(1, .8, z)
        elif k + 1 < len(ps):
            m = min(x4 or f, len(g))
            w[-m:] *= np.cos(np.linspace(0, np.pi / 2, m))
        g = g * w[:, None]
        i = i0 - h
        if i < 0:
            g, i = g[-i:], 0
        g = g[:max(0, n - i)]
        out[i:i + len(g)] += g
    return out


def slip(z, t0, S, bt):
    """這段聲音的拍子比格線晚幾秒"""
    import numpy as np
    m, n, h = z.mean(1), 512, 128
    k = (len(m) - n) // h
    if k < 200:
        return None
    e = np.log1p(5 * np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(m, n)[::h][:k] * np.hanning(n), axis=1)))
    e = np.maximum(0, np.diff(e, axis=0)).mean(1)
    e = np.maximum(0, e - np.median(e))
    p = (((t0 - S + (np.arange(len(e)) * h + 384) / SR) / bt) % 1 * 96).astype(int)
    f = np.convolve(np.tile(np.bincount(p, e, 96)[:96], 3), np.hanning(7), "same")[96:192]
    d = (np.arange(96) + .5) / 96
    d = np.where(d > .5, d - 1, d) * bt
    w = np.where(np.abs(d) < .035, f, 0)                        # 只看拍點附近，避免抓到反拍
    i = int(np.argmax(w))
    return float(d[i]) if w[i] > 0 and f[i] >= f[i - 1] and f[i] >= f[(i + 1) % 96] and abs(d[i]) < .028 else None      # 抓不準就不動


def render(parts, total, root, out, say=lambda m: None, fade=3.0):
    """→ 每個接點怎麼接的說明。分段算、邊算邊寫，長影片也不吃記憶體"""
    import numpy as np
    info = know([p for *_, p in parts], root, say)
    seq = layout(parts, total, info)
    if not any(s["p"] for s in seq):
        raise ValueError("找不到配樂檔")
    tmp = out + ".part.m4a"
    pr = subprocess.Popen([ST.FF, "-y", "-v", "error", "-f", "s16le", "-ar", str(SR), "-ac", "2", "-i", "-", "-c:a", "aac", "-b:a", "224k", "-movflags", "+faststart", tmp],
                          stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN)
    N = int(round(total * SR))
    buf, at = np.zeros((0, 2), np.float32), 0                   # buf 從第 at 個取樣開始，還沒寫出去的

    def flush(upto):
        nonlocal buf, at
        k = min(max(0, upto - at), len(buf))
        if k:
            pr.stdin.write((np.clip(buf[:k], -.98, .98) * 32767).astype("<i2").tobytes())
            buf, at = buf[k:], at + k

    def add(x, i):
        nonlocal buf
        x = x[:max(0, N - i)]
        need = i + len(x) - at - len(buf)
        if need > 0:
            buf = np.concatenate([buf, np.zeros((need, 2), np.float32)])
        buf[i - at:i - at + len(x)] += x
    rep, pv = [], None
    for i, s in enumerate(seq):
        nx = seq[i + 1] if i + 1 < len(seq) else None
        rep.append({"t": round(s["S"], 2), "p": s["p"], "how": s["how"], "spd": round(s.get("spd", 1), 3), "sh": s.get("sh", 0), "bpm": round(60 / s["beat"], 1) if s.get("beat") else 0})
        flush(int(max(0, s["S"] - s["L"] - 1) * SR))
        if not s["p"]:
            pv = None
            continue
        say(f"混音 {i + 1}/{len(seq)}")
        x = info[s["p"]]
        bt, L = s["beat"], s["L"]
        R = nx["R"] if nx else 0.0
        t0, t1 = max(0.0, s["S"] - L), min(total, s["end"] + R)
        y = stretched(ST.sound_path(root, s["p"]), s["spd"], s["sh"], LOUD - x["lufs"], x)
        if s["how"] == "beat" and pv:                           # 兩首的拍點再對準到幾毫秒
            w8 = 8 * bt
            a, b = max(0.0, s["S"] - w8), s["S"] + w8
            d = slip(play(pv[0], pv[1], a, b), a, s["S"], bt), slip(play(s["tr"], y, s["S"] - L, s["S"] + 2 * w8), s["S"] - L, s["S"], bt)
            if None not in d:
                s["tr"].t0 += max(-.025, min(.025, d[0] - d[1]))
        pv = (s["tr"], y)
        z = play(s["tr"], y, t0, t1)
        del y
        # 忽大忽小的歌拉平一點
        h = SR // 2
        m = max(1, len(z) // h)
        q = np.sqrt((z[:m * h].reshape(m, -1) ** 2).mean(1) + 1e-9) if len(z) >= h else np.array([.05])
        q = 20 * np.log10(np.convolve(np.pad(q, 6, "edge"), np.ones(13) / 13, "valid"))
        z *= (10 ** (np.interp(np.arange(len(z)) / h - .5, np.arange(len(q)), np.clip((LOUD - q) * .6, -5, 5)) / 20)).astype(np.float32)[:, None]
        tt = lambda a, b: slice(max(0, int((a - t0) * SR)), max(0, min(len(z), int((b - t0) * SR))))  # noqa: E731
        ramp = lambda a, b, n0, off: np.clip((np.arange(n0) / SR + off - a) / max(.001, b - a), 0, 1).astype(np.float32)[:, None]  # noqa: E731
        up, dn = lambda r: np.sin(r * np.pi / 2), lambda r: np.cos(r * np.pi / 2)
        if s["how"] in ("beat", "soft") and L > 0:              # 進：先聽到中高音，低音等到換歌點才進來
            w = tt(t0, s["S"] + bt)
            lo, mi, hi = bands(z[w], 170, 2500)
            n0 = len(lo)
            z[w] = lo * up(ramp(s["S"] - bt * .5, s["S"] + .01, n0, t0)) + mi * up(ramp(t0, s["S"], n0, t0)) + hi * up(ramp(t0, s["S"] - L * .3, n0, t0)) if s["how"] == "beat" else z[w] * up(ramp(t0, s["S"] + bt * .5, n0, t0))
        else:
            k = min(len(z), int((.35 if i == 0 else .012) * SR))
            z[:k] *= np.linspace(0, 1, k, dtype=np.float32)[:, None]
        E = s["end"]
        if nx is None:                                          # 整支的結尾
            w = tt(E - fade, E)
            z[w] *= dn(ramp(0, 1, z[w].shape[0], 0) * 0 + np.linspace(0, 1, max(1, z[w].shape[0]), dtype=np.float32)[:, None])
        elif nx["how"] in ("beat", "soft"):
            a = max(t0, E - nx["L"] - .02)
            w = tt(a, t1)
            n0 = z[w].shape[0]
            if nx["how"] == "beat":
                lo, mi, hi = bands(z[w], 170, 2500)
                z[w] = lo * dn(ramp(E - bt * .5, E + .01, n0, a)) + mi * dn(ramp(E - nx["L"] * .5, E + R, n0, a)) + hi * dn(ramp(E - nx["L"] * .7, E + R * .7, n0, a))
            else:
                z[w] *= dn(ramp(a, t1, n0, a))
        else:                                                   # 回音收掉：最後兩拍低音先走，最後一拍變成越來越小的回音
            a = max(t0, E - 2 * bt)
            w = tt(a, E)
            lo, mi, hi = bands(z[w], 220, 5000)
            n0 = len(lo)
            z[w] = lo * dn(ramp(a, E, n0, a)) + mi + hi * dn(ramp(a, E, n0, a) * .7)
            d = int(bt * .75 * SR)
            src = z[max(0, len(z) - d):].copy()
            k = min(len(src), int(.01 * SR))
            src[:k] *= np.linspace(0, 1, k)[:, None]
            src[-k:] *= np.linspace(1, 0, k)[:, None]
            ec = np.zeros((d * 5, 2), np.float32)
            for j in range(5):
                l1, m1, h1 = bands(src, 220 + 90 * j, 4000 - 550 * j)
                ec[j * d:j * d + len(m1)] += m1 * (.5 if nx["p"] else .62) * .55 ** j
            k = min(len(z), int(.02 * SR))
            z[-k:] *= np.linspace(1, 0, k, dtype=np.float32)[:, None]
            add_at = int(round(E * SR))
            add(z, int(round(t0 * SR)))
            add(ec, add_at)
            continue
        add(z, int(round(t0 * SR)))
    if at + len(buf) < N:
        buf = np.concatenate([buf, np.zeros((N - at - len(buf), 2), np.float32)])
    flush(N)
    pr.stdin.close()
    er = pr.stderr.read().decode("utf-8", "replace")
    if pr.wait() or not os.path.exists(tmp):
        raise RuntimeError("混音存檔失敗：" + er[-200:])
    os.replace(tmp, out)
    return rep


# ------------------------------------------------------------------ 給剪輯器和輸出用
def key(parts, total, root):
    def sz(p):
        try:
            return os.path.getsize(ST.sound_path(root, p)) if p else 0
        except OSError:
            return -1
    return hashlib.md5(repr((VER, [(round(a, 1), p, sz(p)) for a, _, p in parts], round(total, 1))).encode()).hexdigest()[:14]


def ensure(work, parts, total, root, say=lambda m: None):
    """同樣的內容只混一次 → (檔案, 說明)"""
    d = os.path.join(work, "mix")
    os.makedirs(d, exist_ok=True)
    k = key(parts, total, root)
    fp, js = os.path.join(d, k + ".m4a"), os.path.join(d, k + ".json")
    if not os.path.exists(fp) or not os.path.exists(js):
        ST._write(js, render(parts, total, root, fp, say))
        for f in sorted(glob.glob(os.path.join(d, "*.m4a")), key=os.path.getmtime)[:-4]:   # 留最近 4 份，復原時不用重混
            for q in (f, f[:-4] + ".json"):
                try:
                    os.remove(q)
                except OSError:
                    pass
    return fp, ST._read(js, [])
