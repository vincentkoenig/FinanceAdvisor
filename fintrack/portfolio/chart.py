"""
portfolio/chart.py - Daten für den Kurs-Chart eines Werts (Detailseite einer Position oder eines
Watchlist-Werts):

- Tageskerzen (Eröffnung, Hoch, Tief, Schluss) in Euro, bei Bedarf von yfinance geholt und
  ein paar Stunden im Speicher gehalten. In der Datenbank liegt nur ein Schlusskurs pro Tag,
  daran ändert sich nichts.
- 50- und 200-Tage-Linie und RSI 14, gerechnet über die Schlusskurse. Damit die Linien auch
  am linken Rand des Zeitraums schon da sind, wird ein Jahr mehr geholt als gezeigt.
- eigene Käufe und Verkäufe, die Einschätzungen des Analysten und der nächste Zahlentermin.

Wechselkurse: jeder Tag mit seinem eigenen Kurs (FxTable), wie im Wertverlauf.
"""

import threading
import time
from datetime import timedelta

from fintrack.analyst.service import STANCE_LABELS
from fintrack.events.service import next_earnings
from fintrack.market import yahoo
from fintrack.market.service import FxTable
from fintrack.models import AnalystSignal, AssetTransaction

RANGES = {'3m': 92, '1y': 366, '5y': 5 * 366}
# So viele Kalendertage vor dem Zeitraum, damit die 200-Tage-Linie am linken Rand steht
WARMUP_DAYS = 300
CACHE_SECONDS = 4 * 60 * 60
CACHE_SIZE = 60
RSI_DAYS = 14

_cache = {}
_cache_lock = threading.Lock()


def clear_cache():
    with _cache_lock:
        _cache.clear()


def _candles(symbol, start):
    """Kerzen in Handelswährung, aus dem Speicher, solange sie jünger als CACHE_SECONDS sind."""
    key = (symbol, start.isoformat())
    now = time.monotonic()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1]
    result = yahoo.fetch_daily_ohlc(symbol, start)
    with _cache_lock:
        if len(_cache) >= CACHE_SIZE:
            _cache.pop(min(_cache, key=lambda k: _cache[k][0]))
        _cache[key] = (now, result)
    return result


def moving_average(values, days):
    """Gleitender Durchschnitt, None solange noch nicht genug Werte da sind."""
    result, total = [], 0.0
    for index, value in enumerate(values):
        total += value
        if index >= days:
            total -= values[index - days]
        result.append(total / days if index >= days - 1 else None)
    return result


def rsi(values, days=RSI_DAYS):
    """RSI nach Wilder für jeden Tag (wie analyst/indicators.py), None in der Anlaufzeit."""
    result = [None] * len(values)
    if len(values) <= days:
        return result
    changes = [b - a for a, b in zip(values, values[1:])]
    avg_gain = sum(max(c, 0) for c in changes[:days]) / days
    avg_loss = sum(max(-c, 0) for c in changes[:days]) / days

    def value():
        return 100.0 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss)

    result[days] = value()
    for index, change in enumerate(changes[days:], start=days + 1):
        avg_gain = (avg_gain * (days - 1) + max(change, 0)) / days
        avg_loss = (avg_loss * (days - 1) + max(-change, 0)) / days
        result[index] = value()
    return result


def _round(value, digits=4):
    return None if value is None else round(value, digits)


def chart_data(user_id, asset, range_key, today):
    """Alles für den Chart. range_key ist einer aus RANGES."""
    first_shown = today - timedelta(days=RANGES[range_key])
    raw, currency = _candles(asset.symbol, first_shown - timedelta(days=WARMUP_DAYS))
    fx = FxTable(currency or asset.currency or 'EUR')

    candles = []
    for day, o, h, l, c in raw:
        rate = fx.rate_on(day)
        if rate is None:
            continue
        candles.append((day, o * rate, h * rate, l * rate, c * rate))

    closes = [c[4] for c in candles]
    sma50, sma200, rsi14 = moving_average(closes, 50), moving_average(closes, 200), rsi(closes)
    shown = [index for index, candle in enumerate(candles) if candle[0] >= first_shown]

    trades = AssetTransaction.query.filter(AssetTransaction.user_id == user_id, AssetTransaction.asset_id == asset.id,
                                           AssetTransaction.date >= first_shown).order_by(AssetTransaction.date).all()
    signals = AnalystSignal.query.filter(AnalystSignal.user_id == user_id, AnalystSignal.asset_id == asset.id,
                                         AnalystSignal.run_date >= first_shown).order_by(AnalystSignal.run_date).all()
    earnings = next_earnings(asset.id, today)
    return {
        'asset': {'id': asset.id, 'name': asset.name, 'symbol': asset.symbol, 'asset_type': asset.asset_type,
                  'currency': currency or asset.currency},
        'range': range_key,
        'candles': [{'date': candles[i][0].isoformat(), 'open': _round(candles[i][1]), 'high': _round(candles[i][2]),
                     'low': _round(candles[i][3]), 'close': _round(candles[i][4]),
                     'sma50': _round(sma50[i]), 'sma200': _round(sma200[i]), 'rsi': _round(rsi14[i], 1)}
                    for i in shown],
        'trades': [{'date': t.date.date().isoformat(), 'type': t.type, 'price': t.price} for t in trades],
        'signals': [{'date': s.run_date.isoformat(), 'stance': s.stance,
                     'label': STANCE_LABELS.get(s.stance, s.stance), 'confidence': s.confidence,
                     'reasoning': s.reasoning, 'price': s.price} for s in signals],
        'next_earnings': earnings.isoformat() if earnings else None,
    }
