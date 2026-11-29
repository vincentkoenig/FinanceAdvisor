"""
test_calendar.py - Termine (events/): Parser der Notenbank-Seiten, nächtlicher Abruf von
Quartalszahlen, Ex-Dividende und Zinsentscheiden, die Abfrage /api/v1/me/calendar, die
Push-Meldung "Quartalszahlen morgen" und der Hinweis an den Analysten.
"""

from datetime import date, datetime, timedelta

import pytest

from fintrack.events import service, sources
from fintrack.extensions import db
from fintrack.models import Asset, AssetEvent, MarketEvent, PushLog, PushSubscription, UserAsset, Watchlist

TODAY = date(2026, 11, 29)

FOMC_HTML = """
<div class="panel panel-default"><div class="panel-heading"><h4><a id="1">2026 FOMC Meetings</a></h4></div>
<div class="row fomc-meeting"><div class="fomc-meeting__month col-xs-5"><strong>December</strong></div>
<div class="fomc-meeting__date col-xs-4">8-9*</div></div>
<div class="row fomc-meeting"><div class="fomc-meeting__month col-xs-5"><strong>October</strong></div>
<div class="fomc-meeting__date col-xs-4">22 (notation vote)</div></div>
</div>
<div class="panel panel-default"><div class="panel-heading"><h4><a id="2">2027 FOMC Meetings</a></h4></div>
<div class="row fomc-meeting"><div class="fomc-meeting__month col-xs-5"><strong>Jan/Feb</strong></div>
<div class="fomc-meeting__date col-xs-4">31-1</div></div>
<div class="row fomc-meeting"><div class="fomc-meeting__month col-xs-5"><strong>March</strong></div>
<div class="fomc-meeting__date col-xs-4">16-17</div></div>
</div>
"""

ECB_HTML = """
<dl>
<dt> 16/12/2026 </dt>
<dd> Governing Council of the ECB: monetary policy meeting in Frankfurt (Day 1)<br> </dd>
<dt> 17/12/2026 </dt>
<dd> Governing Council of the ECB: monetary policy meeting in Frankfurt (Day 2), followed by press conference<br> </dd>
<dt> 21/01/2027 </dt>
<dd> Governing Council of the ECB: non-monetary policy meeting (virtual)<br> </dd>
<dt> 04/02/2027 </dt>
<dd> Governing Council of the ECB: monetary policy meeting in Frankfurt (Day 2), followed by press conference<br> </dd>
</dl>
"""


class TestParsers:

    def test_fomc_takes_last_meeting_day_and_skips_notation_votes(self):
        assert sources.parse_fomc(FOMC_HTML) == [date(2026, 12, 9), date(2027, 2, 1), date(2027, 3, 17)]

    def test_ecb_takes_only_decision_days(self):
        assert sources.parse_ecb(ECB_HTML) == [date(2026, 12, 17), date(2027, 2, 4)]

    def test_unknown_page_gives_nothing(self):
        assert sources.parse_fomc('<html>umgebaut</html>') == []
        assert sources.parse_ecb('<html>umgebaut</html>') == []

    def test_unreachable_bank_is_left_out(self, monkeypatch):
        def get(url):
            if 'ecb' in url:
                raise ConnectionError('weg')
            return FOMC_HTML
        monkeypatch.setattr(sources, '_get', get)

        assert sources.fetch_central_banks() == {'fed': [date(2026, 12, 9), date(2027, 2, 1), date(2027, 3, 17)]}


def add_asset(symbol, name, asset_type='stock'):
    asset = Asset(name=name, symbol=symbol, currency='EUR', asset_type=asset_type)
    db.session.add(asset)
    db.session.commit()
    return asset


@pytest.fixture
def depot(make_user):
    user = make_user('a@test.com')
    other = make_user('b@test.com')
    sap = add_asset('SAP.DE', 'SAP SE')
    apple = add_asset('AAPL', 'Apple')
    etf = add_asset('EUNL.DE', 'iShares Core MSCI World', 'etf')
    foreign = add_asset('TSLA', 'Tesla')
    db.session.add_all([
        UserAsset(user_id=user.id, asset_id=sap.id, quantity=5, avg_buy_price=100, status='owned'),
        UserAsset(user_id=user.id, asset_id=etf.id, quantity=5, avg_buy_price=100, status='owned'),
        Watchlist(user_id=user.id, asset_id=apple.id),
        UserAsset(user_id=other.id, asset_id=foreign.id, quantity=1, avg_buy_price=100, status='owned'),
    ])
    db.session.commit()
    return {'user': user, 'other': other, 'sap': sap, 'apple': apple, 'etf': etf, 'tesla': foreign}


class TestRefresh:

    def test_stores_next_dates_of_watched_stocks_only(self, depot, fake_yahoo):
        fake_yahoo.calendars['SAP.DE'] = {'earnings': date(2027, 1, 28), 'ex_dividend': date(2026, 5, 6), 'eps_estimate': 1.98}
        fake_yahoo.calendars['AAPL'] = {'earnings': date(2027, 1, 29), 'ex_dividend': date(2026, 12, 4)}
        fake_yahoo.calendars['EUNL.DE'] = {'earnings': date(2027, 1, 1)}  # ETFs fragt der Abruf gar nicht

        assert service.refresh_asset_events(TODAY) == 3

        rows = {(e.asset_id, e.kind): e for e in AssetEvent.query.all()}
        assert set(rows) == {(depot['sap'].id, 'earnings'), (depot['apple'].id, 'earnings'), (depot['apple'].id, 'ex_dividend')}
        assert rows[(depot['sap'].id, 'earnings')].eps_estimate == 1.98
        assert rows[(depot['apple'].id, 'ex_dividend')].eps_estimate is None

    def test_moved_or_vanished_dates_are_updated(self, depot, fake_yahoo):
        fake_yahoo.calendars['SAP.DE'] = {'earnings': date(2027, 1, 28), 'ex_dividend': date(2027, 5, 6)}
        service.refresh_asset_events(TODAY)

        fake_yahoo.calendars['SAP.DE'] = {'earnings': date(2027, 1, 22)}
        service.refresh_asset_events(TODAY)

        assert [(e.kind, e.date) for e in AssetEvent.query.all()] == [('earnings', date(2027, 1, 22))]

    def test_central_banks_replace_list_but_keep_it_when_unreachable(self, app, monkeypatch):
        answers = {'fed': [date(2026, 12, 9), date(2027, 1, 27)], 'ecb': [date(2026, 12, 17)]}
        monkeypatch.setattr(sources, 'fetch_central_banks', lambda: dict(answers))
        assert service.refresh_market_events() == {'fed': 2, 'ecb': 1}

        answers.pop('ecb')
        answers['fed'] = [date(2026, 12, 10), date(2027, 1, 27)]  # verschoben
        service.refresh_market_events()

        assert sorted((e.kind, e.date) for e in MarketEvent.query.all()) == [
            ('ecb', date(2026, 12, 17)), ('fed', date(2026, 12, 10)), ('fed', date(2027, 1, 27))]

    def test_refresh_all_survives_a_failing_source(self, depot, monkeypatch):
        def broken():
            raise RuntimeError('kaputt')
        monkeypatch.setattr(sources, 'fetch_central_banks', broken)

        result = service.refresh_all(TODAY)

        assert result['assets'] == 0
        assert result['central_banks'] == {'error': 'kaputt'}

    def test_needs_refresh_when_never_or_long_ago(self, app):
        now = datetime(2026, 11, 29, 12, 0)
        service._state['last_attempt'] = None
        assert service.needs_refresh(now) is True

        db.session.add(MarketEvent(kind='fed', date=date(2026, 12, 9), updated_at=now - timedelta(hours=2)))
        db.session.commit()
        assert service.needs_refresh(now) is False
        assert service.needs_refresh(now + timedelta(hours=40)) is True

        service.mark_attempt(now + timedelta(hours=39))
        assert service.needs_refresh(now + timedelta(hours=40)) is False


def store(asset, kind, day, eps=None):
    db.session.add(AssetEvent(asset_id=asset.id, kind=kind, date=day, eps_estimate=eps, updated_at=datetime.now()))


class TestRoute:

    def test_lists_own_events_with_central_banks_sorted(self, depot, login_client, monkeypatch):
        from fintrack.events import routes
        monkeypatch.setattr(routes, 'today_berlin', lambda: TODAY)
        store(depot['sap'], 'earnings', date(2026, 12, 17), 1.98)
        store(depot['apple'], 'ex_dividend', date(2026, 12, 4))
        store(depot['tesla'], 'earnings', date(2026, 12, 1))  # gehört dem anderen Nutzer
        db.session.add_all([MarketEvent(kind='ecb', date=date(2026, 12, 17), updated_at=datetime.now()),
                            MarketEvent(kind='fed', date=date(2026, 10, 28), updated_at=datetime.now()),  # vorbei
                            MarketEvent(kind='fed', date=date(2027, 6, 9), updated_at=datetime.now())])  # zu weit weg
        db.session.commit()

        data = login_client('a@test.com').get('/api/v1/me/calendar').get_json()

        assert data['refreshing'] is False
        assert [(e['date'], e['kind'], e['name'], e['holding']) for e in data['events']] == [
            ('2026-12-04', 'ex_dividend', 'Apple', 'watchlist'),
            ('2026-12-17', 'ecb', 'EZB', None),
            ('2026-12-17', 'earnings', 'SAP SE', 'position'),
        ]
        assert data['events'][2]['eps_estimate'] == 1.98

    def test_starts_background_refresh_when_stale(self, depot, login_client, monkeypatch):
        import fintrack.jobs as jobs
        started = []
        monkeypatch.setattr(jobs, 'start_job', lambda app, name: started.append(name) or True)
        service._state['last_attempt'] = None
        client = login_client('a@test.com')

        assert client.get('/api/v1/me/calendar').get_json()['refreshing'] is True
        assert client.get('/api/v1/me/calendar').get_json()['refreshing'] is False  # nicht gleich wieder
        assert started == ['calendar']

    def test_needs_login(self, app):
        assert app.test_client().get('/api/v1/me/calendar').status_code == 401


class TestPush:

    @pytest.fixture
    def delivered(self, monkeypatch, depot):
        from fintrack.push import service as push
        public, private = push.generate_vapid_keys()
        monkeypatch.setenv('VAPID_PUBLIC_KEY', public)
        monkeypatch.setenv('VAPID_PRIVATE_KEY', private)
        sent = []
        monkeypatch.setattr(push, '_deliver', lambda subscription, payload, key: sent.append(payload) or 201)
        db.session.add(PushSubscription(user_id=depot['user'].id, endpoint='https://push.example.com/1', p256dh='k', auth='a'))
        db.session.commit()
        return sent

    def test_earnings_tomorrow_once(self, depot, delivered):
        from fintrack.push import notify
        store(depot['sap'], 'earnings', TODAY + timedelta(days=1))
        store(depot['apple'], 'earnings', TODAY + timedelta(days=2))  # erst übermorgen
        store(depot['tesla'], 'earnings', TODAY + timedelta(days=1))  # fremdes Depot
        db.session.commit()

        assert notify.notify_earnings(depot['user'].id, TODAY) == 1
        assert notify.notify_earnings(depot['user'].id, TODAY) == 0

        assert delivered[0]['title'] == 'SAP SE: Quartalszahlen morgen'
        assert '30.11.' in delivered[0]['body'] and '€' not in delivered[0]['body']
        assert PushLog.query.filter_by(key=f'earnings:{depot["sap"].id}:2026-11-30').count() == 1

    def test_missed_day_before_sends_on_the_day(self, depot, delivered):
        from fintrack.push import notify
        store(depot['apple'], 'earnings', TODAY)
        db.session.commit()

        notify.notify_earnings(depot['user'].id, TODAY)

        assert delivered[0]['title'] == 'Apple: Quartalszahlen heute'

    def test_switched_off_device_gets_nothing(self, depot, delivered):
        from fintrack.push import notify
        PushSubscription.query.first().earnings = False
        store(depot['sap'], 'earnings', TODAY + timedelta(days=1))
        db.session.commit()

        assert notify.notify_earnings(depot['user'].id, TODAY) == 0
        assert delivered == []

    def test_part_of_the_morning_run(self, depot, delivered):
        from fintrack.push import notify
        store(depot['sap'], 'earnings', TODAY + timedelta(days=1))
        db.session.commit()

        assert notify.notify_all_users(today=TODAY, now=datetime(2026, 11, 29, 8, 0))['earnings'] == 1


class TestAnalystHint:

    def test_line_only_for_the_next_30_days(self):
        from fintrack.analyst.service import _earnings_line
        assert _earnings_line(date(2026, 12, 4), TODAY) == 'Nächste Quartalszahlen: 04.12.2026 (in 5 Tagen)'
        assert _earnings_line(TODAY + timedelta(days=1), TODAY).endswith('(morgen)')
        assert _earnings_line(TODAY + timedelta(days=31), TODAY) is None
        assert _earnings_line(None, TODAY) is None

    def test_next_earnings_ignores_past(self, depot):
        store(depot['sap'], 'earnings', TODAY - timedelta(days=1))
        db.session.commit()
        assert service.next_earnings(depot['sap'].id, TODAY) is None
