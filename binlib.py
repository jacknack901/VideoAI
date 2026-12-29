"""素材欄的「素材庫」：每支影片都能用的圖片和影片（迷因、動畫片段、網路圖片）。"""
import hashlib
import os
import subprocess
import threading

import assets as AS
import studio as ST

DIRS = ("迷因", "動畫片段", "網路圖片")
BASE = os.path.dirname(os.path.abspath(__file__))
SEM = threading.Semaphore(3)


def items():
    out, root = [], ST.library_root()
    for g in DIRS:
        for r, _, fs in os.walk(os.path.join(root, g)):
            for f in fs:
                x = os.path.splitext(f)[1].lower()
                if x in AS.IMG | AS.VID and not f.startswith("."):
                    p = os.path.join(r, f)
                    try:
                        out.append({"f": os.path.relpath(p, root).replace("\\", "/"), "n": os.path.splitext(f)[0], "g": g, "v": x in AS.VID, "m": os.path.getmtime(p)})
                    except OSError:
                        continue
    return sorted(out, key=lambda x: -x["m"])


def path(f):
    root = os.path.realpath(ST.library_root())
    p = os.path.realpath(os.path.join(root, str(f or "")))
    if not any(p.startswith(os.path.join(root, g) + os.sep) for g in DIRS) or os.path.splitext(p)[1].lower() not in AS.IMG | AS.VID or not os.path.isfile(p):
        raise ValueError("素材庫裡找不到這個檔案")
    return p


def thumb(p):
    """小圖做好放在 config\\libthumb"""
    s = os.stat(p)
    d = os.path.join(BASE, "config", "libthumb")
    out = os.path.join(d, hashlib.md5(f"{p}|{s.st_size}|{int(s.st_mtime)}".encode()).hexdigest()[:16] + ".webp")
    if os.path.exists(out):
        return out
    os.makedirs(d, exist_ok=True)
    tmp = f"{out}.{threading.get_ident()}.webp"
    with SEM:
        vid = os.path.splitext(p)[1].lower() in AS.VID
        for ss in (["-ss", "0.6"], []) if vid else ([],):
            subprocess.run([ST.FF, "-v", "error", "-y", *ss, "-i", p, "-frames:v", "1", "-vf", "scale=320:-2", tmp], stdin=subprocess.DEVNULL, capture_output=True, timeout=40,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if os.path.exists(tmp) and os.path.getsize(tmp) > 100:
                os.replace(tmp, out)
                return out
    raise OSError("做不出小圖")
