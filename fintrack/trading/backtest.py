"""
trading/backtest.py - Strategien an alten Kursen testen (Phase 10.4). Rein gerechnet, ohne KI.

Ablauf, bewusst einfach und ohne Blick in die Zukunft:
- Tageskerzen; das Signal entsteht am Schlusskurs eines Tages, gehandelt wird zur Eröffnung des
  nächsten Handelstags. Immer ganz investiert oder ganz in Cash, nur Kauf (kein Leerverkauf).
- Startkapital 10.000 €, je Kauf und Verkauf eine prozentuale Gebühr (Standard 0,1 %).
- Zum Vergleich Kaufen und Halten: am ersten Tag des Zeitraums gekauft, nie verkauft.
- Die Kennzahlen (Durchschnitte, RSI, Hochs) bekommen bis zu 400 Tage Vorlauf vor dem Zeitraum,
  damit eine Strategie am ersten Tag schon rechnen kann.

Strategien (Parameter mit Standardwert):
- analyst: "Trend + Rücksetzer" wie der Analyst. Kauf, wenn der Kurs über der steigenden
  200-Tage-Linie liegt und der RSI unter rsi_entry (40) fällt. Verkauf bei Trendbruch (Schluss
  break_pct (3) % unter der 200-Tage-Linie) oder Überhitzung (RSI über rsi_exit, 75).
- cross: Kauf, wenn die fast- (50) die slow-Tage-Linie (200) von unten kreuzt (Golden Cross),
  Verkauf beim Kreuz nach unten (Death Cross).
- rsi: Kauf unter RSI low (30), Verkauf über RSI high (70).
- breakout: Kauf beim Schluss über dem Hoch der letzten lookback (252) Tage, Verkauf, wenn der
  Schluss trail (10) % unter das höchste Schlusskurs seit dem Kauf fällt (Nachlauf-Stopp).

Ein Backtest zeigt nur, wie eine Regel in der Vergangenheit funktioniert hätte.
"""

from datetime import date, timedelta

STRATEGIES = {
    'analyst': {'rsi_entry': 40, 'rsi_exit': 75, 'break_pct': 3},
    'cross': {'fast': 50, 'slow': 200},
    'rsi': {'low': 30, 'high': 70},
    'breakout': {'lookback': 252, 'trail': 10},
}
LIMITS = {
    'rsi_entry': (5, 60), 'rsi_exit': (50, 95), 'break_pct': (0, 20), 'fast': (5, 100), 'slow': (20, 300),
    'low': (5, 50), 'high': (50, 95), 'lookback': (20, 400), 'trail': (2, 40),
}
CAPITAL = 10_000.0
WARMUP_DAYS = 400


def sma_series(values, days):
    out, total = [], 0.0
    for i, v in enumerate(values):
        total += v
        if i >= days:
            total -= values[i - days]
        out.append(total / days if i >= days - 1 else None)
    return out


def rsi_series(values, days=14):
    out = [None] * len(values)
    if len(values) <= days:
        return out
    changes = [b - a for a, b in zip(values, values[1:])]
    gain = sum(max(c, 0) for c in changes[:days]) / days
    loss = sum(max(-c, 0) for c in changes[:days]) / days
    value = lambda: 100.0 if loss == 0 else 100 - 100 / (1 + gain / loss)  # noqa: E731
    out[days] = value()
    for i, c in enumerate(changes[days:], start=days + 1):
        gain = (gain * (days - 1) + max(c, 0)) / days
        loss = (loss * (days - 1) + max(-c, 0)) / days
        out[i] = value()
    return out


def params_for(strategy, given):
    """Standardwerte, überschrieben durch die übergebenen, auf sinnvolle Grenzen beschnitten."""
    result = dict(STRATEGIES[strategy])
    for key, value in (given or {}).items():
        if key in result and isinstance(value, (int, float)):
            low, high = LIMITS[key]
            result[key] = max(low, min(high, value))
    if strategy == 'cross' and result['fast'] >= result['slow']:
        result['fast'] = max(5, result['slow'] // 4)
    return result


def _signals(strategy, p, rows):
    """Funktion (Index, investiert, Höchstkurs seit Kauf) -> 'buy', 'sell' oder None, am Schluss dieses Tages."""
    closes = [r[4] for r in rows]
    highs = [r[2] for r in rows]
    if strategy == 'analyst':
        sma200, rsi = sma_series(closes, 200), rsi_series(closes)

        def decide(i, invested, _peak):
            if sma200[i] is None or rsi[i] is None or i < 20 or sma200[i - 20] is None:
                return None
            if not invested:
                return 'buy' if closes[i] > sma200[i] and sma200[i] > sma200[i - 20] and rsi[i] < p['rsi_entry'] else None
            return 'sell' if closes[i] < sma200[i] * (1 - p['break_pct'] / 100) or rsi[i] > p['rsi_exit'] else None
        return decide
    if strategy == 'cross':
        fast, slow = sma_series(closes, int(p['fast'])), sma_series(closes, int(p['slow']))

        def decide(i, invested, _peak):
            if i == 0 or None in (fast[i], slow[i], fast[i - 1], slow[i - 1]):
                return None
            if not invested and fast[i - 1] <= slow[i - 1] and fast[i] > slow[i]:
                return 'buy'
            if invested and fast[i - 1] >= slow[i - 1] and fast[i] < slow[i]:
                return 'sell'
            return None
        return decide
    if strategy == 'rsi':
        rsi = rsi_series(closes)

        def decide(i, invested, _peak):
            if rsi[i] is None:
                return None
            if not invested:
                return 'buy' if rsi[i] < p['low'] else None
            return 'sell' if rsi[i] > p['high'] else None
        return decide
    lookback = int(p['lookback'])

    def decide(i, invested, peak):
        if not invested:
            return 'buy' if i >= lookback and closes[i] > max(highs[i - lookback:i]) else None
        return 'sell' if closes[i] < peak * (1 - p['trail'] / 100) else None
    return decide


def _max_drawdown(values):
    peak, worst = 0.0, 0.0
    for v in values:
        peak = max(peak, v)
        if peak:
            worst = min(worst, v / peak - 1)
    return round(worst * 100, 2)


def run(rows, strategy, params=None, first_day=None, fee_pct=0.1, capital=CAPITAL):
    """
    rows: [(Tag, Eröffnung, Hoch, Tief, Schluss)] älteste zuerst, inklusive Vorlauf. first_day: erster
    Tag des Testzeitraums (davor nur Vorlauf). Gibt Trades, Verlauf und Kennzahlen zurück.
    """
    p = params_for(strategy, params)
    start = next((i for i, r in enumerate(rows) if first_day is None or r[0] >= first_day), len(rows))
    if len(rows) - start < 2:
        raise ValueError('Zu wenig Kurse im gewählten Zeitraum')
    decide = _signals(strategy, p, rows)
    fee = fee_pct / 100
    cash, shares, peak, entry = capital, 0.0, 0.0, None
    trades, curve = [], []
    pending = None
    hold_shares = capital * (1 - fee) / rows[start][1]

    for i in range(start, len(rows)):
        day, open_, _high, _low, close = rows[i][:5]
        if pending == 'buy' and shares == 0:
            shares = cash * (1 - fee) / open_
            entry = {'entry_date': day.isoformat(), 'entry_price': round(open_, 6), 'cost': cash}
            cash, peak = 0.0, open_
        elif pending == 'sell' and shares > 0:
            proceeds = shares * open_ * (1 - fee)
            trades.append({**{k: v for k, v in entry.items() if k != 'cost'}, 'exit_date': day.isoformat(),
                           'exit_price': round(open_, 6), 'return_pct': round((proceeds / entry['cost'] - 1) * 100, 2),
                           'days': (day - date.fromisoformat(entry['entry_date'])).days})
            cash, shares, entry = proceeds, 0.0, None
        pending = None
        if shares > 0:
            peak = max(peak, close)
        equity = cash + shares * close
        curve.append({'date': day.isoformat(), 'equity': round(equity, 2), 'buy_hold': round(hold_shares * close, 2),
                      'invested': shares > 0})
        if i < len(rows) - 1:
            pending = decide(i, shares > 0, peak)

    open_trade = None
    if shares > 0:
        last = rows[-1]
        open_trade = {**{k: v for k, v in entry.items() if k != 'cost'}, 'current_price': round(last[4], 6),
                      'return_pct': round((shares * last[4] * (1 - fee) / entry['cost'] - 1) * 100, 2)}
    finals = [t['return_pct'] for t in trades]
    equity_values = [c['equity'] for c in curve]
    hold_values = [c['buy_hold'] for c in curve]
    return {
        'strategy': strategy,
        'params': p,
        'trades': trades,
        'open_trade': open_trade,
        'curve': curve,
        'stats': {
            'start': curve[0]['date'], 'end': curve[-1]['date'],
            'final_equity': equity_values[-1],
            'return_pct': round((equity_values[-1] / capital - 1) * 100, 2),
            'buy_hold_return_pct': round((hold_values[-1] / capital - 1) * 100, 2),
            'max_drawdown_pct': _max_drawdown(equity_values),
            'buy_hold_max_drawdown_pct': _max_drawdown(hold_values),
            'trades': len(trades),
            'win_rate': round(sum(1 for r in finals if r > 0) / len(finals) * 100, 1) if finals else None,
            'avg_trade_pct': round(sum(finals) / len(finals), 2) if finals else None,
            'exposure_pct': round(sum(1 for c in curve if c['invested']) / len(curve) * 100, 1),
        },
    }


def period_start(today, years):
    return today - timedelta(days=int(years * 365.25))
