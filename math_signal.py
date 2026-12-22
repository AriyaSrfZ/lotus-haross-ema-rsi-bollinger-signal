#!/usr/bin/env python3
"""Generic EMA/RSI/Bollinger math signal engine for any spot OHLC candles (exchange-agnostic; Nobitex was only backtest data source) (paper/backtest only; places NO orders).

Persona: fintech-ledger-controller. Spot long only, no leverage/short.
Entry logic (all must hold, evaluated on closed hourly candles):
  trend : close > EMA50            (do not catch falling knives in downtrend)
  dip   : z20 < -1.5  OR  RSI14 < 35   (mean-reversion stretch)
  vol   : ATR14/close < 3%         (skip disorderly volatility)
Exit: TP +2.5%, SL -2.0% (matches live bot), or 72h time stop.
Sizing: risk 0.7% of capital per trade / SL distance, capped at 35% capital
        and at quarter-Kelly from backtest win-rate/payoff when supplied.
Money: Decimal for sizing output; floats only inside indicator math.
"""
from decimal import Decimal, ROUND_DOWN
import math

def ema(xs, n):
    k = 2 / (n + 1); out = [xs[0]]
    for x in xs[1:]: out.append(out[-1] + k * (x - out[-1]))
    return out

def rsi(xs, n=14):
    out = [50.0] * len(xs)
    if len(xs) <= n: return out
    gains = [max(xs[i] - xs[i-1], 0) for i in range(1, n+1)]
    losses = [max(xs[i-1] - xs[i], 0) for i in range(1, n+1)]
    ag, al = sum(gains)/n, sum(losses)/n
    for i in range(n, len(xs)):
        if i > n:
            d = xs[i] - xs[i-1]
            ag = (ag*(n-1) + max(d, 0)) / n
            al = (al*(n-1) + max(-d, 0)) / n
        out[i] = 100.0 if al == 0 else 100 - 100/(1 + ag/al)
    return out

def zscore(xs, n=20):
    out = [0.0] * len(xs)
    for i in range(n-1, len(xs)):
        w = xs[i-n+1:i+1]; m = sum(w)/n
        sd = math.sqrt(sum((x-m)**2 for x in w)/n)
        out[i] = (xs[i]-m)/sd if sd > 0 else 0.0
    return out

def atr(highs, lows, closes, n=14):
    trs = [highs[0]-lows[0]]
    for i in range(1, len(closes)):
        trs.append(max(highs[i]-lows[i], abs(highs[i]-closes[i-1]),
                       abs(lows[i]-closes[i-1])))
    out = [trs[0]] * len(closes); a = sum(trs[:n])/n
    for i in range(n, len(closes)):
        a = (a*(n-1) + trs[i]) / n; out[i] = a
    return out

def indicators(candles):
    c = [x["c"] for x in candles]
    return {"ema50": ema(c, 50), "rsi": rsi(c), "z": zscore(c),
            "atr": atr([x["h"] for x in candles], [x["l"] for x in candles], c)}

def entry_signal(candles, ind, i, z_thr=-1.5, rsi_thr=35.0):
    if i < 60: return False, "warmup"
    close = candles[i]["c"]
    if close <= ind["ema50"][i]: return False, "downtrend"
    if ind["atr"][i] / close >= 0.03: return False, "volatility"
    if ind["z"][i] < z_thr or ind["rsi"][i] < rsi_thr:
        return True, f"z={ind['z'][i]:.2f} rsi={ind['rsi'][i]:.1f}"
    return False, "no-stretch"

def position_size_usdt(capital, entry, sl_pct=0.02, risk_pct=0.007,
                       cap_pct=0.35, win_rate=None, payoff=None):
    """Decimal sizing: min(risk-based, 35% cap, quarter-Kelly cap)."""
    cap = Decimal(str(capital)); px = Decimal(str(entry))
    risk_usdt = cap * Decimal(str(risk_pct))
    size = risk_usdt / Decimal(str(sl_pct))          # notional at risk
    size = min(size, cap * Decimal(str(cap_pct)))
    if win_rate and payoff:                          # Kelly f* = p - q/b
        f = win_rate - (1-win_rate)/payoff
        size = min(size, cap * Decimal(str(max(f, 0)/4)))
    amount = (size / px).quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)
    return {"notional_usdt": str(size.quantize(Decimal("0.01"), rounding=ROUND_DOWN)),
            "amount": str(amount)}
