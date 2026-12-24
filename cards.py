"""特殊字卡：每一種都是一張透明底的圖。draw(文字, 樣式, 字級, 最大寬度)。用固定亂數，預覽和輸出一模一樣。"""
import math
import os
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

BASE = os.path.dirname(os.path.abspath(__file__))
NOTO, MANTOU = "NotoSansTC-Black.otf", "MantouSans-Regular.ttf"
STYLES = {
    "s_red": "紅色火焰漸層", "s_orange": "橘色漸層", "s_pink": "粉紅漸層", "s_purple": "紫色漸層", "s_redline": "白字紅框", "s_blueline": "白字藍框",
    "s_3d": "立體字", "s_neon": "霓虹燈", "s_glitch": "故障風", "s_marker": "螢光筆",
    "s_news": "快訊條", "s_price": "價格吊牌", "s_bubble": "對話框", "s_think": "內心話", "s_burst": "爆炸框", "s_note": "便利貼", "s_ticket": "一番賞票券", "s_stamp": "印章", "s_manga": "漫畫集中線", "s_warn": "警告條",
}
GRAD = {"s_red": ((255, 214, 60), (232, 20, 20)), "s_orange": ((255, 240, 90), (255, 110, 0)), "s_pink": ((255, 235, 245), (255, 60, 150)), "s_purple": ((240, 190, 255), (130, 50, 240))}
BLACK, WHITE = (12, 12, 14, 255), (255, 255, 255, 255)


def _f(name, px):
    import cover
    return ImageFont.truetype(os.path.join(BASE, "fonts", "NotoSansSC-Black.ttf" if getattr(cover.LOC, "sc", 0) else name), px)      # B 站版：原本兩種字型缺簡體字


def _size(text, f, sw=0):
    text = _loc(text)
    return ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f, stroke_width=sw)


def _fit(text, name, px, maxw):
    while True:
        f = _f(name, px)
        l, _, r, _ = _size(text, f)
        if r - l <= maxw or px < 26:
            return f, px
        px = int(px * .94)


def _loc(t):
    import cover
    return cover.loc(t)


def _mask(text, f, size, org, sw=0):
    text = _loc(text)
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).text(org, text, font=f, fill=255, stroke_width=sw, stroke_fill=255)
    return m


def _paste(im, color, m, off=(0, 0)):
    lay = Image.new("RGBA", im.size, color[:3] + (0,))
    a = Image.new("L", im.size, 0)
    a.paste(m, off)
    if len(color) > 3 and color[3] < 255:
        a = a.point(lambda v: v * color[3] // 255)
    lay.putalpha(a)
    im.alpha_composite(lay)


def _grad(size, y0, y1, a, b):
    g = Image.linear_gradient("L").resize((1, max(1, y1 - y0)))
    col = Image.new("L", (1, size[1]), 0)
    col.paste(g, (0, y0))
    if y1 < size[1]:
        col.paste(255, (0, y1, 1, size[1]))
    return Image.composite(Image.new("RGB", size, b), Image.new("RGB", size, a), col.resize(size))


def _text(text, name, px, maxw, rings, fill, shadow=True):
    """文字＋好幾圈外框。rings：[(顏色, 寬度比例)] 從最外圈到最內圈（寬度從字邊算起）"""
    big = max([r for _, r in rings] or [0])
    f, px = _fit(text, name, px, int(maxw / (1 + big * .6)))
    sw = int(px * big)
    l, t, r, b = _size(text, f, sw)
    pad = int(px * .22)
    size, org = (r - l + 2 * pad, b - t + 2 * pad), (pad - l, pad - t)
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    if shadow:
        _paste(im, (0, 0, 0, 170), _mask(text, f, size, org, sw).filter(ImageFilter.GaussianBlur(px * .06)), (int(px * .05), int(px * .08)))
    for c, k in rings:
        _paste(im, c, _mask(text, f, size, org, int(px * k)))
    m = _mask(text, f, size, org)
    if isinstance(fill[0], tuple):
        x0, y0, x1, y1 = m.getbbox() or (0, 0, *size)
        g = _grad(size, y0, y1, *fill).convert("RGBA")
        g.putalpha(m)
        im.alpha_composite(g)
    else:
        _paste(im, fill, m)
    return im


def _plain(text, name, px, maxw, color):
    f, px = _fit(text, name, px, maxw)
    l, t, r, b = _size(text, f)
    im = Image.new("RGBA", (r - l + 4, b - t + 4), (0, 0, 0, 0))
    _paste(im, color, _mask(text, f, im.size, (2 - l, 2 - t)))
    return im, px


def _shape(size, draw):
    """放大三倍畫再縮小，邊緣才平滑"""
    m = Image.new("L", (size[0] * 3, size[1] * 3), 0)
    draw(ImageDraw.Draw(m), 3)
    return m.resize(size, Image.LANCZOS)


def _board(size, m, color, line=None, lw=0):
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    if line:
        _paste(im, line, m)
        g = lw + 2
        m = ImageOps.expand(m, g, 0)                      # 靠邊的地方也要有框線
        while lw > 0:
            k = min(lw, 8)
            m, lw = m.filter(ImageFilter.MinFilter(k * 2 + 1)), lw - k
        m = m.crop((g, g, g + size[0], g + size[1]))
    _paste(im, color, m)
    return im


def _shadow(im, px):
    g = int(px * .2)
    out = Image.new("RGBA", (im.width + 2 * g, im.height + 2 * g), (0, 0, 0, 0))
    _paste(out, (0, 0, 0, 130), im.getchannel("A").filter(ImageFilter.GaussianBlur(px * .05)), (g + int(px * .03), g + int(px * .06)))
    out.alpha_composite(im, (g, g))
    return out


BOARDS = {"s_marker", "s_news", "s_warn", "s_price", "s_bubble", "s_think", "s_burst", "s_note", "s_ticket", "s_stamp", "s_manga"}


def draw(text, style, px, maxw):
    im = _draw(text, style, px, maxw)
    return _shadow(im, px) if style in BOARDS else im


def _draw(text, style, px, maxw):
    rnd = random.Random(len(text) * 7 + 3)
    if style in GRAD:
        return _text(text, NOTO, int(px * 1.12), maxw, [(WHITE, .2), (BLACK, .14)], GRAD[style])
    if style in ("s_redline", "s_blueline"):
        return _text(text, NOTO, int(px * 1.1), maxw, [(WHITE, .2), ((226, 24, 36, 255) if style == "s_redline" else (24, 92, 230, 255), .14)], WHITE)
    if style == "s_3d":
        f, p = _fit(text, NOTO, int(px * 1.15), int(maxw * .94))
        n, sw = max(5, int(p * .13)), max(3, int(p * .05))
        l, t, r, b = _size(text, f, sw)
        im = Image.new("RGBA", (r - l + n + 12, b - t + n + 12), (0, 0, 0, 0))
        m = _mask(text, f, im.size, (6 - l, 6 - t), sw)
        for i in range(n, 0, -1):
            _paste(im, (120 + 60 * (n - i) // n, 10, 14, 255), m, (i, i))
        _paste(im, WHITE, m)
        _paste(im, (238, 32, 40, 255), _mask(text, f, im.size, (6 - l, 6 - t)))
        return im
    if style == "s_neon":
        f, p = _fit(text, MANTOU, px, int(maxw * .86))
        l, t, r, b = _size(text, f)
        pad = int(p * .5)
        im = Image.new("RGBA", (r - l + 2 * pad, b - t + 2 * pad), (0, 0, 0, 0))
        org, sw = (pad - l, pad - t), max(2, p // 26)
        m = _mask(text, f, im.size, org, sw)
        _paste(im, (30, 0, 40, 200), m.filter(ImageFilter.GaussianBlur(p * .16)).point(lambda v: min(255, v * 2)))
        for k in (.17, .09, .04):
            _paste(im, (255, 40, 170, 255), m.filter(ImageFilter.GaussianBlur(p * k)))
        _paste(im, (255, 110, 205, 255), m)
        _paste(im, (255, 240, 250, 255), _mask(text, f, im.size, org))
        return im
    if style == "s_glitch":
        base = _text(text, NOTO, int(px * 1.08), int(maxw * .94), [(BLACK, .1)], WHITE, shadow=False)
        a, d = base.getchannel("A"), max(4, int(px * .06))
        im = Image.new("RGBA", (base.width + 4 * d, base.height), (0, 0, 0, 0))
        for c, dx in (((0, 240, 255, 230), 0), ((255, 0, 90, 230), 4 * d)):
            _paste(im, c, a, (dx, 0))
        im.alpha_composite(base, (2 * d, 0))
        y = int(base.height * .2)
        while y < base.height * .82:                      # 幾條橫線錯開
            h, dx = rnd.randint(3, max(4, base.height // 11)), rnd.choice((-2, -1, 1, 2)) * d
            s = im.crop((0, y, im.width, y + h))
            im.paste((0, 0, 0, 0), (0, y, im.width, y + h))
            im.paste(s, (dx, y))
            y += h + rnd.randint(base.height // 9, base.height // 4)
        return im
    if style == "s_marker":
        t, p = _plain(text, NOTO, px, int(maxw * .9), BLACK)
        W, H = t.width + int(p * .7), t.height + int(p * .5)
        m = _shape((W, H), lambda d, k: d.polygon([(int(x * k), int(y * k)) for x, y in ((p * .12, H * .16), (W - p * .05, H * .06), (W - p * .16, H * .9), (p * .02, H * .97))], fill=255))
        im = _board((W, H), m, (255, 238, 0, 255))
        im.alpha_composite(t, (int(p * .35), int(p * .25)))
        return im
    if style in ("s_news", "s_warn"):
        lab = "快訊" if style == "s_news" else "注意"
        a, p = _plain(lab, NOTO, int(px * .8), maxw, WHITE if style == "s_news" else (255, 214, 0, 255))
        t, _ = _plain(text, NOTO, int(px * .86), int(maxw * .94) - a.width - int(p * 1.6), BLACK)
        H = int(max(a.height, t.height) + p * .7)
        x1 = a.width + int(p * .8)
        W = x1 + t.width + int(p * .8)
        im = _board((W + 8, H + 8), _shape((W + 8, H + 8), lambda d, k: d.rectangle((0, 0, W * k, H * k), fill=255)), (250, 250, 250, 255) if style == "s_news" else (255, 214, 0, 255))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, x1, H), fill=(214, 18, 30, 255) if style == "s_news" else BLACK)
        if style == "s_news":
            d.rectangle((x1, H - max(4, H // 12), W, H), fill=(18, 56, 150, 255))
        else:
            for y in (0, H - max(6, H // 9)):
                e = max(6, H // 9)
                for x in range(x1, W, e * 2):
                    d.polygon([(x, y + e), (x + e, y + e), (min(W, x + 2 * e), y), (min(W, x + e), y)], fill=BLACK)
        im.alpha_composite(a, (int(p * .4), (H - a.height) // 2))
        im.alpha_composite(t, (x1 + int(p * .4), (H - t.height) // 2 - (H // 30 if style == "s_news" else 0)))
        return im
    if style == "s_price":
        t, p = _plain(text, NOTO, px, int(maxw * .82), (200, 12, 20, 255))
        W, H = t.width + int(p * 1.7), t.height + int(p * .8)
        c = H * .42

        def tag(d, k):
            d.polygon([(int(x * k), int(y * k)) for x, y in ((c, 0), (W - 2, 0), (W - 2, H - 2), (c, H - 2), (0, H / 2))], fill=255)
            r = H * .09
            d.ellipse([int(v * k) for v in (c - r, H / 2 - r, c + r, H / 2 + r)], fill=0)
        im = _board((W, H), _shape((W, H), tag), (255, 224, 30, 255), (200, 12, 20, 255), max(4, p // 14))
        im.alpha_composite(t, (int(c + p * .35), (H - t.height) // 2))
        return im.rotate(4, resample=Image.BICUBIC, expand=True)
    if style in ("s_bubble", "s_think"):
        t, p = _plain(text, NOTO, int(px * .92), int(maxw * .84), BLACK)
        W, H0 = t.width + int(p * 1.3), t.height + int(p * 1.0)
        H = H0 + int(p * .55)

        def bub(d, k):
            if style == "s_bubble":
                d.rounded_rectangle((0, 0, W * k - 1, H0 * k), radius=int(H0 * .42 * k), fill=255)
                d.polygon([(int(x * k), int(y * k)) for x, y in ((W * .2, H0 * .9), (W * .2 + p * .75, H0 * .9), (W * .2 - p * .1, H - 2))], fill=255)
            else:
                e, n = p * .34, max(4, int(W / (p * .75)))
                d.rounded_rectangle([int(v * k) for v in (e, e, W - e, H0 - e)], radius=int(e * k), fill=255)
                for i in range(n + 1):
                    x = e + (W - 2 * e) * i / n
                    for y in (e, H0 - e):
                        d.ellipse([int(v * k) for v in (x - e, y - e, x + e, y + e)], fill=255)
                for y in (H0 * .38, H0 * .62):
                    for x in (e * .9, W - e * .9):
                        d.ellipse([int(v * k) for v in (x - e * .9, y - e, x + e * .9, y + e)], fill=255)
                for x, y, r in ((W * .2, H0 + p * .12, p * .2), (W * .2 - p * .36, H0 + p * .38, p * .14)):
                    d.ellipse([int(v * k) for v in (x - r, y - r, x + r, y + r)], fill=255)
        im = _board((W, H), _shape((W, H), bub), WHITE, BLACK, max(4, p // 18))
        im.alpha_composite(t, ((W - t.width) // 2, (H0 - t.height) // 2))
        return im
    if style == "s_burst":
        t = _text(text, NOTO, int(px * .95), int(maxw * .66), [(BLACK, .1)], WHITE, shadow=False)
        W, H = int(t.width * 1.42), int(t.height * 1.9)

        def star(d, k):
            pts, n = [], 36
            for i in range(n):
                r = 1 if i % 2 == 0 else .8 + rnd.random() * .05
                a = i * 2 * math.pi / n
                pts.append((int((W / 2 + (W / 2 - 3) * r * math.cos(a)) * k), int((H / 2 + (H / 2 - 3) * r * math.sin(a)) * k)))
            d.polygon(pts, fill=255)
        m = _shape((W, H), star)
        im = _board((W, H), m, (230, 24, 34, 255), (255, 226, 0, 255), max(5, H // 26))
        im.alpha_composite(t, ((W - t.width) // 2, (H - t.height) // 2))
        return im
    if style == "s_note":
        t, p = _plain(text, MANTOU, int(px * .95), int(maxw * .82), (40, 36, 20, 255))
        W, H = t.width + int(p * 1.2), t.height + int(p * 1.3)
        im = _board((W, H), _shape((W, H), lambda d, k: d.rectangle((0, 0, (W - 6) * k, (H - 8) * k), fill=255)), (255, 236, 120, 255))
        im.alpha_composite(t, ((W - t.width) // 2, (H - t.height) // 2 + int(p * .08)))
        ImageDraw.Draw(im, "RGBA").rectangle((W * .38, 0, W * .62, p * .34), fill=(255, 255, 255, 150))
        return im.rotate(-3, resample=Image.BICUBIC, expand=True)
    if style == "s_ticket":
        t = _text(text, NOTO, int(px * .95), int(maxw * .62), [(WHITE, .09)], (210, 16, 26, 255), shadow=False)
        p = int(px * .95)
        W, H = t.width + int(p * 2.3), t.height + int(p * .9)
        side = int(p * 1.15)

        def tk(d, k):
            d.rounded_rectangle((0, 0, W * k - 1, H * k - 1), radius=int(p * .14 * k), fill=255)
            r = p * .13
            for y in (0, H):
                d.ellipse([int(v * k) for v in (side - r, y - r, side + r, y + r)], fill=0)
        im = _board((W, H), _shape((W, H), tk), (255, 246, 222, 255), (210, 16, 26, 255), max(4, p // 16))
        d = ImageDraw.Draw(im)
        q, e = max(4, p // 16), max(3, p // 40)
        d.rectangle((q, q, side - e * 2, H - q), fill=(210, 16, 26, 255))
        for y in range(int(H * .1), int(H * .9), max(8, H // 12)):
            d.line((side, y, side, y + max(4, H // 24)), fill=(210, 16, 26, 255), width=e)
        s, _ = _plain("賞", NOTO, int(p * .62), side, (255, 246, 222, 255))
        im.alpha_composite(s, ((side - e * 2 + q - s.width) // 2, (H - s.height) // 2))
        im.alpha_composite(t, (side + (W - side - t.width) // 2, (H - t.height) // 2))
        return im
    if style == "s_stamp":
        red = (214, 20, 30, 255)
        t, p = _plain(text, NOTO, px, int(maxw * .84), red)
        W, H = t.width + int(p * 1.0), t.height + int(p * .85)
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        _paste(im, (255, 255, 255, 225), _shape((W, H), lambda d, k: d.rounded_rectangle((3, 3, W * k - 4, H * k - 4), radius=int(p * .18 * k), fill=255)))
        d, lw = ImageDraw.Draw(im), max(5, p // 11)
        d.rounded_rectangle((2, 2, W - 3, H - 3), radius=int(p * .18), outline=red, width=lw)
        d.rounded_rectangle((lw * 1.8, lw * 1.8, W - lw * 1.8, H - lw * 1.8), radius=int(p * .1), outline=red, width=max(2, lw // 3))
        im.alpha_composite(t, ((W - t.width) // 2, (H - t.height) // 2))
        nw, nh = max(2, W // 6), max(2, H // 6)
        n = Image.frombytes("L", (nw, nh), rnd.randbytes(nw * nh)).resize((W, H), Image.BICUBIC).point(lambda v: 255 if v < 222 else 150)
        im.putalpha(ImageChops.multiply(im.getchannel("A"), n))
        return im.rotate(7, resample=Image.BICUBIC, expand=True)
    if style == "s_manga":
        t = _text(text, NOTO, int(px * 1.1), int(maxw * .72), [(WHITE, .17)], BLACK, shadow=False)
        W, H = int(t.width * 1.36), int(t.height * 1.75)

        def rays(d, k):
            for i in range(90):
                a, w = i * 2 * math.pi / 90 + rnd.random() * .05, .008 + rnd.random() * .022
                r0 = .6 + rnd.random() * .16
                pt = [(W / 2 + W * .75 * math.cos(a - w), H / 2 + H * .75 * math.sin(a - w)), (W / 2 + W * .75 * math.cos(a + w), H / 2 + H * .75 * math.sin(a + w)), (W / 2 + W / 2 * r0 * math.cos(a), H / 2 + H / 2 * r0 * math.sin(a))]
                d.polygon([(int(x * k), int(y * k)) for x, y in pt], fill=255)
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        _paste(im, (255, 255, 255, 235), _shape((W, H), lambda d, k: d.rectangle((0, 0, W * k, H * k), fill=255)))
        _paste(im, BLACK, _shape((W, H), rays))
        im.alpha_composite(t, ((W - t.width) // 2, (H - t.height) // 2))
        ImageDraw.Draw(im).rectangle((0, 0, W - 1, H - 1), outline=BLACK, width=max(3, px // 16))
        return im
    raise ValueError(f"沒有這個字卡樣式：{style}")
