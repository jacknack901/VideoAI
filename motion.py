"""B 畫面動畫：數字滾動、排名、比較長條、重點條列。在本機畫成影片（免費），Claude 只需要寫一行內容。
make(kind, fields, W, H, sec, out)   kind: num / rank / bars / list
"""
import math
import os
import re
import shutil
import subprocess

FF = shutil.which("ffmpeg") or "ffmpeg"
FPS = 30
YEL, WHITE, DIM = (255, 226, 0), (255, 255, 255), (176, 184, 205)
KINDS = {"num": "數字滾動", "rank": "排名卡", "bars": "比較長條", "list": "重點條列"}


def ease(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def back(x):
    x = max(0.0, min(1.0, x))
    return 1 + 2.70158 * (x - 1) ** 3 + 1.70158 * (x - 1) ** 2


def number(s):
    """'日幣36,500元' → ('日幣', 36500.0, '元', 小數位, 有沒有逗號)"""
    m = re.search(r"\d[\d,]*(?:\.\d+)?", s)
    if not m:
        return None
    t = m.group(0)
    return s[:m.start()], float(t.replace(",", "")), s[m.end():], len(t.split(".")[1]) if "." in t else 0, "," in t


def fmt(v, dec, comma):
    return f"{v:,.{dec}f}" if comma else f"{v:.{dec}f}"


def _bg(W, H):
    import numpy as np
    from PIL import Image
    y, x = np.mgrid[0:H // 8, 0:W // 8].astype(np.float32)
    x, y = x / (W / 8), y / (H / 8)
    g = np.exp(-(((x - .5) * W / H * .9) ** 2 + (y - .42) ** 2) * 5)[..., None]
    im = (np.array([13, 16, 30]) + g * np.array([34, 46, 104])).clip(0, 255).astype("uint8")
    return Image.fromarray(im, "RGB").resize((W, H), Image.BICUBIC)


def _text(text, px, color, maxw, stroke=0):
    from PIL import Image, ImageDraw
    import cover
    text = cover.loc(text)
    while True:
        f = cover.font(px)
        b = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text or " ", font=f, stroke_width=stroke)
        if b[2] - b[0] <= maxw or px < 24:
            break
        px = int(px * .93)
    im = Image.new("RGBA", (b[2] - b[0] + 8, b[3] - b[1] + 8), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((4 - b[0], 4 - b[1]), text, font=f, fill=color + (255,), stroke_width=stroke, stroke_fill=(0, 0, 0, 255))
    return im


def _put(fr, im, cx, cy, scale=1.0, alpha=1.0, anchor="c"):
    from PIL import Image
    if alpha <= 0.01 or scale <= 0.02:
        return
    if abs(scale - 1) > .004:
        im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.BILINEAR)
    x = int(cx - (im.width / 2 if anchor == "c" else 0))
    m = im.getchannel("A")
    if alpha < .99:
        m = m.point(lambda v: int(v * alpha))
    fr.paste(im.convert("RGB"), (x, int(cy - im.height / 2)), m)


def make(kind, f, W, H, sec, out):
    from PIL import Image, ImageDraw
    vert, u = H > W, min(W, H) / 1080
    bg, n = _bg(W, H), int(sec * FPS)
    mw = int(W * .86)
    f = [x.strip() for x in f] + [""] * 4
    layers = {}

    def T(key, text, px, color=WHITE, maxw=mw):
        if (key, text) not in layers:
            layers[(key, text)] = _text(text, int(px * u), color, maxw)
        return layers[(key, text)]

    if kind == "num":                       # 標題 | 日幣36,500元 | 補充
        num = number(f[1])

        def draw(fr, t):
            _put(fr, T("a", f[0], 76, DIM), W / 2, H * (.36 if vert else .27), alpha=ease(t / .35))
            if num:
                pre, v, suf, dec, comma = num
                k = ease((t - .15) / 1.1)
                s = pre + fmt(v * k if k < 1 else v, dec, comma) + suf
            else:
                k, s = 1, f[1]
            size = T("size", f[1], 210, YEL).height / (210 * u)        # 位數變多也不會忽大忽小
            im = _text(s, max(24, int(210 * u * min(1, size * 1.12))), YEL, mw) if k < 1 else T("size", f[1], 210, YEL)
            hit = 1 + .10 * math.sin(math.pi * min(1, max(0, (t - 1.25) / .28)))
            _put(fr, im, W / 2, H * .5, scale=hit, alpha=ease((t - .1) / .2))
            if f[2]:
                _put(fr, T("c", f[2], 72), W / 2, H * (.63 if vert else .73), alpha=ease((t - 1.35) / .3))
    elif kind == "rank":                    # 第3名 | 名稱 | 補充
        def draw(fr, t):
            _put(fr, T("a", f[0], 190, YEL), W / 2, H * (.38 if vert else .31), scale=back(t / .4))
            w = int(W * .5 * ease((t - .3) / .4))
            if w > 2:
                ImageDraw.Draw(fr).rectangle((W / 2 - w / 2, H * .485, W / 2 + w / 2, H * .485 + 6 * u), fill=(225, 30, 40))
            _put(fr, T("b", f[1], 116), W / 2 + (1 - ease((t - .4) / .45)) * W * .25, H * .60, alpha=ease((t - .4) / .3))
            if f[2]:
                _put(fr, T("c", f[2], 78, DIM), W / 2, H * (.70 if vert else .78), alpha=ease((t - .85) / .3))
    elif kind == "bars":                    # 標題 | A:10,B:20 （名稱:數值，逗號要用全形、或寫 36500）
        rows = []
        for r in re.split(r"[;；]", f[1]):
            if ":" in r or "：" in r:
                a, b = re.split(r"[:：]", r, maxsplit=1)
                nb = number(b)
                if nb:
                    rows.append((a.strip(), b.strip(), nb[1]))
        rows = rows[:5]
        if not rows:
            raise ValueError("長條圖沒有數值")
        top = max(r[2] for r in rows) or 1

        def draw(fr, t):
            d = ImageDraw.Draw(fr)
            _put(fr, T("a", f[0], 84), W / 2, H * (.24 if vert else .15), alpha=ease(t / .3))
            y0, step = (H * .36, H * .10) if vert else (H * .33, H * .60 / max(3, len(rows)))
            x0, full = W * .08, W * (.84 if vert else .80)
            for i, (a, b, v) in enumerate(rows):
                k = ease((t - .25 - i * .18) / .8)
                y, hb = y0 + i * step, 40 * u
                _put(fr, T(f"n{i}", a, 54, maxw=int(full * .6)), x0, y - 46 * u, alpha=min(1, k * 3), anchor="l")
                d.rounded_rectangle((x0, y, x0 + full, y + hb), radius=hb / 2, fill=(38, 45, 70))
                if k > .02:
                    d.rounded_rectangle((x0, y, x0 + max(hb, full * v / top * k), y + hb), radius=hb / 2, fill=YEL if v == top else (92, 142, 255))
                im = T(f"v{i}", b, 58, YEL if v == top else WHITE)
                _put(fr, im, x0 + full - im.width, y - 46 * u, alpha=ease((t - .8 - i * .18) / .3), anchor="l")
    elif kind == "list":                    # 標題 | 一；二；三
        rows = [x.strip() for x in re.split(r"[;；]", f[1]) if x.strip()][:5]
        if not rows:
            raise ValueError("條列沒有內容")

        def draw(fr, t):
            d = ImageDraw.Draw(fr)
            _put(fr, T("a", f[0], 92, YEL), W / 2, H * (.26 if vert else .17), scale=back(t / .35))
            gap = min(.6, max(.3, (sec - 1.4) / len(rows)))
            for i, r in enumerate(rows):
                k = ease((t - .45 - i * gap) / .35)
                y = H * (.38 if vert else .36) + i * (125 if vert else 122) * u
                x = W * (.10 if vert else .22) - (1 - k) * 70 * u
                if k > .05:
                    q = 13 * u * k
                    d.ellipse((x - q, y - q, x + q, y + q), fill=(225, 30, 40))
                _put(fr, T(f"r{i}", r, 78, maxw=int(W * (.76 if vert else .62))), x + 44 * u, y, alpha=k, anchor="l")
    else:
        raise ValueError(f"不認識的動畫：{kind}")
    p = subprocess.Popen([FF, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out],
                         stdin=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    last = None
    for i in range(n):
        t = i / FPS
        if last is None or t < 3.4:                   # 動完就停住，不用重畫
            fr = bg.copy()
            draw(fr, t)
            last = fr.tobytes()
        p.stdin.write(last)
    p.stdin.close()
    if p.wait() or not os.path.exists(out):
        raise RuntimeError("動畫輸出失敗")
    return out
