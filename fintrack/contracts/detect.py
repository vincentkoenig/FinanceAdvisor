"""
contracts/detect.py - Verträge in importierten Kontoumsätzen erkennen.

Kommt dieselbe Abbuchung regelmäßig (monatlich, vierteljährlich, halbjährlich
oder jährlich) mit ähnlichem Betrag, ist das sehr wahrscheinlich ein Vertrag.
Die Vorschläge werden nur berechnet, nie gespeichert; angelegt wird ein Vertrag
erst, wenn der Nutzer ihn bestätigt. Gespeichert wird nur, welche Vorschläge der
Nutzer ausgeblendet hat (ContractSuggestionDismissal).
"""

import re
from fintrack.contracts.series import Charge, close, find_series
from fintrack.imports.bank_service import words
from fintrack.imports.names import read_name
from fintrack.imports.payees import own_names
from fintrack.models import Category, Contract, ContractSuggestionDismissal, Transaction

# Wörter in der Kategorie -> Art des Vertrags (wie die Standardkategorien des Haushaltsbuchs)
KIND_WORDS = [
    ('insurance', ('versicherung', 'haftpflicht', 'kfz')),
    ('energy', ('strom', 'gas', 'nebenkosten', 'energie')),
    ('telecom', ('handy', 'internet', 'telefon', 'mobilfunk')),
    ('subscription', ('streaming', 'abo')),
    ('fitness', ('fitness', 'sport')),
    ('loan', ('kredit', 'leasing', 'darlehen')),
]

# Regelmäßige Überweisungen an Broker oder aufs Depot sind Sparen, kein Vertrag: Sie lassen sich
# jederzeit ändern oder aussetzen und gehören nicht zu den Fixkosten.
SAVING_PATTERN = re.compile(
    r'trade ?republic|scalable|smartbroker|justtrade|flatex|finanzen\.net zero'
    r'|\b(etf|sparplan\w*|depot\w*|wertpapier\w*|geldanlage|invest\w*|sparen)\b'
)


def _is_saving(*texts):
    return bool(SAVING_PATTERN.search(' '.join(t or '' for t in texts).lower()))


# Regelmäßig, aber kein Vertrag: Abrechnungen der Kreditkarte, Entgelte und Buchungen der Bank selbst
NOT_A_CONTRACT = re.compile(r'kreditkarte|^(?:kontoabschluss|bankentgelt|depotpreis|bargeldauszahlung|wertpapiergeschäft)$')
# Wörter, die zu vielen Empfängern passen und darum nichts verbinden
GENERIC = {'paypal', 'klarna', 'versicherung', 'versicherungen', 'service', 'services', 'bank', 'online', 'payment',
           'payments', 'com', 'gmbh', 'filiale'}


def _norm(text):
    return ' '.join((text or '').lower().split())


def _kind(*texts):
    text = ' '.join(t or '' for t in texts).lower()
    for kind, hints in KIND_WORDS:
        if any(hint in text for hint in hints):
            return kind
    return 'other'


def _marks(text):
    return frozenset(words(text) - GENERIC)


def dismissed_keys(user_id):
    return {d.key for d in ContractSuggestionDismissal.query.filter_by(user_id=user_id).all()}


def _is_known(names, amount, contracts, only_amount):
    """
    Gibt es zu diesen Empfängernamen schon einen Vertrag? Entweder steht der ganze Name in Vertrag
    oder Anbieter, oder der Vertragsname steckt im Empfänger und der Betrag passt. Bucht ein
    Empfänger mehrere Verträge ab (only_amount), muss der Betrag immer passen.
    """
    for contract in contracts:
        same_amount = close(amount, contract.amount)
        if only_amount and not same_amount:
            continue
        both = words(contract.name) | words(contract.provider)
        for name in names:
            marks = words(name)
            if marks and (marks <= both or (same_amount and _marks(contract.name) and _marks(contract.name) <= marks)):
                return True
    return False


def contract_suggestions(user_id):
    """
    Wiederkehrende Ausgaben aus importierten Umsätzen, für die es noch keinen Vertrag gibt. Ein
    Vorschlag nennt Name, letzten Betrag, Zahlweise, erste und letzte Abbuchung sowie die vermutete
    Art. ended heißt: Die nächste Abbuchung ist ausgeblieben, der Vertrag läuft wohl nicht mehr
    (gemessen am neuesten importierten Umsatz, nicht am heutigen Tag).
    Ein Vorschlag kann mehrere Empfängernamen umfassen (keys, aliases); ausgeblendet ist er, sobald
    einer seiner Schlüssel ausgeblendet wurde.
    """
    categories = {c.id: c for c in Category.query.filter_by(user_id=user_id).all()}
    given = own_names(user_id)
    charges, labels, latest = [], {}, None
    for booking in Transaction.query.filter(Transaction.user_id == user_id, Transaction.import_hash.isnot(None),
                                            Transaction.is_recurring.is_(False)).all():
        latest = max(latest or booking.date, booking.date)
        category = categories.get(booking.category_id)
        if category is None or category.type == 'income' or category.is_transfer:
            continue
        name, _ = read_name(booking.description)
        parent = categories.get(category.parent_id)
        if _is_saving(booking.description, category.name, parent.name if parent else '') \
                or NOT_A_CONTRACT.search(name.lower()) or NOT_A_CONTRACT.search(category.name.lower()):
            continue
        key = name.lower()[:200]
        labels[key] = given.get(key, name)
        charges.append(Charge(booking.date.date(), booking.amount, key, category.type == 'fixed_expense', _marks(name), booking))

    contracts = Contract.query.filter_by(user_id=user_id).all()
    dismissed = dismissed_keys(user_id)

    result = []
    for series in find_series(charges):
        # Mehrere Abos beim selben Empfänger: jedes für sich ausblendbar
        keys = [f'{series.keys[0][:180]} #{series.amount:.2f}'] if series.split else series.keys
        texts = {_norm(c.booking.description)[:200] for c in series.charges}
        if dismissed.intersection(keys) or (not series.split and dismissed & texts):
            continue
        names = [labels[key] for key in series.keys]
        if _is_known(names + series.keys, series.amount, contracts, series.split):
            continue
        category = categories[series.charges[-1].booking.category_id]
        parent = categories.get(category.parent_id)
        result.append({
            "key": keys[0],
            "keys": keys,
            "name": names[0],
            "aliases": names[1:],
            "amount": series.amount,
            "interval": series.interval,
            "first_date": series.charges[0].day.isoformat(),
            "last_date": series.last_day.isoformat(),
            "count": len({c.day for c in series.charges}),
            "category_id": category.id,
            "category_name": category.name,
            "kind": _kind(category.name, parent.name if parent else '', names[0]),
            "ended": series.ended(latest.date()),
        })
    result.sort(key=lambda s: (s['ended'], -s['amount']))
    return result
