"""
events/routes.py - Termine unter /api/v1.

- GET /me/calendar   nächste Termine (Quartalszahlen, Ex-Dividende, Fed, EZB) für Depot und Watchlist

Sind die Termine noch nie oder vor über 36 Stunden geholt worden, startet die Abfrage
einen Abruf im Hintergrund und sagt das mit refreshing: true; das Frontend fragt dann
später noch einmal.
"""

from flask import Blueprint, current_app, jsonify, request
from flask_login import current_user

from fintrack.contracts.terms import today_berlin
from fintrack.events import service
from fintrack.auth.session import protect_blueprint

bp = Blueprint('events', __name__)
protect_blueprint(bp)

MAX_DAYS = 120


@bp.route('/me/calendar', methods=['GET'])
def calendar():
    days = request.args.get('days', default=60, type=int) or 60
    days = max(1, min(days, MAX_DAYS))
    refreshing = False
    if service.needs_refresh():
        from fintrack.jobs import start_job
        service.mark_attempt()
        refreshing = start_job(current_app._get_current_object(), 'calendar')
    return jsonify({'events': service.upcoming(current_user.id, today_berlin(), days),
                    'refreshing': refreshing}), 200
