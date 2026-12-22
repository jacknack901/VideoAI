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
    return job.get("type") or ("short" if (clips[0].get("h") or 0) > (clips[0].get("w") or 0) else "long")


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


def forget(work, mid):
    """user deleted an auto mark → never re-add it."""
    meta_p = os.path.join(work, "automarks.json")
    meta = json.load(open(meta_p, encoding="utf-8")) if os.path.exists(meta_p) else {}
    meta["removed"] = sorted(set(meta.get("removed", [])) | {mid})
    json.dump(meta, open(meta_p, "w", encoding="utf-8"), ensure_ascii=False)


if __name__ == "__main__":
    print(generate(sys.argv[1], force="--force" in sys.argv))
