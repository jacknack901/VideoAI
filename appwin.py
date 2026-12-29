"""獨立視窗：用電腦本來就有的 Edge 或 Chrome 開成沒有網址列、沒有分頁的視窗。
用自己的一份設定（LOCALAPPDATA\\VideoAI\\window），不會跑出使用者的擴充功能、翻譯、書籤。
開不起來就用一般瀏覽器。VIDEOAI_TAB=1 強制用一般瀏覽器的分頁。"""
import os
import subprocess
import webbrowser

import eyes


def profile():
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "VideoAI", "window")


def args(exe, url, first=False):
    a = [exe, f"--app={url}", f"--user-data-dir={profile()}", "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--disable-sync",
         "--disable-features=Translate,TranslateUI,msEdgeTranslate,msImplicitSignin,msEdgeShoppingAssistant,msUndersideButton,msEdgeSidebarV2,OverscrollHistoryNavigation",
         "--autoplay-policy=no-user-gesture-required", "--disable-pinch", "--hide-crash-restore-bubble"]
    return a + (["--start-maximized"] if first else [])


def open_(url):
    """→ 真的開成獨立視窗就回 True"""
    exe = None if os.environ.get("VIDEOAI_TAB") else eyes.browser()
    if exe:
        try:
            first = not os.path.isdir(profile())
            os.makedirs(profile(), exist_ok=True)
            subprocess.Popen(args(exe, url, first), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
            return True
        except OSError:
            pass
    webbrowser.open(url)
    return False


def link(url, base):
    """畫面裡的連結：外面的網站用使用者平常的瀏覽器開，自己的頁面開成新的獨立視窗"""
    u = str(url or "")
    if u.startswith("/") and not u.startswith("//"):
        open_(base.rstrip("/") + u)
    elif u.startswith(("http://localhost:", "http://127.0.0.1:")):
        open_(u)
    elif u.startswith(("https://", "http://")):
        webbrowser.open(u)
    else:
        return {"error": "這個網址不能打開"}
    return {"ok": True}
