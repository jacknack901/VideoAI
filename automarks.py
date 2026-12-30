"""Brand auto-marks: e.g. long videos — say 「A賞」 → the A賞 label pops up; say 「IG」 → IG profile picture.
Rules live in brands/<brand>/brand.json → "auto_marks". The marks go into work/marks.json (kind "image"),
so they show up in the editor (標記 tab / transcript chips) where they can be moved or deleted.
"""
import json
import os
import re
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

# where an image mark sits: (left/right, x margin as share of W, y as share of H)
POS = {
    "below_logo": ("left", 0.03, 0.24),
    "top_right_below": ("right", 0.03, 0.15),
    "top_left": ("left", 0.03, 0.04),
    "top_right": ("right", 0.03, 0.04),
    "bottom_left": ("left", 0.03, 0.62),
    "bottom_right": ("right", 0.03, 0.62),
    "center": ("center", 0.0, 0.30),
}


def brand_of(job):
    b = job.get("brand")
    if not b:
        return None, {}
    p = os.path.join(BASE, "brands", b, "brand.json")
    return b, (json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {})


def kind_of(job, clips):
    import frame
    return frame.kind(job, clips)


def generate(job_path, force=False):
    """add/refresh automatic marks for the project's brand. Marks the user edited are kept."""
    import roughcut as R
    proj = os.path.dirname(os.path.abspath(job_path))
    work = os.path.join(proj, "work")
    job = json.load(open(job_path, encoding="utf-8"))
    clips = json.load(open(os.path.join(work, "clips.json"), encoding="utf-8"))
    bname, brand = brand_of(job)
    rules = [r for r in (brand.get("auto_marks") or []) if kind_of(job, clips) in (r.get("show_on") or ["long", "short"])]
    meta_p = os.path.join(work, "automarks.json")
    sig = json.dumps([bname, rules], ensure_ascii=False, sort_keys=True)
    meta = json.load(open(meta_p, encoding="utf-8")) if os.path.exists(meta_p) else {}
    if not force and meta.get("sig") == sig:
        return 0
    mp = os.path.join(work, "marks.json")
    marks = json.load(open(mp, encoding="utf-8")) if os.path.exists(mp) else []
    marks = [m for m in marks if not (m.get("auto") and not m.get("edited"))]   # drop old untouched auto marks
    removed = set(meta.get("removed", []))
    phrases = json.load(open(os.path.join(work, "phrases.json"), encoding="utf-8"))
    edl_p = os.path.join(work, "edl_final.json")
    R.apply_edl(phrases, json.load(open(edl_p, encoding="utf-8")) if os.path.exists(edl_p) else {})
    added = 0
    for ri, r in enumerate(rules):
        rx = re.compile(r["match"])
        last = {}
        for p in phrases:
            if p.get("status") != "K":
                continue
            ws = [w for w, k in zip(p["words"], p.get("wkeep") or [True] * len(p["words"])) if k]
            text, owner = "", []
            for w in ws:
                text += w["t"]
                owner += [w] * len(w["t"])
            for mt in rx.finditer(text):
                w = owner[mt.start()]
                img = r["image"]
                for gi, g in enumerate(mt.groups() or [], 1):
                    img = img.replace("{%d}" % gi, (g or "").upper())
                if "{" in img or not os.path.exists(os.path.join(BASE, "brands", bname, img)):
                    continue
                key = f"{ri}:{img}"
                t = w["s"]
                if key in last and (w["c"], t) < (last[key][0], last[key][1] + r.get("min_gap", 15)) and w["c"] == last[key][0]:
                    continue
                mid = f"a{ri}_{w['c']}_{t:.2f}"
                if mid in removed:
                    continue
                last[key] = (w["c"], t)
                marks.append({"id": mid, "kind": "image", "c": w["c"], "t": round(t, 2), "brand": bname, "file": img,
                              "pos": r.get("position", "below_logo"), "size_pct": r.get("size_pct", 20),
                              "dur": r.get("dur", 4.0), "auto": r.get("name", "自動"), "label": mt.group(0)})
                added += 1
    marks.sort(key=lambda x: (x["c"], x["t"]))
    json.dump(marks, open(mp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    meta["sig"] = sig
    json.dump(meta, open(meta_p, "w", encoding="utf-8"), ensure_ascii=False)
    return added


END = "endcard"


def end_done(work):
    """結尾畫面已經排在時間軸上，或使用者刪掉了 → 輸出時不要再加一次品牌結尾卡"""
    import studio as ST
    return any(m.get("end") or m.get("id") == END for m in ST._read(os.path.join(work, "marks.json"), [])) or END in (ST._read(os.path.join(work, "automarks.json"), {}).get("removed") or [])


def endmark(job_path):
    """長片：品牌的結尾影片（brands/<品牌>/endcard_long.mp4）自動排在時間軸最後面，看得到、可以刪。
    標記的 end 是真：永遠在最後面，不看 c、t。刪掉就不再加（automarks.json 的 removed）→ 有沒有改"""
    import subprocess
    import assets as AS
    import studio as ST
    work = os.path.join(os.path.dirname(os.path.abspath(job_path)), "work")
    job, clips = ST._read(job_path, {}), ST._read(os.path.join(work, "clips.json"), [])
    bname, brand = brand_of(job)
    if not clips or kind_of(job, clips) != "long":
        return False
    mp, ap = os.path.join(work, "marks.json"), os.path.join(work, "assets.json")
    marks, al = ST._read(mp, []), ST._read(ap, {})
    f = os.path.join(BASE, "brands", bname or "_", (brand.get("endcard") or {}).get("long") or "_")
    old = next((m for m in marks if m.get("id") == END), None)
    if not bname or not f.lower().endswith((".mp4", ".mov", ".webm")) or not os.path.isfile(f) or not old and END in (ST._read(os.path.join(work, "automarks.json"), {}).get("removed") or []):
        return False
    key = AS.file_key(f)
    if old and old.get("key") == key and key in al:
        return False
    d = round(AS.dur(f), 3)
    if d < .5:
        return False
    th = f"asset_thumbs/{key}_0.jpg"
    os.makedirs(os.path.join(work, "asset_thumbs"), exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{min(d / 2, 5):.2f}", "-i", f, "-frames:v", "1", "-vf", "scale=360:-2", os.path.join(work, th)], stdin=subprocess.DEVNULL, capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0)
    t = f"{bname} 結尾畫面"
    al[key] = {"file": os.path.basename(f), "path": f, "key": key, "type": "video", "thumb": th, "dur": d, "kind": "broll", "title": t, "user_title": t, "names": [t], "text": "", "desc": "", "added": True, "ext": True}
    ST._write(ap, al)
    m = {**(old or {"id": END, "kind": "insert", "end": True, "c": len(clips) - 1, "t": round(clips[-1]["duration"], 2), "ss": 0, "vol": 1.0, "o": 999, "bgm": "on", "video": True, "alpha": False}), "key": key, "dur": d, "label": t}
    ST._write(mp, [x for x in marks if x.get("id") != END] + [m])
    return True


def ctamark(job_path):
    """長片：她在結尾講到「訂閱」時，品牌的按鈕動畫（brand.json 的 endcard.cta，透明 webm）自動出現。
    使用者改過位置就不動，刪掉就不再加（placements.json 會留 removed）；重新剪過、那句不在了，才重新找位置 → 有沒有改"""
    import assets as AS
    import studio as ST
    work = os.path.join(os.path.dirname(os.path.abspath(job_path)), "work")
    job = ST._read(job_path, {})
    bname, brand = brand_of(job)
    c_ = (brand.get("endcard") or {}).get("cta") or {}
    f = os.path.join(BASE, "brands", bname or "_", c_.get("file") or "_")
    if not bname or not f.lower().endswith(".webm") or not os.path.isfile(f):
        return False
    pp, ap, mp = os.path.join(work, "placements.json"), os.path.join(work, "assets.json"), os.path.join(work, "automarks.json")
    key, pls, al = AS.file_key(f), ST._read(pp, []), ST._read(ap, {})
    mine = [p for p in pls if p.get("source") == "brand" or p["key"] == key]
    if any(p.get("source") == "removed" for p in mine):
        return False
    sig = [key, len(mine)] + [round(os.path.getmtime(q), 2) if os.path.exists(q) else 0 for q in (os.path.join(work, "edl_final.json"), os.path.join(work, "phrases.json"))]
    meta = ST._read(mp, {})
    if meta.get("cta") == sig:                                   # 剪接沒變：不用再找
        return False
    meta["cta"] = sig
    ST._write(mp, meta)
    ctx = ST.context(job_path)
    if ctx["kind"] != "long" or not ctx["spans"]:
        return False
    if mine and mine[0]["key"] == key and key in al and ST.mark_time(ctx["spans"], mine[0]["c"], mine[0]["t"]) is not None:
        return False
    ws = sorted(((o, w) for p in ctx["phrases"] for w in p["words"] if (o := ST.out_time(ctx["spans"], w["c"], w["s"])) is not None), key=lambda x: x[0])
    text, own = "", []
    for x in ws:
        text += x[1]["t"]
        own += [x] * len(x[1]["t"])
    total = sum(b - a for _, a, b in ctx["spans"])
    hit = [own[m.start()] for m in re.finditer(c_.get("match") or "訂閱", text) if own[m.start()][0] > total - 60]      # 只看最後一分鐘，影片中間順口提到的不算
    pls = [p for p in pls if p not in mine]
    d = round(AS.dur(f), 2)
    if hit and total - hit[-1][0] > 1.2:
        o, w = hit[-1]
        t = max(next(a for c, a, b in ctx["spans"] if c == w["c"] and a - .01 <= w["s"] <= b + .01), w["s"] - float(c_.get("lead") or 0))
        th = f"asset_thumbs/{key}_0.jpg"
        os.makedirs(os.path.join(work, "asset_thumbs"), exist_ok=True)
        import subprocess
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-c:v", "libvpx-vp9", "-ss", f"{d * .6:.2f}", "-i", f, "-frames:v", "1", "-vf", "scale=360:-2", os.path.join(work, th)], stdin=subprocess.DEVNULL, capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0)
        n = f"{bname} 訂閱按鈕"
        al[key] = {"file": os.path.basename(f), "path": f, "key": key, "type": "video", "thumb": th, "dur": d, "kind": "broll", "title": n, "user_title": n, "names": [n], "text": "", "desc": "", "added": True, "motion": True, "alpha": True}
        ST._write(ap, al)
        pls.append({"key": key, "c": w["c"], "t": round(t, 2), "source": "brand", "dur": round(min(d, total - o + w["s"] - t), 2), "mode": "full", "anim_in": "none", "anim_out": "none", "vol": 1.0, "bgm": "on"})
    elif not mine:
        return False
    ST._write(pp, pls)
    meta["cta"][1] = len([p for p in pls if p["key"] == key])
    ST._write(mp, meta)
    return True


def forget(work, mid):
    """user deleted an auto mark → never re-add it."""
    meta_p = os.path.join(work, "automarks.json")
    meta = json.load(open(meta_p, encoding="utf-8")) if os.path.exists(meta_p) else {}
    meta["removed"] = sorted(set(meta.get("removed", [])) | {mid})
    json.dump(meta, open(meta_p, "w", encoding="utf-8"), ensure_ascii=False)


if __name__ == "__main__":
    print(generate(sys.argv[1], force="--force" in sys.argv))
