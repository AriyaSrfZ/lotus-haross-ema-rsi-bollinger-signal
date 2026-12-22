#!/usr/bin/env python3
import json, math, subprocess, sys
cs = [{"o":100+5*math.sin(i/9),"h":101+5*math.sin(i/9),"l":99+5*math.sin(i/9),"c":100+5*math.sin(i/9)} for i in range(300)]
reqs = [
 {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26"}},
 {"jsonrpc":"2.0","method":"notifications/initialized"},
 {"jsonrpc":"2.0","id":2,"method":"tools/list"},
 {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"trade_signal","arguments":{"candles":cs}}},
 {"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"indicators","arguments":{"candles":cs}}},
 {"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"position_size","arguments":{"capital":1000,"entry":100}}},
 {"jsonrpc":"2.0","id":6,"method":"tools/call","params":{"name":"backtest","arguments":{"candles":cs}}},
 {"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"trade_signal","arguments":{"candles":cs[:10]}}},
]
p = subprocess.run([sys.executable,"server.py"], input="\n".join(json.dumps(r) for r in reqs),
                   capture_output=True, text=True, timeout=30)
lines = [json.loads(l) for l in p.stdout.strip().splitlines()]
assert len(lines) == 7, lines
assert lines[0]["result"]["serverInfo"]["name"] == "lotus-haross-ema-rsi-bollinger-signal"
assert len(lines[1]["result"]["tools"]) == 4
sig = json.loads(lines[2]["result"]["content"][0]["text"]); assert "signal" in sig and "no order" in sig["disclaimer"]
ind = json.loads(lines[3]["result"]["content"][0]["text"]); assert set(ind) >= {"ema50","rsi","z","atr"}
size = json.loads(lines[4]["result"]["content"][0]["text"]); assert size["notional_usdt"] == "350.00", size  # 35% cap binds
bt = json.loads(lines[5]["result"]["content"][0]["text"]); assert "trades" in bt
assert lines[6]["result"]["isError"] is True  # too few candles rejected, not fabricated
assert lines[0]["result"]["protocolVersion"] == "2025-03-26"  # echoed, notification got no reply (7 lines)
print("7/7 PASS", sig, size, bt)
