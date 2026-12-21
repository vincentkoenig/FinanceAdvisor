"""
test_payees.py - Lesbare Namen importierter Buchungen: Anzeige, Prüfliste, Umbenennen, KI-Vorschläge
und das Lernen der Kategorie über den Namen.
"""

import os
import sys
from datetime import datetime
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from fintrack.extensions import db
from fintrack.imports import payees
from fintrack.models import Category, PayeeName, Transaction

FIRST = 'Musterwerk Energie GmbH KUNDENREFERENZ 111111'
SECOND = 'Musterwerk Energie GmbH KUNDENREFERENZ 222222'
UNCLEAR = 'ein sehr langer text ohne erkennbaren namen und mit vielen worten 1234'


@pytest.fixture
def account(make_user, login_client):
    user = make_user('a@test.com')
    power = Category(user_id=user.id, name='Strom', type='fixed_expense')
    other = Category(user_id=user.id, name='Sonstiges', type='variable_expense')
    db.session.add_all([power, other])
    db.session.commit()
    return login_client('a@test.com'), user, power, other


def book(user, category, text, imported=True):
    t = Transaction(user_id=user.id, category_id=category.id, amount=10, description=text, date=datetime(2026, 9, 1),
                    import_hash=f'h{Transaction.query.count()}' if imported else None)
    db.session.add(t)
    db.session.commit()
    return t.id


def shown(client):
    return {t['id']: (t['description'], t['original']) for t in client.get('/api/v1/me/transactions').get_json()}


def change(client, booking, category, name, same):
    response = client.put(f'/api/v1/me/transactions/{booking}',
                          json={'category_id': category.id, 'description': name, 'same_description': same})
    assert response.status_code == 200
    return response.get_json()


def test_imported_bookings_get_a_name_and_keep_the_original(account):
    client, user, power, _ = account
    a, manual = book(user, power, FIRST), book(user, power, FIRST, imported=False)

    assert shown(client) == {a: ('Musterwerk Energie', FIRST), manual: (FIRST, None)}


def test_rename_one_or_all(account):
    client, user, power, _ = account
    a, b = book(user, power, FIRST), book(user, power, SECOND)

    change(client, a, power, 'Nur diese', False)
    assert [shown(client)[i][0] for i in (a, b)] == ['Nur diese', 'Musterwerk Energie']

    assert change(client, a, power, 'Strom', True)['updated'] == 2
    assert [shown(client)[i] for i in (a, b)] == [('Strom', FIRST), ('Strom', SECOND)]
    # Der Text der Bank bleibt in der Datenbank stehen
    assert {t.description for t in Transaction.query.all()} == {FIRST, SECOND}


def test_changing_only_the_category_does_not_fix_the_name(account):
    client, user, power, other = account
    a = book(user, power, FIRST)
    change(client, a, other, 'Musterwerk Energie', True)

    assert PayeeName.query.count() == 0 and db.session.get(Transaction, a).custom_name is None


def test_review_list_and_confirming(account, make_user, login_client):
    client, user, power, _ = account
    book(user, power, FIRST)
    book(user, power, UNCLEAR)
    book(user, power, UNCLEAR)

    [entry] = client.get('/api/v1/me/payees/review').get_json()
    assert entry['original'] == UNCLEAR and entry['count'] == 2

    assert client.put('/api/v1/me/payees', json={'names': [{'key': entry['key'], 'name': 'Klar'}]}).status_code == 200
    assert client.get('/api/v1/me/payees/review').get_json() == []
    assert [n for n, _ in shown(client).values()].count('Klar') == 2

    make_user('b@test.com')
    assert login_client('b@test.com').get('/api/v1/me/payees/review').get_json() == []


@pytest.mark.parametrize('body', [{}, {'names': []}, {'names': [{'key': 'x', 'name': ' '}]}, {'names': [{'key': 'x', 'name': 'n' * 81}]}])
def test_invalid_names_are_rejected(account, body):
    assert account[0].put('/api/v1/me/payees', json=body).status_code == 400


def test_ai_suggestions_are_masked_and_not_saved(account, monkeypatch):
    client, user, power, _ = account
    book(user, power, UNCLEAR + ' DE12345678901234567890')
    key = client.get('/api/v1/me/payees/review').get_json()[0]['key']
    asked = []

    def parse(**options):
        asked.append(options['messages'][1]['content'])
        parsed = SimpleNamespace(names=[SimpleNamespace(index=0, name=' Klar '), SimpleNamespace(index=7, name='Fremd')])
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed=parsed))])

    fake = SimpleNamespace(beta=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(parse=parse))))
    monkeypatch.setattr(payees, 'get_openai_client', lambda: fake)

    response = client.post('/api/v1/me/payees/suggest', json={'keys': [key, 'unbekannt']})
    assert response.get_json() == {'suggestions': [{'key': key, 'name': 'Klar'}]}
    assert '1234' not in asked[0]
    assert PayeeName.query.count() == 0


def test_ai_failure_is_a_clear_message(account, monkeypatch):
    client, user, power, _ = account
    book(user, power, UNCLEAR)
    key = client.get('/api/v1/me/payees/review').get_json()[0]['key']

    def broken():
        raise RuntimeError('kein Netz')
    monkeypatch.setattr(payees, 'get_openai_client', broken)
    assert client.post('/api/v1/me/payees/suggest', json={'keys': [key]}).status_code == 502


def test_category_is_learned_by_name(account):
    client, user, power, other = account
    csv = f'Buchungsdatum;Empfänger;Verwendungszweck;Betrag\n05.11.2026;Musterwerk Energie GmbH;KUNDENREFERENZ 333333;-20,00\n'.encode()

    def source():
        row = client.post('/api/v1/me/import/bank/preview', data=csv, content_type='text/csv').get_json()['rows'][0]
        return row['category_id']

    book(user, power, FIRST)
    assert source() == power.id


def test_export_and_import_keep_names(account, make_user, login_client):
    client, user, power, _ = account
    a = book(user, power, FIRST)
    change(client, a, power, 'Strom', True)
    data = client.get('/api/v1/me/export').get_json()

    assert data['payee_names'] == [{'key': 'musterwerk energie', 'name': 'Strom'}]
