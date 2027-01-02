# -*- coding: utf-8 -*-
"""讓軟體裡的 Claude 自己動手：給它工具，它自己試、自己看結果、不滿意再改，做到好才停（跟 Claude 桌面版的做法一樣）。
run 在背景開 claude -p，另外用 MCP 接上這裡提供的工具（tools：{名稱: (說明, 參數, 函式)}）。工具在剪輯器裡執行，
claude 開的 agent.py --serve 只負責轉送。Claude 只能讀寫 cwd 這個資料夾，不能執行指令。"""
import base64
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from multiprocessing.connection import Client, Listener

import claude_call as CC

WAIT = 110
LIMIT = 45 * 60                                                  # 整件事最多做多久


class Lost(RuntimeError):
    """接不回之前那段對話 → 呼叫的人開新的一段"""


LOST = re.compile(r"no conversation found|session.{0,40}(not found|does not exist)|invalid.{0,20}signature|signature.{0,40}(invalid|thinking)|prompt is too long|tool_use.{0,40}tool_result", re.I)


class Unsupported(RuntimeError):
    """Claude Code 太舊，沒有這些選項 → 呼叫的人改用一問一答的老方法"""


def _schema(args):
    kinds = {"字": {"type": "string"}, "數": {"type": "number"}, "數列": {"type": "array", "items": {"type": "number"}}}
    return {"type": "object", "properties": {k: {**kinds[t], "description": d} for k, (t, d) in args.items()}, "required": [k for k, (_, d) in args.items() if not d.startswith("（可不填）")]}


PIC = re.compile(r"[\w\-]+\.(?:jpg|jpeg|png|webp)", re.I)


def pics(text, cwd, most=10, size=4_500_000):
    """文字裡提到、資料夾裡真的有的圖 → MCP 和訊息都能用的格式。直接附上去，Claude 就不用一張一張打開（每張省一趟來回，約 4 秒）"""
    out, total, seen = [], 0, set()
    for n in PIC.findall(text):
        f = os.path.join(cwd, n)
        if n in seen or len(out) >= most or not os.path.isfile(f):
            continue
        seen.add(n)
        k = os.path.getsize(f)
        if total + k > size:
            break
        total += k
        with open(f, "rb") as h:
            out.append((n, {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}[n.rsplit(".", 1)[1].lower()], base64.b64encode(h.read()).decode()))
    return out


def message(text, P):
    """一則使用者訊息：文字加圖（stream-json 格式的一行）"""
    c = [{"type": "text", "text": text}]
    for n, m, d in P:
        c += [{"type": "text", "text": f"{n}："}, {"type": "image", "source": {"type": "base64", "media_type": m, "data": d}}]
    return (json.dumps({"type": "user", "message": {"role": "user", "content": c}}, ensure_ascii=False) + "\n").encode("utf-8")


HINT = """

# 省時間
- 上面提到的圖已經附在這則訊息裡；工具回傳的圖也會直接附上。看得到就不要再用 Read 打開一次。
- 互相不影響的工具，在同一則回覆裡一次全部呼叫（例如同時聽三段、同時看兩支原片），不要一個一個來。
- 先想好整套做法，一次改完再看結果。看到沒問題就結束，不要為了保險重複檢查同一件事。"""


def run(prompt, what, tools, cwd, system, prog=lambda m: None, alive=lambda: True, effort=None, talk=None):
    """→ (最後說的話, 用量)。talk：(對話代號, 是不是接著說)，紀錄會留著，下一次可以接；另外可以上網查"""
    x = CC.exe()
    if not x:
        raise RuntimeError("還沒安裝 Claude Code，請到剪輯器右邊的「Claude」按「安裝」")
    c, key, busy = CC.conf(), secrets.token_hex(16), {"t": False, "err": ""}
    srv = Listener(("127.0.0.1", 0), authkey=key.encode())
    tools = {**tools, "wait": ("等還沒做完的工具，拿它的結果", {}, None)}
    job = {}
    spec = [{"name": k, "description": d, "inputSchema": _schema(a)} for k, (d, a, _) in tools.items()]

    def work(name, args):
        """Claude Code 等超過兩分鐘會把工具丟到背景、自己先往下做，所以超過 110 秒先回報，叫它用 wait 接著等"""
        if name != "wait":
            if job.get("th") and job["th"].is_alive():
                return (True, f"{job['name']} 還在做，先用 wait 等它")

            def go(box):
                try:
                    box["out"] = (False, str(tools[name][2](**args)))
                except Exception as e:  # noqa: BLE001
                    print(f"工具 {name} 失敗：", repr(e), flush=True)
                    box["out"] = (True, f"沒有成功：{e}")
            job.clear()
            job.update(name=name, box={})
            job["th"] = threading.Thread(target=go, args=(job["box"],), daemon=True)
            job["th"].start()
        if not job.get("th"):
            return (False, "沒有在做的東西")
        job["th"].join(WAIT)
        if job["th"].is_alive():
            return (False, f"{job['name']} 還在做，很正常。請馬上呼叫 wait 等結果，先不要做別的，也不要結束。")
        return job["box"].get("out") or (True, "沒有結果")

    def serve(con):
        try:
            con.send(spec)
            while True:
                name, args = con.recv()
                busy["t"] = True
                try:
                    if not alive():
                        out = (True, "使用者按了取消，請直接結束")
                    else:
                        out = work(name, args)
                except Exception as e:  # noqa: BLE001            工具失敗也要讓 Claude 知道，它會自己換方法
                    print(f"工具 {name} 失敗：", repr(e), flush=True)
                    out = (True, f"沒有成功：{e}")
                busy["t"] = False
                con.send((out[0], out[1], [] if out[0] else pics(out[1], cwd, 6)))
        except (EOFError, OSError):
            pass

    def accept():
        while True:
            try:
                con = srv.accept()
            except Exception:  # noqa: BLE001                     關掉了，或有不認識的程式連進來
                if busy.get("end"):
                    return
                continue
            threading.Thread(target=serve, args=(con,), daemon=True).start()
    threading.Thread(target=accept, daemon=True).start()
    cfg = {"mcpServers": {"va": {"command": sys.executable, "args": [os.path.abspath(__file__), "--serve"], "env": {"VA_PORT": str(srv.address[1]), "VA_KEY": key, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}}}}
    os.makedirs(cwd, exist_ok=True)
    fc = os.path.join(cwd, f"_mcp_{key[:6]}.json")
    with open(fc, "w", encoding="utf-8") as f:
        json.dump(cfg, f)
    cmd = [x, "-p", "--restricted", "--setting-sources", "", "--tools", "Read,Write,Edit" + (",WebSearch" if talk else ""), "--strict-mcp-config", "--mcp-config", fc, "--permission-mode", "dontAsk",
           "--allowedTools", "Read(./**),Edit(./**),Write(./**),mcp__va" + (",WebSearch" if talk else ""), *((("--resume" if talk[1] else "--session-id"), talk[0]) if talk else ("--no-session-persistence",)), "--model", CC.MODEL, "--effort", effort or c["effort"],
           "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--system-prompt", system]
    t0, last, res, err, ctx, sid = time.time(), "", {}, [], 0, talk[0] if talk else None
    env = {**CC.env(), "MCP_TIMEOUT": "60000", "MCP_TOOL_TIMEOUT": str(LIMIT * 1000), "MAX_MCP_OUTPUT_TOKENS": "40000", "CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS": str(LIMIT * 1000)}
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd, env=env, creationflags=CC.NOWIN)
    CC.RUN[threading.get_ident()] = p
    threading.Thread(target=lambda: err.append(p.stderr.read()), daemon=True).start()

    def watch():
        while p.poll() is None:
            if not alive() or time.time() - t0 > LIMIT:
                busy["err"] = "" if not alive() else "Claude 做太久了，先停下來"
                CC.kill(p)
                return
            time.sleep(1)
    threading.Thread(target=watch, daemon=True).start()
    try:
        P0 = pics(prompt, cwd)
        p.stdin.write(message(prompt + HINT, P0))
        p.stdin.close()
        n = 0
        for ln in p.stdout:
            try:
                d = json.loads(ln.decode("utf-8", "replace"))
            except ValueError:
                continue
            if d.get("type") == "system" and d.get("subtype") == "init" and any(s.get("name") == "va" and s.get("status") == "failed" for s in d.get("mcp_servers") or []):
                CC.kill(p)
                raise Unsupported("工具接不上")
            sid = d.get("session_id") or sid
            if d.get("type") == "result":
                res = d
            if d.get("type") == "assistant":                     # 這段對話現在讀到多長
                q = (d.get("message") or {}).get("usage") or {}
                ctx = sum(q.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")) or ctx
            for b in (d.get("message") or {}).get("content") or [] if d.get("type") == "assistant" else []:
                if b.get("type") == "text" and b["text"].strip():
                    last = b["text"].strip()
                    prog("Claude：" + re.sub(r"\s+", " ", last)[:60])
                elif b.get("type") == "tool_use":
                    n += 1
                    f = os.path.basename(str((b.get("input") or {}).get("file_path") or ""))
                    if b["name"] in ("Read", "Write", "Edit"):
                        prog(f"Claude 正在{'看' if b['name'] == 'Read' else '做'} {f}…（第 {n} 步）")
        p.wait()
    finally:
        CC.RUN.pop(threading.get_ident(), None)
        busy["end"] = True
        srv.close()
        CC.kill(p) if p.poll() is None else None
        try:
            os.remove(fc)
        except OSError:
            pass
    e = (err[0] if err else b"").decode("utf-8", "replace")
    if "unknown option" in e.lower():
        raise Unsupported("Claude Code 版本太舊")
    if busy["err"]:
        raise RuntimeError(busy["err"])
    if alive() and (not res or res.get("is_error")):
        why = str(res.get("result") or "；".join(map(str, res.get("errors") or [])) or e or "Claude 中途停掉了")
        if talk and talk[1] and not n and LOST.search(why + e):
            raise Lost(why[:200])
        raise RuntimeError(CC._friendly(why))
    u = res.get("usage") or {}
    use = {"in": sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")), "out": u.get("output_tokens") or 0,
           "sec": round(time.time() - t0), "model": "opus", "real": sorted(res.get("modelUsage") or {}), "what": what, "steps": n, **({"ctx": ctx, "sid": sid} if talk else {}), "time": time.strftime("%Y-%m-%d %H:%M"), "account": c["account"]}
    CC.log(use)
    return str(res.get("result") or last), use


def relay():
    """claude 開的 MCP 伺服器：一行一個 JSON，把工具轉給剪輯器"""
    out = sys.stdout.buffer
    con = Client(("127.0.0.1", int(os.environ["VA_PORT"])), authkey=os.environ["VA_KEY"].encode())
    spec = con.recv()

    def say(i, r=None, e=None):
        out.write((json.dumps({"jsonrpc": "2.0", "id": i, **({"error": e} if e else {"result": r})}, ensure_ascii=False) + "\n").encode("utf-8"))
        out.flush()
    for ln in sys.stdin.buffer:
        try:
            q = json.loads(ln.decode("utf-8"))
        except ValueError:
            continue
        m, i, a = q.get("method"), q.get("id"), q.get("params") or {}
        if i is None:
            continue
        if m == "initialize":
            say(i, {"protocolVersion": a.get("protocolVersion") or "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "va", "version": "1"}})
        elif m == "tools/list":
            say(i, {"tools": spec})
        elif m == "ping":
            say(i, {})
        elif m == "tools/call":
            if a.get("name") not in {t["name"] for t in spec}:
                say(i, {"content": [{"type": "text", "text": "沒有這個工具"}], "isError": True})
                continue
            con.send((a["name"], a.get("arguments") or {}))
            bad, t, P = con.recv()
            say(i, {"content": [{"type": "text", "text": t + ("\n（圖附在下面，不用再 Read）" if P else "")}] + [x for n, k, d in P for x in ({"type": "text", "text": n + "："}, {"type": "image", "data": d, "mimeType": k})], "isError": bad})
        else:
            say(i, e={"code": -32601, "message": "not supported"})


if __name__ == "__main__" and "--serve" in sys.argv:
    relay()
