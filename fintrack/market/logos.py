"""
market/logos.py - Logos der Unternehmen, ETFs und Kryptowährungen (Quelle: Parqet).

Der Server holt sie und legt sie in asset_logo ab. So erfährt der Logo-Dienst nur, dass FinTrack
ein Symbol abfragt, nicht wessen Depot es ist. Gibt es kein Logo, bleibt es in der App beim Kürzel.
"""

import re
from datetime import datetime, timedelta
from urllib.parse import quote

import requests
from sqlalchemy.exc import IntegrityError

from fintrack.extensions import db
from fintrack.models import Asset, AssetLogo

URL = 'https://assets.parqet.com/logos'
TIMEOUT = 5
MAX_BYTES = 200_000
PNG = b'\x89PNG\r\n\x1a\n'
# So lange gilt ein Logo, und so lange wird nach einem fehlenden nicht noch einmal gefragt
KEEP = timedelta(days=60)
RETRY = timedelta(days=14)


def _address(symbol):
    crypto = re.fullmatch(r'([A-Z0-9]{2,10})-(?:EUR|USD)', symbol)
    path = f'crypto/{crypto.group(1)}' if crypto else f'symbol/{quote(symbol, safe=".")}'
    return f'{URL}/{path}?format=png&size=100'


def _fetch(symbol):
    """PNG, None wenn es keins gibt. Wirft requests.RequestException, wenn die Quelle nicht antwortet."""
    response = requests.get(_address(symbol), timeout=TIMEOUT, allow_redirects=False)
    if response.status_code == 404:
        return None
    response.raise_for_status()
    image = response.content
    return image if image.startswith(PNG) and len(image) <= MAX_BYTES else None


def asset_logo(symbol):
    """Logo als PNG oder None. Fragt nur nach Symbolen, die FinTrack als Asset kennt."""
    stored = db.session.get(AssetLogo, symbol)
    if stored and datetime.now() - stored.fetched_at < (KEEP if stored.image else RETRY):
        return stored.image
    if not Asset.query.filter_by(symbol=symbol).first():
        return None
    try:
        image = _fetch(symbol)
    except requests.RequestException:
        return stored.image if stored else None
    if image is None and stored:
        image = stored.image
    # merge statt add: zwei Anfragen können dasselbe Logo gleichzeitig holen
    db.session.merge(AssetLogo(symbol=symbol, image=image, fetched_at=datetime.now()))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
    return image
