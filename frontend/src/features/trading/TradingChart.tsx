// Chart des Trading-Bereichs (lightweight-charts, Apache-2.0). Kerzen, Indikatoren über den Kerzen
// und in eigenen Bereichen darunter, Zeichnungen (Linie, Zone, Fibonacci als Kurslinien, Trendlinie
// als Linie zwischen zwei Kerzen) und Zusatzlinien, z. B. offene Probehandel-Positionen.
// Ein Klick in den Chart meldet Zeit und Kurs (onPick), damit die Seite Zeichnungen setzen kann.
// Beim Nachladen jede Minute bleibt der gewählte Ausschnitt stehen.
import {
  CandlestickSeries, ColorType, CrosshairMode, HistogramSeries, LineSeries, LineStyle, createChart, createSeriesMarkers,
  type IChartApi, type LogicalRange, type MouseEventParams, type SeriesMarker, type Time,
} from 'lightweight-charts';
import { useEffect, useRef } from 'react';
import type { Drawing, DrawingPoint, TradingCandle } from '../../api/trading';
import { type Line, INDICATORS, fibPrices } from './indicators';

export type ExtraLine = { price: number; title: string; tone: 'pos' | 'neg' | 'accent' | 'muted' };
export type ChartMarker = { time: number | string; text: string; tone: 'pos' | 'neg' | 'accent'; above?: boolean };

type Props = {
  viewKey: string;
  candles: TradingCandle[];
  indicators: string[];
  drawings: Drawing[];
  pending?: DrawingPoint | null;
  extraLines?: ExtraLine[];
  markers?: ChartMarker[];
  theme: string;
  label: string;
  onPick?: (point: DrawingPoint) => void;
  height?: number;
  /** Ganzen Zeitraum zeigen statt der letzten 150 Kerzen (z. B. Backtest) */
  fit?: boolean;
};

const number = new Intl.NumberFormat('de-DE', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const small = new Intl.NumberFormat('de-DE', { maximumSignificantDigits: 4 });
const compact = new Intl.NumberFormat('de-DE', { notation: 'compact', maximumFractionDigits: 1 });

function token(name: string, fallback: string) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
}

/** Kurs aus einem Klick auf eine sinnvolle Stellenzahl: ab 1 zwei Nachkommastellen, darunter vier gültige Ziffern */
export function roundPrice(value: number) {
  if (value >= 1) return Math.round(value * 100) / 100;
  return Number(value.toPrecision(4));
}

/** Zeit aus einem Klick wie in den Daten: Unix-Sekunden oder 'YYYY-MM-DD' */
export function timeKey(time: Time): number | string {
  if (typeof time === 'number' || typeof time === 'string') return time;
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${time.year}-${pad(time.month)}-${pad(time.day)}`;
}

const PANE_HEIGHT = 100;
const NO_LINES: ExtraLine[] = [];
const NO_MARKERS: ChartMarker[] = [];

export function TradingChart({ viewKey, candles, indicators, drawings, pending, extraLines = NO_LINES, markers = NO_MARKERS, theme, label, onPick, height = 440, fit = false }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const pick = useRef(onPick);
  const ranges = useRef(new Map<string, LogicalRange>());
  useEffect(() => { pick.current = onPick; }, [onPick]);

  useEffect(() => {
    const el = ref.current;
    if (!el || candles.length === 0) return;
    const colors = {
      text: token('--text', '#111827'), muted: token('--muted', '#6b7280'), rule: token('--rule', '#e5e7eb'),
      pos: token('--positive', '#15803d'), neg: token('--negative', '#b91c1c'), accent: token('--accent', '#1d4a45'),
      warn: token('--signal', '#b45309'),
    };
    const chart: IChartApi = createChart(el, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: 'transparent' }, textColor: colors.muted, fontFamily: 'inherit',
        attributionLogo: false, panes: { separatorColor: colors.rule, enableResize: false },
      },
      grid: { vertLines: { visible: false }, horzLines: { color: colors.rule } },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderVisible: false },
      timeScale: { borderVisible: false, timeVisible: typeof candles[0].time === 'number', secondsVisible: false },
      localization: { locale: 'de-DE', priceFormatter: (v: number) => (Math.abs(v) >= 1 || v === 0 ? number : small).format(v) },
    });
    const times = candles.map((c) => c.time as Time);
    const series = chart.addSeries(CandlestickSeries, {
      upColor: colors.pos, downColor: colors.neg, wickUpColor: colors.pos, wickDownColor: colors.neg, borderVisible: false,
    });
    series.setData(candles.map((c) => ({ time: c.time as Time, open: c.open, high: c.high, low: c.low, close: c.close })));

    const draw = (line: Line, pane: number) => {
      const color = colors[line.color];
      const points = line.values.flatMap((v, i) => (v === null ? [] : [{ time: times[i], value: v }]));
      if (line.kind === 'histogram') {
        const s = chart.addSeries(HistogramSeries, {
          color, priceLineVisible: false, lastValueVisible: false,
          priceFormat: { type: 'custom', formatter: (v: number) => compact.format(v) },
        }, pane);
        s.setData(points);
        return s;
      }
      const s = chart.addSeries(LineSeries, { color, lineWidth: 1, priceLineVisible: false, lastValueVisible: pane > 0, crosshairMarkerVisible: false }, pane);
      s.setData(points);
      return s;
    };
    let pane = 0;
    for (const indicator of INDICATORS.filter((i) => indicators.includes(i.id))) {
      const lines = indicator.compute(candles);
      const target = indicator.overlay ? 0 : ++pane;
      const drawn = lines.map((line) => draw(line, target));
      for (const level of indicator.levels ?? []) {
        drawn[drawn.length - 1].createPriceLine({ price: level, color: colors.muted, lineWidth: 1, lineStyle: LineStyle.Dotted, axisLabelVisible: false, title: '' });
      }
    }
    // Höhe als Anteil: Der Kursbereich bekommt height, jeder Bereich darunter PANE_HEIGHT. Feste Pixel
    // würde der Chart bei automatischer Größe wieder neu verteilen.
    chart.panes().forEach((p, i) => p.setStretchFactor(i === 0 ? height / PANE_HEIGHT : 1));

    const priceLine = (price: number, color: string, title: string, style = LineStyle.Solid) =>
      series.createPriceLine({ price, color, lineWidth: 1, lineStyle: style, axisLabelVisible: true, title });
    for (const d of drawings) {
      const [a, b] = d.points;
      if (d.kind === 'hline') priceLine(a.price, d.alert && !d.alert_triggered_at ? colors.warn : colors.accent, d.alert ? (d.alert_triggered_at ? 'Alarm ausgelöst' : 'Alarm') : '');
      if (d.kind === 'zone') { priceLine(a.price, colors.accent, 'Zone', LineStyle.Dashed); priceLine(b.price, colors.accent, '', LineStyle.Dashed); }
      if (d.kind === 'fib') {
        for (const { level, price } of fibPrices(a.price, b.price)) priceLine(price, colors.muted, `${(level * 100).toLocaleString('de-DE', { maximumFractionDigits: 1 })} %`, LineStyle.Dotted);
      }
      if (d.kind === 'trend' && a.time != null && b.time != null && a.time !== b.time) {
        const pts = [a, b].sort((x, y) => (x.time! < y.time! ? -1 : 1));
        const s = chart.addSeries(LineSeries, { color: colors.accent, lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
        s.setData(pts.map((p) => ({ time: p.time as Time, value: p.price })));
      }
    }
    for (const extra of extraLines) priceLine(extra.price, colors[extra.tone], extra.title, LineStyle.Dashed);
    if (pending) priceLine(pending.price, colors.warn, 'Punkt 1', LineStyle.Dotted);
    if (markers.length) {
      createSeriesMarkers(series, [...markers].sort((x, y) => (x.time < y.time ? -1 : 1)).map((m): SeriesMarker<Time> => ({
        time: m.time as Time, position: m.above ? 'aboveBar' : 'belowBar', shape: m.above ? 'arrowDown' : 'arrowUp', color: colors[m.tone], text: m.text,
      })));
    }

    const onClick = (param: MouseEventParams) => {
      if (!param.point || param.time === undefined) return;
      const price = series.coordinateToPrice(param.point.y);
      if (price !== null) pick.current?.({ time: timeKey(param.time), price: roundPrice(Number(price)) });
    };
    chart.subscribeClick(onClick);

    const saved = ranges.current.get(viewKey);
    if (saved) chart.timeScale().setVisibleLogicalRange(saved);
    else if (fit) chart.timeScale().fitContent();
    else chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, candles.length - 150), to: candles.length + 3 });
    const remember = (range: LogicalRange | null) => { if (range) ranges.current.set(viewKey, range); };
    chart.timeScale().subscribeVisibleLogicalRangeChange(remember);

    return () => {
      chart.timeScale().unsubscribeVisibleLogicalRangeChange(remember);
      chart.unsubscribeClick(onClick);
      chart.remove();
    };
  }, [viewKey, candles, indicators, drawings, pending, extraLines, markers, theme, height, fit]);

  // Jeder Bereich unter dem Chart (RSI, MACD, ...) bekommt eigene Höhe, der Kursbereich bleibt gleich groß
  const panes = INDICATORS.filter((i) => !i.overlay && indicators.includes(i.id)).length;
  return <div ref={ref} className="trading-chart" style={{ height: height + panes * PANE_HEIGHT }} role="img" aria-label={label} />;
}
