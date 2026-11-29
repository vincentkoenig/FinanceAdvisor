"""
conftest.py - Gemeinsame pytest-Fixtures für alle Tests.
Stellt eine isolierte, In-Memory-Testdatenbank bereit, damit Tests
niemals gegen die echte lokale Datenbank laufen.
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Zusätzliches Sicherheitsnetz: Auch Code, der die Konfiguration selbst
# über get_config() wählt, landet so in der Testkonfiguration.
os.environ['TESTING'] = '1'

import pytest

from fintrack import create_app
from fintrack.models import db, User, Category

# Die App wird direkt über die Factory gebaut (nicht über app.py), damit
# in den Tests kein Scheduler mit Hintergrundjobs startet.
flask_app = create_app('testing')


@pytest.fixture
def app():
    """
    Stellt die echte Flask-App (mit allen registrierten Routen) bereit,
    die dank TESTING=1 bereits beim Import an eine In-Memory-Datenbank
    gebunden wurde.
    """
    with flask_app.app_context():
        # Sicherheitsnetz: Testlauf sofort abbrechen, falls die
        # tatsächlich genutzte DB-URI aus irgendeinem Grund NICHT auf
        # die In-Memory-Datenbank zeigt.
        actual_uri = str(db.engine.url)
        assert 'memory' in actual_uri, (
            f"SICHERHEITSABBRUCH: Tests würden gegen '{actual_uri}' laufen, "
            f"nicht gegen die In-Memory-Testdatenbank!"
        )

        db.create_all()
        yield flask_app
        db.session.remove()
        db.drop_all()


@pytest.fixture(autouse=True)
def no_real_emails(mocker):
    """Verhindert in allen Tests den echten Versand über Resend."""
    return mocker.patch('fintrack.auth.routes.send_verification_email', return_value=True)


TEST_PASSWORD = 'sicheres-test-passwort'


@pytest.fixture
def make_user(app):
    """
    Legt einen bestätigten Nutzer mit echtem Passwort-Hash an.
    Aufruf: make_user('a@test.com') -> User
    """
    from werkzeug.security import generate_password_hash

    def _make_user(email, password=TEST_PASSWORD):
        # Schnelles Hash-Verfahren nur für Tests - die App selbst nutzt den
        # sicheren (absichtlich langsamen) Standard von werkzeug
        user = User(username=email.split('@')[0], email=email,
                    password=generate_password_hash(password, method='pbkdf2:sha256:1000'),
                    is_verified=True)
        db.session.add(user)
        db.session.commit()
        return user

    return _make_user


@pytest.fixture
def login_client(app):
    """
    Liefert einen Test-Client, der als der angegebene Nutzer angemeldet ist.
    Aufruf: login_client('a@test.com') -> FlaskClient
    """
    def _login_client(email, password=TEST_PASSWORD):
        client = app.test_client()
        response = client.post('/api/v1/auth/login', json={'email': email, 'password': password})
        assert response.status_code == 200, response.get_json()
        return client

    return _login_client


@pytest.fixture
def test_user(app):
    """Legt einen einfachen Test-Nutzer an."""
    user = User(username="testuser", email="test@test.com", password="hashed")
    db.session.add(user)
    db.session.commit()
    return user


@pytest.fixture
def income_category(app, test_user):
    """Legt eine einfache Einkommens-Kategorie für den Test-Nutzer an."""
    category = Category(user_id=test_user.id, name="Gehalt", type="income")
    db.session.add(category)
    db.session.commit()
    return category


@pytest.fixture
def expense_category(app, test_user):
    """Legt eine einfache Ausgaben-Kategorie für den Test-Nutzer an."""
    category = Category(user_id=test_user.id, name="Miete", type="fixed_expense")
    db.session.add(category)
    db.session.commit()
    return category

class FakeYahoo:
    """
    Ersetzt market/yahoo.py in allen Tests, damit nie echte Kurse aus dem
    Netz geladen werden. Tests legen fest, was "yfinance" kennt:
        fake_yahoo.metadata['SAP.DE'] = {...}
        fake_yahoo.closes['SAP.DE'] = [(date, close, 'EUR'), ...]
    """

    def __init__(self):
        self.metadata = {}
        self.last_prices = {}
        self.closes = {}
        self.dividends = {}
        self.quotes = {}
        self.splits = {}
        self.fundamentals = {}
        self.calendars = {}
        self.ohlc = {}
        self.trading = {}
        self.calls = []

    def add_stock(self, symbol, currency='EUR', asset_type='stock', exchange='GER'):
        self.metadata[symbol] = {'currency': currency, 'raw_currency': currency,
                                 'asset_type': asset_type, 'exchange': exchange}

    def fetch_metadata(self, symbol):
        return self.metadata.get(symbol)

    def fetch_last_price(self, symbol):
        return self.last_prices.get(symbol)

    def fetch_daily_closes(self, symbol, start, end=None):
        self.calls.append((symbol, start, end))
        return [row for row in self.closes.get(symbol, [])
                if row[0] >= start and (end is None or row[0] <= end)]

    def fetch_dividends(self, symbol, since):
        return [row for row in self.dividends.get(symbol, []) if row[0] > since]

    def search_quotes(self, query, max_results=15):
        return self.quotes.get(query, [])

    def fetch_splits(self, symbol):
        return self.splits.get(symbol, [])

    def fetch_fundamentals(self, symbol):
        return self.fundamentals.get(symbol)

    def fetch_daily_ohlc(self, symbol, start):
        self.calls.append(('ohlc', symbol, start))
        rows, currency = self.ohlc.get(symbol, ([], None))
        return [row for row in rows if row[0] >= start], currency

    def fetch_ohlc(self, symbol, interval, start):
        self.calls.append(('trading', symbol, interval, start))
        rows, currency = self.trading.get((symbol, interval), ([], None))
        return [row for row in rows if (row[0].date() if hasattr(row[0], 'hour') else row[0]) >= start], currency

    def fetch_calendar(self, symbol):
        return {'earnings': None, 'ex_dividend': None, 'eps_estimate': None, **self.calendars.get(symbol, {})}


@pytest.fixture(autouse=True)
def fake_yahoo(monkeypatch):
    """Alle yfinance-Abfragen laufen gegen FakeYahoo; der Live-Preis-Cache startet leer."""
    from fintrack.market import prices, yahoo

    fake = FakeYahoo()
    for name in ('fetch_metadata', 'fetch_last_price', 'fetch_daily_closes', 'fetch_dividends', 'search_quotes', 'fetch_splits',
                 'fetch_fundamentals', 'fetch_calendar', 'fetch_daily_ohlc', 'fetch_ohlc'):
        monkeypatch.setattr(yahoo, name, getattr(fake, name))
    from fintrack.portfolio import chart
    from fintrack.trading import alerts as line_alerts, chart as trading_chart, paper
    for cache in (prices, chart, trading_chart, paper):
        cache.clear_cache()
    line_alerts.invalidate()
    yield fake
    for cache in (prices, chart, trading_chart, paper):
        cache.clear_cache()
    line_alerts.invalidate()


class _NoNetwork:
    """Ersetzt requests in market/fallback.py: jede Abfrage scheitert wie bei einem Netzausfall."""

    @staticmethod
    def get(*args, **kwargs):
        raise ConnectionError('Kein Netz in Tests (market/fallback.py)')


@pytest.fixture(autouse=True)
def no_fallback_network(monkeypatch):
    """
    Die Ersatzquellen (EZB, CoinGecko, Alpha Vantage) fragen in Tests nie das Netz;
    ohne Schlüssel wartet Alpha Vantage auch nicht auf seine Sekunden-Pause.
    Tests, die eine Quelle prüfen, ersetzen fallback.requests selbst.
    """
    from datetime import datetime

    from fintrack.events import service as events, sources as event_sources
    from fintrack.market import fallback

    monkeypatch.setattr(fallback, 'requests', _NoNetwork)
    # Notenbank-Seiten nie abrufen; die Termin-Abfrage stößt keinen Abruf im Hintergrund an
    monkeypatch.setattr(event_sources, 'requests', _NoNetwork)
    monkeypatch.setitem(events._state, 'last_attempt', datetime.now())
    # Screener: nie ins Netz, kein Scan im Hintergrund durch die Abfrage
    from fintrack.screener import service as screener, sources as screener_sources
    monkeypatch.setattr(screener_sources, 'requests', _NoNetwork)
    monkeypatch.setitem(screener._state, 'last_attempt', datetime.now())
    monkeypatch.delenv('ALPHAVANTAGE_API_KEY', raising=False)
    monkeypatch.delenv('COINGECKO_API_KEY', raising=False)
    # Ohne Schlüssel sucht insights/news.py nie bei Tavily; Tests, die News prüfen, ersetzen _search
    monkeypatch.delenv('TAVILY_API_KEY', raising=False)
    monkeypatch.setattr(fallback, '_found_ids', {})
    monkeypatch.setitem(fallback._alphavantage_state, 'calls', 0)
