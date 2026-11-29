"""
test_backtest.py - Strategien an alten Kursen (trading/backtest.py): Handel am nächsten Morgen,
Gebühren, Kaufen-und-Halten zum Vergleich, die vier Strategien und die Grenzen der Parameter.
"""

from datetime import date, timedelta

import pytest

from fintrack.trading import backtest

START = date(2020, 1, 1)


def rows_from(closes, opens=None):
    opens = opens or closes
    return [(START + timedelta(days=i), opens[i], max(opens[i], c) + 1, min(opens[i], c) - 1, c) for i, c in enumerate(closes)]


class TestEngine:

    def test_trades_next_open_with_fees(self):
        # RSI-Strategie: erst fallen (RSI < 30), dann steigen (RSI > 70)
        closes = [100 - i for i in range(20)] + [80 + i * 2 for i in range(25)]
        opens = [c + 0.5 for c in closes]
        result = backtest.run(rows_from(closes, opens), 'rsi', fee_pct=0.1)

        trade = result['trades'][0]
        buy_day = date.fromisoformat(trade['entry_date'])
        signal_index = (buy_day - START).days - 1
        assert backtest.rsi_series(closes)[signal_index] < 30          # Signal am Vortag
        assert trade['entry_price'] == opens[signal_index + 1]          # gekauft zur Eröffnung
        expected = (trade['exit_price'] * 0.999 * 0.999 / trade['entry_price'] - 1) * 100
        assert trade['return_pct'] == pytest.approx(expected, abs=0.01)
        assert result['stats']['trades'] == 1 and result['stats']['win_rate'] == 100.0

    def test_buy_and_hold_and_drawdown(self):
        closes = [100, 120, 60, 90, 150]
        result = backtest.run(rows_from(closes), 'rsi')
        stats = result['stats']
        assert stats['buy_hold_return_pct'] == pytest.approx((150 / 100 * 0.999 - 1) * 100, abs=0.01)
        assert stats['buy_hold_max_drawdown_pct'] == -50.0
        assert stats['return_pct'] == 0.0 and stats['exposure_pct'] == 0.0  # nie gekauft

    def test_warmup_is_not_traded(self):
        closes = [100 + i for i in range(300)]
        first = START + timedelta(days=250)
        result = backtest.run(rows_from(closes), 'breakout', {'lookback': 20}, first_day=first)
        assert result['curve'][0]['date'] == first.isoformat()
        assert all(date.fromisoformat(t['entry_date']) > first for t in result['trades'] + ([result['open_trade']] if result['open_trade'] else []))

    def test_too_short(self):
        with pytest.raises(ValueError):
            backtest.run(rows_from([100]), 'rsi')


class TestStrategies:

    def test_breakout_with_trailing_stop(self):
        closes = [100] * 30 + [103 + i * 3 for i in range(20)] + [160 - i * 5 for i in range(10)]
        result = backtest.run(rows_from(closes), 'breakout', {'lookback': 20, 'trail': 10})
        trade = result['trades'][0]
        assert trade['entry_date'] == (START + timedelta(days=31)).isoformat()
        assert trade['exit_price'] < 160 * 0.9

    def test_golden_and_death_cross(self):
        closes = [100 - i * 0.5 for i in range(60)] + [70 + i * 2 for i in range(40)] + [150 - i * 3 for i in range(40)]
        result = backtest.run(rows_from(closes), 'cross', {'fast': 5, 'slow': 20})
        assert result['stats']['trades'] >= 1
        assert result['trades'][0]['entry_date'] < result['trades'][0]['exit_date']

    def test_analyst_needs_rising_trend(self):
        falling = [300 - i for i in range(260)]
        assert backtest.run(rows_from(falling), 'analyst')['stats']['trades'] == 0
        rising = [100 + i * 0.5 for i in range(240)] + [220 - i * 2 for i in range(6)] + [210 + i for i in range(40)]
        result = backtest.run(rows_from(rising), 'analyst')
        assert result['trades'] or result['open_trade']

    def test_params_are_limited(self):
        assert backtest.params_for('rsi', {'low': -5, 'high': 300, 'x': 1}) == {'low': 5, 'high': 95}
        assert backtest.params_for('cross', {'fast': 80, 'slow': 50}) == {'fast': 12, 'slow': 50}
