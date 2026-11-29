"""
yahoo.py - Einziger Zugriff auf yfinance für Kurse, Metadaten und
Wechselkurse. Alle Werte kommen in der Handelswährung des Symbols zurück -
umgerechnet wird erst in market/service.py.

Bewusst schmal gehalten, damit Tests diese Funktionen durch aufgezeichnete
Daten ersetzen können, ohne echte Netzabfragen.
"""

import logging
from datetime import date, timedelta

import yfinance as yf

logger = logging.getLogger(__name__)

# Manche Börsen notieren in der Untereinheit der Währung:
# London in Pence (GBp), Johannesburg in Cent (ZAc), Tel Aviv in Agorot (ILA).
# Kurse werden dann durch 100 geteilt und in der Hauptwährung gespeichert.
MINOR_UNITS = {'GBp': 'GBP', 'GBX': 'GBP', 'ZAc': 'ZAR', 'ILA': 'ILS'}

# yfinance-Typ -> Asset-Typ der App
ASSET_TYPES = {
    'EQUITY': 'stock',
    'ETF': 'etf',
    'MUTUALFUND': 'etf',
    'CRYPTOCURRENCY': 'crypto',
    'FUTURE': 'metal',      # z.B. Gold (GC=F) und Silber (SI=F)
}

# Ältere Assets wurden mit Kurzbezeichnungen statt yfinance-Symbolen angelegt
SYMBOL_ALIASES = {'GOLD': 'GC=F', 'SILVER': 'SI=F'}


def yahoo_symbol(symbol):
    """Das Symbol, unter dem yfinance ein Asset kennt."""
    return SYMBOL_ALIASES.get(symbol, symbol)


def normalize_currency(currency):
    """
    Gibt (Hauptwährung, Faktor) zurück, z.B. ('GBP', 0.01) für Pence.
    Kurse werden mit dem Faktor multipliziert.
    """
    if currency in MINOR_UNITS:
        return MINOR_UNITS[currency], 0.01
    return (currency or 'EUR').upper(), 1.0


def _fast_info(symbol):
    """
    Kurzinfos eines Symbols, oder None. Bei unbekannten Symbolen wirft
    yfinance einen Fehler (z.B. KeyError 'exchangeTimezoneName'), statt
    nichts zurückzugeben.
    """
    try:
        info = yf.Ticker(yahoo_symbol(symbol)).fast_info
        info.get('currency')  # löst den Abruf aus
        return info
    except Exception as error:
        logger.info('yfinance kennt %s nicht: %s', symbol, error)
        return None


def fetch_metadata(symbol):
    """
    Währung, Typ und Börse eines Symbols. Gibt None zurück, wenn yfinance
    das Symbol nicht kennt.
    """
    info = _fast_info(symbol)
    if info is None:
        return None
    raw_currency = info.get('currency')
    if not raw_currency:
        return None
    currency, _ = normalize_currency(raw_currency)
    return {
        'currency': currency,
        'raw_currency': raw_currency,
        'asset_type': ASSET_TYPES.get(info.get('quoteType'), 'other'),
        'exchange': info.get('exchange'),
    }


def fetch_last_price(symbol):
    """
    Aktueller Kurs in der Hauptwährung des Symbols als (Kurs, Währung),
    oder None, wenn kein Kurs verfügbar ist.
    """
    info = _fast_info(symbol)
    if info is None:
        return None
    try:
        price = info.get('lastPrice')
    except Exception:
        return None
    if price is None:
        return None
    currency, factor = normalize_currency(info.get('currency'))
    return float(price) * factor, currency


def fetch_daily_closes(symbol, start, end=None):
    """
    Tages-Schlusskurse von start bis einschließlich end (Standard: heute)
    als Liste von (Datum, Kurs, Währung) in der Hauptwährung des Symbols.
    Bewusst unbereinigte Schlusskurse (auto_adjust=False): Gezeigt werden
    sollen die Kurse, zu denen tatsächlich gehandelt wurde.
    """
    end = end or date.today()
    ticker = yf.Ticker(yahoo_symbol(symbol))
    history = ticker.history(start=start.isoformat(), end=(end + timedelta(days=1)).isoformat(),
                             auto_adjust=False)
    if history is None or history.empty:
        return []

    currency, factor = normalize_currency(ticker.fast_info.get('currency'))
    closes = []
    for timestamp, close in zip(history.index, history['Close']):
        if close != close:  # NaN - kein Handel an diesem Tag
            continue
        closes.append((timestamp.date(), round(float(close) * factor, 6), currency))
    return closes


def fetch_daily_ohlc(symbol, start):
    """
    Tageskerzen ab start bis heute als Liste von (Datum, Eröffnung, Hoch, Tief, Schluss) in der
    Hauptwährung des Symbols, plus die Währung: ([...], 'EUR'). Wie fetch_daily_closes
    unbereinigt. Tage ohne Handel fehlen. Für den Kurs-Chart (portfolio/chart.py).
    """
    ticker = yf.Ticker(yahoo_symbol(symbol))
    history = ticker.history(start=start.isoformat(), auto_adjust=False)
    if history is None or history.empty:
        return [], None
    currency, factor = normalize_currency(ticker.fast_info.get('currency'))
    candles = []
    for timestamp, row in history.iterrows():
        values = [row['Open'], row['High'], row['Low'], row['Close']]
        if any(value != value for value in values):  # NaN
            continue
        o, h, l, c = (round(float(value) * factor, 6) for value in values)
        candles.append((timestamp.date(), o, max(h, o, c), min(l, o, c), c))
    return candles, currency


def fetch_ohlc(symbol, interval, start):
    """
    Kerzen in beliebiger yfinance-Zeiteinheit ('1h', '1d', '1wk', '1mo') ab start als
    (Liste von (Zeitpunkt, Eröffnung, Hoch, Tief, Schluss, Volumen), Währung). Zeitpunkt ist
    bei Stundenkerzen ein datetime mit Zeitzone, sonst ein date. Kurse in der Hauptwährung.
    Für den Trading-Bereich (trading/chart.py).
    """
    ticker = yf.Ticker(yahoo_symbol(symbol))
    history = ticker.history(start=start.isoformat(), interval=interval, auto_adjust=False)
    if history is None or history.empty:
        return [], None
    currency, factor = normalize_currency(ticker.fast_info.get('currency'))
    candles = []
    for timestamp, row in history.iterrows():
        values = [row['Open'], row['High'], row['Low'], row['Close']]
        if any(value != value for value in values):  # NaN
            continue
        o, h, l, c = (round(float(value) * factor, 6) for value in values)
        volume = row.get('Volume', 0)
        volume = 0 if volume != volume else int(volume)
        when = timestamp.to_pydatetime() if interval == '1h' else timestamp.date()
        candles.append((when, o, max(h, o, c), min(l, o, c), c, volume))
    return candles, currency


def fetch_fx_closes(currency, start, end=None):
    """
    Tageskurse "1 Einheit currency in Euro" (z.B. USD -> 0.897) von start
    bis end als Liste von (Datum, Kurs).
    """
    return [(day, rate) for day, rate, _ in fetch_daily_closes(f'{currency}EUR=X', start, end)]


def fetch_dividends(symbol, since):
    """
    Dividenden pro Aktie nach dem Datum since als Liste von (Ex-Tag, Betrag)
    in der Hauptwährung des Symbols.
    """
    ticker = yf.Ticker(yahoo_symbol(symbol))
    dividends = ticker.dividends
    if dividends is None or dividends.empty:
        return []
    _, factor = normalize_currency(ticker.fast_info.get('currency'))
    return [(timestamp.date(), round(float(amount) * factor, 6))
            for timestamp, amount in dividends.items() if timestamp.date() > since]


def fetch_splits(symbol):
    """
    Aktiensplits als Liste von (Tag, Verhältnis), z.B. (2020-08-31, 5.0) für 5:1. Die Kurshistorie
    von Yahoo ist um Splits bereinigt, Stückzahlen aus alten Abrechnungen müssen es auch sein.
    """
    splits = yf.Ticker(yahoo_symbol(symbol)).splits
    if splits is None or splits.empty:
        return []
    return [(timestamp.date(), float(ratio)) for timestamp, ratio in splits.items() if ratio and ratio > 0]


# Felder aus Ticker.info, die der Analyst als Fundamentaldaten nutzt (analyst/fundamentals.py)
FUNDAMENTAL_FIELDS = (
    'trailingPE', 'forwardPE', 'priceToBook', 'revenueGrowth', 'earningsGrowth', 'profitMargins',
    'returnOnEquity', 'debtToEquity', 'freeCashflow', 'currentPrice', 'currency',
    'recommendationKey', 'numberOfAnalystOpinions', 'targetMeanPrice',
)


def fetch_fundamentals(symbol):
    """
    Fundamentaldaten eines Symbols als dict (nur vorhandene Felder aus FUNDAMENTAL_FIELDS),
    oder None, wenn yfinance nichts liefert. Wirft keine Fehler.
    """
    try:
        info = yf.Ticker(yahoo_symbol(symbol)).info or {}
    except Exception as error:
        logger.info('Keine Fundamentaldaten für %s: %s', symbol, error)
        return None
    values = {key: info[key] for key in FUNDAMENTAL_FIELDS if info.get(key) is not None}
    return values or None


def fetch_calendar(symbol):
    """
    Nächste Termine eines Symbols laut Yahoo: {'earnings': date|None, 'ex_dividend': date|None,
    'eps_estimate': float|None} (EPS in der Hauptwährung). Liefert ein Zeitfenster
    (zwei Daten), zählt das erste. ETFs und Krypto haben keine Termine: dann alles None.
    Der Ex-Dividenden-Tag kann auch der letzte, schon vergangene sein. Wirft keine Fehler.
    """
    empty = {'earnings': None, 'ex_dividend': None, 'eps_estimate': None}
    try:
        ticker = yf.Ticker(yahoo_symbol(symbol))
        calendar = ticker.calendar or {}
    except Exception as error:
        logger.info('Keine Termine für %s: %s', symbol, error)
        return empty
    if not isinstance(calendar, dict):
        return empty

    def as_date(value):
        if isinstance(value, (list, tuple)):
            value = value[0] if value else None
        if hasattr(value, 'date') and callable(value.date):  # datetime oder pandas.Timestamp
            value = value.date()
        return value if isinstance(value, date) else None

    eps = calendar.get('Earnings Average')
    if isinstance(eps, (int, float)) and eps == eps:
        try:
            _, factor = normalize_currency(ticker.fast_info.get('currency'))
        except Exception:
            factor = 1.0
        eps = round(float(eps) * factor, 4)
    else:
        eps = None
    return {'earnings': as_date(calendar.get('Earnings Date')),
            'ex_dividend': as_date(calendar.get('Ex-Dividend Date')),
            'eps_estimate': eps}


def search_quotes(query, max_results=15):
    """
    Rohe Suchtreffer von yfinance für Name, Symbol oder ISIN, in der
    Reihenfolge von Yahoo (Relevanz).
    """
    return yf.Search(query, max_results=max_results, news_count=0).quotes or []
