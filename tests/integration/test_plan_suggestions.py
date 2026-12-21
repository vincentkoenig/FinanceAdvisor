"""
test_plan_suggestions.py - Sparpläne aus regelmäßigen Käufen erkennen und übernehmen
(GET /me/savings-plans/suggestions) sowie die Logos der Assets (GET /me/assets/logo).
"""

import os
import sys
from datetime import datetime, timedelta

import pytest
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from fintrack.extensions import db
from fintrack.market import logos
from fintrack.models import Asset, AssetLogo, AssetTransaction, SavingsPlan

URL = '/api/v1/me/savings-plans'


@pytest.fixture
def depot(make_user, login_client):
    user = make_user('a@test.com')
    asset = Asset(name='Testaktie', symbol='TST', asset_type='stock', currency='EUR')
    db.session.add(asset)
    db.session.commit()
    return login_client('a@test.com'), user, asset


def buy(user, asset, amount, *days):
    for day in days:
        db.session.add(AssetTransaction(user_id=user.id, asset_id=asset.id, type='buy', quantity=amount / 20, price=20,
                                        date=datetime(2026, *day)))
    db.session.commit()


def suggested(client):
    response = client.get(f'{URL}/suggestions')
    assert response.status_code == 200
    return response.get_json()


class TestSuggestions:

    def test_monthly_buys_are_a_plan(self, depot):
        client, user, asset = depot
        # Der 2. August fällt auf ein Wochenende, dazu ein Einzelkauf außer der Reihe
        buy(user, asset, 49.96, (6, 2), (7, 2), (8, 3), (9, 2))
        buy(user, asset, 300, (8, 20))

        [found] = suggested(client)
        assert (found['amount'], found['day_of_month'], found['count'], found['last_date']) == (50.0, 2, 4, '2026-09-02')

    def test_adopted_plan_is_never_due_and_follows_the_imports(self, depot):
        client, user, asset = depot
        buy(user, asset, 50, (6, 2), (7, 2), (8, 3))
        found = suggested(client)[0]
        body = {'asset_id': found['asset_id'], 'amount': found['amount'], 'day_of_month': 1, 'via_import': True}
        assert client.post(URL, json=body).status_code == 201
        buy(user, asset, 50, (9, 2))

        [plan] = client.get(URL).get_json()
        assert (plan['via_import'], plan['is_due'], plan['last_executed']) == (True, False, '2026-09-02')
        assert suggested(client) == []
        # Käufe kommen nur über den Import
        assert client.post(f'{URL}/{plan["id"]}/execute').status_code == 400
        assert AssetTransaction.query.count() == 4
        assert client.get('/api/v1/me/export').get_json()['savings_plans'][0]['via_import'] is True

    def test_manual_plan_can_still_be_due(self, depot):
        client, user, asset = depot
        client.post(URL, json={'asset_id': asset.id, 'amount': 50, 'day_of_month': 1})
        assert client.get(URL).get_json()[0]['is_due'] is True

    def test_old_irregular_and_hidden_ones_are_not_suggested(self, depot):
        client, user, asset = depot
        other = Asset(name='Andere', symbol='AND', asset_type='stock', currency='EUR')
        db.session.add(other)
        db.session.commit()
        buy(user, asset, 50, (1, 2), (2, 2), (3, 2))
        assert len(suggested(client)) == 1
        # Ein neuerer Umsatz im Depot zeigt: hier wird nicht mehr gespart
        buy(user, other, 500, (9, 2))
        assert suggested(client) == []

        buy(user, asset, 50, (7, 2), (8, 2), (9, 2))
        assert client.post('/api/v1/me/contracts/suggestions/dismissed', json={'keys': [suggested(client)[0]['key']]}).status_code == 200
        assert suggested(client) == []


class TestLogo:

    PNG = logos.PNG + b'bild'

    @pytest.fixture
    def source(self, monkeypatch):
        calls = []

        class Answer:
            status_code, content = 200, self.PNG

            def raise_for_status(self):
                if self.status_code >= 400:
                    raise requests.HTTPError()

        def get(url, **options):
            calls.append(url)
            return Answer()
        monkeypatch.setattr(logos.requests, 'get', get)
        return calls, Answer

    def logo(self, client, symbol='TST'):
        return client.get(f'/api/v1/me/assets/logo?symbol={symbol}')

    def test_fetched_once_and_cached(self, depot, source):
        client = depot[0]
        first, second = self.logo(client), self.logo(client)
        assert first.data == second.data == self.PNG and first.mimetype == 'image/png'
        assert len(source[0]) == 1 and 'symbol/TST' in source[0][0]

    def test_missing_logo_is_remembered(self, depot, source):
        source[1].status_code = 404
        assert [self.logo(depot[0]).status_code for _ in range(2)] == [404, 404]
        assert len(source[0]) == 1

    def test_outage_keeps_the_old_logo_and_is_not_remembered(self, depot, source):
        client = depot[0]
        source[1].status_code = 500
        assert self.logo(client).status_code == 404 and AssetLogo.query.count() == 0
        db.session.add(AssetLogo(symbol='TST', image=self.PNG, fetched_at=datetime.now() - timedelta(days=90)))
        db.session.commit()
        assert self.logo(client).data == self.PNG

    def test_only_known_symbols_and_only_images(self, depot, source):
        client = depot[0]
        assert self.logo(client, 'FREMD').status_code == 404 and source[0] == []
        assert self.logo(client, '../x').status_code == 400
        source[1].content = b'<html>'
        assert self.logo(client).status_code == 404

    def test_crypto_address(self):
        assert '/crypto/BTC?' in logos._address('BTC-EUR')

    def test_login_required(self, app):
        assert self.logo(app.test_client()).status_code == 401
