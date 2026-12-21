"""
test_budget_settings.py - Ab wann Einnahmen zum nächsten Monat zählen (PUT /api/v1/me/budget/settings)
und die bekannten Einnahmen beim Import.
"""

from datetime import datetime

import pytest

from fintrack.extensions import db
from fintrack.imports.rules import RuleBook
from fintrack.models import Category, Transaction


@pytest.fixture
def account(make_user, login_client):
    user = make_user('a@test.com')
    salary = Category(user_id=user.id, name='Gehalt', type='income')
    db.session.add(salary)
    db.session.flush()
    db.session.add(Transaction(user_id=user.id, category_id=salary.id, amount=3000, date=datetime(2026, 11, 28)))
    db.session.commit()
    return login_client('a@test.com'), user, salary


def bookings(client, month):
    return [(b['date'], b['carried_from']) for b in client.get(f'/api/v1/me/transactions?month={month}').get_json()]


def test_setting_moves_income_between_months(account):
    client, _, _ = account
    assert bookings(client, '2026-11') == []
    assert bookings(client, '2026-12') == [('2026-11-28', '2026-11-28')]

    response = client.put('/api/v1/me/budget/settings', json={'income_from_day': None})

    assert response.get_json() == {'income_from_day': None}
    assert bookings(client, '2026-11') == [('2026-11-28', None)]
    assert client.get('/api/v1/me/budget/summary').get_json()['income_from_day'] is None


@pytest.mark.parametrize('body', [{}, {'income_from_day': 0}, {'income_from_day': 14}, {'income_from_day': 29}])
def test_invalid_day_is_rejected(account, body):
    assert account[0].put('/api/v1/me/budget/settings', json=body).status_code == 400


def test_known_income_gets_its_category(account):
    _, user, salary = account
    rules = RuleBook(user.id)
    assert rules.merchant(True, 'Muster GmbH', 'LOHN / GEHALT 11/26') == salary.id
    assert rules.merchant(False, 'Muster GmbH', 'LOHN / GEHALT 11/26') is None
    # Keine Kategorie "Dividenden" angelegt: dann auch kein Vorschlag
    assert rules.merchant(True, 'Dividende', '') is None
