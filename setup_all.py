"""VideoAI 安裝／更新。install.ps1 會呼叫它，也可以自己執行：
    python setup_all.py --dst 安裝資料夾 [--no-ai] [--no-start] [--dry]
重複執行就是更新：程式換成新版，專案、品牌、設定、素材庫都保留。已經裝好的只換程式和缺的套件（--full 會全部重新檢查）。
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

SRC = os.path.dirname(os.path.abspath(__file__))
WIN = os.name == "nt"
KEEP = ("config", "brands", "素材庫")                     # 使用者的東西：已經有的檔案不覆蓋
SKIP = {".git", ".github", "projects", "uploads", "venv", "tools", "models", "ai_music", "learning", "analysis", "__pycache__", "install_log.txt", "install_report.txt", "remote_check.txt"}
PKGS = ["faster-whisper", "opencc-python-reimplemented", "moviepy", "pillow", "numpy", "pysubs2", "av<16", "jieba", "pypinyin", "rembg", "onnxruntime", "opencv-python-headless<5", "pypdf"]
NET = ["--disable-pip-version-check", "--timeout", "30", "--retries", "3"]
CUDA = ["nvidia-cublas-cu12", "nvidia-cudnn-cu12==9.*"]


def say(m):
    print(m, flush=True)


def copy_files(src, dst):
    n = 0
    for r, ds, fs in os.walk(src):
        rel = os.path.relpath(r, src)
        top = rel.split(os.sep)[0]
        if rel == ".":
            ds[:] = [d for d in ds if d not in SKIP]
        ds[:] = [d for d in ds if d != "__pycache__"]
        for f in fs:
            if rel == "." and f in SKIP:
                continue
            t = os.path.join(dst, "" if rel == "." else rel, f)
            if top in KEEP and os.path.exists(t):
                continue
            os.makedirs(os.path.dirname(t), exist_ok=True)
            shutil.copy2(os.path.join(r, f), t)
            n += 1
    return n


def stamp(dst):
    return os.path.join(dst, "venv", "videoai_pkgs.txt")


def hub_open():
    import socket
    with socket.socket() as s:
        s.settimeout(.5)
        return s.connect_ex(("127.0.0.1", 8760)) == 0


def no_freeze():
    """在黑色視窗裡點一下滑鼠，Windows 會讓程式停住（標題出現「選取」），看起來像當機。執行期間先關掉這個功能，結束再還原"""
    if not WIN:
        return
    try:
        import atexit
        import ctypes
        k = ctypes.windll.kernel32
        k.GetStdHandle.restype = ctypes.c_void_p
        h, m = ctypes.c_void_p(k.GetStdHandle(-10)), ctypes.c_uint32()
        if k.GetConsoleMode(h, ctypes.byref(m)):
            k.SetConsoleMode(h, (m.value & ~0x40) | 0x80)
            atexit.register(lambda: k.SetConsoleMode(h, m.value | 0x80))
    except Exception:  # noqa: BLE001
        pass


def missing(vpy):
    """還缺哪些套件。只看電腦上裝了什麼，不連網路"""
    code = ("import sys\nfrom importlib.metadata import version\nfrom pip._vendor.packaging.requirements import Requirement as R\n"
            "for x in sys.argv[1:]:\n    r=R(x)\n    try:\n        ok=r.specifier.contains(version(r.name),prereleases=True)\n    except Exception:\n        ok=False\n    if not ok: print(x)")
    try:
        r = subprocess.run([vpy, "-c", code, *PKGS], capture_output=True, text=True, timeout=120)
        return PKGS if r.returncode else [x for x in r.stdout.splitlines() if x.strip()]
    except (OSError, subprocess.SubprocessError):
        return PKGS


def run(cmd, what, must=True, **kw):
    say(f"      {what}…")
    code = subprocess.run(cmd, **kw).returncode
    if code and must:
        raise SystemExit(f"\n[失敗] {what}（代碼 {code}）。請確認網路後，再執行一次同樣的安裝指令，會從中斷的地方繼續。")
    return code == 0


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    no_freeze()
    ap = argparse.ArgumentParser()
    ap.add_argument("--dst", default=SRC)
    ap.add_argument("--no-ai", action="store_true", help="不裝本機文字 AI（Ollama，約 11 GB）")
    ap.add_argument("--no-start", action="store_true")
    ap.add_argument("--dry", action="store_true", help="只複製檔案，不下載")
    ap.add_argument("--full", action="store_true", help="更新時也重新檢查模型、動畫工具、本機文字 AI")
    a = ap.parse_args()
    dst = os.path.abspath(a.dst)
    new = not os.path.exists(os.path.join(dst, "hub.py"))
    os.makedirs(dst, exist_ok=True)
    need = 25 if not a.no_ai else 12
    free = shutil.disk_usage(dst).free / 1e9
    if new and free < need and not a.dry:
        raise SystemExit(f"[失敗] 磁碟剩 {free:.0f} GB，需要約 {need} GB。請清出空間，或指定別的安裝位置。")
    say(f"[1/6] {'安裝' if new else '更新'} VideoAI 到 {dst}")
    done = not new and not a.full and all(os.path.exists(os.path.join(dst, *p)) for p in (("venv", "Scripts" if WIN else "bin", "python.exe" if WIN else "python"), ("models", "large-v3-turbo", "model.bin"), ("install_report.txt",)))
    if not new and WIN and not a.dry and not a.no_start and hub_open():
        say("\n請先關掉「VideoAI 工作台」的黑色視窗，關掉後會自動繼續。")
        t = time.time()
        while hub_open() and time.time() - t < 900:
            time.sleep(1)
    if os.path.normcase(SRC) != os.path.normcase(dst):
        say(f"      {copy_files(SRC, dst)} 個檔案")
    for d in ("projects", os.path.join("素材庫", "最常使用"), os.path.join("素材庫", "BGM"), os.path.join("素材庫", "迷因")):
        os.makedirs(os.path.join(dst, d), exist_ok=True)
    if a.dry:
        return
    if not shutil.which("ffmpeg"):
        raise SystemExit("[失敗] 找不到 FFmpeg。請重新開一個視窗，再執行一次安裝指令。")
    vpy = os.path.join(dst, "venv", "Scripts" if WIN else "bin", "python.exe" if WIN else "python")
    if done:                                                # 已經裝好的：只補缺的套件，不重新下載模型，也不會多裝本機文字 AI
        need = missing(vpy)
        if need:
            if run([vpy, "-m", "pip", "install", "--no-input", *NET, *need], f"補裝 {len(need)} 個 Python 套件，下載進度會顯示在下面", must=False):
                need = []
            else:
                say("      套件沒有補完整。程式已經換成新版，可以先用；之後再更新一次就會接著補。")
        if not need:
            with open(stamp(dst), "w", encoding="utf-8") as f:
                f.write("\n".join(PKGS))
        say("\n更新完成！專案、品牌、設定、素材庫都沒有動。")
        if WIN and not a.no_start:
            os.startfile(os.path.join(dst, "VideoAI.bat"))  # noqa: S606
        return
    say("[2/6] 安裝 Python 套件（幾百 MB，畫面停一下是正常的）")
    if not os.path.exists(vpy):
        run([sys.executable, "-m", "venv", os.path.join(dst, "venv")], "建立獨立環境")
    run([vpy, "-m", "pip", "install", "-q", "--upgrade", *NET, "pip"], "更新 pip", must=False)
    run([vpy, "-m", "pip", "install", "--no-input", *NET, *PKGS], "下載套件")
    with open(stamp(dst), "w", encoding="utf-8") as f:
        f.write("\n".join(PKGS))
    gpu = bool(shutil.which("nvidia-smi"))
    say("[3/6] " + ("安裝顯示卡加速" if gpu else "沒有 NVIDIA 顯示卡：會改用處理器，辨識和輸出比較慢"))
    if gpu:
        run([vpy, "-m", "pip", "install", "--no-input", *NET, *CUDA], "下載 CUDA 元件", must=False)
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "HF_HUB_DISABLE_SYMLINKS_WARNING": "1"}
    say("[4/6] 下載語音辨識模型（約 2 GB）並測試")
    run([vpy, "selftest.py"], "下載和測試", must=False, cwd=dst, env=env)
    if not os.path.exists(os.path.join(dst, "models", "large-v3-turbo", "model.bin")):
        raise SystemExit("[失敗] 語音模型沒有下載完整。請再執行一次同樣的安裝指令。")
    say("[5/6] 安裝動畫工具 HyperFrames")
    r = run([vpy, "ai_tools.py", "install", "hyper"], "下載並試做一個動畫", must=False, cwd=dst, env=env)
    chk = subprocess.run([vpy, "-c", "import ai_tools as T;print(T.ready('hyper'), T._read(T.status_file(), {}).get('err', ''))"], cwd=dst, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip()
    ok_h = r and chk.startswith("True")
    if not ok_h:
        say(f"      動畫工具沒有裝好（{chk[6:200]}）。不影響剪片，之後可以在剪輯器的「動畫」分頁再裝。")
    if a.no_ai:
        say("[6/6] 略過本機文字 AI。之後想裝，執行 install_ai.bat。")
    else:
        say("[6/6] 安裝本機文字 AI（約 11 GB，會花比較久）")
        if not run([vpy, "install_ai.py"], "下載 Ollama 和模型", must=False, cwd=dst, env=env):
            say("      沒有裝好，不影響剪片。之後可以執行 install_ai.bat 再試。")
    with open(os.path.join(dst, "install_report.txt"), "a", encoding="utf-8") as f:
        f.write("\n" + json.dumps({"time": time.strftime("%Y-%m-%d %H:%M"), "gpu": gpu, "hyperframes": ok_h, "ollama": bool(shutil.which("ollama"))}, ensure_ascii=False) + "\n")
    if WIN:
        subprocess.run([vpy, "-c", "import hub;print(hub.make_shortcut())"], cwd=dst, env=env, capture_output=True)
    say(f"\n完成！桌面有「VideoAI 工作台」圖示，也可以執行 {os.path.join(dst, 'VideoAI.bat')}")
    if WIN and not a.no_start:
        os.startfile(os.path.join(dst, "VideoAI.bat"))  # noqa: S606


if __name__ == "__main__":
    main()
