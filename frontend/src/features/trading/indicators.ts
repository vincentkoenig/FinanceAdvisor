// Indikatoren für den Chart-Arbeitsplatz, rein gerechnet aus den Kerzen (getestet in indicators.test.ts).
// Jede Funktion gibt eine Zahl je Kerze zurück, null solange noch nicht genug Kerzen da sind.
// overlay: liegt über den Kerzen; sonst eigener Bereich unter dem Chart.

export type Bar = { time: number | string; open: number; high: number; low: number; close: number; volume: number };
export type Values = (number | null)[];

export function sma(values: number[], period: number): Values {
  const out: Values = [];
  let sum = 0;
  values.forEach((v, i) => {
    sum += v;
    if (i >= period) sum -= values[i - period];
    out.push(i >= period - 1 ? sum / period : null);
  });
  return out;
}

export function ema(values: number[], period: number): Values {
  const out: Values = [];
  const k = 2 / (period + 1);
  let prev: number | null = null;
  values.forEach((v, i) => {
    if (i < period - 1) { out.push(null); return; }
    prev = prev === null ? values.slice(0, period).reduce((a, b) => a + b, 0) / period : v * k + prev * (1 - k);
    out.push(prev);
  });
  return out;
}

function stdev(values: number[], period: number): Values {
  const means = sma(values, period);
  return values.map((_, i) => {
    const mean = means[i];
    if (mean === null) return null;
    const window = values.slice(i - period + 1, i + 1);
    return Math.sqrt(window.reduce((a, v) => a + (v - mean) ** 2, 0) / period);
  });
}

export function bollinger(values: number[], period = 20, width = 2) {
  const mid = sma(values, period);
  const sd = stdev(values, period);
  return {
    upper: mid.map((m, i) => (m === null ? null : m + width * sd[i]!)),
    middle: mid,
    lower: mid.map((m, i) => (m === null ? null : m - width * sd[i]!)),
  };
}

export function donchian(bars: Bar[], period = 20) {
  const upper: Values = [];
  const lower: Values = [];
  bars.forEach((_, i) => {
    if (i < period - 1) { upper.push(null); lower.push(null); return; }
    const window = bars.slice(i - period + 1, i + 1);
    upper.push(Math.max(...window.map((b) => b.high)));
    lower.push(Math.min(...window.map((b) => b.low)));
  });
  return { upper, lower };
}

/** RSI nach Wilder, wie im Backend (analyst/indicators.py) */
export function rsi(values: number[], period = 14): Values {
  const out: Values = values.map(() => null);
  if (values.length <= period) return out;
  let gain = 0;
  let loss = 0;
  for (let i = 1; i <= period; i++) {
    const change = values[i] - values[i - 1];
    gain += Math.max(change, 0);
    loss += Math.max(-change, 0);
  }
  gain /= period;
  loss /= period;
  const value = () => (loss === 0 ? 100 : 100 - 100 / (1 + gain / loss));
  out[period] = value();
  for (let i = period + 1; i < values.length; i++) {
    const change = values[i] - values[i - 1];
    gain = (gain * (period - 1) + Math.max(change, 0)) / period;
    loss = (loss * (period - 1) + Math.max(-change, 0)) / period;
    out[i] = value();
  }
  return out;
}

export function macd(values: number[], fast = 12, slow = 26, signal = 9) {
  const fastE = ema(values, fast);
  const slowE = ema(values, slow);
  const line = values.map((_, i) => (fastE[i] === null || slowE[i] === null ? null : fastE[i]! - slowE[i]!));
  const start = line.findIndex((v) => v !== null);
  const sig: Values = line.map(() => null);
  if (start >= 0) {
    const tail = ema(line.slice(start) as number[], signal);
    tail.forEach((v, i) => { sig[start + i] = v; });
  }
  return { line, signal: sig, histogram: line.map((v, i) => (v === null || sig[i] === null ? null : v - sig[i]!)) };
}

export function stochastic(bars: Bar[], period = 14, smooth = 3) {
  const k: Values = bars.map((bar, i) => {
    if (i < period - 1) return null;
    const window = bars.slice(i - period + 1, i + 1);
    const high = Math.max(...window.map((b) => b.high));
    const low = Math.min(...window.map((b) => b.low));
    return high === low ? 50 : ((bar.close - low) / (high - low)) * 100;
  });
  const start = k.findIndex((v) => v !== null);
  const d: Values = k.map(() => null);
  if (start >= 0) sma(k.slice(start) as number[], smooth).forEach((v, i) => { d[start + i] = v; });
  return { k, d };
}

export function atr(bars: Bar[], period = 14): Values {
  const ranges = bars.map((b, i) => (i === 0 ? b.high - b.low
    : Math.max(b.high - b.low, Math.abs(b.high - bars[i - 1].close), Math.abs(b.low - bars[i - 1].close))));
  const out: Values = bars.map(() => null);
  if (bars.length < period) return out;
  let value = ranges.slice(0, period).reduce((a, b) => a + b, 0) / period;
  out[period - 1] = value;
  for (let i = period; i < bars.length; i++) {
    value = (value * (period - 1) + ranges[i]) / period;
    out[i] = value;
  }
  return out;
}

export function obv(bars: Bar[]): Values {
  let total = 0;
  return bars.map((b, i) => {
    if (i > 0) total += b.close > bars[i - 1].close ? b.volume : b.close < bars[i - 1].close ? -b.volume : 0;
    return total;
  });
}

export function cci(bars: Bar[], period = 20): Values {
  const typical = bars.map((b) => (b.high + b.low + b.close) / 3);
  const means = sma(typical, period);
  return typical.map((t, i) => {
    const mean = means[i];
    if (mean === null) return null;
    const dev = typical.slice(i - period + 1, i + 1).reduce((a, v) => a + Math.abs(v - mean), 0) / period;
    return dev === 0 ? 0 : (t - mean) / (0.015 * dev);
  });
}

export function williamsR(bars: Bar[], period = 14): Values {
  return bars.map((bar, i) => {
    if (i < period - 1) return null;
    const window = bars.slice(i - period + 1, i + 1);
    const high = Math.max(...window.map((b) => b.high));
    const low = Math.min(...window.map((b) => b.low));
    return high === low ? -50 : ((high - bar.close) / (high - low)) * -100;
  });
}

export type Line = { label: string; values: Values; color: 'accent' | 'text' | 'pos' | 'neg' | 'muted' | 'warn'; kind?: 'line' | 'histogram' };
export type Indicator = {
  id: string;
  label: string;
  overlay: boolean;
  /** Waagerechte Hilfslinien im eigenen Bereich, z. B. 30 und 70 beim RSI */
  levels?: number[];
  compute: (bars: Bar[]) => Line[];
};

const closes = (bars: Bar[]) => bars.map((b) => b.close);

export const INDICATORS: Indicator[] = [
  { id: 'sma20', label: 'SMA 20', overlay: true, compute: (b) => [{ label: 'SMA 20', values: sma(closes(b), 20), color: 'warn' }] },
  { id: 'sma50', label: 'SMA 50', overlay: true, compute: (b) => [{ label: 'SMA 50', values: sma(closes(b), 50), color: 'accent' }] },
  { id: 'sma200', label: 'SMA 200', overlay: true, compute: (b) => [{ label: 'SMA 200', values: sma(closes(b), 200), color: 'text' }] },
  { id: 'ema9', label: 'EMA 9', overlay: true, compute: (b) => [{ label: 'EMA 9', values: ema(closes(b), 9), color: 'pos' }] },
  { id: 'ema21', label: 'EMA 21', overlay: true, compute: (b) => [{ label: 'EMA 21', values: ema(closes(b), 21), color: 'neg' }] },
  {
    id: 'bollinger', label: 'Bollinger-Bänder (20, 2)', overlay: true, compute: (b) => {
      const bb = bollinger(closes(b));
      return [{ label: 'BB oben', values: bb.upper, color: 'muted' }, { label: 'BB Mitte', values: bb.middle, color: 'muted' },
        { label: 'BB unten', values: bb.lower, color: 'muted' }];
    },
  },
  {
    id: 'donchian', label: 'Donchian-Kanal (20)', overlay: true, compute: (b) => {
      const dc = donchian(b);
      return [{ label: 'Hoch 20', values: dc.upper, color: 'pos' }, { label: 'Tief 20', values: dc.lower, color: 'neg' }];
    },
  },
  { id: 'volume', label: 'Volumen', overlay: false, compute: (b) => [{ label: 'Volumen', values: b.map((x) => x.volume), color: 'muted', kind: 'histogram' }] },
  { id: 'rsi', label: 'RSI 14', overlay: false, levels: [30, 70], compute: (b) => [{ label: 'RSI', values: rsi(closes(b)), color: 'accent' }] },
  {
    id: 'macd', label: 'MACD (12, 26, 9)', overlay: false, levels: [0], compute: (b) => {
      const m = macd(closes(b));
      return [{ label: 'Histogramm', values: m.histogram, color: 'muted', kind: 'histogram' },
        { label: 'MACD', values: m.line, color: 'accent' }, { label: 'Signal', values: m.signal, color: 'warn' }];
    },
  },
  {
    id: 'stoch', label: 'Stochastik (14, 3)', overlay: false, levels: [20, 80], compute: (b) => {
      const s = stochastic(b);
      return [{ label: '%K', values: s.k, color: 'accent' }, { label: '%D', values: s.d, color: 'warn' }];
    },
  },
  { id: 'atr', label: 'ATR 14', overlay: false, compute: (b) => [{ label: 'ATR', values: atr(b), color: 'accent' }] },
  { id: 'obv', label: 'On-Balance-Volumen', overlay: false, compute: (b) => [{ label: 'OBV', values: obv(b), color: 'accent' }] },
  { id: 'cci', label: 'CCI 20', overlay: false, levels: [-100, 100], compute: (b) => [{ label: 'CCI', values: cci(b), color: 'accent' }] },
  { id: 'williams', label: 'Williams %R 14', overlay: false, levels: [-80, -20], compute: (b) => [{ label: '%R', values: williamsR(b), color: 'accent' }] },
];

/** Fibonacci-Stufen zwischen zwei Kursen (0 = erster Punkt, 1 = zweiter) */
export const FIB_LEVELS = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];
export function fibPrices(from: number, to: number) {
  return FIB_LEVELS.map((level) => ({ level, price: to - (to - from) * level }));
}
