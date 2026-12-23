"""短影音的安全範圍：YouTube Shorts、Instagram、Facebook Reels、TikTok 的按鈕和說明文字會蓋住畫面四周。
數字是四個平台官方範本的交集（1080x1920）：上 288、下 672、左 120、右 192。平台改版時改這裡和 editor/fixed.js 的 SAFE。
字幕、字卡、動畫、素材、固定圖示的預設位置都用這裡算。只管直式，橫式不受影響。"""
L, R, T, B = 120 / 1080, 1 - 192 / 1080, 288 / 1920, 1 - 672 / 1920
W = R - L                                                       # 可以用的寬度（畫面寬的比例）
CW = 2 * (R - .5)                                               # 置中的東西最寬多少，才不會碰到右邊按鈕
SUB = .575                                                      # 字幕上緣：其他東西的下緣不要超過


def box(x, y, w, ar, low=SUB):
    """素材的位置（ar 是高除以寬）→ 放進安全範圍；太大就等比縮小"""
    w = min(w, W, (low - T) / (ar * 9 / 16))
    h = w * ar * 9 / 16
    return round(min(max(x, L), R - w), 4), round(min(max(y, T), low - h), 4), round(w, 4)


def edge(pos, mx, my):
    """固定圖示離邊的距離（單位是畫面寬）→ 直式至少要離這麼遠"""
    v, h = pos.split("_")
    return max(mx, L if h == "left" else 1 - R), max(my, (T if v == "top" else 1 - B) * 16 / 9)


def out(x, y, w):
    """這個位置有沒有超出去。全螢幕的不算"""
    return w < .95 and (x < L - .01 or x + w > R + .01 or y < T - .01 or y > B)
