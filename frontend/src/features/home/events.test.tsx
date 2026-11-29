import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { daysUntil, earningsByAsset, type CalendarEvent } from '../../api/events';
import { renderApp } from '../../test/renderApp';
import { data, session } from '../../test/server';

beforeEach(() => {
  session.loggedIn = true;
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(new Date(2026, 9, 30, 10));
});
afterEach(() => vi.useRealTimers());

const event = (date: string, kind: CalendarEvent['kind'], extra: Partial<CalendarEvent> = {}): CalendarEvent => ({
  date, kind, asset_id: null, name: kind === 'fed' ? 'Fed' : 'EZB', symbol: null, holding: null, eps_estimate: null, ...extra,
});

describe('Termine', () => {
  it('rechnet Tage bis zum Termin und findet die nächsten Quartalszahlen je Wert', () => {
    const today = new Date(2026, 9, 30, 23, 30);
    expect(daysUntil('2026-10-30', today)).toBe(0);
    expect(daysUntil('2026-11-02', today)).toBe(3);
    const events = [
      event('2026-11-05', 'earnings', { asset_id: 3, name: 'SAP SE' }),
      event('2026-11-06', 'ex_dividend', { asset_id: 1, name: 'X' }),
      event('2027-01-28', 'earnings', { asset_id: 4, name: 'Allianz' }), // über 30 Tage weg
    ];
    expect([...earningsByAsset(events, today)]).toEqual([[3, '2026-11-05']]);
  });

  it('zeigt auf der Übersicht Quartalszahlen, Ex-Dividende und Zinsentscheide', async () => {
    data.calendar.events = [
      event('2026-10-31', 'earnings', { asset_id: 3, name: 'SAP SE', symbol: 'SAP.DE', holding: 'watchlist' }),
      event('2026-11-05', 'ecb'),
      event('2026-11-12', 'ex_dividend', { asset_id: 4, name: 'Allianz SE', symbol: 'ALV.DE', holding: 'position' }),
      event('2026-12-20', 'fed'), // außerhalb der 30 Tage
    ];
    renderApp('/');

    const panel = await screen.findByRole('region', { name: 'Nächste Termine' });
    const rows = within(panel).getAllByText(/:/, { selector: '.trunc' }).map((el) => el.textContent);
    expect(rows).toEqual(['SAP SE: Quartalszahlen', 'EZB: Zinsentscheid', 'Allianz SE: Ex-Dividende']);
    expect(panel).toHaveTextContent('auf der Watchlist');
    expect(panel).toHaveTextContent('morgen');
    expect(panel).toHaveTextContent('Euroraum, 14:15 Uhr');
    expect(panel).not.toHaveTextContent('Fed');
  });

  it('lässt die Karte ohne Termine weg', async () => {
    renderApp('/');
    await screen.findByRole('region', { name: 'Gesamtvermögen' });
    await waitFor(() => expect(screen.queryByRole('region', { name: 'Nächste Termine' })).not.toBeInTheDocument());
  });

  it('nennt im Portfolio den nächsten Zahlentermin bei der Watchlist', async () => {
    data.calendar.events = [event('2026-11-05', 'earnings', { asset_id: 3, name: 'SAP SE', symbol: 'SAP.DE', holding: 'watchlist' })];
    renderApp('/portfolio');
    await userEvent.setup().click(await screen.findByRole('tab', { name: /Watchlist/ }));

    expect(await screen.findByText(/Zahlen 5\. Nov\./)).toBeInTheDocument();
  });
});
