// Kurs-Chart eines Werts: Tageskerzen in Euro mit 50-/200-Tage-Linie und RSI, eigene Käufe und
// Verkäufe, Einschätzungen des Analysten und der nächste Zahlentermin.
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { api } from './client';

export type ChartRange = '3m' | '1y' | '5y';

export type Candle = {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  sma50: number | null;
  sma200: number | null;
  rsi: number | null;
};

export type ChartSignal = {
  date: string;
  stance: string;
  label: string;
  confidence: string;
  reasoning: string;
  price: number;
};

export type AssetChart = {
  asset: { id: number; name: string; symbol: string; asset_type: string | null; currency: string | null };
  range: ChartRange;
  candles: Candle[];
  trades: { date: string; type: 'buy' | 'sell'; price: number }[];
  signals: ChartSignal[];
  next_earnings: string | null;
};

export function useAssetChart(assetId: number, range: ChartRange) {
  return useQuery({
    queryKey: ['asset-chart', assetId, range],
    queryFn: () => api<AssetChart>(`/me/assets/${assetId}/chart?range=${range}`),
    staleTime: 15 * 60 * 1000,
    placeholderData: keepPreviousData,
  });
}
