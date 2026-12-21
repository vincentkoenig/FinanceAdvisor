"""
models.py - Datenbankmodelle für den FinanceAdvisor
Enthält alle SQLAlchemy Modelle für die Datenbank
sowie Pydantic Schemas für das Structured Output des LLMs.
"""

# Standard Library
import secrets

# Third Party
from flask_login import UserMixin
from pydantic import BaseModel as PydanticBaseModel
from typing import List

# Lokale Imports
# db wird in extensions.py angelegt und hier re-exportiert, damit
# bestehende Importe wie "from fintrack.models import db" weiter funktionieren
from fintrack.extensions import db


# ─── SQLALCHEMY MODELLE ───────────────────────────────────────────────────────

class User(UserMixin, db.Model):
    """
    User Tabelle - speichert alle registrierten Nutzer.
    Zentrale Tabelle zu der alle anderen Tabellen eine Verbindung haben.
    is_verified: ob die E-Mail-Adresse per Code bestätigt wurde.
    verification_code: der aktuell gültige 6-stellige Code, wird nach
    erfolgreicher Verifizierung wieder auf None gesetzt.
    verification_code_expires: Ablaufzeitpunkt des Codes, damit alte
    Codes nicht unbegrenzt gültig bleiben.
    verification_attempts: Fehlversuche für den aktuellen Code - nach
    zu vielen Versuchen muss ein neuer Code angefordert werden.
    session_token: steckt in jedem Anmelde-Cookie. Wird er erneuert
    (z.B. beim Ändern des Passworts), sind alle bestehenden Anmeldungen
    auf allen Geräten sofort ungültig.
    """
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String, nullable=False)
    email = db.Column(db.String, nullable=False)
    password = db.Column(db.String)
    age = db.Column(db.Integer)
    gender = db.Column(db.String)
    risk_profile = db.Column(db.String)
    investment_experience = db.Column(db.String)
    monthly_budget = db.Column(db.Float)
    investment_horizon = db.Column(db.String)
    created_at = db.Column(db.DateTime, default=db.func.now())
    is_verified = db.Column(db.Boolean, default=False)
    verification_code = db.Column(db.String)
    verification_code_expires = db.Column(db.DateTime)
    verification_attempts = db.Column(db.Integer, nullable=False, default=0, server_default='0')
    session_token = db.Column(db.String)
    # Gemeinsam veranlagt (verheiratet): Sparerpauschbetrag 2.000 € statt 1.000 €
    tax_joint = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    # Einnahmen ab diesem Tag zählen im Haushaltsbuch zum nächsten Monat (Gehalt am Monatsende);
    # leer = jede Einnahme zählt in ihrem Kalendermonat
    income_from_day = db.Column(db.Integer, default=25, server_default='25')

    def get_id(self):
        """
        Kennung für das Anmelde-Cookie: User-ID plus session_token.
        Flask-Login speichert diesen Wert im Cookie und gibt ihn beim
        nächsten Request an load_user() zurück.
        """
        if not self.session_token:
            self.rotate_session_token()
        return f'{self.id}:{self.session_token}'

    def rotate_session_token(self):
        """Erzeugt ein neues session_token und meldet damit alle Geräte ab."""
        self.session_token = secrets.token_urlsafe(32)


class Asset(db.Model):
    """
    Asset Tabelle - speichert alle verfügbaren Finanzprodukte unabhängig vom Nutzer.
    Apple existiert einmal hier, egal wie viele Nutzer Apple besitzen.
    Assets werden automatisch über yfinance erstellt. Jedes Symbol gibt es
    genau einmal.
    currency: Handelswährung des Symbols (z.B. EUR für SAP.DE, USD für AAPL) -
    Kurse werden in dieser Währung gespeichert und erst beim Anzeigen in Euro
    umgerechnet.
    exchange: Börse laut yfinance, z.B. "XETRA" oder "NASDAQ".
    metadata_updated_at: wann Währung, Börse und Typ zuletzt bei yfinance
    abgefragt wurden (NULL = noch nie, wird beim nächsten Kurs-Update geholt).
    """
    __table_args__ = (db.UniqueConstraint('symbol'),)

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String, nullable=False)
    symbol = db.Column(db.String, nullable=False)
    asset_type = db.Column(db.String)
    currency = db.Column(db.String)
    exchange = db.Column(db.String)
    metadata_updated_at = db.Column(db.DateTime)


class UserAsset(db.Model):
    """
    UserAsset Tabelle - Junction Table zwischen User und Asset.
    Beantwortet: Welcher Nutzer besitzt welches Asset und wie viel?
    Many-to-Many Beziehung: ein Nutzer kann viele Assets haben,
    ein Asset kann vielen Nutzern gehören. Pro Nutzer und Asset gibt es
    genau eine Position - weitere Käufe ändern Menge und Durchschnittspreis.
    """
    __table_args__ = (db.UniqueConstraint('user_id', 'asset_id'),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    asset_id = db.Column(db.Integer, db.ForeignKey('asset.id'))
    quantity = db.Column(db.Float)
    avg_buy_price = db.Column(db.Float)
    bought_at = db.Column(db.DateTime, default=db.func.now())
    status = db.Column(db.String)


class AssetTransaction(db.Model):
    """
    AssetTransaction Tabelle - protokolliert jeden einzelnen Kauf und
    Verkauf eines Assets als eigene Zeile. Im Unterschied zu UserAsset
    (das nur den aktuellen, aggregierten Zustand hält: Gesamtmenge und
    Durchschnittspreis) bleibt hier die vollständige Historie erhalten,
    auch nachdem sich der Durchschnittspreis durch weitere Käufe ändert.
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    asset_id = db.Column(db.Integer, db.ForeignKey('asset.id'))
    type = db.Column(db.String, nullable=False)  # 'buy' oder 'sell'
    quantity = db.Column(db.Float, nullable=False)
    price = db.Column(db.Float, nullable=False)  # Preis pro Einheit zum Zeitpunkt der Transaktion
    date = db.Column(db.DateTime, default=db.func.now())


class SavingsPlan(db.Model):
    """
    SavingsPlan Tabelle - definiert einen wiederkehrenden Sparplan für
    ein bestimmtes Asset. Wird nicht automatisch ausgeführt (Variante B):
    der Nutzer bestätigt jede fällige Ausführung manuell, wodurch eine
    ganz normale AssetTransaction entsteht und last_executed fortgeschrieben wird.
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    asset_id = db.Column(db.Integer, db.ForeignKey('asset.id'))
    amount = db.Column(db.Float, nullable=False)  # Betrag pro Ausführung in EUR
    day_of_month = db.Column(db.Integer, nullable=False)  # Tag im Monat, z.B. 1 für den Ersten
    start_date = db.Column(db.DateTime, default=db.func.now())
    last_executed = db.Column(db.DateTime)  # NULL solange noch nie ausgeführt
    active = db.Column(db.Boolean, default=True)
    # Läuft beim Broker: Käufe kommen nur über den Import, in der App ist nichts zu bestätigen
    via_import = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())


class AssetLogo(db.Model):
    """
    AssetLogo Tabelle - zwischengespeichertes Logo je Symbol, für alle Nutzer gleich.
    image ist NULL, wenn die Quelle keins hat (siehe market/logos.py).
    """
    symbol = db.Column(db.String(30), primary_key=True)
    image = db.Column(db.LargeBinary)
    fetched_at = db.Column(db.DateTime, nullable=False)


class Dividend(db.Model):
    """
    Dividend Tabelle - protokolliert automatisch erkannte und
    verbuchte Dividendenausschüttungen. Verhindert doppelte
    Verbuchung, indem für jedes (asset_id, ex_dividend_date)-Paar
    nur ein Eintrag existieren kann. Verweist zusätzlich auf die
    erzeugte Transaction im Haushaltsbuch.
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    asset_id = db.Column(db.Integer, db.ForeignKey('asset.id'))
    ex_dividend_date = db.Column(db.DateTime, nullable=False)
    amount_per_share = db.Column(db.Float, nullable=False)
    shares_held = db.Column(db.Float, nullable=False)
    total_amount = db.Column(db.Float, nullable=False)
    transaction_id = db.Column(db.Integer, db.ForeignKey('transaction.id'))
    booked_at = db.Column(db.DateTime, default=db.func.now())


class DailyInsight(db.Model):
    """
    DailyInsight Tabelle - speichert einen täglich automatisch
    generierten, kompakten KI-Text mit den wichtigsten Kennzahlen
    und Entwicklungen des Nutzers (Portfolio + Haushaltsbuch).
    Wird vom Scheduler einmal täglich erzeugt und auf der Home-Seite
    angezeigt, damit die App proaktiv Erkenntnisse liefert statt nur
    auf Anfragen zu reagieren.
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=db.func.now())
    # News zu den Depotpositionen als JSON-Text, siehe insights/news.py; leer an ruhigen Tagen
    news = db.Column(db.Text)


class PriceHistory(db.Model):
    """
    PriceHistory Tabelle - speichert die Tages-Schlusskurse aller Assets in
    ihrer Handelswährung (Spalte currency). Genau ein Kurs pro Asset und Tag,
    date ist immer Mitternacht des Handelstags.
    Wird vom Scheduler täglich befüllt und für den Wertverlauf genutzt.
    """
    __table_args__ = (db.UniqueConstraint('asset_id', 'date'),)

    id = db.Column(db.Integer, primary_key=True)
    asset_id = db.Column(db.Integer, db.ForeignKey('asset.id'))
    date = db.Column(db.DateTime, default=db.func.now())
    price = db.Column(db.Float)
    currency = db.Column(db.String)


class ChatHistory(db.Model):
    """
    ChatHistory Tabelle - speichert den gesamten Chatverlauf zwischen Nutzer und LLM.
    Wird benötigt damit das LLM den Kontext des Gesprächs versteht.
    role = 'user'      → Nutzer hat geschrieben
    role = 'assistant' → LLM hat geantwortet
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    message = db.Column(db.Text)
    role = db.Column(db.String)
    created_at = db.Column(db.DateTime, default=db.func.now())


class Watchlist(db.Model):
    """
    Watchlist Tabelle - Assets die der Nutzer beobachtet aber noch nicht besitzt.
    Junction Table zwischen User und Asset, jedes Asset höchstens einmal pro Nutzer.
    Zielkurs (optional, in Euro): target_direction sagt, ob der Kurs von unten
    darüber ('above') oder von oben darunter ('below') gehen soll; ergibt sich beim
    Setzen aus dem aktuellen Kurs. target_hit_at: wann er erreicht und gemeldet wurde.
    """
    __table_args__ = (db.UniqueConstraint('user_id', 'asset_id'),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    asset_id = db.Column(db.Integer, db.ForeignKey('asset.id'))
    added_at = db.Column(db.DateTime, default=db.func.now())
    price_added = db.Column(db.Float)
    target_price = db.Column(db.Float)
    target_direction = db.Column(db.String(5))
    target_hit_at = db.Column(db.DateTime)


class PortfolioAnalysis(db.Model):
    """
    PortfolioAnalysis Tabelle - speichert die KI-generierten Portfolio-Analysen.
    Structured Output vom LLM wird hier als Text gespeichert.
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    total_value = db.Column(db.Float)
    risk_assessment = db.Column(db.Text)
    diversification_score = db.Column(db.Integer)
    summary = db.Column(db.Text)
    recommendations = db.Column(db.Text)
    allocation = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=db.func.now())


class FxRate(db.Model):
    """
    FxRate Tabelle - Wechselkurse pro Tag: rate_to_eur ist der Wert von
    1 Einheit der Währung in Euro (z.B. USD am 2026-10-28: 0.8970).
    Damit werden historische Kurse mit dem Wechselkurs ihres eigenen Tages
    umgerechnet statt mit dem von heute. Ein Eintrag pro Währung und Tag.
    """
    __table_args__ = (db.UniqueConstraint('currency', 'date'),)

    id = db.Column(db.Integer, primary_key=True)
    currency = db.Column(db.String(3), nullable=False)
    date = db.Column(db.Date, nullable=False)
    rate_to_eur = db.Column(db.Float, nullable=False)


# ─── HAUSHALTSBUCH MODELLE ────────────────────────────────────────────────────

class Category(db.Model):
    """
    Category Tabelle - vom Nutzer verwaltbare Kategorien für das Haushaltsbuch.
    Zweistufig über parent_id: Hauptkategorie (parent_id = NULL) und
    Unterkategorie (parent_id verweist auf die Hauptkategorie).
    type unterscheidet zwischen Einkommen, Fixkosten und variablen Ausgaben.
    is_transfer: Umbuchung zwischen eigenen Konten. Zählt für den Kontostand, aber nicht
    als Einnahme oder Ausgabe; die Richtung kommt weiter aus type.
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    name = db.Column(db.String, nullable=False)
    type = db.Column(db.String, nullable=False)  # income, fixed_expense oder variable_expense
    parent_id = db.Column(db.Integer, db.ForeignKey('category.id'))
    is_transfer = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())


class Transaction(db.Model):
    """
    Transaction Tabelle - einzelne Einnahmen und Ausgaben des Nutzers.
    Der Typ (Einkommen/Fixkosten/variable Ausgabe) ergibt sich über die
    verknüpfte Category, wird hier nicht separat gespeichert.
    Wiederkehrende Buchungen (is_recurring = True) werden nur einmal
    gespeichert - date ist dann das Startdatum, end_date optional das Ende.
    Sie werden für jeden Monat dazwischen automatisch mitgezählt,
    ohne dass für jeden Monat ein eigener Eintrag existiert.
    is_paused erlaubt es, eine wiederkehrende Buchung vorübergehend
    auszusetzen, ohne sie zu löschen oder ein festes end_date zu setzen.
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'))
    amount = db.Column(db.Float, nullable=False)
    description = db.Column(db.String)
    date = db.Column(db.DateTime, default=db.func.now())
    is_recurring = db.Column(db.Boolean, default=False)
    end_date = db.Column(db.DateTime)
    is_paused = db.Column(db.Boolean, default=False)
    paused_at = db.Column(db.DateTime)
    # Fingerabdruck eines importierten Kontoumsatzes (imports/bank_service.py), damit
    # derselbe Umsatz bei einem zweiten Import nicht doppelt gebucht wird
    import_hash = db.Column(db.String(40))
    # Name nur für diese importierte Buchung; description behält den Originaltext der Bank
    custom_name = db.Column(db.String(200))

    __table_args__ = (db.UniqueConstraint('user_id', 'import_hash'),)


# ─── VERTRÄGE ─────────────────────────────────────────────────────────────────

class Contract(db.Model):
    """
    Contract Tabelle - laufende Verträge des Nutzers (Versicherungen, Strom,
    Handy, Abos, ...), damit Kosten und Kündigungsfristen im Blick bleiben.
    Laufzeit: Die erste Laufzeit dauert min_term_months ab start_date (leer =
    gleich lang wie eine Verlängerung), danach verlängert sich der Vertrag
    jeweils um renewal_months (leer = endet nach der ersten Laufzeit von selbst).
    Kündigen muss man notice_value Tage/Wochen/Monate vor dem Laufzeitende.
    Die Fristen selbst werden nicht gespeichert, sondern in contracts/terms.py
    immer neu berechnet.
    cancelled_at/end_date: wann gekündigt wurde und wann der Vertrag dadurch endet.
    transaction_id: die wiederkehrende Fixkosten-Buchung im Haushaltsbuch, die zu
    diesem Vertrag gehört. Endet der Vertrag, bekommt sie dasselbe Enddatum.
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String, nullable=False)
    provider = db.Column(db.String)
    category = db.Column(db.String, nullable=False)  # insurance, energy, telecom, subscription, ...
    contract_number = db.Column(db.String)
    amount = db.Column(db.Float, nullable=False)
    interval = db.Column(db.String, nullable=False)  # monthly, quarterly, half_yearly, yearly
    start_date = db.Column(db.Date, nullable=False)
    min_term_months = db.Column(db.Integer)
    renewal_months = db.Column(db.Integer)
    notice_value = db.Column(db.Integer, nullable=False)
    notice_unit = db.Column(db.String, nullable=False)  # days, weeks, months
    cancelled_at = db.Column(db.Date)
    end_date = db.Column(db.Date)
    notes = db.Column(db.String)
    transaction_id = db.Column(db.Integer, db.ForeignKey('transaction.id', ondelete='SET NULL'))
    created_at = db.Column(db.DateTime, default=db.func.now())


class ContractSuggestionDismissal(db.Model):
    """
    ContractSuggestionDismissal Tabelle - vom Nutzer ausgeblendete Vertragsvorschläge.
    key ist der kleingeschriebene Empfängername der Abbuchungen (wie in
    contracts/detect.py). Ein Vorschlag mit mehreren Empfängernamen bleibt
    ausgeblendet, sobald einer davon hier steht.
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    key = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, default=db.func.now())

    __table_args__ = (db.UniqueConstraint('user_id', 'key'),)


class PayeeName(db.Model):
    """
    PayeeName Tabelle - vom Nutzer vergebener oder bestätigter Name eines Empfängers. key ist der
    Schlüssel aus imports/names.name_key; der Name gilt für alle importierten Buchungen mit ihm.
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    key = db.Column(db.String(200), nullable=False)
    name = db.Column(db.String(80), nullable=False)
    created_at = db.Column(db.DateTime, default=db.func.now())

    __table_args__ = (db.UniqueConstraint('user_id', 'key'),)


class CategoryRule(db.Model):
    """
    CategoryRule Tabelle - feste Zuordnung beim Kontoimport: Steht pattern als ganzes Wort
    (kleingeschrieben) im Empfänger, sonst im Verwendungszweck eines Umsatzes derselben
    Richtung (income = Einnahme), schlägt die Vorschau category_id vor.
    Siehe imports/rules.py.
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    pattern = db.Column(db.String(100), nullable=False)
    income = db.Column(db.Boolean, nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('category.id', ondelete='CASCADE'), nullable=False)
    created_at = db.Column(db.DateTime, default=db.func.now())

    __table_args__ = (db.UniqueConstraint('user_id', 'pattern', 'income'),)


class AccountBalance(db.Model):
    """
    AccountBalance Tabelle - vom Nutzer eingetragener echter Kontostand am Ende eines Tages.
    Buchungen allein kennen den Stand nicht: Von hier aus rechnet budget/service.py (CashLedger)
    den Cash-Bestand weiter. Pro Tag ein Eintrag, ein neuer Wert ersetzt den alten.
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    date = db.Column(db.Date, nullable=False)
    amount = db.Column(db.Float, nullable=False)
    created_at = db.Column(db.DateTime, default=db.func.now())

    __table_args__ = (db.UniqueConstraint('user_id', 'date'),)


# ─── TERMINE ──────────────────────────────────────────────────────────────────

class AssetEvent(db.Model):
    """
    AssetEvent Tabelle - der nächste bekannte Termin eines Werts laut yfinance (events/service.py),
    höchstens einer je Art: kind 'earnings' (Quartalszahlen) oder 'ex_dividend' (Ex-Dividenden-Tag).
    eps_estimate: erwarteter Gewinn je Aktie in der Handelswährung (nur bei earnings, oft leer).
    Abgeleitete Daten, jede Nacht neu geholt; gehören nicht in den Export.
    """
    __table_args__ = (db.UniqueConstraint('asset_id', 'kind'),)

    id = db.Column(db.Integer, primary_key=True)
    asset_id = db.Column(db.Integer, db.ForeignKey('asset.id', ondelete='CASCADE'), nullable=False)
    kind = db.Column(db.String(20), nullable=False)
    date = db.Column(db.Date, nullable=False)
    eps_estimate = db.Column(db.Float)
    updated_at = db.Column(db.DateTime, default=db.func.now())


class MarketEvent(db.Model):
    """
    MarketEvent Tabelle - Zinsentscheide der Notenbanken (events/sources.py), für alle Nutzer gleich:
    kind 'fed' oder 'ecb', date der Tag der Entscheidung. Abgeleitete Daten, nicht im Export.
    """
    __table_args__ = (db.UniqueConstraint('kind', 'date'),)

    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(10), nullable=False)
    date = db.Column(db.Date, nullable=False)
    updated_at = db.Column(db.DateTime, default=db.func.now())


# ─── TRADING (ÜBEN) ───────────────────────────────────────────────────────────

class TradingDrawing(db.Model):
    """
    TradingDrawing Tabelle - eine Zeichnung im Chart-Arbeitsplatz (trading/routes.py), pro Nutzer
    und Symbol. kind: 'hline' (waagerechte Linie), 'trend' (Trendlinie), 'fib' (Fibonacci) oder
    'zone' (Preiszone). points: JSON-Liste von {"time", "price"} in der Handelswährung (1 Punkt bei
    hline, sonst 2). Nur bei hline: alert schaltet einen Kursalarm ein; alert_direction 'above'
    oder 'below' (ergibt sich beim Einschalten aus dem aktuellen Kurs), alert_triggered_at: wann
    er ausgelöst hat. Übungsdaten, gehören nicht in den Export.
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    symbol = db.Column(db.String(40), nullable=False)
    kind = db.Column(db.String(10), nullable=False)
    points = db.Column(db.Text, nullable=False)
    alert = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    alert_direction = db.Column(db.String(5))
    alert_triggered_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=db.func.now())


class PaperAccount(db.Model):
    """
    PaperAccount Tabelle - das Spielgeld-Konto eines Nutzers im Probehandel (trading/paper.py), strikt
    getrennt vom echten Depot. Beträge in Euro. fee: Gebühr je ausgeführtem Auftrag.
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, unique=True)
    start_balance = db.Column(db.Float, nullable=False)
    cash = db.Column(db.Float, nullable=False)
    fee = db.Column(db.Float, nullable=False, default=1.0)
    created_at = db.Column(db.DateTime, default=db.func.now())
    reset_at = db.Column(db.DateTime)


class PaperOrder(db.Model):
    """
    PaperOrder Tabelle - ein Auftrag im Probehandel. side 'buy'/'sell', order_type 'market', 'limit'
    oder 'stop'; trigger_price (Limit- bzw. Stop-Kurs) in der Handelswährung. stop_loss/take_profit
    (Handelswährung) gehen bei Kauf auf die Position über. status 'open', 'filled', 'cancelled' oder
    'rejected' (reason sagt warum). Ausgeführt: fill_price (Handelswährung), fx_rate (1 Einheit in Euro),
    fee und amount_eur (Kurswert in Euro ohne Gebühr).
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    symbol = db.Column(db.String(40), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    side = db.Column(db.String(4), nullable=False)
    order_type = db.Column(db.String(6), nullable=False)
    quantity = db.Column(db.Float, nullable=False)
    trigger_price = db.Column(db.Float)
    stop_loss = db.Column(db.Float)
    take_profit = db.Column(db.Float)
    note = db.Column(db.String(300))
    status = db.Column(db.String(10), nullable=False, default='open')
    reason = db.Column(db.String(120))
    currency = db.Column(db.String(10))
    fill_price = db.Column(db.Float)
    fx_rate = db.Column(db.Float)
    fee = db.Column(db.Float)
    amount_eur = db.Column(db.Float)
    created_at = db.Column(db.DateTime, default=db.func.now())
    filled_at = db.Column(db.DateTime)


class PaperPosition(db.Model):
    """
    PaperPosition Tabelle - offene Position im Probehandel (nur Kauf, kein Leerverkauf). avg_price in
    der Handelswährung, cost_eur: gezahlte Euro inklusive Gebühren für die noch gehaltenen Stücke.
    stop_loss/take_profit in der Handelswährung; die Prüfung alle 15 Minuten verkauft bei Erreichen.
    """
    __table_args__ = (db.UniqueConstraint('user_id', 'symbol'),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False)
    symbol = db.Column(db.String(40), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    currency = db.Column(db.String(10))
    quantity = db.Column(db.Float, nullable=False)
    avg_price = db.Column(db.Float, nullable=False)
    cost_eur = db.Column(db.Float, nullable=False)
    stop_loss = db.Column(db.Float)
    take_profit = db.Column(db.Float)
    note = db.Column(db.String(300))
    opened_at = db.Column(db.DateTime, default=db.func.now())


class PaperTrade(db.Model):
    """
    PaperTrade Tabelle - abgeschlossener Trade im Probehandel (Verkauf aus einer Position), für Journal
    und Auswertung. Kurse in der Handelswährung, Euro-Beträge inklusive Gebühren. exit_reason:
    'manual', 'limit', 'stop', 'stop_loss' oder 'take_profit'. note: Begründung beim Kauf.
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    symbol = db.Column(db.String(40), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    currency = db.Column(db.String(10))
    quantity = db.Column(db.Float, nullable=False)
    entry_price = db.Column(db.Float, nullable=False)
    exit_price = db.Column(db.Float, nullable=False)
    cost_eur = db.Column(db.Float, nullable=False)
    proceeds_eur = db.Column(db.Float, nullable=False)
    pnl_eur = db.Column(db.Float, nullable=False)
    exit_reason = db.Column(db.String(12), nullable=False)
    note = db.Column(db.String(300))
    opened_at = db.Column(db.DateTime)
    closed_at = db.Column(db.DateTime, default=db.func.now())


class ScreenerRow(db.Model):
    """
    ScreenerRow Tabelle - Kennzahlen eines Werts aus dem nächtlichen Screener-Scan (screener/service.py),
    eine Zeile je Markt und Symbol, für alle Nutzer gleich. universe: 'dax', 'mdax', 'sp500', 'ndx' oder
    'crypto'. Kurse in der Handelswährung, Veränderungen in Prozent. cross: 'golden' oder 'death', wenn
    sich 50- und 200-Tage-Linie in den letzten 10 Handelstagen gekreuzt haben. Abgeleitete Daten.
    """
    __table_args__ = (db.UniqueConstraint('universe', 'symbol'),)

    id = db.Column(db.Integer, primary_key=True)
    universe = db.Column(db.String(10), nullable=False)
    symbol = db.Column(db.String(40), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    currency = db.Column(db.String(10))
    price = db.Column(db.Float, nullable=False)
    change_1d = db.Column(db.Float)
    change_1m = db.Column(db.Float)
    change_1y = db.Column(db.Float)
    gap_pct = db.Column(db.Float)
    high_52w = db.Column(db.Float)
    low_52w = db.Column(db.Float)
    from_high_pct = db.Column(db.Float)
    from_low_pct = db.Column(db.Float)
    rsi14 = db.Column(db.Float)
    sma50 = db.Column(db.Float)
    sma200 = db.Column(db.Float)
    sma200_rising = db.Column(db.Boolean)
    cross = db.Column(db.String(6))
    rel_volume = db.Column(db.Float)
    earnings_date = db.Column(db.Date)
    as_of = db.Column(db.Date, nullable=False)
    updated_at = db.Column(db.DateTime, default=db.func.now())


# ─── ANALYST ──────────────────────────────────────────────────────────────────

class AnalystSignal(db.Model):
    """
    AnalystSignal Tabelle - wöchentliche Einschätzung eines Werts durch den Analysten
    (analyst/service.py), eine pro Nutzer, Asset und Lauf.
    kind: 'position' (im Depot) oder 'watchlist'. stance: eine der Stufen aus
    analyst/service.py (z.B. 'hold', 'entry'). price: Kurs in Euro bei der Einschätzung,
    damit sich später messen lässt, wie sie sich bewährt hat. indicators: die gerechneten
    Kennzahlen als JSON-Text (analyst/indicators.py).
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    asset_id = db.Column(db.Integer, db.ForeignKey('asset.id'), nullable=False)
    run_date = db.Column(db.Date, nullable=False)
    kind = db.Column(db.String(10), nullable=False)
    stance = db.Column(db.String(20), nullable=False)
    confidence = db.Column(db.String(10), nullable=False)
    reasoning = db.Column(db.Text, nullable=False)
    invalidation = db.Column(db.Text, nullable=False)
    price = db.Column(db.Float, nullable=False)
    indicators = db.Column(db.Text)
    model = db.Column(db.String(60))
    created_at = db.Column(db.DateTime, default=db.func.now())

    __table_args__ = (db.UniqueConstraint('user_id', 'asset_id', 'run_date'),)


# ─── PUSH-BENACHRICHTIGUNGEN ──────────────────────────────────────────────────

class PushSubscription(db.Model):
    """
    PushSubscription Tabelle - ein Gerät (Browser), das Push-Benachrichtigungen bekommt.
    endpoint, p256dh und auth liefert der Browser beim Anmelden (Web Push): An endpoint
    schickt der Server die verschlüsselte Nachricht, p256dh und auth sind die Schlüssel
    dafür. Pro Gerät lässt sich jede Art von Meldung einzeln ein- und ausschalten
    (deadlines, savings_plan, daily_update, price_moves, watchlist, analyst, earnings, trading).
    Gerätedaten gehören nicht in den Export: Auf einem neuen Server meldet sich das
    Gerät einfach neu an.
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    endpoint = db.Column(db.String(1000), nullable=False, unique=True)
    p256dh = db.Column(db.String(200), nullable=False)
    auth = db.Column(db.String(100), nullable=False)
    deadlines = db.Column(db.Boolean, nullable=False, default=True)
    savings_plan = db.Column(db.Boolean, nullable=False, default=True)
    daily_update = db.Column(db.Boolean, nullable=False, default=True)
    price_moves = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    watchlist = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    analyst = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    earnings = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    trading = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    created_at = db.Column(db.DateTime, default=db.func.now())


class Passkey(db.Model):
    """
    Passkey Tabelle - ein Gerät, mit dem sich der Nutzer per Face ID, Touch ID oder
    Fingerabdruck anmeldet (WebAuthn). Der Fingerabdruck bzw. das Gesicht verlässt das
    Gerät nie: Der Server kennt nur den öffentlichen Schlüssel (public_key) und prüft
    damit die Signatur, die das Gerät bei jeder Anmeldung erzeugt.
    credential_id: Kennung des Passkeys (base64url), schickt das Gerät bei der Anmeldung mit.
    sign_count: Zähler des Geräts - springt er zurück, wurde der Schlüssel womöglich kopiert.
    Viele Geräte (iPhone, Android) zählen nicht und schicken immer 0.
    name: Gerätename zum Wiedererkennen in den Einstellungen, z.B. "iPhone".
    Gerätedaten gehören nicht in den Export: Auf einem neuen Server richtet man den
    Passkey einfach neu ein.
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    credential_id = db.Column(db.String(512), nullable=False, unique=True)
    public_key = db.Column(db.LargeBinary, nullable=False)
    sign_count = db.Column(db.Integer, nullable=False, default=0)
    transports = db.Column(db.String(200))
    name = db.Column(db.String(100), nullable=False)
    created_at = db.Column(db.DateTime, default=db.func.now())
    last_used_at = db.Column(db.DateTime)


class PushLog(db.Model):
    """
    PushLog Tabelle - welche Meldung ein Nutzer schon bekommen hat, damit der tägliche
    Lauf nichts doppelt schickt, z.B. 'contract:12:2026-12-31:14' für die Erinnerung
    14 Tage vor der Kündigungsfrist. Siehe push/notify.py.
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    key = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, default=db.func.now())

    __table_args__ = (db.UniqueConstraint('user_id', 'key'),)


# ─── SPARZIELE ────────────────────────────────────────────────────────────────

class SavingsGoal(db.Model):
    """
    SavingsGoal Tabelle - ein Sparziel als Topf vom Kontostand: das Geld bleibt auf dem Konto
    und wird nur gedanklich zurückgelegt. Stand = Summe der Einträge plus die monatliche Rate
    seit rate_since (je angefangenem Monat einmal, höchstens bis zum Zielbetrag).
    target_date ist optional; mit Datum rechnet goals/service.py den nötigen Betrag pro Monat.
    reached_at merkt sich, wann das Ziel erreicht wurde (für die einmalige Push-Meldung).
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    target_amount = db.Column(db.Float, nullable=False)
    target_date = db.Column(db.Date)
    monthly_amount = db.Column(db.Float)
    rate_since = db.Column(db.Date)
    reached_at = db.Column(db.Date)
    created_at = db.Column(db.DateTime, default=db.func.now())


class SavingsGoalEntry(db.Model):
    """
    SavingsGoalEntry Tabelle - eine Einzahlung (positiv) oder Entnahme (negativ) in einen Topf.
    kind 'manual' von Hand, 'rate' wenn beim Ändern der Rate das bisher Angesparte festgeschrieben wird.
    """
    id = db.Column(db.Integer, primary_key=True)
    goal_id = db.Column(db.Integer, db.ForeignKey('savings_goal.id', ondelete='CASCADE'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    date = db.Column(db.Date, nullable=False)
    amount = db.Column(db.Float, nullable=False)
    kind = db.Column(db.String(10), nullable=False, default='manual')
    note = db.Column(db.String(200))
    created_at = db.Column(db.DateTime, default=db.func.now())


# ─── BANKABRUF (ENABLE BANKING) ───────────────────────────────────────────────

class BankConnection(db.Model):
    """
    BankConnection Tabelle - Zugang zu einer Bank über Enable Banking (PSD2).
    status: 'pending' (Anmeldung bei der Bank läuft, state wartet auf den Rücksprung),
    'active', 'expired' (Freigabe abgelaufen, neu bestätigen), 'error'.
    session_id ist die Sitzung bei Enable Banking; ohne den privaten Schlüssel
    des Servers lässt sich damit nichts abrufen. Gehört nicht in den Export.
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    aspsp_name = db.Column(db.String(200), nullable=False)
    aspsp_country = db.Column(db.String(2), nullable=False)
    status = db.Column(db.String(20), nullable=False, default='pending')
    state = db.Column(db.String(64), unique=True)
    session_id = db.Column(db.String(200))
    valid_until = db.Column(db.DateTime)
    last_sync_at = db.Column(db.DateTime)
    last_error = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, default=db.func.now())


class BankAccount(db.Model):
    """
    BankAccount Tabelle - ein Konto aus einem Bankzugang. uid ist die Konto-ID der
    aktuellen Sitzung (ändert sich beim Erneuern), identification_hash bleibt gleich
    und ordnet das Konto nach dem Erneuern wieder zu. synced_until: bis zu welchem
    Buchungstag zuletzt abgerufen wurde (der nächste Abruf überlappt ein paar Tage).
    """
    id = db.Column(db.Integer, primary_key=True)
    connection_id = db.Column(db.Integer, db.ForeignKey('bank_connection.id', ondelete='CASCADE'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    uid = db.Column(db.String(200), nullable=False)
    identification_hash = db.Column(db.String(200), nullable=False)
    name = db.Column(db.String(200))
    iban_last4 = db.Column(db.String(4))
    currency = db.Column(db.String(3))
    enabled = db.Column(db.Boolean, nullable=False, default=True)
    synced_until = db.Column(db.Date)


class BankTransaction(db.Model):
    """
    BankTransaction Tabelle - jeder abgerufene Umsatz genau einmal (ext_key), mit dem,
    was daraus wurde: 'booked' (als Buchung angelegt, transaction_id), 'review' (wartet
    auf Prüfung, mit vorgeschlagener Kategorie), 'covered' (steckt schon in einer
    wiederkehrenden Buchung), 'duplicate' (war schon importiert), 'dismissed' (verworfen).
    So kommt kein Umsatz doppelt, auch wenn sich die Abrufzeiträume überlappen.
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    ext_key = db.Column(db.String(64), nullable=False)
    date = db.Column(db.Date, nullable=False)
    amount = db.Column(db.Float, nullable=False)
    counterparty = db.Column(db.String(500), nullable=False, default='')
    purpose = db.Column(db.String(1000), nullable=False, default='')
    status = db.Column(db.String(20), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('category.id', ondelete='SET NULL'))
    category_source = db.Column(db.String(20))
    transaction_id = db.Column(db.Integer, db.ForeignKey('transaction.id', ondelete='SET NULL'))
    created_at = db.Column(db.DateTime, default=db.func.now())

    __table_args__ = (db.UniqueConstraint('user_id', 'ext_key'),)


# ─── PYDANTIC SCHEMAS ─────────────────────────────────────────────────────────

class AllocationItem(PydanticBaseModel):
    """
    Pydantic Model für ein einzelnes Asset in der Portfolio-Allocation.
    Definiert die Struktur eines einzelnen Eintrags in der Allocation Liste.
    """
    asset: str        # Name des Assets z.B. "Apple"
    value: float      # Wert in EUR z.B. 1500.0
    percentage: float # Prozentualer Anteil am Gesamtportfolio z.B. 100.0


class PortfolioAnalysisSchema(PydanticBaseModel):
    """
    Pydantic Schema für die komplette Portfolio-Analyse.
    Definiert das exakte Format, das das LLM zurückgeben muss.
    Wird als response_format an OpenAI übergeben.
    diversification_score ist bewusst NICHT Teil dieses Schemas -
    er wird serverseitig über den Herfindahl-Hirschman-Index objektiv
    berechnet, statt vom LLM geschätzt zu werden (siehe app.py).
    """
    total_value: float
    currency: str
    allocation: List[AllocationItem]
    risk_assessment: str
    summary: str
    recommendations: list[str]
    disclaimer: str