"""成品的畫面方向，和橫直混拍的素材怎麼放進去。所有要判斷直式還是橫式的地方都問這裡，不可以自己看第一段素材。
選長片一定是 16:9；短影音和沒選的看素材：直的比較長就是直式。"""
import json
import os


def _tall(c):
    return (c.get("h") or 0) > (c.get("w") or 0)


def tall(clips, job=None, work=None):
    if job is None and work:
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(work)), "job.json"), encoding="utf-8") as f:
                job = json.load(f)
        except (OSError, ValueError):
            job = None
    if (job or {}).get("type") == "long":
        return False
    a = sum(c.get("duration") or 1 for c in clips if _tall(c))
    return a * 2 > sum(c.get("duration") or 1 for c in clips)


def kind(job, clips):
    return job.get("type") or ("short" if tall(clips, job) else "long")


def size(t, short):
    """短邊幾像素 → 畫面的 (寬, 高)"""
    long_ = round(short * 16 / 9 / 2) * 2
    return (short, long_) if t else (long_, short)


def odd(c, t):
    """這段素材的比例跟畫面不一樣，不能直接縮放（會變形）"""
    w, h = c.get("w") or 0, c.get("h") or 0
    return bool(w and h) and abs((w / h) / (9 / 16 if t else 16 / 9) - 1) > .03


HLG = "setparams=color_primaries=bt2020:color_trc=bt2020-10:colorspace=bt2020nc,colorspace=all=bt709:format=yuv420p"      # iPhone 的 HDR 當一般影片用會灰灰的


def hdr(c):
    return "," + HLG if c.get("hdr") else ""


def turn(c):
    """檔案裡記的旋轉 → 濾鏡（顯示卡解出來的畫面不會自己轉）"""
    return {90: "transpose=cclock", 180: "hflip,vflip", 270: "transpose=clock"}.get(c.get("rot") or 0, "")


def fit(c, t, W, H):
    return _fit(c, t, W, H) + hdr(c)


def _fit(c, t, W, H):
    """→ 濾鏡：直的素材放進橫式畫面，整個人都看得到，左右用同一個畫面模糊補滿；其他的裁成滿版"""
    if not odd(c, t):
        return f"scale={W}:{H}"
    r = (c["w"] / c["h"]) / (W / H)
    if t or r > 1 / 1.4:
        return f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1"
    w, h = max(16, W // 16 * 2), max(16, H // 16 * 2)
    return (f"split[fa][fb];[fa]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=8:2,eq=brightness=-0.1:saturation=.85,scale={W}:{H},setsar=1[fbg];"
            f"[fb]scale=-2:{H},setsar=1[ffg];[fbg][ffg]overlay=(W-w)/2:0")


def main(clips, spans):
    """用得最多的那種素材（決定要切多大、一秒幾格），不是第一段"""
    n = {}
    for c, s, e in spans:
        k = (min(clips[c].get("w") or 0, clips[c].get("h") or 0), round(clips[c].get("fps") or 30))
        a = n.setdefault(k, [0.0, c])
        a[0] += e - s
    return clips[max(n.values(), key=lambda x: x[0])[1]] if n else clips[0]
