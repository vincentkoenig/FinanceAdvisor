"""
budget/routes.py - API für das Haushaltsbuch: Kategorien, Buchungen
(einmalig und wiederkehrend) und die Gesamtübersicht.
Registriert unter /api/v1, alle Routen beziehen sich auf den angemeldeten Nutzer.
"""

# Standard Library
from datetime import datetime

# Third Party
from flask import Blueprint, current_app, jsonify
from flask_login import current_user

# Lokale Imports
from fintrack.api import ApiError, parse_body, parse_query
from fintrack.auth.session import current_user_key, get_own, protect_blueprint
from fintrack.budget.schemas import BalanceCreate, BudgetSettings, CategoryCreate, CategoryUpdate, MonthQuery, PayeeKeys, PayeeNames, TransactionCreate, TransactionUpdate
from fintrack.budget.service import CashLedger, calculate_budget_summary, create_default_categories, month_entries, wealth_series
from fintrack.extensions import db, limiter
from fintrack.imports.names import name_key
from fintrack.imports.payees import display_name, own_names, save_names, suggest_names, unsure_payees
from fintrack.models import AccountBalance, Category, CategoryRule, Contract, Transaction

bp = Blueprint('budget', __name__)
# Nur mit Anmeldung
protect_blueprint(bp)


# ─── KATEGORIEN ───────────────────────────────────────────────────────────────

@bp.route('/me/categories', methods=['GET'])
def get_categories():
    """Alle eigenen Kategorien inkl. Haupt-/Unterkategorie-Zuordnung."""
    categories = Category.query.filter_by(user_id=current_user.id).all()

    return jsonify([
        {
            "id": category.id,
            "name": category.name,
            "type": category.type,
            "parent_id": category.parent_id,
            "is_transfer": category.is_transfer
        }
        for category in categories
    ]), 200


@bp.route('/me/categories', methods=['POST'])
def add_category():
    """
    Neue Kategorie anlegen. parent_id ist optional - leer bedeutet
    Hauptkategorie, sonst muss es eine eigene Hauptkategorie sein.
    """
    data = parse_body(CategoryCreate)

    parent = None
    if data.parent_id is not None:
        parent = get_own(Category, data.parent_id)
        if not parent:
            raise ApiError(404, 'Hauptkategorie nicht gefunden')
        if parent.type != data.type:
            raise ApiError(400, 'Unterkategorie muss denselben Typ wie die Hauptkategorie haben')
        if parent.parent_id is not None:
            raise ApiError(400, 'Unterkategorien gehen nur unter einer Hauptkategorie')

    # Derselbe Name zweimal an derselben Stelle wäre in jeder Auswahl verwechselbar
    name = data.name.strip()
    siblings = Category.query.filter_by(user_id=current_user.id, type=data.type, parent_id=data.parent_id).all()
    if any(s.name.strip().lower() == name.lower() for s in siblings):
        raise ApiError(409, f'Die Kategorie „{name}“ gibt es hier schon')

    category = Category(user_id=current_user.id, name=name, type=data.type, parent_id=data.parent_id,
                        is_transfer=bool(parent and parent.is_transfer))
    db.session.add(category)
    db.session.commit()

    return jsonify({"message": "Kategorie angelegt", "category_id": category.id}), 201


@bp.route('/me/categories/<int:category_id>', methods=['PUT'])
def update_category(category_id):
    """
    Kategorie umbenennen und/oder unter eine andere Hauptkategorie verschieben (oder zur eigenen
    Hauptkategorie machen). Die Buchungen bleiben an der Kategorie und wandern mit.
    Regeln: Einnahmen bleiben Einnahmen, Ausgaben bleiben Ausgaben (eine Unterkategorie übernimmt
    beim Verschieben die Art ihrer neuen Hauptkategorie, also Fix- oder variable Kosten); eine
    Hauptkategorie mit Unterkategorien kann nicht selbst Unterkategorie werden (nur zwei Ebenen).
    """
    data = parse_body(CategoryUpdate)
    category = get_own(Category, category_id)
    if not category:
        raise ApiError(404, 'Kategorie nicht gefunden')

    new_type = category.type
    # Unterkategorien folgen ihrer Hauptkategorie, die Hauptkategorien "Umbuchungen" bleiben, wo sie sind
    new_transfer = category.is_transfer and category.parent_id is None
    if data.parent_id is not None:
        if new_transfer:
            raise ApiError(400, 'Die Kategorie „Umbuchungen“ muss eine Hauptkategorie bleiben')
        parent = get_own(Category, data.parent_id)
        if not parent:
            raise ApiError(404, 'Hauptkategorie nicht gefunden')
        if parent.id == category.id or parent.parent_id is not None:
            raise ApiError(400, 'Unterkategorien gehen nur unter einer anderen Hauptkategorie')
        if (parent.type == 'income') != (category.type == 'income'):
            raise ApiError(400, 'Einnahmen und Ausgaben lassen sich nicht ineinander verschieben')
        if Category.query.filter_by(parent_id=category.id).count():
            raise ApiError(400, 'Eine Hauptkategorie mit Unterkategorien kann keine Unterkategorie werden')
        new_type = parent.type
        new_transfer = parent.is_transfer

    name = data.name.strip()
    siblings = Category.query.filter(Category.user_id == current_user.id, Category.type == new_type,
                                     Category.parent_id.is_(None) if data.parent_id is None
                                     else Category.parent_id == data.parent_id,
                                     Category.id != category.id).all()
    if any(s.name.strip().lower() == name.lower() for s in siblings):
        raise ApiError(409, f'Die Kategorie „{name}“ gibt es hier schon')

    category.name = name
    category.parent_id = data.parent_id
    category.type = new_type
    category.is_transfer = new_transfer
    db.session.commit()

    return jsonify({"message": "Kategorie geändert"}), 200


@bp.route('/me/categories/<int:category_id>', methods=['DELETE'])
def delete_category(category_id):
    """
    Eigene Kategorie löschen, samt Unterkategorien. Hängen noch Buchungen
    daran, wird das Löschen abgelehnt - sonst würden diese Buchungen ihre
    Kategorie verlieren und im Saldo falsch gezählt.
    """
    category = get_own(Category, category_id)

    if not category:
        raise ApiError(404, 'Kategorie nicht gefunden')
    if category.is_transfer and category.parent_id is None:
        raise ApiError(409, 'Die Kategorie „Umbuchungen“ wird für eigene Überweisungen gebraucht')

    sub_categories = Category.query.filter_by(parent_id=category.id).all()
    category_ids = [category.id] + [sub.id for sub in sub_categories]

    if Transaction.query.filter(Transaction.category_id.in_(category_ids)).count():
        raise ApiError(409, 'Die Kategorie enthält noch Buchungen und kann nicht gelöscht werden')

    # Regeln für den Import hängen an der Kategorie und gehen mit
    CategoryRule.query.filter(CategoryRule.category_id.in_(category_ids)).delete(synchronize_session=False)
    for sub_category in sub_categories:
        db.session.delete(sub_category)
    db.session.delete(category)
    db.session.commit()

    return jsonify({"message": "Kategorie gelöscht"}), 200


@bp.route('/me/categories/init-defaults', methods=['POST'])
def init_default_categories():
    """
    Legt nachträglich die Standardkategorien an, falls der Nutzer noch
    keine hat (für Konten aus der Zeit vor der automatischen Anlage).
    """
    if Category.query.filter_by(user_id=current_user.id).count() > 0:
        return jsonify({"message": "Kategorien sind schon vorhanden"}), 200

    create_default_categories(current_user.id)

    return jsonify({"message": "Standardkategorien angelegt"}), 201


# ─── BUCHUNGEN ────────────────────────────────────────────────────────────────

@bp.route('/me/transactions', methods=['GET'])
def get_transactions():
    """
    Alle eigenen Buchungen mit Kategoriename und -typ.
    Optionaler Query-Parameter 'month' filtert auf einen Monat,
    z.B. /api/v1/me/transactions?month=2026-07 (Regeln: budget/service.month_entries).
    carried_from: echter Tag einer Einnahme, die vom Ende des Vormonats in diesen Monat zählt.
    Wiederkehrende Buchungen werden automatisch für jeden Monat
    mitgezählt, der zwischen ihrem Start- und optionalem Enddatum liegt,
    auch wenn dafür kein eigener Eintrag in der DB existiert. Pausierte
    Buchungen werden hier weiterhin mit angezeigt (mit is_paused
    gekennzeichnet), damit sie in der Liste sichtbar und über den
    Pausieren/Fortsetzen-Button wieder aktivierbar bleiben - nur bei
    der Saldo-Berechnung in budget/service.py werden sie tatsächlich
    aus der Summe herausgerechnet.
    """
    month = parse_query(MonthQuery).month
    user_id = current_user.id

    if month:
        year, month_num = map(int, month.split('-'))
        entries = month_entries(user_id, datetime(year, month_num, 1))
        transactions = [transaction for transaction, _, _ in entries]
        # Einnahmen vom Ende des Vormonats, die zu diesem Monat zählen: ihr echter Tag
        carried = {transaction.id: day.isoformat() for transaction, _, day in entries if day.month != month_num}
    else:
        carried = {}
        transactions = Transaction.query.filter_by(user_id=user_id).order_by(Transaction.date.desc()).all()

    names = own_names(user_id)
    result = []
    for transaction in transactions:
        category = db.session.get(Category, transaction.category_id)
        name = display_name(transaction, names)

        result.append({
            "id": transaction.id,
            "amount": transaction.amount,
            # Aufbereiteter Name; original ist der Text der Bank, falls er davon abweicht
            "description": name,
            "original": transaction.description if name != transaction.description else None,
            "imported": bool(transaction.import_hash),
            "date": transaction.date.strftime('%Y-%m-%d'),
            "end_date": transaction.end_date.strftime('%Y-%m-%d') if transaction.end_date else None,
            "is_recurring": transaction.is_recurring,
            "is_paused": transaction.is_paused,
            # Ab wann pausiert: frühere Monate zählen die Buchung weiter mit
            "paused_at": transaction.paused_at.strftime('%Y-%m-%d') if transaction.paused_at else None,
            "category_id": transaction.category_id,
            "category_name": category.name if category else None,
            "category_type": category.type if category else None,
            "is_transfer": bool(category and category.is_transfer),
            "carried_from": carried.get(transaction.id)
        })

    return jsonify(result), 200


@bp.route('/me/transactions', methods=['POST'])
def add_transaction():
    """
    Neue Buchung (Einnahme oder Ausgabe) in einer eigenen Kategorie anlegen.
    Wenn is_recurring True ist, wird date als Startdatum behandelt und
    die Buchung für jeden Monat ab dann automatisch mitgezählt, bis
    end_date erreicht ist (oder unbegrenzt, falls end_date leer bleibt).
    """
    data = parse_body(TransactionCreate)

    if not get_own(Category, data.category_id):
        raise ApiError(404, 'Kategorie nicht gefunden')

    def to_datetime(value):
        return datetime.combine(value, datetime.min.time()) if value else None

    transaction = Transaction(
        user_id=current_user.id,
        category_id=data.category_id,
        amount=data.amount,
        description=data.description,
        date=to_datetime(data.date),
        is_recurring=data.is_recurring,
        end_date=to_datetime(data.end_date)
    )
    db.session.add(transaction)
    db.session.commit()

    return jsonify({"message": "Buchung gespeichert", "transaction_id": transaction.id}), 201


@bp.route('/me/transactions/<int:transaction_id>', methods=['PUT'])
def update_transaction(transaction_id):
    """
    Kategorie und Beschreibung einer Buchung ändern. Mit same_description gilt das auch für alle
    anderen Buchungen mit derselben bisherigen Beschreibung in derselben Richtung (z.B. alle
    importierten "Vodafone GmbH"). Einnahmen bleiben Einnahmen und Ausgaben Ausgaben: der Betrag
    ist immer positiv gespeichert, die Richtung steckt in der Kategorie.
    Bei importierten Buchungen ist die Beschreibung der angezeigte Name: Der Text der Bank bleibt
    stehen, mit same_description gilt der Name für alle (auch künftige) Buchungen dieses Empfängers.
    """
    data = parse_body(TransactionUpdate)
    transaction = get_own(Transaction, transaction_id)
    if not transaction:
        raise ApiError(404, 'Buchung nicht gefunden')
    category = get_own(Category, data.category_id)
    if not category:
        raise ApiError(404, 'Kategorie nicht gefunden')

    def is_income(category_id):
        found = db.session.get(Category, category_id)
        return found is not None and found.type == 'income'

    income = is_income(transaction.category_id)
    if (category.type == 'income') != income:
        raise ApiError(400, 'Eine Einnahme braucht eine Einkommens-Kategorie, eine Ausgabe eine Ausgaben-Kategorie')

    targets = [transaction]
    old_description = (transaction.description or '').strip().lower()
    imported = bool(transaction.import_hash and old_description)
    if data.same_description and imported:
        # Gleicher Empfänger, auch wenn die Bank ihn anders schreibt
        key = name_key(transaction.description)
        others = Transaction.query.filter(Transaction.user_id == current_user.id, Transaction.id != transaction.id,
                                          Transaction.import_hash.isnot(None)).all()
        targets += [t for t in others if t.description and name_key(t.description) == key and is_income(t.category_id) == income]
    elif data.same_description and old_description:
        others = Transaction.query.filter(
            Transaction.user_id == current_user.id, Transaction.id != transaction.id,
            db.func.lower(db.func.trim(Transaction.description)) == old_description).all()
        targets += [t for t in others if is_income(t.category_id) == income]

    shown = display_name(transaction, own_names(current_user.id))
    for target in targets:
        target.category_id = category.id
        if not imported:
            target.description = data.description
    if imported and data.description != shown:
        if data.same_description and data.description:
            save_names(current_user.id, [(name_key(transaction.description), data.description[:80])])
            transaction.custom_name = None
        else:
            transaction.custom_name = data.description
    db.session.commit()

    message = 'Buchung geändert' if len(targets) == 1 else f'{len(targets)} Buchungen geändert'
    return jsonify({"message": message, "updated": len(targets)}), 200


@bp.route('/me/transactions/<int:transaction_id>', methods=['DELETE'])
def delete_transaction(transaction_id):
    """Eigene Buchung löschen."""
    transaction = get_own(Transaction, transaction_id)

    if not transaction:
        raise ApiError(404, 'Buchung nicht gefunden')

    # Ein Vertrag dazu bleibt bestehen und verliert nur die Verknüpfung
    Contract.query.filter_by(transaction_id=transaction.id).update({Contract.transaction_id: None})
    db.session.delete(transaction)
    db.session.commit()

    return jsonify({"message": "Buchung gelöscht"}), 200


@bp.route('/me/transactions/<int:transaction_id>/toggle-pause', methods=['POST'])
def toggle_transaction_pause(transaction_id):
    """
    Pausiert eine wiederkehrende Buchung, oder setzt sie fort, falls
    sie bereits pausiert war. Beim Pausieren wird paused_at auf den
    aktuellen Zeitpunkt gesetzt, damit vergangene Monate bei der
    Budget-Berechnung unverändert korrekt bleiben.
    """
    transaction = get_own(Transaction, transaction_id)

    if not transaction:
        raise ApiError(404, 'Buchung nicht gefunden')

    if not transaction.is_recurring:
        raise ApiError(400, 'Nur wiederkehrende Buchungen können pausiert werden')

    transaction.is_paused = not transaction.is_paused
    transaction.paused_at = datetime.now() if transaction.is_paused else None

    db.session.commit()

    status = "pausiert" if transaction.is_paused else "fortgesetzt"
    return jsonify({"message": f"Buchung {status}", "is_paused": transaction.is_paused}), 200


@bp.route('/me/budget/summary', methods=['GET'])
def get_budget_summary():
    """
    Gesamtübersicht über das eigene Haushaltsbuch. Nutzt die gemeinsame
    Berechnungslogik aus budget/service.py, die auch der MCP-Server nutzt.
    """
    return jsonify(calculate_budget_summary(current_user.id)), 200


@bp.route('/me/budget/settings', methods=['PUT'])
def update_budget_settings():
    """Ab welchem Tag Einnahmen zum nächsten Monat zählen; leer = nach Kalendermonat."""
    current_user.income_from_day = parse_body(BudgetSettings).income_from_day
    db.session.commit()
    return jsonify({"income_from_day": current_user.income_from_day}), 200


# ─── NAMEN DER EMPFÄNGER ──────────────────────────────────────────────────────

@bp.route('/me/payees/review', methods=['GET'])
def review_payees():
    """Empfänger, deren Name FinTrack nicht sicher erkannt hat, häufigste zuerst."""
    return jsonify(unsure_payees(current_user.id)), 200


@bp.route('/me/payees', methods=['PUT'])
def name_payees():
    """Namen für Empfänger speichern; sie gelten für alle ihre importierten Buchungen."""
    entries = parse_body(PayeeNames).names
    save_names(current_user.id, [(e.key, e.name) for e in entries])
    db.session.commit()
    return jsonify({"message": "Namen gespeichert", "saved": len(entries)}), 200


@bp.route('/me/payees/suggest', methods=['POST'])
@limiter.limit("20 per hour", key_func=current_user_key)
def suggest_payees():
    """KI-Vorschläge für unsichere Empfänger. Speichert nichts."""
    keys = parse_body(PayeeKeys).keys
    try:
        return jsonify({"suggestions": suggest_names(current_user, keys)}), 200
    except Exception as error:
        current_app.logger.warning('KI-Namen fehlgeschlagen: %s', type(error).__name__)
        raise ApiError(502, 'Die KI-Vorschläge sind gerade nicht verfügbar') from error


# ─── KONTOSTÄNDE ──────────────────────────────────────────────────────────────

@bp.route('/me/balances', methods=['GET'])
def get_balances():
    """Eingetragene Kontostände, neueste zuerst, mit der Abweichung zu den Buchungen."""
    return jsonify(CashLedger(current_user.id).entries()), 200


@bp.route('/me/balances', methods=['POST'])
def save_balance():
    """Kontostand eines Tages eintragen; ein vorhandener Wert für diesen Tag wird ersetzt."""
    data = parse_body(BalanceCreate)
    balance = AccountBalance.query.filter_by(user_id=current_user.id, date=data.date).first()
    if balance:
        balance.amount = data.amount
    else:
        db.session.add(AccountBalance(user_id=current_user.id, date=data.date, amount=data.amount))
    db.session.commit()
    return jsonify({"message": "Kontostand gespeichert"}), 201


@bp.route('/me/balances/<int:balance_id>', methods=['DELETE'])
def delete_balance(balance_id):
    balance = get_own(AccountBalance, balance_id)
    if not balance:
        raise ApiError(404, 'Kontostand nicht gefunden')
    db.session.delete(balance)
    db.session.commit()
    return jsonify({"message": "Kontostand gelöscht"}), 200


@bp.route('/me/wealth/history', methods=['GET'])
def get_wealth_history():
    """Gesamtvermögen je Tag aus Cash und Depot für den Vermögensverlauf."""
    return jsonify(wealth_series(current_user.id)), 200
