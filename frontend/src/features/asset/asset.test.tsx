import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { AssetChart } from '../../api/chart';
import { renderApp } from '../../test/renderApp';
import { chartRanges, data, session } from '../../test/server';
import { chartMarkers, reading, snapToCandle } from './model';

// jsdom kann kein Canvas zeichnen: der Chart wird durch eine Liste seiner Eingaben ersetzt
vi.mock('./CandleChart', () => ({
  CandleChart: ({ candles, markers, show, label }: { candles: unknown[]; markers: { date: string; text: string }[]; show: Record<string, boolean>; label: string }) => (
    <div role="img" aria-label={label}>
      <span data-testid="candles">{candles.length}</span>
      <span data-testid="lines">{Object.entries(show).filter(([, on]) => on).map(([key]) => key).join(',')}</span>
      <span data-testid="markers">{markers.map((m) => `${m.date} ${m.text}`).join(' | ')}</span>
    </div>
  ),
}));

beforeEach(() => {
  session.loggedIn = true;
  chartRanges.length = 0;
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(new Date(2026, 9, 30, 10));
});
afterEach(() => vi.useRealTimers());

const chart = () => data.chart as AssetChart;

describe('Rechnungen', () => {
  it('legt Käufe am Wochenende auf den nächsten Handelstag und fasst gleiche Tage zusammen', () => {
    const c = { ...chart(), trades: [
      { date: '2026-10-24', type: 'buy' as const, price: 1 }, // Samstag -> Montag 26.
      { date: '2026-10-26', type: 'buy' as const, price: 1 },
      { date: '2026-10-28', type: 'sell' as const, price: 1 },
      { date: '2026-11-02', type: 'buy' as const, price: 1 }, // nach dem letzten Kerzentag
    ] };
    expect(snapToCandle(c.candles, '2026-10-24')).toBe('2026-10-26');
    expect(chartMarkers(c)).toEqual([
      { date: '2026-10-26', kind: 'buy', text: 'K' },
      { date: '2026-10-26', kind: 'signal', text: 'A: Einstieg interessant' },
      { date: '2026-10-28', kind: 'sell', text: 'V' },
    ]);
  });

  it('ordnet Trend, RSI und Spanne ein', () => {
    const r = reading(chart().candles)!;
    expect(r.changePct).toBeCloseTo(7.5);
    expect(r.vsSma200).toBeCloseTo((215 / 181.5 - 1) * 100);
    expect(r.trend).toBe('up');
    expect(r.rsiZone).toBe('overbought');
    expect([r.low, r.high]).toEqual([198, 216]);
    expect(reading([])).toBeNull();
  });
});

describe('Detailseite eines Werts', () => {
  it('zeigt Kurs, Chart, Einordnung, Zahlentermin und Analyst', async () => {
    renderApp('/portfolio/asset/3');

    expect(await screen.findByRole('heading', { level: 1, name: 'SAP SE' })).toBeInTheDocument();
    expect(await screen.findByText(/im Zeitraum/, { selector: 'p.sub' })).toHaveTextContent('SAP.DE · 215,00 € am 29. Okt. · +7,5 % im Zeitraum');
    expect(await screen.findByTestId('candles')).toHaveTextContent('4');
    expect(screen.getByTestId('markers')).toHaveTextContent('2026-10-26 A: Einstieg interessant');
    expect(screen.getByTestId('lines')).toHaveTextContent('sma50,sma200,rsi');

    const reading = screen.getByRole('region', { name: 'Einordnung' });
    expect(reading).toHaveTextContent('überkauft (über 70)');
    expect(reading).toHaveTextContent('5. Nov.in 6 Tagen');
    const analyst = screen.getByRole('region', { name: 'Analyst' });
    expect(within(analyst).getByText('Einstieg interessant')).toBeInTheDocument();
    expect(analyst).toHaveTextContent('Rücksetzer im Aufwärtstrend.');
  });

  it('wechselt den Zeitraum und blendet Linien aus', async () => {
    const user = userEvent.setup();
    renderApp('/portfolio/asset/3');
    await screen.findByTestId('candles');

    await user.click(screen.getByRole('button', { name: '3 M' }));
    await waitFor(() => expect(screen.getByTestId('candles')).toHaveTextContent('3'));
    expect(chartRanges).toEqual(['1y', '3m']);
    expect(screen.getByRole('button', { name: '3 M' })).toHaveAttribute('aria-pressed', 'true');

    await user.click(screen.getByRole('button', { name: 'RSI' }));
    expect(screen.getByTestId('lines')).toHaveTextContent('sma50,sma200');
  });

  it('sagt, wenn es den Wert nicht gibt', async () => {
    renderApp('/portfolio/asset/99');
    expect(await screen.findByText(/weder in deinem Depot noch auf deiner Watchlist/)).toBeInTheDocument();
  });

  it('ist aus dem Watchlist-Dialog erreichbar', async () => {
    const user = userEvent.setup();
    const { router } = renderApp('/portfolio');
    await user.click(await screen.findByRole('tab', { name: /Watchlist/ }));
    await user.click(await screen.findByRole('button', { name: /SAP SE/ }));
    await user.click(await screen.findByRole('link', { name: 'Kurs-Chart' }));

    await waitFor(() => expect(router.state.location.pathname).toBe('/portfolio/asset/3'));
    expect(await screen.findByRole('heading', { level: 1, name: 'SAP SE' })).toBeInTheDocument();
  });
});
