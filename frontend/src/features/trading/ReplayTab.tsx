// Replay: alte Tageskurse Kerze für Kerze abspielen und dabei mit einem eigenen Übungskonto (10.000 €,
// nur im Browser) kaufen und verkaufen, ohne die Zukunft zu kennen. Am Ende der Vergleich mit Kaufen und
// Halten ab dem Startpunkt. Gehandelt wird zum Schlusskurs der zuletzt sichtbaren Kerze.
import { Suspense, lazy, useEffect, useMemo, useState } from 'react';
import { useOutletContext } from 'react-router';
import { type TradingCandle, useTradingChart } from '../../api/trading';
import { Icon } from '../../components/Icon';
import { Loaded } from '../../components/Loaded';
import type { RootContext } from '../../components/Shell';
import { dayShort, eur, pct, tone } from '../../lib/format';
import { SymbolPicker, fmt } from './ChartWorkspace';
import { symbolName } from './symbols';
import type { ChartMarker } from './TradingChart';

const TradingChart = lazy(() => import('./TradingChart').then((m) => ({ default: m.TradingChart })));

const CAPITAL = 10_000;
const FEE = 1;
/** So viele Kerzen sind vor dem Startpunkt sichtbar (für Durchschnitte und Überblick) */
export const HISTORY = 260;
const INDICATORS = ['sma50', 'sma200', 'volume'];
const NO_DRAWINGS: never[] = [];

export type ReplayTrade = { side: 'buy' | 'sell'; index: number; price: number; quantity: number };
export type ReplayState = { start: number; cursor: number; cash: number; quantity: number; trades: ReplayTrade[] };

export function newReplay(start: number): ReplayState {
  return { start, cursor: start, cash: CAPITAL, quantity: 0, trades: [] };
}

/** Kauft für das ganze freie Geld (abzüglich Gebühr) zum Schluss der aktuellen Kerze */
export function buyAll(state: ReplayState, candles: TradingCandle[]): ReplayState {
  const price = candles[state.cursor].close;
  const quantity = Math.floor(((state.cash - FEE) / price) * 1e6) / 1e6;
  if (quantity <= 0) return state;
  return { ...state, cash: state.cash - FEE - quantity * price, quantity: state.quantity + quantity,
    trades: [...state.trades, { side: 'buy', index: state.cursor, price, quantity }] };
}

export function sellAll(state: ReplayState, candles: TradingCandle[]): ReplayState {
  if (state.quantity <= 0) return state;
  const price = candles[state.cursor].close;
  return { ...state, cash: state.cash + state.quantity * price - FEE, quantity: 0,
    trades: [...state.trades, { side: 'sell', index: state.cursor, price, quantity: state.quantity }] };
}

export function replayValue(state: ReplayState, candles: TradingCandle[]) {
  const price = candles[state.cursor].close;
  const equity = state.cash + state.quantity * price;
  const hold = (CAPITAL - FEE) / candles[state.start].close * price;
  return { equity, returnPct: (equity / CAPITAL - 1) * 100, holdPct: (hold / CAPITAL - 1) * 100 };
}

function randomStart(length: number) {
  const min = HISTORY;
  const max = Math.max(min, length - 60);
  return min + Math.floor(Math.random() * (max - min + 1));
}

export function ReplayTab({ symbol, onSymbol }: { symbol: string; onSymbol: (symbol: string, name?: string) => void }) {
  const chart = useTradingChart(symbol, '1d');
  return (
    <div className="workspace">
      <SymbolPicker symbol={symbol} onSymbol={onSymbol} />
      <Loaded queries={[chart]} shape="figure">
        {() => chart.data!.candles.length < HISTORY + 30
          ? (
            <section className="panel" aria-labelledby="h-replay">
              <div className="panel-head"><h2 id="h-replay">Replay: {symbolName(symbol)}</h2></div>
              <p className="empty-line">Für {symbolName(symbol)} gibt es zu wenig Tageskurse für ein Replay. Wähle einen Wert mit mindestens einem Jahr Kursgeschichte.</p>
            </section>
          )
          : <Replay key={symbol} symbol={symbol} candles={chart.data!.candles} currency={chart.data!.currency} />}
      </Loaded>
    </div>
  );
}

function Replay({ symbol, candles, currency }: { symbol: string; candles: TradingCandle[]; currency: string | null }) {
  const { theme } = useOutletContext<RootContext>();
  const [state, setState] = useState<ReplayState | null>(null);
  const [playing, setPlaying] = useState(false);
  const [startDate, setStartDate] = useState('');
  const last = candles.length - 1;
  const finished = state !== null && state.cursor >= last;

  useEffect(() => {
    if (!playing || !state || finished) return;
    const timer = setInterval(() => setState((s) => (s && s.cursor < last ? { ...s, cursor: s.cursor + 1 } : s)), 700);
    return () => clearInterval(timer);
  }, [playing, state, finished, last]);

  const visible = useMemo(() => (state ? candles.slice(Math.max(0, state.start - HISTORY), state.cursor + 1) : []), [candles, state]);
  const offset = state ? Math.max(0, state.start - HISTORY) : 0;
  const markers = useMemo<ChartMarker[]>(() => (state?.trades ?? []).map((t) => ({
    time: candles[t.index].time, text: t.side === 'buy' ? 'K' : 'V', tone: t.side === 'buy' ? 'pos' : 'neg', above: t.side === 'sell',
  })), [state?.trades, candles]);

  const begin = (index: number) => { setPlaying(false); setState(newReplay(index)); };
  const fromDate = () => {
    const index = candles.findIndex((c) => String(c.time) >= startDate);
    if (index >= HISTORY && index < last) begin(index);
  };

  if (!state) {
    const minDate = String(candles[HISTORY].time);
    const maxDate = String(candles[last - 30].time);
    return (
      <section className="panel" aria-labelledby="h-replay">
        <div className="panel-head"><h2 id="h-replay">Replay: {symbolName(symbol)}</h2></div>
        <p className="hint">Wähle einen Startpunkt in der Vergangenheit. Ab dort siehst du die Kurse Kerze für Kerze, ohne zu wissen, wie es weitergeht, und handelst mit 10.000 € Übungsgeld (1 € Gebühr je Handel). Nichts davon wird gespeichert.</p>
        <div className="tool-row">
          <button type="button" className="btn btn-primary" onClick={() => begin(randomStart(candles.length))}>Zufälliger Start</button>
          <label className="field-inline">
            <span>oder ab</span>
            <input className="input" type="date" min={minDate} max={maxDate} value={startDate} onChange={(e) => setStartDate(e.target.value)} />
          </label>
          <button type="button" className="btn" onClick={fromDate} disabled={!startDate}>Starten</button>
        </div>
      </section>
    );
  }

  const value = replayValue(state, candles);
  const current = candles[state.cursor];
  const step = () => setState((s) => (s && s.cursor < last ? { ...s, cursor: s.cursor + 1 } : s));
  return (
    <>
      <section className="panel" aria-labelledby="h-replay">
        <div className="panel-head chart-head">
          <div>
            <h2 id="h-replay">Replay: {symbolName(symbol)}</h2>
            <p className="sub-line">{dayShort(String(current.time))} · Kurs {fmt(current.close)} {currency ?? ''} · Kerze {state.cursor - state.start + 1}</p>
          </div>
          <div className="chart-controls">
            <button type="button" className="btn btn-sm" onClick={() => setPlaying((p) => !p)} disabled={finished}>
              <Icon name={playing ? 'pause' : 'play'} size={16} />{playing ? 'Pause' : 'Abspielen'}
            </button>
            <button type="button" className="btn btn-sm" onClick={step} disabled={finished || playing}>Nächste Kerze</button>
            <button type="button" className="btn btn-sm" onClick={() => setState(null)}>Neu starten</button>
          </div>
        </div>
        <div className="strip paper-strip">
          <div><div className="kpi-label">Übungskonto</div><div className="kpi-value">{eur(value.equity)}</div><div className="kpi-sub">{state.quantity > 0 ? `${DECIMAL.format(state.quantity)} St. im Depot` : 'alles in Cash'}</div></div>
          <div><div className="kpi-label">Deine Rendite</div><div className={`kpi-value ${tone(value.returnPct)}`}>{pct(value.returnPct)}</div></div>
          <div><div className="kpi-label">Kaufen und Halten</div><div className={`kpi-value ${tone(value.holdPct)}`}>{pct(value.holdPct)}</div><div className="kpi-sub">seit {dayShort(String(candles[state.start].time))}</div></div>
          <div className="replay-actions">
            <button type="button" className="btn btn-primary" onClick={() => setState((s) => s && buyAll(s, candles))} disabled={finished || state.cash <= FEE * 2}>Kaufen</button>
            <button type="button" className="btn" onClick={() => setState((s) => s && sellAll(s, candles))} disabled={finished || state.quantity <= 0}>Verkaufen</button>
          </div>
        </div>
        {finished && (
          <p className={`result-line ${tone(value.returnPct - value.holdPct)}`} role="status">
            Ende der Kurse: Du hast {pct(value.returnPct)} gemacht, Kaufen und Halten {pct(value.holdPct)} bei {state.trades.length} Handel{state.trades.length === 1 ? '' : 'n'}.
          </p>
        )}
        <Suspense fallback={<div className="trading-chart" style={{ height: 440 }} aria-hidden="true" />}>
          <TradingChart viewKey={`replay-${symbol}-${state.start}-${state.cursor}`} candles={visible} indicators={INDICATORS} drawings={NO_DRAWINGS}
            markers={markers.filter((m) => String(m.time) >= String(candles[offset].time))} theme={theme}
            label={`Replay ${symbolName(symbol)}, Stand ${dayShort(String(current.time))}`} />
        </Suspense>
      </section>
    </>
  );
}

const DECIMAL = new Intl.NumberFormat('de-DE', { maximumFractionDigits: 4 });
