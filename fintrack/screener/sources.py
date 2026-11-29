"""
screener/sources.py - Woher der Screener seine Daten holt. Alles kostenlos und ohne Schlüssel:

- Kurslisten der Indizes: universes.json (einmalig aus Wikipedia/nasdaq.com zusammengestellt)
- Top-Krypto: die größten Coins nach Marktwert bei CoinGecko, ohne Stablecoins sowie verpackte
  und gestakte Kopien; bei Yahoo als SYMBOL-USD. Ist CoinGecko nicht erreichbar, gilt FALLBACK_CRYPTO.
- Tageskurse: yfinance im Sammelabruf (Pakete zu BATCH Werten)
- Quartalszahlen: für US-Werte der Kalender von nasdaq.com (ein Abruf je Tag der nächsten Woche),
  für deutsche Werte yfinance je Aktie (market/yahoo.py)

Getrennt von der Rechnung (screener/service.py), damit Tests nie ins Netz gehen.
"""

import json
import logging
import os
from datetime import timedelta

import requests

from fintrack.market import yahoo

logger = logging.getLogger(__name__)

BATCH = 100
TIMEOUT = 20
HEADERS = {'User-Agent': 'Mozilla/5.0 (compatible; FinTrack screener)', 'Accept': 'application/json'}
COINGECKO_URL = 'https://api.coingecko.com/api/v3/coins/markets'
NASDAQ_EARNINGS_URL = 'https://api.nasdaq.com/api/calendar/earnings'
CRYPTO_COUNT = 50
# Yahoo kennt nicht jeden jungen Coin: mehr Kandidaten holen, der Scan behält die ersten 50 mit Kursen
CRYPTO_CANDIDATES = 80
NOT_COINS = ('usd', 'dollar', 'euro', 'wrapped', 'staked', 'bridged', 'gold', 'tether', 'restaked', 'liquid')
STABLE_SYMBOLS = {'usdt', 'usdc', 'dai', 'usde', 'fdusd', 'tusd', 'usdd', 'pyusd', 'usds', 'busd', 'frax', 'usd1',
                  'rlusd', 'susde', 'usdtb', 'buidl', 'xaut', 'paxg', 'eurc', 'usd0', 'gusd', 'lusd', 'bsc-usd',
                  'gho', 'usdg', 'usdf', 'usdx', 'crvusd', 'eure', 'eurs'}
FALLBACK_CRYPTO = [
    ('BTC', 'Bitcoin'), ('ETH', 'Ethereum'), ('XRP', 'XRP'), ('BNB', 'BNB'), ('SOL', 'Solana'), ('DOGE', 'Dogecoin'),
    ('TRX', 'TRON'), ('ADA', 'Cardano'), ('LINK', 'Chainlink'), ('AVAX', 'Avalanche'), ('XLM', 'Stellar'),
    ('SUI', 'Sui'), ('HBAR', 'Hedera'), ('BCH', 'Bitcoin Cash'), ('LTC', 'Litecoin'), ('DOT', 'Polkadot'),
    ('TON', 'Toncoin'), ('UNI', 'Uniswap'), ('XMR', 'Monero'), ('NEAR', 'NEAR Protocol'),
]


def index_universes():
    """{'dax': [(Symbol, Name), ...], 'mdax': ..., 'sp500': ..., 'ndx': ...}"""
    path = os.path.join(os.path.dirname(__file__), 'universes.json')
    with open(path, encoding='utf-8') as file:
        data = json.load(file)
    return {key: [tuple(row) for row in rows] for key, rows in data.items() if not key.startswith('_')}


def is_coin(symbol, name):
    """Echte Kryptowährung, kein Stablecoin und keine verpackte oder gestakte Kopie."""
    lower = name.lower()
    return symbol.lower() not in STABLE_SYMBOLS and not any(word in lower for word in NOT_COINS)


def crypto_universe():
    """[(Yahoo-Symbol, Name)] der größten Kryptowährungen nach Marktwert (bis CRYPTO_CANDIDATES Kandidaten)."""
    try:
        response = requests.get(COINGECKO_URL, params={'vs_currency': 'usd', 'order': 'market_cap_desc', 'per_page': 150, 'page': 1},
                                headers=HEADERS, timeout=TIMEOUT)
        response.raise_for_status()
        coins = [(c['symbol'], c['name']) for c in response.json() if c.get('symbol') and c.get('name')]
    except Exception as error:
        logger.warning('CoinGecko nicht erreichbar, nehme die feste Liste: %s', error)
        coins = [(s, n) for s, n in FALLBACK_CRYPTO]
    result = []
    for symbol, name in coins:
        if is_coin(symbol, name) and len(result) < CRYPTO_CANDIDATES:
            result.append((f'{symbol.upper()}-USD', name))
    return result


def _frame_rows(frame):
    rows = []
    for timestamp, row in frame.iterrows():
        values = [row.get('Open'), row.get('High'), row.get('Low'), row.get('Close'), row.get('Volume')]
        if any(v is None or v != v for v in values[:4]):
            continue
        volume = values[4] if values[4] == values[4] and values[4] is not None else 0
        rows.append((timestamp.date(), float(values[0]), float(values[1]), float(values[2]), float(values[3]), float(volume)))
    return rows


def download_history(symbols):
    """Symbol -> [(Tag, Eröffnung, Hoch, Tief, Schluss, Volumen)] für gut 14 Monate, in Paketen."""
    import yfinance as yf

    result = {}
    for start in range(0, len(symbols), BATCH):
        chunk = symbols[start:start + BATCH]
        try:
            frame = yf.download(chunk, period='14mo', interval='1d', group_by='ticker', auto_adjust=False,
                                threads=True, progress=False)
        except Exception as error:
            logger.warning('Sammelabruf fehlgeschlagen (%s Werte): %s', len(chunk), error)
            continue
        for symbol in chunk:
            try:
                part = frame[symbol] if len(chunk) > 1 else frame
            except KeyError:
                continue
            rows = _frame_rows(part)
            if rows:
                result[symbol] = rows
    return result


def us_earnings(today, days=7):
    """US-Symbol -> Tag der Quartalszahlen in den nächsten days Tagen (Kalender von nasdaq.com)."""
    found = {}
    for offset in range(days + 1):
        day = today + timedelta(days=offset)
        try:
            response = requests.get(NASDAQ_EARNINGS_URL, params={'date': day.isoformat()}, headers=HEADERS, timeout=TIMEOUT)
            response.raise_for_status()
            rows = ((response.json().get('data') or {}).get('rows')) or []
        except Exception as error:
            logger.warning('Zahlen-Kalender von nasdaq.com für %s nicht abrufbar: %s', day, error)
            continue
        for row in rows:
            symbol = str(row.get('symbol') or '').replace('.', '-')
            if symbol:
                found.setdefault(symbol, day)
    return found


def stock_earnings(symbols):
    """Symbol -> nächster Zahlentermin laut yfinance (je Aktie ein Abruf; für die deutschen Indizes)."""
    found = {}
    for symbol in symbols:
        day = yahoo.fetch_calendar(symbol).get('earnings')
        if day:
            found[symbol] = day
    return found
