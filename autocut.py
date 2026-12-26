# -*- coding: utf-8 -*-
"""照風格剪主影片：檔案一丟進來就照使用者的手法剪（roughcut.py 呼叫），剪輯器裡的「照我的風格剪」也走這裡。
直式：用 reel.py 那套（看全部原始鏡頭 → 挑 → 試剪 → 看試片 → 改到好），做好再攤到主時間軸，每樣東西都能再改：
  鏡頭 → edl_final.json 的 seq（照順序播的原片範圍）、mute（只要畫面的）、zoom（推近的）、seq_on（剪好當下留著的字，之後刪字補字都跟它比）
  字 → marks.json 的字卡，設計的畫面 → 素材和 placements.json，音效 → marks.json，配樂 → studio.json
橫式：走 edit_ai 的「全部一次做」（提示裡有風格）。剛匯入時由 headless 在背景開剪輯器來做。"""
import json
import os
import re
import shutil
import subprocess
import sys
import time

import studio as ST

BASE = os.path.dirname(os.path.abspath(__file__))
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def ready(job_path):
    """→ (直式嗎, 有沒有這個方向的風格)"""
    import styles
    work = os.path.join(os.path.dirname(os.path.abspath(job_path)), "work")
    c = ST._read(os.path.join(work, "clips.json"), [{}])[0]
    tall = (c.get("h") or 0) > (c.get("w") or 0)
    return tall, bool(styles.fits(tall))


def apart(parts, gap=.08, least=.3):
    """主時間軸上同一秒原片只能出現一次：後面重複的部分拿掉"""
    out = []
    for c, s, e in parts:
        free = [(s, e)]
        for k, a, b in out:
            if k == c:
                free = [y for x in free for y in ((x[0], min(x[1], a - gap)), (max(x[0], b + gap), x[1])) if y[1] - y[0] > .02] if any(x[0] < b + gap and x[1] > a - gap and not (abs(x[0] - b) < .011) for x in free) else free
        if free:
            a, b = max(free, key=lambda x: x[1] - x[0])
            if b - a >= min(least, e - s - .01):
                out.append([c, round(a, 3), round(b, 3)])
    return out


def run(job_path, sounds=(), say="", prog=lambda m: None, alive=lambda: True, style="auto"):
    """直式 → {applied, use, reply}"""
    import reel
    r = reel.make(job_path, say, sounds, False, prog, alive, None, style or "auto", main=True)
    if not r or not alive():
        return None
    prog("放到時間軸…")
    n = lay(job_path, r["first"])
    out = {"count": n, "bad": [], "found": [], "say": r["use"].get("note") or "照你的風格剪好了", "go": 0}
    ST._write(os.path.join(os.path.dirname(os.path.abspath(job_path)), "work", "claude", "applied.json"), out)
    return {"applied": out, "use": {**r["use"], "note": ""}, "reply": out["say"]}


def states(phrases, loud, texts=()):
    """有聲音的片段 → 每個字留不留（status、wkeep、seq_on）"""
    status, wkeep, on = {}, {}, []
    for p in phrases:
        k = []
        for i, w in enumerate(p["words"]):
            m = (w["s"] + w["e"]) / 2
            q = any(c == w["c"] and s <= m < e for c, s, e in loud) and not any(c == w["c"] and s - .3 <= m < e for c, s, e in texts)
            k.append(int(q))
            if q:
                on.append(f"{p['id']}:{i}")
        status[str(p["id"])] = "K" if any(k) else "D"
        if any(k) and not all(k):
            wkeep[str(p["id"])] = k
    return status, wkeep, on


def shots(job_path):
    """現在影片的每個鏡頭 → [(成品起, 迄, 第幾支, 原片起, 迄, 靜音, 推近)]"""
    import reel
    ctx = ST.context(job_path)
    e, at, out = ST._read(os.path.join(ctx["work"], "edl_final.json"), {}), 0.0, []
    for c, s, t in ctx["spans"]:
        out.append((round(at, 2), round(at + t - s, 2), c + 1, round(s, 2), round(t, 2), bool(reel.ranges([[c, s, t]], e.get("mute"))), bool(reel.zooms([[c, s, t]], e.get("zoom")))))
        at += t - s
    return out


def set_shots(job_path, L):
    """整支照這個鏡頭清單重排。L：[{"clip","s","e","mute","zoom"}]。→ 問題（空的就是好了）"""
    import reel
    ctx = ST.context(job_path)
    work, clips, parts, mute, zoom, bad = ctx["work"], ctx["clips"], [], [], [], []
    for i, x in enumerate(L):
        try:
            c, s, e = int(x["clip"]) - 1, float(x["s"]), float(x["e"])
        except (KeyError, TypeError, ValueError):
            bad.append(f"第 {i + 1} 個看不懂：{json.dumps(x, ensure_ascii=False)}")
            continue
        if not 0 <= c < len(clips) or s < 0 or e - s < .04 or s > clips[c]["duration"] - .1:
            bad.append(f"第 {i + 1} 個超出原片")
            continue
        e = min(e, clips[c]["duration"] - .03)
        k = next((n for n, (q, a, b) in enumerate(parts) if q == c and min(e, b) - max(s, a) > .03), None)
        if k is not None:
            bad.append(f"第 {i + 1} 個和第 {k + 1} 個用到同一秒原片，同一秒只能出現一次")
            continue
        r = [c, round(s, 3), round(e, 3)]
        parts.append(r)
        mute += [r] if x.get("mute") else []
        zoom += [r] if x.get("zoom") else []
    if bad or not parts:
        return bad or ["沒有鏡頭"]
    phrases = ST._read(os.path.join(work, "phrases.json"), [])
    status, wkeep, on = states(phrases, [p for p in parts if not reel.ranges([p], mute)])
    ep = os.path.join(work, "edl_final.json")
    edl = ST._read(ep, {})
    ST._write(ep, {"_saved_by": "claude", "_saved_at": time.strftime("%Y-%m-%d %H:%M:%S"), "_notes": edl.get("_notes", {}), "state": {"status": status, "wkeep": wkeep}, "nocut": False, "seq": parts, "seq_on": on, "mute": mute, "zoom": zoom})
    return []


def lay(job_path, rid):
    """剪好的那一支 → 主時間軸"""
    import aigen
    import assets as AS
    import claude_pack as CP
    import reel
    proj = os.path.dirname(os.path.abspath(job_path))
    work = os.path.join(proj, "work")
    it = next(x for x in reel._items(work) if x["id"] == rid)
    R = ST._read(os.path.join(reel.rdir(work, rid), "plan.json"), {})
    CP.backup(work)                                              # 「還原上次修改」可以回到原本的粗剪
    old, parts = it["parts"], apart(it["parts"])
    at = lambda t: ST.src_time(old, t + .01)                     # 成品的秒數 → 原片的位置  # noqa: E731
    phrases = ST._read(os.path.join(work, "phrases.json"), [])
    loud = [p for p in parts if not reel.ranges([p], it.get("mute"))]
    texts = [(x["c"], x["s"], x["e"] if x["c2"] == x["c"] else 1e9) for x in it.get("texts") or []]
    status, wkeep, on = states(phrases, loud, texts)
    ep = os.path.join(work, "edl_final.json")
    edl = ST._read(ep, {})
    zoom = reel.framing(old, it["gfx"], it.get("clips") or [], [], 20)[1] + reel.zooms(old, it.get("zoom"))
    ST._write(ep, {"_saved_by": "style", "_saved_at": time.strftime("%Y-%m-%d %H:%M:%S"), "_notes": edl.get("_notes", {}), "state": {"status": status, "wkeep": wkeep}, "nocut": False,
                   "seq": parts, "seq_on": on, "mute": it.get("mute") or [], "zoom": [old[i] for i in sorted(set(zoom))]})
    marks = [m for m in ST._read(os.path.join(work, "marks.json"), []) if m.get("source") != "style" and m.get("kind") not in ("text", "sfx", "insert") and not str(m.get("id", "")).startswith("cl")]
    seq = str(int(time.time()))[-6:]
    for i, x in enumerate(it.get("texts") or []):
        a, b = ST.out_time(old, x["c"], x["s"]), ST.out_time(old, x["c2"], x["e"])
        marks.append({"id": f"st{seq}t{i}", "kind": "text", "source": "style", "c": x["c"], "t": round(x["s"], 2), "dur": round(max(.5, (b if b and b > (a or 0) else (a or 0) + 1.5) - (a or 0)), 2),
                      "text": x["t"], "hl": x.get("hl") or "", "style": "white", "cx": .5, "cy": .62, "s": .62, "anim_in": "none", "anim_out": "none"})
    for i, x in enumerate(it.get("sfx") or []):
        if not x.get("cta"):
            c, t = at(x["t"])
            marks.append({"id": f"st{seq}s{i}", "kind": "sfx", "source": "style", "c": c, "t": round(t, 2), "p": x["p"], "vol": .6})
    ST._write(os.path.join(work, "marks.json"), marks)
    pls = [p for p in ST._read(os.path.join(work, "placements.json"), []) if p.get("source") not in ("style", "auto", "ai", "claude")]
    aigen.setup(proj, job_path)
    d = os.path.join(work, "motion")
    os.makedirs(d, exist_ok=True)
    for i, g in enumerate(it["gfx"]):                            # 動畫重拍成整段那麼長，時間軸上拉長拉短才不會停格就消失
        c, t = at(g["s"])
        fp = os.path.join(d, f"st_{seq}{i}.webm")
        page = reel._page(R, g["name"])
        reel._film(page, reel.rdir(work, rid), 1080, 1920, max(.6, g["e"] - g["s"]), fp, max(1.0, ST.out_size()[0] / 1080))
        a = AS.add_file(proj, fp, re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", re.sub(r"(?is)<style.*?</style>", "", R["html"][g["name"]]))).strip()[:24] or "設計的畫面", "broll")
        more = {}
        if "pic/" not in page:
            with open(fp[:-5] + ".html", "w", encoding="utf-8") as f:
                f.write(page)
            more["html"] = fp[:-5] + ".html"
        aigen.patch_asset(a["key"], motion=True, alpha=True, claude=True, **more)
        pls.append({"key": a["key"], "c": c, "t": round(t, 2), "source": "style", "how": "Claude", "mode": "pip", "x": 0, "y": 0, "w": 1, "dur": round(g["e"] - g["s"], 2), "anim_in": "none", "anim_out": "none" if g["full"] else "fade"})
    cache = {a["path"]: a for a in ST._read(os.path.join(work, "assets.json"), {}).values()}
    for x in it.get("clips") or []:                              # 蓋上去的 B 畫面
        a, ss = cache.get(x["path"]), float(x.get("ss") or 0)
        if a and ss > .1:                                        # 從中間開始的先切出來
            fp = os.path.join(d, f"st_{seq}b{len(pls)}.mp4")
            subprocess.run([ST.FF, "-y", "-v", "error", "-ss", f"{ss:.3f}", "-i", x["path"], "-t", f"{x['e'] - x['s'] + .2:.3f}", "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p", "-c:a", "aac", fp], stdin=subprocess.DEVNULL, creationflags=NOWIN, timeout=300)
            a = AS.add_file(proj, fp, a.get("title") or "B 畫面", "broll") if os.path.exists(fp) else None
        if a:
            c, t = at(x["s"])
            pls.append({"key": a["key"], "c": c, "t": round(t, 2), "source": "style", "how": "Claude", "mode": "full", "dur": round(x["e"] - x["s"], 2)})
    ST._write(os.path.join(work, "placements.json"), pls)
    ST.save_settings(work, {"bgm": it.get("bgm") or "", "bgm_segs": []})
    sp = os.path.join(work, "shorts.json")                       # 這支是主影片，不留在精華裡
    sh = ST._read(sp, {})
    ST._write(sp, {**sh, "items": [x for x in sh.get("items", []) if x["id"] != rid]})
    shutil.rmtree(reel.rdir(work, rid), ignore_errors=True)
    return {k: v for k, v in {"鏡頭": len(parts), "字": len(it.get("texts") or []), "畫面": len(it["gfx"]), "音效": len(it.get("sfx") or []), "配樂": int(bool(it.get("bgm")))}.items() if v}


def headless(job_path, style="auto", prog=lambda m: None):
    """剛匯入、剪輯器還沒開：在背景開一個，做跟按「照我的風格剪」一樣的事"""
    import urllib.request
    p = subprocess.Popen([sys.executable, os.path.join(BASE, "editor_server.py"), job_path, "--no-browser"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         env=dict(os.environ, PYTHONIOENCODING="utf-8"), creationflags=NOWIN, text=True, encoding="utf-8", errors="replace")
    try:
        url = None
        for line in p.stdout:
            if m := re.search(r"http://localhost:(\d+)/", line):
                url = f"http://127.0.0.1:{m.group(1)}"
                break
        if not url:
            raise RuntimeError("剪輯器沒有開起來")
        import threading
        threading.Thread(target=lambda: [None for _ in p.stdout], daemon=True).start()

        def ask(u, d=None):
            q = urllib.request.Request(url + u, None if d is None else json.dumps(d).encode(), {"Content-Type": "application/json"})
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(q, timeout=60) as r:
                return json.loads(r.read())
        r = ask("/api/claude_run", {"task": "style", "say": json.dumps({"style": style})})
        if r.get("error"):
            raise RuntimeError(r["error"])
        t0 = time.time()
        while time.time() - t0 < 5400:
            time.sleep(1.5)
            j = ask("/api/claude_job")
            if not j.get("running"):
                break
            prog(j.get("msg") or "Claude 正在照你的風格剪…")
        else:
            raise RuntimeError("超過 90 分鐘還沒做完，先停下來")
        if j.get("error"):
            raise RuntimeError(j["error"])
        return j
    finally:
        p.terminate()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
