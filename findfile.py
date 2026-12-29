"""把影片拖進工作台：網頁只拿得到檔名、大小、時間，這裡找出它在電腦的哪裡，就不用複製一份。"""
import glob
import json
import os
import time

SKIP = {"$recycle.bin", "system volume information", "appdata", "node_modules", "venv", "windows", "program files", "program files (x86)", "work", "models"}


def roots(projects):
    out, up = [], []
    for j in sorted(glob.glob(os.path.join(projects, "*", "job.json")), key=os.path.getmtime, reverse=True):
        try:
            src = json.load(open(j, encoding="utf-8")).get("sources") or []
        except (OSError, ValueError, AttributeError):
            continue
        for s in src:
            d = os.path.dirname(os.path.abspath(str(s)))
            out.append(d)
            up += [os.path.dirname(d), os.path.dirname(os.path.dirname(d))]
    h = os.path.expanduser("~")
    out += [os.path.join(h, x) for x in ("Desktop", "Downloads", "Videos", os.path.join("OneDrive", "Desktop"), os.path.join("OneDrive", "桌面"))]
    seen, L = set(), []
    for d in out + up:
        k = os.path.normcase(d)
        if k not in seen and os.path.isdir(d) and os.path.dirname(d) != d:      # 不從磁碟最外層整顆找
            seen.add(k)
            L.append(d)
    if os.name == "nt":                                                         # 最後看每顆磁碟最上面兩層
        L += [f"{c}:\\" for c in "CDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.isdir(f"{c}:\\")]
    return L


def find(files, projects, limit=12):
    """files：[{name, size, mtime(毫秒)}] → 每個的完整路徑或 None"""
    want = {}
    for i, f in enumerate(files):
        want.setdefault(os.path.normcase(str(f.get("name") or "")), []).append(i)
    got, seen, t0 = [None] * len(files), set(), time.time()
    for r in roots(projects):
        top = os.path.dirname(r.rstrip("\\/") or r) in ("", r) or len(r) <= 3
        for d, ds, fs in os.walk(r):
            if None not in got or time.time() - t0 > limit:
                return got
            k = os.path.normcase(d)
            if k in seen:
                ds[:] = []
                continue
            seen.add(k)
            dep = d[len(r):].count(os.sep)
            ds[:] = [] if dep >= (2 if top else 4) else [x for x in ds if x.lower() not in SKIP and not x.startswith(".")]
            for n in fs:
                for i in want.get(os.path.normcase(n), ()):
                    p = os.path.join(d, n)
                    try:
                        s = os.stat(p)
                    except OSError:
                        continue
                    if got[i] is None and s.st_size == int(files[i].get("size") or -1) and abs(s.st_mtime * 1000 - float(files[i].get("mtime") or 0)) < 2500:
                        got[i] = p
    return got
