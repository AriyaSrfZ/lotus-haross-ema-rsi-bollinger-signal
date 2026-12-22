#!/usr/bin/env python3
"""lotus-haross-ema-rsi-bollinger-signal MCP server.

Transports:
  python3 server.py           stdio JSON-RPC (MCPize startCommand type: stdio)
  python3 server.py --http    Streamable-HTTP style JSON-RPC on $PORT (default 3000),
                              POST /mcp, GET /health
Read-only analytics: places NO orders, holds NO keys, NO financial advice.
Edge not proven (see README). Candles: [{"o":..,"h":..,"l":..,"c":..}, ...]
hourly, oldest first, >=61.
"""
import json, os, sys
from math_signal import indicators, entry_signal, position_size_usdt

CANDLE = {"type": "object",
          "properties": {k: {"type": "number"} for k in "ohlc"},
          "required": ["o", "h", "l", "c"]}
CANDLES = {"type": "array", "items": CANDLE, "minItems": 61,
           "description": "Hourly OHLC candles, oldest first, >=61"}

TOOLS = [
 {"name": "trade_signal",
  "description": "Risk-capped mean-reversion entry signal on closed candles (EMA50 trend + Bollinger z20/RSI14 stretch + ATR gate). Read-only, no order.",
  "inputSchema": {"type": "object",
                  "properties": {"candles": CANDLES,
                                 "z_thr": {"type": "number", "default": -1.5},
                                 "rsi_thr": {"type": "number", "default": 35.0}},
                  "required": ["candles"]}},
 {"name": "indicators",
  "description": "EMA50/RSI14/z20/ATR14 latest values for candles.",
  "inputSchema": {"type": "object", "properties": {"candles": CANDLES},
                  "required": ["candles"]}},
 {"name": "position_size",
  "description": "Decimal position sizing: risk%/trade, capital cap, optional quarter-Kelly cap.",
  "inputSchema": {"type": "object",
                  "properties": {"capital": {"type": "number"},
                                 "entry": {"type": "number"},
                                 "sl_pct": {"type": "number", "default": 0.02},
                                 "risk_pct": {"type": "number", "default": 0.007},
                                 "cap_pct": {"type": "number", "default": 0.35}},
                  "required": ["capital", "entry"]}},
 {"name": "backtest",
  "description": "Backtest signal on candles: fees+slippage, TP/SL/time-stop, SL-first intrabar, next-candle entry.",
  "inputSchema": {"type": "object",
                  "properties": {"candles": CANDLES,
                                 "fee_pct": {"type": "number", "default": 0.003},
                                 "tp_pct": {"type": "number", "default": 0.025},
                                 "sl_pct": {"type": "number", "default": 0.02}},
                  "required": ["candles"]}},
]

def _candles(a):
    cs = a["candles"]
    if not isinstance(cs, list) or len(cs) < 61:
        raise ValueError("need >=61 candles")
    out = []
    for c in cs:
        row = {}
        for k in "ohlc":
            v = float(c[k])
            if v <= 0:
                raise ValueError("prices must be >0")
            row[k] = v
        out.append(row)
    return out

def call(name, a):
    a = a or {}
    if name == "position_size":
        return position_size_usdt(a["capital"], a["entry"], a.get("sl_pct", 0.02),
                                  a.get("risk_pct", 0.007), a.get("cap_pct", 0.35))
    cs = _candles(a); ind = indicators(cs); i = len(cs) - 1
    if name == "indicators":
        return {k: round(v[i], 6) for k, v in ind.items()} | {"close": cs[i]["c"]}
    if name == "trade_signal":
        ok, why = entry_signal(cs, ind, i, a.get("z_thr", -1.5), a.get("rsi_thr", 35.0))
        return {"signal": ok, "reason": why, "close": cs[i]["c"],
                "disclaimer": "analytics only, not financial advice, no order placed"}
    if name == "backtest":
        fee, tp, sl = a.get("fee_pct", 0.003), a.get("tp_pct", 0.025), a.get("sl_pct", 0.02)
        trades, pos = [], None
        for j in range(60, len(cs) - 1):
            if pos is None:
                ok, _ = entry_signal(cs, ind, j)
                if ok:
                    pos = {"entry_i": j + 1, "entry": cs[j + 1]["o"]}
            else:
                c, held = cs[j], j - pos["entry_i"]
                exit_px = None
                if c["l"] <= pos["entry"] * (1 - sl):
                    exit_px = pos["entry"] * (1 - sl)          # SL first
                elif c["h"] >= pos["entry"] * (1 + tp):
                    exit_px = pos["entry"] * (1 + tp)
                elif held >= 72:
                    exit_px = c["c"]
                if exit_px:
                    trades.append(round(exit_px / pos["entry"] - 1 - 2 * fee, 6)); pos = None
        wins = [t for t in trades if t > 0]
        losses = [t for t in trades if t < 0]
        return {"trades": len(trades),
                "win_rate": round(len(wins) / len(trades), 4) if trades else None,
                "net_return_sum": round(sum(trades), 6),
                "profit_factor": round(sum(wins) / abs(sum(losses)), 3) if losses else None,
                "note": "<100 trades = inconclusive, not proven edge"}
    raise ValueError(f"unknown tool {name}")

def handle(req):
    """Return JSON-RPC response dict, or None for notifications."""
    if not isinstance(req, dict):
        return {"jsonrpc": "2.0", "id": None,
                "error": {"code": -32600, "message": "invalid request"}}
    method, mid = req.get("method", ""), req.get("id")
    if method.startswith("notifications/") or mid is None:
        return None                                    # notifications: no reply
    params = req.get("params") or {}
    try:
        if method == "initialize":
            res = {"protocolVersion": params.get("protocolVersion", "2024-11-05"),
                   "capabilities": {"tools": {"listChanged": False}},
                   "serverInfo": {"name": "lotus-haross-ema-rsi-bollinger-signal",
                                  "version": "0.2.0"}}
        elif method == "tools/list":
            res = {"tools": TOOLS}
        elif method == "tools/call":
            try:
                out = call(params["name"], params.get("arguments"))
                res = {"content": [{"type": "text", "text": json.dumps(out)}],
                       "isError": False}
            except Exception as e:                     # tool error, not protocol error
                res = {"content": [{"type": "text", "text": str(e)}], "isError": True}
        elif method == "ping":
            res = {}
        elif method in ("resources/list", "prompts/list"):
            res = {method.split("/")[0]: []}
        else:
            return {"jsonrpc": "2.0", "id": mid,
                    "error": {"code": -32601, "message": f"unknown method {method}"}}
        return {"jsonrpc": "2.0", "id": mid, "result": res}
    except Exception as e:
        return {"jsonrpc": "2.0", "id": mid,
                "error": {"code": -32603, "message": str(e)}}

def main_stdio():
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            req = json.loads(line)
        except Exception:
            print(json.dumps({"jsonrpc": "2.0", "id": None,
                              "error": {"code": -32700, "message": "parse error"}}),
                  flush=True)
            continue
        resp = handle(req)
        if resp is not None:
            print(json.dumps(resp), flush=True)

def main_http():
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass
        def _send(self, code, obj=None):
            body = json.dumps(obj).encode() if obj is not None else b""
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if body:
                self.wfile.write(body)
        def do_GET(self):
            if self.path in ("/health", "/"):
                self._send(200, {"status": "ok",
                                 "server": "lotus-haross-ema-rsi-bollinger-signal",
                                 "tools": [t["name"] for t in TOOLS]})
            else:
                self._send(405, {"error": "POST JSON-RPC to /mcp"})
        def do_POST(self):
            if self.path not in ("/mcp", "/"):
                return self._send(404, {"error": "not found"})
            try:
                req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            except Exception:
                return self._send(400, {"jsonrpc": "2.0", "id": None,
                                        "error": {"code": -32700, "message": "parse error"}})
            resp = handle(req)
            self._send(202) if resp is None else self._send(200, resp)
    port = int(os.environ.get("PORT", "3000"))
    print(f"listening on 0.0.0.0:{port} POST /mcp", file=sys.stderr, flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()

if __name__ == "__main__":
    main_http() if "--http" in sys.argv[1:] else main_stdio()
