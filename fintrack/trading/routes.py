"""
trading/routes.py - Trading-Bereich zum Üben unter /api/v1 (nur mit Anmeldung).

Chart-Arbeitsplatz (Phase 10.1):
- GET    /me/trading/search?query=             Symbolsuche über alle Märkte (auch Indizes, Devisen, Futures)
- GET    /me/trading/chart?symbol=&interval=   Kerzen in der Handelswährung (trading/chart.py)
- GET    /me/trading/drawings?symbol=          Zeichnungen zu einem Symbol
- POST   /me/trading/drawings                  Zeichnung anlegen (optional mit Kursalarm)
- PUT    /me/trading/drawings/<id>             verschieben oder Kursalarm ein/aus (wieder scharf stellen)
- DELETE /me/trading/drawings/<id>             löschen
"""

import json
from typing import List, Literal, Optional

from flask import Blueprint, jsonify
from flask_login import current_user
from pydantic import Field

from fintrack.api import ApiError, RequestModel, parse_body, parse_query
from fintrack.auth.session import current_user_key, get_own, protect_blueprint
from fintrack.extensions import db, limiter
from fintrack.market import quotes, yahoo
from fintrack.models import TradingDrawing
from fintrack.trading import alerts, chart

bp = Blueprint('trading', __name__)
protect_blueprint(bp)

SYMBOL = r'^[A-Za-z0-9.\-=^]{1,40}$'
POINTS = {'hline': 1, 'trend': 2, 'fib': 2, 'zone': 2}
MAX_DRAWINGS_PER_SYMBOL = 50


class ChartQuery(RequestModel):
    symbol: str = Field(pattern=SYMBOL)
    interval: Literal['1h', '4h', '1d', '1w', '1mo'] = '1d'


class SymbolQuery(RequestModel):
    symbol: str = Field(pattern=SYMBOL)


class Point(RequestModel):
    time: Optional[int | str] = None
    price: float = Field(gt=0)


class DrawingInput(RequestModel):
    symbol: str = Field(pattern=SYMBOL)
    kind: Literal['hline', 'trend', 'fib', 'zone']
    points: List[Point] = Field(min_length=1, max_length=2)
    alert: bool = False


class DrawingChange(RequestModel):
    points: Optional[List[Point]] = Field(default=None, min_length=1, max_length=2)
    alert: Optional[bool] = None


def _describe(drawing):
    return {'id': drawing.id, 'symbol': drawing.symbol, 'kind': drawing.kind, 'points': json.loads(drawing.points),
            'alert': drawing.alert, 'alert_direction': drawing.alert_direction,
            'alert_triggered_at': drawing.alert_triggered_at.isoformat() if drawing.alert_triggered_at else None}


def _arm(drawing):
    """Kursalarm scharf stellen: Richtung aus dem aktuellen Kurs, ausgelöst zurücksetzen."""
    quote = quotes.fetch_last_price(drawing.symbol)
    if not quote:
        raise ApiError(502, 'Kein aktueller Kurs für den Alarm. Bitte später noch einmal versuchen.')
    line = json.loads(drawing.points)[0]['price']
    drawing.alert = True
    drawing.alert_direction = 'above' if line > quote[0] else 'below'
    drawing.alert_triggered_at = None


class SearchQuery(RequestModel):
    query: str = Field(min_length=1, max_length=60)


# Yahoo-Typ -> Bezeichnung im Trading-Bereich
TYPE_LABELS = {'EQUITY': 'Aktie', 'ETF': 'ETF', 'MUTUALFUND': 'Fonds', 'CRYPTOCURRENCY': 'Krypto', 'INDEX': 'Index',
               'CURRENCY': 'Devisen', 'FUTURE': 'Future'}


@bp.route('/me/trading/search', methods=['GET'])
@limiter.limit('60 per minute', key_func=current_user_key)
def trading_search():
    """Treffer von Yahoo in dessen Reihenfolge, ohne Asset anzulegen."""
    query = parse_query(SearchQuery).query
    try:
        quotes_found = yahoo.search_quotes(query, max_results=12)
    except Exception as error:
        raise ApiError(502, 'Die Suche ist gerade nicht erreichbar.') from error
    results = []
    for quote in quotes_found:
        symbol, kind = quote.get('symbol'), quote.get('quoteType')
        if not symbol or kind not in TYPE_LABELS or any(r['symbol'] == symbol for r in results):
            continue
        results.append({'symbol': symbol, 'name': quote.get('longname') or quote.get('shortname') or symbol,
                        'exchange': quote.get('exchDisp') or quote.get('exchange'), 'type': TYPE_LABELS[kind]})
    return jsonify({'results': results}), 200


@bp.route('/me/trading/chart', methods=['GET'])
@limiter.limit('120 per minute', key_func=current_user_key)
def trading_chart():
    query = parse_query(ChartQuery)
    try:
        data = chart.candles(query.symbol, query.interval)
    except Exception as error:
        raise ApiError(502, 'Kursdaten sind gerade nicht abrufbar. Bitte später noch einmal versuchen.') from error
    if not data['candles']:
        raise ApiError(404, f'Für {query.symbol} gibt es in dieser Zeiteinheit keine Kurse.')
    return jsonify(data), 200


@bp.route('/me/trading/drawings', methods=['GET'])
def list_drawings():
    symbol = parse_query(SymbolQuery).symbol
    rows = TradingDrawing.query.filter_by(user_id=current_user.id, symbol=symbol).order_by(TradingDrawing.id).all()
    return jsonify([_describe(d) for d in rows]), 200


@bp.route('/me/trading/drawings', methods=['POST'])
def add_drawing():
    data = parse_body(DrawingInput)
    if len(data.points) != POINTS[data.kind]:
        raise ApiError(400, 'Falsche Anzahl Punkte für diese Zeichnung')
    if data.alert and data.kind != 'hline':
        raise ApiError(400, 'Kursalarme gibt es nur an waagerechten Linien')
    if TradingDrawing.query.filter_by(user_id=current_user.id, symbol=data.symbol).count() >= MAX_DRAWINGS_PER_SYMBOL:
        raise ApiError(400, f'Höchstens {MAX_DRAWINGS_PER_SYMBOL} Zeichnungen je Wert')
    drawing = TradingDrawing(user_id=current_user.id, symbol=data.symbol, kind=data.kind,
                             points=json.dumps([p.model_dump() for p in data.points]))
    if data.alert:
        _arm(drawing)
    db.session.add(drawing)
    db.session.commit()
    alerts.invalidate()
    return jsonify(_describe(drawing)), 201


def _own(drawing_id):
    drawing = get_own(TradingDrawing, drawing_id)
    if not drawing:
        raise ApiError(404, 'Zeichnung nicht gefunden')
    return drawing


@bp.route('/me/trading/drawings/<int:drawing_id>', methods=['PUT'])
def change_drawing(drawing_id):
    drawing = _own(drawing_id)
    data = parse_body(DrawingChange)
    if data.points is not None:
        if len(data.points) != POINTS[drawing.kind]:
            raise ApiError(400, 'Falsche Anzahl Punkte für diese Zeichnung')
        drawing.points = json.dumps([p.model_dump() for p in data.points])
    if data.alert is not None:
        if data.alert and drawing.kind != 'hline':
            raise ApiError(400, 'Kursalarme gibt es nur an waagerechten Linien')
        if data.alert:
            _arm(drawing)
        else:
            drawing.alert, drawing.alert_direction, drawing.alert_triggered_at = False, None, None
    elif data.points is not None and drawing.alert:
        _arm(drawing)  # verschoben: Richtung neu bestimmen
    db.session.commit()
    alerts.invalidate()
    return jsonify(_describe(drawing)), 200


@bp.route('/me/trading/drawings/<int:drawing_id>', methods=['DELETE'])
def delete_drawing(drawing_id):
    drawing = _own(drawing_id)
    db.session.delete(drawing)
    db.session.commit()
    alerts.invalidate()
    return jsonify({'message': 'Zeichnung gelöscht'}), 200
