"""
portfolio/routes.py - API für Assets, Positionen (Kauf/Verkauf),
Wertverlauf, Watchlist, Sparpläne und verbuchte Dividenden.
Registriert unter /api/v1. Alle Routen unter /me/ beziehen sich immer auf
den angemeldeten Nutzer.
"""

# Standard Library
from datetime import date, datetime, timedelta

# Third Party
from flask import Blueprint, Response, jsonify
from flask_login import current_user

# Lokale Imports
from fintrack.api import ApiError, parse_body, parse_query
from fintrack.auth.session import current_user_key, get_own, protect_blueprint
from fintrack.extensions import db, limiter
from fintrack.market.prices import get_current_price
from fintrack.market.logos import asset_logo
from fintrack.portfolio.savings_plans import is_due as plan_is_due, last_executions, suggest_plans
from fintrack.market.service import price_in_eur_on
from fintrack.market.search import create_asset, search_assets
from fintrack.models import (Asset, AssetTransaction, Dividend,
                             SavingsPlan, UserAsset, Watchlist)
from fintrack.portfolio.schemas import (AssetCreate, AssetSearchQuery, BuyTrade, LogoQuery, PositionCreate, RealizedGainsQuery,
                                        SavingsPlanCreate, SellTrade, WatchlistAdd, WatchlistTarget)
from fintrack.portfolio.chart import RANGES as CHART_RANGES, chart_data
from fintrack.portfolio.history import portfolio_value_series
from fintrack.portfolio.lots import buy_price, open_lots, realized_overview, user_books
from fintrack.portfolio.performance import BENCHMARK_NAME, BENCHMARK_SYMBOL, performance_series
from fintrack.portfolio.service import record_buy, record_sell

bp = Blueprint('portfolio', __name__)
# Nur mit Anmeldung
protect_blueprint(bp)


def get_asset_or_404(asset_id):
    asset = db.session.get(Asset, asset_id)
    if not asset:
        raise ApiError(404, 'Asset nicht gefunden')
    return asset


# ─── ASSETS (für alle Nutzer gleich) ──────────────────────────────────────────

@bp.route('/me/assets/logo', methods=['GET'])
@limiter.limit('300 per minute', key_func=current_user_key)
def get_asset_logo():
    """Logo zu einem Symbol als PNG, 404 ohne Logo. Der Browser merkt sich beides."""
    image = asset_logo(parse_query(LogoQuery).symbol)
    response = Response(image or b'', status=200 if image else 404, mimetype='image/png')
    response.headers['Cache-Control'] = f'private, max-age={7 * 86400 if image else 86400}'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


@bp.route('/me/assets/<int:asset_id>/chart', methods=['GET'])
@limiter.limit('60 per minute', key_func=current_user_key)
def asset_chart(asset_id):
    """
    Kurs-Chart eines Werts aus Depot, Watchlist oder früheren Käufen: Tageskerzen in Euro mit
    50-/200-Tage-Linie und RSI, eigene Käufe und Verkäufe, Einschätzungen des Analysten,
    nächster Zahlentermin. ?range=3m|1y|5y (Standard 1y).
    """
    from flask import request
    from fintrack.contracts.terms import today_berlin

    asset = get_asset_or_404(asset_id)
    related = (UserAsset.query.filter_by(user_id=current_user.id, asset_id=asset.id).first()
               or Watchlist.query.filter_by(user_id=current_user.id, asset_id=asset.id).first()
               or AssetTransaction.query.filter_by(user_id=current_user.id, asset_id=asset.id).first())
    if not related:
        raise ApiError(404, 'Asset nicht gefunden')
    range_key = request.args.get('range', '1y')
    if range_key not in CHART_RANGES:
        raise ApiError(400, 'Unbekannter Zeitraum, erlaubt sind 3m, 1y und 5y')
    try:
        data = chart_data(current_user.id, asset, range_key, today_berlin())
    except Exception as error:
        raise ApiError(502, 'Kursdaten sind gerade nicht abrufbar. Bitte später noch einmal versuchen.') from error
    return jsonify(data), 200


@bp.route('/assets/<int:asset_id>', methods=['GET'])
def get_asset(asset_id):
    """
    Asset Details abrufen inkl. aktuellem Preis.
    Preis wird live von yfinance oder CoinGecko geholt.
    """
    asset = get_asset_or_404(asset_id)

    return jsonify({
        "id": asset.id,
        "name": asset.name,
        "symbol": asset.symbol,
        "asset_type": asset.asset_type,
        "current_price": get_current_price(asset)
    }), 200


@bp.route('/assets/search', methods=['GET'])
def search_asset():
    """
    Asset suchen nach Name, Symbol oder ISIN, z.B. "SAP" oder "Bitcoin".
    Liefert eine Ergebnisliste (Euro-Börsen zuerst) und legt nichts an -
    das passiert erst mit POST /assets für den ausgewählten Treffer.
    """
    query = parse_query(AssetSearchQuery).query
    return jsonify({"results": search_assets(query)}), 200


@bp.route('/assets', methods=['POST'])
@limiter.limit("60 per hour", key_func=current_user_key)
def add_asset():
    """
    Den ausgewählten Suchtreffer als Asset anlegen (lädt ein Jahr Kurse).
    Existiert es schon, kommt das vorhandene zurück.
    """
    body = parse_body(AssetCreate)
    asset, created = create_asset(body.symbol, body.name)
    return jsonify({
        "id": asset.id,
        "name": asset.name,
        "symbol": asset.symbol,
        "asset_type": asset.asset_type
    }), 201 if created else 200


# ─── POSITIONEN ───────────────────────────────────────────────────────────────

def _rounded(value):
    return round(value, 4) if value is not None else None


@bp.route('/me/positions', methods=['GET'])
def get_positions():
    """
    Alle Positionen des Nutzers mit Menge > 0, inkl. Live-Preis von
    yfinance oder CoinGecko und dem letzten Schlusskurs vor heute in Euro
    (previous_close, für die Tagesänderung; None ohne gespeicherten Kurs).
    """
    positions = UserAsset.query.filter_by(user_id=current_user.id).filter(UserAsset.quantity > 0).all()
    yesterday = date.today() - timedelta(days=1)
    books = user_books(current_user.id)

    result = []
    for position in positions:
        # Asset aus DB holen um Name und Symbol zu bekommen
        asset = db.session.get(Asset, position.asset_id)

        result.append({
            "asset_id": position.asset_id,
            "name": asset.name,
            "symbol": asset.symbol,
            "asset_type": asset.asset_type,
            "quantity": position.quantity,
            "avg_buy_price": position.avg_buy_price,
            # Einstand je Stück der nach FIFO noch offenen Kaufposten
            "buy_price": _rounded(buy_price(books[position.asset_id][0]) if position.asset_id in books else None),
            "bought_at": position.bought_at,
            "status": position.status,
            "current_price": get_current_price(asset, unknown_type_default=position.avg_buy_price),
            "previous_close": _rounded(price_in_eur_on(asset, yesterday)),
        })

    return jsonify(result), 200


@bp.route('/me/positions', methods=['POST'])
def add_position():
    """
    Kauf eines Assets erfassen. Ist das Asset schon im Depot, wird der Kauf
    zur bestehenden Position addiert (neuer Durchschnittspreis) statt eine
    zweite Position anzulegen.
    """
    data = parse_body(PositionCreate)
    get_asset_or_404(data.asset_id)

    record_buy(current_user.id, data.asset_id, data.quantity, data.avg_buy_price,
               datetime.combine(data.bought_at, datetime.min.time()))
    db.session.commit()

    return jsonify({"message": "Position gespeichert"}), 201


@bp.route('/me/positions/<int:asset_id>/buy', methods=['POST'])
def buy(asset_id):
    """Weiteren Kauf zu einer bestehenden Position erfassen."""
    data = parse_body(BuyTrade)
    position = UserAsset.query.filter_by(user_id=current_user.id, asset_id=asset_id).first()
    if not position:
        raise ApiError(404, 'Position nicht gefunden')

    record_buy(current_user.id, asset_id, data.quantity, data.price)
    db.session.commit()

    return jsonify({"message": "Kauf gespeichert"}), 200


@bp.route('/me/positions/<int:asset_id>/sell', methods=['POST'])
def sell(asset_id):
    """
    Verkauf erfassen. Reduziert die Menge - wenn alles verkauft wird,
    wird der Status auf 'sold' gesetzt.
    """
    data = parse_body(SellTrade)

    record_sell(current_user.id, asset_id, data.quantity, data.price)
    db.session.commit()

    return jsonify({"message": "Verkauf gespeichert"}), 200


@bp.route('/me/positions/<int:asset_id>/lots', methods=['GET'])
def get_position_lots(asset_id):
    """
    Offene Kaufposten einer Position nach FIFO (älteste zuerst) mit Einstand
    und Gewinn je Posten. Bei Krypto zusätzlich der Tag, ab dem ein Verkauf
    des Postens steuerfrei wäre.
    """
    asset = get_asset_or_404(asset_id)
    position = UserAsset.query.filter_by(user_id=current_user.id, asset_id=asset_id).first()
    if not position:
        raise ApiError(404, 'Position nicht gefunden')
    price = get_current_price(asset, unknown_type_default=position.avg_buy_price)
    return jsonify({"current_price": _rounded(price),
                    "lots": open_lots(current_user.id, asset_id, price, asset.asset_type)}), 200


@bp.route('/me/realized-gains', methods=['GET'])
def get_realized_gains():
    """
    Realisierte Gewinne eines Jahres (?year=2026, ohne: laufendes Jahr) nach FIFO,
    mit geschätzter Ausschöpfung des Sparerpauschbetrags und dem Krypto-Block.
    """
    year = parse_query(RealizedGainsQuery).year
    return jsonify(realized_overview(current_user.id, year)), 200


@bp.route('/me/asset-transactions', methods=['GET'])
def get_asset_transactions():
    """
    Vollständige Kauf-/Verkaufshistorie über alle Assets, neueste zuerst.
    Enthält Asset-Name und -Symbol, damit das Frontend nicht pro Zeile
    einen zusätzlichen Request braucht.
    """
    transactions = AssetTransaction.query.filter_by(user_id=current_user.id) \
        .order_by(AssetTransaction.date.desc(), AssetTransaction.id.desc()).all()

    result = []
    for transaction in transactions:
        asset = db.session.get(Asset, transaction.asset_id)

        result.append({
            "id": transaction.id,
            "asset_id": transaction.asset_id,
            "asset_name": asset.name if asset else "Unbekannt",
            "asset_symbol": asset.symbol if asset else "-",
            "type": transaction.type,
            "quantity": transaction.quantity,
            "price": transaction.price,
            "total": round(transaction.quantity * transaction.price, 2),
            "date": transaction.date.strftime('%Y-%m-%d')
        })

    return jsonify(result), 200


@bp.route('/me/portfolio/history', methods=['GET'])
def get_portfolio_history():
    """
    Täglicher Portfolio-Wert in Euro für den Wertverlauf-Chart, vom ersten
    Kauf bis heute. Jeder Tag zählt die Stückzahl, die an diesem Tag
    tatsächlich im Depot lag - auch inzwischen verkaufte Positionen.
    """
    return jsonify([
        {"date": day.isoformat(), "value": value}
        for day, value in portfolio_value_series(current_user.id)
    ]), 200


@bp.route('/me/portfolio/performance', methods=['GET'])
def get_portfolio_performance():
    """
    Rendite des Depots ohne Käufe und Verkäufe (zeitgewichtet) neben dem
    Kurs des Vergleichsindex, täglich vom ersten Kauf bis heute. Der
    Browser rechnet beides auf den gewählten Zeitraum um.
    """
    series = performance_series(current_user.id)
    has_benchmark = any(bench is not None for _, _, bench in series)
    return jsonify({
        "benchmark": {"name": BENCHMARK_NAME, "symbol": BENCHMARK_SYMBOL} if has_benchmark else None,
        "points": [
            {"date": day.isoformat(), "portfolio": factor, "benchmark": bench}
            for day, factor, bench in series
        ],
    }), 200


# ─── WATCHLIST ────────────────────────────────────────────────────────────────

@bp.route('/me/watchlist', methods=['POST'])
def add_to_watchlist():
    """Asset zur Watchlist hinzufügen und den aktuellen Preis merken."""
    data = parse_body(WatchlistAdd)
    asset = get_asset_or_404(data.asset_id)

    existing = Watchlist.query.filter_by(user_id=current_user.id, asset_id=asset.id).first()
    if existing:
        return jsonify({"message": "Asset ist bereits auf der Watchlist"}), 200

    # added_at wird automatisch auf aktuelle Zeit gesetzt
    db.session.add(Watchlist(user_id=current_user.id, asset_id=asset.id,
                             price_added=get_current_price(asset)))
    db.session.commit()

    return jsonify({"message": "Zur Watchlist hinzugefügt"}), 201


@bp.route('/me/watchlist', methods=['GET'])
def get_watchlist():
    """
    Alle Assets der eigenen Watchlist mit Name, Symbol und Live-Preis,
    damit das Frontend nicht pro Zeile einen zusätzlichen Request braucht.
    """
    items = Watchlist.query.filter_by(user_id=current_user.id).all()

    result = []
    for item in items:
        asset = db.session.get(Asset, item.asset_id)
        result.append({
            "asset_id": item.asset_id,
            "name": asset.name,
            "symbol": asset.symbol,
            "price_added": item.price_added,
            "current_price": get_current_price(asset),
            "added_at": item.added_at.strftime('%d.%m.%Y') if item.added_at else '-',
            "target_price": item.target_price,
            "target_direction": item.target_direction,
            "target_hit": item.target_hit_at.strftime('%Y-%m-%d') if item.target_hit_at else None,
        })

    return jsonify(result), 200


@bp.route('/me/watchlist/<int:asset_id>/target', methods=['PUT'])
def set_watchlist_target(asset_id):
    """
    Zielkurs setzen, ändern oder entfernen. Ob er von unten oder oben erreicht werden
    soll, ergibt sich aus dem aktuellen Kurs: liegt das Ziel darüber, meldet die
    Kursprüfung (push/alerts.py) das Steigen darüber, sonst das Fallen darunter.
    Ein neues Ziel gilt wieder als nicht erreicht.
    """
    data = parse_body(WatchlistTarget)
    item = Watchlist.query.filter_by(user_id=current_user.id, asset_id=asset_id).first()
    if not item:
        raise ApiError(404, 'Nicht auf der Watchlist')

    if data.target_price is None:
        item.target_price = item.target_direction = item.target_hit_at = None
    else:
        current = get_current_price(db.session.get(Asset, asset_id))
        if current is None:
            raise ApiError(409, 'Für dieses Asset gibt es gerade keinen Kurs, ein Zielkurs ist deshalb nicht möglich.')
        if abs(data.target_price - current) < 0.005:
            raise ApiError(400, 'Der Zielkurs entspricht dem aktuellen Kurs. Bitte einen anderen wählen.')
        item.target_price = data.target_price
        item.target_direction = 'above' if data.target_price > current else 'below'
        item.target_hit_at = None
    db.session.commit()

    return jsonify({"target_price": item.target_price, "target_direction": item.target_direction}), 200


@bp.route('/me/watchlist/<int:asset_id>', methods=['DELETE'])
def delete_from_watchlist(asset_id):
    """Asset von der eigenen Watchlist entfernen."""
    item = Watchlist.query.filter_by(user_id=current_user.id, asset_id=asset_id).first()

    if not item:
        raise ApiError(404, 'Nicht auf der Watchlist')

    db.session.delete(item)
    db.session.commit()

    return jsonify({"message": "Von der Watchlist entfernt"}), 200


# ─── SPARPLÄNE ────────────────────────────────────────────────────────────────

@bp.route('/me/savings-plans', methods=['POST'])
def add_savings_plan():
    """Neuen Sparplan anlegen."""
    data = parse_body(SavingsPlanCreate)
    get_asset_or_404(data.asset_id)

    db.session.add(SavingsPlan(user_id=current_user.id, asset_id=data.asset_id,
                               amount=data.amount, day_of_month=data.day_of_month,
                               via_import=data.via_import))
    db.session.commit()

    return jsonify({"message": "Sparplan erfolgreich angelegt"}), 201


@bp.route('/me/savings-plans', methods=['GET'])
def get_savings_plans():
    """
    Alle aktiven Sparpläne inkl. Asset-Info und ob der Sparplan aktuell
    fällig ist (Tag im Monat erreicht, seit dem letzten Ausführen noch
    nicht in diesem Zyklus gebucht).
    """
    plans = SavingsPlan.query.filter_by(user_id=current_user.id, active=True).all()

    today = datetime.now()
    executed = last_executions(current_user.id, plans)
    result = []

    for plan in plans:
        asset = db.session.get(Asset, plan.asset_id)


        result.append({
            "id": plan.id,
            "asset_id": plan.asset_id,
            "asset_name": asset.name if asset else "Unbekannt",
            "asset_symbol": asset.symbol if asset else "-",
            "amount": plan.amount,
            "day_of_month": plan.day_of_month,
            "last_executed": executed[plan.id].isoformat() if executed[plan.id] else None,
            "via_import": plan.via_import,
            "is_due": plan_is_due(plan, today)
        })

    return jsonify(result), 200


@bp.route('/me/savings-plans/suggestions', methods=['GET'])
def get_savings_plan_suggestions():
    """An regelmäßigen Käufen erkannte Sparpläne. Ausblenden über /me/contracts/suggestions/dismissed."""
    return jsonify(suggest_plans(current_user.id)), 200


@bp.route('/me/savings-plans/<int:plan_id>', methods=['DELETE'])
def delete_savings_plan(plan_id):
    """Eigenen Sparplan löschen."""
    plan = get_own(SavingsPlan, plan_id)

    if not plan:
        raise ApiError(404, 'Sparplan nicht gefunden')

    db.session.delete(plan)
    db.session.commit()

    return jsonify({"message": "Sparplan gelöscht"}), 200


@bp.route('/me/savings-plans/<int:plan_id>/execute', methods=['POST'])
def execute_savings_plan(plan_id):
    """
    Führt einen fälligen Sparplan aus: holt den aktuellen Live-Preis,
    berechnet die Menge aus dem festen Euro-Betrag, verbucht einen ganz
    normalen Kauf und schreibt last_executed fort.
    """
    plan = get_own(SavingsPlan, plan_id)

    if not plan:
        raise ApiError(404, 'Sparplan nicht gefunden')
    if plan.via_import:
        raise ApiError(400, 'Die Käufe dieses Sparplans kommen über den Import')

    asset = db.session.get(Asset, plan.asset_id)
    current_price = get_current_price(asset)

    if not current_price:
        raise ApiError(502, 'Aktueller Preis konnte nicht ermittelt werden')

    quantity = round(plan.amount / current_price, 6)
    record_buy(current_user.id, plan.asset_id, quantity, current_price)

    # Sparplan als ausgeführt markieren
    plan.last_executed = datetime.now()
    db.session.commit()

    return jsonify({
        "message": "Sparplan erfolgreich ausgeführt",
        "quantity": quantity,
        "price": current_price
    }), 200


# ─── DIVIDENDEN ───────────────────────────────────────────────────────────────

@bp.route('/me/dividends', methods=['GET'])
def get_dividends():
    """
    Alle verbuchten Dividenden, neueste zuerst. Enthält Asset-Name und
    -Symbol, damit das Frontend nicht pro Zeile einen zusätzlichen
    Request braucht.
    """
    dividends = Dividend.query.filter_by(user_id=current_user.id) \
        .order_by(Dividend.ex_dividend_date.desc()).all()

    result = []
    for dividend in dividends:
        asset = db.session.get(Asset, dividend.asset_id)

        result.append({
            "id": dividend.id,
            "asset_name": asset.name if asset else "Unbekannt",
            "asset_symbol": asset.symbol if asset else "-",
            "ex_dividend_date": dividend.ex_dividend_date.strftime('%Y-%m-%d'),
            "amount_per_share": dividend.amount_per_share,
            "shares_held": dividend.shares_held,
            "total_amount": dividend.total_amount
        })

    return jsonify(result), 200
