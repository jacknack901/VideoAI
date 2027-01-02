"""VideoAI final export: rough cut at full resolution + brand package (logo, intro, end card, loudness).
Subtitles / title cards / sound effects plug into `overlay_layers()` later.

python finish.py <project>/job.json [--preview]      (--preview = 1080p, faster, for checking)
"""
import json
import os
import shutil
import subprocess
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import roughcut as R  # noqa: E402
import cards
import beauty  # noqa: E402
import bili  # noqa: E402
import color  # noqa: E402
import frame as FR  # noqa: E402
import onejob  # noqa: E402
import pieces  # noqa: E402
import safe  # noqa: E402
import studio as ST  # noqa: E402
import vcut  # noqa: E402

FF, FP = shutil.which("ffmpeg"), shutil.which("ffprobe")
IMG = (".png", ".jpg", ".jpeg", ".webp")


def deep_merge(a, b):
    out = dict(a)
    for k, v in (b or {}).items():
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def settings(job, kind):
    style = json.load(open(os.path.join(BASE, "config", "style_profile.json"), encoding="utf-8"))
    base = style.get(kind, {})
    brand = {}
    if job.get("brand"):
        bp = os.path.join(BASE, "brands", job["brand"], "brand.json")
        if os.path.exists(bp):
            brand = json.load(open(bp, encoding="utf-8"))
    merged = deep_merge(base, (brand.get("overrides") or {}).get(kind, {}))
    return merged, brand, style


def asset(brand_name, rel):
    if not rel or not brand_name:
        return None
    p = os.path.join(BASE, "brands", brand_name, rel)
    return p if os.path.exists(p) else None


def has_audio(p):
    out = subprocess.run([FP, "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", p],
                         capture_output=True, text=True).stdout
    return bool(out.strip())


def card_len(path, seconds):
    if path.lower().endswith(IMG):
        return seconds
    return float(subprocess.run([FP, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path], capture_output=True, text=True).stdout or 0)


def card_input(path, W, H, fps, seconds, push_in=True):
    """ffmpeg input args + filter for an intro/end card (image or video), normalised to the canvas."""
    if path.lower().endswith(IMG):
        frames = int(seconds * fps)
        z = f"zoompan=z='min(1+0.0006*on,1.05)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={fps}," \
            if push_in else ""
        # zoompan turns ONE input image into `frames` frames; without push-in, loop the still instead
        args = ["-i", path] if push_in else ["-loop", "1", "-t", f"{seconds}", "-i", path]
        vf = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,{z}setsar=1,fps={fps}," \
             f"trim=duration={seconds},format=yuv420p"
        return args, vf, False, seconds
    d = float(subprocess.run([FP, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                             capture_output=True, text=True).stdout or 0)
    vf = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps},format=yuv420p"
    return ["-i", path], vf, has_audio(path), d


def out_time(spans, c, t):
    """source time (clip c, t seconds) -> time in the edited body, or None if that moment was cut"""
    acc = 0.0
    for sc, s0, e0 in spans:
        if sc == c and s0 - 0.08 <= t < e0:
            return acc + max(0.0, t - s0)
        acc += e0 - s0
    return None


def asset_layers(work, phrases, spans, W, H, fps, vertical):
    """placements.json (from the editor's 素材 tab) -> [(start, dur, path, type, mode)] on the body timeline"""
    pl_p, ca_p = os.path.join(work, "placements.json"), os.path.join(work, "assets.json")
    if not (os.path.exists(pl_p) and os.path.exists(ca_p)):
        return []
    pls = json.load(open(pl_p, encoding="utf-8"))
    cache = {a["key"]: vcut.live(a, work) for a in json.load(open(ca_p, encoding="utf-8")).values()}      # 去背過的影片換成透明的那份
    byid = {p["id"]: p for p in phrases}
    total = sum(e - s for _, s, e in spans)
    out, skipped = [], []
    for p in pls:
        a, ph = cache.get(p["key"]), byid.get(p.get("pid"))
        if p.get("source") == "removed" or not a or not os.path.exists(a["path"]):
            continue
        st = None
        if p.get("c") is not None and p.get("t") is not None:      # free time set on the editor's track
            st = ST.mark_time(spans, p["c"], p["t"])
        elif ph and ph.get("status") != "drop":
            for w, k in zip(ph["words"], ph.get("wkeep") or [True] * len(ph["words"])):
                if k:
                    st = out_time(spans, w["c"], w["s"])
                    if st is not None:
                        break
        if st is None:
            skipped.append(a["file"])
            continue
        d = min(float(p.get("dur") or 4), total - st)
        if d > 0.4:
            path, typ = bili.motion(a, work, lambda m: print(m, flush=True)) if bili.on() else a["path"], "alpha" if a.get("alpha") or a.get("cutv") else a["type"]
            if typ == "image" and not a.get("keep_bg"):
                try:
                    import assets as AS
                    cp = AS.cut_path(work, a["key"])
                    if not os.path.exists(cp):
                        AS.make_cutout(work, a)
                    if os.path.exists(cp):
                        path, typ = cp, "cut"
                except Exception as e:  # noqa: BLE001
                    print(f"  去背失敗（用原圖）：{a['file']}：{e}", flush=True)
            tf = {k: p[k] for k in ("x", "y", "w") if p.get(k) is not None}
            out.append((st, d, path, typ, p.get("mode", "pip"), a["file"], tf if len(tf) == 3 else None, p))
    out.sort()
    if skipped:
        print(f"  （{len(skipped)} 個素材放的那句已被刪掉，略過：{'、'.join(skipped[:5])}）", flush=True)
    return out


MARK_STYLES = {"white": "白字黑陰影", "pop": "黃色重點字", "card": "黑底字卡", "red": "紅底標籤",
               "c_yg": "封面黃綠漸層", "c_yellow": "封面亮黃粗字", "c_white": "封面白色粗字", "c_gold": "封面金色漸層",
               "c_cyan": "封面冰藍漸層", "c_tag": "紅色斜標籤", "c_brush": "紅色刷色底", **cards.STYLES}
COVER_STYLE = {"c_yg": "yg", "c_yellow": "yellow", "c_white": "white", "c_gold": "gold", "c_cyan": "cyan"}


def cover_card(text, style, px, maxw):
    """字卡 in the thumbnail look (very bold font, thick black outline, gradients, red tag / brush)."""
    import cover
    from PIL import Image, ImageDraw, ImageFilter
    if style in COVER_STYLE:
        return cover.text_layer(None, text, int(px * 1.15), COVER_STYLE[style], stroke_ratio=0.15,
                                skew=-0.12 if style == "c_white" else 0.0, max_w=maxw)
    if style == "c_tag":
        return cover.tag_layer(text, int(px * 0.9))
    # c_brush: white bold text on a rough red brush stroke (like 「電池衰退了?」)
    tl = cover.text_layer(None, text, int(px * 0.95), "white", stroke_ratio=0.10, skew=-0.08, max_w=maxw)
    W_, H_ = tl.width, tl.height
    pad = int(H_ * 0.25)
    im = Image.new("RGBA", (W_ + 2 * pad, H_ + pad), (0, 0, 0, 0))
    m = Image.new("L", im.size, 0)
    d = ImageDraw.Draw(m)
    import random
    rnd = random.Random(len(text))
    top, bot = int(H_ * 0.22), int(H_ * 0.95)
    pts = [(pad * 0.3, top + rnd.randint(0, 8))]
    for x in range(0, im.width, max(8, im.width // 18)):
        pts.append((x, top + rnd.randint(-6, 10)))
    pts.append((im.width - pad * 0.2, top + rnd.randint(0, 12)))
    for x in range(im.width, 0, -max(8, im.width // 18)):
        pts.append((x, bot + rnd.randint(-10, 6)))
    d.polygon(pts, fill=255)
    m = m.filter(ImageFilter.GaussianBlur(1.2)).rotate(-3, resample=Image.BICUBIC)
    red = Image.new("RGBA", im.size, (225, 25, 35, 255))
    red.putalpha(m)
    im.alpha_composite(red)
    im.alpha_composite(tl, (pad, int(pad * 0.4)))
    return im


def media_size(path):
    try:
        if os.path.splitext(path)[1].lower() in IMG:
            from PIL import Image
            return Image.open(path).size
        out = subprocess.run([FP, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", path],
                             capture_output=True, text=True).stdout.strip().split(",")
        return int(out[0]), int(out[1])
    except Exception:  # noqa: BLE001
        return 16, 9


def default_box(typ, mode, vertical):
    """same defaults as the editor preview (plBox in index.html)."""
    if typ == "cut":
        if mode == "full":
            return {"x": .2, "y": .08, "w": .6}
        return {"x": .16, "y": .185, "w": .6} if vertical else {"x": .56, "y": .1, "w": .4}
    return {"x": .13, "y": .185, "w": .66} if vertical else {"x": .59, "y": .1, "w": .38}


def mark_box(pos, pct):
    """same as mkBox in index.html."""
    import automarks
    side, mx, my = automarks.POS.get(pos, automarks.POS["below_logo"])
    w = pct / 100
    return {"x": mx if side == "left" else (.5 - w / 2 if side == "center" else 1 - mx - w), "y": my, "w": w}


def anim_expr(o, kind, typ, st, d):
    """進場／出場／持續動畫 → ffmpeg expressions (same math as animState() in the editor).
    returns (scale expr, x-offset expr, y-offset expr [share of frame], list of alpha fade filters)"""
    di, dout = ("none", "none") if typ == "alpha" else ("pop", "fade") if kind == "tx" or (kind == "pl" and typ == "cut") else ("fade", "fade")
    ai, ao, lp = o.get("anim_in") or di, o.get("anim_out") or dout, o.get("anim_loop") or "none"
    AI, AO = min(.35, d / 3), min(.3, d / 3)
    T, R = f"(t-{st:.3f})", f"({st + d:.3f}-t)"
    pi, po = f"clip({T}/{AI:.3f},0,1)", f"clip({R}/{AO:.3f},0,1)"

    def eo(x):
        return f"(1-pow(1-{x},3))"

    def back(x):
        return f"(1+2.70158*pow({x}-1,3)+1.70158*pow({x}-1,2))"
    S, DX, DY, fades = [], [], [], []
    fin = {"fade": AI, "zoom": AI, "pop": .08}.get(ai, .12 if ai.startswith("slide") else 0)
    fout = {"fade": AO, "zoom": AO, "pop": .08}.get(ao, .12 if ao.startswith("slide") else 0)
    if ai == "pop":
        S.append(f"(0.3+0.7*{back(pi)})")
    elif ai == "zoom":
        S.append(f"(0.6+0.4*{eo(pi)})")
    elif ai.startswith("slide"):
        k = f"(1-{eo(pi)})*0.45"
        {"slide_l": DX, "slide_r": DX, "slide_u": DY, "slide_d": DY}[ai].append(("-" if ai in ("slide_l", "slide_d") else "") + k)
    if ao == "pop":
        S.append(f"(0.3+0.7*{eo(po)})")
    elif ao == "zoom":
        S.append(f"(0.6+0.4*{eo(po)})")
    elif ao.startswith("slide"):
        k = f"(1-{eo(po)})*0.45"
        {"slide_l": DX, "slide_r": DX, "slide_u": DY, "slide_d": DY}[ao].append(("-" if ao in ("slide_l", "slide_u") else "") + k)
    if lp == "float":
        DY.append(f"sin(2*PI*{T}/2.4)*0.008")
    elif lp == "pulse":
        S.append(f"(1+0.03*sin(2*PI*{T}/1.2))")
    elif lp == "shake":
        DX.append(f"if(between({T},{AI:.3f},{AI + .4:.3f}),sin(2*PI*({T}-{AI:.3f})*12)*0.006*(1-({T}-{AI:.3f})/0.4),0)")
    if fin:
        fades.append(f"fade=t=in:st={st:.3f}:d={min(fin, d / 3):.3f}:alpha=1")
    if fout:
        fades.append(f"fade=t=out:st={st + d - min(fout, d / 3):.3f}:d={min(fout, d / 3):.3f}:alpha=1")
    return ("*".join(S) or "1"), ("+".join(DX) or "0"), ("+".join(DY) or "0"), fades


def sfx_root(style):
    return ST.library_root()


def mark_layers(work, spans, style):
    """quick marks from the editor (音效 / 字卡) -> body-timeline events. Marks whose moment was cut are skipped."""
    p = os.path.join(work, "marks.json")
    if not os.path.exists(p):
        return [], []
    root = sfx_root(style)
    total = sum(e - s for _, s, e in spans)
    sfx, txt, skipped = [], [], 0
    mark_layers.images, mark_layers.intro = [], None
    for m in json.load(open(p, encoding="utf-8")):
        st = ST.mark_time(spans, m["c"], m["t"])
        if st is None:
            skipped += 1
            continue
        if m["kind"] == "intro":
            mark_layers.intro = st
            continue
        if m["kind"] == "image":
            f = os.path.join(BASE, "brands", m.get("brand") or "", m.get("file") or "")
            d = min(float(m.get("dur", 4.0)), total - st)
            if os.path.exists(f) and d > 0.3:
                tf = {k: m[k] for k in ("x", "y", "w") if m.get(k) is not None}
                mark_layers.images.append((st, d, f, m.get("pos", "below_logo"), float(m.get("size_pct", 20)), tf if len(tf) == 3 else None, m))
            continue
        if m["kind"] == "sfx":
            f = ST.sound_path(root, m["p"])
            if os.path.exists(f):
                sfx.append((st, f, float(m.get("vol", 0.8))))
        elif m["kind"] == "text" and m.get("text", "").strip():
            d = min(float(m.get("dur", 2.0)), total - st)
            if d > 0.3:
                tf = {k: m[k] for k in ("cx", "cy", "s") if m.get(k) is not None}
                txt.append((st, d, m["text"].strip(), m.get("style", "white"), tf or None, m))
    if skipped:
        print(f"  （{skipped} 個音效／字卡所在的片段已被剪掉，略過）", flush=True)
    return sfx, txt


def text_card_png(text, style, W, H, vertical, path, scale=1.0, hl=""):
    """字卡的圖。不管哪種樣式、放多大，看得到的字一定比畫面窄（預覽和輸出都用這張，大小才會一樣）"""
    from PIL import Image
    _card_png(text, style, W, H, vertical, path, scale, hl)
    lim = int(W * (safe.CW if vertical else .92))
    im = Image.open(path).convert("RGBA")
    b = im.getchannel("A").point(lambda v: 255 if v > 24 else 0).getbbox()
    if b and b[2] - b[0] > lim:
        k = lim / (b[2] - b[0])
        im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS).save(path, "PNG")
    return path


def _card_png(text, style, W, H, vertical, path, scale=1.0, hl=""):
    """字卡 / 重點字 image (Mantou Sans, same look as the subtitles)."""
    from PIL import Image, ImageDraw, ImageFilter
    text = text.rstrip(" ,，、") or text                       # 從字幕帶過來的逗號不要印在字卡上
    text = bili.zh(text) if bili.on() else text
    fp = os.path.join(BASE, "fonts", bili.FONT if bili.on() else "MantouSans-Regular.ttf")
    from PIL import ImageFont
    px = int(((W * 0.12) if vertical else (H * 0.10)) * max(0.3, min(4.0, scale or 1.0)))
    maxw = int(W * (safe.CW if vertical else 0.88))
    if style in cards.STYLES:
        cards.draw(text, style, px, maxw).save(path)
        return path
    if style in COVER_STYLE or style in ("c_tag", "c_brush"):
        cover_card(text, style, px, maxw).save(path)
        return path
    while True:
        f = ImageFont.truetype(fp, px)
        l, t, r, b = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f)
        if r - l <= maxw or px < 30:
            break
        px = int(px * 0.92)
    tw, th = r - l, b - t
    pad = int(px * 0.45)
    im = Image.new("RGBA", (tw + pad * 4, th + pad * 4), (0, 0, 0, 0))
    org = (pad * 2 - l, pad * 2 - t)
    d = ImageDraw.Draw(im)
    if style in ("pop", "white"):
        sw = max(4, px // 12)
        sh = Image.new("L", im.size, 0)
        ImageDraw.Draw(sh).text((org[0] + sw, org[1] + sw), text, font=f, fill=255, stroke_width=sw, stroke_fill=255)
        im.paste((0, 0, 0, 170), (0, 0), sh.filter(ImageFilter.GaussianBlur(sw)))
        d.text(org, text, font=f, fill=(255, 242, 0, 255) if style == "pop" else (255, 255, 255, 255), stroke_width=sw, stroke_fill=(0, 0, 0, 255))
        hl = bili.zh(hl) if hl and bili.on() else hl
        if hl and hl in text and style == "white":              # 白字裡的重點詞用黃色
            x = org[0] + d.textlength(text[:text.index(hl)], font=f)
            d.text((x, org[1]), hl, font=f, fill=(255, 225, 77, 255))
    else:
        bg = (0, 0, 0, 190) if style == "card" else (225, 30, 40, 255)
        d.rounded_rectangle((pad, pad, pad * 3 + tw, pad * 3 + th), radius=pad, fill=bg,
                            outline=(255, 255, 255, 255) if style == "red" else None, width=max(3, px // 18))
        d.text(org, text, font=f, fill=(255, 255, 255, 255))
    im.save(path)
    return path


def overlay_layers(job, kind, W, H):
    """future: subtitles (ASS), title cards, b-roll, stickers. Returns extra filter for the body."""
    return ""


def encode(cmd, cwd, total, tick, stop=None):
    """跑 ffmpeg，隨時回報進度。超過 4 分鐘完全沒動就停掉。→ (代碼, 錯誤訊息)"""
    import threading
    cmd, fcf = onejob.fit(cmd, cwd)
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", cwd=cwd,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    err, beat, stuck = [], [time.time(), -1], []
    th = threading.Thread(target=lambda: err.append(p.stderr.read()), daemon=True)
    th.start()

    def watch():
        while p.poll() is None:
            time.sleep(1)
            if stop is not None and stop.is_set():           # 別段失敗了，這段也不用做了
                onejob.end(p)
                return
            if time.time() - beat[0] > 240:
                stuck.append(1)
                onejob.end(p)
                return
    threading.Thread(target=watch, daemon=True).start()
    for ln in p.stdout:
        if ln.startswith("out_time_us=") and ln[12:].strip().isdigit():
            if int(ln[12:]) != beat[1]:
                beat[:] = time.time(), int(ln[12:])
            tick(int(ln[12:]) / 1e6 / max(1, total))
    code = p.wait()
    th.join(10)
    if fcf:
        try:
            os.remove(fcf)
        except OSError:
            pass
    if code and stop is not None and stop.is_set():
        return code, "停止"
    return (code or 1, "停住不動太久") if stuck else (code, "".join(err)[-1500:].strip())


def swap(part, out):
    """換上新的成品。舊的正在播放、換不掉時，改存成另一個檔名"""
    for i in range(1, 30):
        o = out if i == 1 else f"{out[:-4]}_{i}.mp4"
        try:
            os.replace(part, o)
            if i > 1:
                print(f"  舊的成品正在使用中，新的存成：{os.path.basename(o)}", flush=True)
            return o
        except PermissionError:
            continue
    return part


def main(bl=False):
    """bl：B 站版"""
    job_path = os.path.abspath(sys.argv[1])
    preview = "--preview" in sys.argv
    short_id = sys.argv[sys.argv.index("--short") + 1] if "--short" in sys.argv else None   # 精華短片：只輸出這一段、改成直式
    R.set_title("VideoAI 輸出成品中（請勿關閉）")
    proj = os.path.dirname(job_path)
    work, outdir = os.path.join(proj, "work"), ST.outdir(proj)
    if ST.out_spec()["dir"] and outdir == os.path.join(proj, "output"):
        print(f"  找不到你選的輸出位置 {ST.out_spec()['dir']}（硬碟沒接上？），這次先存在專案的 output 資料夾", flush=True)
    onejob.awake()
    lock = onejob.take(work, lambda m: print(m, flush=True))  # noqa: F841   留著變數，鎖才不會放開
    onejob.pid_save(work)
    old = onejob.start(work)
    if old:                                                   # 上次輸出到一半電腦當掉：之後都放慢，不要一直當
        print("上次輸出到一半，電腦出狀況：\n  " + "\n  ".join(old[-8:]), flush=True)
        if not ST.out_spec()["calm"]:
            ST.set_out_spec({"calm": True})
            print("  所以改用「放慢輸出」，比較久但比較不會當。輸出視窗可以關掉", flush=True)
    if ST.out_spec()["calm"]:
        print(f"放慢輸出：只用 {onejob.calm()} 個核心", flush=True)
    job = json.load(open(job_path, encoding="utf-8"))
    clips = json.load(open(os.path.join(work, "clips.json"), encoding="utf-8"))
    lost = next((c["path"] for c in clips if not os.path.exists(c["path"])), None)
    if lost:
        print(f"輸出失敗：找不到原始影片 {lost}。硬碟是不是沒接上，或檔案搬走了？", flush=True)
        sys.exit(1)
    vertical = FR.tall(clips, job)
    src_vertical, short = vertical, None
    if short_id:
        sj = ST._read(os.path.join(work, "shorts.json"), {})
        short = next((x for x in sj.get("items", []) if x["id"] == short_id), None)
        if not short:
            print("輸出失敗：找不到這段精華短片，請重新按「找精華」。", flush=True)
            sys.exit(1)
        vertical = not short.get("wide")
        job = {**job, "type": "short" if vertical else "long"}
    reel = short if short and short.get("reel") else None      # 一鍵精華短影音：畫面、音效、配樂、結尾都照 reel.py 排的，不用長片的字卡和素材
    kind = FR.kind(job, clips) if not short_id else job["type"]
    cfg, brand, style = settings(job, kind)
    bname = job.get("brand")
    t0 = time.time()
    off = set()
    if bl:
        bili.begin()
        L_ = bili.choices(bname, work, kind, brand)
        off = {x["id"] for x in L_ if not x["keep"]}
        print("B 站版：字幕、字卡換成簡體" + (f"，不放{'、'.join(x['n'] for x in L_ if not x['keep'])}" if off else ""), flush=True)
    print(f"品牌：{bname or '（未指定）'}　類型：{'短影音' if kind == 'short' else '長片'}", flush=True)

    # 1) edit decisions -> spans (same as the rough cut)
    phrases = R.fix_phrases(work)
    edl = json.load(open(os.path.join(work, "edl_final.json"), encoding="utf-8"))
    more = bili.skips(work) if bl else []
    if more:                                                  # 只有 B 站版要剪掉的話
        edl["cuts"] = list(edl.get("cuts") or []) + more
        print(f"只在 B 站版剪掉：{len(more)} 段，共 {sum(e - s for _, s, e in more):.0f} 秒", flush=True)
    R.apply_edl(phrases, edl)
    spans = R.final_spans(phrases, clips, work, edl)
    if not spans:
        print("沒有東西可以輸出：所有句子都被刪掉了。", flush=True)
        sys.exit(1)
    full_spans, short_at = spans, 0.0
    if reel:
        import reel as RL_
        if reel.get("raw"):                                      # 從全部原片挑的，粗剪刪掉的字也算
            for p in phrases:
                p.update(status="K", wkeep=[True] * len(p["words"]))
        reel = short = RL_.tidy_item(work, reel, phrases)
    if short:
        spans = ST.slice_spans(spans, short)
        if not spans:
            print("輸出失敗：這段精華的開頭或結尾已經被剪掉了，請重新按「找精華」。", flush=True)
            sys.exit(1)
        print(f"精華短片：{short['title']}（{sum(e - s for _, s, e in spans):.0f} 秒）", flush=True)
        short_at = ST.out_time(full_spans, spans[0][0], spans[0][1]) or 0.0
    studio = ST.settings(work)
    if reel:
        studio = {**studio, "bgm": reel.get("bgm") or "", "bgm_segs": [], "bgm_vol": reel.get("bgm_vol") or ("mid" if studio["bgm_vol"] == "low" else studio["bgm_vol"]), "punch": "strong"}
        if preview:
            studio["beauty"] = {}

    # 2) body at target resolution
    big = FR.main(clips, spans)                               # 用得最多的素材，不是第一段
    src_short = min(big["w"], big["h"])
    want, want_fps = ST.out_size(cfg, big)
    short_side = 1080 if preview else want
    W, H = (short_side, short_side * 16 // 9) if vertical else (short_side * 16 // 9, short_side)
    fps = 30 if preview else want_fps
    if reel and not preview:                                  # 在編輯器改過的畫面，這時候才拍
        import reel_edit
        reel = short = reel_edit.ready(work, reel, short_side / 1080, lambda m: print("  " + m, flush=True))
    bfps = min(big["fps"] or fps, fps)                  # 原片格數比成品多時，一開始就切成成品的格數，不用白算一倍
    long_ = sum(e - s for _, s, e in spans)
    os.makedirs(outdir, exist_ok=True)
    free = min(shutil.disk_usage(x).free for x in (proj, outdir)) / 1e9
    if free < 1 + long_ / 60 * (W * H / 2e6) * .25:
        print(f"輸出失敗：硬碟空間不夠，只剩 {free:.1f} GB。請先清出空間（工作台的影片選單有「清空間」）。", flush=True)
        sys.exit(1)
    pro = onejob.Progress([("pre", 30)] + ([("face", 40)] if beauty.active(studio["beauty"]) else []) + [("cut", 2)] + [("out", 30), ("check", 6)])
    # 下面算時間都用 bfps：                      # 主體是原片的格數（roughcut.render）；成品可以不一樣，例如 60 格的原片輸出 30 格，算時間一定要用這個
    print(f"[1/2] 輸出主體影片 {W}x{H}，一秒 {fps} 格…", flush=True)
    print("  " + R.hw_note(), flush=True)
    small = [t for t in ((f"{src_short}p 放大的" if src_short < short_side * .7 else ""), (f"一秒 {big['fps']:.0f} 格，畫面會補成 {fps} 格，動作不會變得更順" if big["fps"] < fps * .9 else "")) if t]
    if small:
        print("  原片是 " + "，".join(small), flush=True)
    reframe = bool(short) and vertical and not src_vertical
    body_h = (H if short.get("frame") != "blur" else W) if reframe else short_side      # 橫式裁成直式要用高的那邊，畫質才夠
    body_h = min(body_h, src_short // 2 * 2)                  # 主體最多切到原片的大小，要放大最後再放，不用白算
    post = None
    if beauty.active(studio["beauty"]):
        print("  美顏：" + "、".join(f"{v[0]} {studio['beauty'][k]}" for k, v in beauty.KEYS.items() if studio["beauty"][k]), flush=True)
        post = lambda frames, sizes, fps_, enc, hw, src=None: beauty.render(spans, frames, sizes, fps_, clips, work, studio["beauty"], enc, hw, lambda m: print(m, flush=True), lambda f: pro("face", f, "切片段和美顏"), src)  # noqa: E731
    old = os.path.join(work, "_body_short.mp4" if short else "_body.mp4")
    if os.path.exists(old):                                   # 舊版接好的大檔，現在用不到
        try:
            os.remove(old)
        except OSError:
            pass
    tz = {}
    if not short and not reel:
        import teaser
        tz = teaser.ready(sys.argv[1], W, H, bfps, R.venc_for(18, body_h, bfps, True), lambda x: print(x, flush=True), *((bili.zh, bili.FAMILY) if bl else ()))
    R.build_proxy(clips, work, stale_only=True)               # 橫直混拍的舊專案：臉的位置要用新的工作檔找
    vlist, body, segs = R.render(spans, clips, work, work, face=post, height=body_h, out_name="_body_short.mp4" if short else "_body.mp4", cq=21 if preview else 18, fps=bfps, tick=lambda f: pro("cut", f, "切片段"), split=True, pre=lambda f: pro("pre", f, "從原片切片段"))

    # 3) brand package
    import fixed
    fix = [x for x in fixed.active(bname, work, kind, brand) if "f:" + x["id"] not in off]
    intro = asset(bname, (brand.get("intro") or {}).get(kind))
    endcard = None if "end" in off else asset(bname, (brand.get("endcard") or {}).get(kind))
    placed = False
    if kind == "long" and not reel:                                # 要在讀素材和標記之前做
        import automarks as AM
        try:
            AM.endmark(sys.argv[1])
            AM.ctamark(sys.argv[1])
        except Exception as e:  # noqa: BLE001
            print("  結尾畫面略過：", e, flush=True)
        placed = bool(endcard) and AM.end_done(work)
        endcard = None if placed else endcard                      # 已經排在時間軸最後面，不要再接一次
    if reel:
        intro, endcard = None, reel.get("cta")
    end_sec = (cfg.get("end_card") or {}).get("seconds", 3)
    missing = [n for n, v in (("intro", (brand.get("intro") or {}).get(kind) and not intro),
                              ("endcard", (brand.get("endcard") or {}).get(kind) and not endcard and not placed and "end" not in off)) if v]
    yn = lambda x: "有" if x else "無"  # noqa: E731
    zh = {"intro": "片頭", "endcard": "結尾卡"}
    print(f"  固定圖示：{len(fix)} 個　片頭：{yn(intro)}　結尾卡：{'在時間軸最後面' if placed else yn(endcard)}" +
          (f"（brand.json 有設定但找不到檔案：{'、'.join(zh[m] for m in missing)}）" if missing else ""), flush=True)

    inputs, fc, seq = [], [], []
    clen, cardn = {}, {}
    idx = 0

    def add_card(path, seconds, push):
        nonlocal idx
        a, vf, aud, dur = card_input(path, W, H, fps, seconds, push)
        clen[path] = dur
        inputs.extend(a)
        fc.append(f"[{idx}:v]{vf}[v{idx}]")
        if aud:
            lv = 0.0 if os.path.basename(path).startswith("_ins") else ST.level(path, -16.0, top=12.0)     # 插入的片段自己已經調過
            fc.append(f"[{idx}:a]aresample=48000,aformat=channel_layouts=stereo,volume={lv}dB,apad,atrim=0:{round(dur * fps) / fps:.5f}[a{idx}]")     # AAC 結尾會多一點點，不剪齊會多出 1 格
        else:
            fc.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{dur:.3f}[a{idx}]")
        cardn[idx] = max(1, round(dur * fps))
        seq.append(idx)
        idx += 1

    intro_mark = lead = False
    try:
        mk = json.load(open(os.path.join(work, "marks.json"), encoding="utf-8")) if os.path.exists(os.path.join(work, "marks.json")) else []
        lead = any(m.get("teaser") for m in mk) and not short     # 有開頭預告：片頭接在預告後面
        intro_mark = any(m.get("kind") == "intro" for m in mk) or lead
    except ValueError:
        pass
    if intro and not intro_mark:
        add_card(intro, 3, False)
    # reinit_filter 0：片段的色彩標記不同時，不要中途重建濾鏡，不然 setpts 的 N 會從頭算，後面整段掉格
    inputs += ["-reinit_filter", "0", "-f", "concat", "-safe", "0", "-i", vlist, "-i", body]            # 畫面直接讀一段一段的片段，聲音是另一個檔
    b = idx
    layers = [x for x in asset_layers(work, phrases, spans, W, H, fps, vertical) if not bl or x[7].get("key") not in bili.drops(work) and not (x[7].get("source") == "brand" and "end" in off)] if not reel else []
    print(f"  素材：{len(layers)} 個" + ("（子母畫面 {} / 全螢幕 {}）".format(
        sum(x[4] != "full" for x in layers), sum(x[4] == "full" for x in layers)) if layers else "（素材分頁沒有放任何素材）"), flush=True)
    if reframe:
        if reel:
            xs = RL_.framing(spans, reel["gfx"], reel.get("clips") or [], RL_.track(work, clips, spans), 20 if reel.get("cut") else 0)[0]
        else:
            xs = ST.face_x(work, clips, spans) if short.get("frame") != "blur" else []
        fc.append(ST.reframe_filter(short, spans, xs, W, H, 16 / 9, fps).replace("[IN]", f"[{b}:v]settb=1/90000,setpts=N/{bfps}/TB,").replace("[OUT]", "[rfout]"))
        chain = "[rfout]null"
        layers = [(*l_[:6], None, {k: v for k, v in l_[7].items() if k not in ("x", "y", "w")}) for l_ in layers]   # 橫式的位置不適合直式 → 用直式預設
    else:
        chain = f"[{b}:v]settb=1/90000,setpts=N/{bfps}/TB,scale={W}:{H}:flags=lanczos,setsar=1,fps={fps},format=yuv420p"
    if not reel:
        chain += ST.flip_filter(spans, studio["flip"], bfps)
    if color.active(studio["look"], studio["adj"]):
        color.write_cube(os.path.join(work, "_look.cube"), studio["look"], studio["adj"])
        chain += "," + color.lut_filter("_look.cube")           # ffmpeg 在 work 裡執行，用檔名就好，不怕路徑有特殊字
        print(f"  調色：{ST.LOOKS.get(studio['look'], (studio['look'][2:],))[0]}" + ("" if studio["adj"]["amt"] == 100 else f" {studio['adj']['amt']}%") + ("，加上微調" if any(v for k, v in studio["adj"].items() if k != "amt") else ""), flush=True)
    styled = None
    if edl.get("seq") and not short and studio["punch"] == "off":                          # 照風格剪的：只推近 Claude 指定的鏡頭和同一個鏡頭的跳接
        import reel as RZ
        styled = RZ.zooms(spans, edl.get("zoom"))
    pz = ST.punch_expr(spans, "strong" if styled else studio["punch"], fps=bfps, only=RL_.framing(spans, reel["gfx"], reel.get("clips") or [], [], 20 if reel.get("cut") else 0)[1] + RL_.zooms(spans, reel.get("zoom")) if reel else styled)
    if pz:
        zw, zh = int(W * pz[0] / 2) * 2, int(H * pz[0] / 2) * 2
        fc.append(chain + "[pz0]")
        fc.append(f"[pz0]split[pza][pzb];[pzb]scale={zw}:{zh},crop={W}:{H}:{(zw - W) // 2}:{int((zh - H) * .38)}[pzz]")
        chain = f"[pza][pzz]overlay=0:0:enable='{pz[1]}',format=yuv420p"
        print(f"  剪接點推近：{ST.PUNCH[studio['punch']][0]}", flush=True)
    extra = overlay_layers(job, kind, W, H)
    if extra:
        chain += "," + extra
    fc.append(chain + f"[body{b}]")
    last = f"body{b}"
    nxt = b + 2
    bw = max(6, round(min(W, H) * 0.008))  # white border
    try:
        import automarks
        n_auto = 0 if reel else automarks.generate(job_path)
        if n_auto:
            print(f"  自動放上品牌標籤 {n_auto} 個（例如講到 A賞 就出現 A賞 標籤）", flush=True)
    except Exception as e:  # noqa: BLE001
        print("  品牌自動標籤略過：", e, flush=True)
    sfx, txt = mark_layers(work, spans, style)
    imgs, intro_at = getattr(mark_layers, "images", []), getattr(mark_layers, "intro", None)
    imgs = [x for x in imgs if "m:" + os.path.relpath(x[2], os.path.join(BASE, "brands", bname or "")).replace("\\", "/") not in off]
    if reel:
        import reel as RL
        sfx, txt, imgs = [(x["t"], ST.sound_path(sfx_root(style), x["p"]), .55) for x in reel.get("sfx", []) if not x.get("cta") and os.path.exists(ST.sound_path(sfx_root(style), x["p"]) or "")], [], []
    if imgs:
        print(f"  品牌標籤／圖片：{len(imgs)} 個", flush=True)
    for st, d, f, pos, pct, tf, m in imgs:
        tf = None if reframe else tf
        layers.append((st, d, f, "mimg", pos, pct, tf, m))
    if sfx or txt:
        print(f"  標記：音效 {len(sfx)} 個、字卡 {len(txt)} 個", flush=True)
    if short and short.get("show_title") and short.get("title"):
        txt.append((0.0, sum(e - s for _, s, e in spans), short["title"], "c_yellow", {"cx": .5, "cy": .23, "s": .72},
                    {"anim_in": "pop", "anim_out": "none"}))
    for k, (st, d, text, sty, tf, m) in enumerate(txt):
        png = text_card_png(text, sty, W, H, vertical, os.path.join(work, f"_card{k}.png"), (tf or {}).get("s", 1.0), (m or {}).get("hl"))
        layers.append((st, d, png, "card", sty, text, tf, m))
    for n_, (st, d, path, typ, mode, _f, *rest) in enumerate(layers):
        tf = rest[0] if rest else None   # your position/size from the editor preview (x,y = top-left, w = width; share of the frame)
        src = (rest[1] if len(rest) > 1 else None) or {}
        if typ == "video":
            inputs += ["-t", f"{d:.3f}", "-i", path]
        elif typ == "alpha":                             # 透明動畫：要用 libvpx 解碼才讀得到透明度
            inputs += ["-c:v", "libvpx-vp9", "-t", f"{d:.3f}", "-i", path]
        else:
            inputs += ["-loop", "1", "-framerate", str(fps), "-t", f"{d:.3f}", "-i", path]
        if mode == "full" and typ in ("image", "video", "alpha") and not tf:      # 滿版海報 / B 畫面：固定全螢幕。去背影片的空白處是透明的
            fd = min(0.25, d / 4)
            ease = "" if src.get("anim_in") == "none" else f"fade=t=in:st=0:d={fd:.2f}:alpha=1,"      # 「無」就是直接切。以前照樣淡入，蓋在接點上時後面的人會透出來跳一下
            ease += "" if src.get("anim_out") == "none" else f"fade=t=out:st={d - fd:.2f}:d={fd:.2f}:alpha=1,"
            fc.append(f"[{nxt}:v]scale={W}:{H}:force_original_aspect_ratio=decrease,format={'yuva420p' if typ == 'alpha' else 'yuv420p'},pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black{'@0' if typ == 'alpha' else ''},"
                      f"setsar=1,fps={fps},format=rgba,{ease}"
                      f"setpts=PTS-STARTPTS+{st:.3f}/TB[as{n_}]")
            fc.append(f"[{last}][as{n_}]overlay=0:0:eof_action=pass:enable='between(t,{st:.3f},{st + d:.3f})'[ao{n_}]")
            last = f"ao{n_}"
            nxt += 1
            continue
        iw0, ih0 = media_size(path)
        akind = {"card": "tx", "mimg": "mk"}.get(typ, "pl")
        border = typ in ("image", "video")
        if typ == "card":                                 # text card: centre + its own size
            tb = tf or {}
            tw = iw0 // 2 * 2
            cx, cy = W * tb.get("cx", .5), H * tb.get("cy", (.225 if vertical else .17) if mode == "card" else .26)
            base = ""
        else:
            box = tf or (default_box(typ, mode, vertical) if typ != "mimg" else mark_box(mode, _f))
            if typ == "mimg" and not tf and vertical:
                box = dict(zip("xyw", safe.box(box["x"], box["y"], box["w"], .6)))
            tw = max(16, int(W * box["w"]) // 2 * 2)
            th = tw * ih0 / max(1, iw0)
            cx, cy = W * box["x"] + tw / 2, H * box["y"] + th / 2
            base = (f"scale={tw - 2 * bw}:-2,pad=iw+{2 * bw}:ih+{2 * bw}:{bw}:{bw}:white," if border else f"scale={tw}:-2,")
        S, DX, DY, fades = anim_expr(src, akind, typ, st, d)
        chain = f"[{nxt}:v]{base}setsar=1,fps={fps},format=rgba,setpts=PTS-STARTPTS+{st:.3f}/TB"
        if S != "1":
            chain += f",scale=w='max(2,trunc(iw*({S})/2)*2)':h=-2:eval=frame"
        chain += "".join("," + f_ for f_ in fades)
        fc.append(chain + f"[as{n_}]")
        fc.append(f"[{last}][as{n_}]overlay=x='{cx:.1f}-w/2+({DX})*{W}':y='{cy:.1f}-h/2+({DY})*{H}':eval=frame:eof_action=pass:"
                  f"enable='between(t,{st:.3f},{st + d:.3f})'[ao{n_}]")
        last = f"ao{n_}"
        nxt += 1
    if reel:
        last, nxt = RL.layers(reel, inputs, fc, last, nxt, W, H, fps)
        print(f"  設計的畫面：{len(reel['gfx'])} 張，B 畫面：{len(reel.get('clips') or [])} 段", flush=True)
    for k, x in enumerate(fix):                          # 固定圖示：角落的 Logo、帳號
        inputs += ["-i", x["path"]]
        sc, at = fixed.overlay(x, W, H)
        fc.append(f"[{nxt}:v]{sc},format=rgba,colorchannelmixer=aa={x['op']}[fx{k}]")
        show = "" if not reel else ":enable='not(" + (ST.bsum([f"between(t,{g['s']},{g['e'] - .001:.3f})" for g in reel["gfx"] if g["full"]]) or "0") + ")'"      # 整個畫面是設計圖時不放角落的圖示
        fc.append(f"[{last}][fx{k}]overlay={at}{show}[fo{k}]")
        last = f"fo{k}"
        nxt += 1
    if job.get("subtitles", True):
        try:
            import copy
            import subtitles as SB
            ph2 = copy.deepcopy(phrases)
            try:
                import proofread
                proofread.apply_to_phrases(ph2, work)
            except Exception:  # noqa: BLE001
                pass
            ch = SB.apply_overrides(SB.chunks(ph2, job, (SB.style_for(kind) or {}).get("max_chars_per_line", 16), spans, None if reframe else SB.breaks(work)), work)
            if reframe or short:                                # 英文字幕只放在主影片，短片的行不一樣
                [x.pop("en", None) for x in ch]
            if reel:                                            # 靜音的鏡頭不放逐字稿，放 Claude 寫的字
                q = RL.ranges(spans, reel.get("mute"))
                ch = [x for x in ch if not any(a - .05 <= (x["o"] if x.get("o") is not None else out_time(spans, x["c"], x["s"]) or -1) < b - .05 for a, b in q)] + RL.texts(reel, spans)
                for x in ch:
                    x["text"] = (reel.get("fix") or {}).get(x["text"], x["text"])
            n_sub = SB.write_ass(ch, spans, kind, os.path.join(work, "_subs.ass"), out_time, *((bili.zh, bili.FAMILY) if bl else ()))
            os.makedirs(os.path.join(work, "_fonts"), exist_ok=True)
            sf = bili.FONT if bl else "MantouSans-Regular.ttf"
            shutil.copy(os.path.join(BASE, "fonts", sf), os.path.join(work, "_fonts", sf))
            if any(x.get("en") for x in ch):
                shutil.copy(os.path.join(BASE, "fonts", SB.EN_FONT[1]), os.path.join(work, "_fonts", SB.EN_FONT[1]))
                lost = sum(1 for x in ch if not x.get("en") and not x.get("hide"))
                if lost:
                    print(f"  注意：有 {lost} 行沒有英文（中文改過），到「字幕 → 英文字幕」按「補上缺的」", flush=True)
            fc.append(f"[{last}]subtitles=_subs.ass:fontsdir=_fonts[vsub]")
            last = "vsub"
            print(f"  字幕：{n_sub} 行（{'簡體，思源黑體' if bl else '饅頭黑體'}，重點句黃色）", flush=True)
        except Exception as e:  # noqa: BLE001
            print("  字幕略過：", e, flush=True)
    else:
        print("  字幕：關閉", flush=True)
    fc.append(f"[{last}]format=yuv420p[v{b}]")     # 主體一開始就用 setpts=N 對齊整格：_body 的畫面會晚 0.02 秒，不對齊的話插入片段後面會漏出 1、2 格原本的畫面
    import aigen
    snd = [(l_[0], l_[1], l_[2], float(l_[7]["vol"]), float(l_[7].get("duck", 1))) for l_ in layers if l_[3] in ("video", "alpha") and float((l_[7] or {}).get("vol") or 0) > 0 and has_audio(l_[2])]
    vin, vfc, vsrc, n_vo = aigen.voice_filters(work, spans, f"[{b + 1}:a]", nxt, snd)
    if n_vo:
        inputs += vin
        fc += vfc
        nxt += n_vo
        print(f"  配音：{n_vo - len(snd)} 段，素材原音：{len(snd)} 段", flush=True)
    import reel as RL
    hush = RL.ranges(spans, reel.get("mute")) if reel else RL.ranges(spans, edl.get("mute")) if edl.get("mute") and not short else []
    if hush:                                                  # 只要畫面、不要現場聲音的鏡頭
        fc.append(f"{vsrc}volume=0:enable='" + ST.bsum([f"between(t,{a:.3f},{b:.3f})" for a, b in hush]) + "'[vhush]")
        vsrc = "[vhush]"
    vox = ST.VOICES[studio["voice"]]
    af0 = "aresample=48000,aformat=channel_layouts=stereo" + ("," + vox[1] + ",aresample=48000,aformat=channel_layouts=stereo" if vox[1] else "")
    gain = ST.level(body, -16.0, af0) if not hush or sum(b - a for a, b in hush) < long_ - 1 else 0
    if vox[1]:
        print(f"  人聲處理：{vox[0]}", flush=True)
    if sfx:
        labs = []
        import sfx as FX
        for k, (st, f, vol) in enumerate(sfx):
            x = FX.get(f)                                        # 前面空白拿掉、大小聲調好的那一份；慢慢變大的提早一點，重音才落在標記上
            inputs += ["-i", x["file"]]
            ms = round((st - x["lead"]) * 1000)
            fc.append(f"[{nxt}:a]aresample=48000,aformat=channel_layouts=stereo,{f'atrim=start={-ms / 1000:.3f},asetpts=PTS-STARTPTS,' if ms < 0 else ''}volume={vol:.2f},adelay={max(0, ms)}|{max(0, ms)}[sx{k}]")
            labs.append(f"[sx{k}]")
            nxt += 1
        fc.append(f"{vsrc}{af0},volume={gain}dB[ab{b}]")           # 只調人聲：音效本來就調好了，不可以跟著放大
        fc.append(f"[ab{b}]{''.join(labs)}amix=inputs={len(labs) + 1}:duration=first:normalize=0[a{b}]")
    else:
        fc.append(f"{vsrc}{af0},volume={gain}dB[a{b}]")
    idx = nxt
    import insert
    cuts = [(t, f, d, m) for t, f, d, m in insert.clips_for(work, spans, segs, W, H, fps, sfx_root(style), lambda x: print(x, flush=True), not short, {*bili.drops(work), *(m_.get("key") for m_ in ST._read(os.path.join(work, "marks.json"), []) if m_.get("end") and "end" in off)} if bl else (), tz)] if not reel else []
    if cuts:
        print(f"  插入片段：{len(cuts)} 個，成品多 {sum(x[2] for x in cuts):.1f} 秒", flush=True)
    ins_at = [(t, d, m) for t, _, d, m in cuts]
    if intro and intro_mark:
        if intro_at and intro_at > 0.5:
            cuts.append((intro_at, intro, 0, None))
            print(f"  片頭過場：放在 {int(intro_at // 60)}:{int(intro_at % 60):02d}（你在剪輯器指定的位置）", flush=True)
        else:                        # 片頭標記落在被剪掉的地方 → 放最前面
            cuts.append((0.0, intro, 0, None)) if lead else cuts.insert(0, (0.0, intro, 0, None))
    cuts.sort(key=lambda x: x[0])
    total_b = sum(e - s for _, s, e in spans)
    pts = sorted({round(t, 3) for t, *_ in cuts if 0.05 < t < total_b - 0.05})
    edge, at, en = [(0.0, 0)], 0.0, 0                           # 每個剪接點實際在第幾格：算法跟 roughcut.render 一樣，插入點才不會差 1 格
    eb = [(0, 0)]                                              # 同上：(主體第幾格, 成品第幾格)
    for _, s_, e_ in spans:
        at += e_ - s_
        en = max(en + 1, round(at * bfps))                   # 主體的第幾格
        edge.append((at, int(en / bfps * fps + .5)))          # 換成成品的第幾格，跟 ffmpeg 的 fps 濾鏡一樣四捨五入
        eb.append((en, edge[-1][1]))
    where = {}                                                 # 每一段主體是第幾格到第幾格
    if not pts:
        parts = [(0.0, b)]
        where[b] = (0, edge[-1][1])
    else:                            # 主體切成幾段，中間放插入的片段
        ns = len(pts) + 1
        fc.append(f"[v{b}]split={ns}" + "".join(f"[vs{k}]" for k in range(ns)))
        fc.append(f"[a{b}]asplit={ns}" + "".join(f"[as{k}s]" for k in range(ns)))

        def fr(t):
            near = min(edge, key=lambda q: abs(q[0] - t))
            return near[1] if abs(near[0] - t) < .4 / fps else round(t * fps)
        parts = []
        for k, (x, y) in enumerate(zip([0.0] + pts, pts + [None])):
            g = lambda t: fr(t) / fps  # noqa: E731   切在整格上，畫面和聲音才一樣長
            r_ = f"{g(x):.5f}" + (f":{g(y):.5f}" if y is not None else "")
            rv = f"start_frame={fr(x)}" + (f":end_frame={fr(y)}" if y is not None else "")     # 用格數切；用秒數會因為進位漏出 1 格
            fc.append(f"[vs{k}]trim={rv},setpts=PTS-STARTPTS[v{b}p{k}]")
            fc.append(f"[as{k}s]atrim={r_},asetpts=PTS-STARTPTS[a{b}p{k}]")
            parts.append((x, f"{b}p{k}"))
            where[f"{b}p{k}"] = (fr(x), fr(y) if y is not None else edge[-1][1])
    for k, (x, lab) in enumerate(parts):
        for t, f, _, m in cuts:
            tt = round(t, 3) if 0.05 < t < total_b - 0.05 else (0.0 if t <= 0.05 else None)
            if tt == x:
                add_card(f, 3, False)
        seq.append(lab)
    for t, f, _, m in cuts:
        if t >= total_b - 0.05:
            add_card(f, 3, False)
    if endcard:
        add_card(endcard, end_sec, True)

    n = len(seq)
    fc.append("".join(f"[v{i}][a{i}]" for i in seq) + f"concat=n={n}:v=1:a=1[vc][ac]")
    lufs = cfg.get("loudness_lufs", -14)
    bgm = ST.sound_path(sfx_root(style), studio["bgm"]) if studio["bgm"] else None
    mix = None
    DUCK = "sidechaincompress=threshold=0.03:ratio=2.2:attack=150:release=1400"      # 講話時慢慢變小、慢慢回來，不會一句一句忽大忽小
    if studio["bgm_segs"]:                                     # 章節配樂：混成一條連續的音樂（dj.py），跟剪輯器裡聽到的同一條
        import dj
        import music
        bgm = None
        blen = sum(e - s for _, s, e in spans)
        front = bool(intro) and intro not in [f for _, f, *_ in cuts]                 # 片頭放最前面
        lead = clen.get(intro, 0.0) if front else 0.0
        if front and not has_audio(intro):
            lead = 0.0
        pu = [(t, (d or clen.get(f, 0))) for t, f, d, _ in cuts] + ([(-1.0, clen[intro])] if front and not lead else [])
        total = blen + sum(d for _, d in pu) + (clen.get(endcard, 0) if endcard else 0)
        try:
            mix, how = dj.ensure(work, music.place(music.segments(studio["bgm_segs"], full_spans, short_at, blen), pu, total), round(total, 2), sfx_root(style),
                                 lambda m: print("  " + m, flush=True))
        except (ValueError, RuntimeError, OSError) as e:
            print(f"  （配樂沒有放上去：{e}）", flush=True)
    gate = "anull"
    if mix or bgm:                                             # 插入的影片自己有聲音、或指定不放的地方，背景音樂先停
        try:
            import bgmskip
            kc = {a_["key"]: a_ for a_ in ST._read(os.path.join(work, "assets.json"), {}).values()}
            ps, seen, ins_, more = {a_["path"]: k_ for k_, a_ in vcut.live_all(kc, work).items()}, set(), [], []
            f_lead = clen.get(intro, 0.0) if intro and intro not in [f for _, f, *_ in cuts] else 0.0
            if f_lead and has_audio(intro) and studio["bgm_skip"] and bgmskip.measure(intro):
                more.append((0.0, f_lead))
            for t, f, d, m in cuts:
                a_ = kc.get((m or {}).get("key")) or {}
                on = (bgmskip.measure(f) if has_audio(f) else False) if m is None else \
                    a_.get("type") == "video" and not a_.get("alpha") and float(m.get("vol", 1)) > 0 and m.get("bgm") != "on" and bgmskip.heard(work, a_["key"], a_["path"])
                ins_.append((t, d or clen.get(f, 0), bool(on)))
            cov = [(l_[0], l_[1]) for l_ in layers if l_[3] in ("video", "alpha") and float((l_[7] or {}).get("vol") or 0) > 0 and (l_[7] or {}).get("bgm") != "on" and l_[2] in ps and bgmskip.heard(work, ps[l_[2]], kc[ps[l_[2]]]["path"])]
            off = bgmskip.ranges(studio, spans, ins_, cov, f_lead, more)
            gate = bgmskip.filt(off)
            up = bgmskip.lifts(studio, spans, edl.get("mute"), ins_, f_lead)
            if up:
                gate += "," + bgmskip.lift_filt(up)
            if off:
                print(f"  背景音樂避開 {len(off)} 個地方：" + "、".join(f"{int(a // 60)}:{int(a % 60):02d}～{int(b // 60)}:{int(b % 60):02d}" for a, b in off[:8]) + ("…" if len(off) > 8 else ""), flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"  （背景音樂沒有避開插入片段：{e!r}）", flush=True)
    if mix:
        inputs += ["-i", mix]
        fc.append(f"[ac]{ST.LIMIT},aresample=48000,asplit[vx1][vx2]")
        fc.append(f"[{idx}:a]aresample=48000,aformat=channel_layouts=stereo,volume={ST.BGM_LUFS[studio['bgm_vol']][1] - dj.LOUD}dB,adelay={int(lead * 1000)}|{int(lead * 1000)},apad=whole_dur={total + lead:.3f},{gate}[bg0]")
        fc.append(f"[bg0][vx2]{DUCK}[bg1]")
        fc.append("[vx1][bg1]amix=inputs=2:duration=first:normalize=0[ac2]")
        fc.append(f"[ac2]{ST.LIMIT}[ao]")
        idx += 1
        print(f"  配樂混音：{sum(1 for x in how if x['p'])} 首歌接成一條（{ST.BGM_LUFS[studio['bgm_vol']][0]}，講話時自動變小）", flush=True)
    elif bgm and os.path.exists(bgm):
        # 人聲先定在 -16，配樂定在固定的小聲，講話時再自動壓低
        total = sum(e - s for _, s, e in spans) + sum(clen.values())
        bi, blv = idx, ST.BGM_LUFS[studio["bgm_vol"]][1]
        inputs += ["-stream_loop", "-1", "-t", f"{total:.3f}", "-i", bgm]
        idx += 1
        fc.append(f"[ac]{ST.LIMIT},aresample=48000,asplit[vx1][vx2]")
        fc.append(f"[{bi}:a]aresample=48000,aformat=channel_layouts=stereo,loudnorm=I=-24:TP=-3:LRA=7,aresample=48000,volume={blv + 24}dB,"
                  f"afade=t=in:d=0.8,afade=t=out:st={max(0, total - 2):.3f}:d=2,{gate}[bg0]")
        fc.append(f"[bg0][vx2]{DUCK}[bg1]")
        fc.append("[vx1][bg1]amix=inputs=2:duration=first:normalize=0[ac2]")
        fc.append(f"[ac2]{ST.LIMIT}[ao]")
        print(f"  背景音樂：{os.path.basename(bgm)}（{ST.BGM_LUFS[studio['bgm_vol']][0]}，講話時自動變小）", flush=True)
    else:
        if bgm:
            print(f"  （找不到背景音樂檔，略過：{studio['bgm']}）", flush=True)
        fc.append(f"[ac]{ST.LIMIT}[ao]")

    nv = R.hw()["use"] != "cpu"
    venc = R.venc_for(23 if preview else 18, short_side, fps)
    title = R.re.sub(r'[\\/:*?"<>|]+', "_", job.get("title") or "成品")
    out = os.path.join(outdir, f"{'B站版' if bl else '成品'}{'_預覽' if preview else ''}_{title}.mp4")
    if short:
        outdir = os.path.join(outdir, "精華短片")
        out = os.path.join(outdir, ("B站版_" if bl else "") + R.re.sub(r'[\\/:*?"<>|\s]+', "_", short["title"]) + f"_{short['id']}.mp4")
    if reel and preview:                                      # 試片：給 Claude 看的
        outdir = RL.rdir(work, reel["id"])
        out = os.path.join(outdir, "preview.mp4")
    os.makedirs(outdir, exist_ok=True)
    part = os.path.join(outdir, f"_輸出中_{'s' if short else 'f'}{'b' if bl else ''}.mp4")            # 先寫在旁邊，做好才換掉上一支，失敗也不會弄壞舊的成品
    print("[2/2] 加上品牌素材並輸出成品…", flush=True)
    cmd = [FF, "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(fc), "-map", "[vc]", "-map", "[ao]",
           *venc, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", part]
    length = sum(e - s for _, s, e in spans) + sum(clen.values())
    go = lambda c: encode(c, work, length, lambda f: pro("out", f, "合成字幕、素材、音樂"))  # noqa: E731
    code, why, files, snd = 1, "", [], ""
    order = [("b", *where[x]) if x in where else ("c", x, cardn[x]) for x in seq]
    k = 1 if reframe or reel else pieces.count(sum(x[2] - x[1] if x[0] == "b" else x[2] for x in order), fps, W, H, R.hw()["use"])
    if k > 1:                                                 # 分成幾段同時合成
        try:
            todo = pieces.jobs(fc, inputs, b, bfps, fps, order, eb, segs, [(n_, x[0], x[0] + x[1]) for n_, x in enumerate(layers)], k, work)
            print(f"  分成 {len(todo)} 段同時合成", flush=True)
            code, why, files, snd = pieces.make(todo, fc, inputs, venc, encode, work, part, fps, lufs, lambda f: pro("out", f, "合成字幕、素材、音樂"), lambda m: print(m, flush=True))
        except (OSError, ValueError, KeyError, IndexError, RuntimeError) as e:
            code, why = 1, repr(e)
        if code:
            files = []
            pro.t.pop("out", None)
            print(f"  分段合成沒有成功（{why[-200:]}），改成一次做完…", flush=True)
    if code != 0:
        code, why = go(cmd)
    if code != 0 and nv:                                     # 顯示卡編碼失敗或停住：改用 CPU 再做一次，不要整支重來
        print(f"  顯示卡編碼沒有成功（{why[-160:]}），改用 CPU 再做一次，會比較慢…", flush=True)
        k = cmd.index(venc[1]) - 1
        code, why = go(cmd[:k] + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18" if not preview else "23"] + cmd[k + len(venc):])
    if code != 0:
        if os.path.exists(part):
            os.remove(part)
        print("輸出失敗：", why or "程式被中斷（可能是記憶體不夠，先關掉其他程式再試一次）", flush=True)
        sys.exit(1)
    try:                                     # 成品自我檢查：真的把輸出的影片看過一遍
        pro("check", 0, "檢查成品")
        print("檢查成品…（影片已經做好、存好了，這一步只是再看一遍有沒有黑畫面和沒聲音）", flush=True)
        g = 0 if files else ST.fix_loudness(part, lufs)
        if g:
            print(f"  整體音量自動調整 {g:+.1f} dB", flush=True)
        body_len = sum(e - s for _, s, e in spans)
        at_start = bool(intro) and not (intro_mark and intro_at and intro_at > 0.5)
        qs = [list(x) for x in spans]
        for t_, d_, m_ in reversed(ins_at):          # 讓檢查結果的時間對得上（插入的那幾秒算在插入點）
            acc = 0.0
            for i_, (c_, s_, e_) in enumerate(qs):
                if acc <= t_ <= acc + e_ - s_:
                    x_ = s_ + t_ - acc
                    qs[i_:i_ + 1] = [[c_, s_, x_], [m_["c"], m_["t"], m_["t"] + d_], [c_, x_, e_]]
                    break
                acc += e_ - s_
        off, quiet = clen.get(intro, 0.0) if intro else 0.0, []
        if not at_start and off:
            off = 0.0
        for t_, d_, m_ in ins_at:
            quiet.append((off + t_, off + t_ + d_))
            off += d_
        out = swap(part, out)
        q = ST.qc(out, body_len + sum(clen.values()), qs, clen.get(intro, 0.0) if at_start else 0.0, vertical, quiet, files, snd, lambda f: pro("check", f, "檢查成品（影片已經存好了）"))
        if not short and not bl:
            ST._write(os.path.join(work, "qc.json"), q)
        for it in q["items"]:
            print(f"  {'✓' if it['ok'] else '⚠'} {it['msg']}" + (f"（{int(it['o'] // 60)}:{int(it['o'] % 60):02d}）" if "o" in it else ""), flush=True)
        if short and not bl and not (reel and preview):
            sj = ST._read(os.path.join(work, "shorts.json"), {})
            for x in sj.get("items", []):
                if x["id"] == short["id"]:
                    x["file"], x["qc"], x["done"] = os.path.relpath(out, proj) if out.startswith(os.path.join(proj, "")) else out, [i["msg"] for i in q["items"] if not i["ok"]], time.strftime("%m-%d %H:%M")
                    if reel:
                        x["fresh"] = True                       # 成品是最新改過的樣子
            ST._write(os.path.join(work, "shorts.json"), sj)
    except Exception as e:  # noqa: BLE001
        print("  成品檢查略過：", e, flush=True)
    pieces.clean(work)
    if os.path.exists(part):
        out = swap(part, out)
    msg = f"{'B 站版' if bl else ''}成品完成！花了 {time.time() - t0:.0f} 秒\n檔案：{out}"
    open(os.path.join(work, "FINISH_DONE.txt"), "w", encoding="utf-8").write(msg + "\n")
    print(msg, flush=True)


if __name__ == "__main__":
    try:
        if "--both" in sys.argv:
            P_ = onejob.Progress
            P_.part, P_.tag = (0, .5), "（1/2 原版）"
            main()
            P_.part, P_.tag = (.5, 1), "（2/2 B 站版）"
            main(True)
        else:
            main("--bili" in sys.argv)
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        print(f"輸出失敗：{type(e).__name__} {e}", flush=True)
        sys.exit(1)
    finally:                                                  # 正常結束或失敗都會到這裡；電腦當掉就不會，記號留著，下次才知道
        onejob.done(os.path.join(os.path.dirname(os.path.abspath(next(x for x in sys.argv[1:] if x.endswith(".json")))), "work"))
