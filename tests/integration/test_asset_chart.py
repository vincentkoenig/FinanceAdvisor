"""
test_asset_chart.py - Kurs-Chart eines Werts (portfolio/chart.py, GET /api/v1/me/assets/<id>/chart):
Kerzen in Euro mit 50-/200-Tage-Linie und RSI, Käufe/Verkäufe, Analyst, Zahlentermin, Zugriff.
"""

from datetime import date, datetime, timedelta
from unittest.mock import patch

import pytest

from fintrack.extensions import db
from fintrack.models import AnalystSignal, Asset, AssetEvent, AssetTransaction, FxRate, UserAsset, Watchlist
from fintrack.portfolio import chart

TODAY = date(2026, 11, 29)


class TestIndicators:

    def test_moving_average_waits_for_enough_values(self):
        assert chart.moving_average([1, 2, 3, 4], 3) == [None, None, 2.0, 3.0]

    def test_rsi_matches_the_analyst(self):
        from fintrack.analyst.indicators import _rsi
        values = [100 + (i % 7) - (i % 3) * 1.5 + i * 0.2 for i in range(80)]
        daily = chart.rsi(values)
        assert daily[:14] == [None] * 14
        assert daily[-1] == pytest.approx(_rsi(values))
        assert daily[40] == pytest.approx(_rsi(values[:41]))


def candles(days, start=100.0, step=1.0, first=None):
    first = first or TODAY - timedelta(days=days - 1)
    return [(first + timedelta(days=i), start + i * step - 0.5, start + i * step + 1, start + i * step - 1,
             start + i * step) for i in range(days)]


@pytest.fixture
def user(make_user):
    return make_user('a@test.com')


@pytest.fixture
def apple(user, fake_yahoo):
    asset = Asset(name='Apple', symbol='AAPL', currency='USD', asset_type='stock')
    db.session.add(asset)
    db.session.commit()
    db.session.add(FxRate(currency='USD', date=TODAY - timedelta(days=800), rate_to_eur=0.5))
    db.session.add(UserAsset(user_id=user.id, asset_id=asset.id, quantity=3, avg_buy_price=50, status='owned'))
    db.session.commit()
    fake_yahoo.ohlc['AAPL'] = (candles(700), 'USD')
    return asset


@pytest.fixture
def client(user, login_client):
    with patch('fintrack.contracts.terms.today_berlin', return_value=TODAY):
        yield login_client('a@test.com')


def get(client, asset, query=''):
    with patch('fintrack.contracts.terms.today_berlin', return_value=TODAY):
        return client.get(f'/api/v1/me/assets/{asset.id}/chart{query}')


class TestRoute:

    def test_one_year_in_euro_with_averages_from_the_start(self, client, apple):
        data = get(client, apple).get_json()

        assert data['asset']['symbol'] == 'AAPL' and data['range'] == '1y'
        first, last = data['candles'][0], data['candles'][-1]
        assert first['date'] == (TODAY - timedelta(days=366)).isoformat()
        assert last['date'] == TODAY.isoformat()
        assert last['close'] == pytest.approx((100 + 699) * 0.5)
        assert last['high'] == pytest.approx((100 + 699 + 1) * 0.5)
        # Ein Jahr Vorlauf: die 200-Tage-Linie steht schon am linken Rand
        assert first['sma200'] is not None and first['sma50'] is not None and first['rsi'] == 100.0
        assert last['sma50'] == pytest.approx(sum((100 + i) * 0.5 for i in range(650, 700)) / 50)

    def test_ranges(self, client, apple):
        assert len(get(client, apple, '?range=3m').get_json()['candles']) == 93
        assert get(client, apple, '?range=5y').get_json()['candles'][0]['date'] == (TODAY - timedelta(days=699)).isoformat()
        response = get(client, apple, '?range=10y')
        assert response.status_code == 400 and 'Zeitraum' in response.get_json()['error']

    def test_trades_signals_and_earnings(self, client, user, apple):
        db.session.add_all([
            AssetTransaction(user_id=user.id, asset_id=apple.id, type='buy', quantity=3, price=320,
                             date=datetime(2026, 6, 2)),
            AssetTransaction(user_id=user.id, asset_id=apple.id, type='sell', quantity=1, price=380,
                             date=datetime(2026, 10, 1)),
            AssetTransaction(user_id=user.id, asset_id=apple.id, type='buy', quantity=1, price=100,
                             date=datetime(2024, 1, 2)),  # vor dem Zeitraum
            AnalystSignal(user_id=user.id, asset_id=apple.id, run_date=date(2026, 11, 15), kind='position',
                          stance='hold', confidence='mittel', reasoning='Trend intakt.', invalidation='x', price=390),
            AssetEvent(asset_id=apple.id, kind='earnings', date=date(2027, 1, 28)),
        ])
        db.session.commit()

        data = get(client, apple).get_json()

        assert data['trades'] == [{'date': '2026-06-02', 'type': 'buy', 'price': 320},
                                  {'date': '2026-10-01', 'type': 'sell', 'price': 380}]
        assert data['signals'][0]['label'] == 'Halten' and data['signals'][0]['date'] == '2026-11-15'
        assert data['next_earnings'] == '2027-01-28'

    def test_candles_are_cached(self, client, apple, fake_yahoo):
        get(client, apple)
        get(client, apple)
        assert len([c for c in fake_yahoo.calls if c[0] == 'ohlc']) == 1

    def test_watchlist_value_is_allowed(self, client, user, fake_yahoo):
        sap = Asset(name='SAP SE', symbol='SAP.DE', currency='EUR', asset_type='stock')
        db.session.add(sap)
        db.session.commit()
        db.session.add(Watchlist(user_id=user.id, asset_id=sap.id))
        db.session.commit()
        fake_yahoo.ohlc['SAP.DE'] = (candles(30, start=200), 'EUR')

        data = get(client, sap, '?range=3m').get_json()

        assert data['candles'][-1]['close'] == 229 and data['candles'][-1]['sma50'] is None

    def test_foreign_asset_is_not_found(self, client, make_user, apple, login_client):
        make_user('b@test.com')
        assert get(login_client('b@test.com'), apple).status_code == 404

    def test_source_failure_is_reported(self, client, apple, monkeypatch):
        from fintrack.market import yahoo

        def broken(symbol, start):
            raise ConnectionError('weg')
        monkeypatch.setattr(yahoo, 'fetch_daily_ohlc', broken)

        response = get(client, apple)
        assert response.status_code == 502

    def test_needs_login(self, app, apple):
        assert app.test_client().get(f'/api/v1/me/assets/{apple.id}/chart').status_code == 401
