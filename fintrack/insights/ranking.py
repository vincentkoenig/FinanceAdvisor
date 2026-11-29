"""
insights/ranking.py - Vorfilter für News, bevor sie an das Sprachmodell gehen (insights/news.py,
analyst/service.py). Rein gerechnet, ohne KI, damit unwichtige Treffer gar nicht erst Kosten
verursachen und wichtige nach oben kommen.

Die Idee stammt aus Wickline (github.com/keptaduona/wickline, lib/news.mjs, MIT-Lizenz,
Copyright Wickline contributors): dieselbe Meldung aus mehreren Quellen zusammenfassen und
höher werten, marktbewegende Wörter stärker zählen, Kauflisten schwächer, und Werte mit großer
Kursbewegung bevorzugen. Hier neu geschrieben und auf deutsche und englische Schlagzeilen
zu einzelnen Depotwerten zugeschnitten.

Punktzahl eines Artikels = Schlagwort-Gewicht x Bezug zum Wert. Eine Gruppe gleicher Meldungen
bekommt die beste Punktzahl ihrer Artikel, mal einen Bonus je weiterer Quelle. Behalten werden
Gruppen ab MIN_SCORE; hat sich der Wert heute stark bewegt, reicht MIN_SCORE_ON_MOVE, weil dann
auch eine schwächere Meldung den Grund erklären kann.
"""

import re

# Ereignisse, die einen Kurs bewegen können
HIGH = re.compile(
    r'quartal|jahreszahl|zahlen|bilanz|umsatz|gewinn|verlust|prognose|ausblick|übernahm|übernimmt|fusion|'
    r'klage|strafe|kartell|ermittl|rückruf|vorstand|chef|ceo|cfo|dividend|rückkauf|insolvenz|pleite|'
    r'großauftrag|auftrag|zulassung|abspaltung|börsengang|kapitalerhöhung|stellenabbau|'
    r'earnings|results|revenue|profit|loss|guidance|outlook|forecast|acqui|merger|takeover|lawsuit|'
    r'\bfine[ds]?\b|probe|investigation|recall|buyback|bankrupt|contract|approval|spin-?off|layoffs|'
    r'\bsec\b|\bfda\b|halving|hack|etf-zulassung', re.IGNORECASE)
# Meinungen, Kauflisten, Sammelberichte über viele Werte, Technik und reine Kursseiten: zählen wenig
LOW = re.compile(
    r'kursziel|price target|analyst|rating|einstufung|stocks? to buy|aktien? (jetzt )?kaufen|kaufen oder|'
    r'buy or sell|should you|is it time|\btop \d+|\b(\d+|drei|vier|fünf|sechs|sieben|acht|neun|zehn) '
    r'(aktien|stocks|dividend|werte)|dax-(gewinner|verlierer)|gewinner und verlierer|chartanalyse|charttechnik|'
    r'technische analyse|technical analysis|prediction|vorhersage|sparplan|depot-?check|mein depot|'
    r'aktienkurs|börsenkurs|realtimekurs|realtime-kurs|kurs aktuell|stock price today|quote|\b(isin|wkn)\b|'
    r'\| aktien \d|\| \d{6}\b', re.IGNORECASE)
# Nur eine Kursbewegung, ohne Grund
PRICE_ONLY = re.compile(
    r'im plus|im minus|steigt|fällt|legt zu|gibt nach|springt|bricht ein|rises|falls|jumps|slides|'
    r'climbs|drops|soars|tumbles|shares (are )?(up|down)', re.IGNORECASE)

HIGH_WEIGHT, LOW_WEIGHT, PRICE_WEIGHT = 1.6, 0.4, 0.6
IN_TITLE, IN_TEXT, NOT_FOUND = 1.3, 1.0, 0.5
SOURCE_BONUS, MAX_BONUS = 0.4, 2.0
MIN_SCORE, MIN_SCORE_ON_MOVE = 0.9, 0.6
BIG_MOVE_PCT = 4.0
SAME_STORY = 0.45

# Wörter, die in vielen Namen stecken und nichts über den Wert sagen
GENERIC = {'se', 'ag', 'inc', 'corp', 'corporation', 'plc', 'nv', 'n.v.', 'sa', 'holding', 'holdings', 'group',
           'company', 'co', 'ltd', 'the', 'and', 'etf', 'ishares', 'core', 'ucits', 'acc', 'dist', 'xtrackers',
           'vanguard', 'msci', 'index', 'fund', 'class', 'aktie', 'kga', 'kgaa', 'eur', 'usd'}
STOPWORDS = {'der', 'die', 'das', 'und', 'mit', 'für', 'von', 'auf', 'ist', 'den', 'dem', 'des', 'ein', 'eine',
             'im', 'in', 'zu', 'nach', 'bei', 'aus', 'the', 'and', 'for', 'with', 'from', 'its', 'after', 'over',
             'into', 'news', 'aktie', 'aktien', 'stock', 'stocks', 'shares'}
_WORD = re.compile(r'[a-zäöüß0-9]+', re.IGNORECASE)


def name_tokens(asset):
    """Kennzeichnende Wörter eines Werts: Teile des Namens und das Kürzel ohne Börsenendung."""
    words = {w.lower() for w in _WORD.findall(asset.name or '') if len(w) >= 3 and w.lower() not in GENERIC}
    base = re.split(r'[.\-=]', asset.symbol or '')[0].lower()
    if len(base) >= 2 and base not in GENERIC:
        words.add(base)
    return words


def _contains(text, tokens):
    found = {w.lower() for w in _WORD.findall(text or '')}
    return bool(found & tokens)


def keyword_weight(title):
    """Gewicht der Schlagzeile: Ereignis zählt mehr, Meinung oder Kaufliste weniger, reine Kursbewegung etwas weniger."""
    if LOW.search(title):
        return LOW_WEIGHT
    if HIGH.search(title):
        return HIGH_WEIGHT
    if PRICE_ONLY.search(title):
        return PRICE_WEIGHT
    return 1.0


def article_score(article, tokens):
    if _contains(article['title'], tokens):
        relevance = IN_TITLE
    elif _contains(article.get('content', ''), tokens):
        relevance = IN_TEXT
    else:
        relevance = NOT_FOUND
    return keyword_weight(article['title']) * relevance


def _title_words(title):
    return {w.lower() for w in _WORD.findall(title) if len(w) >= 3 and w.lower() not in STOPWORDS}


def _same_story(a, b):
    if not a or not b:
        return False
    return len(a & b) / len(a | b) >= SAME_STORY


def group_stories(articles):
    """Fasst Artikel mit fast gleicher Schlagzeile zu einer Meldung zusammen (Reihenfolge bleibt)."""
    groups = []
    for article in articles:
        words = _title_words(article['title'])
        for group in groups:
            if any(_same_story(words, other) for other in group['words']):
                group['articles'].append(article)
                group['words'].append(words)
                break
        else:
            groups.append({'articles': [article], 'words': [words]})
    return [group['articles'] for group in groups]


def rank(asset, articles, limit, move_pct=None):
    """
    Die wichtigsten Meldungen zu einem Wert als Liste von Gruppen, beste zuerst:
    [{'article': bester Artikel, 'articles': alle Artikel der Gruppe, 'score': Punktzahl}].
    Gruppen unter der Schwelle fallen weg; höchstens limit Gruppen.
    """
    tokens = name_tokens(asset)
    threshold = MIN_SCORE_ON_MOVE if move_pct is not None and abs(move_pct) >= BIG_MOVE_PCT else MIN_SCORE
    stories = []
    for group in group_stories(articles):
        scored = sorted(((article_score(a, tokens), i, a) for i, a in enumerate(group)), key=lambda x: (-x[0], x[1]))
        best_score, _, best = scored[0]
        sources = len({a['url'] for a in group})
        score = best_score * min(1 + SOURCE_BONUS * (sources - 1), MAX_BONUS)
        if score >= threshold:
            stories.append({'article': best, 'articles': group, 'score': round(score, 3)})
    stories.sort(key=lambda s: -s['score'])
    return stories[:limit]
