"""一鍵配樂：依影片章節換配樂。
1. index()  在本機聽過素材庫每一首（快慢、強弱、明暗、大小調），結果記在 config\\music_index.json，不花用量
2. plan()   把逐字稿（有時間）和歌單交給 Claude 分章節、選曲；沒登入 Claude 就用 local() 自己配
3. dj.py    把這些歌混成一條連續的音樂（對拍、對調、低音交接、無縫重播），預覽和輸出都用它
結果放在 studio.json 的 bgm_segs：[{id, c, t, p, name, mood, alts}]，每段播到下一段開始；p 是空的代表這段刻意不放音樂
"""
import json
import os
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

import studio as ST

IDX = os.path.join(ST.BASE, "config", "music_index.json")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SR = 11025
MAJ, MIN = (6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88), (6.33, 2.68, 3.52, 5.38, 2.6, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17)


# ------------------------------------------------------------------ 聽音樂
def listen(path):
    """→ {d 長度, bpm, busy 節奏密度, bright 明亮度, minor 是不是小調, lead 開頭空白秒數}"""
    import numpy as np
    d = float(subprocess.run([ST.FP, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path], capture_output=True, text=True, creationflags=NOWIN).stdout.strip() or 0)
    raw = subprocess.run([ST.FF, "-v", "error", "-t", "75", "-i", path, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True, creationflags=NOWIN).stdout
    x = np.frombuffer(raw, np.float32)
    if len(x) < SR * 5:
        raise ValueError("太短或讀不到")
    N, H = 1024, 256
    n = (len(x) - N) // H
    fr = np.lib.stride_tricks.sliding_window_view(x, N)[::H][:n] * np.hanning(N).astype(np.float32)
    S = np.abs(np.fft.rfft(fr, axis=1)).astype(np.float32)
    rms = np.sqrt((S ** 2).mean(axis=1))
    loud = np.where(rms > rms.max() * .03)[0]
    lead = float(loud[0] * H / SR) if len(loud) else 0.0
    L = np.log1p(S * 10)
    flux = np.maximum(0, np.diff(L, axis=0)).mean(axis=1)
    flux = flux - np.convolve(flux, np.ones(33) / 33, "same")
    fps = SR / H
    F = np.fft.rfft(flux, 2 * len(flux))
    ac = np.fft.irfft(F * np.conj(F))[:len(flux)]
    lags = np.arange(int(fps * 60 / 180), int(fps * 60 / 60) + 1)
    bpms = 60 * fps / lags
    bpm = float(bpms[np.argmax(ac[lags] * np.exp(-.5 * (np.log2(bpms / 112) / .8) ** 2))])
    pk = (flux[1:-1] > flux[:-2]) & (flux[1:-1] >= flux[2:]) & (flux[1:-1] > flux.std() * .9)
    f = np.fft.rfftfreq(N, 1 / SR)
    P = S.mean(axis=0)
    ch = np.zeros(12)
    for i in np.where((f > 100) & (f < 2000))[0]:
        ch[int(round(12 * np.log2(f[i] / 440) + 69)) % 12] += P[i]
    best = max((float(np.corrcoef(np.roll(t, k), ch)[0, 1]), m) for m, t in ((0, MAJ), (1, MIN)) for k in range(12))
    return {"d": round(d, 1), "bpm": round(bpm), "busy": round(float(pk.sum() / (len(flux) / fps)), 2), "bright": round(float((P * f).sum() / max(P.sum(), 1e-9))), "minor": best[1], "lead": round(lead, 2)}


def index(sounds, root, say=lambda m: None):
    """歌單（同一首在不同合輯裡只留一個），每首附上聽出來的特徵"""
    old = ST._read(IDX, {})
    al, seen = [], set()
    for s in ST.usable_bgm(sounds):
        k = re.sub(r"\(.*?\)|（.*?）|^\d+[_ ]|[^\w\u3040-\u9fff]", "", title(s["p"])).lower()
        if k not in seen:
            seen.add(k)
            al.append(s["p"])

    def one(p):
        fp = ST.sound_path(root, p)
        try:
            k = f"{p}|{os.path.getsize(fp)}"
            return p, k, old.get(k) or listen(fp)
        except Exception:  # noqa: BLE001   讀不到的就不用
            return p, None, None
    out, new, n = [], dict(old), 0
    with ThreadPoolExecutor(4) as ex:
        for p, k, v in ex.map(one, al):
            n += 1
            say(f"聽配樂 {n}/{len(al)}（只有第一次要聽）") if k and k not in old else None
            if v and v["d"] >= 15:
                new[k] = v
                out.append({"p": p, **v})
    if new != old:
        os.makedirs(os.path.dirname(IDX), exist_ok=True)
        ST._write(IDX, new)
    for key in ("busy", "bright"):                              # 和整個歌單比，分三等
        v = sorted(x[key] for x in out)
        for x in out:
            x[key + "3"] = sum(x[key] > v[int(len(v) * q)] for q in (.33, .67)) if len(v) > 2 else 1
    return out


def title(p):
    return re.sub(r"^\d+[_ ]+", "", os.path.splitext(os.path.basename(p.replace("\\", "/")))[0])


NOTE = "C C# D Eb E F F# G Ab A Bb B".split()


def feel(x, k=None):
    b = f"{k['bpm']:.0f}拍 {NOTE[k['key']]}{'m' if k['minor'] else ''}" if k else f"{x['bpm']}拍 {'小調' if x['minor'] else '大調'}"
    return f"{b} {'疏鬆 適中 密集'.split()[x['busy3']]} {'低沉 適中 明亮'.split()[x['bright3']]} {x['d']:.0f}秒"


# ------------------------------------------------------------------ 影片
def sentences(ctx):
    """字幕行 → 一句一句（換配樂只會在句子開頭）"""
    out = []
    for x in ctx["lines"]:
        if x["st"] or not out or len(out[-1]["text"]) > 60:
            out.append({"c": x["ac"], "t": x["at"], "o": x["o"], "text": x["text"]})
        else:
            out[-1]["text"] += x["text"]
    return out


PROMPT = """你是影片配樂師。下面是剪好的影片逐字稿（編號 時間 內容）和可以用的歌單。請照內容分章節，每個章節配一首適合的背景音樂。
規則：
- 分 {lo}～{hi} 段，在話題真的轉換的地方換（開場、每個大主題、高潮、結論、結尾）。每段至少 {mins} 秒，太碎會很煩；排行榜這種重複的段落，好幾名合成一段。
- 第一段一定從第 1 行開始。相鄰兩段的感覺要有變化，但整支聽起來要像同一支影片；喜歡的曲子可以在後面再用一次。
- 情緒跟著內容：開場抓注意力，介紹時輕鬆不搶話，越貴越稀有就越有張力，搞笑和失敗用逗趣的，結尾收得舒服。要揭曉最重要的答案之前，可以有最多一段 5～20 秒完全不放音樂。
- 歌名看不出感覺的（例如「第3首」）就看後面的特徵：每分鐘拍數、調性、節奏疏密、音色、長度。
- 像 DJ 排歌單：這些歌會對拍混成一條，前後段的拍數盡量相差 10% 以內（一首是另一首的兩倍也可以），調性相近更好；情緒真的要大轉彎時才換到差很多的拍速。
- 每段給 5 首不同的候選，最適合的放第一個，彼此的感覺和拍數要接近。歌比章節短很多時，會照這份候選再接下一首。
只輸出 ``` 包起來的清單，一行一段：
開始的行號|章節名稱（8 字內）|想要的感覺（6 字內）|歌的編號,編號,編號,編號,編號
不放音樂的那段最後一欄寫 0

影片：{title}（{total}）

歌單（編號 歌名｜特徵）
{songs}

逐字稿
{text}
"""
mmss = lambda t: f"{int(t // 60)}:{int(t % 60):02d}"  # noqa: E731


def parse(text, sents, songs, total):
    m = re.findall(r"```[^\n]*\n(.*?)```", text, re.S)
    got = {}
    for ln in ("\n".join(m) if m else text).splitlines():
        g = re.match(r"^\s*(\d+)\s*\|([^|]*)\|([^|]*)\|([\d,，、\s]+)\s*$", ln)
        if not g or not 1 <= int(g.group(1)) <= len(sents):
            continue
        ids = [int(x) for x in re.findall(r"\d+", g.group(4))]
        al = [songs[i - 1]["p"] for i in ids if 1 <= i <= len(songs)]
        if al or ids == [0]:
            got[int(g.group(1)) - 1] = {"name": g.group(2).strip()[:12], "mood": g.group(3).strip()[:10], "p": al[0] if al else "", "alts": list(dict.fromkeys(al))[:6]}
    segs = [{**sents[i], **v} for i, v in sorted(got.items(), key=lambda x: sents[x[0]]["o"])]
    out = []
    for s in segs:
        if out and s["o"] - out[-1]["o"] < 4:                    # 太近的合併
            continue
        out.append(s)
    if not out or not any(s["p"] for s in out):
        raise ValueError("沒有排出可以用的配樂，請再按一次")
    out[0].update(c=sents[0]["c"], t=sents[0]["t"], o=0)
    return out


def pack(segs):
    k = str(int(time.time()))[-6:]
    return [{"id": f"bg{k}{i}", "c": s["c"], "t": round(s["t"], 2), "p": s["p"], "name": s["name"], "mood": s["mood"], "alts": s["alts"]} for i, s in enumerate(segs)]


def local(sents, songs, total):
    """沒有 Claude 時：在像標題的句子換段，依位置挑不同強度的曲子"""
    n = max(1, min(8, round(total / 100)))
    key = re.compile(r"第[一二三四五六七八九十\d]+[名個點]|接下來|再來|最後|首先|總結|結論")
    cut = [0]
    for i in range(1, n):
        want = total * i / n
        near = [k for k, s in enumerate(sents) if abs(s["o"] - want) < total / n * .35 and s["o"] - sents[cut[-1]]["o"] > 25]
        if near:
            cut.append(min(near, key=lambda k: abs(sents[k]["o"] - want) - (30 if key.search(sents[k]["text"]) else 0)))
    wish = lambda i: 2 if i == 0 else 0 if i == len(cut) - 1 and len(cut) > 2 else 2 if i == len(cut) - 2 else 1  # noqa: E731
    used, rows = [], []
    for i, k in enumerate(cut):
        al = sorted(range(len(songs)), key=lambda j: (abs(songs[j]["busy3"] - wish(i)) + (3 if j in used else 0) + songs[j]["minor"] * .5 + (1 if re.match(r"第\d+首", title(songs[j]["p"])) else 0), j))[:6]
        used.append(al[0])
        rows.append(f"{k + 1}|第 {i + 1} 段|{'平穩 適中 有活力'.split()[wish(i)]}|{','.join(str(j + 1) for j in al)}")
    return "```\n" + "\n".join(rows) + "\n```"


def plan(job_path, sounds, root, say=lambda m: None):
    """→ (bgm_segs, 用量或 None)"""
    import claude_call as CC
    import dj
    ctx = ST.context(job_path)
    sents = sentences(ctx)
    if not sents:
        raise ValueError("影片裡還沒有字幕，先做粗剪或上字幕")
    songs = index(sounds, root, say)
    if not songs:
        raise ValueError("素材庫的 BGM 資料夾裡還沒有可以用的配樂（15 秒以上）")
    info = dj.know([x["p"] for x in songs], root, say)
    total = ctx["total"]
    use = None
    import brain
    brain.need()
    if brain.only():
        say("Claude 分章節、選配樂…")
        pr = PROMPT.format(lo=max(1, min(4, int(total // 60))), hi=max(1, min(12, round(total / 55))), mins=12 if total < 90 else 30, title=ctx["job"].get("title", ""), total=mmss(total),
                           songs="\n".join(f"{i + 1} {title(x['p'])[:34]}｜{feel(x, info.get(x['p']))}" for i, x in enumerate(songs)),
                           text="\n".join(f"{i + 1} {mmss(s['o'])} {s['text']}" for i, s in enumerate(sents)))
        text, use = CC.call(pr, "一鍵配樂", system="你是資深影片配樂師。只輸出使用者要求的清單，不要解釋。")
    else:
        say("用電腦自己配樂…")
        text = local(sents, songs, total)
    return pack(dj.arrange(parse(text, sents, songs, total), sents, total, info)), use


# ------------------------------------------------------------------ 輸出
def seg_out(spans, s):
    """一段配樂在剪後時間軸的開始位置；那句被剪掉了就用後面最近的片段"""
    o = ST.out_time(spans, s["c"], s["t"])
    if o is not None:
        return o
    acc, best = 0.0, None
    for c, a, b in spans:
        k = (c - s["c"], a - s["t"])
        if k >= (0, 0) and (best is None or k < best[0]):
            best = (k, acc)
        acc += b - a
    return best[1] if best else None


def segments(segs, full, start=0.0, length=None):
    """→ [(開始, 結束, 路徑)]，時間是主影片剪後時間。精華短片用 start、length 取出其中一段"""
    total = sum(b - a for _, a, b in full)
    al = sorted(((o, s) for s in segs for o in [seg_out(full, s)] if o is not None), key=lambda x: x[0])
    if not al:
        return []
    end = start + (length if length is not None else total)
    out = []
    for i, (o, s) in enumerate(al):
        a, b = 0.0 if i == 0 else o, al[i + 1][0] if i + 1 < len(al) else total
        a, b = max(a, start), min(b, end)
        if b - a > .05:
            out.append((a - start, b - start, s["p"]))
    return out


def pushes(work, spans, body):
    """插入的片段會把後面往後推 → [(主影片剪後時間, 秒數)]"""
    al, out = ST._read(os.path.join(work, "assets.json"), {}), []
    for m in ST._read(os.path.join(work, "marks.json"), []):
        if m.get("kind") == "insert" and m.get("key") in al:
            t = body if m.get("end") else ST.mark_time(spans, m["c"], m["t"])
            out.append((seg_out(spans, m) or body if t is None else t, float(m.get("dur") or 2)))
    return out


def timeline(job_path):
    """預覽用：→ ([(開始, 結束, 歌)], 總長)，時間軸上看到的時間。音樂會多做結尾卡那幾秒"""
    import finish
    ctx = ST.context(job_path)
    segs = ST.settings(ctx["work"])["bgm_segs"]
    if not segs or not any(s["p"] for s in segs):
        return [], 0.0
    body = sum(b - a for _, a, b in ctx["spans"])
    pu = pushes(ctx["work"], ctx["spans"], body)
    cfg, brand, _ = finish.settings(ctx["job"], ctx["kind"])
    import automarks
    end = None if automarks.end_done(ctx["work"]) and ctx["kind"] == "long" else finish.asset(ctx["job"].get("brand"), (brand.get("endcard") or {}).get(ctx["kind"]))
    total = body + sum(d for _, d in pu) + ((finish.card_len(end, (cfg.get("end_card") or {}).get("seconds", 3))) if end else 0)
    return place(segments(segs, ctx["spans"]), pu, total), round(total, 2)


def place(bods, pu, total):
    push = lambda o, eq: sum(d for t, d in pu if t < o - .05 or eq and t <= o + .05)  # noqa: E731
    return [(0.0 if i == 0 else a + push(a, True), total if i == len(bods) - 1 else b + push(b, True), p) for i, (a, b, p) in enumerate(bods)]
