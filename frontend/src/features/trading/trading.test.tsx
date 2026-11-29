import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { DrawingPoint } from '../../api/trading';
import { renderApp } from '../../test/renderApp';
import { data, sent, session, tradingRequests } from '../../test/server';
import { atr, bollinger, ema, fibPrices, macd, rsi, sma, stochastic, williamsR, type Bar } from './indicators';

// jsdom kann kein Canvas zeichnen: der Chart zeigt seine Eingaben und bietet Klicks als Knöpfe an
vi.mock('./TradingChart', () => ({
  TradingChart: ({ candles, indicators, drawings, extraLines, onPick, label }: {
    candles: unknown[]; indicators: string[]; drawings: { kind: string }[]; extraLines?: { title: string }[]; label: string; onPick?: (p: DrawingPoint) => void;
  }) => (
    <div role="img" aria-label={label}>
      <span data-testid="count">{candles.length}</span>
      <span data-testid="indicators">{indicators.join(',')}</span>
      <span data-testid="drawings">{drawings.map((d) => d.kind).join(',')}</span>
      <span data-testid="extra">{(extraLines ?? []).map((l) => l.title).join(',')}</span>
      <button type="button" onClick={() => onPick?.({ time: '2026-10-05', price: 105 })}>Klick bei 105</button>
      <button type="button" onClick={() => onPick?.({ time: '2026-10-20', price: 120 })}>Klick bei 120</button>
    </div>
  ),
}));

beforeEach(() => {
  session.loggedIn = true;
  tradingRequests.length = 0;
});

const bars = (closes: number[]): Bar[] => closes.map((c, i) => ({ time: i, open: c, high: c + 1, low: c - 1, close: c, volume: 10 }));

describe('Indikatoren', () => {
  it('rechnet Durchschnitte und Bänder', () => {
    expect(sma([1, 2, 3, 4], 2)).toEqual([null, 1.5, 2.5, 3.5]);
    expect(ema([1, 2, 3, 4], 2)).toEqual([null, 1.5, 2.5, 3.5]);
    const bb = bollinger([2, 2, 2, 2], 2);
    expect([bb.upper[3], bb.lower[3]]).toEqual([2, 2]);
  });

  it('RSI, MACD, Stochastik, ATR und Williams %R liegen in ihren Grenzen', () => {
    const closes = Array.from({ length: 60 }, (_, i) => 100 + Math.sin(i / 3) * 5 + i * 0.1);
    const r = rsi(closes).filter((v) => v !== null) as number[];
    expect(r.length).toBe(46);
    expect(Math.min(...r)).toBeGreaterThanOrEqual(0);
    expect(Math.max(...r)).toBeLessThanOrEqual(100);
    expect(rsi([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16])[15]).toBe(100);
    const m = macd(closes);
    expect(m.signal.findIndex((v) => v !== null)).toBe(33);
    expect(m.histogram[59]).toBeCloseTo(m.line[59]! - m.signal[59]!);
    const s = stochastic(bars(closes));
    expect(s.k.every((v) => v === null || (v >= 0 && v <= 100))).toBe(true);
    expect(atr(bars([10, 10, 10]), 2)).toEqual([null, 2, 2]);
    expect(williamsR(bars(closes))[59]).toBeLessThanOrEqual(0);
  });

  it('Fibonacci-Stufen zwischen zwei Kursen', () => {
    expect(fibPrices(100, 200).map((f) => Math.round(f.price * 10) / 10)).toEqual([200, 176.4, 161.8, 150, 138.2, 121.4, 100]);
  });
});

describe('Trading', () => {
  it('ist über die Navigation erreichbar und startet mit dem DAX', async () => {
    const { router } = renderApp('/');
    const user = userEvent.setup();
    await user.click((await screen.findAllByRole('link', { name: /Trading/ }))[0]);
    await waitFor(() => expect(router.state.location.pathname).toBe('/trading'));
    expect(await screen.findByRole('heading', { level: 2, name: /DAX/ })).toBeInTheDocument();
    expect(await screen.findByTestId('count')).toHaveTextContent('30');
    expect(tradingRequests).toEqual(['^GDAXI 1d']);
    expect(screen.getByText('Zum Üben: Charts, Spielgeld und Strategien. Hier fließt kein echtes Geld.')).toBeInTheDocument();
  });

  it('sucht ein Symbol, wechselt die Zeiteinheit und merkt sich Indikatoren', async () => {
    const user = userEvent.setup();
    renderApp('/trading');
    await screen.findByTestId('count');

    await user.type(screen.getByRole('searchbox'), 'app');
    await user.click(await screen.findByRole('button', { name: /Apple Inc\./ }));
    expect(await screen.findByRole('heading', { level: 2, name: /Apple Inc\./ })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: '4 Std' }));
    await waitFor(() => expect(tradingRequests).toContain('AAPL 4h'));

    expect(screen.getByTestId('indicators')).toHaveTextContent('sma50,sma200,volume,rsi');
    await user.click(screen.getByText(/Indikatoren \(4\)/));
    await user.click(screen.getByRole('checkbox', { name: 'MACD (12, 26, 9)' }));
    expect(screen.getByTestId('indicators')).toHaveTextContent('sma50,sma200,volume,rsi,macd');
    expect(JSON.parse(localStorage.getItem('fintrack-trading-indicators')!)).toContain('macd');
    // Zuletzt geöffnet: Apple steht in der Schnellauswahl vorne
    expect(within(screen.getByRole('group', { name: 'Schnellauswahl' })).getAllByRole('button')[0]).toHaveTextContent('Apple Inc.');
  });

  it('zeichnet Linie und Fibonacci, stellt einen Alarm scharf und löscht', async () => {
    const user = userEvent.setup();
    renderApp('/trading?symbol=SAP.DE');
    await screen.findByTestId('count');

    await user.click(screen.getByRole('button', { name: 'Linie' }));
    await user.click(screen.getByRole('button', { name: 'Klick bei 105' }));
    await waitFor(() => expect(screen.getByTestId('drawings')).toHaveTextContent('hline'));

    await user.click(screen.getByRole('button', { name: 'Fibonacci' }));
    await user.click(screen.getByRole('button', { name: 'Klick bei 105' }));
    expect(screen.getByText(/zweiten Punkt/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Klick bei 120' }));
    await waitFor(() => expect(screen.getByTestId('drawings')).toHaveTextContent('hline,fib'));
    expect(data.drawings[1].points).toEqual([{ price: 105 }, { price: 120 }]);

    const list = screen.getByRole('region', { name: 'Zeichnungen' });
    await user.click(within(list).getByRole('button', { name: /Alarm an/ }));
    expect(await screen.findByText(/Alarm scharf: Meldung, wenn der Kurs über 105,00 geht/)).toBeInTheDocument();

    await user.click(within(list).getByRole('button', { name: 'Fibonacci löschen' }));
    await waitFor(() => expect(screen.getByTestId('drawings')).toHaveTextContent(/^hline$/));
  });

  it('erklärt fehlende Kurse', async () => {
    renderApp('/trading?symbol=LEER');
    expect(await screen.findByText(/Für LEER gibt es in dieser Zeiteinheit keine Kurse/)).toBeInTheDocument();
  });
});

describe('Kurse aus Klicks', () => {
  it('rundet sinnvoll', async () => {
    const { roundPrice } = await vi.importActual<typeof import('./TradingChart')>('./TradingChart');
    expect(roundPrice(212.83634)).toBe(212.84);
    expect(roundPrice(0.000123456)).toBe(0.0001235);
  });
});

describe('Probehandel', () => {
  it('kauft mit Spielgeld, zeigt die Position im Chart und das Journal', async () => {
    const user = userEvent.setup();
    renderApp('/trading?tab=paper&symbol=SAP.DE');
    const account = await screen.findByRole('region', { name: 'Spielgeld-Konto' });
    expect(account).toHaveTextContent('Kontowert10.000,00 €');
    expect(await screen.findByText(/Kurs 130,00 EUR/)).toBeInTheDocument();

    await user.type(screen.getByLabelText('Stück'), '10');
    expect(screen.getByText(/ca\. 1\.300,00 € \+ 1,00 € Gebühr/)).toBeInTheDocument();
    await user.type(screen.getByLabelText('Stop-Loss'), '120');
    await user.type(screen.getByLabelText('Warum kaufe ich? (Journal)'), 'Ausbruch');
    await user.click(screen.getByRole('button', { name: 'Kaufen' }));

    expect(sent.paperOrder).toEqual({ symbol: 'SAP.DE', name: 'SAP.DE', side: 'buy', order_type: 'market', quantity: 10,
      trigger_price: null, stop_loss: 120, take_profit: null, note: 'Ausbruch' });
    expect(await screen.findByText(/Kauf ausgeführt: 10 × SAP\.DE zu 130,00/)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByTestId('extra')).toHaveTextContent('Einstand 10 St.,Stop-Loss'));
    expect(screen.getByRole('region', { name: 'Positionen' })).toHaveTextContent('Einstand 130,00');

    const journal = screen.getByRole('region', { name: 'Journal und Auswertung' });
    expect(journal).toHaveTextContent('„Rücksetzer an der 200-Tage-Linie“');
    expect(journal).toHaveTextContent('Kursziel');
  });

  it('legt einen Limit-Auftrag an, streicht ihn und startet das Konto neu', async () => {
    const user = userEvent.setup();
    renderApp('/trading?tab=paper&symbol=SAP.DE');
    await screen.findByText(/Kurs 130,00 EUR/);
    await user.click(screen.getByRole('button', { name: 'Limit' }));
    await user.type(screen.getByLabelText('Stück'), '5');
    await user.click(screen.getByRole('button', { name: 'Kaufen' }));
    expect(await screen.findByText('Bitte einen Kurs eingeben.')).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Limit \(höchstens\)/), '125');
    await user.click(screen.getByRole('button', { name: 'Kaufen' }));

    const waiting = await screen.findByRole('region', { name: 'Wartende Aufträge' });
    expect(waiting).toHaveTextContent('Limit-Kauf SAP.DE5 St. bei 125,00');
    await user.click(within(waiting).getByRole('button', { name: 'Streichen' }));
    await waitFor(() => expect(screen.queryByRole('region', { name: 'Wartende Aufträge' })).not.toBeInTheDocument());

    await user.click(screen.getByRole('button', { name: 'Neu starten' }));
    const dialog = await screen.findByRole('dialog');
    await user.clear(within(dialog).getByLabelText('Spielgeld in €'));
    await user.type(within(dialog).getByLabelText('Spielgeld in €'), '25000');
    await user.click(within(dialog).getByRole('button', { name: 'Neu starten' }));
    await waitFor(() => expect(sent.paperReset).toEqual({ start_balance: 25000, fee: 1 }));
  });
});

describe('Screener', () => {
  it('Ideen filtern und sortieren nachvollziehbar', async () => {
    const { IDEAS, applyIdea } = await import('./screener');
    const today = new Date(2026, 9, 30);
    const names = (id: string) => applyIdea(data.screener, IDEAS.find((i) => i.id === id)!, today).map((r) => r.name);
    expect(names('gainers')).toEqual(['Rheinmetall', 'SAP']);
    expect(names('losers')).toEqual(['Bayer']);
    expect(names('high')).toEqual(['Rheinmetall']);
    expect(names('low')).toEqual(['Bayer']);
    expect(names('oversold')).toEqual(['Bayer']);
    expect(names('pullback')).toEqual(['SAP']);
    expect(names('trend')).toEqual(['Rheinmetall', 'SAP']);
    expect(names('death')).toEqual(['Bayer']);
    expect(names('volume')).toEqual(['Rheinmetall']);
    expect(names('earnings')).toEqual(['SAP']);
  });

  it('zeigt Treffer, sortiert per Spalte und öffnet den Chart', async () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date(2026, 9, 30, 10));
    const user = userEvent.setup();
    const { router } = renderApp('/trading?tab=screener');
    const panel = await screen.findByRole('region', { name: 'Screener' });
    expect(await within(panel).findByText('2 von 3 Werten · Kurse vom 29. Okt.')).toBeInTheDocument();
    const names = () => within(panel).getAllByRole('row').slice(1).map((r) => r.querySelector('.strong')!.textContent);
    expect(names()).toEqual(['Rheinmetall', 'SAP']);

    await user.click(within(panel).getByRole('button', { name: 'RSI' }));
    expect(names()).toEqual(['Rheinmetall', 'SAP']);
    await user.click(within(panel).getByRole('button', { name: 'RSI ↓' }));
    expect(names()).toEqual(['SAP', 'Rheinmetall']);

    await user.click(within(panel).getByRole('button', { name: 'RSI unter 30' }));
    expect(names()).toEqual(['Bayer']);
    expect(panel).toHaveTextContent('Death Cross');

    await user.click(within(panel).getByRole('button', { name: /^Bayer\s*BAYN\.DE$/ }));
    await waitFor(() => expect(router.state.location.search).toContain('tab=chart'));
    expect(router.state.location.search).toContain('symbol=BAYN.DE');
    vi.useRealTimers();
  });

  it('sagt, wenn ein Markt noch gesammelt wird', async () => {
    const user = userEvent.setup();
    renderApp('/trading?tab=screener');
    await screen.findByRole('region', { name: 'Screener' });
    await user.click(screen.getByRole('button', { name: 'Krypto' }));
    expect(await screen.findByText(/Der Screener sammelt gerade die Kurse/)).toBeInTheDocument();
  });
});

describe('Strategien testen', () => {
  it('schickt Strategie, Werte und Zeitraum und vergleicht mit Kaufen und Halten', async () => {
    const user = userEvent.setup();
    renderApp('/trading?tab=backtest&symbol=SAP.DE');
    await user.click(await screen.findByRole('radio', { name: /RSI-Rücksetzer/ }));
    const low = screen.getByLabelText('Kauf unter RSI');
    await user.clear(low);
    await user.type(low, '25');
    await user.click(screen.getByRole('button', { name: '10 Jahre' }));
    await user.click(screen.getByRole('button', { name: 'Test starten' }));

    expect(await screen.findByText('Kaufen und Halten lag 2,9 Prozentpunkte vor der Strategie.')).toBeInTheDocument();
    expect(sent.backtest).toEqual({ symbol: 'SAP.DE', strategy: 'rsi', params: { low: 25, high: 70 }, years: 10, fee_pct: 0.1 });
    const result = screen.getByRole('region', { name: /Ergebnis/ });
    expect(result).toHaveTextContent('Größter Rückgang−4,2 %−9,5 %');
    expect(result).toHaveTextContent('Aus 10.000 € wurden10.580 €10.870 €');
    const chart = screen.getByRole('region', { name: 'Trades im Chart' });
    expect(await within(chart).findByTestId('indicators')).toHaveTextContent('rsi');
    expect(chart).toHaveTextContent('+14,1 %');
  });

  it('meldet fehlende Kurse', async () => {
    const user = userEvent.setup();
    renderApp('/trading?tab=backtest&symbol=LEER');
    await user.click(await screen.findByRole('button', { name: 'Test starten' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('zu wenige Kurse');
  });
});

describe('Replay', () => {
  it('rechnet Kauf, Verkauf und Vergleich mit Gebühren', async () => {
    const { newReplay, buyAll, sellAll, replayValue } = await import('./ReplayTab');
    const candles = data.tradingCandles; // Schluss 101 bis 130
    let state = newReplay(0);
    state = buyAll(state, candles);
    expect(state.quantity).toBeCloseTo(9999 / 101, 5);
    state = { ...state, cursor: 9 };
    state = sellAll(state, candles);
    expect(state.cash).toBeCloseTo((9999 / 101) * 110 - 1, 2);
    const value = replayValue(state, candles);
    expect(value.returnPct).toBeCloseTo(((9999 / 101) * 110 - 1) / 100 - 100, 1);
    expect(value.holdPct).toBeCloseTo(value.returnPct, 1);
  });

  it('spielt Kerze für Kerze und handelt mit Übungsgeld', async () => {
    data.tradingCandles = Array.from({ length: 330 }, (_, i) => {
      const day = new Date(Date.UTC(2025, 0, 1) + i * 86_400_000).toISOString().slice(0, 10);
      return { time: day, open: 100 + i, high: 102 + i, low: 99 + i, close: 101 + i, volume: 1000 };
    });
    const user = userEvent.setup();
    renderApp('/trading?tab=replay&symbol=SAP.DE');
    await user.type(await screen.findByLabelText('oder ab'), '2025-10-01');
    await user.click(screen.getByRole('button', { name: 'Starten' }));

    const panel = await screen.findByRole('region', { name: /Replay:/ });
    expect(panel).toHaveTextContent('1. Okt. 2025 · Kurs 374,00');
    expect(await screen.findByTestId('count')).toHaveTextContent('261');
    await user.click(within(panel).getByRole('button', { name: 'Kaufen' }));
    await user.click(within(panel).getByRole('button', { name: 'Nächste Kerze' }));
    await user.click(within(panel).getByRole('button', { name: 'Nächste Kerze' }));
    expect(panel).toHaveTextContent('Kerze 3');
    expect(screen.getByTestId('count')).toHaveTextContent('263');
    await user.click(within(panel).getByRole('button', { name: 'Verkaufen' }));
    expect(panel).toHaveTextContent('alles in Cash');
  });
});
