"""
imports/names.py - Kurze, lesbare Namen für importierte Buchungen, ohne KI und ohne Datenbank.

Aus "PayPal Europe S.a.r.l. et C ie S.C.A 10551/PP.3 184.PP/. Google Payment Ire land Ltd., Ihr
Einkauf bei ..." wird "Google Payment (PayPal)". Der Originaltext bleibt in der Buchung stehen,
der Name wird bei jeder Anzeige neu berechnet (oder kommt aus PayeeName, wenn der Nutzer ihn
vergeben hat, siehe imports/payees.py).

read_name gibt zusätzlich an, ob das Ergebnis sicher ist. Unsichere Namen landen in der Liste
"Namen prüfen" im Haushaltsbuch.
"""

import re
from functools import lru_cache

# Manche Banken liefern den Namen in Zeilen zu 27 Zeichen; beim Zusammenfügen entsteht mitten im
# Wort ein Leerzeichen ("Barmenia Krankenversicherun g AG")
LINE = 27
MAX_NAME = 40
# So viele Wörter darf ein erkannter Name höchstens haben, sonst steckt wohl noch Text darin
MAX_WORDS = 5

_LABEL = re.compile(r'^(?:IM\s+AUFTR\.?\s?V\.|EMPF(?:Ä|AE)NGER|AUFTRAGGEBER)\s*:?\s*', re.I)
# Ab hier folgen Referenzen, Nummern und Kennwörter, kein Name mehr
_END = re.compile(
    r'\s*(?:\b[A-Z]{2}\d{2}\s?[A-Z0-9]{4}\s?\d{4}|\bIBAN\b|\bBIC\b|\bKUND\s?ENREF|\bMANDAT\s?S?\s?REF|\bGL(?:Ä|AE)UB|'
    r'\bUmsatzref|\bAuftragsnr|\bVERWENDUNGSZWECK|\bVertrag\b|\bVers\.?\s?Nr|\bKd\.?\s?Nr|\bRG[-\s]?Nr|\bRG\s\d|\bRE\d|'
    r'\bZbnr|\bWKN\b|\bOrder-Nr|\bAUFTRAG UM|\bMOBILE \d|\bLOHN\b|\bLfd\.|\bKontakt\b|\bAbrechnung\b|\bAnspruch\b|'
    r'\bTAN\b|\bTXID|\bRechnung\b|\bVielen\s?Da|\bs\s?agt\s?Danke|(?<![A-Za-z])\d{5,}|\b[A-Z]{2,4}\d?-{1,2}\d{3,}|'
    r'\s\d{2}\.\d{2}\.\d{2,4}|\s\d{2}\.\d{4}\b|\s/|\b(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{12,}|\b[0-9a-f]{8}-[0-9a-f]{3})', re.I)
_PAYPAL = re.compile(r'(?:/\.\s*([^,]{2,60}?)\s*,\s*Ihr\b|Ihr\s?E\s?inkauf\s?be\s?i\s+(.+?)(?:\s+KUND\s?ENREF|,|$))', re.I)
_KLARNA = re.compile(r'Purchase\s+at\s+(.+?)(?:\s+KUND\s?ENREF|$)', re.I)
_CARD_NUMBER = re.compile(r'\s\d{4}\s?\d{2}X.*$', re.I)

_LEGAL = re.compile(
    r'[\s,]+(?:GmbH\s*&\s*Co\.?\s*(?:KG|OHG)?|GmbH|gGmbH|mbH|AG|SE|KG|KGaA|OHG|UG|S\.?\s?A\.?\s?R\.?\s?L\.?|S\.?C\.?A\.?|S\.\s?A\.?|'
    r'SA|N\.?V\.?|B\.?V\.?|Ltd\.?|Limited|Inc\.?|Co\.?|e\.\s?V\.?|Plc)\.?(?=$|[\s,])', re.I)
_PLACE = re.compile(r'\s+(?:Deutschland|Germany|Europe|Europa|International|Ireland|\(Germany branch\)?)$', re.I)

# Bekannte Namen in vielen Schreibweisen: Muster (am Anfang, ohne Leerzeichen verglichen) -> Name
_KNOWN = [
    ('rundfunkard', 'Rundfunkbeitrag'),
    ('americanexpress', 'American Express'), ('allianzvers', 'Allianz'), ('barmeniakranken', 'Barmenia'),
    ('continentale', 'Continentale'), ('hvbmastercard', 'HVB Mastercard'),
    ('hvbvisa', 'HVB Visa'), ('bundesagenturfürarbeit', 'Bundesagentur für Arbeit'), ('worldpayhpinc', 'HP Instant Ink'),
    ('hpincinstantink', 'HP Instant Ink'), ('hdplus', 'HD+'), ('traderepublic', 'Trade Republic'),
    ('telekomdeutschland', 'Telekom'), ('check24', 'CHECK24'), ('vhvallg', 'VHV'), ('riverty', 'Riverty'),
    ('amazonpayments', 'Amazon'), ('amazoneu', 'Amazon'), ('googlepayment', 'Google'), ('appleservices', 'Apple'),
    ('rewe', 'REWE'), ('lidl', 'Lidl'), ('aldisued', 'ALDI Süd'), ('aldinord', 'ALDI Nord'), ('edeka', 'EDEKA'),
    ('dmdrogerie', 'dm'), ('rossmann', 'Rossmann'), ('kaufland', 'Kaufland'), ('pennymarkt', 'Penny'),
    ('netflix', 'Netflix'), ('spotify', 'Spotify'), ('vodafone', 'Vodafone'), ('dbvertrieb', 'Deutsche Bahn'),
    ('arag', 'ARAG'), ('badiebayerische', 'Die Bayerische'),
]
# Der Rundfunkbeitrag kommt je nach Land unter dem Namen der Rundfunkanstalt
_BROADCAST = re.compile(r'ardzdf|^(?:hessischer|bayerischer|norddeutscher|westdeutscher|mitteldeutscher|südwest)rundfunk')
# Zahlungsdienste: ohne Händler sagt der Name nichts über den Zweck
PAYMENT_SERVICES = {'paypal', 'klarna', 'amazon', 'riverty', 'visa', 'mastercard', 'hvb mastercard', 'hvb visa',
                    'american express', 'sumup', 'unzer', 'worldpay'}


# Kartenzahlungen: Kassendienst davor, Land und Postleitzahl dahinter
_CARD_PREFIX = re.compile(r'^(?:SumUp|Zettle)\s?_?\s?\*\s?', re.I)
_CARD_SUFFIX = re.compile(r'\s+(?:(?:am|a\.?)\s+)?(?:DE|DEU\d*(?:DEU|HE)?|ELV|OLV)$', re.I)


def _join_lines(text):
    """Trennt die Bank ein Wort nach 27 Zeichen, kommt es wieder zusammen."""
    if len(text) <= LINE + 1 or text[LINE] != ' ' or not text[LINE - 1].isalpha() or not text[LINE + 1].isalpha():
        return text
    before, after = text[LINE - 1], text[LINE + 1]
    # Klein auf klein oder groß auf groß ist ein getrenntes Wort, klein auf groß ein neues
    return text[:LINE] + text[LINE + 1:] if before.islower() == after.islower() else text


def _known(name):
    bare = re.sub(r'[^a-zäöüß0-9]', '', name.lower())
    for pattern, label in _KNOWN:
        if bare.startswith(pattern):
            return label
    return None


def _tidy(name):
    """Rechtsform, Länderzusatz und Wiederholungen weg, GROSSBUCHSTABEN lesbar."""
    name = ' '.join(name.split()).strip(' ,.-/:;')
    known = _known(name)
    if known:
        return known
    legal = _LEGAL.search(name)
    if legal and legal.start() >= 2:
        name = name[:legal.start()]
    name = _CARD_SUFFIX.sub('', _CARD_PREFIX.sub('', _PLACE.sub('', name))).strip(' ,.-/:;')
    words = name.split(' ')
    # "Trade Republic Trade Republic": ab der Wiederholung ist es der Zweck
    if len(words) > 1 and words[0].lower() in [w.lower() for w in words[1:]]:
        words = words[:[w.lower() for w in words].index(words[0].lower(), 1)]
    if len(words) > 1 and name.isupper():
        words = [w if len(w) <= 3 else '-'.join(p.capitalize() for p in w.split('-')) for w in words]
    return ' '.join(words)


def _cut(name):
    return name if len(name) <= MAX_NAME else name[:MAX_NAME].rsplit(' ', 1)[0]


@lru_cache(maxsize=8192)
def read_name(text):
    """(Name, sicher) zu einem importierten Buchungstext."""
    text = _LABEL.sub('', _join_lines(' '.join((text or '').split())), count=1)
    if not text:
        return '', True
    # Schon beim Import aufbereitet: "PayPal · Netflix.com"
    if 'kfz-steuer' in text.lower():
        return 'Kfz-Steuer', True
    if _BROADCAST.search(re.sub(r'[^a-zäöü]', '', text.lower())):
        return 'Rundfunkbeitrag', True
    if text.lower().startswith('paypal'):
        shop = re.match(r'PayPal\s·\s(.+)$', text, re.I) or _PAYPAL.search(text)
        merchant = _tidy(next((g for g in shop.groups() if g), '')) if shop else ''
        if merchant and not re.match(r'(?:KUND|MANDAT)', merchant, re.I):
            return _cut(f'{merchant} (PayPal)'), True
        return 'PayPal', True
    if text.lower().startswith('klarna'):
        shop = _KLARNA.search(text)
        return (_cut(f'{_tidy(shop.group(1))} (Klarna)') if shop else 'Klarna'), True
    known = _known(text)
    if known:
        return known, True
    end = _END.search(text)
    if end and end.start() >= 3:
        raw = text[:end.start()]
    else:
        raw, end = _CARD_NUMBER.sub('', text), None
    name = _tidy(raw)
    if len(name) < 2:
        return _cut(text), False
    sure = len(name) <= MAX_NAME and len(name.split()) <= MAX_WORDS and not re.search(r'\d{4,}', name)
    return _cut(name), sure


def name_key(text):
    """Schlüssel des Empfängers: gleiche Namen in anderer Schreibweise gehören zusammen."""
    return read_name(text)[0].lower()[:200]
