"""
test_trading_chart.py - Chart-Arbeitsplatz im Trading-Bereich (Phase 10.1): Kerzen in allen
Zeiteinheiten (trading/chart.py), Zeichnungen und Kursalarme an Linien (trading/routes.py,
trading/alerts.py).
"""

from datetime import date, datetime, timedelta, timezone

import pytest

from fintrack.extensions import db
from fintrack.models import PushLog, PushSubscription, TradingDrawing
from fintrack.trading import alerts, chart

TODAY = date.today()


def hourly(hours, start=None, price=100.0):
    start = start or datetime.combine(TODAY - timedelta(days=2), datetime.min.time(), tzinfo=timezone.utc)
    return [(start + timedelta(hours=i), price + i, price + i + 2, price + i - 1, price + i + 1, 10) for i in range(hours)]


def daily(days, price=100.0):
    first = TODAY - timedelta(days=days - 1)
    return [(first + timedelta(days=i), price + i, price + i + 2, price + i - 1, price + i + 1, 1000) for i in range(days)]


class TestChart:

    def test_four_hour_candles_from_hourly(self):
        rows = hourly(9)  # 0-8 Uhr: Blöcke 0-3, 4-7, 8
        blocks = chart.to_four_hours(rows)

        assert [b[0].hour for b in blocks] == [0, 4, 8]
        first = blocks[0]
        assert first[1] == 100 and first[4] == 104  # Eröffnung der ersten, Schluss der letzten Stunde
        assert first[2] == 105 and first[3] == 99 and first[5] == 40

    def test_route_daily_and_intraday(self, make_user, login_client, fake_yahoo):
        make_user('a@test.com')
        client = login_client('a@test.com')
        fake_yahoo.trading[('BTC-USD', '1d')] = (daily(10), 'USD')
        fake_yahoo.trading[('BTC-USD', '1h')] = (hourly(8), 'USD')

        day = client.get('/api/v1/me/trading/chart?symbol=BTC-USD&interval=1d').get_json()
        four = client.get('/api/v1/me/trading/chart?symbol=BTC-USD&interval=4h').get_json()

        assert day['currency'] == 'USD' and len(day['candles']) == 10
        assert day['candles'][-1] == {'time': TODAY.isoformat(), 'open': 109, 'high': 111, 'low': 108, 'close': 110,
                                      'volume': 1000}
        assert len(four['candles']) == 2 and isinstance(four['candles'][0]['time'], int)

    def test_cache_and_errors(self, make_user, login_client, fake_yahoo, monkeypatch):
        make_user('a@test.com')
        client = login_client('a@test.com')
        fake_yahoo.trading[('SAP.DE', '1d')] = (daily(3), 'EUR')
        client.get('/api/v1/me/trading/chart?symbol=SAP.DE')
        client.get('/api/v1/me/trading/chart?symbol=SAP.DE')
        assert len([c for c in fake_yahoo.calls if c[0] == 'trading']) == 1

        assert client.get('/api/v1/me/trading/chart?symbol=UNBEKANNT').status_code == 404
        assert client.get('/api/v1/me/trading/chart?symbol=SAP.DE&interval=2m').status_code == 400
        assert client.get('/api/v1/me/trading/chart?symbol=<script>').status_code == 400

        from fintrack.market import yahoo
        monkeypatch.setattr(yahoo, 'fetch_ohlc', lambda *a: (_ for _ in ()).throw(ConnectionError('weg')))
        assert client.get('/api/v1/me/trading/chart?symbol=AAPL').status_code == 502


@pytest.fixture
def client(make_user, login_client):
    make_user('a@test.com')
    return login_client('a@test.com')


class TestDrawings:

    def test_create_list_move_delete(self, client):
        trend = client.post('/api/v1/me/trading/drawings', json={
            'symbol': 'SAP.DE', 'kind': 'trend', 'points': [{'time': '2026-01-02', 'price': 180}, {'time': '2026-06-01', 'price': 210}]})
        assert trend.status_code == 201
        fib = client.post('/api/v1/me/trading/drawings', json={
            'symbol': 'SAP.DE', 'kind': 'fib', 'points': [{'price': 150}, {'price': 220}]}).get_json()
        client.post('/api/v1/me/trading/drawings', json={'symbol': 'AAPL', 'kind': 'hline', 'points': [{'price': 200}]})

        listed = client.get('/api/v1/me/trading/drawings?symbol=SAP.DE').get_json()
        assert [d['kind'] for d in listed] == ['trend', 'fib']

        moved = client.put(f'/api/v1/me/trading/drawings/{fib["id"]}', json={'points': [{'price': 140}, {'price': 230}]})
        assert moved.get_json()['points'][0]['price'] == 140
        assert client.delete(f'/api/v1/me/trading/drawings/{fib["id"]}').status_code == 200
        assert len(client.get('/api/v1/me/trading/drawings?symbol=SAP.DE').get_json()) == 1

    def test_validation(self, client):
        wrong_points = client.post('/api/v1/me/trading/drawings', json={'symbol': 'SAP.DE', 'kind': 'trend', 'points': [{'price': 1}]})
        alert_on_trend = client.post('/api/v1/me/trading/drawings', json={
            'symbol': 'SAP.DE', 'kind': 'zone', 'points': [{'price': 1}, {'price': 2}], 'alert': True})
        negative = client.post('/api/v1/me/trading/drawings', json={'symbol': 'SAP.DE', 'kind': 'hline', 'points': [{'price': -1}]})
        assert [r.status_code for r in (wrong_points, alert_on_trend, negative)] == [400, 400, 400]

    def test_foreign_drawing_is_not_found(self, client, make_user, login_client):
        own = client.post('/api/v1/me/trading/drawings', json={'symbol': 'SAP.DE', 'kind': 'hline', 'points': [{'price': 200}]}).get_json()
        make_user('b@test.com')
        other = login_client('b@test.com')
        assert other.delete(f'/api/v1/me/trading/drawings/{own["id"]}').status_code == 404
        assert other.get('/api/v1/me/trading/drawings?symbol=SAP.DE').get_json() == []


class TestAlerts:

    @pytest.fixture
    def sent(self, monkeypatch):
        from fintrack.push import service as push
        public, private = push.generate_vapid_keys()
        monkeypatch.setenv('VAPID_PUBLIC_KEY', public)
        monkeypatch.setenv('VAPID_PRIVATE_KEY', private)
        delivered = []
        monkeypatch.setattr(push, '_deliver', lambda subscription, payload, key: delivered.append(payload) or 201)
        return delivered

    def test_direction_from_current_price_and_fires_once(self, client, fake_yahoo, sent):
        fake_yahoo.last_prices['SAP.DE'] = (200.0, 'EUR')
        line = client.post('/api/v1/me/trading/drawings', json={
            'symbol': 'SAP.DE', 'kind': 'hline', 'points': [{'price': 210}], 'alert': True}).get_json()
        assert line['alert'] is True and line['alert_direction'] == 'above'
        drawing = db.session.get(TradingDrawing, line['id'])
        db.session.add(PushSubscription(user_id=drawing.user_id, endpoint='https://push.example.com/x', p256dh='k', auth='a'))
        db.session.commit()

        assert alerts.check_line_alerts() == 0  # noch unter der Linie
        fake_yahoo.last_prices['SAP.DE'] = (211.5, 'EUR')
        assert alerts.check_line_alerts() == 1
        assert alerts.check_line_alerts() == 0

        assert sent[0]['title'] == 'SAP.DE: Kursalarm'
        assert 'über deine Linie bei 210,00' in sent[0]['body']
        assert sent[0]['url'] == '/app/trading?symbol=SAP.DE'
        assert db.session.get(TradingDrawing, line['id']).alert_triggered_at is not None
        assert PushLog.query.count() == 1

        rearmed = client.put(f'/api/v1/me/trading/drawings/{line["id"]}', json={'alert': True}).get_json()
        assert rearmed['alert_triggered_at'] is None and rearmed['alert_direction'] == 'below'

    def test_alert_without_quote_is_refused(self, client):
        response = client.post('/api/v1/me/trading/drawings', json={
            'symbol': 'XYZ', 'kind': 'hline', 'points': [{'price': 10}], 'alert': True})
        assert response.status_code == 502

    def test_part_of_the_price_check(self, client, fake_yahoo, sent):
        from zoneinfo import ZoneInfo
        from fintrack.push import alerts as price_alerts
        fake_yahoo.last_prices['BTC-USD'] = (90000.0, 'USD')
        client.post('/api/v1/me/trading/drawings', json={
            'symbol': 'BTC-USD', 'kind': 'hline', 'points': [{'price': 85000}], 'alert': True})
        fake_yahoo.last_prices['BTC-USD'] = (84000.0, 'USD')

        summary = price_alerts.check_price_alerts(now=datetime(2026, 11, 30, 12, 0, tzinfo=ZoneInfo('Europe/Berlin')))

        assert summary['lines'] == 1


class TestSearch:

    def test_all_markets_in_yahoo_order(self, client, fake_yahoo):
        fake_yahoo.quotes['dax'] = [
            {'symbol': '^GDAXI', 'quoteType': 'INDEX', 'shortname': 'DAX PERFORMANCE-INDEX', 'exchDisp': 'XETRA'},
            {'symbol': 'EXS1.DE', 'quoteType': 'ETF', 'longname': 'iShares Core DAX', 'exchDisp': 'XETRA'},
            {'symbol': 'FDAX=F', 'quoteType': 'FUTURE', 'shortname': 'DAX Futures'},
            {'symbol': 'X', 'quoteType': 'OPTION'},
        ]

        results = client.get('/api/v1/me/trading/search?query=dax').get_json()['results']

        assert [(r['symbol'], r['type']) for r in results] == [('^GDAXI', 'Index'), ('EXS1.DE', 'ETF'), ('FDAX=F', 'Future')]
        assert client.get('/api/v1/me/trading/search?query=').status_code == 400


class TestBacktestRoute:

    def test_runs_with_warmup_and_returns_candles(self, client, fake_yahoo):
        closes = [100 - (i % 40) * 0.8 if (i // 40) % 2 else 70 + (i % 40) * 0.8 for i in range(900)]
        first = TODAY - timedelta(days=899)
        fake_yahoo.trading[('SAP.DE', '1d')] = (
            [(first + timedelta(days=i), c, c + 1, c - 1, c, 100) for i, c in enumerate(closes)], 'EUR')

        response = client.post('/api/v1/me/trading/backtest', json={'symbol': 'SAP.DE', 'strategy': 'rsi', 'years': 1})

        assert response.status_code == 200
        data = response.get_json()
        assert data['currency'] == 'EUR' and data['params'] == {'low': 30, 'high': 70}
        assert data['stats']['start'] == data['candles'][0]['time'] == data['curve'][0]['date']
        assert len(data['candles']) == len(data['curve'])
        assert data['stats']['trades'] >= 1

    def test_validation_and_missing_data(self, client):
        assert client.post('/api/v1/me/trading/backtest', json={'symbol': 'SAP.DE', 'strategy': 'zufall'}).status_code == 400
        assert client.post('/api/v1/me/trading/backtest', json={'symbol': 'SAP.DE', 'strategy': 'rsi', 'years': 7}).status_code == 400
        assert client.post('/api/v1/me/trading/backtest', json={'symbol': 'LEER', 'strategy': 'rsi'}).status_code == 404
