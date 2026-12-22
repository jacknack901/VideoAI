"""長影片選片段：整支影片丟進來，看縮圖、鏡頭、聲音波形或講過的話，只切需要的幾秒。

來源放在 work/ai/src_<id>.<副檔名>，分析結果在 work/ai/src_<id>/（info.json、strip.jpg、sc_*.jpg、text.json）。
切出來的片段才會進素材資料夾和迷因庫；來源用完可以刪掉。
"""
import json
import os
import re
import shutil
import subprocess
import sys

import aigen as G
import assets as AS
import insert as IN
import studio as ST

BASE = os.path.dirname(os.path.abspath(__file__))
NOWIN = G.NOWIN
COLS, ROWS = 10, 8


def sdir(i):
    if not re.fullmatch(r"[0-9a-f]+", i or ""):
        raise ValueError("找不到這支影片")
    return os.path.join(G.adir(), "src_" + i)


def info(i):
    d = ST._read(os.path.join(sdir(i), "info.json"), None)
    if not d or not os.path.exists(os.path.join(G.adir(), d["file"])):
        raise ValueError("找不到這支影片")
    return d


def src_path(i):
    return os.path.join(G.adir(), info(i)["file"])


def sources():
    out = []
    for f in os.listdir(G.adir()):
        if re.fullmatch(r"src_[0-9a-f]+", f):
            try:
                d = info(f[4:])
                out.append({**{k: d[k] for k in ("id", "name", "dur")}, "mb": round(os.path.getsize(os.path.join(G.adir(), d["file"])) / 1e6)})
            except ValueError:
                pass
    return sorted(out, key=lambda x: x["id"], reverse=True)


def delete(i):
    d = info(i)
    os.remove(os.path.join(G.adir(), d["file"]))
    shutil.rmtree(sdir(i), ignore_errors=True)


def ff(j, *a):
    """可以取消的 ffmpeg；回傳它印出來的訊息"""
    log = os.path.join(G.adir(), f"_ff_{G.new_id()}.log")
    try:
        with open(log, "w+", encoding="utf-8", errors="replace") as f:
            p = subprocess.Popen([G.FF, "-y", "-hide_banner", "-nostats", *a], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=f, creationflags=NOWIN)
            while True:
                try:
                    p.wait(.4)
                    break
                except subprocess.TimeoutExpired:
                    if j.get("stop"):
                        p.kill()
                        p.wait()
                        raise RuntimeError("已取消") from None
            f.seek(0)
            t = f.read()
        if p.returncode:
            raise RuntimeError("影片處理失敗：" + t.strip()[-200:])
        return t
    finally:
        os.remove(log)


def do_open(j, p, say):
    """上傳的檔案、迷因庫或素材 → 變成可以選片段的來源"""
    s, name = p["src"], (p.get("name") or "").strip()
    if s["type"] == "file":
        if not re.fullmatch(r"up_[0-9a-f]+\.\w+", s["f"]):
            raise ValueError("檔案不對")
        path = os.path.join(G.adir(), s["f"])
    elif s["type"] == "lib":
        path = IN.lib_path(s["f"])
    else:
        a = ST._read(os.path.join(G.CTX["work"], "assets.json"), {}).get(s.get("key"))
        if not a:
            raise ValueError("找不到這個素材")
        path = a["path"]
    say("讀取影片…")
    pr = json.loads(subprocess.run([ST.FP, "-v", "error", "-show_entries", "stream=codec_type,codec_name,width,height:stream_disposition=attached_pic:format=duration", "-of", "json", path],
                                   capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NOWIN).stdout or "{}")
    vs = next((x for x in pr.get("streams", []) if x["codec_type"] == "video" and not x.get("disposition", {}).get("attached_pic")), None)
    L = float(pr.get("format", {}).get("duration") or 0)
    if not vs or L <= 0:
        raise ValueError("這個影片打不開")
    au = any(x["codec_type"] == "audio" for x in pr["streams"])
    i, ext = G.new_id(), os.path.splitext(path)[1].lower()
    d, f = sdir(i), f"src_{i}{ext}"
    os.makedirs(d)
    dst = os.path.join(G.adir(), f)
    try:
        (shutil.move if s["type"] == "file" else shutil.copy)(path, dst)
        play = None
        if ext not in (".mp4", ".m4v", ".webm", ".mov") or vs["codec_name"] not in ("h264", "vp8", "vp9", "av1"):
            say("這個格式瀏覽器不能播，先轉一份預覽…")
            play = "play.mp4"
            ff(j, "-i", dst, "-map", "0:v:0", "-map", "0:a:0?", "-vf", "scale=-2:480", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "27", "-pix_fmt", "yuv420p", "-g", "30", "-c:a", "aac", "-ac", "2", os.path.join(d, play))
        look = os.path.join(d, play) if play else dst
        say("做縮圖…")
        ff(j, "-skip_frame", "nokey", "-i", look, "-an", "-vf", f"fps={COLS * ROWS / L:.6f}:round=up,tpad=stop_mode=clone:stop=80,scale=160:90:force_original_aspect_ratio=decrease,pad=160:90:(ow-iw)/2:(oh-ih)/2,tile={COLS}x{ROWS}", "-frames:v", "1", os.path.join(d, "strip.jpg"))
        say("找鏡頭…")
        key = ["-skip_frame", "nokey"] if L > 1800 else []
        t = ff(j, *key, "-i", look, "-an", "-vf", "scale=192:-2,select='eq(n,0)+gt(scene,0.28)',showinfo", "-fps_mode", "vfr", "-frames:v", "300", "-q:v", "5", os.path.join(d, "sc_%04d.jpg"))
        sc = [round(float(x), 2) for x in re.findall(r"\] n: *\d+ .*?pts_time:([\d.]+)", t)]
        peaks = []
        if au:
            say("讀取聲音…")
            import numpy as np
            w = os.path.join(d, "a.raw")
            ff(j, "-i", dst, "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", w)
            x = np.abs(np.fromfile(w, np.int16).astype(np.int32))
            os.remove(w)
            x = x[:len(x) // 160 * 160].reshape(-1, 160).max(1)              # 每秒 50 格
            peaks = np.minimum(99, x * 99 // max(1, int(np.percentile(x, 99.7)) if len(x) else 1)).tolist()
        ST._write(os.path.join(d, "info.json"), {"id": i, "file": f, "play": play, "name": (name or os.path.splitext(os.path.basename(path))[0])[:60], "dur": round(L, 2), "w": vs["width"], "h": vs["height"], "audio": au, "scenes": sc, "peaks": peaks, "grid": [COLS, ROWS]})
    except Exception:
        if os.path.exists(dst):
            os.remove(dst)
        shutil.rmtree(d, ignore_errors=True)
        raise
    return {"id": i}


def view(i):
    d = info(i)
    return {**d, "text": ST._read(os.path.join(sdir(i), "text.json"), None)}


def do_text(j, p, say):
    """辨識整支影片講了什麼（獨立程序，跑完顯示記憶體就還回去）"""
    i = p["id"]
    d = info(i)
    if not d["audio"]:
        raise ValueError("這支影片沒有聲音")
    say("載入語音模型…")
    G.T.free_ollama()
    out = os.path.join(sdir(i), "text.json")
    tmp, prog = out + ".tmp", out + ".prog"
    log = open(os.path.join(sdir(i), "asr.log"), "w", encoding="utf-8")
    pr = subprocess.Popen([sys.executable, os.path.join(BASE, "pick.py"), "asr", src_path(i), tmp, prog], cwd=BASE, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, creationflags=NOWIN)
    while pr.poll() is None:
        try:
            pr.wait(.6)
        except subprocess.TimeoutExpired:
            pass
        if j.get("stop"):
            pr.kill()
            raise RuntimeError("已取消")
        n = ST._read(prog, 0)
        if n:
            say(f"辨識說話內容 {min(99, round(100 * n / d['dur']))}%")
    log.close()
    if pr.returncode or not os.path.exists(tmp):
        raise RuntimeError("辨識失敗：" + G.T.tail(os.path.join(sdir(i), "asr.log"), 200))
    os.replace(tmp, out)
    return {"id": i, "n": len(ST._read(out, []))}


def asr(src, out, prog):
    import opencc
    import roughcut
    cc, rows, last = opencc.OpenCC("s2tw"), [], 0
    seg, inf = roughcut.load_model().transcribe(src, vad_filter=True, beam_size=1, condition_on_previous_text=False)
    zh = inf.language == "zh"
    for s in seg:
        t = s.text.strip()
        if t:
            rows.append([round(s.start, 2), round(s.end, 2), cc.convert(t) if zh else t])
        if s.end - last > 5:
            last = s.end
            ST._write(prog, last)
    ST._write(out, rows)


def cut(j, i, a, b, out):
    d = info(i)
    a, b = max(0.0, float(a)), min(d["dur"], float(b))
    if b - a < .1:
        raise ValueError("片段太短")
    au = ["-map", "0:a:0", "-af", f"aresample=async=1,afade=t=in:d=0.01,afade=t=out:st={max(0, b - a - .03):.3f}:d=0.03"] if d["audio"] else ["-map", "1:a"]
    ff(j, "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", src_path(i), *([] if d["audio"] else ["-f", "lavfi", "-t", f"{b - a:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]),
       "-map", "0:v:0", *au, "-vf", "fps=30,scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-t", f"{b - a:.3f}", "-movflags", "+faststart", out)
    return out


def to_lib(f, name):
    os.makedirs(IN.lib_dir(), exist_ok=True)
    dst = G.unique(IN.lib_dir(), name or "片段", ".mp4")
    shutil.copy(f, dst)
    return os.path.basename(dst)


def make(j, p, say):
    """切出選好的片段；p.segs = [[起, 迄, 名稱], …]。回傳暫存檔清單"""
    segs = p["segs"][:30]
    if not segs:
        raise ValueError("還沒有選片段")
    out = []
    for n, (a, b, *_) in enumerate(segs):
        say(f"切片段 {n + 1}/{len(segs)}…")
        out.append(cut(j, p["id"], a, b, os.path.join(G.adir(), f"seg_{G.new_id()}.mp4")))
    return out


def names(p):
    base = (p.get("title") or info(p["id"])["name"])[:22]
    return [(s[2] if len(s) > 2 and s[2] else base) for s in p["segs"]]


def do_save(j, p, say):
    fs = make(j, p, say)
    try:
        return {"files": [to_lib(f, n) for f, n in zip(fs, names(p))]}
    finally:
        for f in fs:
            os.remove(f)


def for_insert(j, p, say):
    """插入影片用：好幾段會依順序接成一段"""
    q = {**p["src"], "title": p.get("title")}
    fs, ns = make(j, q, say), names(q)
    if p.get("keep"):
        for f, n in zip(fs, ns):
            to_lib(f, n)
    if len(fs) == 1:
        return fs[0], ns[0]
    out = os.path.join(G.adir(), f"seg_{G.new_id()}.mp4")
    ff(j, *[x for f in fs for x in ("-i", f)], "-filter_complex", "".join(f"[{k}:v][{k}:a]" for k in range(len(fs))) + f"concat=n={len(fs)}:v=1:a=1[v][a]", "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-c:a", "aac", "-b:a", "192k", out)
    for f in fs:
        os.remove(f)
    return out, ns[0]


if __name__ == "__main__" and len(sys.argv) > 4 and sys.argv[1] == "asr":
    asr(*sys.argv[2:5])
else:
    G.FN.update(src_open=do_open, src_text=do_text, src_save=do_save)
    G.NAME.update(src_open="讀取影片", src_text="辨識", src_save="存片段")
