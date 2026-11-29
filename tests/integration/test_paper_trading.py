"""
test_paper_trading.py - Probehandel mit Spielgeld (trading/paper.py, /api/v1/me/trading/paper):
Market sofort, Limit/Stop wartend, Stop-Loss und Kursziel, Gebühren, Euro-Umrechnung, Journal,
Auswertung, Zurücksetzen und die Trennung vom echten Depot.
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from fintrack.extensions import db
from fintrack.models import FxRate, PaperOrder, PaperPosition, PushSubscription, UserAsset
from fintrack.trading import paper

URL = '/api/v1/me/trading/paper'
DAY = datetime(2026, 11, 30, 12, 0, tzinfo=ZoneInfo('Europe/Berlin'))


@pytest.fixture
def client(make_user, login_client, fake_yahoo):
    make_user('a@test.com')
    fake_yahoo.last_prices['SAP.DE'] = (200.0, 'EUR')
    return login_client('a@test.com')


def set_price(fake_yahoo, symbol, price, currency='EUR'):
    fake_yahoo.last_prices[symbol] = (price, currency)
    paper.clear_cache()


def order(client, **body):
    return client.post(f'{URL}/orders', json={'symbol': 'SAP.DE', 'name': 'SAP SE', 'side': 'buy', 'quantity': 10, **body})


class TestMarket:

    def test_new_account_with_10000(self, client):
        data = client.get(URL).get_json()
        assert data['account'] == {'start_balance': 10000.0, 'cash': 10000.0, 'fee': 1.0, 'equity': 10000.0,
                                   'pnl_eur': 0.0, 'pnl_pct': 0.0, 'reset_at': None}
        assert data['positions'] == [] and data['stats']['trades'] == 0

    def test_buy_and_sell_with_fees_and_journal(self, client, fake_yahoo):
        bought = order(client, note='Rücksetzer an der 200-Tage-Linie')
        assert bought.status_code == 201 and bought.get_json()['order']['status'] == 'filled'
        data = client.get(URL).get_json()
        assert data['account']['cash'] == 10000 - 2000 - 1
        assert data['positions'][0]['cost_eur'] == 2001 and data['positions'][0]['pnl_eur'] == -1

        set_price(fake_yahoo, 'SAP.DE', 220.0)
        sold = order(client, side='sell', quantity=4)
        assert sold.status_code == 201
        data = client.get(URL).get_json()
        trade = data['trades'][0]
        assert trade['quantity'] == 4 and trade['exit_reason'] == 'manual'
        assert trade['pnl_eur'] == pytest.approx(4 * 220 - 1 - 2001 * 0.4)
        assert trade['note'] == 'Rücksetzer an der 200-Tage-Linie'
        assert data['positions'][0]['quantity'] == 6
        assert data['account']['cash'] == pytest.approx(10000 - 2001 + 879)
        assert data['stats'] == {'trades': 1, 'win_rate': 100.0, 'avg_win': pytest.approx(78.6), 'avg_loss': None,
                                 'profit_factor': None, 'realized': pytest.approx(78.6)}

    def test_foreign_currency_is_converted(self, client, fake_yahoo):
        db.session.add(FxRate(currency='USD', date=date.today(), rate_to_eur=0.9))
        db.session.commit()
        set_price(fake_yahoo, 'AAPL', 100.0, 'USD')
        order(client, symbol='AAPL', name='Apple', quantity=5)
        position = client.get(URL).get_json()['positions'][0]
        assert position['cost_eur'] == pytest.approx(5 * 100 * 0.9 + 1) and position['currency'] == 'USD'

    def test_not_enough_money_and_no_short_selling(self, client):
        too_big = order(client, quantity=100)
        assert too_big.status_code == 400 and 'Nicht genug Spielgeld' in too_big.get_json()['error']
        assert order(client, side='sell').status_code == 400
        assert PaperOrder.query.count() == 0

    def test_real_depot_stays_untouched(self, client):
        order(client)
        assert UserAsset.query.count() == 0


class TestWaiting:

    def test_limit_buy_waits_and_fills_with_take_profit_later(self, client, fake_yahoo):
        placed = order(client, order_type='limit', trigger_price=190, stop_loss=170, take_profit=230).get_json()['order']
        assert placed['status'] == 'open'

        assert paper.check_orders(now_berlin=DAY) == 0
        set_price(fake_yahoo, 'SAP.DE', 189.0)
        assert paper.check_orders(now_berlin=DAY) == 1
        position = PaperPosition.query.one()
        assert position.avg_price == 189 and position.stop_loss == 170 and position.take_profit == 230

        set_price(fake_yahoo, 'SAP.DE', 231.0)
        assert paper.check_orders(now_berlin=DAY) == 1
        data = client.get(URL).get_json()
        assert data['positions'] == [] and data['trades'][0]['exit_reason'] == 'take_profit'

    def test_stop_loss_sells_everything(self, client, fake_yahoo):
        order(client, stop_loss=180)
        set_price(fake_yahoo, 'SAP.DE', 179.5)
        paper.check_orders(now_berlin=DAY)
        trade = client.get(URL).get_json()['trades'][0]
        assert trade['exit_reason'] == 'stop_loss' and trade['quantity'] == 10 and trade['pnl_eur'] < 0

    def test_stop_buy_and_sell_limit(self, client, fake_yahoo):
        assert paper.triggered(PaperOrder(side='buy', order_type='stop', trigger_price=210), 211)
        assert not paper.triggered(PaperOrder(side='buy', order_type='stop', trigger_price=210), 209)
        assert paper.triggered(PaperOrder(side='sell', order_type='limit', trigger_price=210), 210)
        assert paper.triggered(PaperOrder(side='sell', order_type='stop', trigger_price=190), 189)

    def test_cancel_and_rejected_when_money_is_gone(self, client, fake_yahoo):
        first = order(client, order_type='limit', trigger_price=150, quantity=40).get_json()['order']
        second = order(client, order_type='limit', trigger_price=150, quantity=40).get_json()['order']
        assert client.delete(f'{URL}/orders/{first["id"]}').status_code == 200
        assert client.delete(f'{URL}/orders/{first["id"]}').status_code == 404

        order(client, quantity=45)  # verbraucht fast das ganze Spielgeld
        set_price(fake_yahoo, 'SAP.DE', 150.0)
        paper.check_orders(now_berlin=DAY)
        history = {o['id']: o for o in client.get(URL).get_json()['history']}
        assert history[second['id']]['status'] == 'rejected' and 'Nicht genug Spielgeld' in history[second['id']]['reason']
        assert history[first['id']]['status'] == 'cancelled'

    def test_push_on_fill_but_not_at_night(self, client, fake_yahoo, monkeypatch):
        from fintrack.push import service as push
        public, private = push.generate_vapid_keys()
        monkeypatch.setenv('VAPID_PUBLIC_KEY', public)
        monkeypatch.setenv('VAPID_PRIVATE_KEY', private)
        sent = []
        monkeypatch.setattr(push, '_deliver', lambda subscription, payload, key: sent.append(payload) or 201)
        user_id = client.get('/api/v1/me').get_json()['id']
        db.session.add(PushSubscription(user_id=user_id, endpoint='https://push.example.com/p', p256dh='k', auth='a'))
        db.session.commit()

        order(client, order_type='limit', trigger_price=190)
        order(client, symbol='BTC-EUR', name='Bitcoin', quantity=0.01, order_type='limit', trigger_price=50000)
        set_price(fake_yahoo, 'SAP.DE', 189.0)
        set_price(fake_yahoo, 'BTC-EUR', 49000.0)
        paper.check_orders(now_berlin=datetime(2026, 11, 30, 3, 0, tzinfo=ZoneInfo('Europe/Berlin')))

        assert PaperPosition.query.count() == 2 and sent == []

    def test_check_without_work_does_not_query_quotes(self, client, fake_yahoo, monkeypatch):
        from fintrack.market import quotes
        asked = []
        monkeypatch.setattr(quotes, 'fetch_last_price', lambda symbol: asked.append(symbol))
        assert paper.check_orders(now_berlin=DAY) == 0
        assert asked == []


class TestManage:

    def test_limits_and_validation(self, client):
        assert order(client, order_type='limit').status_code == 400
        assert order(client, stop_loss=250, take_profit=220).status_code == 400
        order(client)
        position_id = client.get(URL).get_json()['positions'][0]['id']
        assert client.put(f'{URL}/positions/{position_id}', json={'stop_loss': 180, 'take_profit': 260}).status_code == 200
        assert client.get(URL).get_json()['positions'][0]['stop_loss'] == 180
        assert client.put(f'{URL}/positions/{position_id}', json={'stop_loss': 300, 'take_profit': 260}).status_code == 400

    def test_reset(self, client):
        order(client)
        response = client.post(f'{URL}/reset', json={'start_balance': 50000, 'fee': 0})
        assert response.status_code == 200
        data = client.get(URL).get_json()
        assert data['account']['cash'] == 50000 and data['account']['fee'] == 0
        assert data['positions'] == [] and data['history'] == [] and data['account']['reset_at']

    def test_quote_and_foreign_access(self, client, make_user, login_client):
        quote = client.get(f'{URL}/quote?symbol=SAP.DE').get_json()
        assert quote == {'symbol': 'SAP.DE', 'price': 200.0, 'currency': 'EUR', 'fx_rate': 1.0, 'price_eur': 200.0}
        placed = order(client, order_type='limit', trigger_price=150).get_json()['order']
        make_user('b@test.com')
        other = login_client('b@test.com')
        assert other.delete(f'{URL}/orders/{placed["id"]}').status_code == 404
        assert other.get(URL).get_json()['open_orders'] == []
