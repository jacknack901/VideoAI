"""VideoAI brand detection: which creator/brand is this project?

Signals (all local, no Claude):
  1. keywords    brand.json "keywords" spoken in the transcript (names, shop names)
  2. phrases     catchphrases learned from that brand's confirmed projects (openers, sign-offs)
  3. scene       colour layout of the filming location vs. that brand's past projects
Each confirmed project is added to brands/<brand>/profile.json, so detection improves over time.

python brand_id.py detect <project>/job.json
python brand_id.py enroll <project>/job.json <brand>
"""
import collections
import glob
import json
import os
import re
import shutil
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
BRANDS = os.path.join(BASE, "brands")
FF, FP = shutil.which("ffmpeg"), shutil.which("ffprobe")
PUNCT = r"[\s，。、！？!?,.…~～「」『』：:；;\"'()（）\-]"
W_KW, W_NG, W_VIS = 0.45, 0.35, 0.20


def brand_names():
    return sorted(d for d in os.listdir(BRANDS)
                  if os.path.isdir(os.path.join(BRANDS, d)) and not d.startswith("_"))


def brand_cfg(b):
    try:
        return json.load(open(os.path.join(BRANDS, b, "brand.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def profile_path(b):
    return os.path.join(BRANDS, b, "profile.json")


def load_profile(b):
    try:
        return json.load(open(profile_path(b), encoding="utf-8"))
    except (OSError, ValueError):
        return {"projects": {}}


# ---------------------------------------------------------------- features
def ngrams(text):
    t = re.sub(PUNCT, "", text).lower()
    c = collections.Counter()
    for L in (2, 3, 4):
        c.update(t[i:i + L] for i in range(len(t) - L + 1))
    return c


def frame_hist(path, dur, n=16):
    """64-bin RGB colour histogram averaged over n frames + 4x4 coarse layout (192 values)."""
    import numpy as np
    feats = []
    for k in range(n):
        t = dur * (0.05 + 0.9 * k / max(n - 1, 1))
        raw = subprocess.run([FF, "-loglevel", "error", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1",
                              "-vf", "scale=64:36", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True).stdout
        if len(raw) != 64 * 36 * 3:
            continue
        a = np.frombuffer(raw, np.uint8).reshape(36, 64, 3)
        q = (a // 64).reshape(-1, 3)
        h = np.bincount(q[:, 0] * 16 + q[:, 1] * 4 + q[:, 2], minlength=64).astype(float)
        h /= h.sum()
        lay = a.reshape(4, 9, 4, 16, 3).mean(axis=(1, 3)).reshape(-1) / 255.0  # 4x4 grid mean colour
        feats.append(np.concatenate([h, lay]))
    if not feats:
        return None
    return list(np.mean(feats, axis=0).round(5))


def project_features(proj, refresh=False):
    work = os.path.join(proj, "work")
    cache = os.path.join(work, "brand_features.json")
    if os.path.exists(cache) and not refresh:
        return json.load(open(cache, encoding="utf-8"))
    words = json.load(open(os.path.join(work, "words.json"), encoding="utf-8"))
    text = "".join(w["t"] for w in words)
    vid, dur = os.path.join(work, "proxy.mp4"), None
    if os.path.exists(vid):
        meta = json.load(open(os.path.join(work, "proxy.json")))
        dur = meta["total"]
    else:
        clips = json.load(open(os.path.join(work, "clips.json"), encoding="utf-8"))
        vid, dur = clips[0]["path"], clips[0]["duration"]
    feats = {"text": text, "hist": frame_hist(vid, dur)}
    json.dump(feats, open(cache, "w", encoding="utf-8"), ensure_ascii=False)
    return feats


# ---------------------------------------------------------------- scoring
def cosine(a, b):
    import numpy as np
    a, b = np.asarray(a), np.asarray(b)
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


def distinctive(brand, profiles):
    """ngrams frequent in this brand's projects and rare in other brands' projects."""
    mine = profiles[brand]["projects"]
    if not mine:
        return set()
    df = collections.Counter(g for p in mine.values() for g in p["ngrams"])
    other = collections.Counter(g for b, pr in profiles.items() if b != brand
                                for p in pr["projects"].values() for g in p["ngrams"])
    n_other = sum(len(pr["projects"]) for b, pr in profiles.items() if b != brand)
    need = max(1, round(0.5 * len(mine))) if len(mine) > 1 else 1
    return {g for g, c in df.items() if c >= need and len(g) >= 3
            and (n_other == 0 or other[g] / n_other < 0.2)}


def detect(job_path):
    proj = os.path.dirname(os.path.abspath(job_path))
    job = json.load(open(job_path, encoding="utf-8"))
    f = project_features(proj)
    grams = ngrams(f["text"])
    text_l = f["text"].lower()
    profiles = {b: load_profile(b) for b in brand_names()}
    src = " ".join(job.get("sources", [])).lower()
    results = []
    for b in brand_names():
        cfg = brand_cfg(b)
        kws = [k.lower() for k in (cfg.get("keywords") or []) + [b] if k]
        hits = {k: text_l.count(k) for k in kws if text_l.count(k)}
        parts = {"keywords": min(1.0, sum(hits.values()) / 3)}
        weights = {"keywords": W_KW}
        dset = distinctive(b, profiles)
        if dset:
            ov = len([g for g in dset if g in grams])
            parts["phrases"] = min(1.0, ov / max(8, min(len(dset), 150) * 0.25))
            weights["phrases"] = W_NG
        hs = [p["hist"] for p in profiles[b]["projects"].values() if p.get("hist")]
        if hs and f.get("hist"):
            sim = max(cosine(f["hist"], h) for h in hs)
            parts["scene"] = max(0.0, min(1.0, (sim - 0.85) / 0.13))
            weights["scene"] = W_VIS
        score = sum(parts[k] * weights[k] for k in parts) / sum(weights.values())
        if any(k in src for k in kws):
            score = min(1.0, score + 0.3)
            parts["folder"] = 1.0
        results.append({"brand": b, "score": round(score, 3), "parts": {k: round(v, 2) for k, v in parts.items()},
                        "hits": hits, "trained_projects": len(profiles[b]["projects"])})
    results.sort(key=lambda r: -r["score"])
    best = results[0] if results else None
    margin = best["score"] - (results[1]["score"] if len(results) > 1 else 0) if best else 0
    if best and best["score"] < 0.08:
        best = None
    sure = bool(best and best["score"] >= 0.45 and margin >= 0.2)
    return {"brand": best["brand"] if best else None, "confidence": round(min(1.0, margin * 2), 2),
            "sure": sure, "ranking": results}


def enroll(job_path, brand):
    """remember this project as an example of <brand> (re-enrolling the same project overwrites it)."""
    proj = os.path.dirname(os.path.abspath(job_path))
    name = os.path.basename(proj)
    f = project_features(proj)
    for b in brand_names():           # a project belongs to exactly one brand
        pr = load_profile(b)
        if name in pr["projects"] and b != brand:
            del pr["projects"][name]
            json.dump(pr, open(profile_path(b), "w", encoding="utf-8"), ensure_ascii=False)
    if brand not in brand_names():
        return False
    pr = load_profile(brand)
    g = ngrams(f["text"])
    keep = dict(g.most_common(3000))
    pr["projects"][name] = {"ngrams": keep, "hist": f.get("hist")}
    json.dump(pr, open(profile_path(brand), "w", encoding="utf-8"), ensure_ascii=False)
    return True


def set_brand(job_path, brand, guess=None):
    job = json.load(open(job_path, encoding="utf-8"))
    job["brand"] = brand
    if guess is not None:
        job["brand_guess"] = guess
    json.dump(job, open(job_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if brand:
        enroll(job_path, brand)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cmd, jp = sys.argv[1], sys.argv[2]
    if cmd == "detect":
        print(json.dumps(detect(jp), ensure_ascii=False, indent=1))
    elif cmd == "enroll":
        set_brand(jp, sys.argv[3])
        print("enrolled", sys.argv[3])
