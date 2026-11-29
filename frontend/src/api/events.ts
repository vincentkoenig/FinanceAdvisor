// Termine rund um Depot und Watchlist: Quartalszahlen, Ex-Dividende und Zinsentscheide von Fed und EZB.
// Holt der Server die Termine gerade erst (refreshing), fragt die Seite nach einer Weile noch einmal.
import { useQuery } from '@tanstack/react-query';
import { api } from './client';

export type CalendarEvent = {
  date: string;
  kind: 'earnings' | 'ex_dividend' | 'fed' | 'ecb';
  /** null bei Notenbanken */
  asset_id: number | null;
  name: string;
  symbol: string | null;
  holding: 'position' | 'watchlist' | null;
  /** Erwarteter Gewinn je Aktie in der Handelswährung, nur bei Quartalszahlen und oft unbekannt */
  eps_estimate: number | null;
};

export type Calendar = { events: CalendarEvent[]; refreshing: boolean };

export function useCalendar() {
  return useQuery({
    queryKey: ['calendar'],
    queryFn: () => api<Calendar>('/me/calendar'),
    staleTime: 30 * 60 * 1000,
    refetchInterval: (query) => (query.state.data?.refreshing ? 20_000 : false),
  });
}

/** asset_id -> Tag der nächsten Quartalszahlen in den nächsten `days` Tagen */
export function earningsByAsset(events: CalendarEvent[], today: Date, days = 30) {
  const map = new Map<number, string>();
  for (const e of events) {
    const left = daysUntil(e.date, today);
    if (e.kind === 'earnings' && e.asset_id !== null && left >= 0 && left <= days && !map.has(e.asset_id)) map.set(e.asset_id, e.date);
  }
  return map;
}

/** Ganze Tage von heute bis zum Termin (0 = heute) */
export function daysUntil(iso: string, today: Date) {
  const start = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate());
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number);
  return Math.round((Date.UTC(y, m - 1, d) - start) / 86_400_000);
}
