// Detailseite eines Werts aus Depot oder Watchlist. Frage der Seite: Wo steht der Kurs, und warum sagt
// der Analyst, was er sagt? Kerzenchart mit 50-/200-Tage-Linie, RSI, eigenen Käufen (K) und Verkäufen (V)
// und den Einschätzungen des Analysten (A), daneben die Einordnung in Worten und der nächste Zahlentermin.
// Kurse je Stück sind keine Vermögensangaben und bleiben auch beim Ausblenden der Beträge sichtbar.
import { Suspense, lazy, useMemo, useState } from 'react';
import { Link, useOutletContext, useParams } from 'react-router';
import { type ChartRange, useAssetChart } from '../../api/chart';
import { ApiError } from '../../api/client';
import { Icon } from '../../components/Icon';
import { Loaded } from '../../components/Loaded';
import type { RootContext } from '../../components/Shell';
import { dayShort, eur, pct, pctTone } from '../../lib/format';
import { daysUntil } from '../../api/events';
import { inDays } from '../contracts/model';
import { chartMarkers, reading, RSI_TEXT } from './model';
import './asset.css';

const CandleChart = lazy(() => import('./CandleChart').then((m) => ({ default: m.CandleChart })));

const RANGES: [ChartRange, string][] = [['3m', '3 M'], ['1y', '1 J'], ['5y', '5 J']];

export function AssetPage() {
  const { assetId } = useParams();
  const id = Number(assetId);
  const [range, setRange] = useState<ChartRange>('1y');
  const [show, setShow] = useState({ sma50: true, sma200: true, rsi: true });
  const chart = useAssetChart(id, range);
  const { theme } = useOutletContext<RootContext>();
  const data = chart.data;
  const markers = useMemo(() => (data ? chartMarkers(data) : []), [data]);
  const read = data ? reading(data.candles) : null;
  const today = new Date();

  const toggle = (key: keyof typeof show) => setShow((s) => ({ ...s, [key]: !s[key] }));

  if (chart.error instanceof ApiError && chart.error.status === 404) {
    return (
      <>
        <div className="title-row"><div className="text"><h1>Kurs-Chart</h1></div></div>
        <p className="empty-line">Diesen Wert gibt es weder in deinem Depot noch auf deiner Watchlist. Zurück zum <Link to="/portfolio" className="link">Portfolio</Link>.</p>
      </>
    );
  }

  return (
    <>
      <Link to="/portfolio" className="btn btn-text btn-sm back-link"><Icon name="left" size={16} />Portfolio</Link>
      <div className="title-row">
        <div className="text">
          <h1>{data?.asset.name ?? 'Kurs-Chart'}</h1>
          <p className="sub">
            {data && <>{data.asset.symbol}</>}
            {read && <> · <span className="num">{eur(read.last.close)}</span> am {dayShort(read.last.date)}</>}
            {read && read.changePct !== null && <> · <span className={pctTone(read.changePct)}>{pct(read.changePct)}</span> im Zeitraum</>}
          </p>
        </div>
      </div>

      <section className="panel" aria-labelledby="h-chart">
        <div className="panel-head chart-head">
          <h2 id="h-chart">Kursverlauf</h2>
          <div className="chart-controls">
            <div className="segmented" role="group" aria-label="Zeitraum">
              {RANGES.map(([key, text]) => (
                <button key={key} type="button" aria-pressed={range === key} onClick={() => setRange(key)}>{text}</button>
              ))}
            </div>
            <div className="segmented" role="group" aria-label="Linien">
              <button type="button" aria-pressed={show.sma50} onClick={() => toggle('sma50')}>50 T</button>
              <button type="button" aria-pressed={show.sma200} onClick={() => toggle('sma200')}>200 T</button>
              <button type="button" aria-pressed={show.rsi} onClick={() => toggle('rsi')}>RSI</button>
            </div>
          </div>
        </div>
        <Loaded queries={[chart]} shape="figure">
          {() => data!.candles.length === 0
            ? <p className="empty-line">Für diesen Wert liefert die Kursquelle gerade keine Tageskurse.</p>
            : (
              <>
                <Suspense fallback={<div className="candle-chart" aria-hidden="true" />}>
                  <CandleChart candles={data!.candles} markers={markers} show={show} theme={theme}
                    label={`Kerzenchart ${data!.asset.name}, ${data!.candles.length} Handelstage, letzter Schluss ${eur(read!.last.close)}`} />
                </Suspense>
                <p className="chart-legend">
                  <span><i className="key key-sma50" />50-Tage-Linie</span>
                  <span><i className="key key-sma200" />200-Tage-Linie</span>
                  <span><b>K</b> Kauf · <b>V</b> Verkauf · <b>A</b> Analyst</span>
                  {chart.isFetching && <span className="muted">lädt …</span>}
                </p>
              </>
            )}
        </Loaded>
      </section>

      {data && read && (
        <div className="grid grid-2">
          <section className="panel" aria-labelledby="h-reading">
            <div className="panel-head"><h2 id="h-reading">Einordnung</h2></div>
            <div className="rows">
              <div className="row">
                <div className="grow"><span>Trend</span><span className="sub-line">Kurs gegen die 200-Tage-Linie</span></div>
                <div className="end">
                  {read.vsSma200 === null ? <span className="muted">zu wenig Historie</span>
                    : <><span className={pctTone(read.vsSma200)}>{pct(read.vsSma200)}</span>
                      <span className="sub-line">{read.trend === 'up' ? 'darüber' : 'darunter'}</span></>}
                </div>
              </div>
              <div className="row">
                <div className="grow"><span>RSI 14</span><span className="sub-line">{read.rsiZone ? RSI_TEXT[read.rsiZone] : 'zu wenig Historie'}</span></div>
                <div className="end num">{read.last.rsi === null ? '–' : read.last.rsi.toLocaleString('de-DE', { maximumFractionDigits: 0 })}</div>
              </div>
              <div className="row">
                <div className="grow"><span>Spanne im Zeitraum</span><span className="sub-line">Tief bis Hoch</span></div>
                <div className="end num">{eur(read.low)} – {eur(read.high)}</div>
              </div>
              <div className="row">
                <div className="grow"><span>Nächste Quartalszahlen</span><span className="sub-line">{data.asset.asset_type === 'stock' ? 'laut Yahoo Finance' : 'nur bei Einzelaktien'}</span></div>
                <div className="end">
                  {data.next_earnings
                    ? <><span>{dayShort(data.next_earnings)}</span><span className="sub-line">{inDays(daysUntil(data.next_earnings, today))}</span></>
                    : <span className="muted">nicht bekannt</span>}
                </div>
              </div>
            </div>
          </section>

          <section className="panel" aria-labelledby="h-signals">
            <div className="panel-head">
              <h2 id="h-signals">Analyst</h2>
              <Link to="/analyse" className="btn btn-text btn-sm">Alle Einschätzungen</Link>
            </div>
            {data.signals.length === 0
              ? <p className="empty-line">Im gewählten Zeitraum gibt es keine Einschätzung zu diesem Wert. Der Analyst schaut sonntags auf Depot und Watchlist.</p>
              : (
                <div className="rows">
                  {[...data.signals].reverse().slice(0, 6).map((s) => (
                    <div className="row signal-row" key={s.date}>
                      <div className="grow">
                        <span className="strong">{s.label}</span>
                        <span className="sub-line">{dayShort(s.date)} · Zuversicht {s.confidence} · Kurs {eur(s.price)}</span>
                        <p className="signal-text">{s.reasoning}</p>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            <p className="hint">Automatisch erzeugt, keine Anlageberatung.</p>
          </section>
        </div>
      )}
    </>
  );
}
