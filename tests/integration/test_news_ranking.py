"""
test_news_ranking.py - Vorfilter für News (insights/ranking.py) und sein Einsatz im Tages-Update
(insights/news.py): gleiche Meldungen zusammenfassen, Ereignisse vor Meinungen, Bezug zum Wert,
niedrigere Schwelle bei starker Kursbewegung, kein KI-Aufruf, wenn nichts übrig bleibt.
"""

from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from fintrack.extensions import db
from fintrack.insights import news, ranking
from fintrack.models import Asset, PriceHistory, UserAsset

TODAY = date(2026, 11, 13)
SAP = SimpleNamespace(name='SAP SE', symbol='SAP.DE')


def art(title, content='Text', url=None):
    return {'url': url or f'https://example.com/{abs(hash(title))}', 'title': title, 'content': content}


class TestScore:

    def test_name_tokens_skip_generic_words(self):
        assert ranking.name_tokens(SAP) == {'sap'}
        etf = SimpleNamespace(name='iShares Core MSCI World UCITS ETF', symbol='EUNL.DE')
        assert ranking.name_tokens(etf) == {'world', 'eunl'}

    @pytest.mark.parametrize('title, weight', [
        ('SAP hebt Jahresprognose an', 1.6),
        ('SAP beats earnings estimates', 1.6),
        ('Analyst hebt Kursziel für SAP nach starken Zahlen', 0.4),  # Meinung schlägt Ereignis
        ('5 Aktien, die du jetzt kaufen solltest', 0.4),
        ('SAP-Aktie im Plus', 0.6),
        ('SAP lädt zur Hausmesse', 1.0),
        # Echte Tavily-Treffer: Kursseiten und Sammelberichte sind keine Meldung zum Wert
        ('SAP Aktienkurs | Aktien 716460 | DE0007164600 Börsenkurs', 0.4),
        ('Apple Realtimekurs | Kurs aktuell | Echtzeit - boerse.de', 0.4),
        ('Apple Aktie: Aktienkurs | 865985', 0.4),
        ('DAX-Verlierer im November: Diese fünf Aktien geraten massiv unter Druck', 0.4),
        ('SAP Aktie: Reuters hört von erheblichem Stellenabbau', 1.6),
        ('Apple Aktie: Chile greift App-Store-Modell an', 1.0),
    ])
    def test_keyword_weight(self, title, weight):
        assert ranking.keyword_weight(title) == weight

    def test_relevance_title_text_or_missing(self):
        tokens = ranking.name_tokens(SAP)
        assert ranking.article_score(art('SAP lädt ein'), tokens) == pytest.approx(1.3)
        assert ranking.article_score(art('Softwarekonzern lädt ein', 'Bei SAP ...'), tokens) == pytest.approx(1.0)
        assert ranking.article_score(art('Dax schließt fester'), tokens) == pytest.approx(0.5)


class TestRank:

    def test_same_story_from_several_outlets_is_one_and_ranks_higher(self):
        articles = [
            art('SAP lädt zur Hausmesse in Walldorf'),
            art('SAP übernimmt Datenbankfirma für 2 Milliarden'),
            art('SAP übernimmt Datenbankfirma für zwei Milliarden Euro'),
            art('Übernahme: SAP übernimmt Datenbankfirma'),
        ]

        stories = ranking.rank(SAP, articles, limit=3)

        assert [len(s['articles']) for s in stories] == [3, 1]
        assert stories[0]['article']['title'] == 'SAP übernimmt Datenbankfirma für 2 Milliarden'
        assert stories[0]['score'] == pytest.approx(1.6 * 1.3 * 1.8)

    def test_weak_items_need_a_big_move(self):
        articles = [art('SAP-Aktie im Plus'), art('Top 10 Dividendenaktien mit SAP')]

        assert ranking.rank(SAP, articles, limit=3) == []
        assert [s['article']['title'] for s in ranking.rank(SAP, articles, limit=3, move_pct=-5.2)] == ['SAP-Aktie im Plus']

    def test_limit(self):
        articles = [art(f'SAP {word}') for word in ('Quartalszahlen', 'Rückruf', 'Klage', 'Dividende')]
        assert len(ranking.rank(SAP, articles, limit=2)) == 2


@pytest.fixture
def searches(monkeypatch):
    monkeypatch.setenv('TAVILY_API_KEY', 'test')
    results = {}
    monkeypatch.setattr(news, '_search', lambda query, time_range='day': results.get(query, []))
    return results


def ai(*items):
    client = MagicMock()
    client.beta.chat.completions.parse.return_value.choices = [
        MagicMock(message=MagicMock(parsed=news._Answer(items=[news._Item(**item) for item in items])))]
    return client


def sap_position(user, closes=(200, 200)):
    asset = Asset(name='SAP SE', symbol='SAP.DE', currency='EUR', asset_type='stock')
    db.session.add(asset)
    db.session.commit()
    db.session.add(UserAsset(user_id=user.id, asset_id=asset.id, quantity=10, avg_buy_price=150, status='owned'))
    for day, price in zip((11, 12), closes):
        db.session.add(PriceHistory(asset_id=asset.id, date=datetime(2026, 11, day), price=price, currency='EUR'))
    db.session.commit()
    return asset


def dated(title, url=None):
    return {'url': url or f'https://www.google.com/url?q={abs(hash(title))}', 'title': title, 'content': 'Text',
            'published_date': 'Fri, 13 Nov 2026 11:00:00 GMT'}


class TestDepotNews:

    def test_all_weak_means_no_ai_call(self, make_user, searches):
        user = make_user('a@test.com')
        sap_position(user)
        searches['SAP SE Aktie News'] = [dated('SAP-Aktie im Plus'), dated('Kursziel für SAP angehoben')]
        client = ai()

        assert news.collect_depot_news(user.id, client, today=TODAY) == []
        client.beta.chat.completions.parse.assert_not_called()

    def test_big_move_lets_the_price_story_through(self, make_user, searches):
        user = make_user('a@test.com')
        sap = sap_position(user, closes=(200, 180))  # -10 %
        searches['SAP SE Aktie News'] = [dated('SAP-Aktie bricht ein')]
        client = ai({'asset_id': sap.id, 'summary': 'SAP fiel nach einer Gewinnwarnung.', 'sources': [1]})

        assert news.collect_depot_news(user.id, client, today=TODAY)[0]['summary'] == 'SAP fiel nach einer Gewinnwarnung.'

    def test_coverage_and_sources_of_a_grouped_story(self, make_user, searches):
        user = make_user('a@test.com')
        sap = sap_position(user)
        searches['SAP SE Aktie News'] = [
            dated('SAP übernimmt Datenbankfirma für 2 Milliarden', 'https://a.example/1'),
            dated('SAP übernimmt Datenbankfirma für zwei Milliarden Euro', 'https://b.example/2'),
            dated('SAP übernimmt Datenbankfirma', 'https://c.example/3'),
            dated('Übernahme: SAP übernimmt Datenbankfirma komplett', 'https://d.example/4'),
        ]
        client = ai({'asset_id': sap.id, 'summary': 'SAP kauft eine Datenbankfirma.', 'sources': [1]})

        item = news.collect_depot_news(user.id, client, today=TODAY)[0]

        assert item['coverage'] == 4
        assert [s['url'] for s in item['sources']] == ['https://a.example/1', 'https://b.example/2', 'https://c.example/3']
        prompt = client.beta.chat.completions.parse.call_args.kwargs['messages'][1]['content']
        assert '(von 4 Quellen gemeldet)' in prompt and prompt.count('Datenbankfirma') == 1
