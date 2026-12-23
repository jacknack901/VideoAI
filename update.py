"""檢查新版和更新。工作台會呼叫 check；按下更新時另外開一個視窗執行 python update.py --run。
版本寫在 version.json（build_dist.py 產生）：v 是時間，愈新愈大。更新只換程式，專案、品牌、設定、素材庫都不動。
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

BASE = os.path.dirname(os.path.abspath(__file__))
VER = os.path.join(BASE, "version.json")
REPO = "jacknack901/VideoAI"
_C = {"t": 0.0, "v": None}


def local():
    try:
        with open(VER, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"v": "", "repo": REPO, "log": []}


def repo():
    return local().get("repo") or REPO


def _get(u, cap, timeout):
    r = urllib.request.Request(u, headers={"User-Agent": "VideoAI-updater", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(r, timeout=timeout) as f:
        b = f.read(cap + 1)
    if len(b) > cap:
        raise ValueError("檔案太大")
    return b


def check(force=False):
    """→ {v 現在的版本, new 新版本或空的, log 更新內容, err}"""
    me = local()
    if force or time.time() - _C["t"] > 1800:
        try:
            _C["v"], _C["err"] = json.loads(_get(f"https://raw.githubusercontent.com/{repo()}/main/version.json?t={int(time.time())}", 200_000, 6)), ""
        except (OSError, ValueError):
            _C["err"] = "連不上 GitHub，請檢查網路"
        _C["t"] = time.time()
    n = _C["v"] or {}
    new = n.get("v", "") if str(n.get("v", "")) > str(me.get("v", "")) else ""
    return {"v": me.get("v", ""), "new": new, "log": [x for x in n.get("log", []) if x.get("v", "") > me.get("v", "")][:6] if new else [], "err": _C.get("err", "")}


def busy():
    """正在粗剪或輸出就先不要更新"""
    import glob
    import onejob
    if any(onejob.busy(w) for w in glob.glob(os.path.join(BASE, "projects", "*", "work"))):
        return True
    for r in ("finish_log.txt", "render_log.txt", "roughcut_log.txt"):
        for p in glob.glob(os.path.join(BASE, "projects", "*", "work", r)):
            if time.time() - os.path.getmtime(p) < 40:
                return True
    return False


def launch():
    subprocess.Popen([sys.executable, os.path.join(BASE, "update.py"), "--run"], cwd=BASE, env=dict(os.environ, PYTHONIOENCODING="utf-8"), creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))


def hub_open():
    with socket.socket() as s:
        s.settimeout(.5)
        return s.connect_ex(("127.0.0.1", 8760)) == 0


def run():
    say = lambda m: print(m, flush=True)  # noqa: E731
    say("VideoAI 更新\n")
    try:
        import setup_all
        setup_all.no_freeze()
    except Exception:  # noqa: BLE001
        pass
    t = time.time()
    while hub_open() and time.time() - t < 30:
        time.sleep(.5)
    tmp, ok = tempfile.mkdtemp(prefix="videoai_up_"), False
    try:
        say("下載新版…")
        z = os.path.join(tmp, "v.zip")
        with open(z, "wb") as f:
            f.write(_get(f"https://github.com/{repo()}/archive/refs/heads/main.zip", 600_000_000, 60))
        with zipfile.ZipFile(z) as q:
            if q.testzip():
                raise ValueError("下載的檔案不完整")
            q.extractall(os.path.join(tmp, "x"))
        src = os.path.join(tmp, "x", os.listdir(os.path.join(tmp, "x"))[0])
        if not all(os.path.exists(os.path.join(src, f)) for f in ("setup_all.py", "hub.py", "version.json")):
            raise ValueError("下載的檔案不完整")
        ok = subprocess.run([sys.executable, os.path.join(src, "setup_all.py"), "--dst", BASE, "--no-start"]).returncode == 0
    except Exception as e:  # noqa: BLE001
        say(f"\n[失敗] {e}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    say(f"\n更新完成：{local().get('v')}" if ok else "\n沒有更新成功。你的專案和設定都沒有動到，請檢查網路後再按一次「更新」。")
    if "--no-start" not in sys.argv and hasattr(os, "startfile"):
        if not ok:
            time.sleep(6)
        os.startfile(os.path.join(BASE, "VideoAI.bat"))  # noqa: S606
        time.sleep(3)
    return ok


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    if "--run" in sys.argv:
        sys.exit(0 if run() else 1)
    print(json.dumps(check(True), ensure_ascii=False))
