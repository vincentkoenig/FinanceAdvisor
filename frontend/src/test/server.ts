// Nachgebaute API für die Tests: ein Nutzer, Login mit festem Passwort, Session als Variable,
// dazu Beispieldaten für Übersicht und Portfolio. resetData() stellt vor jedem Test den Ausgangszustand her.
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import type { BankConnection } from '../api/bank';
import type { CalendarEvent } from '../api/events';
import type { Drawing, OrderInput, PaperOrder, PaperOverview, ScreenerRow } from '../api/trading';
import type { Goal } from '../api/goals';

export const testUser = {
  id: 1, username: null, email: 'test@fintrack.test',
  risk_profile: 'balanced', investment_experience: null, monthly_budget: null, investment_horizon: null,
};

export const session = { loggedIn: false };

const initialData = () => ({
  positions: [
    { asset_id: 1, name: 'iShares Core MSCI World', symbol: 'EUNL.DE', asset_type: 'etf', quantity: 100, avg_buy_price: 80, current_price: 100, previous_close: null as number | null, bought_at: null, status: 'owned' },
    { asset_id: 2, name: 'Bitcoin', symbol: 'BTC-EUR', asset_type: 'crypto', quantity: 0.1, avg_buy_price: 50000, current_price: 40000, previous_close: null as number | null, bought_at: null, status: 'owned' },
  ],
  summary: {
    income_from_day: 25 as number | null, cumulative_balance: 2000, cash_balance: 2000 as number | null, cash_as_of: '2026-10-01' as string | null, last_booking: '2026-10-28' as string | null, current_month_balance: 1000, current_month_income: 3000,
    current_month_fixed: 1200, current_month_variable: 800,
  },
  balances: [
    { id: 1, date: '2026-10-01', amount: 1500, expected: 1700, difference: -200 },
    { id: 2, date: '2026-01-01', amount: -250.5, expected: null, difference: null },
  ] as { id: number; date: string; amount: number; expected: number | null; difference: number | null }[],
  wealth: [
    { date: '2026-10-28', cash: 1900, depot: 13600, total: 15500 },
    { date: '2026-10-29', cash: 2000, depot: 13800, total: 15800 },
  ],
  history: [
    { date: '2026-10-28', value: 13600 },
    { date: '2026-10-29', value: 13800 },
  ],
  performance: {
    benchmark: { name: 'MSCI World', symbol: 'EUNL.DE' } as { name: string; symbol: string } | null,
    points: [
      { date: '2026-09-29', portfolio: 1.0, benchmark: 100 },
      { date: '2026-10-15', portfolio: 1.02, benchmark: 101 },
      { date: '2026-10-29', portfolio: 1.05, benchmark: 102 },
    ] as { date: string; portfolio: number; benchmark: number | null }[],
  },
  savingsPlans: [
    { id: 7, asset_id: 1, asset_name: 'iShares Core MSCI World', asset_symbol: 'EUNL.DE', amount: 200, day_of_month: 1, last_executed: '2026-09-01', is_due: true },
    { id: 8, asset_id: 2, asset_name: 'Bitcoin', asset_symbol: 'BTC-EUR', amount: 50, day_of_month: 15, last_executed: '2026-10-15', is_due: false },
  ],
  planSuggestions: [] as { key: string; asset_id: number; asset_name: string; asset_symbol: string; amount: number; day_of_month: number; count: number; last_date: string }[],
  transactions: [
    { id: 11, amount: 3000, description: 'Gehalt', date: '2026-10-01', end_date: null, is_recurring: true, is_paused: false, paused_at: null, category_id: 1, category_name: 'Lohn', category_type: 'income' },
    { id: 12, amount: 54.9, description: 'Wocheneinkauf', date: '2026-10-28', end_date: null, is_recurring: false, is_paused: false, paused_at: null, category_id: 2, category_name: 'Lebensmittel', category_type: 'variable_expense' },
  ] as Txn[],
  categories: [
    { id: 10, name: 'Einkommen', type: 'income', parent_id: null },
    { id: 1, name: 'Lohn', type: 'income', parent_id: 10 },
    { id: 20, name: 'Lebenshaltung', type: 'variable_expense', parent_id: null },
    { id: 2, name: 'Lebensmittel', type: 'variable_expense', parent_id: 20 },
    { id: 4, name: 'Kleidung', type: 'variable_expense', parent_id: 20 },
    { id: 30, name: 'Wohnen', type: 'fixed_expense', parent_id: null },
    { id: 3, name: 'Miete', type: 'fixed_expense', parent_id: 30 },
    { id: 50, name: 'Versicherungen', type: 'fixed_expense', parent_id: null },
    { id: 5, name: 'Sonstige Versicherungen', type: 'fixed_expense', parent_id: 50 },
  ] as { id: number; name: string; type: string; parent_id: number | null }[],
  rules: [
    { id: 90, pattern: 'vodafone', income: false, category_id: 5, category_label: 'Versicherungen · Sonstige Versicherungen' },
  ] as { id: number; pattern: string; income: boolean; category_id: number; category_label: string }[],
  trades: [
    { id: 21, asset_id: 1, asset_name: 'iShares Core MSCI World', asset_symbol: 'EUNL.DE', type: 'buy', quantity: 100, price: 80, total: 8000, date: '2026-01-02' },
  ],
  dividends: [
    { id: 31, asset_name: 'iShares Core MSCI World', asset_symbol: 'EUNL.DE', ex_dividend_date: '2026-06-12', amount_per_share: 0.4512, shares_held: 100, total_amount: 45.12 },
    { id: 32, asset_name: 'iShares Core MSCI World', asset_symbol: 'EUNL.DE', ex_dividend_date: '2025-12-10', amount_per_share: 0.4, shares_held: 100, total_amount: 40 },
  ],
  bank: {
    configured: true, redirect_url: 'http://localhost/api/v1/bank/callback', review_count: 0,
    connections: [] as BankConnection[], configuration_error: null as string | null,
  },
  goals: { goals: [] as Goal[], total: 0, cash_balance: 2500 as number | null, over_by: 0 },
  calendar: { events: [] as CalendarEvent[], refreshing: false },
  tradingCandles: Array.from({ length: 30 }, (_, i) => ({
    time: `2026-10-${String(i + 1).padStart(2, '0')}`, open: 100 + i, high: 102 + i, low: 99 + i, close: 101 + i, volume: 1000,
  })),
  drawings: [] as Drawing[],
  screener: [
    { symbol: 'SAP.DE', name: 'SAP', currency: 'EUR', price: 195.64, change_1d: 2.5, change_1m: -4, change_1y: 10, gap_pct: 0.5, high_52w: 230, low_52w: 140,
      from_high_pct: -15, from_low_pct: 39, rsi14: 38, sma50: 190, sma200: 180, sma200_rising: true, cross: null, rel_volume: 1.2, earnings_date: '2026-11-02' },
    { symbol: 'RHM.DE', name: 'Rheinmetall', currency: 'EUR', price: 1800, change_1d: 4.1, change_1m: 12, change_1y: 80, gap_pct: 1, high_52w: 1810, low_52w: 900,
      from_high_pct: -0.5, from_low_pct: 100, rsi14: 74, sma50: 1600, sma200: 1300, sma200_rising: true, cross: null, rel_volume: 2.6, earnings_date: null },
    { symbol: 'BAYN.DE', name: 'Bayer', currency: 'EUR', price: 25, change_1d: -3.2, change_1m: -12, change_1y: -30, gap_pct: -2, high_52w: 40, low_52w: 24.5,
      from_high_pct: -37, from_low_pct: 2, rsi14: 24, sma50: 28, sma200: 31, sma200_rising: false, cross: 'death', rel_volume: 0.9, earnings_date: null },
  ] as ScreenerRow[],
  paper: {
    account: { start_balance: 10000, cash: 10000, fee: 1, equity: 10000, pnl_eur: 0, pnl_pct: 0, reset_at: null },
    positions: [], open_orders: [], history: [],
    trades: [{ id: 1, symbol: 'SAP.DE', name: 'SAP SE', quantity: 5, entry_price: 180, exit_price: 200, currency: 'EUR', pnl_eur: 98,
      pnl_pct: 10.9, exit_reason: 'take_profit', note: 'Rücksetzer an der 200-Tage-Linie', opened_at: '2026-10-01T10:00:00', closed_at: '2026-10-20T15:00:00' }],
    stats: { trades: 1, win_rate: 100, avg_win: 98, avg_loss: null, profit_factor: null, realized: 98 },
  } as PaperOverview,
  chart: {
    asset: { id: 3, name: 'SAP SE', symbol: 'SAP.DE', asset_type: 'stock', currency: 'EUR' },
    range: '1y',
    candles: [
      { date: '2026-10-26', open: 199, high: 203, low: 198, close: 200, sma50: 190, sma200: 180, rsi: 55 },
      { date: '2026-10-27', open: 200, high: 206, low: 199, close: 205, sma50: 191, sma200: 180.5, rsi: 61 },
      { date: '2026-10-28', open: 205, high: 212, low: 204, close: 210, sma50: 192, sma200: 181, rsi: 66 },
      { date: '2026-10-29', open: 210, high: 216, low: 209, close: 215, sma50: 193, sma200: 181.5, rsi: 72.4 },
    ],
    trades: [] as { date: string; type: 'buy' | 'sell'; price: number }[],
    signals: [{ date: '2026-10-25', stance: 'entry', label: 'Einstieg interessant', confidence: 'mittel',
      reasoning: 'Rücksetzer im Aufwärtstrend.', price: 198 }],
    next_earnings: '2026-11-05' as string | null,
  },
  priceChanges: [
    { key: 'price:contract:5:13.99', kind: 'contract' as const, id: 5, name: 'Netflix', interval: 'monthly' as const,
      old_amount: 12.99, new_amount: 13.99, since: '2026-09-15', charges: 2, yearly_difference: 12 },
    { key: 'price:booking:7:1250.00', kind: 'booking' as const, id: 7, name: 'Miete', interval: 'monthly' as const,
      old_amount: 1200, new_amount: 1250, since: '2026-10-01', charges: 2, yearly_difference: 600 },
  ],
  bankReview: [
    { key: 'bank-71', occurrence: 0, line: 71, date: '2026-10-28', amount: -18, counterparty: 'Laden A', purpose: 'Karte',
      description: 'Laden A', status: 'new' as const, covered_by: null, category_id: 2 as number | null, category_source: 'merchant' as const },
    { key: 'bank-72', occurrence: 0, line: 72, date: '2026-10-29', amount: -25, counterparty: 'Laden B', purpose: 'Karte',
      description: 'Laden B', status: 'new' as const, covered_by: null, category_id: null as number | null, category_source: null },
  ],
  lots: [
    { bought_on: '2025-03-01', quantity: 60, unit_cost: 70, cost: 4200, value: 6000, gain: 1800, gain_pct: 42.86, opening: false, tax_free_from: null },
    { bought_on: '2026-01-02', quantity: 40, unit_cost: 95, cost: 3800, value: 4000, gain: 200, gain_pct: 5.26, opening: false, tax_free_from: null },
  ],
  realized: {
    year: 2026, years: [2026, 2025],
    sales: [
      { asset_id: 2, name: 'Bitcoin', symbol: 'BTC-EUR', asset_type: 'crypto', bucket: 'crypto', date: '2026-08-01', first_bought: '2024-01-01',
        quantity: 0.05, proceeds: 3000, cost: 1000, gain: 2000, tax_free: true, unknown_cost: false },
      { asset_id: 4, name: 'Allianz SE', symbol: 'ALV.DE', asset_type: 'stock', bucket: 'stock', date: '2026-05-04', first_bought: '2024-02-01',
        quantity: 10, proceeds: 3000, cost: 2400, gain: 600, tax_free: false, unknown_cost: false },
    ],
    securities: { stock_gains: 600, other_gains: 0, dividends: 45.12, taxable: 645.12, allowance: 1000, joint: false, allowance_used: 645.12,
      allowance_left: 354.88, above_allowance: 0, stock_loss_carried: 0 },
    crypto: { taxable_gains: 0, tax_free_gains: 2000, exemption_limit: 1000, over_limit: false },
  },
  watchlist: [
    { asset_id: 3, name: 'SAP SE', symbol: 'SAP.DE', price_added: 200, current_price: 220, added_at: '01.10.2026', target_price: null, target_direction: null, target_hit: null },
  ] as { asset_id: number; name: string; symbol: string; price_added: number | null; current_price: number | null; added_at: string;
    target_price: number | null; target_direction: 'above' | 'below' | null; target_hit: string | null }[],
  chat: [
    { role: 'user', message: 'Wie viel habe ich übrig?' },
    { role: 'assistant', message: 'Im Oktober bleiben dir **1.000 €**.\n\n- Einnahmen: 3.000 €\n- Ausgaben: 2.000 €' },
  ] as { role: 'user' | 'assistant'; message: string }[],
  analyses: [
    { id: 2, total_value: 14000, risk_assessment: 'Mittleres Risiko durch den Bitcoin-Anteil.', diversification_score: 5, summary: 'Das Depot ist breit über einen Welt-ETF gestreut.', recommendations: ['Krypto-Anteil im Blick behalten', 'Notgroschen prüfen'], created_at: '30.10.2026 08:00' },
    { id: 1, total_value: 12000, risk_assessment: 'Hohes Risiko.', diversification_score: 3, summary: 'Ältere Einschätzung.', recommendations: [], created_at: '01.09.2026 10:30' },
  ],
  // Fristen wie vom Server berechnet, Stand 30.10.2026
  contracts: [
    contract({ id: 51, name: 'Haftpflicht', provider: 'Beispiel Versicherung', category: 'insurance', amount: 60, interval: 'yearly', start_date: '2024-01-01', cancel_by: '2026-11-30', cancel_effective: '2026-12-31', next_term_end: '2026-12-31', days_to_cancel: 31 }),
    contract({ id: 52, name: 'Handy', category: 'telecom', amount: 19.99, interval: 'monthly', start_date: '2025-03-15', min_term_months: 24, renewal_months: 1, notice_value: 1, cancel_by: '2027-02-14', cancel_effective: '2027-03-14', next_term_end: '2027-03-14', days_to_cancel: 107, min_term_end: '2027-03-14' }),
    contract({ id: 54, name: 'Streaming', category: 'subscription', amount: 13.99, interval: 'monthly', start_date: '2022-05-03', renewal_months: 1, notice_value: 0, notice_unit: 'days', cancel_by: '2026-11-02', cancel_effective: '2026-11-02', next_term_end: '2026-11-02', days_to_cancel: 3 }),
    contract({ id: 53, name: 'Fitnessstudio', category: 'fitness', amount: 29.9, interval: 'monthly', start_date: '2025-01-01', renewal_months: 1, notice_value: 1, status: 'cancelled', cancelled_at: '2026-10-01', end_date: '2026-12-31', ends_on: '2026-12-31' }),
  ] as Contract[],
  contractSuggestions: [] as { key: string; keys?: string[]; aliases?: string[]; name: string; amount: number; interval: string; first_date: string; last_date: string; count: number; category_id: number; category_name: string; kind: string; ended?: boolean }[],
  payees: [] as { key: string; name: string; original: string; count: number; last_date: string }[],
  insight: { content: 'Dein Depot hat diese Woche 1,4 % zugelegt.', created_at: '2026-10-30 07:00' } as { content: string | null; created_at?: string; news?: unknown[] },
});

const PER_YEAR: Record<string, number> = { monthly: 12, quarterly: 4, half_yearly: 2, yearly: 1 };

type Contract = {
  id: number; name: string; provider: string | null; category: string; contract_number: string | null;
  amount: number; interval: string; start_date: string; min_term_months: number | null; renewal_months: number | null;
  notice_value: number; notice_unit: string; notes: string | null; cancelled_at: string | null; end_date: string | null;
  min_term_end: string | null; booking: { id: number; amount: number; category_name: string | null; end_date: string | null } | null;
  status: string; next_term_end: string | null; cancel_by: string | null; cancel_effective: string | null;
  days_to_cancel: number | null; ends_on: string | null; yearly_cost: number; monthly_cost: number;
};

// Vertrag mit üblichen Werten; Kosten aus Beitrag und Zahlweise
function contract(fields: Partial<Contract> & Pick<Contract, 'id' | 'name' | 'category' | 'amount' | 'interval' | 'start_date'>): Contract {
  const yearly = Math.round(fields.amount * PER_YEAR[fields.interval] * 100) / 100;
  return {
    provider: null, contract_number: null, min_term_months: null, renewal_months: 12, notice_value: 3, notice_unit: 'months',
    notes: null, cancelled_at: null, end_date: null, status: 'active', next_term_end: null, cancel_by: null,
    cancel_effective: null, days_to_cancel: null, ends_on: null, min_term_end: null, booking: null, yearly_cost: yearly, monthly_cost: Math.round((yearly / 12) * 100) / 100,
    ...fields,
  };
}

type Txn = {
  id: number; amount: number; description: string | null; date: string; end_date: string | null;
  is_recurring: boolean; is_paused: boolean; paused_at: string | null;
  category_id: number; category_name: string | null; category_type: string | null; carried_from?: string | null;
};

// Wie die API: einmalige Buchungen im Monat, wiederkehrende in jedem Monat, in dem sie laufen
function inMonth(t: Txn, month: string) {
  const [y, m] = month.split('-').map(Number);
  const start = `${month}-01`;
  const end = m === 12 ? `${y + 1}-01-01` : `${y}-${String(m + 1).padStart(2, '0')}-01`;
  if (t.carried_from) return t.carried_from < start && t.carried_from.slice(0, 7) === new Date(Date.UTC(y, m - 2, 1)).toISOString().slice(0, 7);
  if (!t.is_recurring) return t.date >= start && t.date < end;
  return t.date < end && (t.end_date === null || t.end_date >= start);
}

let nextId = 100;

export let data = initialData();
export const resetData = () => { data = initialData(); };

// Letzte Anfragen mit Inhalt, damit Tests prüfen können, was gesendet wurde
export const sent: { settings?: unknown; import?: unknown; buy?: unknown; sell?: unknown; plan?: unknown; asset?: unknown; booking?: unknown; chat?: unknown; contract?: unknown; cancel?: unknown; link?: unknown; bankImport?: unknown; mapping?: unknown; depotImport?: unknown; cryptoMapping?: unknown; payees?: unknown; category?: unknown; bookingChange?: unknown; categoryChange?: unknown; rule?: unknown; balance?: unknown; dismissed?: unknown; target?: unknown; bankConnect?: unknown; bankReview?: unknown; priceAccept?: unknown; priceDismiss?: unknown; goal?: unknown; goalEntry?: unknown; paperOrder?: unknown; paperReset?: unknown; backtest?: unknown } = {};

// Angefragte Zeiträume des Kurs-Charts (Tests leeren die Liste selbst)
export const chartRanges: string[] = [];
// Angefragte Trading-Charts als 'SYMBOL Zeiteinheit'
export const tradingRequests: string[] = [];

// Suchtreffer: ein bekanntes Asset und eines, das erst angelegt werden muss
export const searchResults = [
  { asset_id: 3, symbol: 'SAP.DE', name: 'SAP SE', exchange: 'XETRA', asset_type: 'stock', eur: true },
  { asset_id: null, symbol: 'NVD.DE', name: 'NVIDIA Corp', exchange: 'XETRA', asset_type: 'stock', eur: true },
];

const needsLogin = () => HttpResponse.json({ error: 'Bitte melde dich an' }, { status: 401 });

export const handlers = [
  http.get('/api/v1/me', () =>
    session.loggedIn ? HttpResponse.json(testUser) : needsLogin()),
  http.post('/api/v1/auth/login', async ({ request }) => {
    const body = (await request.json()) as { email: string; password: string };
    if (body.email === testUser.email && body.password === 'richtig') {
      session.loggedIn = true;
      return HttpResponse.json({ message: 'Login successful', user_id: 1 });
    }
    return HttpResponse.json({ error: 'E-Mail oder Passwort ist falsch' }, { status: 401 });
  }),
  http.post('/api/v1/auth/logout', () => {
    session.loggedIn = false;
    return HttpResponse.json({ message: 'Abgemeldet' });
  }),
  http.get('/api/v1/me/passkeys', () => HttpResponse.json([])),

  http.get('/api/v1/me/positions', () => HttpResponse.json(data.positions)),
  http.get('/api/v1/me/budget/summary', () => HttpResponse.json(data.summary)),
  http.put('/api/v1/me/budget/settings', async ({ request }) => {
    const body = (await request.json()) as { income_from_day: number | null };
    data.summary.income_from_day = body.income_from_day;
    return HttpResponse.json(body);
  }),
  http.get('/api/v1/me/portfolio/history', () => HttpResponse.json(data.history)),
  http.get('/api/v1/me/portfolio/performance', () => HttpResponse.json(data.performance)),
  http.get('/api/v1/me/wealth/history', () => HttpResponse.json(data.wealth)),
  http.get('/api/v1/me/balances', () => HttpResponse.json(data.balances)),
  http.post('/api/v1/me/balances', async ({ request }) => {
    const body = (await request.json()) as { date: string; amount: number };
    sent.balance = body;
    data.balances.unshift({ ...body, id: nextId++, expected: null, difference: null });
    data.summary.cash_balance = body.amount;
    return HttpResponse.json({ message: 'Kontostand gespeichert' }, { status: 201 });
  }),
  http.delete('/api/v1/me/balances/:id', ({ params }) => {
    data.balances = data.balances.filter((b) => b.id !== Number(params.id));
    return HttpResponse.json({ message: 'Kontostand gelöscht' });
  }),
  http.get('/api/v1/me/savings-plans/suggestions', () => HttpResponse.json(data.planSuggestions)),
  http.get('/api/v1/me/savings-plans', () => HttpResponse.json(data.savingsPlans)),
  http.get('/api/v1/me/transactions', ({ request }) => {
    const month = new URL(request.url).searchParams.get('month');
    return HttpResponse.json(month ? data.transactions.filter((t) => inMonth(t, month)) : data.transactions);
  }),
  http.get('/api/v1/me/payees/review', () => HttpResponse.json(data.payees)),
  http.put('/api/v1/me/payees', async ({ request }) => {
    const body = (await request.json()) as { names: { key: string; name: string }[] };
    sent.payees = body;
    data.payees = data.payees.filter((p) => !body.names.some((n) => n.key === p.key));
    return HttpResponse.json({ message: 'Namen gespeichert', saved: body.names.length });
  }),
  http.post('/api/v1/me/payees/suggest', async ({ request }) => {
    const body = (await request.json()) as { keys: string[] };
    return HttpResponse.json({ suggestions: body.keys.map((key) => ({ key, name: 'Musterladen' })) });
  }),
  http.get('/api/v1/me/categories', () => HttpResponse.json(data.categories)),
  http.post('/api/v1/me/categories', async ({ request }) => {
    const body = (await request.json()) as { name: string; type: string; parent_id: number | null };
    sent.category = body;
    data.categories.push({ ...body, id: nextId++ });
    return HttpResponse.json({ message: 'Kategorie angelegt', category_id: nextId - 1 }, { status: 201 });
  }),
  http.put('/api/v1/me/categories/:id', async ({ params, request }) => {
    const body = (await request.json()) as { name: string; parent_id: number | null };
    sent.categoryChange = body;
    const c = data.categories.find((x) => x.id === Number(params.id))!;
    const parent = data.categories.find((x) => x.id === body.parent_id);
    Object.assign(c, { name: body.name, parent_id: body.parent_id, type: parent?.type ?? c.type });
    return HttpResponse.json({ message: 'Kategorie geändert' });
  }),
  http.get('/api/v1/me/category-rules', () => HttpResponse.json(data.rules)),
  http.post('/api/v1/me/category-rules', async ({ request }) => {
    const body = (await request.json()) as { pattern: string; income: boolean; category_id: number };
    sent.rule = body;
    const category = data.categories.find((c) => c.id === body.category_id)!;
    data.rules.push({ id: nextId++, pattern: body.pattern.toLowerCase(), income: body.income, category_id: body.category_id, category_label: category.name });
    return HttpResponse.json({ message: 'Regel gespeichert', saved: 1 }, { status: 201 });
  }),
  http.delete('/api/v1/me/category-rules/:id', ({ params }) => {
    data.rules = data.rules.filter((r) => r.id !== Number(params.id));
    return HttpResponse.json({ message: 'Regel gelöscht' });
  }),
  // Kategorien mit Buchungen lassen sich nicht löschen (wie auf dem Server)
  http.delete('/api/v1/me/categories/:id', ({ params }) => {
    const id = Number(params.id);
    const ids = [id, ...data.categories.filter((c) => c.parent_id === id).map((c) => c.id)];
    if (data.transactions.some((t) => ids.includes(t.category_id))) {
      return HttpResponse.json({ error: 'Die Kategorie enthält noch Buchungen und kann nicht gelöscht werden' }, { status: 409 });
    }
    data.categories = data.categories.filter((c) => !ids.includes(c.id));
    return HttpResponse.json({ message: 'Kategorie gelöscht' });
  }),
  http.post('/api/v1/me/categories/init-defaults', () => {
    data.categories = [{ id: 40, name: 'Lebenshaltung', type: 'variable_expense', parent_id: null }, { id: 41, name: 'Lebensmittel', type: 'variable_expense', parent_id: 40 }];
    return HttpResponse.json({ message: 'Standardkategorien angelegt' }, { status: 201 });
  }),
  http.post('/api/v1/me/transactions', async ({ request }) => {
    const body = (await request.json()) as Omit<Txn, 'id' | 'is_paused' | 'paused_at' | 'category_name' | 'category_type'>;
    sent.booking = body;
    const category = data.categories.find((c) => c.id === body.category_id)!;
    data.transactions.push({ ...body, id: nextId++, is_paused: false, paused_at: null, category_name: category.name, category_type: category.type });
    return HttpResponse.json({ message: 'Buchung gespeichert' }, { status: 201 });
  }),
  http.post('/api/v1/me/transactions/:id/toggle-pause', ({ params }) => {
    const t = data.transactions.find((x) => x.id === Number(params.id))!;
    t.is_paused = !t.is_paused;
    t.paused_at = t.is_paused ? '2026-10-30' : null;
    return HttpResponse.json({ message: 'ok', is_paused: t.is_paused });
  }),
  http.put('/api/v1/me/transactions/:id', async ({ params, request }) => {
    const body = (await request.json()) as { category_id: number; description: string | null; same_description: boolean };
    sent.bookingChange = body;
    const t = data.transactions.find((x) => x.id === Number(params.id))!;
    const category = data.categories.find((c) => c.id === body.category_id)!;
    Object.assign(t, { category_id: category.id, category_name: category.name, category_type: category.type, description: body.description });
    return HttpResponse.json({ message: 'Buchung geändert', updated: 1 });
  }),
  http.delete('/api/v1/me/transactions/:id', ({ params }) => {
    data.transactions = data.transactions.filter((t) => t.id !== Number(params.id));
    return HttpResponse.json({ message: 'Buchung gelöscht' });
  }),
  http.get('/api/v1/me/asset-transactions', () => HttpResponse.json(data.trades)),
  http.get('/api/v1/me/dividends', () => HttpResponse.json(data.dividends)),
  http.get('/api/v1/me/positions/:id/lots', () => HttpResponse.json({ current_price: 100, lots: data.lots })),
  http.get('/api/v1/me/goals', () => HttpResponse.json(data.goals)),
  http.get('/api/v1/me/calendar', () => HttpResponse.json(data.calendar)),
  http.get('/api/v1/me/trading/search', ({ request }) => {
    const query = new URL(request.url).searchParams.get('query') ?? '';
    return HttpResponse.json({ results: query.toLowerCase().startsWith('app')
      ? [{ symbol: 'AAPL', name: 'Apple Inc.', exchange: 'NASDAQ', type: 'Aktie' }] : [] });
  }),
  http.get('/api/v1/me/trading/chart', ({ request }) => {
    const url = new URL(request.url);
    const symbol = url.searchParams.get('symbol')!;
    const interval = url.searchParams.get('interval') ?? '1d';
    tradingRequests.push(`${symbol} ${interval}`);
    if (symbol === 'LEER') return HttpResponse.json({ error: 'Für LEER gibt es in dieser Zeiteinheit keine Kurse.' }, { status: 404 });
    return HttpResponse.json({ symbol, interval, currency: 'EUR', candles: data.tradingCandles });
  }),
  http.get('/api/v1/me/trading/drawings', ({ request }) => {
    const symbol = new URL(request.url).searchParams.get('symbol');
    return HttpResponse.json(data.drawings.filter((d) => d.symbol === symbol));
  }),
  http.post('/api/v1/me/trading/drawings', async ({ request }) => {
    const body = await request.json() as Omit<Drawing, 'id' | 'alert_direction' | 'alert_triggered_at'>;
    const drawing: Drawing = { ...body, id: 500 + data.drawings.length, alert: !!body.alert, alert_direction: null, alert_triggered_at: null };
    data.drawings.push(drawing);
    return HttpResponse.json(drawing, { status: 201 });
  }),
  http.put('/api/v1/me/trading/drawings/:id', async ({ params, request }) => {
    const body = await request.json() as { alert?: boolean };
    const drawing = data.drawings.find((d) => d.id === Number(params.id))!;
    if (body.alert !== undefined) Object.assign(drawing, { alert: body.alert, alert_direction: body.alert ? 'above' : null, alert_triggered_at: null });
    return HttpResponse.json(drawing);
  }),
  http.get('/api/v1/me/trading/paper', () => HttpResponse.json(data.paper)),
  http.post('/api/v1/me/trading/backtest', async ({ request }) => {
    const body = await request.json() as { symbol: string; strategy: string; params: Record<string, number>; years: number; fee_pct: number };
    sent.backtest = body;
    if (body.symbol === 'LEER') return HttpResponse.json({ error: 'Für LEER gibt es im gewählten Zeitraum zu wenige Kurse.' }, { status: 404 });
    const candles = data.tradingCandles;
    return HttpResponse.json({
      symbol: body.symbol, currency: 'EUR', years: body.years, strategy: body.strategy, params: body.params,
      trades: [{ entry_date: '2026-10-05', entry_price: 105, exit_date: '2026-10-20', exit_price: 120, return_pct: 14.07, days: 15 }],
      open_trade: null,
      curve: candles.map((c, i) => ({ date: c.time, equity: 10000 + i * 20, buy_hold: 10000 + i * 30, invested: i > 4 && i < 20 })),
      candles,
      stats: { start: '2026-10-01', end: '2026-10-30', final_equity: 10580, return_pct: 5.8, buy_hold_return_pct: 8.7, max_drawdown_pct: -4.2,
        buy_hold_max_drawdown_pct: -9.5, trades: 1, win_rate: 100, avg_trade_pct: 14.07, exposure_pct: 50 },
    });
  }),
  http.get('/api/v1/me/trading/screener', ({ request }) => {
    const universe = new URL(request.url).searchParams.get('universe') ?? 'dax';
    return HttpResponse.json({ universe, rows: universe === 'dax' ? data.screener : [], as_of: '2026-10-29', updated_at: '2026-10-29T23:40:00', refreshing: false });
  }),
  http.get('/api/v1/me/trading/paper/quote', ({ request }) => {
    const symbol = new URL(request.url).searchParams.get('symbol')!;
    return HttpResponse.json({ symbol, price: 130, currency: 'EUR', fx_rate: 1, price_eur: 130 });
  }),
  http.post('/api/v1/me/trading/paper/orders', async ({ request }) => {
    const body = await request.json() as OrderInput;
    sent.paperOrder = body;
    const filled = body.order_type === 'market';
    if (filled && body.side === 'buy') {
      data.paper.account.cash -= body.quantity * 130 + 1;
      data.paper.positions.push({ id: 700 + data.paper.positions.length, symbol: body.symbol, name: body.name, currency: 'EUR', quantity: body.quantity,
        avg_price: 130, cost_eur: body.quantity * 130 + 1, price: 130, value_eur: body.quantity * 130, pnl_eur: -1, pnl_pct: -0.1,
        stop_loss: body.stop_loss ?? null, take_profit: body.take_profit ?? null, note: body.note ?? null, opened_at: '2026-11-30T10:00:00' });
    }
    const order = { id: 900, symbol: body.symbol, name: body.name, side: body.side, order_type: body.order_type, quantity: body.quantity,
      trigger_price: body.trigger_price ?? null, stop_loss: body.stop_loss ?? null, take_profit: body.take_profit ?? null, note: body.note ?? null,
      status: filled ? 'filled' : 'open', reason: null, currency: 'EUR', fill_price: filled ? 130 : null, amount_eur: null, fee: 1,
      created_at: '2026-11-30T10:00:00', filled_at: null } as PaperOrder;
    if (!filled) data.paper.open_orders.push(order);
    return HttpResponse.json({ message: 'ok', order }, { status: 201 });
  }),
  http.delete('/api/v1/me/trading/paper/orders/:id', ({ params }) => {
    data.paper.open_orders = data.paper.open_orders.filter((o) => o.id !== Number(params.id));
    return HttpResponse.json({ message: 'Auftrag gestrichen' });
  }),
  http.post('/api/v1/me/trading/paper/reset', async ({ request }) => {
    sent.paperReset = await request.json();
    data.paper.positions = [];
    return HttpResponse.json({ message: 'ok' });
  }),
  http.delete('/api/v1/me/trading/drawings/:id', ({ params }) => {
    data.drawings = data.drawings.filter((d) => d.id !== Number(params.id));
    return HttpResponse.json({ message: 'Zeichnung gelöscht' });
  }),
  http.get('/api/v1/me/assets/:id/chart', ({ params, request }) => {
    const range = new URL(request.url).searchParams.get('range') ?? '1y';
    chartRanges.push(range);
    if (Number(params.id) !== 3) return HttpResponse.json({ error: 'Asset nicht gefunden' }, { status: 404 });
    return HttpResponse.json({ ...data.chart, range, candles: range === '3m' ? data.chart.candles.slice(-3) : data.chart.candles });
  }),
  http.post('/api/v1/me/goals', async ({ request }) => {
    sent.goal = await request.json();
    const body = sent.goal as { name: string; target_amount: number; target_date: string | null; monthly_amount: number | null; start_amount: number | null };
    const balance = (body.start_amount ?? 0) + (body.monthly_amount ?? 0);
    data.goals.goals.push({ id: 90 + data.goals.goals.length, name: body.name, target_amount: body.target_amount,
      target_date: body.target_date, monthly_amount: body.monthly_amount, balance, missing: body.target_amount - balance,
      progress: balance / body.target_amount, reached: false, plan: null });
    return HttpResponse.json({ message: `Sparziel ${body.name} angelegt` }, { status: 201 });
  }),
  http.post('/api/v1/me/goals/:id/entries', async ({ params, request }) => {
    const body = await request.json() as { amount: number };
    sent.goalEntry = { id: Number(params.id), ...body };
    const goal = data.goals.goals.find((g) => g.id === Number(params.id))!;
    goal.balance += body.amount;
    goal.progress = goal.balance / goal.target_amount;
    return HttpResponse.json({ message: `${goal.name}: eingezahlt` }, { status: 201 });
  }),
  http.get('/api/v1/me/price-changes', () => HttpResponse.json(data.priceChanges)),
  http.post('/api/v1/me/price-changes/:action', async ({ params, request }) => {
    const { key } = await request.json() as { key: string };
    if (params.action === 'accept') sent.priceAccept = key; else sent.priceDismiss = key;
    const change = data.priceChanges.find((c) => c.key === key);
    data.priceChanges = data.priceChanges.filter((c) => c.key !== key);
    return HttpResponse.json({ message: params.action === 'accept' ? `${change?.name}: neuer Preis übernommen` : 'Hinweis ausgeblendet' });
  }),
  http.get('/api/v1/me/bank', () => HttpResponse.json({ ...data.bank, review_count: data.bank.review_count })),
  http.get('/api/v1/me/bank/aspsps', () => HttpResponse.json({ configured: true, aspsps: ['Commerzbank', 'HypoVereinsbank', 'ING'] })),
  http.post('/api/v1/me/bank/connect', async ({ request }) => {
    sent.bankConnect = await request.json();
    return HttpResponse.json({ url: '#bank-login' });
  }),
  http.post('/api/v1/me/bank/sync', () => HttpResponse.json({ booked: 3, review: 2, covered: 1, duplicate: 0, balance: 2345.67, errors: [] })),
  http.get('/api/v1/me/bank/review', () => HttpResponse.json({
    columns: [], mapping: {}, rows: data.bankReview, skipped: [], counts: { new: data.bankReview.length, covered: 0, duplicate: 0 },
  })),
  http.post('/api/v1/me/bank/review/commit', async ({ request }) => {
    const body = await request.json() as { book: unknown[]; dismiss: unknown[] };
    sent.bankReview = body;
    data.bankReview = [];
    data.bank = { ...data.bank, review_count: 0 };
    return HttpResponse.json({ message: `${body.book.length} Umsätze übernommen, ${body.dismiss.length} verworfen`,
      created: body.book.length, dismissed: body.dismiss.length }, { status: 201 });
  }),
  http.put('/api/v1/me/tax-settings', async ({ request }) => {
    const { tax_joint } = await request.json() as { tax_joint: boolean };
    const allowance = tax_joint ? 2000 : 1000;
    const s = data.realized.securities;
    data.realized.securities = { ...s, joint: tax_joint, allowance, allowance_left: allowance - s.allowance_used };
    return HttpResponse.json({ tax_joint });
  }),
  http.get('/api/v1/me/realized-gains', ({ request }) => {
    const year = Number(new URL(request.url).searchParams.get('year'));
    return HttpResponse.json(year === data.realized.year ? data.realized
      : { ...data.realized, year, sales: [], securities: { ...data.realized.securities, stock_gains: 0, dividends: 40, taxable: 40, allowance_used: 40, allowance_left: 960 } });
  }),
  http.get('/api/v1/me/insight', () => HttpResponse.json(data.insight)),
  http.post('/api/v1/me/savings-plans/:id/execute', ({ params }) => {
    const plan = data.savingsPlans.find((p) => p.id === Number(params.id));
    if (!plan) return HttpResponse.json({ error: 'Sparplan nicht gefunden' }, { status: 404 });
    plan.is_due = false;
    plan.last_executed = '2026-10-30';
    return HttpResponse.json({ message: 'Sparplan erfolgreich ausgeführt', quantity: 1.98, price: 101 });
  }),

  http.get('/api/v1/me/watchlist', () => HttpResponse.json(data.watchlist)),
  http.post('/api/v1/me/watchlist', async ({ request }) => {
    const { asset_id } = (await request.json()) as { asset_id: number };
    const hit = searchResults.find((r) => (r.asset_id ?? 99) === asset_id)!;
    data.watchlist.push({ asset_id, name: hit.name, symbol: hit.symbol, price_added: 100, current_price: 100, added_at: '30.10.2026', target_price: null, target_direction: null, target_hit: null });
    return HttpResponse.json({ message: 'Zur Watchlist hinzugefügt' }, { status: 201 });
  }),
  http.put('/api/v1/me/watchlist/:id/target', async ({ params, request }) => {
    const { target_price } = (await request.json()) as { target_price: number | null };
    sent.target = target_price;
    const item = data.watchlist.find((w) => w.asset_id === Number(params.id))!;
    item.target_price = target_price;
    item.target_direction = target_price === null ? null : target_price > (item.current_price ?? 0) ? 'above' : 'below';
    item.target_hit = null;
    return HttpResponse.json({ target_price, target_direction: item.target_direction });
  }),
  http.delete('/api/v1/me/watchlist/:id', ({ params }) => {
    data.watchlist = data.watchlist.filter((w) => w.asset_id !== Number(params.id));
    return HttpResponse.json({ message: 'Von der Watchlist entfernt' });
  }),
  http.get('/api/v1/assets/search', () => HttpResponse.json({ results: searchResults })),
  http.post('/api/v1/assets', async ({ request }) => {
    sent.asset = await request.json();
    return HttpResponse.json({ id: 99, name: 'NVIDIA Corp', symbol: 'NVD.DE', asset_type: 'stock' }, { status: 201 });
  }),
  http.get('/api/v1/assets/:id', ({ params }) =>
    HttpResponse.json({ id: Number(params.id), name: 'SAP SE', symbol: 'SAP.DE', asset_type: 'stock', current_price: 221.5 })),
  http.post('/api/v1/me/positions', async ({ request }) => {
    sent.buy = await request.json();
    return HttpResponse.json({ message: 'Position gespeichert' }, { status: 201 });
  }),
  http.post('/api/v1/me/positions/:id/sell', async ({ request, params }) => {
    sent.sell = { asset_id: Number(params.id), ...(await request.json() as object) };
    return HttpResponse.json({ message: 'Verkauf gespeichert' });
  }),
  http.post('/api/v1/me/savings-plans', async ({ request }) => {
    sent.plan = await request.json();
    return HttpResponse.json({ message: 'Sparplan erfolgreich angelegt' }, { status: 201 });
  }),
  http.delete('/api/v1/me/savings-plans/:id', ({ params }) => {
    data.savingsPlans = data.savingsPlans.filter((p) => p.id !== Number(params.id));
    return HttpResponse.json({ message: 'Sparplan gelöscht' });
  }),

  http.get('/api/v1/me/chat/history', () => HttpResponse.json(data.chat)),
  http.delete('/api/v1/me/chat/history', () => {
    const deleted = data.chat.length;
    data.chat = [];
    return HttpResponse.json({ deleted });
  }),
  http.post('/api/v1/me/chat', async ({ request }) => {
    const { message } = (await request.json()) as { message: string };
    sent.chat = message;
    return HttpResponse.json({ reply: `Antwort auf: ${message}` });
  }),
  http.get('/api/v1/me/analyses', () => HttpResponse.json(data.analyses)),
  http.post('/api/v1/me/analyses', () => {
    data.analyses.unshift({ id: 3, total_value: 14000, risk_assessment: 'Neu bewertet.', diversification_score: 6, summary: 'Frische Analyse.', recommendations: ['Weiter so'], created_at: '31.10.2026 09:00' });
    return HttpResponse.json({ disclaimer: 'Keine Anlageberatung' });
  }),

  http.get('/api/v1/me/contracts/suggestions', () => HttpResponse.json(data.contractSuggestions)),
  http.post('/api/v1/me/contracts/suggestions/dismissed', async ({ request }) => {
    const body = (await request.json()) as { keys: string[] };
    sent.dismissed = body;
    data.contractSuggestions = data.contractSuggestions.filter((s) => !(s.keys ?? [s.key]).some((k) => body.keys.includes(k)));
    return HttpResponse.json({ message: 'Vorschlag ausgeblendet' });
  }),
  http.get('/api/v1/me/contracts', () => {
    const yearly = data.contracts.filter((c) => c.status !== 'ended').reduce((sum, c) => sum + c.yearly_cost, 0);
    return HttpResponse.json({ contracts: data.contracts, yearly_total: Math.round(yearly * 100) / 100, monthly_total: Math.round((yearly / 12) * 100) / 100 });
  }),
  http.post('/api/v1/me/contracts', async ({ request }) => {
    const body = (await request.json()) as Omit<Contract, 'id'>;
    sent.contract = body;
    // Ein neuer Vertrag ist im Test immer zum 31.12.2027 kündbar; eine Mindestlaufzeit endet dann
    const saved = contract({ ...body, id: nextId++, cancel_by: '2027-09-30', cancel_effective: '2027-12-31', days_to_cancel: 335, min_term_end: body.min_term_months ? '2027-12-31' : null });
    data.contracts.push(saved);
    return HttpResponse.json({ message: 'Vertrag angelegt', contract: saved }, { status: 201 });
  }),
  http.put('/api/v1/me/contracts/:id', async ({ params, request }) => {
    const body = (await request.json()) as Omit<Contract, 'id'>;
    sent.contract = body;
    const index = data.contracts.findIndex((c) => c.id === Number(params.id));
    data.contracts[index] = contract({ ...data.contracts[index], ...body, id: Number(params.id) });
    return HttpResponse.json({ message: 'Vertrag gespeichert', contract: data.contracts[index] });
  }),
  http.post('/api/v1/me/contracts/:id/cancel', async ({ params, request }) => {
    const { end_date } = (await request.json()) as { end_date: string };
    sent.cancel = { id: Number(params.id), end_date };
    const c = data.contracts.find((x) => x.id === Number(params.id))!;
    Object.assign(c, { status: 'cancelled', cancelled_at: '2026-10-30', end_date, ends_on: end_date, cancel_by: null, cancel_effective: null, days_to_cancel: null });
    return HttpResponse.json({ message: 'Vertrag gekündigt', contract: c });
  }),
  http.delete('/api/v1/me/contracts/:id/cancel', ({ params }) => {
    const c = data.contracts.find((x) => x.id === Number(params.id))!;
    Object.assign(c, { status: 'active', cancelled_at: null, end_date: null, ends_on: null, cancel_by: '2026-11-30', cancel_effective: '2026-12-31', days_to_cancel: 31 });
    return HttpResponse.json({ message: 'Kündigung zurückgenommen', contract: c });
  }),
  http.post('/api/v1/me/contracts/:id/booking', async ({ params, request }) => {
    const body = (await request.json()) as { category_id?: number; transaction_id?: number };
    sent.link = { id: Number(params.id), ...body };
    const c = data.contracts.find((x) => x.id === Number(params.id))!;
    let t = data.transactions.find((x) => x.id === body.transaction_id);
    if (body.category_id !== undefined) {
      const category = data.categories.find((x) => x.id === body.category_id)!;
      t = { id: nextId++, amount: c.monthly_cost, description: c.name, date: '2026-10-01', end_date: c.ends_on, is_recurring: true,
        is_paused: false, paused_at: null, category_id: category.id, category_name: category.name, category_type: category.type };
      data.transactions.push(t);
    }
    c.booking = { id: t!.id, amount: t!.amount, category_name: t!.category_name, end_date: t!.end_date };
    return HttpResponse.json({ message: 'Buchung verknüpft', contract: c });
  }),
  http.delete('/api/v1/me/contracts/:id/booking', ({ params }) => {
    const c = data.contracts.find((x) => x.id === Number(params.id))!;
    c.booking = null;
    return HttpResponse.json({ message: 'Verknüpfung gelöst', contract: c });
  }),
  http.delete('/api/v1/me/contracts/:id', ({ params }) => {
    data.contracts = data.contracts.filter((c) => c.id !== Number(params.id));
    return HttpResponse.json({ message: 'Vertrag gelöscht' });
  }),

  // Kontoimport: Dateien, deren erste Zeile "Tag;Wer;Wie viel" ist, haben unbekannte Spalten
  http.post('/api/v1/me/import/bank/preview', async ({ request }) => {
    const text = await request.text();
    const mapping = new URL(request.url).searchParams.get('mapping');
    sent.mapping = mapping ? JSON.parse(mapping) : undefined;
    if (text.startsWith('Tag;') && !mapping) {
      return HttpResponse.json({ error: 'Die Spalten wurden nicht erkannt. Bitte ordne sie zu.', columns: ['Tag', 'Wer', 'Wie viel'] }, { status: 400 });
    }
    const row = (key: string, date: string, amount: number, counterparty: string, extra: object = {}) => ({
      key, occurrence: 0, line: 2, date, amount, counterparty, purpose: 'Kartenzahlung', description: counterparty,
      status: 'new', covered_by: null, category_id: null, category_source: null, ...extra,
    });
    const rows = [
      row('a', '2026-10-02', -1200, 'Vermieter', { status: 'covered', covered_by: { id: 13, description: 'Miete', amount: 1200 } }),
      row('b', '2026-10-05', -54.9, 'REWE Markt', { category_id: 2, category_source: 'merchant' }),
      row('c', '2026-10-07', -3.2, 'Café Mitte'),
      row('d', '2026-10-08', -4.5, 'Café Mitte'),
      row('e', '2026-10-09', 25, 'Erstattung'),
      row('f', '2026-09-30', -9.99, 'Streaming', { status: 'duplicate' }),
    ];
    return HttpResponse.json({
      columns: ['Buchungsdatum', 'Empfänger', 'Betrag'], mapping: { date: 0, counterparty: 1, amount: 2 }, rows,
      skipped: [{ line: 9, reason: 'kein Umsatz' }], counts: { new: 4, covered: 1, duplicate: 1 },
    });
  }),
  http.post('/api/v1/me/import/bank/pdf/preview', () => HttpResponse.json({
    columns: [], mapping: {}, skipped: [], counts: { new: 2, covered: 0, duplicate: 0 }, note: null, sent_text: 'Kontoauszug [NUMMER]',
    rows: [
      { key: 'p1', occurrence: 0, line: 1, date: '2026-10-05', amount: -54.9, counterparty: 'REWE Markt', purpose: 'Kartenzahlung', description: 'REWE Markt', status: 'new', covered_by: null, category_id: 2 },
      { key: 'p2', occurrence: 0, line: 2, date: '2026-10-07', amount: -3.2, counterparty: 'Café Mitte', purpose: 'Kartenzahlung', description: 'Café Mitte', status: 'new', covered_by: null, category_id: null },
    ],
  })),
  // KI-Vorschlag: Café Mitte -> Kleidung (4), für Erstattung eine neue Unterkategorie unter Einkommen
  http.post('/api/v1/me/import/bank/categorize', async ({ request }) => {
    const { payees } = (await request.json()) as { payees: { name: string; income: boolean }[] };
    sent.payees = payees;
    return HttpResponse.json({
      suggestions: payees.map((p) => ({
        ...p,
        category_id: p.name === 'Café Mitte' ? 4 : null,
        new_category: p.name === 'Erstattung' ? { name: 'Erstattungen', parent_id: 10, parent_name: 'Einkommen' } : null,
      })),
    });
  }),
  http.post('/api/v1/me/import/bank/commit', async ({ request }) => {
    const { rows } = (await request.json()) as { rows: unknown[] };
    sent.bankImport = rows;
    return HttpResponse.json({ message: `${rows.length} Umsätze übernommen`, created: rows.length, skipped: 0 }, { status: 201 });
  }),

  // Depot-Abrechnungen: eine Datei namens "kaputt.pdf" scheitert, alle anderen liefern dieselben zwei Ausführungen
  http.post('/api/v1/me/import/depot/preview', async ({ request }) => {
    const text = await request.text();
    if (text.includes('kaputt')) return HttpResponse.json({ error: 'Die Datei ist kein lesbares PDF.' }, { status: 400 });
    const trade = (key: string, type: string, quantity: number, quote: number, fees: number, status: string) => ({
      key, type, isin: 'IE00B4L5Y983', name: 'ISHS CORE MSCI WORLD', date: '2026-10-01', quantity, quote, fees,
      price: type === 'buy' ? quote + fees / quantity : quote - fees / quantity,
      symbol: 'EUNL.DE', asset_name: 'iShares Core MSCI World', asset_id: 1, status,
    });
    return HttpResponse.json({
      is_trade_statement: true, note: null, sent_text: 'WERTPAPIERABRECHNUNG [NUMMER]',
      rows: [trade('k1', 'buy', 10, 100, 1, 'new'), trade('k2', 'sell', 5, 105, 0, 'duplicate')],
    });
  }),
  // Krypto-CSV: ohne Zuordnung unbekannte Spalten, mit Zuordnung ein Kauf
  http.post('/api/v1/me/import/crypto/preview', ({ request }) => {
    const mapping = new URL(request.url).searchParams.get('mapping');
    if (!mapping) {
      return HttpResponse.json({ error: 'Die Spalten wurden nicht erkannt. Bitte ordne sie zu.', columns: ['Wann', 'Was', 'Coin', 'Stk', 'EUR'] }, { status: 400 });
    }
    sent.cryptoMapping = JSON.parse(mapping);
    return HttpResponse.json({
      columns: ['Wann', 'Was', 'Coin', 'Stk', 'EUR'], skipped: [{ line: 3, reason: 'Einzahlung' }],
      rows: [{ key: 'c1', type: 'buy', isin: 'BTC', name: 'BTC', date: '2026-09-01', quantity: 0.01, quote: 60000, fees: 0, price: 60000,
        symbol: 'BTC-EUR', asset_name: 'BTC EUR', asset_id: null, status: 'new' }],
    });
  }),
  http.post('/api/v1/me/import/depot/commit', async ({ request }) => {
    const { trades } = (await request.json()) as { trades: unknown[] };
    sent.depotImport = trades;
    return HttpResponse.json({ message: `${trades.length} Ausführungen gebucht`, booked: trades.length, skipped: 0 }, { status: 201 });
  }),

  http.get('/api/v1/me/analyst', () => HttpResponse.json({ run_date: null, model: 'gpt-4o-mini', items: [] })),
  http.get('/api/v1/me/analyst/track-record', () => HttpResponse.json({
    benchmark: 'MSCI World', signals: 0, first_result_on: null, by_stance: [],
    horizons: { 30: { evaluated: 0, scored: 0, hits: 0, hit_rate: null, avg_change: null, avg_benchmark: null },
      90: { evaluated: 0, scored: 0, hits: 0, hit_rate: null, avg_change: null, avg_benchmark: null } },
  })),
  // Push ist im Test-Server nicht eingerichtet; die Push-Tests schalten es selbst ein
  http.get('/api/v1/me/push', () => HttpResponse.json({ available: false, public_key: null })),

  http.put('/api/v1/me/settings', async ({ request }) => {
    sent.settings = await request.json();
    return HttpResponse.json({ message: 'Einstellungen gespeichert' });
  }),
  http.post('/api/v1/me/import', async ({ request }) => {
    sent.import = await request.json();
    return HttpResponse.json({
      message: 'Daten importiert',
      imported: { categories: 3, transactions: 12, positions: 2, savings_plans: 1, asset_transactions: 4 },
    }, { status: 201 });
  }),
];

export const server = setupServer(...handlers);
