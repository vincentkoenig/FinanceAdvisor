"""
trading/paper.py - Probehandel mit Spielgeld (Phase 10.2). Strikt getrennt vom echten Depot: eigene
Tabellen (PaperAccount, PaperOrder, PaperPosition, PaperTrade), nichts davon fließt in Vermögen,
Steuern oder den Analysten.

Regeln, bewusst einfach und nachvollziehbar:
- Nur Kaufen und Verkaufen gehaltener Stücke, kein Leerverkauf, kein Kredit.
- Konto in Euro. Kurse kommen live von yfinance (market/quotes.py) in der Handelswährung und
  werden zum aktuellen Wechselkurs umgerechnet. Je ausgeführtem Auftrag fällt die Gebühr des Kontos an.
- Market: sofort zum aktuellen Kurs. Limit-Kauf, wenn der Kurs auf oder unter das Limit fällt;
  Limit-Verkauf, wenn er auf oder über das Limit steigt. Stop-Kauf ab dem Stop-Kurs nach oben,
  Stop-Verkauf ab dem Stop-Kurs nach unten. Ausgeführt wird zum dann aktuellen Kurs (wie bei echten
  Stop-Aufträgen kann das schlechter sein als der Stop).
- Stop-Loss und Kursziel einer Position verkaufen alle Stücke, sobald der Kurs sie erreicht.
- Geprüft wird alle 15 Minuten rund um die Uhr (Krypto handelt auch nachts). Damit die Datenbank
  (Neon) dafür nicht jedes Mal aufwacht, merkt sich die Prüfung, ob es überhaupt offene Aufträge oder
  Positionen mit Stop-Loss/Kursziel gibt (_state), und fragt sonst nur nach einer Änderung neu.
- Push bei Ausführung eines wartenden Auftrags, außer in der Ruhezeit (22-8 Uhr).
"""

import logging
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from fintrack.api import ApiError
from fintrack.extensions import db
from fintrack.market import quotes
from fintrack.market.service import latest_fx_rate
from fintrack.models import PaperAccount, PaperOrder, PaperPosition, PaperTrade

logger = logging.getLogger(__name__)

START_BALANCE = 10_000.0
DEFAULT_FEE = 1.0
QUOTE_SECONDS = 60
QUIET_START, QUIET_END = 22, 8
REASON_WORDS = {'limit': 'Limit', 'stop': 'Stop', 'stop_loss': 'Stop-Loss', 'take_profit': 'Kursziel', 'manual': 'Verkauf'}

_quotes = {}
_state = {'watch': None}
_lock = threading.Lock()


def invalidate():
    """Nach jeder Änderung an Aufträgen oder Positionen: die Prüfung liest beim nächsten Mal neu."""
    _state['watch'] = None


def clear_cache():
    _quotes.clear()
    invalidate()


def quote(symbol):
    """(Kurs in Handelswährung, Währung, Euro je Einheit) oder None; 60 Sekunden im Speicher."""
    hit = _quotes.get(symbol)
    if hit and time.monotonic() - hit[0] < QUOTE_SECONDS:
        return hit[1]
    found = quotes.fetch_last_price(symbol)
    if not found:
        return None
    price, currency = found
    rate = latest_fx_rate(currency)
    if rate is None:
        return None
    result = (float(price), currency, float(rate))
    _quotes[symbol] = (time.monotonic(), result)
    return result


def account(user_id):
    """Das Spielgeld-Konto, beim ersten Aufruf mit START_BALANCE angelegt."""
    acc = PaperAccount.query.filter_by(user_id=user_id).first()
    if not acc:
        acc = PaperAccount(user_id=user_id, start_balance=START_BALANCE, cash=START_BALANCE, fee=DEFAULT_FEE)
        db.session.add(acc)
        db.session.commit()
    return acc


def _buy(acc, order, price, currency, rate, now):
    amount = order.quantity * price * rate
    total = amount + acc.fee
    if total > acc.cash + 1e-6:
        return f'Nicht genug Spielgeld: nötig {total:.2f} €, frei {acc.cash:.2f} €'
    position = PaperPosition.query.filter_by(user_id=acc.user_id, symbol=order.symbol).first()
    if position:
        quantity = position.quantity + order.quantity
        position.avg_price = (position.avg_price * position.quantity + price * order.quantity) / quantity
        position.quantity = quantity
        position.cost_eur += total
    else:
        position = PaperPosition(user_id=acc.user_id, symbol=order.symbol, name=order.name, currency=currency,
                                 quantity=order.quantity, avg_price=price, cost_eur=total, opened_at=now, note=order.note)
        db.session.add(position)
    if order.stop_loss is not None:
        position.stop_loss = order.stop_loss
    if order.take_profit is not None:
        position.take_profit = order.take_profit
    acc.cash -= total
    order.amount_eur = amount
    return None


def _sell(acc, order, price, rate, now, reason):
    position = PaperPosition.query.filter_by(user_id=acc.user_id, symbol=order.symbol).first()
    if not position or position.quantity < order.quantity - 1e-9:
        return 'So viele Stücke liegen nicht im Spielgeld-Depot'
    quantity = min(order.quantity, position.quantity)
    amount = quantity * price * rate
    proceeds = amount - acc.fee
    share = quantity / position.quantity
    cost = position.cost_eur * share
    db.session.add(PaperTrade(user_id=acc.user_id, symbol=position.symbol, name=position.name, currency=position.currency,
                              quantity=quantity, entry_price=position.avg_price, exit_price=price, cost_eur=cost,
                              proceeds_eur=proceeds, pnl_eur=proceeds - cost, exit_reason=reason, note=position.note,
                              opened_at=position.opened_at, closed_at=now))
    if quantity >= position.quantity - 1e-9:
        db.session.delete(position)
    else:
        position.quantity -= quantity
        position.cost_eur -= cost
    acc.cash += proceeds
    order.amount_eur = amount
    return None


def execute(acc, order, now=None, reason=None):
    """Führt einen Auftrag zum aktuellen Kurs aus oder lehnt ihn ab. Gibt True zurück, wenn ausgeführt."""
    now = now or datetime.now()
    found = quote(order.symbol)
    if not found:
        if order.order_type == 'market':
            raise ApiError(502, f'Kein aktueller Kurs für {order.symbol}. Bitte später noch einmal versuchen.')
        return False
    price, currency, rate = found
    error = _buy(acc, order, price, currency, rate, now) if order.side == 'buy' \
        else _sell(acc, order, price, rate, now, reason or (order.order_type if order.order_type != 'market' else 'manual'))
    if error:
        if order.order_type == 'market':
            db.session.rollback()
            raise ApiError(400, error)
        order.status, order.reason = 'rejected', error
        return False
    order.status, order.filled_at = 'filled', now
    order.fill_price, order.currency, order.fx_rate, order.fee = price, currency, rate, acc.fee
    order.reason = reason
    return True


def place_order(user_id, data):
    """Neuer Auftrag; Market wird sofort ausgeführt, Limit und Stop warten auf die Prüfung."""
    acc = account(user_id)
    if data.side == 'sell' and not PaperPosition.query.filter_by(user_id=user_id, symbol=data.symbol).first():
        raise ApiError(400, f'{data.symbol} liegt nicht im Spielgeld-Depot')
    order = PaperOrder(user_id=user_id, symbol=data.symbol, name=data.name or data.symbol, side=data.side,
                       order_type=data.order_type, quantity=data.quantity, trigger_price=data.trigger_price,
                       stop_loss=data.stop_loss if data.side == 'buy' else None,
                       take_profit=data.take_profit if data.side == 'buy' else None,
                       note=data.note or None, status='open')
    db.session.add(order)
    if data.order_type == 'market':
        execute(acc, order)
    db.session.commit()
    invalidate()
    return order


def triggered(order, price):
    """Ob ein wartender Auftrag beim Kurs price ausgeführt wird."""
    limit = order.trigger_price
    if order.order_type == 'limit':
        return price <= limit if order.side == 'buy' else price >= limit
    return price >= limit if order.side == 'buy' else price <= limit


def _watch():
    """Symbole mit Arbeit für die Prüfung (aus dem Speicher; nur nach Änderungen neu aus der Datenbank)."""
    if _state['watch'] is None:
        symbols = {row[0] for row in db.session.query(PaperOrder.symbol).filter(PaperOrder.status == 'open')}
        symbols |= {row[0] for row in db.session.query(PaperPosition.symbol).filter(
            db.or_(PaperPosition.stop_loss.isnot(None), PaperPosition.take_profit.isnot(None)))}
        db.session.commit()
        _state['watch'] = symbols
    return _state['watch']


def _notify(user_id, title, body, symbol, now_berlin):
    if QUIET_END <= now_berlin.hour < QUIET_START:
        from fintrack.push.service import send_to_user, vapid_keys
        if vapid_keys():
            send_to_user(user_id, 'trading', title, body, url=f'/app/trading?tab=paper&symbol={symbol}', tag=f'paper-{symbol}')


def check_orders(now=None, now_berlin=None):
    """Eine Prüfung aller wartenden Aufträge und Stop-Loss/Kursziele. Gibt die Zahl der Ausführungen zurück."""
    if not _lock.acquire(blocking=False):
        return 0
    try:
        if not _watch():
            return 0
        now = now or datetime.now()
        now_berlin = now_berlin or datetime.now(ZoneInfo('Europe/Berlin'))
        prices = {}
        for symbol in sorted(_watch()):
            _quotes.pop(symbol, None)  # immer frisch
            found = quote(symbol)
            if found:
                prices[symbol] = found[0]
        done = 0
        for order in PaperOrder.query.filter(PaperOrder.status == 'open').order_by(PaperOrder.id).all():
            price = prices.get(order.symbol)
            if price is None or not triggered(order, price):
                continue
            acc = account(order.user_id)
            if execute(acc, order, now, order.order_type):
                done += 1
                word = 'Kauf' if order.side == 'buy' else 'Verkauf'
                _notify(order.user_id, f'Probehandel: {order.name}', f'{REASON_WORDS[order.order_type]}-{word} ausgeführt.', order.symbol, now_berlin)
            db.session.commit()
        for position in PaperPosition.query.filter(db.or_(PaperPosition.stop_loss.isnot(None), PaperPosition.take_profit.isnot(None))).all():
            price = prices.get(position.symbol)
            if price is None:
                continue
            reason = 'stop_loss' if position.stop_loss is not None and price <= position.stop_loss else \
                'take_profit' if position.take_profit is not None and price >= position.take_profit else None
            if not reason:
                continue
            user_id, name, symbol = position.user_id, position.name, position.symbol
            order = PaperOrder(user_id=user_id, symbol=symbol, name=name, side='sell', order_type='market',
                               quantity=position.quantity, status='open')
            db.session.add(order)
            if execute(account(user_id), order, now, reason):
                done += 1
                _notify(user_id, f'Probehandel: {name}', f'{REASON_WORDS[reason]} erreicht, Position verkauft.', symbol, now_berlin)
            db.session.commit()
        invalidate()
        return done
    finally:
        _lock.release()


def run_paper_orders(flask_app):
    """Für den Scheduler: eine Prüfung im App-Kontext, Fehler nur ins Log."""
    with flask_app.app_context():
        try:
            done = check_orders()
            if done:
                logger.info('Probehandel: %s Aufträge ausgeführt', done)
            return done
        except Exception:
            db.session.rollback()
            logger.exception('Prüfung des Probehandels fehlgeschlagen')
            return None


def stats(trades):
    """Auswertung abgeschlossener Trades: Anzahl, Trefferquote, Ø Gewinn/Verlust, Profitfaktor, Summe."""
    wins = [t.pnl_eur for t in trades if t.pnl_eur > 0]
    losses = [t.pnl_eur for t in trades if t.pnl_eur <= 0]
    return {
        'trades': len(trades),
        'win_rate': round(len(wins) / len(trades) * 100, 1) if trades else None,
        'avg_win': round(sum(wins) / len(wins), 2) if wins else None,
        'avg_loss': round(sum(losses) / len(losses), 2) if losses else None,
        'profit_factor': round(sum(wins) / -sum(losses), 2) if wins and losses and sum(losses) < 0 else None,
        'realized': round(sum(t.pnl_eur for t in trades), 2),
    }


def _order(o):
    return {'id': o.id, 'symbol': o.symbol, 'name': o.name, 'side': o.side, 'order_type': o.order_type,
            'quantity': o.quantity, 'trigger_price': o.trigger_price, 'stop_loss': o.stop_loss,
            'take_profit': o.take_profit, 'note': o.note, 'status': o.status, 'reason': o.reason,
            'currency': o.currency, 'fill_price': o.fill_price, 'amount_eur': o.amount_eur, 'fee': o.fee,
            'created_at': o.created_at.isoformat() if o.created_at else None,
            'filled_at': o.filled_at.isoformat() if o.filled_at else None}


def overview(user_id):
    """Konto mit Live-Bewertung, Positionen, offenen Aufträgen, Verlauf und Auswertung."""
    acc = account(user_id)
    positions = []
    for p in PaperPosition.query.filter_by(user_id=user_id).order_by(PaperPosition.opened_at).all():
        found = quote(p.symbol)
        value = p.quantity * found[0] * found[2] if found else None
        positions.append({'id': p.id, 'symbol': p.symbol, 'name': p.name, 'currency': p.currency, 'quantity': p.quantity,
                          'avg_price': p.avg_price, 'cost_eur': round(p.cost_eur, 2),
                          'price': found[0] if found else None, 'value_eur': round(value, 2) if value is not None else None,
                          'pnl_eur': round(value - p.cost_eur, 2) if value is not None else None,
                          'pnl_pct': round((value / p.cost_eur - 1) * 100, 2) if value is not None and p.cost_eur else None,
                          'stop_loss': p.stop_loss, 'take_profit': p.take_profit, 'note': p.note,
                          'opened_at': p.opened_at.isoformat() if p.opened_at else None})
    invested = sum(p['value_eur'] if p['value_eur'] is not None else p['cost_eur'] for p in positions)
    equity = acc.cash + invested
    trades = PaperTrade.query.filter_by(user_id=user_id).order_by(PaperTrade.closed_at.desc(), PaperTrade.id.desc()).all()
    orders = PaperOrder.query.filter_by(user_id=user_id).order_by(PaperOrder.id.desc()).limit(50).all()
    return {
        'account': {'start_balance': acc.start_balance, 'cash': round(acc.cash, 2), 'fee': acc.fee,
                    'equity': round(equity, 2), 'pnl_eur': round(equity - acc.start_balance, 2),
                    'pnl_pct': round((equity / acc.start_balance - 1) * 100, 2) if acc.start_balance else None,
                    'reset_at': acc.reset_at.isoformat() if acc.reset_at else None},
        'positions': positions,
        'open_orders': [_order(o) for o in orders if o.status == 'open'],
        'history': [_order(o) for o in orders if o.status != 'open'][:30],
        'trades': [{'id': t.id, 'symbol': t.symbol, 'name': t.name, 'quantity': t.quantity, 'entry_price': t.entry_price,
                    'exit_price': t.exit_price, 'currency': t.currency, 'pnl_eur': round(t.pnl_eur, 2),
                    'pnl_pct': round(t.pnl_eur / t.cost_eur * 100, 2) if t.cost_eur else None,
                    'exit_reason': t.exit_reason, 'note': t.note,
                    'opened_at': t.opened_at.isoformat() if t.opened_at else None,
                    'closed_at': t.closed_at.isoformat() if t.closed_at else None} for t in trades[:100]],
        'stats': stats(trades),
    }


def reset(user_id, start_balance, fee):
    """Konto neu starten: alle Aufträge, Positionen und Trades des Probehandels weg, Spielgeld neu."""
    acc = account(user_id)
    for model in (PaperOrder, PaperPosition, PaperTrade):
        model.query.filter_by(user_id=user_id).delete()
    acc.start_balance = acc.cash = start_balance
    acc.fee = fee
    acc.reset_at = datetime.now()
    db.session.commit()
    invalidate()
    return acc
