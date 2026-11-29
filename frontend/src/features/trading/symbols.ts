// Zuletzt geöffnete Symbole (mit Namen) und die Schnellauswahl im Trading-Bereich. Die Liste liegt nur
// im Browser; sie enthält keine Beträge.

export type SymbolEntry = { symbol: string; name: string };

const KEY = 'fintrack-trading-recent';
const MAX = 8;

export const QUICK: SymbolEntry[] = [
  { symbol: '^GDAXI', name: 'DAX' },
  { symbol: '^GSPC', name: 'S&P 500' },
  { symbol: '^NDX', name: 'Nasdaq 100' },
  { symbol: 'BTC-EUR', name: 'Bitcoin' },
  { symbol: 'ETH-EUR', name: 'Ether' },
  { symbol: 'GC=F', name: 'Gold' },
  { symbol: 'CL=F', name: 'Öl (WTI)' },
  { symbol: 'EURUSD=X', name: 'EUR/USD' },
];

export function recentSymbols(): SymbolEntry[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(KEY) ?? '[]');
    return Array.isArray(parsed) ? parsed.filter((e) => typeof e?.symbol === 'string') : [];
  } catch {
    return [];
  }
}

export function rememberSymbol(symbol: string, name?: string) {
  const known = [...recentSymbols(), ...QUICK].find((e) => e.symbol === symbol);
  const entry = { symbol, name: name || known?.name || symbol };
  localStorage.setItem(KEY, JSON.stringify([entry, ...recentSymbols().filter((e) => e.symbol !== symbol)].slice(0, MAX)));
}

export function symbolName(symbol: string) {
  return [...recentSymbols(), ...QUICK].find((e) => e.symbol === symbol)?.name ?? symbol;
}
