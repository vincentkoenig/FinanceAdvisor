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
