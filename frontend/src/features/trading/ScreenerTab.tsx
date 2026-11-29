// Screener: Werte aus DAX, MDAX, S&P 500, Nasdaq 100 und den größten Kryptowährungen nach fertigen Ideen
// filtern. Die Kennzahlen rechnet der Server jede Nacht; ein Klick auf einen Wert öffnet seinen Chart,
// das Plus setzt ihn auf die Watchlist im Portfolio.
import { useState } from 'react';
import { ensureAsset, useWatch } from '../../api/portfolio';
import { type ScreenerRow, type Universe, useScreener } from '../../api/trading';
import { Icon } from '../../components/Icon';
import { Loaded } from '../../components/Loaded';
import { useToast } from '../../components/Toast';
import { dayShort, pct, pctTone } from '../../lib/format';
import { fmt } from './ChartWorkspace';
import { IDEAS, applyIdea, by } from './screener';
import '../../components/table.css';

const UNIVERSES: [Universe, string][] = [['dax', 'DAX'], ['mdax', 'MDAX'], ['sp500', 'S&P 500'], ['ndx', 'Nasdaq 100'], ['crypto', 'Krypto']];
const MAX_ROWS = 100;

type SortKey = 'change_1d' | 'change_1m' | 'from_high_pct' | 'rsi14' | 'rel_volume';
const COLUMNS: [SortKey, string][] = [['change_1d', 'Heute'], ['change_1m', '1 Monat'], ['from_high_pct', 'zum Hoch'], ['rsi14', 'RSI'], ['rel_volume', 'Volumen']];

export function ScreenerTab({ onOpen }: { onOpen: (symbol: string, name: string) => void }) {
  const [universe, setUniverse] = useState<Universe>('dax');
  const [ideaId, setIdeaId] = useState('gainers');
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 } | null>(null);
  const screener = useScreener(universe);
  const idea = IDEAS.find((i) => i.id === ideaId)!;
  const today = new Date();
  const found = screener.data ? applyIdea(screener.data.rows, idea, today) : [];
  const rows = (sort ? [...found].sort(by(sort.key, sort.dir)) : found).slice(0, MAX_ROWS);
  const toggleSort = (key: SortKey) => setSort((s) => (s?.key === key ? { key, dir: s.dir === -1 ? 1 : -1 } : { key, dir: -1 }));

  return (
    <div className="workspace">
      <section className="panel" aria-labelledby="h-screener">
        <div className="panel-head chart-head">
          <h2 id="h-screener">Screener</h2>
          <div className="segmented" role="group" aria-label="Markt">
            {UNIVERSES.map(([key, label]) => (
              <button key={key} type="button" aria-pressed={universe === key} onClick={() => setUniverse(key)}>{label}</button>
            ))}
          </div>
        </div>
        <div className="quick" role="group" aria-label="Ideen">
          {IDEAS.map((i) => (
            <button key={i.id} type="button" className="chip" aria-pressed={i.id === ideaId} onClick={() => { setIdeaId(i.id); setSort(null); }}>{i.label}</button>
          ))}
        </div>
        <p className="hint screener-hint">{idea.hint}</p>
        <Loaded queries={[screener]}>
          {() => screener.data!.rows.length === 0
            ? <p className="empty-line">Der Screener sammelt gerade die Kurse ({screener.data!.refreshing ? 'läuft im Hintergrund, dauert ein paar Minuten' : 'nächster Lauf heute Nacht'}). Die Seite aktualisiert sich von selbst.</p>
            : (
              <>
                <p className="meta">{found.length} von {screener.data!.rows.length} Werten{found.length > MAX_ROWS && `, die ersten ${MAX_ROWS} gezeigt`} · Kurse vom {screener.data!.as_of ? dayShort(screener.data!.as_of) : '–'}</p>
                {rows.length === 0 ? <p className="empty-line">Heute passt kein Wert zu dieser Idee.</p> : <ScreenerTable rows={rows} sort={sort} onSort={toggleSort} onOpen={onOpen} />}
              </>
            )}
        </Loaded>
      </section>
    </div>
  );
}

function ScreenerTable({ rows, sort, onSort, onOpen }: {
  rows: ScreenerRow[]; sort: { key: SortKey; dir: 1 | -1 } | null; onSort: (key: SortKey) => void; onOpen: (symbol: string, name: string) => void;
}) {
  const watch = useWatch();
  const notify = useToast();
  const addToWatchlist = async (r: ScreenerRow) => {
    // Krypto steht in FinTrack als Euro-Paar auf der Watchlist
    const symbol = r.symbol.endsWith('-USD') ? r.symbol.replace(/-USD$/, '-EUR') : r.symbol;
    try {
      const id = await ensureAsset({ asset_id: null, symbol, name: r.name, exchange: null, asset_type: '', eur: false });
      await watch.mutateAsync(id);
      notify(`${r.name} steht jetzt auf der Watchlist`);
    } catch (error) {
      notify((error as Error).message, { error: true });
    }
  };
  return (
    <div className="table-wrap">
      <table className="table screener-table">
        <thead>
          <tr>
            <th scope="col">Wert</th>
            <th scope="col" className="r">Kurs</th>
            {COLUMNS.map(([key, label]) => (
              <th key={key} scope="col" className="r" aria-sort={sort?.key === key ? (sort.dir === 1 ? 'ascending' : 'descending') : 'none'}>
                <button className="plain-btn" onClick={() => onSort(key)}>{label}{sort?.key === key ? (sort.dir === 1 ? ' ↑' : ' ↓') : ''}</button>
              </th>
            ))}
            <th scope="col">Trend</th>
            <th scope="col"><span className="sr-only">Watchlist</span></th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.symbol}>
              <td>
                <button className="plain-btn name-cell" onClick={() => onOpen(r.symbol, r.name)}>
                  <span className="trunc strong">{r.name}</span>
                  <span className="sub-line">{r.symbol}{r.earnings_date && ` · Zahlen ${dayShort(r.earnings_date)}`}</span>
                </button>
              </td>
              <td className="r num">{fmt(r.price)}<span className="sub-line">{r.currency}</span></td>
              <td className={`r ${r.change_1d === null ? '' : pctTone(r.change_1d)}`}>{r.change_1d === null ? '–' : pct(r.change_1d)}</td>
              <td className={`r ${r.change_1m === null ? '' : pctTone(r.change_1m)}`}>{r.change_1m === null ? '–' : pct(r.change_1m)}</td>
              <td className="r">{r.from_high_pct === null ? '–' : pct(r.from_high_pct)}</td>
              <td className="r">{r.rsi14 === null ? '–' : Math.round(r.rsi14)}</td>
              <td className="r">{r.rel_volume === null ? '–' : `${r.rel_volume.toLocaleString('de-DE', { maximumFractionDigits: 1 })}×`}</td>
              <td>
                {r.sma200 === null ? <span className="muted">–</span>
                  : r.price > r.sma200 ? <span className="pill trend-up">über 200 T</span> : <span className="pill trend-down">unter 200 T</span>}
                {r.cross && <span className="pill">{r.cross === 'golden' ? 'Golden Cross' : 'Death Cross'}</span>}
              </td>
              <td>
                <button className="icon-btn" aria-label={`${r.name} auf die Watchlist`} onClick={() => addToWatchlist(r)} disabled={watch.isPending}>
                  <Icon name="plus" size={16} />
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
