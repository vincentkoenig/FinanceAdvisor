// Trading-Bereich zum Üben: Symbolsuche über alle Märkte, Kerzen in jeder Zeiteinheit, Zeichnungen
// mit Kursalarm. Der Chart lädt jede Minute nach.
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { api } from './client';

export type Interval = '1h' | '4h' | '1d' | '1w' | '1mo';
export type TradingCandle = { time: number | string; open: number; high: number; low: number; close: number; volume: number };
export type TradingChart = { symbol: string; interval: Interval; currency: string | null; candles: TradingCandle[] };
export type TradingHit = { symbol: string; name: string; exchange: string | null; type: string };

export type DrawingKind = 'hline' | 'trend' | 'fib' | 'zone';
export type DrawingPoint = { time?: number | string | null; price: number };
export type Drawing = {
  id: number;
  symbol: string;
  kind: DrawingKind;
  points: DrawingPoint[];
  alert: boolean;
  alert_direction: 'above' | 'below' | null;
  alert_triggered_at: string | null;
};

export function useTradingSearch(query: string) {
  const [settled, setSettled] = useState(query.trim());
  useEffect(() => {
    const timer = setTimeout(() => setSettled(query.trim()), 300);
    return () => clearTimeout(timer);
  }, [query]);
  return useQuery({
    queryKey: ['trading', 'search', settled],
    queryFn: () => api<{ results: TradingHit[] }>(`/me/trading/search?query=${encodeURIComponent(settled)}`).then((r) => r.results),
    enabled: settled.length >= 1,
    staleTime: 10 * 60 * 1000,
  });
}

export function useTradingChart(symbol: string, interval: Interval) {
  return useQuery({
    queryKey: ['trading', 'chart', symbol, interval],
    queryFn: () => api<TradingChart>(`/me/trading/chart?symbol=${encodeURIComponent(symbol)}&interval=${interval}`),
    refetchInterval: 60_000,
    placeholderData: keepPreviousData,
    retry: false,
  });
}

const drawingsKey = (symbol: string) => ['trading', 'drawings', symbol];

export function useDrawings(symbol: string) {
  return useQuery({
    queryKey: drawingsKey(symbol),
    queryFn: () => api<Drawing[]>(`/me/trading/drawings?symbol=${encodeURIComponent(symbol)}`),
  });
}

export function useDrawingActions(symbol: string) {
  const client = useQueryClient();
  const refresh = () => client.invalidateQueries({ queryKey: drawingsKey(symbol) });
  return {
    add: useMutation({
      mutationFn: (body: { kind: DrawingKind; points: DrawingPoint[]; alert?: boolean }) =>
        api<Drawing>('/me/trading/drawings', { method: 'POST', body: { symbol, ...body } }),
      onSuccess: refresh,
    }),
    change: useMutation({
      mutationFn: ({ id, ...body }: { id: number; alert?: boolean; points?: DrawingPoint[] }) =>
        api<Drawing>(`/me/trading/drawings/${id}`, { method: 'PUT', body }),
      onSuccess: refresh,
    }),
    remove: useMutation({
      mutationFn: (id: number) => api(`/me/trading/drawings/${id}`, { method: 'DELETE' }),
      onSuccess: refresh,
    }),
  };
}

// ─── Probehandel mit Spielgeld ───

export type PaperOrder = {
  id: number;
  symbol: string;
  name: string;
  side: 'buy' | 'sell';
  order_type: 'market' | 'limit' | 'stop';
  quantity: number;
  trigger_price: number | null;
  stop_loss: number | null;
  take_profit: number | null;
  note: string | null;
  status: 'open' | 'filled' | 'cancelled' | 'rejected';
  reason: string | null;
  currency: string | null;
  fill_price: number | null;
  amount_eur: number | null;
  fee: number | null;
  created_at: string | null;
  filled_at: string | null;
};

export type PaperPosition = {
  id: number;
  symbol: string;
  name: string;
  currency: string | null;
  quantity: number;
  avg_price: number;
  cost_eur: number;
  price: number | null;
  value_eur: number | null;
  pnl_eur: number | null;
  pnl_pct: number | null;
  stop_loss: number | null;
  take_profit: number | null;
  note: string | null;
  opened_at: string | null;
};

export type PaperTrade = {
  id: number;
  symbol: string;
  name: string;
  quantity: number;
  entry_price: number;
  exit_price: number;
  currency: string | null;
  pnl_eur: number;
  pnl_pct: number | null;
  exit_reason: 'manual' | 'limit' | 'stop' | 'stop_loss' | 'take_profit';
  note: string | null;
  opened_at: string | null;
  closed_at: string | null;
};

export type PaperOverview = {
  account: { start_balance: number; cash: number; fee: number; equity: number; pnl_eur: number; pnl_pct: number | null; reset_at: string | null };
  positions: PaperPosition[];
  open_orders: PaperOrder[];
  history: PaperOrder[];
  trades: PaperTrade[];
  stats: { trades: number; win_rate: number | null; avg_win: number | null; avg_loss: number | null; profit_factor: number | null; realized: number };
};

export type PaperQuote = { symbol: string; price: number; currency: string; fx_rate: number; price_eur: number };

export type OrderInput = {
  symbol: string;
  name: string;
  side: 'buy' | 'sell';
  order_type: 'market' | 'limit' | 'stop';
  quantity: number;
  trigger_price?: number | null;
  stop_loss?: number | null;
  take_profit?: number | null;
  note?: string | null;
};

const paperKey = ['trading', 'paper'];

export function usePaper() {
  return useQuery({ queryKey: paperKey, queryFn: () => api<PaperOverview>('/me/trading/paper'), refetchInterval: 60_000 });
}

export function usePaperQuote(symbol: string) {
  return useQuery({
    queryKey: ['trading', 'paper-quote', symbol],
    queryFn: () => api<PaperQuote>(`/me/trading/paper/quote?symbol=${encodeURIComponent(symbol)}`),
    refetchInterval: 60_000,
    retry: false,
  });
}

export function usePaperActions() {
  const client = useQueryClient();
  const refresh = () => client.invalidateQueries({ queryKey: paperKey });
  return {
    order: useMutation({
      mutationFn: (body: OrderInput) => api<{ message: string; order: PaperOrder }>('/me/trading/paper/orders', { method: 'POST', body }),
      onSuccess: refresh,
    }),
    cancel: useMutation({ mutationFn: (id: number) => api(`/me/trading/paper/orders/${id}`, { method: 'DELETE' }), onSuccess: refresh }),
    limits: useMutation({
      mutationFn: ({ id, ...body }: { id: number; stop_loss: number | null; take_profit: number | null }) =>
        api(`/me/trading/paper/positions/${id}`, { method: 'PUT', body }),
      onSuccess: refresh,
    }),
    reset: useMutation({
      mutationFn: (body: { start_balance: number; fee: number }) => api('/me/trading/paper/reset', { method: 'POST', body }),
      onSuccess: refresh,
    }),
  };
}

// ─── Screener ───

export type Universe = 'dax' | 'mdax' | 'sp500' | 'ndx' | 'crypto';
export type ScreenerRow = {
  symbol: string;
  name: string;
  currency: string | null;
  price: number;
  change_1d: number | null;
  change_1m: number | null;
  change_1y: number | null;
  gap_pct: number | null;
  high_52w: number | null;
  low_52w: number | null;
  from_high_pct: number | null;
  from_low_pct: number | null;
  rsi14: number | null;
  sma50: number | null;
  sma200: number | null;
  sma200_rising: boolean | null;
  cross: 'golden' | 'death' | null;
  rel_volume: number | null;
  earnings_date: string | null;
};
export type Screener = { universe: Universe; rows: ScreenerRow[]; as_of: string | null; updated_at: string | null; refreshing: boolean };

export function useScreener(universe: Universe) {
  return useQuery({
    queryKey: ['trading', 'screener', universe],
    queryFn: () => api<Screener>(`/me/trading/screener?universe=${universe}`),
    staleTime: 10 * 60 * 1000,
    refetchInterval: (query) => (query.state.data?.refreshing || (query.state.data && query.state.data.rows.length === 0) ? 30_000 : false),
  });
}

// ─── Strategien testen ───

export type Strategy = 'analyst' | 'cross' | 'rsi' | 'breakout';
export type BacktestTrade = { entry_date: string; entry_price: number; exit_date: string; exit_price: number; return_pct: number; days: number };
export type BacktestResult = {
  symbol: string;
  currency: string | null;
  years: number;
  strategy: Strategy;
  params: Record<string, number>;
  trades: BacktestTrade[];
  open_trade: { entry_date: string; entry_price: number; current_price: number; return_pct: number } | null;
  curve: { date: string; equity: number; buy_hold: number; invested: boolean }[];
  candles: TradingCandle[];
  stats: {
    start: string; end: string; final_equity: number; return_pct: number; buy_hold_return_pct: number;
    max_drawdown_pct: number; buy_hold_max_drawdown_pct: number; trades: number; win_rate: number | null;
    avg_trade_pct: number | null; exposure_pct: number;
  };
};

export function useBacktest() {
  return useMutation({
    mutationFn: (body: { symbol: string; strategy: Strategy; params: Record<string, number>; years: number; fee_pct: number }) =>
      api<BacktestResult>('/me/trading/backtest', { method: 'POST', body }),
  });
}
