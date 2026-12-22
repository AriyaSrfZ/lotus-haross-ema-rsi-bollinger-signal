#!/usr/bin/env python3
"""lotus-haross-ema-rsi-bollinger-signal MCP server (stdio JSON-RPC, zero dependencies).

Read-only analytics: signal, indicators, Decimal position sizing, backtest.
Places NO orders, holds NO keys, gives NO financial advice. Edge not proven:
backtest 2026-12-22 showed capital protection vs naive dip, not alpha.
Tools: trade_signal, indicators, position_size, backtest.
Candles: [{"o":..,"h":..,"l":..,"c":..}, ...] hourly, oldest first, >=61.
"""
import json, sys
from math_signal import indicators, entry_signal, position_size_usdt

TOOLS = [
 {"name":"trade_signal","description":"Risk-capped mean-reversion entry signal on closed candles (EMA50 trend + z20/RSI stretch + ATR gate). Read-only, no order.",
  "inputSchema":{"type":"object","properties":{"candles":{"type":"array"},"z_thr":{"type":"number"},"rsi_thr":{"type":"number"}},"required":["candles"]}},
 {"name":"indicators","description":"EMA50/RSI14/z20/ATR14 latest values for candles.",
  "inputSchema":{"type":"object","properties":{"candles":{"type":"array"}},"required":["candles"]}},
 {"name":"position_size","description":"Decimal position sizing: risk%/trade, capital cap, optional quarter-Kelly cap.",
  "inputSchema":{"type":"object","properties":{"capital":{"type":"number"},"entry":{"type":"number"},"sl_pct":{"type":"number"},"risk_pct":{"type":"number"},"cap_pct":{"type":"number"}},"required":["capital","entry"]}},
 {"name":"backtest","description":"Backtest signal on candles: fees+slippage, TP/SL/time-stop, SL-first intrabar, next-candle entry.",
  "inputSchema":{"type":"object","properties":{"candles":{"type":"array"},"fee_pct":{"type":"number"},"tp_pct":{"type":"number"},"sl_pct":{"type":"number"}},"required":["candles"]}},
]

def _candles(a):
    cs = a["candles"]
    if not isinstance(cs, list) or len(cs) < 61: raise ValueError("need >=61 candles")
    for c in cs:
        for k in "ohlc":
            v = float(c[k])
            if v <= 0: raise ValueError("prices must be >0")
    return [{"o":float(c["o"]),"h":float(c["h"]),"l":float(c["l"]),"c":float(c["c"])} for c in cs]

def call(name, a):
    if name == "position_size":
        return position_size_usdt(a["capital"], a["entry"], a.get("sl_pct",0.02),
                                  a.get("risk_pct",0.007), a.get("cap_pct",0.35))
    cs = _candles(a); ind = indicators(cs); i = len(cs)-1
    if name == "indicators":
        return {k: round(v[i],6) for k,v in ind.items()} | {"close": cs[i]["c"]}
    if name == "trade_signal":
        ok, why = entry_signal(cs, ind, i, a.get("z_thr",-1.5), a.get("rsi_thr",35.0))
        return {"signal": ok, "reason": why, "close": cs[i]["c"],
                "disclaimer": "analytics only, not financial advice, no order placed"}
    if name == "backtest":
        fee, tp, sl = a.get("fee_pct",0.003), a.get("tp_pct",0.025), a.get("sl_pct",0.02)
        trades, pos = [], None
        for j in range(60, len(cs)-1):
            if pos is None:
                ok,_ = entry_signal(cs, ind, j)
                if ok: pos = {"entry_i": j+1, "entry": cs[j+1]["o"]}
            else:
                c, held = cs[j], j - pos["entry_i"]
                exit_px = None
                if c["l"] <= pos["entry"]*(1-sl): exit_px = pos["entry"]*(1-sl)   # SL first
                elif c["h"] >= pos["entry"]*(1+tp): exit_px = pos["entry"]*(1+tp)
                elif held >= 72: exit_px = c["c"]
                if exit_px:
                    trades.append(round(exit_px/pos["entry"]-1-2*fee,6)); pos = None
        wins = [t for t in trades if t > 0]
        return {"trades": len(trades), "win_rate": round(len(wins)/len(trades),4) if trades else None,
                "net_return_sum": round(sum(trades),6),
                "profit_factor": round(sum(wins)/abs(sum(t for t in trades if t<0)),3) if any(t<0 for t in trades) else None,
                "note": "<100 trades = inconclusive, not proven edge"}
    raise ValueError(f"unknown tool {name}")

def main():
    for line in sys.stdin:
        if not line.strip(): continue
        req = json.loads(line); mid, method = req.get("id"), req.get("method")
        try:
            if method == "initialize":
                res = {"protocolVersion":"2024-11-05","capabilities":{"tools":{}},
                       "serverInfo":{"name":"lotus-haross-ema-rsi-bollinger-signal","version":"0.1.0"}}
            elif method == "tools/list": res = {"tools": TOOLS}
            elif method == "tools/call":
                p = req["params"]; out = call(p["name"], p.get("arguments",{}))
                res = {"content":[{"type":"text","text":json.dumps(out)}]}
            elif method == "ping": res = {}
            else: raise ValueError(f"unknown method {method}")
            print(json.dumps({"jsonrpc":"2.0","id":mid,"result":res}), flush=True)
        except Exception as e:
            print(json.dumps({"jsonrpc":"2.0","id":mid,
                  "error":{"code":-32000,"message":str(e)}}), flush=True)

if __name__ == "__main__": main()
