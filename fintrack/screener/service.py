"""
screener/service.py - Der nächtliche Screener-Scan (jobs.py, Job 'screener', 23:30 Uhr und zur Not
noch einmal um 0:30 Uhr): Für DAX, MDAX, S&P 500, Nasdaq 100 und die 50 größten Kryptowährungen
werden die Tageskurse der letzten gut 14 Monate geholt und je Wert Kennzahlen gerechnet (metrics).
Gespeichert wird eine Zeile je Markt und Wert (ScreenerRow); die fertigen Ideen (Gewinner, neues
Jahreshoch, RSI unter 30 ...) filtert das Frontend aus diesen Zahlen.

Ist der Scan noch nie gelaufen oder älter als 36 Stunden, stößt die Abfrage (screener/routes.py) ihn
im Hintergrund an.
"""

import logging
from datetime import datetime, timedelta

from fintrack.extensions import db
from fintrack.models import ScreenerRow
from fintrack.screener import sources

logger = logging.getLogger(__name__)

UNIVERSES = ('dax', 'mdax', 'sp500', 'ndx', 'crypto')
CROSS_DAYS = 10
STALE_AFTER = timedelta(hours=36)
RETRY_AFTER = timedelta(hours=3)
_state = {'last_attempt': None}


def _sma(values, days, end=None):
    end = len(values) if end is None else end
    if end < days:
        return None
    return sum(values[end - days:end]) / days


def _rsi(values, days=14):
    if len(values) <= days:
        return None
    changes = [b - a for a, b in zip(values, values[1:])]
    gain = sum(max(c, 0) for c in changes[:days]) / days
    loss = sum(max(-c, 0) for c in changes[:days]) / days
    for change in changes[days:]:
        gain = (gain * (days - 1) + max(change, 0)) / days
        loss = (loss * (days - 1) + max(-change, 0)) / days
    return 100.0 if loss == 0 else 100 - 100 / (1 + gain / loss)


def _pct(new, old):
    return None if not old else round((new / old - 1) * 100, 2)


def _cross(closes):
    """'golden'/'death', wenn die 50- die 200-Tage-Linie in den letzten CROSS_DAYS Tagen gekreuzt hat."""
    if len(closes) < 200 + CROSS_DAYS:
        return None
    for back in range(CROSS_DAYS):
        end = len(closes) - back
        now50, now200 = _sma(closes, 50, end), _sma(closes, 200, end)
        before50, before200 = _sma(closes, 50, end - 1), _sma(closes, 200, end - 1)
        if before50 <= before200 and now50 > now200:
            return 'golden'
        if before50 >= before200 and now50 < now200:
            return 'death'
    return None


def metrics(rows):
    """Kennzahlen aus [(Tag, Eröffnung, Hoch, Tief, Schluss, Volumen)], älteste zuerst; None ohne genug Daten."""
    if len(rows) < 2:
        return None
    closes = [r[4] for r in rows]
    year = rows[-252:]
    price, previous = closes[-1], closes[-2]
    high, low = max(r[2] for r in year), min(r[3] for r in year)
    volumes = [r[5] for r in rows[-21:-1]]
    average_volume = sum(volumes) / len(volumes) if volumes else 0
    sma200 = _sma(closes, 200)
    sma200_before = _sma(closes, 200, len(closes) - 20)
    return {
        'as_of': rows[-1][0],
        'price': round(price, 6),
        'change_1d': _pct(price, previous),
        'change_1m': _pct(price, closes[-22]) if len(closes) > 22 else None,
        'change_1y': _pct(price, closes[-253]) if len(closes) > 253 else None,
        'gap_pct': _pct(rows[-1][1], previous),
        'high_52w': round(high, 6),
        'low_52w': round(low, 6),
        'from_high_pct': _pct(price, high),
        'from_low_pct': _pct(price, low),
        'rsi14': round(_rsi(closes), 1) if _rsi(closes) is not None else None,
        'sma50': round(_sma(closes, 50), 6) if _sma(closes, 50) else None,
        'sma200': round(sma200, 6) if sma200 else None,
        'sma200_rising': None if sma200 is None or sma200_before is None else sma200 > sma200_before,
        'cross': _cross(closes),
        'rel_volume': round(rows[-1][5] / average_volume, 2) if average_volume else None,
    }


def _currency(universe, symbol):
    return 'EUR' if symbol.endswith('.DE') else 'USD'


def scan(today, universes=UNIVERSES):
    """Ein kompletter Scan. Gibt die Anzahl Werte je Markt zurück; ein Markt ohne Daten behält seine alten Zeilen."""
    _state['last_attempt'] = datetime.now()
    lists = sources.index_universes()
    lists['crypto'] = sources.crypto_universe()
    wanted = {u: lists[u] for u in universes if u in lists}
    symbols = sorted({symbol for rows in wanted.values() for symbol, _ in rows})
    history = sources.download_history(symbols)

    earnings = {}
    try:
        earnings.update(sources.us_earnings(today))
        german = sorted({s for u in ('dax', 'mdax') for s, _ in wanted.get(u, [])})
        earnings.update(sources.stock_earnings(german))
    except Exception:
        logger.exception('Zahlentermine für den Screener nicht abrufbar')

    now = datetime.now()
    summary = {}
    for universe, rows in wanted.items():
        fresh = []
        for symbol, name in rows:
            values = metrics(history.get(symbol, []))
            if values:
                day = earnings.get(symbol)
                values['earnings_date'] = day if day and day >= today else None
                fresh.append((symbol, name, values))
        if universe == 'crypto':
            fresh = fresh[:sources.CRYPTO_COUNT]
        summary[universe] = len(fresh)
        if not fresh:
            logger.warning('Screener: keine Kurse für %s, alte Zeilen bleiben', universe)
            continue
        existing = {row.symbol: row for row in ScreenerRow.query.filter_by(universe=universe)}
        for symbol, name, values in fresh:
            row = existing.pop(symbol, None) or ScreenerRow(universe=universe, symbol=symbol)
            row.name, row.currency, row.updated_at = name[:120], _currency(universe, symbol), now
            for key, value in values.items():
                setattr(row, key, value)
            db.session.add(row)
        for gone in existing.values():
            db.session.delete(gone)
        db.session.commit()
    return summary


def needs_refresh(now=None):
    now = now or datetime.now()
    last = _state['last_attempt']
    if last and now - last < RETRY_AFTER:
        return False
    newest = db.session.query(db.func.max(ScreenerRow.updated_at)).scalar()
    return newest is None or now - newest > STALE_AFTER


def mark_attempt(now=None):
    _state['last_attempt'] = now or datetime.now()


FIELDS = ('symbol', 'name', 'currency', 'price', 'change_1d', 'change_1m', 'change_1y', 'gap_pct', 'high_52w', 'low_52w',
          'from_high_pct', 'from_low_pct', 'rsi14', 'sma50', 'sma200', 'sma200_rising', 'cross', 'rel_volume')


def rows(universe):
    result = []
    for row in ScreenerRow.query.filter_by(universe=universe).order_by(ScreenerRow.name).all():
        item = {key: getattr(row, key) for key in FIELDS}
        item['earnings_date'] = row.earnings_date.isoformat() if row.earnings_date else None
        result.append(item)
    newest, as_of = db.session.query(db.func.max(ScreenerRow.updated_at), db.func.max(ScreenerRow.as_of)) \
        .filter(ScreenerRow.universe == universe).one()
    return {'universe': universe, 'rows': result, 'as_of': as_of.isoformat() if as_of else None,
            'updated_at': newest.isoformat() if newest else None}
