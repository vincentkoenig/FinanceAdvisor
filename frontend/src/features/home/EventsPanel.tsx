// Nächste Termine auf der Übersicht: Quartalszahlen und Ex-Dividende der Aktien aus Depot und Watchlist,
// dazu die Zinsentscheide von Fed und EZB, für die nächsten 30 Tage. Eigene Datei, damit sie nachgeladen
// wird und nicht den Start der App vergrößert. Ohne Termine erscheint nichts.
import { type CalendarEvent, daysUntil, useCalendar } from '../../api/events';
import { Fold } from '../../components/Fold';
import { dayShort } from '../../lib/format';
import { inDays } from '../contracts/model';

const DAYS = 30;
const MAX_ROWS = 8;

export function eventTitle(e: CalendarEvent) {
  switch (e.kind) {
    case 'earnings': return `${e.name}: Quartalszahlen`;
    case 'ex_dividend': return `${e.name}: Ex-Dividende`;
    case 'fed': return 'Fed: Zinsentscheid';
    default: return 'EZB: Zinsentscheid';
  }
}

export function eventDetail(e: CalendarEvent) {
  if (e.kind === 'fed') return 'USA, gegen 20 Uhr';
  if (e.kind === 'ecb') return 'Euroraum, 14:15 Uhr';
  const where = e.holding === 'position' ? 'im Depot' : 'auf der Watchlist';
  return e.kind === 'ex_dividend' ? `${where} · ab diesem Tag ohne Dividende gehandelt` : where;
}

export function nextEvents(events: CalendarEvent[], today: Date) {
  return events.filter((e) => { const left = daysUntil(e.date, today); return left >= 0 && left <= DAYS; }).slice(0, MAX_ROWS);
}

export function EventsPanel() {
  const calendar = useCalendar();
  const today = new Date();
  const events = calendar.data ? nextEvents(calendar.data.events, today) : [];
  if (events.length === 0) return null;
  const first = events[0];

  return (
    <Fold id="h-events" title="Nächste Termine" peek={`${dayShort(first.date)} ${first.kind === 'fed' ? 'Fed' : first.kind === 'ecb' ? 'EZB' : first.name}`}>
      <div className="rows">
        {events.map((e) => {
          const left = daysUntil(e.date, today);
          return (
            <div className="row" key={`${e.kind}-${e.asset_id ?? e.name}-${e.date}`}>
              {left <= 1 && <span className="signal-dot" aria-hidden="true" />}
              <div className="grow">
                <span className="trunc">{eventTitle(e)}</span>
                <span className="sub-line">{eventDetail(e)}</span>
              </div>
              <div className="end">
                <span>{dayShort(e.date)}</span>
                <span className="sub-line">{inDays(left)}</span>
              </div>
            </div>
          );
        })}
      </div>
    </Fold>
  );
}
