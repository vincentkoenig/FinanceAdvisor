"""
test_budget_logic.py - Unit Tests für calculate_budget_summary aus
budget_logic.py, insbesondere die korrekte Behandlung von einmaligen
und wiederkehrenden (inkl. pausierten) Buchungen.
"""

import sys
import os
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from fintrack.models import db, Transaction
from fintrack.budget.service import calculate_budget_summary, month_entries


class TestCalculateBudgetSummary:
    """Tests für calculate_budget_summary()"""

    def test_no_transactions_returns_zero(self, test_user):
        """Ein Nutzer ohne jegliche Buchungen bekommt einen leeren Summary zurück"""
        result = calculate_budget_summary(test_user.id)

        assert result['cumulative_balance'] == 0
        assert result['current_month_balance'] == 0

    def test_single_income_transaction(self, test_user, income_category):
        """Eine einzelne Einnahme im aktuellen Monat wird korrekt gezählt"""
        transaction = Transaction(
            user_id=test_user.id,
            category_id=income_category.id,
            amount=1000,
            date=datetime.now().replace(day=1),
            is_recurring=False
        )
        db.session.add(transaction)
        db.session.commit()

        result = calculate_budget_summary(test_user.id)

        assert result['current_month_income'] == 1000
        assert result['current_month_balance'] == 1000

    def test_income_and_expense_balance_correctly(self, test_user, income_category, expense_category):
        """Einnahme und Ausgabe im selben Monat ergeben den korrekten Saldo"""
        db.session.add(Transaction(
            user_id=test_user.id, category_id=income_category.id,
            amount=2000, date=datetime.now().replace(day=1), is_recurring=False
        ))
        db.session.add(Transaction(
            user_id=test_user.id, category_id=expense_category.id,
            amount=800, date=datetime.now().replace(day=1), is_recurring=False
        ))
        db.session.commit()

        result = calculate_budget_summary(test_user.id)

        assert result['current_month_income'] == 2000
        assert result['current_month_fixed'] == 800
        assert result['current_month_balance'] == 1200

    def test_paused_recurring_transaction_excluded_from_current_month(self, test_user, income_category):
        """Eine pausierte wiederkehrende Buchung wird ab dem Pausierungs-
        zeitpunkt nicht mehr für den aktuellen Monat mitgezählt"""
        transaction = Transaction(
            user_id=test_user.id,
            category_id=income_category.id,
            amount=500,
            date=datetime(2025, 1, 1),  # startete vor langer Zeit
            is_recurring=True,
            is_paused=True,
            paused_at=datetime.now().replace(day=1)  # heute pausiert
        )
        db.session.add(transaction)
        db.session.commit()

        result = calculate_budget_summary(test_user.id)

        assert result['current_month_income'] == 0
        assert result['current_month_balance'] == 0


class TestIncomeAtMonthEnd:
    """Einnahmen ab User.income_from_day (Vorgabe 25) zählen zum nächsten Monat"""

    def add(self, user, category, day, amount=1000, **extra):
        db.session.add(Transaction(user_id=user.id, category_id=category.id, amount=amount, date=day, **extra))
        db.session.commit()

    def month(self, user, year, month):
        return [(t.amount, day.isoformat()) for t, _, day in month_entries(user.id, datetime(year, month, 1))]

    def test_salary_counts_for_the_next_month_with_its_real_day(self, test_user, income_category):
        self.add(test_user, income_category, datetime(2026, 11, 28), 3000)
        self.add(test_user, income_category, datetime(2026, 12, 24), 50)

        assert self.month(test_user, 2026, 11) == []
        assert self.month(test_user, 2026, 12) == [(3000, '2026-11-28'), (50, '2026-12-24')]

    def test_expenses_stay_and_the_year_changes(self, test_user, income_category, expense_category):
        self.add(test_user, income_category, datetime(2026, 12, 31), 3000)
        self.add(test_user, expense_category, datetime(2026, 12, 31), 80)

        assert self.month(test_user, 2026, 12) == [(80, '2026-12-31')]
        assert self.month(test_user, 2027, 1) == [(3000, '2026-12-31')]

    def test_recurring_salary_and_short_months(self, test_user, income_category):
        self.add(test_user, income_category, datetime(2026, 1, 31), 3000, is_recurring=True, end_date=datetime(2026, 3, 1))

        assert self.month(test_user, 2026, 1) == []
        assert self.month(test_user, 2026, 2) == [(3000, '2026-01-31')]
        assert self.month(test_user, 2026, 3) == [(3000, '2026-02-28')]
        assert self.month(test_user, 2026, 4) == [(3000, '2026-03-31')]
        assert self.month(test_user, 2026, 5) == []

    def test_can_be_switched_off(self, test_user, income_category):
        test_user.income_from_day = None
        self.add(test_user, income_category, datetime(2026, 11, 28), 3000)

        assert self.month(test_user, 2026, 11) == [(3000, '2026-11-28')]
        assert self.month(test_user, 2026, 12) == []

    def test_summary_uses_the_same_rule(self, test_user, income_category, mocker):
        self.add(test_user, income_category, datetime(2026, 11, 28), 3000)
        clock = mocker.patch('fintrack.budget.service.datetime', wraps=datetime)
        clock.now.return_value = datetime(2026, 12, 10)

        summary = calculate_budget_summary(test_user.id)

        assert (summary['current_month_income'], summary['income_from_day']) == (3000, 25)
