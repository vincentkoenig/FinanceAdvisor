"""
test_screener.py - Screener (Phase 10.3): Kennzahlen aus Tageskursen (screener/service.py), der
nächtliche Scan mit Krypto-Filter und Zahlenterminen, die Listen der Indizes und die Abfrage
/api/v1/me/trading/screener.
"""

from datetime import date, datetime, timedelta

import pytest

from fintrack.models import ScreenerRow
from fintrack.screener import service, sources

TODAY = date(2026, 11, 27)


def history(days, start=100.0, step=0.5, volume=1000, last_volume=None):
    first = TODAY - timedelta(days=days - 1)
    rows = [(first + timedelta(days=i), start + i * step - 0.2, start + i * step + 1, start + i * step - 1,
             start + i * step, volume) for i in range(days)]
    if last_volume is not None:
        day, o, h, l, c, _ = rows[-1]
        rows[-1] = (day, o, h, l, c, last_volume)
    return rows


class TestMetrics:

    def test_uptrend(self):
        m = service.metrics(history(300, last_volume=3000))
        assert m['price'] == pytest.approx(100 + 299 * 0.5)
        assert m['change_1d'] == pytest.approx((249.5 / 249 - 1) * 100, abs=0.01)
        assert m['high_52w'] == pytest.approx(250.5) and m['from_high_pct'] == pytest.approx((249.5 / 250.5 - 1) * 100, abs=0.01)
        assert m['rsi14'] == 100.0 and m['sma200_rising'] is True
        assert m['rel_volume'] == 3.0 and m['cross'] is None
        assert m['as_of'] == TODAY

    def test_golden_cross(self):
        rows = history(250, start=300, step=-1.0)
        # Erst lange fallend, dann steiler Anstieg: die 50-Tage-Linie kreuzt die 200-Tage-Linie nach oben
        rising = [(rows[-1][0] + timedelta(days=i + 1), 60 + i * 4, 62 + i * 4, 58 + i * 4, 60 + i * 4, 1000) for i in range(60)]
        closes_rows = rows + rising
        crosses = [service.metrics(closes_rows[:n])['cross'] for n in range(260, len(closes_rows) + 1)]
        assert 'golden' in crosses

    def test_too_short(self):
        assert service.metrics(history(1)) is None
        short = service.metrics(history(30))
        assert short['sma200'] is None and short['cross'] is None and short['change_1y'] is None


class TestSources:

    def test_index_lists(self):
        lists = sources.index_universes()
        assert {k: len(v) for k, v in lists.items()} == {'dax': 40, 'mdax': 50, 'sp500': 503, 'ndx': 101}
        assert ('SAP.DE', 'SAP') in lists['dax'] and any(s == 'BRK-B' for s, _ in lists['sp500'])

    def test_coins_without_stablecoins(self, monkeypatch):
        class Response:
            @staticmethod
            def raise_for_status():
                pass

            @staticmethod
            def json():
                return [{'symbol': 'btc', 'name': 'Bitcoin'}, {'symbol': 'usdt', 'name': 'Tether'},
                        {'symbol': 'steth', 'name': 'Lido Staked Ether'}, {'symbol': 'wbtc', 'name': 'Wrapped Bitcoin'},
                        {'symbol': 'eth', 'name': 'Ethereum'}, {'symbol': 'usde', 'name': 'Ethena USDe'},
                        {'symbol': 'gho', 'name': 'GHO'}, {'symbol': 'usd1', 'name': 'Global Dollar'}]

        monkeypatch.setattr(sources.requests, 'get', lambda *a, **k: Response())
        assert sources.crypto_universe() == [('BTC-USD', 'Bitcoin'), ('ETH-USD', 'Ethereum')]

    def test_fallback_when_coingecko_is_down(self):
        coins = sources.crypto_universe()  # requests ist in Tests ohne Netz
        assert coins[0] == ('BTC-USD', 'Bitcoin') and len(coins) == len(sources.FALLBACK_CRYPTO)


@pytest.fixture
def fake_sources(monkeypatch):
    monkeypatch.setattr(sources, 'index_universes', lambda: {'dax': [('SAP.DE', 'SAP'), ('ALV.DE', 'Allianz')],
                                                            'mdax': [], 'sp500': [('AAPL', 'Apple')], 'ndx': [('AAPL', 'Apple')]})
    monkeypatch.setattr(sources, 'crypto_universe', lambda: [('BTC-USD', 'Bitcoin')])
    data = {'SAP.DE': history(300), 'AAPL': history(300, start=150), 'BTC-USD': history(300, start=50000, step=-10)}
    monkeypatch.setattr(sources, 'download_history', lambda symbols: {s: data[s] for s in symbols if s in data})
    monkeypatch.setattr(sources, 'us_earnings', lambda today: {'AAPL': today + timedelta(days=3)})
    monkeypatch.setattr(sources, 'stock_earnings', lambda symbols: {'SAP.DE': TODAY - timedelta(days=5)})
    return data


class TestScan:

    def test_scan_stores_rows_per_universe(self, app, fake_sources):
        summary = service.scan(TODAY)

        assert summary == {'dax': 1, 'mdax': 0, 'sp500': 1, 'ndx': 1, 'crypto': 1}
        apple = ScreenerRow.query.filter_by(universe='ndx', symbol='AAPL').one()
        assert apple.currency == 'USD' and apple.earnings_date == TODAY + timedelta(days=3)
        sap = ScreenerRow.query.filter_by(universe='dax', symbol='SAP.DE').one()
        assert sap.currency == 'EUR' and sap.earnings_date is None  # vergangene Termine fallen weg
        assert ScreenerRow.query.filter_by(universe='crypto').one().change_1m < 0

    def test_rescan_updates_and_removes(self, app, fake_sources, monkeypatch):
        service.scan(TODAY)
        monkeypatch.setattr(sources, 'index_universes', lambda: {'dax': [('ALV.DE', 'Allianz')], 'mdax': [], 'sp500': [], 'ndx': []})
        fake_sources['ALV.DE'] = history(300, start=300)

        service.scan(TODAY)

        assert [r.symbol for r in ScreenerRow.query.filter_by(universe='dax')] == ['ALV.DE']
        assert ScreenerRow.query.filter_by(universe='sp500').count() == 1  # ohne Daten bleibt der alte Stand

    def test_route(self, app, fake_sources, make_user, login_client):
        service.scan(TODAY)
        make_user('a@test.com')
        data = login_client('a@test.com').get('/api/v1/me/trading/screener?universe=ndx').get_json()

        assert data['as_of'] == TODAY.isoformat() and data['refreshing'] is False
        row = data['rows'][0]
        assert row['symbol'] == 'AAPL' and row['earnings_date'] == (TODAY + timedelta(days=3)).isoformat()
        assert set(row) >= {'price', 'change_1d', 'rsi14', 'from_high_pct', 'rel_volume', 'cross', 'sma200_rising'}

    def test_route_starts_scan_when_empty(self, app, make_user, login_client, monkeypatch):
        import fintrack.jobs as jobs
        started = []
        monkeypatch.setattr(jobs, 'start_job', lambda app, name: started.append(name) or True)
        service._state['last_attempt'] = None
        make_user('a@test.com')
        client = login_client('a@test.com')

        assert client.get('/api/v1/me/trading/screener').get_json()['refreshing'] is True
        assert client.get('/api/v1/me/trading/screener').get_json()['refreshing'] is False
        assert started == ['screener']
        assert client.get('/api/v1/me/trading/screener?universe=xyz').status_code == 400

    def test_needs_refresh(self, app):
        now = datetime(2026, 11, 28, 12, 0)
        service._state['last_attempt'] = None
        assert service.needs_refresh(now)
        row = ScreenerRow(universe='dax', symbol='X', name='X', price=1, as_of=TODAY, updated_at=now - timedelta(hours=1))
        from fintrack.extensions import db
        db.session.add(row)
        db.session.commit()
        assert not service.needs_refresh(now)
        assert service.needs_refresh(now + timedelta(hours=40))
