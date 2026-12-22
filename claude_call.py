"""從軟體裡直接呼叫 Claude：在背景執行你電腦上的 Claude Code（claude -p），用你自己的帳號登入，算在你的方案額度裡。
平常只傳文字，不給 Claude 任何工具。只有「照你說的改」缺圖時（webimg.py）才開搜尋、開網頁，和讀那張候選總覽圖。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
CONF = os.path.join(BASE, "config", "claude.json")
LOG = os.path.join(BASE, "config", "claude_usage.json")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MODELS = {"haiku": "Haiku（最省）", "sonnet": "Sonnet（建議）", "opus": "Opus 5.6（最聰明，較耗用量）"}
IDS = {"opus": "claude-opus-5-6"}                               # 其他用官方的簡稱，會自動是最新版
EFFORT = {"low": "少（最省）", "medium": "中等", "high": "多（最慢、最耗）"}
HOME = os.path.join(os.path.expanduser("~"), ".videoai_claude")
SYSTEM = "你是資深中文影片剪輯師。只輸出使用者要求的指令，不要解釋，不要使用工具。"


def conf():
    try:
        c = json.load(open(CONF, encoding="utf-8"))
    except (OSError, ValueError):
        c = {}
    return {"model": c.get("model") if c.get("model") in MODELS else "sonnet", "account": 2 if c.get("account") == 2 else 1,
            "effort": c.get("effort") if c.get("effort") in EFFORT else "low"}


def set_conf(patch):
    c = {**conf(), **{k: v for k, v in patch.items() if k in ("model", "account", "effort")}}
    os.makedirs(os.path.dirname(CONF), exist_ok=True)
    json.dump(c, open(CONF, "w", encoding="utf-8"))
    return conf()


def exe():
    home = os.path.expanduser("~")
    for p in (shutil.which("claude"), os.path.join(home, ".local", "bin", "claude.exe"), os.path.join(home, ".local", "bin", "claude"),
              os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Links", "claude.exe"),
              os.path.join(os.environ.get("APPDATA", ""), "npm", "claude.cmd")):
        if p and os.path.isfile(p):
            return p
    return None


def env(account=None):
    """帳號 2 用另一個設定資料夾，兩個帳號的登入互不影響。拿掉 API 金鑰，才不會變成另外計費。"""
    e = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CONFIG_DIR")}
    if (account or conf()["account"]) == 2:
        d = os.path.join(os.path.expanduser("~"), ".claude-videoai-2")
        os.makedirs(d, exist_ok=True)
        e["CLAUDE_CONFIG_DIR"] = d
    return e


_ST = {}


def status(fresh=False):
    c, x = conf(), exe()
    key = (c["account"], x)
    if not fresh and _ST.get("key") == key and time.time() - _ST["t"] < 60:
        return {**_ST["v"], **c}
    v = {"installed": bool(x), "ok": False, "email": "", "plan": ""}
    if x:
        try:
            r = subprocess.run([x, "auth", "status"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, env=env(), creationflags=NOWIN)
            d = json.loads(re.search(r"\{.*\}", r.stdout, re.S).group(0))
            v.update(ok=bool(d.get("loggedIn")), email=d.get("email") or "", plan=d.get("subscriptionType") or "")
        except Exception as e:  # noqa: BLE001
            v["err"] = str(e)[:200]
    _ST.update(key=key, t=time.time(), v=v)
    return {**v, **c}


def window(cmd):
    """開一個看得到的視窗，讓使用者自己完成安裝或登入"""
    if os.name != "nt":
        raise RuntimeError("只有 Windows 會自動開視窗")
    subprocess.Popen(cmd, env=env(), creationflags=subprocess.CREATE_NEW_CONSOLE)
    _ST.clear()


def install():
    window(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
            "Write-Host '安裝 Claude Code（官方程式），請稍候…'; irm https://claude.ai/install.ps1 | iex; Write-Host ''; Read-Host '裝好了，按 Enter 關閉，再回剪輯器按「登入」'"])


def login():
    x = exe()
    if not x:
        raise RuntimeError("還沒安裝 Claude Code")
    window([x, "auth", "login"])


def _friendly(t):
    s = t.lower()
    if "sign" in s or "log in" in s or "login" in s or "authenticat" in s:
        _ST.clear()
        return "還沒登入 Claude，請到「AI」分頁按「登入」"
    if "limit" in s and ("reach" in s or "hit" in s or "usage" in s):
        return "這個帳號的 Claude 用量到上限了：" + t.strip()[:160]
    if "overloaded" in s or "529" in s:
        return "Claude 現在很忙，等一下再按一次"
    if "model" in s and ("not exist" in s or "not found" in s or "may not have access" in s or "invalid" in s):
        return "這個帳號或這個版本的 Claude Code 不能用選的模型，請到「AI」分頁按「更新」，或換一個模型"
    return "Claude 沒有成功：" + (t.strip()[:240] or "沒有回應")


def call(prompt, what="", model=None, tools=(), system=None, cwd=None):
    x = exe()
    if not x:
        raise RuntimeError("還沒安裝 Claude Code，請到「AI」分頁按「安裝」")
    c = conf()
    cwd = cwd or HOME          # 空資料夾：不會讀到任何專案檔案
    os.makedirs(cwd, exist_ok=True)
    cmd = [x, "-p", "--safe-mode", "--tools", ",".join(tools), "--strict-mcp-config", "--no-session-persistence", "--model", IDS.get(model or c["model"], model or c["model"]),
           "--effort", c["effort"],
           "--output-format", "json", "--system-prompt", system or SYSTEM]
    if tools:
        cmd += ["--permission-mode", "dontAsk", "--allowedTools", ",".join("Read(./**)" if t == "Read" else t for t in tools)]        # 只能讀這次的資料夾
    t0 = time.time()
    try:
        r = subprocess.run(cmd, input=prompt.encode("utf-8"), capture_output=True, timeout=900, cwd=cwd, env=env(), creationflags=NOWIN)
    except subprocess.TimeoutExpired:
        raise RuntimeError("Claude 太久沒有回應，請再按一次") from None
    out, err = r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")
    m = re.search(r"\{.*\}", out, re.S)
    try:
        d = json.loads(m.group(0)) if m else {}
    except ValueError:
        d = {}
    if not d or d.get("is_error") or not d.get("result"):
        if "unknown option" in err.lower():
            raise RuntimeError("Claude Code 版本太舊，請到「AI」分頁按「更新」")
        raise RuntimeError(_friendly(str(d.get("result") or err or out)))
    u = d.get("usage") or {}
    use = {"in": sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")), "out": u.get("output_tokens") or 0,
           "sec": round(time.time() - t0), "model": model or c["model"], "what": what, "time": time.strftime("%Y-%m-%d %H:%M"), "account": c["account"]}
    try:
        lg = json.load(open(LOG, encoding="utf-8")) if os.path.exists(LOG) else []
        json.dump((lg + [use])[-300:], open(LOG, "w", encoding="utf-8"), ensure_ascii=False)
    except (OSError, ValueError):
        pass
    return d["result"], use


def month_use():
    try:
        lg = json.load(open(LOG, encoding="utf-8"))
    except (OSError, ValueError):
        return {"n": 0, "tokens": 0}
    m = time.strftime("%Y-%m")
    lg = [x for x in lg if x["time"].startswith(m)]
    return {"n": len(lg), "tokens": sum(x["in"] + x["out"] for x in lg)}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(status(True))
