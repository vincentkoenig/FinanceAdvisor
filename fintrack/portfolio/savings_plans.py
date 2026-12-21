"""
portfolio/savings_plans.py - Wann ein Sparplan fällig ist. Gebraucht von der
Portfolio-Seite (portfolio/routes.py) und den Push-Meldungen (push/notify.py).

Dazu Sparpläne, die beim Broker laufen: suggest_plans erkennt sie an regelmäßigen Käufen in
gleicher Höhe. Übernommen (via_import) kommen ihre Käufe weiter nur über den Import; FinTrack
bucht nichts selbst, sonst stünde jeder Kauf doppelt im Depot.
"""

from collections import defaultdict
from datetime import datetime

from fintrack.models import Asset, AssetTransaction, ContractSuggestionDismissal, SavingsPlan

# Abstand zweier Käufe eines monatlichen Sparplans (Wochenenden und Feiertage verschieben ihn)
GAP = (25, 37)
MIN_BUYS = 3
# So viel darf der Kaufbetrag vom Sparbetrag abweichen (Rundung der Stückzahl)
TOLERANCE = 0.015
# Liegt der letzte Kauf so viele Tage vor dem neuesten Umsatz im Depot, läuft der Sparplan nicht mehr
MAX_SILENCE = 45


def due_date_this_month(plan, today):
    """Fälligkeitstag im Monat von today; Tage über 28 gelten als 28., damit es ihn jeden Monat gibt."""
    return datetime(today.year, today.month, min(plan.day_of_month, 28))


def is_due(plan, today):
    """
    Fällig, wenn der Tag im Monat erreicht ist und der Sparplan in diesem Monat
    noch nicht ausgeführt wurde. today ist ein datetime.
    """
    if plan.via_import:
        return False
    due = due_date_this_month(plan, today)
    return today >= due and (plan.last_executed is None or plan.last_executed < due)


def _same_amount(a, b):
    return abs(a - b) <= max(a, b) * TOLERANCE


def _buys(user_id):
    """Käufe je Asset als [(Tag, Betrag)], älteste zuerst."""
    result = defaultdict(list)
    for t in AssetTransaction.query.filter_by(user_id=user_id, type='buy').order_by(AssetTransaction.date).all():
        result[t.asset_id].append((t.date.date(), t.quantity * t.price))
    return result


def last_execution(plan, buys):
    """Letzter Kauf, der zu einem beim Broker laufenden Sparplan passt."""
    days = [day for day, amount in buys.get(plan.asset_id, []) if _same_amount(amount, plan.amount)]
    return days[-1] if days else None


def last_executions(user_id, plans):
    """Tag der letzten Ausführung je Sparplan (id -> date oder None)."""
    buys = _buys(user_id) if any(p.via_import for p in plans) else {}
    return {p.id: last_execution(p, buys) if p.via_import else p.last_executed and p.last_executed.date() for p in plans}


def _streak(buys):
    """Die jüngste ununterbrochene Folge monatlicher Käufe in gleicher Höhe, neueste zuerst."""
    streak = [buys[-1]]
    for day, amount in reversed(buys[:-1]):
        gap = (streak[-1][0] - day).days
        if gap < GAP[0] or not _same_amount(amount, streak[0][1]):
            continue  # ein zusätzlicher Einzelkauf unterbricht den Sparplan nicht
        if gap > GAP[1]:
            break
        streak.append((day, amount))
    return streak


def suggest_plans(user_id):
    """Sparpläne, die an den importierten Käufen zu erkennen und noch nicht angelegt sind."""
    known = {p.asset_id for p in SavingsPlan.query.filter_by(user_id=user_id, active=True).all()}
    dismissed = {d.key for d in ContractSuggestionDismissal.query.filter_by(user_id=user_id).all()}
    newest = AssetTransaction.query.filter_by(user_id=user_id).order_by(AssetTransaction.date.desc()).first()
    result = []
    for asset_id, buys in _buys(user_id).items():
        if asset_id in known or len(buys) < MIN_BUYS:
            continue
        streak = _streak(buys)
        if len(streak) < MIN_BUYS or (newest.date.date() - streak[0][0]).days > MAX_SILENCE:
            continue
        asset = Asset.query.filter_by(id=asset_id).first()
        # Klein geschrieben, so legt der Server ausgeblendete Schlüssel ab
        key = f'plan:{asset.symbol}'.lower()
        if key in dismissed:
            continue
        amount = streak[0][1]
        whole = round(amount)
        result.append({
            "key": key, "asset_id": asset_id, "asset_name": asset.name, "asset_symbol": asset.symbol,
            "amount": float(whole) if whole and _same_amount(whole, amount) else round(amount, 2),
            # Der früheste Tag: später liegt ein Kauf nur, wenn der Termin auf ein Wochenende fiel
            "day_of_month": min(min(day.day for day, _ in streak), 28),
            "count": len(streak), "last_date": streak[0][0].isoformat(),
        })
    return sorted(result, key=lambda s: s['asset_name'])
