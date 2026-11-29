// Rechnungen für die Detailseite eines Werts, ohne Darstellung (getestet in asset.test.tsx).
import type { AssetChart, Candle } from '../../api/chart';

export type Marker = { date: string; kind: 'buy' | 'sell' | 'signal'; text: string };

/** Erster Kerzentag am oder nach `date` (Käufe am Wochenende landen auf dem nächsten Handelstag), sonst null */
export function snapToCandle(candles: Candle[], date: string) {
  let low = 0;
  let high = candles.length;
  while (low < high) {
    const mid = (low + high) >> 1;
    if (candles[mid].date < date) low = mid + 1; else high = mid;
  }
  return low < candles.length ? candles[low].date : null;
}

/**
 * Markierungen im Chart, nach Tag sortiert: K für Kauf, V für Verkauf, A für eine Einschätzung des
 * Analysten (mit Stufe). Mehrere Käufe am selben Tag ergeben eine Markierung.
 */
export function chartMarkers(data: AssetChart): Marker[] {
  const seen = new Set<string>();
  const markers: Marker[] = [];
  const add = (date: string, kind: Marker['kind'], text: string) => {
    const day = snapToCandle(data.candles, date);
    if (!day || seen.has(`${day}-${kind}`)) return;
    seen.add(`${day}-${kind}`);
    markers.push({ date: day, kind, text });
  };
  for (const t of data.trades) add(t.date, t.type, t.type === 'buy' ? 'K' : 'V');
  for (const s of data.signals) add(s.date, 'signal', `A: ${s.label}`);
  return markers.sort((a, b) => a.date.localeCompare(b.date));
}

export type Reading = {
  last: Candle;
  /** Veränderung im gezeigten Zeitraum in Prozent */
  changePct: number | null;
  /** Abstand des Kurses zur 200-Tage-Linie in Prozent */
  vsSma200: number | null;
  trend: 'up' | 'down' | null;
  rsiZone: 'oversold' | 'overbought' | 'neutral' | null;
  high: number;
  low: number;
};

/** Einordnung des letzten Tags für die Kennzahlen neben dem Chart */
export function reading(candles: Candle[]): Reading | null {
  if (candles.length === 0) return null;
  const last = candles[candles.length - 1];
  const first = candles[0];
  const vsSma200 = last.sma200 ? (last.close / last.sma200 - 1) * 100 : null;
  return {
    last,
    changePct: first.close > 0 ? (last.close / first.close - 1) * 100 : null,
    vsSma200,
    trend: vsSma200 === null ? null : vsSma200 >= 0 ? 'up' : 'down',
    rsiZone: last.rsi === null ? null : last.rsi < 30 ? 'oversold' : last.rsi > 70 ? 'overbought' : 'neutral',
    high: Math.max(...candles.map((c) => c.high)),
    low: Math.min(...candles.map((c) => c.low)),
  };
}

export const RSI_TEXT = { oversold: 'überverkauft (unter 30)', overbought: 'überkauft (über 70)', neutral: 'neutral (30 bis 70)' };
