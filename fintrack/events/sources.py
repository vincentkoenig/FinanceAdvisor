"""
events/sources.py - Termine der Zinsentscheide von Fed und EZB, gelesen von den
offiziellen Kalenderseiten der beiden Notenbanken. Beide veröffentlichen ihre Sitzungen
für das laufende und das nächste Jahr; das reicht für "nächste Termine".

Der Fed-Teil folgt der Idee von parseFomc aus Wickline (github.com/keptaduona/wickline,
lib/calendar.mjs, MIT-Lizenz, Copyright Wickline contributors), neu in Python geschrieben.

Die Parser sind reine Funktionen (getestet mit gespeicherten Ausschnitten der Seiten), der
Abruf ist getrennt, damit Tests nie ins Netz gehen. Ändert eine Notenbank ihre Seite, liefert
der Parser einfach nichts, und die schon gespeicherten Termine bleiben stehen.
"""

import logging
import re
from datetime import date

import requests

logger = logging.getLogger(__name__)

FOMC_URL = 'https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm'
ECB_URL = 'https://www.ecb.europa.eu/press/calendars/mgcgc/html/index.en.html'
TIMEOUT = 20
HEADERS = {'User-Agent': 'Mozilla/5.0 (compatible; FinTrack calendar)'}

MONTHS = ('january', 'february', 'march', 'april', 'may', 'june', 'july', 'august',
          'september', 'october', 'november', 'december')

_FOMC_PANEL = re.compile(r'<div class="panel panel-default">')
_FOMC_YEAR = re.compile(r'(\d{4}) FOMC Meetings')
_FOMC_MEETING = re.compile(
    r'fomc-meeting__month[^>]*>\s*<strong>([^<]+)</strong>[\s\S]*?fomc-meeting__date[^>]*>([^<]+)<')
_FOMC_DAYS = re.compile(r'^(\d{1,2})-(\d{1,2})')
_ECB_ENTRY = re.compile(r'<dt>\s*(\d{2})/(\d{2})/(\d{4})\s*</dt>\s*<dd>([\s\S]*?)</dd>')


def _month(name):
    name = name.strip().lower()[:3]
    for index, month in enumerate(MONTHS):
        if month.startswith(name):
            return index + 1
    return None


def parse_fomc(html):
    """
    Tage der Fed-Zinsentscheide (letzter Sitzungstag, Bekanntgabe 14 Uhr New York = 20 Uhr
    deutscher Zeit), sortiert. "Jan/Feb 31-1" endet im zweiten Monat; Einträge ohne zwei
    Sitzungstage (z.B. "22 (notation vote)") sind keine regulären Sitzungen und fallen weg.
    """
    days = set()
    for panel in _FOMC_PANEL.split(str(html))[1:]:
        year_match = _FOMC_YEAR.search(panel)
        if not year_match:
            continue
        year = int(year_match.group(1))
        for months, when in _FOMC_MEETING.findall(panel):
            match = _FOMC_DAYS.match(when.strip())
            month = _month(months.split('/')[-1])
            if not match or not month:
                continue
            try:
                days.add(date(year, month, int(match.group(2))))
            except ValueError:
                continue
    return sorted(days)


def parse_ecb(html):
    """
    Tage der EZB-Zinsentscheide (zweiter Sitzungstag mit Pressekonferenz, Bekanntgabe
    14:15 Uhr), sortiert. Sitzungen ohne Geldpolitik oder ohne Pressekonferenz fallen weg.
    """
    days = set()
    for day, month, year, text in _ECB_ENTRY.findall(str(html)):
        text = text.lower()
        if 'monetary policy meeting' not in text or 'non-monetary' in text or 'press conference' not in text:
            continue
        try:
            days.add(date(int(year), int(month), int(day)))
        except ValueError:
            continue
    return sorted(days)


def _get(url):
    response = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    response.raise_for_status()
    return response.text


def fetch_central_banks():
    """
    {'fed': [Tage], 'ecb': [Tage]}. Eine Notenbank, deren Seite nicht erreichbar ist oder
    nichts Lesbares liefert, fehlt im Ergebnis (statt einer leeren Liste), damit ihre
    gespeicherten Termine nicht gelöscht werden.
    """
    result = {}
    for kind, url, parse in (('fed', FOMC_URL, parse_fomc), ('ecb', ECB_URL, parse_ecb)):
        try:
            days = parse(_get(url))
        except Exception as error:
            logger.warning('Termine der Notenbank %s nicht abrufbar: %s', kind, error)
            continue
        if days:
            result[kind] = days
        else:
            logger.warning('Keine Termine auf der Seite der Notenbank %s gefunden', kind)
    return result
