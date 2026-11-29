// Kerzenchart mit lightweight-charts (TradingView, Apache-2.0). Die Bibliothek steckt nur in dieser
// Datei und kommt damit erst mit der Detailseite. Farben aus den Design-Tokens; beim Wechsel des
// Themas baut sich der Chart neu auf. Oben Kerzen mit 50-/200-Tage-Linie und Markierungen,
// darunter (abschaltbar) der RSI mit den Linien bei 30 und 70.
import {
  CandlestickSeries, ColorType, CrosshairMode, LineSeries, LineStyle, createChart, createSeriesMarkers,
  type SeriesMarker, type Time,
} from 'lightweight-charts';
import { useEffect, useRef } from 'react';
import type { Candle } from '../../api/chart';
import type { Marker } from './model';

type Props = {
  candles: Candle[];
  markers: Marker[];
  show: { sma50: boolean; sma200: boolean; rsi: boolean };
  theme: string;
  label: string;
};

const price = new Intl.NumberFormat('de-DE', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function token(name: string, fallback: string) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
}

export function CandleChart({ candles, markers, show, theme, label }: Props) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const colors = {
      text: token('--muted', '#6b7280'),
      rule: token('--rule', '#e5e7eb'),
      up: token('--positive', '#15803d'),
      down: token('--negative', '#b91c1c'),
      accent: token('--accent', '#1d4a45'),
      sma200: token('--text', '#111827'),
    };
    const chart = createChart(el, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: 'transparent' },
        textColor: colors.text,
        fontFamily: 'inherit',
        attributionLogo: false,
        panes: { separatorColor: colors.rule, enableResize: false },
      },
      grid: { vertLines: { visible: false }, horzLines: { color: colors.rule } },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderVisible: false },
      timeScale: { borderVisible: false, fixLeftEdge: true, fixRightEdge: true },
      localization: { locale: 'de-DE', priceFormatter: (value: number) => price.format(value) },
    });

    const series = chart.addSeries(CandlestickSeries, {
      upColor: colors.up, downColor: colors.down, wickUpColor: colors.up, wickDownColor: colors.down, borderVisible: false,
      priceLineVisible: false,
    });
    series.setData(candles.map((c) => ({ time: c.date as Time, open: c.open, high: c.high, low: c.low, close: c.close })));

    const line = (key: 'sma50' | 'sma200', color: string, width: 1 | 2) => {
      const s = chart.addSeries(LineSeries, {
        color, lineWidth: width, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
      });
      s.setData(candles.filter((c) => c[key] !== null).map((c) => ({ time: c.date as Time, value: c[key]! })));
    };
    if (show.sma50) line('sma50', colors.accent, 1);
    if (show.sma200) line('sma200', colors.sma200, 2);

    const seriesMarkers: SeriesMarker<Time>[] = markers.map((m) => ({
      time: m.date as Time,
      position: m.kind === 'sell' ? 'aboveBar' : 'belowBar',
      shape: m.kind === 'buy' ? 'arrowUp' : m.kind === 'sell' ? 'arrowDown' : 'circle',
      color: m.kind === 'buy' ? colors.up : m.kind === 'sell' ? colors.down : colors.accent,
      text: m.text,
    }));
    createSeriesMarkers(series, seriesMarkers);

    if (show.rsi) {
      const rsi = chart.addSeries(LineSeries, {
        color: colors.accent, lineWidth: 1, priceLineVisible: false, lastValueVisible: true,
        autoscaleInfoProvider: () => ({ priceRange: { minValue: 0, maxValue: 100 } }),
      }, 1);
      rsi.setData(candles.filter((c) => c.rsi !== null).map((c) => ({ time: c.date as Time, value: c.rsi! })));
      for (const level of [30, 70]) {
        rsi.createPriceLine({ price: level, color: colors.text, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title: '' });
      }
      chart.panes()[1]?.setHeight(110);
    }

    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [candles, markers, show.sma50, show.sma200, show.rsi, theme]);

  return <div ref={ref} className="candle-chart" role="img" aria-label={label} />;
}
