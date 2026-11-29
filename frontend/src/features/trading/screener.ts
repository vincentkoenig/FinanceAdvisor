// Fertige Ideen des Screeners, rein gerechnet aus den nächtlichen Kennzahlen (getestet in trading.test.tsx).
// Jede Idee filtert und sortiert; so bleibt nachvollziehbar, warum ein Wert auftaucht.
import type { ScreenerRow } from '../../api/trading';
import { daysUntil } from '../../api/events';

export type Idea = {
  id: string;
  label: string;
  hint: string;
  filter: (r: ScreenerRow, today: Date) => boolean;
  sort: (a: ScreenerRow, b: ScreenerRow) => number;
};

/** Sortierung nach einer Kennzahl; 1 aufsteigend, -1 absteigend, fehlende Werte immer ans Ende */
export const by = (key: keyof ScreenerRow, dir: 1 | -1) => (a: ScreenerRow, b: ScreenerRow) => {
  const x = a[key] as number | null;
  const y = b[key] as number | null;
  if (x === null) return y === null ? 0 : 1;
  if (y === null) return -1;
  return (x - y) * dir;
};

export const IDEAS: Idea[] = [
  { id: 'all', label: 'Alle', hint: 'Alle Werte des Markts, nach Name.', filter: () => true, sort: (a, b) => a.name.localeCompare(b.name, 'de') },
  { id: 'gainers', label: 'Gewinner', hint: 'Stärkster Anstieg am letzten Handelstag.', filter: (r) => (r.change_1d ?? 0) > 0, sort: by('change_1d', -1) },
  { id: 'losers', label: 'Verlierer', hint: 'Stärkster Rückgang am letzten Handelstag.', filter: (r) => (r.change_1d ?? 0) < 0, sort: by('change_1d', 1) },
  { id: 'high', label: '52-Wochen-Hoch', hint: 'Höchstens 1 % unter dem Hoch der letzten 12 Monate (Ausbruch).', filter: (r) => (r.from_high_pct ?? -100) >= -1, sort: by('change_1m', -1) },
  { id: 'low', label: 'Nahe Jahrestief', hint: 'Höchstens 3 % über dem Tief der letzten 12 Monate.', filter: (r) => (r.from_low_pct ?? 100) <= 3, sort: by('from_low_pct', 1) },
  { id: 'oversold', label: 'RSI unter 30', hint: 'Stark gefallen, oft Kandidat für eine Gegenbewegung.', filter: (r) => (r.rsi14 ?? 50) < 30, sort: by('rsi14', 1) },
  { id: 'overbought', label: 'RSI über 70', hint: 'Stark gestiegen, oft überhitzt.', filter: (r) => (r.rsi14 ?? 50) > 70, sort: by('rsi14', -1) },
  {
    id: 'trend', label: 'Starker Trend', hint: 'Kurs über der 50- und die über der steigenden 200-Tage-Linie.',
    filter: (r) => r.sma50 !== null && r.sma200 !== null && r.price > r.sma50 && r.sma50 > r.sma200 && r.sma200_rising === true, sort: by('change_1m', -1),
  },
  {
    id: 'pullback', label: 'Rücksetzer im Trend', hint: 'Über der steigenden 200-Tage-Linie, aber RSI unter 40 (Ansatz des Analysten).',
    filter: (r) => r.sma200 !== null && r.price > r.sma200 && r.sma200_rising === true && (r.rsi14 ?? 50) < 40, sort: by('rsi14', 1),
  },
  { id: 'golden', label: 'Golden Cross', hint: '50-Tage-Linie hat die 200-Tage-Linie in den letzten 10 Tagen nach oben gekreuzt.', filter: (r) => r.cross === 'golden', sort: by('change_1m', -1) },
  { id: 'death', label: 'Death Cross', hint: '50-Tage-Linie hat die 200-Tage-Linie in den letzten 10 Tagen nach unten gekreuzt.', filter: (r) => r.cross === 'death', sort: by('change_1m', 1) },
  { id: 'volume', label: 'Hohes Volumen', hint: 'Mindestens doppelt so viel gehandelt wie im Schnitt der letzten 20 Tage.', filter: (r) => (r.rel_volume ?? 0) >= 2, sort: by('rel_volume', -1) },
  {
    id: 'earnings', label: 'Zahlen diese Woche', hint: 'Quartalszahlen in den nächsten 7 Tagen.',
    filter: (r, today) => r.earnings_date !== null && daysUntil(r.earnings_date, today) >= 0 && daysUntil(r.earnings_date, today) <= 7,
    sort: (a, b) => a.earnings_date!.localeCompare(b.earnings_date!),
  },
];

export function applyIdea(rows: ScreenerRow[], idea: Idea, today: Date) {
  return rows.filter((r) => idea.filter(r, today)).sort(idea.sort);
}
