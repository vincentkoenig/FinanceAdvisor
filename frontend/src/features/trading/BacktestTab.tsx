// Strategien testen: eine von vier verbreiteten Regeln an bis zu 10 Jahren Tageskursen, immer mit
// Kaufen und Halten als Vergleich. Gehandelt wird am Morgen nach dem Signal, mit Gebühr; das
// erklärt die Seite, damit das Ergebnis nicht schöner wirkt, als es ist.
import { Suspense, lazy, useMemo, useState, type FormEvent } from 'react';
import { useOutletContext } from 'react-router';
import { type BacktestResult, type Strategy, useBacktest } from '../../api/trading';
import type { RootContext } from '../../components/Shell';
import { dayShort, eur, parseAmount, pct, tone } from '../../lib/format';
import { SymbolPicker, fmt } from './ChartWorkspace';
import { symbolName } from './symbols';
import type { ChartMarker } from './TradingChart';

const TradingChart = lazy(() => import('./TradingChart').then((m) => ({ default: m.TradingChart })));
const EquityChart = lazy(() => import('./EquityChart').then((m) => ({ default: m.EquityChart })));

type Param = { key: string; label: string; value: number };
export const STRATEGIES: { id: Strategy; name: string; idea: string; rule: string; params: Param[]; indicators: string[] }[] = [
  {
    id: 'cross', name: 'Durchschnitte kreuzen', idea: 'Dem Trend folgen',
    rule: 'Kauf, wenn die schnelle Linie die langsame von unten kreuzt (Golden Cross), Verkauf beim Kreuz nach unten.',
    params: [{ key: 'fast', label: 'Schnelle Linie (Tage)', value: 50 }, { key: 'slow', label: 'Langsame Linie (Tage)', value: 200 }],
    indicators: ['sma50', 'sma200'],
  },
  {
    id: 'rsi', name: 'RSI-Rücksetzer', idea: 'Rückkehr zur Mitte',
    rule: 'Kauf, wenn der RSI unter die untere Schwelle fällt, Verkauf über der oberen.',
    params: [{ key: 'low', label: 'Kauf unter RSI', value: 30 }, { key: 'high', label: 'Verkauf über RSI', value: 70 }],
    indicators: ['rsi'],
  },
  {
    id: 'breakout', name: 'Ausbruch', idea: 'Neue Hochs kaufen',
    rule: 'Kauf, wenn der Schluss über dem Hoch der letzten Tage liegt; Verkauf, wenn er um den Nachlauf-Stopp unter den höchsten Schluss seit Kauf fällt.',
    params: [{ key: 'lookback', label: 'Hoch der letzten (Tage)', value: 252 }, { key: 'trail', label: 'Nachlauf-Stopp in %', value: 10 }],
    indicators: ['donchian'],
  },
  {
    id: 'analyst', name: 'Analyst-Regel', idea: 'Trend + Rücksetzer',
    rule: 'Kauf über der steigenden 200-Tage-Linie, wenn der RSI unter die Schwelle fällt; Verkauf bei Trendbruch unter der 200-Tage-Linie oder bei Überhitzung.',
    params: [{ key: 'rsi_entry', label: 'Kauf unter RSI', value: 40 }, { key: 'rsi_exit', label: 'Verkauf über RSI', value: 75 },
      { key: 'break_pct', label: 'Trendbruch: % unter 200-T', value: 3 }],
    indicators: ['sma200', 'rsi'],
  },
];
const YEARS = [1, 3, 5, 10] as const;
const DECIMAL = new Intl.NumberFormat('de-DE', { maximumFractionDigits: 2 });

export function BacktestTab({ symbol, onSymbol }: { symbol: string; onSymbol: (symbol: string, name?: string) => void }) {
  const [strategy, setStrategy] = useState<Strategy>('cross');
  const [values, setValues] = useState<Record<string, string>>({});
  const [years, setYears] = useState<(typeof YEARS)[number]>(5);
  const [fee, setFee] = useState('0,1');
  const backtest = useBacktest();
  const chosen = STRATEGIES.find((s) => s.id === strategy)!;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const params: Record<string, number> = {};
    for (const p of chosen.params) {
      const value = parseAmount(values[`${strategy}.${p.key}`] ?? String(p.value));
      if (value !== null && !Number.isNaN(value)) params[p.key] = value;
    }
    const feePct = parseAmount(fee);
    backtest.mutate({ symbol, strategy, params, years, fee_pct: feePct === null || Number.isNaN(feePct) ? 0.1 : feePct });
  };

  return (
    <div className="workspace">
      <SymbolPicker symbol={symbol} onSymbol={onSymbol} />
      <section className="panel" aria-labelledby="h-backtest">
        <div className="panel-head"><h2 id="h-backtest">Strategie testen: {symbolName(symbol)}</h2></div>
        <form className="backtest-form" onSubmit={submit}>
          <div className="strategy-cards" role="radiogroup" aria-label="Strategie">
            {STRATEGIES.map((s) => (
              <label key={s.id} className={`strategy-card${s.id === strategy ? ' on' : ''}`}>
                <input type="radio" name="strategy" className="sr-only" checked={s.id === strategy} onChange={() => setStrategy(s.id)} />
                <span className="strong">{s.name}</span>
                <span className="sub-line">{s.idea}</span>
              </label>
            ))}
          </div>
          <p className="hint">{chosen.rule}</p>
          <div className="param-row">
            {chosen.params.map((p) => (
              <label key={p.key} className="field-inline">
                <span>{p.label}</span>
                <input className="input num" inputMode="decimal" value={values[`${strategy}.${p.key}`] ?? String(p.value)}
                  onChange={(e) => setValues((v) => ({ ...v, [`${strategy}.${p.key}`]: e.target.value }))} />
              </label>
            ))}
            <label className="field-inline">
              <span>Gebühr je Handel in %</span>
              <input className="input num" inputMode="decimal" value={fee} onChange={(e) => setFee(e.target.value)} />
            </label>
          </div>
          <div className="tool-row">
            <div className="segmented" role="group" aria-label="Zeitraum">
              {YEARS.map((y) => (
                <button key={y} type="button" aria-pressed={years === y} onClick={() => setYears(y)}>{y} {y === 1 ? 'Jahr' : 'Jahre'}</button>
              ))}
            </div>
            <button type="submit" className="btn btn-primary" disabled={backtest.isPending}>{backtest.isPending ? 'Rechnet …' : 'Test starten'}</button>
          </div>
        </form>
        {backtest.isError && <p className="err" role="alert">{backtest.error.message}</p>}
      </section>
      {backtest.data && <Result data={backtest.data} />}
    </div>
  );
}

function Result({ data }: { data: BacktestResult }) {
  const { theme } = useOutletContext<RootContext>();
  const s = data.stats;
  const indicators = STRATEGIES.find((x) => x.id === data.strategy)!.indicators;
  const markers = useMemo<ChartMarker[]>(() => [
    ...data.trades.flatMap((t) => [
      { time: t.entry_date, text: 'K', tone: 'pos' as const },
      { time: t.exit_date, text: 'V', tone: 'neg' as const, above: true },
    ]),
    ...(data.open_trade ? [{ time: data.open_trade.entry_date, text: 'K', tone: 'pos' as const }] : []),
  ], [data]);
  const beat = s.return_pct - s.buy_hold_return_pct;
  return (
    <>
      <section className="panel" aria-labelledby="h-result">
        <div className="panel-head">
          <h2 id="h-result">Ergebnis {dayShort(s.start)} bis {dayShort(s.end)}</h2>
        </div>
        <p className={`result-line ${tone(beat)}`}>
          {beat >= 0 ? `Die Strategie lag ${DECIMAL.format(beat)} Prozentpunkte vor Kaufen und Halten.`
            : `Kaufen und Halten lag ${DECIMAL.format(-beat)} Prozentpunkte vor der Strategie.`}
        </p>
        <div className="table-wrap">
          <table className="table compare-table">
            <thead><tr><th scope="col" /><th scope="col" className="r">Strategie</th><th scope="col" className="r">Kaufen und Halten</th></tr></thead>
            <tbody>
              <tr><th scope="row">Rendite</th><td className={`r ${tone(s.return_pct)}`}>{pct(s.return_pct)}</td><td className={`r ${tone(s.buy_hold_return_pct)}`}>{pct(s.buy_hold_return_pct)}</td></tr>
              <tr><th scope="row">Aus 10.000 € wurden</th><td className="r">{eur(s.final_equity, { digits: 0 })}</td><td className="r">{eur(10000 * (1 + s.buy_hold_return_pct / 100), { digits: 0 })}</td></tr>
              <tr><th scope="row">Größter Rückgang</th><td className="r neg">{pct(s.max_drawdown_pct)}</td><td className="r neg">{pct(s.buy_hold_max_drawdown_pct)}</td></tr>
              <tr><th scope="row">Trades</th><td className="r">{s.trades}{data.open_trade ? ' + 1 offen' : ''}</td><td className="r">1</td></tr>
              <tr><th scope="row">Trefferquote</th><td className="r">{s.win_rate === null ? '–' : `${DECIMAL.format(s.win_rate)} %`}</td><td className="r">–</td></tr>
              <tr><th scope="row">Ø je Trade</th><td className="r">{s.avg_trade_pct === null ? '–' : pct(s.avg_trade_pct)}</td><td className="r">–</td></tr>
              <tr><th scope="row">Zeit im Markt</th><td className="r">{DECIMAL.format(s.exposure_pct)} %</td><td className="r">100 %</td></tr>
            </tbody>
          </table>
        </div>
        <Suspense fallback={<div className="equity-chart" aria-hidden="true" />}>
          <EquityChart curve={data.curve} theme={theme} label={`Kontowert der Strategie gegen Kaufen und Halten, Ende ${eur(s.final_equity, { digits: 0 })}`} />
        </Suspense>
        <p className="chart-legend"><span><i className="key key-sma50" />Strategie</span><span><i className="key key-hold" />Kaufen und Halten</span></p>
        <p className="hint">Gehandelt wird zur Eröffnung am Tag nach dem Signal, mit Gebühr. Ein Backtest zeigt nur, wie eine Regel in der Vergangenheit funktioniert hätte, nicht wie sie künftig läuft.</p>
      </section>

      <section className="panel" aria-labelledby="h-bt-chart">
        <div className="panel-head"><h2 id="h-bt-chart">Trades im Chart</h2></div>
        <Suspense fallback={<div className="trading-chart" style={{ height: 440 }} aria-hidden="true" />}>
          <TradingChart viewKey={`bt-${data.symbol}-${data.strategy}-${data.years}`} candles={data.candles} indicators={indicators} drawings={NO_DRAWINGS}
            markers={markers} theme={theme} fit label={`Kerzenchart ${data.symbol} mit ${s.trades} Trades der Strategie`} />
        </Suspense>
        {(data.trades.length > 0 || data.open_trade) && (
          <div className="rows">
            {data.open_trade && (
              <div className="row">
                <div className="grow">
                  <span>{dayShort(data.open_trade.entry_date)} → noch offen</span>
                  <span className="sub-line">{fmt(data.open_trade.entry_price)} → {fmt(data.open_trade.current_price)} {data.currency ?? ''}</span>
                </div>
                <span className={`end ${tone(data.open_trade.return_pct)}`}>{pct(data.open_trade.return_pct)}</span>
              </div>
            )}
            {[...data.trades].reverse().map((t) => (
              <div className="row" key={t.entry_date}>
                <div className="grow">
                  <span>{dayShort(t.entry_date)} → {dayShort(t.exit_date)}</span>
                  <span className="sub-line">{fmt(t.entry_price)} → {fmt(t.exit_price)} {data.currency ?? ''} · {t.days} Tage</span>
                </div>
                <span className={`end ${tone(t.return_pct)}`}>{pct(t.return_pct)}</span>
              </div>
            ))}
          </div>
        )}
      </section>
    </>
  );
}

const NO_DRAWINGS: never[] = [];
