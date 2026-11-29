"""
insights/news.py - News zu den eigenen Depotpositionen für das Tages-Update.

Ablauf (abends mit dem Tages-Update, insights/service.py):
1. Für jede Position (höchstens MAX_POSITIONS, die wertvollsten zuerst) sucht Tavily
   nach News der letzten 24 Stunden. Tavily bekommt nur Name des Werts, keine Beträge.
2. Vorfilter ohne KI (insights/ranking.py): gleiche Meldungen aus mehreren Quellen werden
   zusammengefasst, Ereignisse zählen mehr als Kauflisten und Kursziele, der Wert muss
   vorkommen; bei starker Kursbewegung des Werts reicht weniger. Bleibt bei keinem Wert etwas
   übrig, entfällt der Aufruf des Modells ganz.
3. gpt-4o-mini liest die übrigen Meldungen und behält nur Kursrelevantes (Zahlen, Prognose,
   Übernahme, Klage, Chefwechsel ...), als einen Satz auf Deutsch pro Wert, mit den
   Nummern der Artikel als Quellen. Ruhige Tage ergeben eine leere Liste.
4. Quellen nimmt FinTrack nur aus den gefundenen Artikeln, nie Links, die sich die KI
   ausdenkt. Tavily liefert News-Links oft als Google-Weiterleitung; die führt zum
   Artikel, verrät aber die Domain nicht. Angezeigt wird deshalb die Schlagzeile.

Kosten: eine Tavily-Suche pro Position und Tag (kostenlos bis etwa 1.000 im Monat),
dazu ein kurzer gpt-4o-mini-Aufruf.
"""

import logging
import os
from typing import List

from pydantic import BaseModel

from fintrack.contracts.terms import today_berlin
from fintrack.extensions import db
from fintrack.insights import ranking
from fintrack.market.service import price_in_eur_on
from fintrack.models import Asset, PriceHistory, UserAsset

logger = logging.getLogger(__name__)

MAX_POSITIONS = 20
RESULTS_PER_POSITION = 3
# So viele Treffer holt Tavily je Wert; der Vorfilter wählt daraus höchstens RESULTS_PER_POSITION Meldungen
SEARCH_RESULTS = 8
SOURCES_PER_ITEM = 3
CONTENT_CHARS = 500
# Treffer dieser Domains sind keine Artikel (z.B. Firmenprofile von Tavily selbst)
SKIP_DOMAINS = ('tavily.com',)

INSTRUCTIONS = """Du filterst Nachrichten zu Wertpapieren für eine private Finanz-App.
Du bekommst pro Wertpapier einige Artikel der letzten 24 Stunden mit Nummer in eckigen Klammern.

Behalte nur Ereignisse, die den Kurs des Wertpapiers bewegen können:
Quartals- oder Jahreszahlen, Prognosen, Übernahmen und Fusionen, Klagen, Strafen oder Regulierung,
Wechsel im Vorstand, Dividenden oder Aktienrückkäufe, große Aufträge, Rückrufe, bei ETFs Änderungen
am Fonds selbst, bei Kryptowährungen Ereignisse am Netzwerk oder große Regulierungsschritte.

Lass weg: bloße Kursbewegungen ("Aktie im Plus"), Chartanalysen, Analystenkommentare und Kursziele,
allgemeine Marktberichte, Werbung, Artikel, die gar nicht von diesem Wertpapier handeln.

Für jedes Wertpapier mit mindestens einem solchen Ereignis: genau ein sachlicher Satz auf Deutsch
(höchstens 30 Wörter), was passiert ist, und die Nummern der Artikel, auf die er sich stützt.
Keine Kauf- oder Verkaufsempfehlung, keine Vermutungen. Wertpapiere ohne solches Ereignis lässt du weg.
Ist an diesem Tag nichts Relevantes dabei, gib eine leere Liste zurück."""


class _Item(BaseModel):
    asset_id: int
    summary: str
    sources: List[int]


class _Answer(BaseModel):
    items: List[_Item]


def _positions(user_id, today):
    """Positionen mit Menge > 0, die wertvollsten zuerst (letzter Schlusskurs, sonst Kaufpreis)."""
    rows = db.session.query(UserAsset, Asset).join(Asset, Asset.id == UserAsset.asset_id) \
        .filter(UserAsset.user_id == user_id, UserAsset.quantity > 0).all()

    def value(row):
        position, asset = row
        price = price_in_eur_on(asset, today) or position.avg_buy_price or 0
        return position.quantity * price

    return [asset for _, asset in sorted(rows, key=value, reverse=True)][:MAX_POSITIONS]


def _query(asset):
    kinds = {'etf': 'ETF', 'crypto': 'Kryptowährung', 'metal': 'Preis'}
    return f'{asset.name} {kinds.get(asset.asset_type, "Aktie")} News'


def _search(query, time_range='day'):
    """
    News bei Tavily als Liste von Treffern (url, title, content, published_date):
    standardmäßig der letzten 24 Stunden, für den Analysten der letzten Woche ('week').
    """
    from langchain_tavily import TavilySearch

    search = TavilySearch(max_results=SEARCH_RESULTS, topic='news', time_range=time_range,
                          api_key=os.getenv('TAVILY_API_KEY'))
    return search.invoke({'query': query}).get('results') or []


def _articles(results):
    """Nur echte, datierte Artikel (jede Adresse einmal); Inhalt gekürzt."""
    articles = []
    for result in results:
        url, title = result.get('url') or '', (result.get('title') or '').strip()
        if not url.startswith('https://') or not title or not result.get('published_date'):
            continue
        if any(domain in url for domain in SKIP_DOMAINS) or any(a['url'] == url for a in articles):
            continue
        articles.append({'url': url, 'title': title[:200],
                         'content': ' '.join((result.get('content') or '').split())[:CONTENT_CHARS]})
    return articles


def day_move_pct(asset):
    """Veränderung des letzten gespeicherten Schlusskurses gegen den davor in Prozent, oder None."""
    rows = PriceHistory.query.filter(PriceHistory.asset_id == asset.id, PriceHistory.price.isnot(None)) \
        .order_by(PriceHistory.date.desc()).limit(2).all()
    if len(rows) < 2 or not rows[1].price:
        return None
    return (rows[0].price / rows[1].price - 1) * 100


def top_stories(asset, results, limit=RESULTS_PER_POSITION, move_pct=None):
    """Die wichtigsten Meldungen aus den Tavily-Treffern eines Werts (insights/ranking.py)."""
    return ranking.rank(asset, _articles(results), limit, move_pct)


def _ask(openai_client, found):
    """found: Liste von (Asset, Meldungen). Meldungen bekommen fortlaufende Nummern."""
    lines, numbered = [], {}
    for asset, stories in found:
        lines.append(f'\nWertpapier {asset.id}: {asset.name} ({asset.symbol})')
        for story in stories:
            number = len(numbered) + 1
            numbered[number] = (asset.id, story)
            article, count = story['article'], len(story['articles'])
            reach = f' (von {count} Quellen gemeldet)' if count > 1 else ''
            lines.append(f'[{number}] {article["title"]}{reach} - {article["content"]}')
    response = openai_client.beta.chat.completions.parse(
        model='gpt-4o-mini',
        messages=[{'role': 'system', 'content': INSTRUCTIONS},
                  {'role': 'user', 'content': '\n'.join(lines)}],
        temperature=0,
        response_format=_Answer,
    )
    return response.choices[0].message.parsed.items, numbered


def collect_depot_news(user_id, openai_client, today=None):
    """
    News zu den Depotpositionen als Liste von
    {asset_id, name, symbol, summary, sources: [{title, url}]}, leer an ruhigen Tagen.
    Ohne Tavily-Schlüssel oder ohne Positionen gibt es keine News.
    """
    if not os.getenv('TAVILY_API_KEY'):
        return []
    today = today or today_berlin()
    found, searched = [], 0
    for asset in _positions(user_id, today):
        try:
            results = _search(_query(asset))
        except Exception as error:
            logger.warning('News-Suche für %s fehlgeschlagen: %s', asset.symbol, error)
            continue
        searched += 1
        stories = top_stories(asset, results, move_pct=day_move_pct(asset))
        if stories:
            found.append((asset, stories))
    logger.info('News-Vorfilter: %s von %s Werten mit wichtigen Meldungen', len(found), searched)
    if not found:
        return []

    items, numbered = _ask(openai_client, found)
    assets = {asset.id: asset for asset, _ in found}
    news = []
    for item in items:
        asset = assets.get(item.asset_id)
        summary = ' '.join(item.summary.split())[:300]
        # Nur Quellen, die zu diesem Wert gefunden wurden; je Meldung alle Artikel, die sie berichten
        stories = [numbered[n][1] for n in dict.fromkeys(item.sources)
                   if n in numbered and numbered[n][0] == item.asset_id]
        if not asset or not summary or not stories or any(n['asset_id'] == asset.id for n in news):
            continue
        articles = list({a['url']: a for story in stories for a in [story['article'], *story['articles']]}.values())
        news.append({'asset_id': asset.id, 'name': asset.name, 'symbol': asset.symbol, 'summary': summary,
                     'sources': [{'title': a['title'], 'url': a['url']} for a in articles[:SOURCES_PER_ITEM]],
                     'coverage': len(articles)})
    return news
