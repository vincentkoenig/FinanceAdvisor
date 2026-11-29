// Chart-Arbeitsplatz: Symbol suchen, Zeiteinheit und Indikatoren wählen, im Chart zeichnen. Werkzeuge:
// waagerechte Linie (ein Klick, optional mit Kursalarm per Push), Trendlinie, Fibonacci und Preiszone
// (je zwei Klicks). Zeichnungen speichert der Server pro Symbol; Indikatoren merkt sich der Browser.
import { Suspense, lazy, useMemo, useState, type ReactNode } from 'react';
import { useOutletContext } from 'react-router';
import { ApiError } from '../../api/client';
import {
  type Drawing, type DrawingKind, type DrawingPoint, type Interval, useDrawingActions, useDrawings, useTradingChart, useTradingSearch,
} from '../../api/trading';
import { useIsPhone } from '../../components/Fold';
import { Icon } from '../../components/Icon';
import { Loaded } from '../../components/Loaded';
import type { RootContext } from '../../components/Shell';
import { useToast } from '../../components/Toast';
import { pct, pctTone } from '../../lib/format';
import { INDICATORS } from './indicators';
import { QUICK, recentSymbols, symbolName } from './symbols';
import type { ChartMarker, ExtraLine } from './TradingChart';

const TradingChart = lazy(() => import('./TradingChart').then((m) => ({ default: m.TradingChart })));

const INTERVALS: [Interval, string][] = [['1h', '1 Std'], ['4h', '4 Std'], ['1d', 'Tag'], ['1w', 'Woche'], ['1mo', 'Monat']];
const TOOLS: [DrawingKind | 'none', string][] = [['none', 'Zeiger'], ['hline', 'Linie'], ['trend', 'Trend'], ['fib', 'Fibonacci'], ['zone', 'Zone']];
const KIND_NAMES: Record<DrawingKind, string> = { hline: 'Linie', trend: 'Trendlinie', fib: 'Fibonacci', zone: 'Zone' };
const INDICATOR_KEY = 'fintrack-trading-indicators';
const DEFAULT_INDICATORS = ['sma50', 'sma200', 'volume', 'rsi'];

const price = new Intl.NumberFormat('de-DE', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const small = new Intl.NumberFormat('de-DE', { maximumSignificantDigits: 4 });
/** Kurs: ab 1 mit zwei Nachkommastellen, darunter (z. B. kleine Kryptowerte) vier gültige Ziffern */
export const fmt = (value: number) => (Math.abs(value) >= 1 ? price : small).format(value);

function storedIndicators(): string[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(INDICATOR_KEY) ?? 'null');
    return Array.isArray(parsed) ? parsed.filter((id) => INDICATORS.some((i) => i.id === id)) : DEFAULT_INDICATORS;
  } catch {
    return DEFAULT_INDICATORS;
  }
}

type Props = {
  symbol: string;
  onSymbol: (symbol: string, name?: string) => void;
  /** Zusätzliche Kurslinien und Markierungen, z. B. offene Positionen aus dem Probehandel */
  extraLines?: ExtraLine[];
  markers?: ChartMarker[];
  /** Platz neben dem Chart, z. B. die Ordermaske */
  aside?: ReactNode;
};

export function ChartWorkspace({ symbol, onSymbol, extraLines, markers, aside }: Props) {
  const [interval, setInterval] = useState<Interval>('1d');
  const [indicators, setIndicators] = useState<string[]>(storedIndicators);
  const [tool, setTool] = useState<DrawingKind | 'none'>('none');
  const [pending, setPending] = useState<DrawingPoint | null>(null);
  const chart = useTradingChart(symbol, interval);
  const drawings = useDrawings(symbol);
  const actions = useDrawingActions(symbol);
  const notify = useToast();
  const { theme } = useOutletContext<RootContext>();
  const phone = useIsPhone();
  const candles = chart.data?.candles ?? [];
  const last = candles[candles.length - 1];
  const prev = candles[candles.length - 2];
  const change = last && prev ? (last.close / prev.close - 1) * 100 : null;

  const toggleIndicator = (id: string) => {
    const next = indicators.includes(id) ? indicators.filter((i) => i !== id) : [...indicators, id];
    setIndicators(next);
    localStorage.setItem(INDICATOR_KEY, JSON.stringify(next));
  };
  const chooseTool = (next: DrawingKind | 'none') => { setTool(next); setPending(null); };
  const save = (kind: DrawingKind, points: DrawingPoint[]) => actions.add.mutate({ kind, points }, {
    onSuccess: () => notify(`${KIND_NAMES[kind]} gespeichert`),
    onError: (error) => notify(error.message, { error: true }),
  });
  const onPick = (point: DrawingPoint) => {
    if (tool === 'none') return;
    if (tool === 'hline') { save('hline', [{ price: point.price }]); return; }
    if (!pending) { setPending(point); return; }
    const points = tool === 'trend' ? [pending, point] : [{ price: pending.price }, { price: point.price }];
    setPending(null);
    save(tool, points);
  };

  const notFound = chart.error instanceof ApiError && chart.error.status === 404;
  const help = tool === 'none' ? null
    : tool === 'hline' ? 'Klicke in den Chart, um die Linie bei diesem Kurs zu setzen.'
      : pending ? 'Jetzt den zweiten Punkt anklicken.' : `Klicke den ersten Punkt der ${KIND_NAMES[tool]} an.`;
  const memoDrawings = useMemo(() => drawings.data ?? [], [drawings.data]);

  return (
    <div className="workspace">
      <SymbolPicker symbol={symbol} onSymbol={onSymbol} />

      <section className="panel" aria-labelledby="h-symbol">
        <div className="panel-head chart-head">
          <div>
            <h2 id="h-symbol">{symbolName(symbol)}{symbolName(symbol) !== symbol && <> <span className="muted symbol-code">{symbol}</span></>}</h2>
            {last && (
              <p className="sub-line">
                <span className="num strong">{fmt(last.close)}</span> {chart.data?.currency ?? ''}
                {change !== null && <> · <span className={pctTone(change)}>{pct(change)}</span> zur Vorkerze</>}
                {chart.isFetching && <span className="muted"> · aktualisiert …</span>}
              </p>
            )}
          </div>
          <div className="chart-controls">
            <div className="segmented" role="group" aria-label="Zeiteinheit">
              {INTERVALS.map(([key, text]) => (
                <button key={key} type="button" aria-pressed={interval === key} onClick={() => setInterval(key)}>{text}</button>
              ))}
            </div>
            <details className="indicator-menu">
              <summary className="btn btn-sm">Indikatoren ({indicators.length})</summary>
              <div className="indicator-list" role="group" aria-label="Indikatoren">
                {INDICATORS.map((i) => (
                  <label key={i.id} className="indicator-option">
                    <input type="checkbox" className="check" checked={indicators.includes(i.id)} onChange={() => toggleIndicator(i.id)} />
                    {i.label}
                  </label>
                ))}
              </div>
            </details>
          </div>
        </div>
        <div className="tool-row">
          <div className="segmented" role="group" aria-label="Zeichenwerkzeug">
            {TOOLS.map(([key, text]) => (
              <button key={key} type="button" aria-pressed={tool === key} onClick={() => chooseTool(key)}>{text}</button>
            ))}
          </div>
          {help && <span className="hint" role="status">{help}</span>}
        </div>
        <div className={aside ? 'chart-with-aside' : undefined}>
          <div className="min0">
            {notFound
              ? <p className="empty-line">Für {symbol} gibt es in dieser Zeiteinheit keine Kurse. Probiere eine andere Zeiteinheit oder ein anderes Symbol.</p>
              : (
                <Loaded queries={[chart]} shape="figure">
                  {() => (
                    <Suspense fallback={<div className="trading-chart" style={{ height: phone ? 320 : 440 }} aria-hidden="true" />}>
                      <TradingChart viewKey={`${chart.data!.symbol}-${chart.data!.interval}`} candles={candles} indicators={indicators} drawings={memoDrawings}
                        pending={pending} extraLines={extraLines} markers={markers} theme={theme} onPick={onPick} height={phone ? 320 : 440}
                        label={`Kerzenchart ${symbolName(symbol)}, ${candles.length} Kerzen, letzter Kurs ${last ? fmt(last.close) : '–'}`} />
                    </Suspense>
                  )}
                </Loaded>
              )}
          </div>
          {aside}
        </div>
      </section>

      <DrawingList drawings={memoDrawings} actions={actions} />
    </div>
  );
}

export function SymbolPicker({ symbol, onSymbol }: { symbol: string; onSymbol: Props['onSymbol'] }) {
  const [query, setQuery] = useState('');
  const search = useTradingSearch(query);
  const quick = [...recentSymbols(), ...QUICK.filter((q) => !recentSymbols().some((r) => r.symbol === q.symbol))].slice(0, 10);
  const pickHit = (next: string, name: string) => { onSymbol(next, name); setQuery(''); };

  return (
    <div className="symbol-picker">
      <label className="search-field">
        <Icon name="search" size={16} />
        <span className="sr-only">Symbol suchen</span>
        <input className="input" type="search" placeholder="Aktie, ETF, Krypto, Index, Devisen suchen …" value={query}
          onChange={(e) => setQuery(e.target.value)} />
      </label>
      {query.trim() && (
        <div className="search-hits" aria-label="Suchtreffer" role="region">
          {search.isPending && <p className="hint">Sucht …</p>}
          {search.data?.length === 0 && <p className="hint">Nichts gefunden.</p>}
          <ul className="plain-list">
            {search.data?.map((hit) => (
              <li key={hit.symbol}>
                <button className="row row-btn" onClick={() => pickHit(hit.symbol, hit.name)}>
                  <span className="grow"><span className="trunc">{hit.name}</span><span className="sub-line">{hit.symbol}{hit.exchange ? ` · ${hit.exchange}` : ''}</span></span>
                  <span className="pill">{hit.type}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="quick" role="group" aria-label="Schnellauswahl">
        {quick.map((q) => (
          <button key={q.symbol} type="button" className="chip" aria-pressed={q.symbol === symbol} onClick={() => onSymbol(q.symbol, q.name)}>{q.name}</button>
        ))}
      </div>
    </div>
  );
}

function DrawingList({ drawings, actions }: { drawings: Drawing[]; actions: ReturnType<typeof useDrawingActions> }) {
  const notify = useToast();
  if (drawings.length === 0) return null;
  const alarm = (d: Drawing, on: boolean) => actions.change.mutate({ id: d.id, alert: on }, {
    onSuccess: (r) => notify(on ? `Alarm scharf: Meldung, wenn der Kurs ${r.alert_direction === 'above' ? 'über' : 'unter'} ${fmt(d.points[0].price)} geht` : 'Alarm aus'),
    onError: (error) => notify(error.message, { error: true }),
  });
  return (
    <section className="panel" aria-labelledby="h-drawings">
      <div className="panel-head"><h2 id="h-drawings">Zeichnungen</h2></div>
      <div className="rows">
        {drawings.map((d) => (
          <div className="row" key={d.id}>
            <div className="grow">
              <span>{KIND_NAMES[d.kind]}</span>
              <span className="sub-line">
                {d.points.map((p) => fmt(p.price)).join(' → ')}
                {d.alert && (d.alert_triggered_at ? ' · Alarm ausgelöst' : ` · Alarm ${d.alert_direction === 'above' ? 'über' : 'unter'} der Linie`)}
              </span>
            </div>
            {d.kind === 'hline' && (
              <button className="btn btn-sm" onClick={() => alarm(d, !d.alert || !!d.alert_triggered_at)} disabled={actions.change.isPending}>
                <Icon name="bell" size={16} />{!d.alert ? 'Alarm an' : d.alert_triggered_at ? 'Neu scharf' : 'Alarm aus'}
              </button>
            )}
            <button className="icon-btn" aria-label={`${KIND_NAMES[d.kind]} löschen`} onClick={() => actions.remove.mutate(d.id)}>
              <Icon name="trash" size={16} />
            </button>
          </div>
        ))}
      </div>
      <p className="hint">Kursalarme prüft FinTrack von 9 bis 21:30 Uhr alle 30 Minuten und meldet sich per Push (Einstellungen → Benachrichtigungen → Trading).</p>
    </section>
  );
}
