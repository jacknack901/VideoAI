"""一鍵安裝本機 AI（Ollama + Qwen3-8B），給字幕自動校稿用。只需要執行一次。"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import proofread  # noqa: E402

MODEL = proofread.MODEL
VMODEL = "qwen3-vl:8b"  # 看圖 AI（素材辨識）


def ollama_exe():
    p = shutil.which("ollama")
    if p:
        return p
    for c in (os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe"),
              r"C:\Program Files\Ollama\ollama.exe"):
        if os.path.exists(c):
            return c
    return None


def server_up():
    try:
        urllib.request.urlopen(proofread.OLLAMA + "/api/tags", timeout=3)
        return True
    except Exception:  # noqa: BLE001
        return False


def main():
    try:
        import ctypes
        ctypes.windll.kernel32.SetConsoleTitleW("VideoAI 安裝本機 AI（請勿關閉）")
    except Exception:  # noqa: BLE001
        pass
    print("=== 安裝本機 AI（字幕自動校稿用，免費）===\n")
    exe = ollama_exe()
    if not exe:
        print("[1/3] 安裝 Ollama（免費的本機 AI 執行程式）…")
        subprocess.run(["winget", "install", "-e", "--id", "Ollama.Ollama",
                        "--accept-source-agreements", "--accept-package-agreements"])
        for _ in range(30):
            exe = ollama_exe()
            if exe:
                break
            time.sleep(2)
        if not exe:
            print("\n安裝 Ollama 失敗。可以到 https://ollama.com/download 手動下載安裝，裝好再執行一次這個檔案。")
            return 1
    else:
        print("[1/3] Ollama 已經安裝。")

    if not server_up():
        print("      啟動 Ollama…")
        subprocess.Popen([exe, "serve"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(30):
            if server_up():
                break
            time.sleep(1)
    if not server_up():
        print("\nOllama 沒有啟動成功。請重新開機後再執行一次這個檔案。")
        return 1

    print(f"\n[2/3] 下載 AI 模型 {MODEL}（約 5GB，第一次需要一些時間）…")
    r = subprocess.run([exe, "pull", MODEL])
    if r.returncode != 0:
        print("\n模型下載失敗，請確認網路後再執行一次。")
        return 1
    print(f"\n[2/3] 下載看圖 AI {VMODEL}（約 6GB，用來辨識素材）…")
    r = subprocess.run([exe, "pull", VMODEL])
    if r.returncode != 0:
        print("\n看圖 AI 下載失敗：可能是 Ollama 版本太舊。請到 https://ollama.com/download 下載最新版安裝後，再執行一次這個檔案。")
        print("（字幕校稿不受影響，素材會先用檔名判斷。）")

    print("\n[3/3] 測試 AI 校稿…")
    t0 = time.time()
    try:
        ans = proofread.ask('你是字幕校對。只修正錯字，只輸出 JSON {"編號":"修正後整句"}。\n逐字稿：\n1: 第三名晉級的巨人')
        print(f"      測試結果：{json.dumps(ans, ensure_ascii=False)}（{time.time() - t0:.0f} 秒）")
    except Exception as e:  # noqa: BLE001
        print("      測試失敗：", e)
        return 1
    print("\n完成！之後粗剪時會自動校對字幕，剪輯器裡也可以按「🤖 AI 校稿」和「🔍 分析素材」。")
    print("Ollama 會在開機時自動啟動，不用再執行這個檔案。")
    return 0


if __name__ == "__main__":
    code = main()
    sys.exit(code)
