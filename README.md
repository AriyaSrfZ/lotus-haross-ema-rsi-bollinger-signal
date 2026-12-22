# lotus-haross-ema-rsi-bollinger-signal

Zero-dependency stdio MCP server (Python 3.10+). Read-only analytics:
places **no orders**, holds **no keys**, gives **no financial advice**.

## Tools
- `trade_signal` — EMA50 trend filter + Bollinger z20 / RSI14 stretch entry + ATR volatility gate, on closed hourly candles. Returns signal + reason.
- `indicators` — EMA50, RSI14, z20, ATR14 latest values.
- `position_size` — Decimal sizing: risk %/trade, capital cap (default 35%), optional quarter-Kelly cap. Money never in float.
- `backtest` — fees+slippage, TP/SL/72h time-stop, SL-first intrabar, next-candle entry. Reports trades, win rate, profit factor; <100 trades labelled inconclusive.

## Run
```bash
python3 server.py        # stdio JSON-RPC, MCP protocol 2024-11-05
python3 test_server.py   # 7/7
```
MCP client config: `{"command":"python3","args":["/path/to/server.py"]}`

## Honest performance note
Backtested 2026-12-22 on 180d hourly BTC/ETH/LTC candles: the filter avoided
naive dip-buy bleed (OOS -1.78% vs -15.95% BTC) but edge is **not proven**
(few trades, PF<1 on BTC/ETH). This is auditable risk tooling — sizing caps,
fee-aware backtest, no-lookahead rules — not a profit promise.
