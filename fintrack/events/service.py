"""
events/service.py - Termine rund um Depot und Watchlist:

- Quartalszahlen und Ex-Dividenden-Tag jeder Einzelaktie, die jemand im Depot oder auf der
  Watchlist hat (yfinance, market/yahoo.py). ETFs, Krypto und Rohstoffe haben keine.
- Zinsentscheide von Fed und EZB (events/sources.py), für alle Nutzer gleich.

Geholt wird im täglichen Lauf (jobs.py, 22:30 Uhr, nach den Kursen). Ist noch nie etwas
geholt worden (frisch nach dem Einspielen) oder liegt der letzte Abruf über 36 Stunden zurück,
stößt die Abfrage der Termine (events/routes.py) einen Abruf im Hintergrund an.

Gelesen wird über upcoming(): eine sortierte Liste ab heute. Die Push-Meldung
"Quartalszahlen morgen" (push/notify.py) und der Analyst (analyst/service.py) nutzen
next_earnings().
"""

import logging
from datetime import datetime, timedelta

from fintrack.extensions import db
from fintrack.market import yahoo
from fintrack.events import sources
from fintrack.models import Asset, AssetEvent, MarketEvent, UserAsset, Watchlist

logger = logging.getLogger(__name__)

ASSET_KINDS = ('earnings', 'ex_dividend')
# Nur Einzelaktien haben Quartalszahlen; bei Werten ohne Typ wird es versucht
CALENDAR_TYPES = ('stock', None, 'other')
STALE_AFTER = timedelta(hours=36)
# So oft höchstens ein Abruf, den die Abfrage anstößt (falls er nichts findet)
RETRY_AFTER = timedelta(hours=6)
_state = {'last_attempt': None}


def _watched_assets():
    """Alle Assets, die irgendein Nutzer im Depot oder auf der Watchlist hat."""
    held = db.session.query(UserAsset.asset_id).filter(UserAsset.quantity > 0)
    watched = db.session.query(Watchlist.asset_id)
    ids = {row[0] for row in held} | {row[0] for row in watched}
    if not ids:
        return []
    return Asset.query.filter(Asset.id.in_(ids)).all()


def refresh_asset_events(today):
    """
    Nächste Quartalszahlen und Ex-Dividenden-Tag für alle beobachteten Einzelaktien. Ein Termin,
    den Yahoo nicht mehr nennt oder der vorbei ist, wird gelöscht. Gibt die Anzahl der Termine zurück.
    """
    now = datetime.now()
    count = 0
    for asset in _watched_assets():
        if asset.asset_type not in CALENDAR_TYPES:
            continue
        found = yahoo.fetch_calendar(asset.symbol)
        existing = {event.kind: event for event in AssetEvent.query.filter_by(asset_id=asset.id)}
        for kind in ASSET_KINDS:
            day = found.get(kind)
            event = existing.get(kind)
            if not day or day < today:
                if event:
                    db.session.delete(event)
                continue
            if not event:
                event = AssetEvent(asset_id=asset.id, kind=kind)
                db.session.add(event)
            event.date = day
            event.eps_estimate = found.get('eps_estimate') if kind == 'earnings' else None
            event.updated_at = now
            count += 1
        db.session.commit()
    return count


def refresh_market_events():
    """
    Zinsentscheide neu einlesen. Für jede Notenbank, deren Seite lesbar war, ersetzt die neue
    Liste die gespeicherte (auch vergangene Tage bleiben als Verlauf stehen). Gibt die Anzahl je Bank zurück.
    """
    now = datetime.now()
    found = sources.fetch_central_banks()
    for kind, days in found.items():
        MarketEvent.query.filter(MarketEvent.kind == kind, MarketEvent.date.notin_(days)).delete(synchronize_session=False)
        known = {row.date for row in MarketEvent.query.filter_by(kind=kind)}
        for day in days:
            if day not in known:
                db.session.add(MarketEvent(kind=kind, date=day, updated_at=now))
        MarketEvent.query.filter_by(kind=kind).update({'updated_at': now}, synchronize_session=False)
        db.session.commit()
    return {kind: len(days) for kind, days in found.items()}


def refresh_all(today):
    """Der Schritt im täglichen Lauf. Eine Quelle, die scheitert, hält die andere nicht auf."""
    _state['last_attempt'] = datetime.now()
    result = {}
    try:
        result['assets'] = refresh_asset_events(today)
    except Exception as error:
        db.session.rollback()
        logger.exception('Termine der Aktien nicht aktualisiert')
        result['assets'] = {'error': str(error)}
    try:
        result['central_banks'] = refresh_market_events()
    except Exception as error:
        db.session.rollback()
        logger.exception('Zinsentscheide nicht aktualisiert')
        result['central_banks'] = {'error': str(error)}
    return result


def needs_refresh(now=None):
    """Ob die Abfrage einen Abruf anstoßen soll: noch nie geholt oder zu alt, und nicht gerade erst versucht."""
    now = now or datetime.now()
    last_attempt = _state['last_attempt']
    if last_attempt and now - last_attempt < RETRY_AFTER:
        return False
    newest = max(filter(None, (db.session.query(db.func.max(AssetEvent.updated_at)).scalar(),
                               db.session.query(db.func.max(MarketEvent.updated_at)).scalar())), default=None)
    return newest is None or now - newest > STALE_AFTER


def mark_attempt(now=None):
    _state['last_attempt'] = now or datetime.now()


def _user_assets(user_id):
    """asset_id -> (Asset, 'position' oder 'watchlist') für Depot (vorrangig) und Watchlist eines Nutzers."""
    result = {}
    for _, asset in db.session.query(Watchlist, Asset).join(Asset, Asset.id == Watchlist.asset_id) \
            .filter(Watchlist.user_id == user_id):
        result[asset.id] = (asset, 'watchlist')
    for _, asset in db.session.query(UserAsset, Asset).join(Asset, Asset.id == UserAsset.asset_id) \
            .filter(UserAsset.user_id == user_id, UserAsset.quantity > 0):
        result[asset.id] = (asset, 'position')
    return result


def upcoming(user_id, today, days=60):
    """
    Termine von heute bis heute + days, sortiert nach Tag (Notenbanken vor Aktien am selben Tag):
    [{date, kind, asset_id, name, symbol, holding, eps_estimate}]. Bei Notenbanken sind
    asset_id, symbol und holding None und name 'Fed' bzw. 'EZB'.
    """
    until = today + timedelta(days=days)
    events = []
    for event in MarketEvent.query.filter(MarketEvent.date >= today, MarketEvent.date <= until):
        events.append({'date': event.date.isoformat(), 'kind': event.kind, 'asset_id': None,
                       'name': 'Fed' if event.kind == 'fed' else 'EZB', 'symbol': None,
                       'holding': None, 'eps_estimate': None})
    assets = _user_assets(user_id)
    if assets:
        for event in AssetEvent.query.filter(AssetEvent.asset_id.in_(assets), AssetEvent.date >= today,
                                             AssetEvent.date <= until):
            asset, holding = assets[event.asset_id]
            events.append({'date': event.date.isoformat(), 'kind': event.kind, 'asset_id': asset.id,
                           'name': asset.name, 'symbol': asset.symbol, 'holding': holding,
                           'eps_estimate': event.eps_estimate})
    order = {'fed': 0, 'ecb': 1, 'earnings': 2, 'ex_dividend': 3}
    return sorted(events, key=lambda e: (e['date'], order[e['kind']], e['name']))


def next_earnings(asset_id, today):
    """Tag der nächsten Quartalszahlen eines Werts ab heute, oder None."""
    event = AssetEvent.query.filter_by(asset_id=asset_id, kind='earnings').first()
    return event.date if event and event.date >= today else None


def earnings_between(user_id, first, last):
    """(Asset, Tag) für Quartalszahlen von Werten aus Depot und Watchlist eines Nutzers im Zeitraum."""
    assets = _user_assets(user_id)
    if not assets:
        return []
    rows = AssetEvent.query.filter(AssetEvent.asset_id.in_(assets), AssetEvent.kind == 'earnings',
                                   AssetEvent.date >= first, AssetEvent.date <= last).all()
    return [(assets[row.asset_id][0], row.date) for row in rows]
