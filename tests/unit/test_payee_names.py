"""
test_payee_names.py - Lesbare Namen aus Buchungstexten (imports/names.py) und Reihen
regelmäßiger Abbuchungen (contracts/series.py), beides ohne Datenbank.
"""

import os
import sys
from datetime import date

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from fintrack.contracts.series import Charge, find_series
from fintrack.imports.names import MAX_NAME, name_key, read_name
from fintrack.imports.payees import mask_text


class TestReadName:

    @pytest.mark.parametrize('text,name', [
        ('Musterwerk Energie GmbH KUNDENREFERENZ 123456789 MANDATSREF X1', 'Musterwerk Energie'),
        ('PayPal · Netflix.com', 'Netflix (PayPal)'),
        ('PayPal Europe S.a.r.l. et Cie S.C.A 1234/PP.1.PP/. Musterladen GmbH, Ihr Einkauf bei Musterladen', 'Musterladen (PayPal)'),
        ('Klarna Bank AB Purchase at Musterladen GmbH KUNDENREF 1', 'Musterladen (Klarna)'),
        ('SumUp *Cafe Muster', 'Cafe Muster'),
        ('REWE Markt GmbH 1234', 'REWE'),
        ('Rundfunk ARD, ZDF, DRadio', 'Rundfunkbeitrag'),
    ])
    def test_known_shapes(self, text, name):
        assert read_name(text) == (name, True)

    def test_word_broken_at_the_line_end_is_joined(self):
        text = 'Musterhaus Krankenversicher ung AG'
        assert text[27] == ' '
        assert read_name(text)[0] == 'Musterhaus Krankenversicherung'

    def test_long_unclear_text_is_unsure_and_short(self):
        name, sure = read_name('irgendein langer text ohne jeden erkennbaren namen darin und noch mehr')
        assert not sure and 0 < len(name) <= MAX_NAME

    def test_same_payee_has_one_key(self):
        assert name_key('Musterwerk GmbH KUNDENREF 1111') == name_key('MUSTERWERK GmbH KUNDENREF 2222')


def test_mask_removes_everything_personal():
    masked = mask_text('Max Muster DE12 3456 7890 1234 5678 90 Laden 49,90 Nr 123456789 a@b.de', ['Max', 'Muster'])
    assert masked == 'Laden Nr'


def charges(key, amounts, days, fixed=True):
    return [Charge(day, amount, key, fixed, frozenset(key.split())) for amount, day in zip(amounts, days)]


def months(count, start=1, day=1):
    return [date(2026, start + i, day) for i in range(count)]


class TestSeries:

    def test_fixed_costs_may_vary_and_miss_a_month(self):
        days = months(8)
        del days[4]
        [found] = find_series(charges('strom', [60, 95, 40, 70, 55, 90, 80], days))
        assert found.interval == 'monthly' and found.amount == 80

    def test_several_subscriptions_of_one_payee_are_split(self):
        found = find_series(charges('google', [1.99] * 4, months(4), False) + charges('google', [21.99] * 4, months(4, day=9), False))
        assert sorted((s.amount, s.split) for s in found) == [(1.99, True), (21.99, True)]

    def test_two_equal_debits_a_day_count_as_one(self):
        [found] = find_series(charges('police', [36.0] * 4, months(4)) + charges('police', [36.0] * 4, months(4)))
        assert found.amount == 72.0

    def test_two_similar_purchases_are_a_coincidence(self):
        days = [date(2026, 1, 5), date(2026, 4, 5)]
        assert find_series(charges('markt', [23.88, 24.10], days, False)) == []

    def test_ended_when_the_next_debit_is_missing(self):
        [found] = find_series(charges('abo', [5.0] * 4, months(4)))
        assert not found.ended(date(2026, 5, 3)) and found.ended(date(2026, 7, 1))
