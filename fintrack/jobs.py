"""
jobs.py - Tägliche Hintergrundjobs und ihr Scheduler.

Ein Lauf besteht aus fünf Schritten in fester Reihenfolge:
1. Kontoumsätze und Kontostand von der Bank abrufen (bank/service.py), falls eingerichtet
2. Kurse und Wechselkurse aktualisieren (market/service.py)
3. neue Dividenden verbuchen (braucht aktuelle Wechselkurse)
4. Termine holen: Quartalszahlen, Ex-Dividende, Zinsentscheide (events/service.py)
5. tägliche KI-Insights erzeugen (braucht aktuelle Kurse und kennt so auch die neuen Umsätze)

Gestartet wird der Lauf auf zwei Wegen, die sich nicht in die Quere kommen:
- vom Scheduler im Server, abends um 22:30 Uhr deutscher Zeit
- von GitHub Actions über /api/v1/admin/run-daily-jobs, das den Server
  vorher aufweckt - auf dem kostenlosen Render-Tarif schläft er sonst

Getrennt davon verschickt der Scheduler morgens um 8:00 Uhr die
Push-Meldungen (push/notify.py), Job 'notify', und prüft von 9:00 bis 21:30 Uhr
alle 30 Minuten die Kurse auf starke Bewegungen und Zielkurse (push/alerts.py).
Sonntags um 18 Uhr schätzt der Analyst Depot und Watchlist ein (analyst/service.py),
Job 'analyst'. Von 22 bis 8 Uhr ist Ruhezeit: In dieser Zeit startet kein Lauf, der Meldungen verschickt.
Eine Sperre sorgt dafür, dass immer nur ein Lauf gleichzeitig arbeitet.
"""

import logging
import threading
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler

from fintrack.analyst.service import analyse_all_users
from fintrack.bank.service import sync_all_users as sync_banks
from fintrack.contracts.terms import today_berlin
from fintrack.events.service import refresh_all as refresh_events

from fintrack.extensions import get_openai_client
from fintrack.insights.service import generate_insights_for_all_users
from fintrack.market.service import update_all_prices
from fintrack.portfolio.dividends import process_dividends_for_all_users
from fintrack.push.alerts import invalidate as invalidate_alerts, run_price_alerts
from fintrack.push.notify import notify_all_users
from fintrack.trading.paper import run_paper_orders

logger = logging.getLogger(__name__)

TIMEZONE = 'Europe/Berlin'

# Zustand des letzten Laufs - liegt im Speicher des (einzigen) Workers
_lock = threading.Lock()
_status = {'state': 'idle', 'job': None, 'started_at': None, 'finished_at': None,
           'result': None, 'error': None}


def update_prices(flask_app):
    with flask_app.app_context():
        summary = update_all_prices()
        # Neue Schlusskurse: die Kursprüfung tagsüber vergleicht ab morgen mit ihnen
        invalidate_alerts()
        logger.info('Kurse aktualisiert: %s', summary)
        return summary


def sync_bank_accounts(flask_app):
    """Umsätze und Kontostand aller verbundenen Bankkonten abrufen (einmal täglich, weit unter dem Limit der Banken)."""
    with flask_app.app_context():
        return sync_banks()


def check_dividends(flask_app):
    """Neue Dividenden aller Nutzer erkennen und im Haushaltsbuch verbuchen."""
    with flask_app.app_context():
        process_dividends_for_all_users()
        return {'dividends': 'geprüft'}


def refresh_calendar(flask_app):
    """Nächste Quartalszahlen, Ex-Dividenden-Tage und Zinsentscheide holen."""
    with flask_app.app_context():
        return refresh_events(today_berlin())


def run_screener(flask_app):
    """Screener-Scan über DAX, MDAX, S&P 500, Nasdaq 100 und Top-Krypto (screener/service.py)."""
    from fintrack.screener.service import scan
    with flask_app.app_context():
        return scan(today_berlin())


def generate_daily_insights(flask_app):
    """Den täglichen KI-Insight für alle Nutzer erzeugen (höchstens einen pro Tag)."""
    with flask_app.app_context():
        created = generate_insights_for_all_users(get_openai_client())
        return {'insights': created}


def send_notifications(flask_app):
    """Push-Meldungen am Morgen: Kündigungsfristen und Hinweis auf das Tages-Update."""
    with flask_app.app_context():
        return notify_all_users()


def run_analyst(flask_app):
    """Wöchentliche Einschätzungen des Analysten für Depot und Watchlist (analyst/service.py)."""
    with flask_app.app_context():
        return analyse_all_users(get_openai_client())


def run_daily_jobs(flask_app):
    """Alle Schritte nacheinander. Ein Fehler in einem Schritt stoppt die folgenden nicht."""
    result = {}
    for name, job in (('bank', sync_bank_accounts), ('prices', update_prices), ('dividends', check_dividends),
                      ('calendar', refresh_calendar), ('insights', generate_daily_insights)):
        try:
            result[name] = job(flask_app)
        except Exception as error:
            logger.exception('Schritt %s des täglichen Laufs ist fehlgeschlagen', name)
            result[name] = {'error': str(error)}
    return result


JOBS = {
    'daily': run_daily_jobs,
    'bank': sync_bank_accounts,
    'prices': update_prices,
    'dividends': check_dividends,
    'calendar': refresh_calendar,
    'screener': run_screener,
    'insights': generate_daily_insights,
    'notify': send_notifications,
    'analyst': run_analyst,
}


def _run(flask_app, job_name):
    try:
        result = JOBS[job_name](flask_app)
        failed = any(isinstance(step, dict) and step.get('error') for step in (result or {}).values()) \
            if job_name == 'daily' else False
        _status.update(state='failed' if failed else 'done', result=result,
                       error='Mindestens ein Schritt ist fehlgeschlagen' if failed else None)
    except Exception as error:
        logger.exception('Job %s ist fehlgeschlagen', job_name)
        _status.update(state='failed', error=str(error))
    finally:
        _status['finished_at'] = datetime.now().isoformat(timespec='seconds')
        _lock.release()


def start_job(flask_app, job_name, background=True):
    """
    Startet einen Job, wenn gerade keiner läuft. Gibt False zurück, wenn
    schon ein Lauf arbeitet. Im Hintergrund, damit HTTP-Anfragen sofort
    antworten - das erste Laden eines Jahres an Kursen dauert länger als
    das Zeitlimit eines Requests.
    """
    if not _lock.acquire(blocking=False):
        return False
    _status.update(state='running', job=job_name, started_at=datetime.now().isoformat(timespec='seconds'),
                   finished_at=None, result=None, error=None)
    if background:
        threading.Thread(target=_run, args=(flask_app, job_name), daemon=True).start()
    else:
        _run(flask_app, job_name)
    return True


def job_status():
    return dict(_status)


def _screener_if_stale(flask_app):
    """Zweiter Versuch, falls der Scan um 23:30 Uhr nicht starten konnte (täglicher Lauf noch aktiv)."""
    from fintrack.screener.service import needs_refresh
    with flask_app.app_context():
        stale = needs_refresh()
    if stale:
        start_job(flask_app, 'screener')


def start_scheduler(flask_app):
    """
    Startet den Scheduler: jeden Abend um 22:30 Uhr deutscher Zeit (nach
    US-Börsenschluss) den kompletten täglichen Lauf, und morgens um 8:00 Uhr
    die Push-Meldungen - nicht abends, damit niemand nachts geweckt wird.
    """
    scheduler = BackgroundScheduler(timezone=TIMEZONE)
    scheduler.add_job(start_job, 'cron', hour=22, minute=30, args=[flask_app, 'daily'])
    scheduler.add_job(start_job, 'cron', hour=8, minute=0, args=[flask_app, 'notify'])
    # Eigene Sperre statt start_job: der Status des täglichen Laufs bleibt so lesbar
    scheduler.add_job(run_price_alerts, 'cron', hour='9-21', minute='0,30', args=[flask_app])
    # Screener nach dem täglichen Lauf; läuft der noch, klappt es eine Stunde später
    scheduler.add_job(start_job, 'cron', hour=23, minute=30, args=[flask_app, 'screener'])
    scheduler.add_job(_screener_if_stale, 'cron', hour=0, minute=30, args=[flask_app])
    # Probehandel: wartende Aufträge, Stop-Loss und Kursziele alle 15 Minuten, auch nachts (Krypto)
    scheduler.add_job(run_paper_orders, 'cron', minute='*/15', args=[flask_app])
    # Wochenende: die Börsen sind zu, Grundlage sind die Schlusskurse vom Freitag
    scheduler.add_job(start_job, 'cron', day_of_week='sun', hour=18, minute=0, args=[flask_app, 'analyst'])
    scheduler.start()
    print(f'Scheduler started - daily jobs 22:30, push 08:00, price alerts 9:00-21:30, analyst Sun 18:00, paper orders every 15 min, screener 23:30 {TIMEZONE}')
