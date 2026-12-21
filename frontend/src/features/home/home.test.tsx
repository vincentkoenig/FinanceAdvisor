import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderApp } from '../../test/renderApp';
import { data, sent, server, session } from '../../test/server';

beforeEach(() => {
  session.loggedIn = true;
  // Nur das Datum festhalten; Timer bleiben echt, sonst warten die Anfragen ewig
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(new Date(2026, 9, 30, 10));
});
afterEach(() => vi.useRealTimers());

// Die Seite erscheint erst nach der Anmeldeprüfung, deshalb mit find… warten
const section = (name: string) => screen.findByRole('region', { name });

describe('Übersicht', () => {
  it('zeigt Gesamtvermögen aus Depot und Cash mit den Kennzahlen', async () => {
    renderApp('/');
    const hero = await section('Gesamtvermögen');
    expect(await within(hero).findByText('16.000,00 €')).toBeInTheDocument();
    expect(hero).toHaveTextContent('Depot 14.000,00 €');
    expect(hero).toHaveTextContent('Cash 2.000,00 €');
    expect(within(hero).getByRole('img', { name: 'Depot 88 %, Cash 13 %' })).toBeInTheDocument();
    expect(hero).toHaveTextContent('Gewinn seit Kauf+1.000,00 €+7,7 % auf 13.000 € Einstand');
    expect(hero).toHaveTextContent('Übrig im Oktober1.000,00 €von 3.000,00 € Einnahmen');
    expect(await within(hero).findByText('+200,00 €')).toBeInTheDocument();
  });

  it('zählt ohne Kontostand nur das Depot, auch wenn die Buchungen im Minus sind', async () => {
    data.summary.cash_balance = null;
    data.summary.cumulative_balance = -20000;
    data.wealth = [];
    renderApp('/');
    const hero = await section('Gesamtvermögen');
    await waitFor(() => expect(hero).toHaveTextContent('Kontostand eintragen14.000,00 €'));
    expect(hero).not.toHaveTextContent('Cash');
    expect(hero).not.toHaveTextContent('20.000');
    expect(within(hero).getByRole('button', { name: 'Kontostand eintragen' })).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Vermögensverlauf' })).not.toBeInTheDocument();
  });

  it('zieht einen negativen Kontostand vom Depot ab', async () => {
    data.summary.cash_balance = -1500;
    renderApp('/');
    const hero = await section('Gesamtvermögen');
    expect(await within(hero).findByText('12.500,00 €')).toBeInTheDocument();
    expect(hero).toHaveTextContent('Cash −1.500,00 €');
    expect(hero).toHaveTextContent('Umsätze bis 28.10.2026 eingerechnet');
  });

  it('zeigt den Vermögensverlauf', async () => {
    renderApp('/');
    const panel = await section('Vermögensverlauf');
    expect(within(panel).getByRole('img', { name: /^Gesamtvermögen vom .*zuletzt 15\.800,00 €/ })).toBeInTheDocument();
  });

  it('trägt einen Kontostand im Minus ein und zeigt die Abweichung', async () => {
    renderApp('/');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Kontostände' }));
    const dialog = await screen.findByRole('dialog', { name: 'Kontostände' });
    expect(await within(dialog).findByText(/−200,00 € gegenüber den Buchungen/)).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText('Kontostand in €'), '-250,50');
    await user.click(within(dialog).getByRole('button', { name: 'Speichern' }));
    await waitFor(() => expect(sent.balance).toEqual({ date: '2026-10-30', amount: -250.5 }));
    expect(await screen.findByText('Kontostand gespeichert')).toBeInTheDocument();
  });

  it('nennt ungültige Eingaben beim Kontostand und löscht Einträge', async () => {
    renderApp('/');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Kontostände' }));
    const dialog = await screen.findByRole('dialog', { name: 'Kontostände' });
    await user.click(within(dialog).getByRole('button', { name: 'Speichern' }));
    expect(await within(dialog).findByText(/Bitte den Kontostand eingeben/)).toBeInTheDocument();
    await user.click(await within(dialog).findByRole('button', { name: 'Kontostand vom 01.01.2026 löschen' }));
    await waitFor(() => expect(within(dialog).queryByRole('button', { name: 'Kontostand vom 01.01.2026 löschen' })).not.toBeInTheDocument());
    expect(data.balances).toHaveLength(1);
  });

  it('nennt den fälligen Sparplan unter dem Titel und in "Zu tun"', async () => {
    renderApp('/');
    const todo = await section('Zu tun');
    expect(await within(todo).findByText('1 fällig')).toBeInTheDocument();
    expect(todo).toHaveTextContent('200,00 € · fällig seit 1. Okt.');
    expect(todo).toHaveTextContent('50,00 € · am 15. Nov.');
    expect(screen.getByText('Sparplan iShares Core MSCI World seit 1. Okt. fällig')).toBeInTheDocument();
  });

  it('nennt bald endende Kündigungsfristen in "Zu tun"', async () => {
    renderApp('/');
    const todo = await section('Zu tun');
    expect(await within(todo).findByText('Haftpflicht kündbar')).toBeInTheDocument();
    expect(todo).toHaveTextContent('bis 30.11.2026 · in 31 Tagen');
    // Handy (in 107 Tagen) und das monatlich kündbare Streaming stehen dort nicht
    expect(todo).not.toHaveTextContent('Handy');
    expect(todo).not.toHaveTextContent('Streaming');
    expect(within(todo).getByRole('link', { name: 'Haftpflicht bei den Verträgen ansehen' })).toHaveAttribute('href', '/contracts');
  });

  it('führt einen fälligen Sparplan aus und lädt neu', async () => {
    renderApp('/');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Sparplan iShares Core MSCI World ausführen' }));
    expect(await screen.findByText('Sparplan ausgeführt: 1,98 Stück zu 101,00 €')).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText('1 fällig')).not.toBeInTheDocument());
    expect(data.savingsPlans[0].is_due).toBe(false);
  });

  it('zeigt die Meldung der API, wenn das Ausführen scheitert', async () => {
    server.use(http.post('/api/v1/me/savings-plans/:id/execute', () =>
      HttpResponse.json({ error: 'Aktueller Preis konnte nicht ermittelt werden' }, { status: 502 })));
    renderApp('/');
    await userEvent.setup().click(await screen.findByRole('button', { name: /ausführen/ }));
    expect(await screen.findByText('Aktueller Preis konnte nicht ermittelt werden')).toHaveAttribute('role', 'alert');
  });

  it('teilt den Monat in Fixkosten, Variabel, Sparplan und Frei übrig', async () => {
    renderApp('/');
    const flow = await section('Oktober im Haushaltsbuch');
    expect(await within(flow).findByRole('img', { name: 'Fixkosten 40 %, Variable Ausgaben 27 %, Investiert per Sparplan 2 %, Frei übrig 32 %' })).toBeInTheDocument();
    expect(flow).toHaveTextContent('Frei übrig950,00 €32 %');
  });

  it('listet größte Positionen, letzte Buchungen und das Tages-Update', async () => {
    renderApp('/');
    const positions = await section('Größte Positionen');
    expect(await within(positions).findByText('iShares Core MSCI World')).toBeInTheDocument();
    expect(positions).toHaveTextContent('+25,0 %');
    expect(positions).toHaveTextContent('−20,0 %');
    const bookings = await section('Letzte Buchungen');
    expect(await within(bookings).findByText('Wocheneinkauf')).toBeInTheDocument();
    expect(bookings).toHaveTextContent('−54,90 €');
    expect(bookings).toHaveTextContent('+3.000,00 €');
    expect(bookings).toHaveTextContent('Lebensmittel · 28. Okt.');
    expect(bookings).toHaveTextContent('Lohn · monatlich ab 1. Okt.');
    expect(await screen.findByText('Dein Depot hat diese Woche 1,4 % zugelegt.')).toBeInTheDocument();
  });

  it('zeigt die Bewegung heute, sobald es Schlusskurse gibt', async () => {
    data.positions[0].previous_close = 98;
    data.positions[1].previous_close = 41000;
    renderApp('/');
    const movers = await section('Bewegung heute');
    expect(await within(movers).findByText('Bitcoin')).toBeInTheDocument();
    // Bitcoin bewegt sich stärker (−2,4 %) und steht deshalb oben
    expect(movers).toHaveTextContent('BTCBitcoin4.000,00 €−2,4 %−100,00 €EUNLiShares Core MSCI World10.000,00 €+2,0 %+200,00 €');
  });

  it('erklärt leere Bereiche bei einem neuen Konto', async () => {
    data.positions = [];
    data.savingsPlans = [];
    data.contracts = [];
    data.transactions = [];
    data.history = [];
    data.trades = [];
    data.insight = { content: null };
    data.wealth = [];
    data.summary = { income_from_day: 25, cumulative_balance: 0, cash_balance: null, cash_as_of: null, last_booking: null, current_month_balance: 0, current_month_income: 0, current_month_fixed: 0, current_month_variable: 0 };
    renderApp('/');
    const hero = await section('Gesamtvermögen');
    await waitFor(() => expect(hero).toHaveTextContent('Kontostand eintragen0,00 €'));
    expect(hero).toHaveTextContent('noch keine Käufe');
    expect(await screen.findByText(/Nichts zu tun/)).toBeInTheDocument();
    expect(await screen.findByText(/Noch keine Positionen/)).toBeInTheDocument();
    expect(await screen.findByText(/Noch keine Buchungen/)).toBeInTheDocument();
    expect(await screen.findByText(/Für diesen Monat gibt es noch keine Buchungen/)).toBeInTheDocument();
    expect(await screen.findByText(/Das Tages-Update erscheint jeden Morgen/)).toBeInTheDocument();
  });

  it('bietet bei einem Ladefehler einen neuen Versuch an', async () => {
    let fail = true;
    server.use(http.get('/api/v1/me/insight', () =>
      fail ? HttpResponse.json({ error: 'kaputt' }, { status: 503 }) : HttpResponse.json(data.insight)));
    renderApp('/');
    const insight = await section('Tages-Update');
    expect(await within(insight).findByText('Konnte nicht geladen werden.')).toBeInTheDocument();
    fail = false;
    await userEvent.setup().click(within(insight).getByRole('button', { name: 'Erneut versuchen' }));
    expect(await within(insight).findByText('Dein Depot hat diese Woche 1,4 % zugelegt.')).toBeInTheDocument();
  });

  it('zeigt News zum Depot mit Quellen unter dem Tages-Update', async () => {
    data.insight = {
      ...data.insight,
      news: [{ asset_id: 1, name: 'SAP SE', symbol: 'SAP.DE', summary: 'SAP hat die Jahresprognose angehoben.',
        sources: [{ title: 'SAP hebt Prognose an', url: 'https://www.google.com/url?q=abc' }], coverage: 3 }],
    } as typeof data.insight;
    renderApp('/');
    const insight = await section('Tages-Update');
    const news = await within(insight).findByRole('region', { name: 'News zu deinem Depot' });
    expect(news).toHaveTextContent('SAP SE3 QuellenSAP hat die Jahresprognose angehoben.');
    const link = within(news).getByRole('link', { name: 'SAP hebt Prognose an' });
    expect(link).toHaveAttribute('href', 'https://www.google.com/url?q=abc');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it('zeigt an ruhigen Tagen keine News-Liste', async () => {
    renderApp('/');
    const insight = await section('Tages-Update');
    expect(await within(insight).findByText('Dein Depot hat diese Woche 1,4 % zugelegt.')).toBeInTheDocument();
    expect(within(insight).queryByRole('region', { name: 'News zu deinem Depot' })).not.toBeInTheDocument();
  });
});
