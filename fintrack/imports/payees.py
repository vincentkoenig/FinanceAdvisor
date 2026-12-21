"""
imports/payees.py - Namen der Empfänger: vom Nutzer vergebene (PayeeName), sonst die Regeln aus
imports/names.py, dazu Vorschläge der KI für Texte, die keine Regel sicher liest.

An die KI geht nur auf Knopfdruck der gekürzte Buchungstext ohne IBAN, Nummern, Beträge und ohne
den Namen des Kontoinhabers. Gespeichert wird erst, was der Nutzer bestätigt.
"""

import re
from collections import defaultdict
from typing import List

from pydantic import BaseModel as PydanticBaseModel

from fintrack.extensions import db, get_openai_client
from fintrack.imports.names import MAX_NAME, name_key, read_name
from fintrack.models import PayeeName, Transaction

# So viele Texte höchstens je Anfrage an das Sprachmodell
MAX_SUGGESTIONS = 80
AI_TEXT = 90


def own_names(user_id):
    """Vom Nutzer vergebene Namen: Schlüssel des Empfängers -> Name."""
    return {p.key: p.name for p in PayeeName.query.filter_by(user_id=user_id).all()}


def display_name(transaction, names):
    """Name einer Buchung, wie er in der App steht. Von Hand Gebuchtes bleibt, wie es eingegeben wurde."""
    if transaction.custom_name:
        return transaction.custom_name
    if not transaction.import_hash or not transaction.description:
        return transaction.description
    name, _ = read_name(transaction.description)
    return names.get(name_key(transaction.description), name) or transaction.description


def save_names(user_id, entries):
    """Namen je Schlüssel setzen, vorhandene werden ersetzt. Ohne Commit."""
    stored = {p.key: p for p in PayeeName.query.filter_by(user_id=user_id).all()}
    for key, name in entries:
        if key in stored:
            stored[key].name = name
        else:
            stored[key] = PayeeName(user_id=user_id, key=key, name=name)
            db.session.add(stored[key])


def unsure_payees(user_id):
    """Empfänger, deren Name nicht sicher erkannt wurde und den der Nutzer noch nicht bestätigt hat."""
    names = own_names(user_id)
    groups = defaultdict(list)
    for t in Transaction.query.filter(Transaction.user_id == user_id, Transaction.import_hash.isnot(None),
                                      Transaction.custom_name.is_(None)).all():
        if t.description and not read_name(t.description)[1] and name_key(t.description) not in names:
            groups[name_key(t.description)].append(t)
    result = []
    for key, bookings in groups.items():
        latest = max(bookings, key=lambda b: (b.date, b.id))
        result.append({"key": key, "name": read_name(latest.description)[0], "original": latest.description,
                       "count": len(bookings), "last_date": latest.date.date().isoformat()})
    return sorted(result, key=lambda r: (-r['count'], r['key']))


class _Name(PydanticBaseModel):
    index: int
    name: str


class _Names(PydanticBaseModel):
    names: List[_Name]


INSTRUCTIONS = (
    'Du bekommst nummerierte Buchungstexte eines deutschen Girokontos. Gib zu jedem den kurzen, üblichen Namen des '
    'Geschäfts oder Empfängers zurück (höchstens 40 Zeichen), so wie man ihn im Alltag nennt: ohne Rechtsform, Ort, '
    'Filialnummer, Ländercode und Terminalkürzel, in normaler Groß- und Kleinschreibung. Beispiele: '
    '"HFB ECO IKEA 999 MUSTERSTADT" -> "IKEA", "MUSTERLADEN1234 MUSTERSTADT" -> "Musterladen". Wörter mit einem Leerzeichen '
    'mittendrin ("Rund funk") sind durch Zeilenumbrüche getrennt. Erfinde nichts: Ist kein Name erkennbar, gib den Text gekürzt zurück.'
)


def mask_text(text, owner_words=()):
    """Buchungstext für die KI: ohne IBAN, Nummern, Beträge, Mailadressen und Namen des Kontoinhabers."""
    text = re.sub(r'\S+@\S+', ' ', text or '')
    text = re.sub(r'\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{2,4}){3,}', ' ', text)
    text = re.sub(r'\S*\d[\d.,/-]{3,}\S*', ' ', text)
    text = re.sub(r'\b\d+[.,]\d{2}\b', ' ', text)
    for word in owner_words:
        text = re.sub(rf'\b{re.escape(word)}\b', ' ', text, flags=re.I)
    return ' '.join(text.split())[:AI_TEXT]


def suggest_names(user, keys):
    """KI-Vorschläge für unsichere Empfänger: [{"key", "name"}], nur für Schlüssel aus der eigenen Prüfliste."""
    owner = [w for w in re.split(r'[^A-Za-zÄÖÜäöüß]+', f'{user.username or ""} {(user.email or "").split("@")[0]}') if len(w) >= 3]
    wanted = set(keys)
    payees = [p for p in unsure_payees(user.id) if p['key'] in wanted][:MAX_SUGGESTIONS]
    texts = [(p['key'], mask_text(p['original'], owner)) for p in payees]
    texts = [(key, text) for key, text in texts if text]
    if not texts:
        return []
    response = get_openai_client().beta.chat.completions.parse(
        model="gpt-4o-mini",
        messages=[{"role": "system", "content": INSTRUCTIONS},
                  {"role": "user", "content": '\n'.join(f'{i}: {text}' for i, (_, text) in enumerate(texts))}],
        temperature=0,
        response_format=_Names,
    )
    result = {}
    for item in response.choices[0].message.parsed.names:
        name = ' '.join(item.name.split())[:MAX_NAME].strip()
        if 0 <= item.index < len(texts) and name:
            result[texts[item.index][0]] = name
    return [{"key": key, "name": name} for key, name in result.items()]
