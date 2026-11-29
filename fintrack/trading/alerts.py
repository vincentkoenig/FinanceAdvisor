"""
trading/alerts.py - Kursalarme an waagerechten Linien im Chart-Arbeitsplatz. Geprüft wird mit
der Kursprüfung tagsüber (push/alerts.py, alle 30 Minuten von 9:00 bis 21:30 Uhr, nie in der
Ruhezeit). Ein Alarm löst einmal aus: Der Live-Kurs ist über die Linie gestiegen ('above') oder
darunter gefallen ('below'). Danach gilt er als ausgelöst und lässt sich im Chart neu scharf stellen.

Wie bei den übrigen Prüfungen soll die Datenbank (Neon) nicht alle 30 Minuten aufwachen: Die
scharfen Alarme liegen im Speicher und werden nur neu gelesen, wenn sich eine Zeichnung ändert
(invalidate() aus trading/routes.py) oder ein Alarm ausgelöst hat.
"""

import json
import logging
import threading
from datetime import datetime

from fintrack.extensions import db
from fintrack.market import quotes
from fintrack.models import PushLog, TradingDrawing
from fintrack.push.service import send_to_user

logger = logging.getLogger(__name__)

_state = {'alerts': None}
_lock = threading.Lock()


def invalidate():
    _state['alerts'] = None


def _armed():
    """[(drawing_id, user_id, symbol, price, direction)] aller scharfen Alarme, aus dem Speicher."""
    if _state['alerts'] is None:
        rows = TradingDrawing.query.filter(TradingDrawing.alert.is_(True), TradingDrawing.alert_triggered_at.is_(None),
                                           TradingDrawing.kind == 'hline').all()
        _state['alerts'] = [(d.id, d.user_id, d.symbol, json.loads(d.points)[0]['price'], d.alert_direction) for d in rows]
        db.session.commit()  # Lese-Transaktion beenden
    return _state['alerts']


def crossed(price, line, direction):
    return price >= line if direction == 'above' else price <= line


def _format(value):
    return f'{value:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def check_line_alerts(now=None):
    """Eine Prüfung; gibt die Zahl ausgelöster Alarme zurück. Der Aufrufer achtet auf die Ruhezeit."""
    if not _lock.acquire(blocking=False):
        return 0
    try:
        alerts = _armed()
        if not alerts:
            return 0
        prices = {}
        for symbol in sorted({a[2] for a in alerts}):
            quote = quotes.fetch_last_price(symbol)
            if quote:
                prices[symbol] = quote[0]
        fired = 0
        for drawing_id, user_id, symbol, line, direction in alerts:
            price = prices.get(symbol)
            if price is None or not crossed(price, line, direction):
                continue
            drawing = db.session.get(TradingDrawing, drawing_id)
            if not drawing or drawing.alert_triggered_at:
                continue
            drawing.alert_triggered_at = now or datetime.now()
            key = f'line:{drawing_id}:{drawing.alert_triggered_at.isoformat()}'
            db.session.add(PushLog(user_id=user_id, key=key))
            db.session.commit()
            word = 'über' if direction == 'above' else 'unter'
            send_to_user(user_id, 'trading', f'{symbol}: Kursalarm',
                         f'Der Kurs ist {word} deine Linie bei {_format(line)} gegangen.',
                         url=f'/app/trading?symbol={symbol}', tag=f'line-{drawing_id}')
            fired += 1
        if fired:
            invalidate()
        return fired
    finally:
        _lock.release()
