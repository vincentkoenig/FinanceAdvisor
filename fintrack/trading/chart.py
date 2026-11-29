"""
trading/chart.py - Kerzen für den Chart-Arbeitsplatz im Trading-Bereich: jedes Symbol, das
yfinance kennt (Aktien, ETFs, Krypto, Rohstoffe, Devisen, Indizes), in der Handelswährung.

Zeiteinheiten und wie weit zurück: 1 Stunde (60 Tage), 4 Stunden (aus Stundenkerzen gebaut,
360 Tage; Yahoo bietet keine 4-Stunden-Kerzen), Tag (5 Jahre), Woche (15 Jahre), Monat (30 Jahre).
Stundenkerzen gibt es bei Yahoo nur für die letzten 730 Tage.

Die Kerzen liegen eine Minute (Stunde, 4 Stunden) bzw. fünf Minuten (sonst) im Speicher, damit
der Chart jede Minute nachladen kann, ohne Yahoo jedes Mal zu fragen. Der Zeitpunkt einer Kerze
ist bei Tag/Woche/Monat ein Datum ('2026-11-27'), sonst Unix-Sekunden, wie lightweight-charts sie erwartet.
"""

import threading
import time
from datetime import date, timedelta

from fintrack.market import yahoo

INTERVALS = {
    # Schlüssel: (yfinance-Zeiteinheit, Tage zurück, Sekunden im Speicher)
    '1h': ('1h', 60, 60),
    '4h': ('1h', 360, 60),
    '1d': ('1d', 5 * 366, 300),
    '1w': ('1wk', 15 * 366, 300),
    '1mo': ('1mo', 30 * 366, 300),
}
CACHE_SIZE = 80

_cache = {}
_lock = threading.Lock()


def clear_cache():
    with _lock:
        _cache.clear()


def _fetch(symbol, interval, start):
    key = (symbol, interval, start.isoformat())
    ttl = INTERVALS[interval][2]
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
    result = yahoo.fetch_ohlc(symbol, INTERVALS[interval][0], start)
    with _lock:
        if len(_cache) >= CACHE_SIZE:
            _cache.pop(min(_cache, key=lambda k: _cache[k][0]))
        _cache[key] = (now, result)
    return result


def to_four_hours(candles):
    """
    Stundenkerzen zu 4-Stunden-Kerzen: je Kalendertag Blöcke ab 0, 4, 8, ... Uhr (Zeitzone
    der Börse). Eröffnung der ersten, Schluss der letzten Stunde, Hoch/Tief/Volumen des Blocks.
    """
    blocks = {}
    order = []
    for when, o, h, l, c, v in candles:
        start = when.replace(hour=when.hour - when.hour % 4, minute=0, second=0, microsecond=0)
        block = blocks.get(start)
        if block is None:
            blocks[start] = [start, o, h, l, c, v]
            order.append(start)
        else:
            block[2] = max(block[2], h)
            block[3] = min(block[3], l)
            block[4] = c
            block[5] += v
    return [tuple(blocks[start]) for start in order]


def _time(when):
    if isinstance(when, date) and not hasattr(when, 'hour'):
        return when.isoformat()
    return int(when.timestamp())


def candles(symbol, interval, today=None):
    """{'symbol', 'interval', 'currency', 'candles': [{time, open, high, low, close, volume}]}"""
    today = today or date.today()
    start = today - timedelta(days=INTERVALS[interval][1])
    raw, currency = _fetch(symbol, interval, start)
    if interval == '4h':
        raw = to_four_hours(raw)
    return {
        'symbol': symbol, 'interval': interval, 'currency': currency,
        'candles': [{'time': _time(when), 'open': o, 'high': h, 'low': l, 'close': c, 'volume': v}
                    for when, o, h, l, c, v in raw],
    }


def fetch_daily(symbol, start):
    """Tageskerzen ab start (für Backtests, bis gut 11 Jahre), fünf Minuten im Speicher."""
    key = (symbol, 'backtest', start.isoformat())
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < 300:
            return hit[1]
    result = yahoo.fetch_ohlc(symbol, '1d', start)
    with _lock:
        if len(_cache) >= CACHE_SIZE:
            _cache.pop(min(_cache, key=lambda k: _cache[k][0]))
        _cache[key] = (now, result)
    return result
