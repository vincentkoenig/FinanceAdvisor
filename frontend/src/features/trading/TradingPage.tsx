// Trading-Bereich zum Üben. Frage der Seite: Wie sieht der Markt aus, und wie würde ich handeln, ohne
// echtes Geld einzusetzen? Reiter: Chart (Arbeitsplatz mit Indikatoren und Zeichnungen) und weitere
// Übungswerkzeuge. Das gewählte Symbol steht in der Adresse (?symbol=), damit Links und Push-Meldungen
// direkt dorthin führen. Nichts hier berührt das echte Depot.
import { Suspense, lazy, useState } from 'react';
import { useSearchParams } from 'react-router';
import { Skeleton } from '../../components/Loaded';
import { ChartWorkspace } from './ChartWorkspace';
import { rememberSymbol, recentSymbols } from './symbols';
import './trading.css';

// Die übrigen Reiter laden erst beim Öffnen
const PaperTab = lazy(() => import('./PaperTab').then((m) => ({ default: m.PaperTab })));
const ScreenerTab = lazy(() => import('./ScreenerTab').then((m) => ({ default: m.ScreenerTab })));
const BacktestTab = lazy(() => import('./BacktestTab').then((m) => ({ default: m.BacktestTab })));
const ReplayTab = lazy(() => import('./ReplayTab').then((m) => ({ default: m.ReplayTab })));

type Tab = 'chart' | 'paper' | 'screener' | 'backtest' | 'replay';
const TABS: { id: Tab; label: string }[] = [
  { id: 'chart', label: 'Chart' }, { id: 'paper', label: 'Probehandel' }, { id: 'screener', label: 'Screener' },
  { id: 'backtest', label: 'Strategien' }, { id: 'replay', label: 'Replay' },
];

export const DEFAULT_SYMBOL = '^GDAXI';

export function TradingPage() {
  const [params, setParams] = useSearchParams();
  const symbol = params.get('symbol') || recentSymbols()[0]?.symbol || DEFAULT_SYMBOL;
  const tab = (TABS.find((t) => t.id === params.get('tab'))?.id ?? 'chart') as Tab;
  const [, force] = useState(0);

  const select = (next: string, name?: string) => {
    rememberSymbol(next, name);
    force((n) => n + 1);
    setParams((p) => { p.set('symbol', next); return p; });
  };
  const setTab = (next: Tab) => setParams((p) => { p.set('tab', next); return p; });

  return (
    <>
      <div className="title-row">
        <div className="text">
          <h1>Trading</h1>
          <p className="sub">Zum Üben: Charts, Spielgeld und Strategien. Hier fließt kein echtes Geld.</p>
        </div>
      </div>
      <div className="tabs" role="tablist" aria-label="Werkzeuge">
        {TABS.map((t) => (
          <button key={t.id} role="tab" id={`trading-tab-${t.id}`} aria-controls="trading-panel" aria-selected={tab === t.id} onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id="trading-panel" aria-labelledby={`trading-tab-${tab}`} className="tab-panel trading-panel">
        <Suspense fallback={<Skeleton shape="figure" />}>
          {tab === 'chart' && <ChartWorkspace symbol={symbol} onSymbol={select} />}
          {tab === 'paper' && <PaperTab symbol={symbol} onSymbol={select} />}
          {tab === 'backtest' && <BacktestTab symbol={symbol} onSymbol={select} />}
          {tab === 'replay' && <ReplayTab symbol={symbol} onSymbol={select} />}
          {tab === 'screener' && <ScreenerTab onOpen={(next, name) => { rememberSymbol(next, name); setParams((p) => { p.set('symbol', next); p.set('tab', 'chart'); return p; }); }} />}
        </Suspense>
      </div>
    </>
  );
}
