// Verlauf des Kontowerts im Backtest: Strategie gegen Kaufen und Halten, beide ab 10.000 €.
// Eigene Datei, damit lightweight-charts nur mit dem Reiter lädt.
import { ColorType, LineSeries, createChart, type Time } from 'lightweight-charts';
import { useEffect, useRef } from 'react';

type Props = { curve: { date: string; equity: number; buy_hold: number }[]; theme: string; label: string };

const euro = new Intl.NumberFormat('de-DE', { maximumFractionDigits: 0 });

function token(name: string, fallback: string) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
}

export function EquityChart({ curve, theme, label }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || curve.length === 0) return;
    const chart = createChart(el, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: 'transparent' }, textColor: token('--muted', '#6b7280'), fontFamily: 'inherit', attributionLogo: false },
      grid: { vertLines: { visible: false }, horzLines: { color: token('--rule', '#e5e7eb') } },
      rightPriceScale: { borderVisible: false },
      timeScale: { borderVisible: false },
      localization: { locale: 'de-DE', priceFormatter: (v: number) => `${euro.format(v)} €` },
    });
    const strategy = chart.addSeries(LineSeries, { color: token('--accent', '#1d4a45'), lineWidth: 2, priceLineVisible: false, title: 'Strategie' });
    const hold = chart.addSeries(LineSeries, { color: token('--muted', '#6b7280'), lineWidth: 1, priceLineVisible: false, title: 'Halten' });
    strategy.setData(curve.map((c) => ({ time: c.date as Time, value: c.equity })));
    hold.setData(curve.map((c) => ({ time: c.date as Time, value: c.buy_hold })));
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [curve, theme]);
  return <div ref={ref} className="equity-chart" role="img" aria-label={label} />;
}
