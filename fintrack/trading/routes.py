"""
trading/routes.py - Trading-Bereich zum Üben unter /api/v1 (nur mit Anmeldung).

Chart-Arbeitsplatz (Phase 10.1):
- GET    /me/trading/search?query=             Symbolsuche über alle Märkte (auch Indizes, Devisen, Futures)
- GET    /me/trading/chart?symbol=&interval=   Kerzen in der Handelswährung (trading/chart.py)
- GET    /me/trading/drawings?symbol=          Zeichnungen zu einem Symbol
- POST   /me/trading/drawings                  Zeichnung anlegen (optional mit Kursalarm)
- PUT    /me/trading/drawings/<id>             verschieben oder Kursalarm ein/aus (wieder scharf stellen)
- DELETE /me/trading/drawings/<id>             löschen

Probehandel mit Spielgeld (Phase 10.2, trading/paper.py):
- GET    /me/trading/paper                     Konto, Positionen, Aufträge, Journal, Auswertung
- GET    /me/trading/paper/quote?symbol=       aktueller Kurs mit Euro-Umrechnung (für die Ordermaske)
- POST   /me/trading/paper/orders              Auftrag (Market sofort, Limit/Stop wartend)
- DELETE /me/trading/paper/orders/<id>         wartenden Auftrag streichen
- PUT    /me/trading/paper/positions/<id>      Stop-Loss und Kursziel ändern
- POST   /me/trading/paper/reset               Konto mit neuem Spielgeld neu starten

Screener (Phase 10.3, screener/service.py):
- GET    /me/trading/screener?universe=        Kennzahlen aller Werte eines Markts aus dem nächtlichen Scan

Strategien testen (Phase 10.4, trading/backtest.py):
- POST   /me/trading/backtest                  Strategie an bis zu 10 Jahren Tageskursen, mit Kaufen-und-Halten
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
from fintrack.models import PaperOrder, PaperPosition, TradingDrawing
from fintrack.trading import alerts, chart, paper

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


# ─── Probehandel ──────────────────────────────────────────────────────────────

class OrderInput(RequestModel):
    symbol: str = Field(pattern=SYMBOL)
    name: Optional[str] = Field(default=None, max_length=120)
    side: Literal['buy', 'sell']
    order_type: Literal['market', 'limit', 'stop'] = 'market'
    quantity: float = Field(gt=0, le=1e9)
    trigger_price: Optional[float] = Field(default=None, gt=0)
    stop_loss: Optional[float] = Field(default=None, gt=0)
    take_profit: Optional[float] = Field(default=None, gt=0)
    note: Optional[str] = Field(default=None, max_length=300)


class PositionLimits(RequestModel):
    stop_loss: Optional[float] = Field(default=None, gt=0)
    take_profit: Optional[float] = Field(default=None, gt=0)


class ResetInput(RequestModel):
    start_balance: float = Field(default=paper.START_BALANCE, ge=100, le=10_000_000)
    fee: float = Field(default=paper.DEFAULT_FEE, ge=0, le=100)


@bp.route('/me/trading/paper', methods=['GET'])
def paper_overview():
    return jsonify(paper.overview(current_user.id)), 200


@bp.route('/me/trading/paper/quote', methods=['GET'])
@limiter.limit('120 per minute', key_func=current_user_key)
def paper_quote():
    symbol = parse_query(SymbolQuery).symbol
    found = paper.quote(symbol)
    if not found:
        raise ApiError(502, f'Kein aktueller Kurs für {symbol}.')
    price, currency, rate = found
    return jsonify({'symbol': symbol, 'price': price, 'currency': currency, 'fx_rate': rate, 'price_eur': round(price * rate, 6)}), 200


@bp.route('/me/trading/paper/orders', methods=['POST'])
@limiter.limit('60 per minute', key_func=current_user_key)
def paper_order():
    data = parse_body(OrderInput)
    if data.order_type != 'market' and data.trigger_price is None:
        raise ApiError(400, 'Für Limit- und Stop-Aufträge fehlt der Kurs')
    if data.side == 'buy' and data.stop_loss and data.take_profit and data.stop_loss >= data.take_profit:
        raise ApiError(400, 'Der Stop-Loss muss unter dem Kursziel liegen')
    order = paper.place_order(current_user.id, data)
    status = {'filled': 'ausgeführt', 'open': 'wartet', 'rejected': 'abgelehnt'}[order.status]
    return jsonify({'message': f'Auftrag {status}', 'order': paper._order(order)}), 201


@bp.route('/me/trading/paper/orders/<int:order_id>', methods=['DELETE'])
def paper_cancel(order_id):
    order = get_own(PaperOrder, order_id)
    if not order or order.status != 'open':
        raise ApiError(404, 'Kein wartender Auftrag gefunden')
    order.status, order.reason = 'cancelled', 'gestrichen'
    db.session.commit()
    paper.invalidate()
    return jsonify({'message': 'Auftrag gestrichen'}), 200


@bp.route('/me/trading/paper/positions/<int:position_id>', methods=['PUT'])
def paper_limits(position_id):
    position = get_own(PaperPosition, position_id)
    if not position:
        raise ApiError(404, 'Position nicht gefunden')
    data = parse_body(PositionLimits)
    if data.stop_loss and data.take_profit and data.stop_loss >= data.take_profit:
        raise ApiError(400, 'Der Stop-Loss muss unter dem Kursziel liegen')
    position.stop_loss, position.take_profit = data.stop_loss, data.take_profit
    db.session.commit()
    paper.invalidate()
    return jsonify({'message': 'Stop-Loss und Kursziel gespeichert'}), 200


@bp.route('/me/trading/paper/reset', methods=['POST'])
def paper_reset():
    data = parse_body(ResetInput)
    paper.reset(current_user.id, data.start_balance, data.fee)
    return jsonify({'message': 'Spielgeld-Konto neu gestartet'}), 200


# ─── Screener ─────────────────────────────────────────────────────────────────

class ScreenerQuery(RequestModel):
    universe: Literal['dax', 'mdax', 'sp500', 'ndx', 'crypto'] = 'dax'


@bp.route('/me/trading/screener', methods=['GET'])
def screener_rows():
    from flask import current_app

    from fintrack.screener import service as screener

    universe = parse_query(ScreenerQuery).universe
    refreshing = False
    if screener.needs_refresh():
        from fintrack.jobs import start_job
        screener.mark_attempt()
        refreshing = start_job(current_app._get_current_object(), 'screener')
    return jsonify({**screener.rows(universe), 'refreshing': refreshing}), 200


# ─── Strategien testen ────────────────────────────────────────────────────────

class BacktestInput(RequestModel):
    symbol: str = Field(pattern=SYMBOL)
    strategy: Literal['analyst', 'cross', 'rsi', 'breakout']
    params: dict[str, float] = Field(default_factory=dict)
    years: Literal[1, 3, 5, 10] = 5
    fee_pct: float = Field(default=0.1, ge=0, le=2)


@bp.route('/me/trading/backtest', methods=['POST'])
@limiter.limit('30 per minute', key_func=current_user_key)
def run_backtest():
    from datetime import date, timedelta

    from fintrack.trading import backtest

    data = parse_body(BacktestInput)
    today = date.today()
    first_day = backtest.period_start(today, data.years)
    try:
        raw, currency = chart.fetch_daily(data.symbol, first_day - timedelta(days=backtest.WARMUP_DAYS))
    except Exception as error:
        raise ApiError(502, 'Kursdaten sind gerade nicht abrufbar. Bitte später noch einmal versuchen.') from error
    rows = [(when, o, h, l, c) for when, o, h, l, c, _ in raw]
    try:
        result = backtest.run(rows, data.strategy, data.params, first_day=first_day, fee_pct=data.fee_pct)
    except ValueError as error:
        raise ApiError(404, f'Für {data.symbol} gibt es im gewählten Zeitraum zu wenige Kurse.') from error
    shown = [r for r in raw if r[0] >= first_day]
    result['symbol'], result['currency'], result['years'] = data.symbol, currency, data.years
    result['candles'] = [{'time': when.isoformat(), 'open': o, 'high': h, 'low': l, 'close': c, 'volume': v}
                         for when, o, h, l, c, v in shown]
    return jsonify(result), 200
