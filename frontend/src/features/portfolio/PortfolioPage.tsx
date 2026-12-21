// Portfolio. Frage der Seite: Wie hat sich mein Depot entwickelt?
// Oben der Depotwert als Leitfläche mit Wertverlauf und Zeitraum, daneben die Aufteilung nach
// Anlageart, darunter Reiter für Positionen, Watchlist, Transaktionen, Sparpläne, Dividenden und
// realisierte Gewinne (FIFO, mit geschätztem Sparerpauschbetrag).
// Kaufen, Verkaufen, Beobachten und Sparpläne laufen über Dialoge (dialogs.tsx).
import { useState } from 'react';
import { Link } from 'react-router';
import {
  type Dividend, type SavingsPlan, type Trade,
  useDividends, useExecutePlan, usePerformance, usePortfolioHistory, usePositions, useSavingsPlans, useTrades,
} from '../../api/overview';
import {
  type PlanSuggestion, type RealizedGains, type Sale, type WatchItem,
  useCreatePlan, useDismissPlan, usePlanSuggestions, useRealizedGains, useTaxJoint, useWatchlist,
} from '../../api/portfolio';
import { earningsByAsset, useCalendar } from '../../api/events';
import { CountUp } from '../../components/CountUp';
import { AssetLogo } from '../../components/AssetLogo';
import { Icon } from '../../components/Icon';
import { Loaded } from '../../components/Loaded';
import { useToast } from '../../components/Toast';
import { ReturnChart } from '../../components/ReturnChart';
import { ValueChart } from '../../components/ValueChart';
import { useIsPhone } from '../../components/Fold';
import { dayShort, parseDay, pct, pctTone, tone } from '../../lib/format';
import { useMoney } from '../../lib/privacy';
import { type PositionRow, costPrice, planDates, portfolioTotals, positionRows } from '../home/model';
import { Heatmap } from './Heatmap';
import { AddAssetDialog, DeletePlanDialog, type PlanAsset, PlanDialog, PositionDialog, WatchDialog } from './dialogs';
import {
  type Range, RANGES, type Slice, type Sort, type SortKey,
  allocation, dividendsThisYear, finding, rangeChange, rangeSeries, returnSeries, returnStats, sortRows, tradeMarks,
} from './model';
import './gains.css';
import '../../components/table.css';
import './portfolio.css';

type AllocView = 'bar' | 'ring';
const ALLOC_KEY = 'ft-alloc-view';
// Leitfläche: Depotwert in Euro oder Rendite ohne Käufe und Verkäufe neben dem Vergleichsindex
type HeroView = 'value' | 'return';
const HERO_KEY = 'ft-portfolio-hero';

function storedHeroView(): HeroView {
  try {
    return localStorage.getItem(HERO_KEY) === 'return' ? 'return' : 'value';
  } catch {
    return 'value';
  }
}

function storedAllocView(): AllocView {
  try {
    return localStorage.getItem(ALLOC_KEY) === 'ring' ? 'ring' : 'bar';
  } catch {
    return 'bar';
  }
}

const TABS = [
  { id: 'positions', label: 'Positionen' },
  { id: 'watchlist', label: 'Watchlist' },
  { id: 'trades', label: 'Transaktionen' },
  { id: 'plans', label: 'Sparpläne' },
  { id: 'dividends', label: 'Dividenden' },
  { id: 'gains', label: 'Gewinne' },
] as const;
type Tab = (typeof TABS)[number]['id'];

// Welcher Dialog offen ist; die Daten der Zeile kommen beim Öffnen mit
type Open =
  | { type: 'add' | 'watch-add' | 'plan' }
  | { type: 'position'; row: PositionRow }
  | { type: 'watch'; item: WatchItem }
  | { type: 'delete-plan'; plan: SavingsPlan }
  | null;

// Dividenden je Anteil haben oft mehr als zwei Nachkommastellen
const perShareDigits = (value: number) => (Number(value.toFixed(2)) === value ? 2 : 4);

const dayNumeric = (iso: string) => parseDay(iso).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' });

export function PortfolioPage() {
  const { eur } = useMoney();
  const positions = usePositions();
  const history = usePortfolioHistory();
  const trades = useTrades();
  const dividends = useDividends();
  const watchlist = useWatchlist();
  const plans = useSavingsPlans();
  const foundPlans = usePlanSuggestions().data?.length ?? 0;
  const [open, setOpen] = useState<Open>(null);
  const close = () => setOpen(null);
  const [range, setRange] = useState<Range>('1M');
  const [allocView, setAllocViewState] = useState<AllocView>(storedAllocView);
  const [heroView, setHeroViewState] = useState<HeroView>(storedHeroView);
  const performance = usePerformance(heroView === 'return');
  const [tab, setTab] = useState<Tab>('positions');
  const phone = useIsPhone();
  const today = new Date();

  const setAllocView = (view: AllocView) => {
    setAllocViewState(view);
    try { localStorage.setItem(ALLOC_KEY, view); } catch { /* nur eine Bequemlichkeit */ }
  };

  const setHeroView = (view: HeroView) => {
    setHeroViewState(view);
    try { localStorage.setItem(HERO_KEY, view); } catch { /* nur eine Bequemlichkeit */ }
  };

  const rows = positions.data ? positionRows(positions.data) : null;
  const totals = positions.data ? portfolioTotals(positions.data) : null;
  const series = history.data && totals ? rangeSeries(history.data, range, today, totals.value) : null;
  const change = series && trades.data ? rangeChange(series, trades.data) : null;
  const marks = series && trades.data ? tradeMarks(series, trades.data) : [];
  const found = rows ? finding(rows) : null;
  const benchmarkName = performance.data?.benchmark?.name ?? null;
  const returns = performance.data ? returnSeries(performance.data.points, range, today) : null;
  const depotStats = returns ? returnStats(returns.map((p) => p.date), returns.map((p) => p.portfolio)) : null;
  const benchReturns = returns && benchmarkName ? returns.filter((p) => p.benchmark !== null) : [];
  const benchStats = benchReturns.length >= 2 ? returnStats(benchReturns.map((p) => p.date), benchReturns.map((p) => p.benchmark!)) : null;
  const words = RANGES.find((r) => r.key === range)!.words;
  const gap = depotStats && benchStats ? depotStats.total - benchStats.total : null;
  const counts: Record<Tab, number | undefined> = {
    positions: positions.data?.length, watchlist: watchlist.data?.length, trades: trades.data?.length,
    // Erkannte zählen mit, sonst übersieht man sie hinter einer 0
    plans: plans.data && plans.data.length + foundPlans, dividends: dividends.data?.length, gains: undefined,
  };
  // Ein Sparplan geht auf ein Asset aus dem Depot oder der Watchlist
  const planAssets: PlanAsset[] = [...(positions.data ?? []), ...(watchlist.data ?? [])]
    .filter((a, i, all) => all.findIndex((b) => b.asset_id === a.asset_id) === i)
    .map((a) => ({ asset_id: a.asset_id, name: a.name }));

  return (
    <>
      <div className="title-row">
        <div className="text">
          <h1>Portfolio</h1>
          <p className="sub">
            {found?.kind === 'gain' && found.top.gain > 0 && <>{found.top.name} trägt <span className="pos">{eur(found.top.gain, { sign: true })}</span> zu deinem Gewinn von {eur(found.total)} bei</>}
            {found?.kind === 'gain' && found.top.gain <= 0 && <>Seit Kauf unverändert</>}
            {found?.kind === 'loss' && <>Seit Kauf <span className="neg">{eur(found.total)}</span>, am meisten bei {found.top.name} mit {eur(found.top.gain)}</>}
            {rows && rows.length === 0 && <>Noch keine Positionen im Depot</>}
          </p>
        </div>
        <div className="actions">
          <Link to="/portfolio/import" className="btn"><Icon name="upload" size={16} />Importieren</Link>
          <button className="btn btn-primary" onClick={() => setOpen({ type: 'add' })}><Icon name="plus" size={16} />Asset hinzufügen</button>
        </div>
      </div>

      <div className="grid grid-3">
        <section className="panel hero span-2" aria-labelledby="h-value">
          <div className="hero-head">
            <div className="grow">
              {heroView === 'value' ? (
                <>
                  <h2 className="lead-label" id="h-value">Depotwert</h2>
                  <Loaded queries={[positions]} shape="figure">
                    {() => (
                      <>
                        <div className="lead-figure"><CountUp value={totals!.value} format={eur} /></div>
                        <p className="lead-sub num">
                          {change
                            ? <><span className={tone(change.abs)}>{eur(change.abs, { sign: true })}{change.pct !== null && ` (${pct(change.pct)})`}</span> {words}</>
                            : history.isPending || trades.isPending ? 'Verlauf lädt …' : 'Noch kein Verlauf'}
                        </p>
                      </>
                    )}
                  </Loaded>
                </>
              ) : (
                <>
                  <h2 className="lead-label" id="h-value">Rendite ohne Käufe und Verkäufe</h2>
                  <Loaded queries={[performance]} shape="figure">
                    {() => depotStats ? (
                      <>
                        <div className={`lead-figure ${pctTone(depotStats.total)}`}>{pct(depotStats.total)}</div>
                        <p className="lead-sub num">
                          {benchStats && gap !== null
                            ? <>{benchmarkName} <span className={pctTone(benchStats.total)}>{pct(benchStats.total)}</span> {words}{' · '}
                              {Math.abs(gap) < 0.05 ? 'gleichauf' : <><b>{pct(Math.abs(gap), { sign: false }).replace('%', 'Prozentpunkte')}</b> {gap > 0 ? 'besser' : 'schlechter'}</>}</>
                            : words}
                        </p>
                      </>
                    ) : <p className="lead-sub">Noch kein Verlauf</p>}
                  </Loaded>
                </>
              )}
            </div>
            <div className="hero-controls">
              <div className="segmented" role="group" aria-label="Ansicht">
                <button aria-pressed={heroView === 'value'} onClick={() => setHeroView('value')}>Wert</button>
                <button aria-pressed={heroView === 'return'} onClick={() => setHeroView('return')}>Rendite</button>
              </div>
              <div className="segmented" role="group" aria-label="Zeitraum">
                {RANGES.map((r) => (
                  <button key={r.key} aria-pressed={range === r.key} onClick={() => setRange(r.key)}>{r.key}</button>
                ))}
              </div>
            </div>
          </div>
          <div className="chart-slot">
            {heroView === 'value' ? (
              <Loaded queries={[history, positions]} shape="chart">
                {() => series!.length >= 2
                  ? <ValueChart points={series!} marks={marks} height={phone ? 200 : 240} />
                  : <p className="empty-line">Der Wertverlauf erscheint, sobald dein Depot einen Tag alt ist.</p>}
              </Loaded>
            ) : (
              <Loaded queries={[performance]} shape="chart">
                {() => returns && returns.length >= 2 && depotStats ? (
                  <>
                    <ReturnChart points={returns} benchmarkName={benchmarkName} height={phone ? 180 : 200} />
                    <div className="strip">
                      <ReturnKpi label="Pro Jahr" value={depotStats.perYear} bench={benchStats?.perYear} name={benchmarkName} empty="erst ab einem Jahr" toned />
                      <ReturnKpi label="Schwankung" value={depotStats.volatility} bench={benchStats?.volatility} name={benchmarkName} empty="zu wenige Tage" plain />
                      <ReturnKpi label="Größter Rückgang" value={depotStats.drawdown} bench={benchStats?.drawdown} name={benchmarkName} toned />
                    </div>
                  </>
                ) : <p className="empty-line">Die Rendite erscheint, sobald dein Depot einen Tag alt ist.</p>}
              </Loaded>
            )}
          </div>
        </section>

        <section className="panel" aria-labelledby="h-alloc">
          <div className="panel-head">
            <h2 id="h-alloc">Aufteilung</h2>
            <div className="segmented" role="group" aria-label="Darstellung">
              <button aria-pressed={allocView === 'bar'} onClick={() => setAllocView('bar')} aria-label="Als Balken" title="Als Balken"><Icon name="bars" size={16} /></button>
              <button aria-pressed={allocView === 'ring'} onClick={() => setAllocView('ring')} aria-label="Als Ring" title="Als Ring"><Icon name="ring" size={16} /></button>
            </div>
          </div>
          <Loaded queries={[positions]}>
            {() => {
              const slices = allocation(rows!);
              if (slices.length === 0) return <p className="empty-line">Die Aufteilung erscheint mit der ersten Position.</p>;
              return (
                <>
                  <Allocation slices={slices} view={allocView} total={totals!.value} />
                  {allocView === 'bar' && (
                    <div className="strip">
                      <div>
                        <div className="kpi-label">Einstand</div>
                        <div className="kpi-value kpi-small">{eur(totals!.cost, { digits: 0 })}</div>
                      </div>
                      <div>
                        <div className="kpi-label">Gewinn</div>
                        <div className={`kpi-value kpi-small ${tone(totals!.gain)}`}>{eur(totals!.gain, { sign: true, digits: 0 })}</div>
                        {totals!.gainPct !== null && <div className="kpi-sub">{pct(totals!.gainPct)}</div>}
                      </div>
                    </div>
                  )}
                </>
              );
            }}
          </Loaded>
        </section>
      </div>

      {rows && rows.length > 0 && <Heatmap rows={rows} onOpen={(row) => setOpen({ type: 'position', row })} />}

      <div className="tabs" role="tablist" aria-label="Bereiche">
        {TABS.map((t) => (
          <button key={t.id} role="tab" id={`tab-${t.id}`} aria-controls="tab-panel" aria-selected={tab === t.id} onClick={() => setTab(t.id)}>
            {t.label}{counts[t.id] !== undefined && <span className="count">{counts[t.id]}</span>}
          </button>
        ))}
      </div>
      <section className="panel tab-panel" role="tabpanel" id="tab-panel" aria-labelledby={`tab-${tab}`} key={tab}>
        {tab === 'positions' && (
          <Loaded queries={[positions]}>
            {() => <Positions rows={rows!} onOpen={(row) => setOpen({ type: 'position', row })} />}
          </Loaded>
        )}
        {tab === 'watchlist' && (
          <Watchlist query={watchlist} onAdd={() => setOpen({ type: 'watch-add' })} onOpen={(item) => setOpen({ type: 'watch', item })} />
        )}
        {tab === 'plans' && (
          <Plans query={plans} today={today} onAdd={() => setOpen({ type: 'plan' })} onDelete={(plan) => setOpen({ type: 'delete-plan', plan })} />
        )}
        {tab === 'trades' && (
          <Loaded queries={[trades]}>
            {() => <Trades trades={trades.data!} />}
          </Loaded>
        )}
        {tab === 'dividends' && (
          <Loaded queries={[dividends]}>
            {() => <Dividends dividends={dividends.data!} total={dividendsThisYear(dividends.data!, today)} year={today.getFullYear()} />}
          </Loaded>
        )}
        {tab === 'gains' && <Gains initialYear={today.getFullYear()} />}
      </section>

      {open?.type === 'add' && <AddAssetDialog mode="buy" onClose={close} />}
      {open?.type === 'watch-add' && <AddAssetDialog mode="watch" onClose={close} />}
      {open?.type === 'position' && <PositionDialog row={open.row} onClose={close} />}
      {open?.type === 'watch' && <WatchDialog item={open.item} onClose={close} />}
      {open?.type === 'plan' && <PlanDialog assets={planAssets} onClose={close} />}
      {open?.type === 'delete-plan' && <DeletePlanDialog plan={open.plan} onClose={close} />}
    </>
  );
}

// Kennzahl der Rendite-Ansicht, darunter derselbe Wert für den Index
function ReturnKpi({ label, value, bench, name, empty = '–', toned = false, plain = false }: {
  label: string; value: number | null; bench?: number | null; name: string | null; empty?: string; toned?: boolean; plain?: boolean;
}) {
  return (
    <div>
      <div className="kpi-label">{label}</div>
      <div className={`kpi-value kpi-small ${toned && value !== null ? pctTone(value) : ''}`}>{value === null ? '–' : pct(value, { sign: !plain })}</div>
      <div className="kpi-sub">{value === null ? empty : name && bench != null ? `${name} ${pct(bench, { sign: !plain })}` : ''}</div>
    </div>
  );
}

function Allocation({ slices, view, total }: { slices: Slice[]; view: AllocView; total: number }) {
  const { eur } = useMoney();
  const label = slices.map((s) => `${s.label} ${Math.round(s.share)} %`).join(', ');
  let chart;
  if (view === 'ring') {
    const r = 74, circumference = 2 * Math.PI * r, gap = slices.length > 1 ? 2.5 : 0;
    // Jedes Segment beginnt dort, wo die vorigen zusammen enden
    const lengths = slices.map((s) => (s.share / 100) * circumference);
    const starts = lengths.map((_, i) => lengths.slice(0, i).reduce((sum, l) => sum + l, 0));
    chart = (
      <div className="alloc-ring">
        <svg viewBox="0 0 176 176" role="img" aria-label={label}>
          <g transform="rotate(-90 88 88)">
            {slices.map((s, i) => (
              <circle key={s.key} cx="88" cy="88" r={r} fill="none" stroke={s.color} strokeWidth="12"
                strokeDasharray={`${Math.max(0, lengths[i] - gap).toFixed(2)} ${circumference.toFixed(2)}`} strokeDashoffset={(-starts[i]).toFixed(2)} />
            ))}
          </g>
        </svg>
        <div className="center"><span className="muted small">Depot</span><span className="figure">{eur(total, { digits: 0 })}</span></div>
      </div>
    );
  } else {
    chart = (
      <div className="alloc-bar" role="img" aria-label={label}>
        {slices.map((s) => <span key={s.key} style={{ flex: s.share, background: s.color }} />)}
      </div>
    );
  }
  return (
    <div className="alloc">
      {chart}
      <table className="legend-table num">
        <tbody>
          {slices.map((s) => (
            <tr key={s.key}>
              <td><span className="dot" style={{ background: s.color }} />{s.label}</td>
              <td className="r">{eur(s.value, { digits: 0 })}</td>
              <td className="r muted pct-col">{Math.round(s.share)} %</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const COLUMNS: { key: SortKey; label: string; right?: boolean }[] = [
  { key: 'name', label: 'Titel' },
  { key: 'quantity', label: 'Stück', right: true },
  { key: 'price', label: 'Kurs', right: true },
  { key: 'day', label: 'Heute', right: true },
  { key: 'value', label: 'Wert', right: true },
  { key: 'gain', label: 'Gewinn / Verlust', right: true },
];

// Quartalszahlen der nächsten 30 Tage je Wert, für den Hinweis "Zahlen 28. Jan." in den Zeilen
function useEarnings() {
  const calendar = useCalendar();
  return calendar.data ? earningsByAsset(calendar.data.events, new Date()) : new Map<number, string>();
}

function Positions({ rows, onOpen }: { rows: PositionRow[]; onOpen: (row: PositionRow) => void }) {
  const { eur, qty } = useMoney();
  const earnings = useEarnings();
  const [sort, setSort] = useState<Sort>({ key: 'value', dir: -1 });
  if (rows.length === 0) {
    return <p className="empty-line">Noch keine Positionen. Mit „Asset hinzufügen“ legst du die erste an.</p>;
  }
  const sorted = sortRows(rows, sort);
  const value = rows.reduce((sum, row) => sum + row.value, 0);
  const gain = rows.reduce((sum, row) => sum + row.gain, 0);
  const hasDay = rows.some((row) => row.dayAbs !== null);
  const day = rows.reduce((sum, row) => sum + (row.dayAbs ?? 0), 0);
  // Zahlen zuerst absteigend, Namen zuerst A–Z; ein zweiter Klick dreht die Richtung
  const sortBy = (key: SortKey) => setSort((s) => (s.key === key ? { key, dir: s.dir === 1 ? -1 : 1 } : { key, dir: key === 'name' ? 1 : -1 }));

  return (
    <>
      <div className="table-wrap desktop-only">
        <table className="table">
          <thead>
            <tr>
              {COLUMNS.map((c) => (
                <th key={c.key} className={c.right ? 'r' : undefined}
                  aria-sort={sort.key === c.key ? (sort.dir < 0 ? 'descending' : 'ascending') : 'none'}>
                  <button onClick={() => sortBy(c.key)}>
                    {c.label}{sort.key === c.key && <span aria-hidden="true">{sort.dir < 0 ? ' ↓' : ' ↑'}</span>}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {/* Die ganze Zeile öffnet Kauf und Verkauf; per Tastatur der Name als Knopf */}
            {sorted.map((p) => (
              <tr key={p.asset_id} className="row-link" onClick={() => onOpen(p)}>
                <td>
                  <div className="ident">
                    <AssetLogo symbol={p.symbol} name={p.name} />
                    <div className="min0">
                      <button className="name trunc plain-btn" onClick={(e) => { e.stopPropagation(); onOpen(p); }}>{p.name}</button>
                      <span className="sub-line">{p.symbol}{earnings.has(p.asset_id) && ` · Zahlen ${dayShort(earnings.get(p.asset_id)!)}`}</span>
                    </div>
                  </div>
                </td>
                <td className="r">{qty(p.quantity)}</td>
                <td className="r">{eur(p.price)}<span className="sub-line">Ø {eur(costPrice(p))}</span></td>
                <td className="r">
                  {p.dayPct === null ? <span className="muted">–</span>
                    : <><span className={pctTone(p.dayPct)}>{pct(p.dayPct)}</span><span className="sub-line">{eur(p.dayAbs!, { sign: true })}</span></>}
                </td>
                <td className="r strong">{eur(p.value)}<span className="sub-line">Einstand {eur(p.cost)}</span></td>
                <td className="r"><span className={tone(p.gain)}>{eur(p.gain, { sign: true })}</span><span className="sub-line">{p.gainPct === null ? '–' : pct(p.gainPct)}</span></td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr><td>Gesamt</td><td /><td /><td className="r">{hasDay && <span className={tone(day)}>{eur(day, { sign: true })}</span>}</td><td className="r">{eur(value)}</td><td className="r"><span className={tone(gain)}>{eur(gain, { sign: true })}</span></td></tr>
          </tfoot>
        </table>
      </div>

      <div className="only-phone">
        <div className="sort-row">
          <label className="muted" htmlFor="position-sort">Sortieren nach</label>
          <select className="select" id="position-sort" value={sort.key}
            onChange={(e) => { const key = e.target.value as SortKey; setSort({ key, dir: key === 'name' ? 1 : -1 }); }}>
            <option value="value">Wert</option>
            <option value="gain">Gewinn / Verlust</option>
            <option value="day">Heute</option>
            <option value="name">Name</option>
          </select>
        </div>
        <div className="rows">
          {sorted.map((p) => (
            <button className="row row-btn" key={p.asset_id} onClick={() => onOpen(p)}>
              <AssetLogo symbol={p.symbol} name={p.name} />
              <span className="grow">
                <span className="trunc">{p.name}</span>
                <span className="sub-line">{qty(p.quantity)} Stück · <span className={tone(p.gain)}>{p.gainPct === null ? '–' : pct(p.gainPct)}</span> seit Kauf{earnings.has(p.asset_id) && ` · Zahlen ${dayShort(earnings.get(p.asset_id)!)}`}</span>
              </span>
              <span className="end">
                <span className="strong block">{eur(p.value)}</span>
                <span className="sub-line">{p.dayPct === null ? '–' : <><span className={pctTone(p.dayPct)}>{pct(p.dayPct)}</span> heute</>}</span>
              </span>
            </button>
          ))}
        </div>
      </div>
    </>
  );
}

function Trades({ trades }: { trades: Trade[] }) {
  const { eur, qty } = useMoney();
  if (trades.length === 0) return <p className="empty-line">Noch keine Käufe oder Verkäufe.</p>;
  const kind = (t: Trade) => (t.type === 'buy' ? 'Kauf' : 'Verkauf');
  return (
    <>
      <div className="table-wrap desktop-only">
        <table className="table">
          <thead>
            <tr><th>Datum</th><th>Titel</th><th>Art</th><th className="r">Stück</th><th className="r">Preis</th><th className="r">Betrag</th></tr>
          </thead>
          <tbody>
            {trades.map((t) => (
              <tr key={t.id}>
                <td className="muted">{dayNumeric(t.date)}</td>
                <td>{t.asset_name}</td>
                <td><span className="pill">{kind(t)}</span></td>
                <td className="r">{qty(t.quantity)}</td>
                <td className="r">{eur(t.price)}</td>
                <td className="r strong">{eur(t.total)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="rows only-phone">
        {trades.map((t) => (
          <div className="row" key={t.id}>
            <div className="grow"><span className="trunc">{t.asset_name}</span><span className="sub-line">{kind(t)} · {dayShort(t.date)} · {qty(t.quantity)} Stück</span></div>
            <div className="end strong">{eur(t.type === 'buy' ? t.total : -t.total, { sign: t.type === 'sell' })}</div>
          </div>
        ))}
      </div>
    </>
  );
}

function Dividends({ dividends, total, year }: { dividends: Dividend[]; total: number; year: number }) {
  const { eur, qty } = useMoney();
  return (
    <>
      <div className="panel-head">
        <h2>Dividenden</h2>
        <span className="meta num">{eur(total)} im Jahr {year}</span>
      </div>
      {dividends.length === 0
        ? <p className="empty-line">Noch keine Dividenden. Sie werden automatisch verbucht, sobald eine Position ausschüttet.</p>
        : (
          <>
            <div className="table-wrap desktop-only">
              <table className="table">
                <thead>
                  <tr><th>Ex-Tag</th><th>Titel</th><th className="r">Je Anteil</th><th className="r">Stück</th><th className="r">Betrag</th></tr>
                </thead>
                <tbody>
                  {dividends.map((d) => (
                    <tr key={d.id}>
                      <td className="muted">{dayNumeric(d.ex_dividend_date)}</td>
                      <td>{d.asset_name}</td>
                      <td className="r">{eur(d.amount_per_share, { digits: perShareDigits(d.amount_per_share) })}</td>
                      <td className="r">{qty(d.shares_held)}</td>
                      <td className="r pos strong">{eur(d.total_amount, { sign: true })}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="rows only-phone">
              {dividends.map((d) => (
                <div className="row" key={d.id}>
                  <div className="grow"><span className="trunc">{d.asset_name}</span><span className="sub-line">{dayShort(d.ex_dividend_date)} · {qty(d.shares_held)} Stück</span></div>
                  <div className="end pos">{eur(d.total_amount, { sign: true })}</div>
                </div>
              ))}
            </div>
          </>
        )}
    </>
  );
}

const BUCKET_NAMES: Record<Sale['bucket'], string> = { stock: 'Aktie', other: 'ETF/Fonds', crypto: 'Krypto' };

// Realisierte Gewinne eines Jahres: Sparerpauschbetrag als Balken, Töpfe, Krypto-Block und die Verkäufe
function Gains({ initialYear }: { initialYear: number }) {
  const [year, setYear] = useState(initialYear);
  const gains = useRealizedGains(year);
  return (
    <>
      <div className="panel-head">
        <h2>Realisierte Gewinne</h2>
        {gains.data && gains.data.years.length > 1 && (
          <select className="select select-sm" aria-label="Jahr" value={year} onChange={(e) => setYear(Number(e.target.value))}>
            {gains.data.years.map((y) => <option key={y} value={y}>{y}</option>)}
          </select>
        )}
      </div>
      <Loaded queries={[gains]}>
        {() => <GainsBody data={gains.data!} />}
      </Loaded>
    </>
  );
}

function GainsBody({ data }: { data: RealizedGains }) {
  const { eur, qty } = useMoney();
  const s = data.securities;
  const c = data.crypto;
  const usedShare = s.allowance > 0 ? Math.min(1, s.allowance_used / s.allowance) : 0;
  const hasCrypto = data.sales.some((sale) => sale.bucket === 'crypto');
  const taxJoint = useTaxJoint();
  const setJoint = (joint: boolean) => { if (joint !== s.joint && !taxJoint.isPending) taxJoint.mutate(joint); };
  return (
    <>
      <div className="segmented allowance-kind" role="group" aria-label="Veranlagung">
        <button aria-pressed={!s.joint} disabled={taxJoint.isPending} onClick={() => setJoint(false)}>Alleinstehend</button>
        <button aria-pressed={s.joint} disabled={taxJoint.isPending} onClick={() => setJoint(true)}>Verheiratet</button>
      </div>
      <div className="allowance">
        <div className="allowance-head">
          <span>Sparerpauschbetrag {data.year}</span>
          <span className="num"><span className="strong">{eur(s.allowance_used)}</span> von {eur(s.allowance)} genutzt</span>
        </div>
        <div className="allowance-track" role="meter" aria-label="Genutzter Sparerpauschbetrag"
          aria-valuemin={0} aria-valuemax={s.allowance} aria-valuenow={s.allowance_used}>
          <span style={{ width: `${usedShare * 100}%` }} />
        </div>
        <p className="hint">
          {s.above_allowance > 0
            ? <>Darüber hinaus <span className="strong">{eur(s.above_allowance)}</span> steuerpflichtig.</>
            : <>Noch {eur(s.allowance_left)} frei.</>}
        </p>
      </div>

      <div className="strip well">
        <div>
          <div className="kpi-label">Aktien</div>
          <div className={`kpi-value kpi-small ${tone(s.stock_gains)}`}>{eur(s.stock_gains, { sign: true })}</div>
          {s.stock_loss_carried > 0 && <div className="kpi-sub">nur mit Aktiengewinnen verrechenbar</div>}
        </div>
        <div>
          <div className="kpi-label">ETFs, Fonds, Sonstiges</div>
          <div className={`kpi-value kpi-small ${tone(s.other_gains)}`}>{eur(s.other_gains, { sign: true })}</div>
        </div>
        <div>
          <div className="kpi-label">Dividenden</div>
          <div className="kpi-value kpi-small">{eur(s.dividends)}</div>
        </div>
      </div>

      {hasCrypto && (
        <div className="crypto-block">
          <h3 className="group-head">Krypto</h3>
          <div className="rows">
            <div className="row">
              <div className="grow"><span>Gehalten bis 1 Jahr</span>
                <span className="sub-line">{c.over_limit ? `Ab ${eur(c.exemption_limit)} Gewinn ist alles steuerpflichtig` : `Unter ${eur(c.exemption_limit)} Gewinn steuerfrei (Freigrenze)`}</span>
              </div>
              <div className={`end ${tone(c.taxable_gains)}`}>{eur(c.taxable_gains, { sign: true })}</div>
            </div>
            <div className="row">
              <div className="grow"><span>Gehalten über 1 Jahr</span><span className="sub-line">steuerfrei</span></div>
              <div className={`end ${tone(c.tax_free_gains)}`}>{eur(c.tax_free_gains, { sign: true })}</div>
            </div>
          </div>
        </div>
      )}

      <h3 className="group-head sales-head">Verkäufe</h3>
      {data.sales.length === 0 ? <p className="empty-line">Keine Verkäufe im Jahr {data.year}.</p> : (
        <div className="rows">
          {data.sales.map((sale, i) => (
            <div className="row" key={i}>
              <div className="grow">
                <span className="trunc">{sale.name}</span>
                <span className="sub-line">
                  {dayShort(sale.date)} · {qty(sale.quantity)} Stück · {BUCKET_NAMES[sale.bucket]}
                  {sale.tax_free && ' · steuerfrei'}
                  {sale.unknown_cost && ' · Einstand unbekannt'}
                </span>
              </div>
              <div className="end">
                <span className={`block strong ${tone(sale.gain)}`}>{eur(sale.gain, { sign: true })}</span>
                <span className="sub-line">Erlös {eur(sale.proceeds)}</span>
              </div>
            </div>
          ))}
        </div>
      )}
      <p className="hint gains-note">
        Schätzung nach FIFO, ohne Teilfreistellung, Vorabpauschale und Verlustvorträge aus Vorjahren. Keine Steuerberatung.
      </p>
    </>
  );
}

function Watchlist({ query, onAdd, onOpen }: { query: ReturnType<typeof useWatchlist>; onAdd: () => void; onOpen: (item: WatchItem) => void }) {
  const { eur } = useMoney();
  const earnings = useEarnings();
  return (
    <>
      <div className="panel-head">
        <h2>Watchlist</h2>
        <button className="btn btn-sm" onClick={onAdd}><Icon name="plus" size={16} />Beobachten</button>
      </div>
      <Loaded queries={[query]}>
        {() => query.data!.length === 0
          ? <p className="empty-line">Noch nichts auf der Watchlist. Mit „Beobachten“ fügst du ein Asset hinzu.</p>
          : (
            <div className="rows">
              {query.data!.map((w) => {
                const change = w.current_price && w.price_added ? (w.current_price / w.price_added - 1) * 100 : null;
                return (
                  <button className="row row-btn" key={w.asset_id} onClick={() => onOpen(w)}>
                    <AssetLogo symbol={w.symbol} name={w.name} />
                    <span className="grow"><span className="trunc">{w.name}</span><span className="sub-line">{w.symbol} · beobachtet seit {w.added_at}{w.target_price !== null && (w.target_hit ? ' · Ziel erreicht' : ` · Ziel ${eur(w.target_price)}`)}{earnings.has(w.asset_id) && ` · Zahlen ${dayShort(earnings.get(w.asset_id)!)}`}</span></span>
                    <span className="end">
                      <span className="strong block">{w.current_price ? eur(w.current_price) : '–'}</span>
                      {change !== null && <span className={`sub-line ${tone(change)}`}>{pct(change)} seit {eur(w.price_added!)}</span>}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
      </Loaded>
    </>
  );
}

type PlansProps = { query: ReturnType<typeof useSavingsPlans>; today: Date; onAdd: () => void; onDelete: (plan: SavingsPlan) => void };

function Plans({ query, today, onAdd, onDelete }: PlansProps) {
  const { eur, qty } = useMoney();
  const execute = useExecutePlan();
  const notify = useToast();
  const run = (plan: SavingsPlan) => execute.mutate(plan.id, {
    onSuccess: (result) => notify(`Sparplan ausgeführt: ${qty(result.quantity)} Stück zu ${eur(result.price)}`),
    onError: (error) => notify(error.message, { error: true }),
  });
  const found = usePlanSuggestions().data ?? [];
  const create = useCreatePlan();
  const dismiss = useDismissPlan();
  const failed = (error: Error) => notify(error.message, { error: true });
  const adopt = (s: PlanSuggestion) => create.mutate(
    { asset_id: s.asset_id, amount: s.amount, day_of_month: s.day_of_month, via_import: true },
    { onSuccess: () => notify(`Sparplan ${s.asset_name} übernommen`), onError: failed },
  );
  const monthly = query.data?.reduce((sum, p) => sum + p.amount, 0) ?? 0;

  return (
    <>
      <div className="panel-head">
        <h2>Sparpläne</h2>
        {monthly > 0 && <span className="meta num">{eur(monthly)} pro Monat</span>}
        <button className="btn btn-sm" onClick={onAdd}><Icon name="plus" size={16} />Sparplan anlegen</button>
      </div>
      {found.length > 0 && (
        <div className="rows">
          {found.map((s) => (
            <div className="row" key={s.key}>
              <AssetLogo symbol={s.asset_symbol} name={s.asset_name} />
              <div className="grow">
                <span className="trunc">{s.asset_name}</span>
                <span className="sub-line">Erkannt: {eur(s.amount)} am {s.day_of_month}. jedes Monats · {s.count} Käufe</span>
              </div>
              <button className="btn btn-primary btn-sm" onClick={() => adopt(s)} disabled={create.isPending}
                aria-label={`Sparplan ${s.asset_name} übernehmen`}>Übernehmen</button>
              <button className="icon-btn" onClick={() => dismiss.mutate(s, { onError: failed })} disabled={dismiss.isPending}
                aria-label={`Sparplan ${s.asset_name} ausblenden`} title="Ausblenden"><Icon name="close" size={16} /></button>
            </div>
          ))}
        </div>
      )}
      <Loaded queries={[query]}>
        {() => {
          if (query.data!.length === 0) return found.length > 0 ? null : <p className="empty-line">Noch keine Sparpläne. Ein Sparplan kauft jeden Monat für einen festen Betrag.</p>;
          const { due, upcoming } = planDates(query.data!, today);
          return (
            <div className="rows">
              {[...due, ...upcoming].map(({ plan, date }) => (
                <div className="row" key={plan.id}>
                  <AssetLogo symbol={plan.asset_symbol} name={plan.asset_name} />
                  <div className="grow">
                    <span className="trunc">{plan.asset_name}</span>
                    <span className="sub-line">
                      {eur(plan.amount)} am {Math.min(plan.day_of_month, 28)}. jedes Monats{plan.last_executed && ` · zuletzt ${dayShort(plan.last_executed)}`}{plan.via_import && ' · Käufe über den Import'}
                    </span>
                  </div>
                  {plan.is_due
                    ? (
                      <>
                        <span className="pill pill-signal hide-phone">fällig seit {dayShort(date)}</span>
                        <button className="btn btn-primary btn-sm" onClick={() => run(plan)} disabled={execute.isPending}
                          aria-label={`Sparplan ${plan.asset_name} ausführen`}>
                          {execute.isPending && execute.variables === plan.id ? 'Läuft …' : 'Ausführen'}
                        </button>
                      </>
                    )
                    : <span className="pill">nächster {dayShort(date)}</span>}
                  <button className="icon-btn" onClick={() => onDelete(plan)} aria-label={`Sparplan ${plan.asset_name} löschen`}><Icon name="trash" size={16} /></button>
                </div>
              ))}
            </div>
          );
        }}
      </Loaded>
    </>
  );
}
