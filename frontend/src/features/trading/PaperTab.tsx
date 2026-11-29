// Probehandel mit Spielgeld: Konto, Chart mit Ordermaske, Positionen mit Stop-Loss und Kursziel,
// wartende Aufträge, Journal und Auswertung. Alles Übung: nichts davon berührt das echte Depot, und die
// Beträge sind Spielgeld (deshalb auch beim Ausblenden der Beträge sichtbar).
import { useMemo, useState, type FormEvent } from 'react';
import { type OrderInput, type PaperOverview, type PaperPosition, usePaper, usePaperActions, usePaperQuote } from '../../api/trading';
import { Dialog } from '../../components/Dialog';
import { Actions, Field, type Errors, describe } from '../../components/form';
import { Loaded } from '../../components/Loaded';
import { useToast } from '../../components/Toast';
import { dayShort, eur, parseAmount, pct, tone } from '../../lib/format';
import { ChartWorkspace, fmt } from './ChartWorkspace';
import { symbolName } from './symbols';
import type { ExtraLine } from './TradingChart';

const REASONS = { manual: 'Verkauf', limit: 'Limit', stop: 'Stop', stop_loss: 'Stop-Loss', take_profit: 'Kursziel' } as const;
const TYPES = { market: 'Sofort', limit: 'Limit', stop: 'Stop' } as const;

function amount(text: string) {
  const value = parseAmount(text);
  return value === null || Number.isNaN(value) ? null : value;
}

export function PaperTab({ symbol, onSymbol }: { symbol: string; onSymbol: (symbol: string, name?: string) => void }) {
  const paper = usePaper();
  const data = paper.data;

  const extraLines = useMemo<ExtraLine[]>(() => {
    if (!data) return [];
    const lines: ExtraLine[] = [];
    for (const p of data.positions.filter((x) => x.symbol === symbol)) {
      lines.push({ price: p.avg_price, title: `Einstand ${p.quantity.toLocaleString('de-DE')} St.`, tone: 'accent' });
      if (p.stop_loss) lines.push({ price: p.stop_loss, title: 'Stop-Loss', tone: 'neg' });
      if (p.take_profit) lines.push({ price: p.take_profit, title: 'Kursziel', tone: 'pos' });
    }
    for (const o of data.open_orders.filter((x) => x.symbol === symbol && x.trigger_price)) {
      lines.push({ price: o.trigger_price!, title: `${TYPES[o.order_type]}-${o.side === 'buy' ? 'Kauf' : 'Verkauf'}`, tone: 'muted' });
    }
    return lines;
  }, [data, symbol]);

  return (
    <div className="workspace">
      <Loaded queries={[paper]} shape="figure">
        {() => <AccountPanel data={data!} />}
      </Loaded>
      <ChartWorkspace symbol={symbol} onSymbol={onSymbol} extraLines={extraLines}
        aside={data && <OrderTicket key={symbol} symbol={symbol} position={data.positions.find((p) => p.symbol === symbol)} fee={data.account.fee} />} />
      {data && (
        <>
          <Positions data={data} onSymbol={onSymbol} />
          <OpenOrders data={data} />
          <Journal data={data} />
        </>
      )}
    </div>
  );
}

function AccountPanel({ data }: { data: PaperOverview }) {
  const [resetting, setResetting] = useState(false);
  const { account, stats } = data;
  const invested = data.positions.reduce((sum, p) => sum + (p.value_eur ?? p.cost_eur), 0);
  return (
    <section className="panel" aria-labelledby="h-paper">
      <div className="panel-head">
        <h2 id="h-paper">Spielgeld-Konto</h2>
        <button className="btn btn-sm" onClick={() => setResetting(true)}>Neu starten</button>
      </div>
      <div className="strip paper-strip">
        <div><div className="kpi-label">Kontowert</div><div className="kpi-value">{eur(account.equity)}</div>
          <div className="kpi-sub">Start {eur(account.start_balance, { digits: 0 })}</div></div>
        <div><div className="kpi-label">Seit Start</div><div className={`kpi-value ${tone(account.pnl_eur)}`}>{eur(account.pnl_eur, { sign: true })}</div>
          <div className="kpi-sub">{account.pnl_pct === null ? '–' : pct(account.pnl_pct)}</div></div>
        <div><div className="kpi-label">Frei</div><div className="kpi-value">{eur(account.cash)}</div>
          <div className="kpi-sub">investiert {eur(invested)}</div></div>
        <div><div className="kpi-label">Trefferquote</div><div className="kpi-value">{stats.win_rate === null ? '–' : `${stats.win_rate.toLocaleString('de-DE')} %`}</div>
          <div className="kpi-sub">{stats.trades} abgeschlossene Trades</div></div>
      </div>
      {resetting && <ResetDialog onClose={() => setResetting(false)} start={account.start_balance} fee={account.fee} />}
    </section>
  );
}

function OrderTicket({ symbol, position, fee }: { symbol: string; position?: PaperPosition; fee: number }) {
  const quote = usePaperQuote(symbol);
  const actions = usePaperActions();
  const notify = useToast();
  const [side, setSide] = useState<'buy' | 'sell'>('buy');
  const [type, setType] = useState<OrderInput['order_type']>('market');
  const [quantity, setQuantity] = useState('');
  const [trigger, setTrigger] = useState('');
  const [stopLoss, setStopLoss] = useState('');
  const [takeProfit, setTakeProfit] = useState('');
  const [note, setNote] = useState('');
  const [errors, setErrors] = useState<Errors>({});
  const qty = amount(quantity);
  const estimate = qty && quote.data ? qty * (type === 'market' ? quote.data.price : amount(trigger) ?? quote.data.price) * quote.data.fx_rate : null;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const found: Errors = {};
    if (!qty || qty <= 0) found.quantity = 'Bitte eine Stückzahl größer 0 eingeben.';
    if (side === 'sell' && qty && position && qty > position.quantity + 1e-9) found.quantity = `Im Spielgeld-Depot liegen ${position.quantity.toLocaleString('de-DE')} Stück.`;
    if (type !== 'market' && !amount(trigger)) found.trigger = 'Bitte einen Kurs eingeben.';
    setErrors(found);
    if (Object.keys(found).length) return;
    actions.order.mutate({
      symbol, name: symbolName(symbol), side, order_type: type, quantity: qty!,
      trigger_price: type === 'market' ? null : amount(trigger),
      stop_loss: side === 'buy' ? amount(stopLoss) : null, take_profit: side === 'buy' ? amount(takeProfit) : null,
      note: note.trim() || null,
    }, {
      onSuccess: (r) => {
        const word = side === 'buy' ? 'Kauf' : 'Verkauf';
        notify(r.order.status === 'filled' ? `${word} ausgeführt: ${qty!.toLocaleString('de-DE')} × ${symbolName(symbol)} zu ${fmt(r.order.fill_price!)}`
          : `${TYPES[type]}-${word} wartet bei ${fmt(r.order.trigger_price!)}`);
        setQuantity(''); setNote(''); setStopLoss(''); setTakeProfit(''); setErrors({});
      },
      onError: (error) => setErrors({ form: error.message }),
    });
  };

  return (
    <form className="ticket" onSubmit={submit} noValidate aria-labelledby="h-ticket">
      <h3 id="h-ticket" className="ticket-title">Auftrag mit Spielgeld</h3>
      <div className="segmented full-seg" role="group" aria-label="Richtung">
        <button type="button" aria-pressed={side === 'buy'} onClick={() => setSide('buy')}>Kauf</button>
        <button type="button" aria-pressed={side === 'sell'} onClick={() => setSide('sell')} disabled={!position}>Verkauf</button>
      </div>
      <div className="segmented full-seg" role="group" aria-label="Auftragsart">
        {(Object.keys(TYPES) as OrderInput['order_type'][]).map((t) => (
          <button key={t} type="button" aria-pressed={type === t} onClick={() => setType(t)}>{TYPES[t]}</button>
        ))}
      </div>
      <p className="hint">
        {quote.data ? <>Kurs {fmt(quote.data.price)} {quote.data.currency}{quote.data.currency !== 'EUR' && <> = {eur(quote.data.price_eur)}</>}</>
          : quote.isError ? 'Kein aktueller Kurs.' : 'Kurs lädt …'}
        {position && <> · im Depot {position.quantity.toLocaleString('de-DE')} St.</>}
      </p>
      <Field id="t-qty" label="Stück" error={errors.quantity}>
        <input className="input num" id="t-qty" inputMode="decimal" value={quantity} onChange={(e) => setQuantity(e.target.value)} {...describe('t-qty', errors.quantity)} />
      </Field>
      {type !== 'market' && (
        <Field id="t-trigger" label={type === 'limit' ? `Limit (${side === 'buy' ? 'höchstens' : 'mindestens'})` : `Stop (${side === 'buy' ? 'ab Anstieg auf' : 'ab Fall auf'})`} error={errors.trigger}>
          <input className="input num" id="t-trigger" inputMode="decimal" value={trigger} onChange={(e) => setTrigger(e.target.value)} {...describe('t-trigger', errors.trigger)} />
        </Field>
      )}
      {side === 'buy' && (
        <div className="form-grid">
          <Field id="t-sl" label="Stop-Loss">
            <input className="input num" id="t-sl" inputMode="decimal" value={stopLoss} onChange={(e) => setStopLoss(e.target.value)} />
          </Field>
          <Field id="t-tp" label="Kursziel">
            <input className="input num" id="t-tp" inputMode="decimal" value={takeProfit} onChange={(e) => setTakeProfit(e.target.value)} />
          </Field>
        </div>
      )}
      <Field id="t-note" label={side === 'buy' ? 'Warum kaufe ich? (Journal)' : 'Notiz'}>
        <input className="input" id="t-note" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
      {estimate !== null && <p className="hint">ca. {eur(estimate)} {side === 'buy' ? '+' : '−'} {eur(fee)} Gebühr</p>}
      {errors.form && <p className="err" role="alert">{errors.form}</p>}
      <button type="submit" className="btn btn-primary" disabled={actions.order.isPending}>
        {actions.order.isPending ? 'Sendet …' : side === 'buy' ? 'Kaufen' : 'Verkaufen'}
      </button>
    </form>
  );
}

function Positions({ data, onSymbol }: { data: PaperOverview; onSymbol: (symbol: string, name?: string) => void }) {
  const [editing, setEditing] = useState<PaperPosition | null>(null);
  const actions = usePaperActions();
  const notify = useToast();
  const sellAll = (p: PaperPosition) => actions.order.mutate({ symbol: p.symbol, name: p.name, side: 'sell', order_type: 'market', quantity: p.quantity }, {
    onSuccess: () => notify(`${p.name} verkauft`),
    onError: (error) => notify(error.message, { error: true }),
  });
  return (
    <section className="panel" aria-labelledby="h-paper-pos">
      <div className="panel-head"><h2 id="h-paper-pos">Positionen</h2></div>
      {data.positions.length === 0
        ? <p className="empty-line">Noch keine Positionen. Wähle oben einen Wert und kaufe mit Spielgeld.</p>
        : (
          <div className="rows">
            {data.positions.map((p) => (
              <div className="row paper-row" key={p.id}>
                <button className="grow plain-btn left" onClick={() => onSymbol(p.symbol, p.name)}>
                  <span className="trunc">{p.name}</span>
                  <span className="sub-line">
                    {p.quantity.toLocaleString('de-DE')} St. · Einstand {fmt(p.avg_price)} · jetzt {p.price === null ? '–' : fmt(p.price)} {p.currency ?? ''}
                    {(p.stop_loss || p.take_profit) && ` · SL ${p.stop_loss ? fmt(p.stop_loss) : '–'} / Ziel ${p.take_profit ? fmt(p.take_profit) : '–'}`}
                  </span>
                </button>
                <div className="end">
                  <span className={`block ${tone(p.pnl_eur ?? 0)}`}>{p.pnl_eur === null ? '–' : eur(p.pnl_eur, { sign: true })}</span>
                  <span className="sub-line">{p.pnl_pct === null ? '' : pct(p.pnl_pct)}</span>
                </div>
                <button className="btn btn-sm" onClick={() => setEditing(p)}>SL/Ziel</button>
                <button className="btn btn-sm" onClick={() => sellAll(p)} disabled={actions.order.isPending}>Verkaufen</button>
              </div>
            ))}
          </div>
        )}
      {editing && <LimitsDialog position={editing} onClose={() => setEditing(null)} />}
    </section>
  );
}

function OpenOrders({ data }: { data: PaperOverview }) {
  const actions = usePaperActions();
  if (data.open_orders.length === 0) return null;
  return (
    <section className="panel" aria-labelledby="h-paper-orders">
      <div className="panel-head"><h2 id="h-paper-orders">Wartende Aufträge</h2></div>
      <div className="rows">
        {data.open_orders.map((o) => (
          <div className="row" key={o.id}>
            <div className="grow">
              <span className="trunc">{TYPES[o.order_type]}-{o.side === 'buy' ? 'Kauf' : 'Verkauf'} {o.name}</span>
              <span className="sub-line">{o.quantity.toLocaleString('de-DE')} St. bei {fmt(o.trigger_price!)} · seit {o.created_at ? dayShort(o.created_at) : '–'}</span>
            </div>
            <button className="btn btn-sm" onClick={() => actions.cancel.mutate(o.id)} disabled={actions.cancel.isPending}>Streichen</button>
          </div>
        ))}
      </div>
      <p className="hint">Wartende Aufträge, Stop-Loss und Kursziele prüft FinTrack alle 15 Minuten, auch nachts.</p>
    </section>
  );
}

function Journal({ data }: { data: PaperOverview }) {
  const { stats } = data;
  return (
    <section className="panel" aria-labelledby="h-journal">
      <div className="panel-head"><h2 id="h-journal">Journal und Auswertung</h2></div>
      {data.trades.length === 0
        ? <p className="empty-line">Abgeschlossene Trades erscheinen hier mit deiner Begründung, Gewinn oder Verlust und dem Grund des Verkaufs.</p>
        : (
          <>
            <div className="strip paper-strip">
              <div><div className="kpi-label">Ergebnis</div><div className={`kpi-value ${tone(stats.realized)}`}>{eur(stats.realized, { sign: true })}</div></div>
              <div><div className="kpi-label">Ø Gewinn</div><div className="kpi-value pos">{stats.avg_win === null ? '–' : eur(stats.avg_win)}</div></div>
              <div><div className="kpi-label">Ø Verlust</div><div className="kpi-value neg">{stats.avg_loss === null ? '–' : eur(stats.avg_loss)}</div></div>
              <div><div className="kpi-label">Profitfaktor</div><div className="kpi-value">{stats.profit_factor === null ? '–' : stats.profit_factor.toLocaleString('de-DE')}</div>
                <div className="kpi-sub">Gewinne geteilt durch Verluste</div></div>
            </div>
            <div className="rows">
              {data.trades.map((t) => (
                <div className="row signal-row" key={t.id}>
                  <div className="grow">
                    <span className="trunc">{t.name}</span>
                    <span className="sub-line">
                      {t.quantity.toLocaleString('de-DE')} St. · {fmt(t.entry_price)} → {fmt(t.exit_price)} {t.currency ?? ''} · {REASONS[t.exit_reason]}
                      {t.closed_at && ` · ${dayShort(t.closed_at)}`}
                    </span>
                    {t.note && <p className="signal-text">„{t.note}“</p>}
                  </div>
                  <div className="end">
                    <span className={`block ${tone(t.pnl_eur)}`}>{eur(t.pnl_eur, { sign: true })}</span>
                    <span className="sub-line">{t.pnl_pct === null ? '' : pct(t.pnl_pct)}</span>
                  </div>
                </div>
              ))}
            </div>
          </>
        )}
    </section>
  );
}

function LimitsDialog({ position, onClose }: { position: PaperPosition; onClose: () => void }) {
  const actions = usePaperActions();
  const notify = useToast();
  const [stopLoss, setStopLoss] = useState(position.stop_loss ? String(position.stop_loss).replace('.', ',') : '');
  const [takeProfit, setTakeProfit] = useState(position.take_profit ? String(position.take_profit).replace('.', ',') : '');
  const [error, setError] = useState('');
  const submit = (event: FormEvent) => {
    event.preventDefault();
    actions.limits.mutate({ id: position.id, stop_loss: amount(stopLoss), take_profit: amount(takeProfit) }, {
      onSuccess: () => { notify('Stop-Loss und Kursziel gespeichert'); onClose(); },
      onError: (e) => setError(e.message),
    });
  };
  return (
    <Dialog title={`${position.name}: Stop-Loss und Kursziel`} onClose={onClose} busy={actions.limits.isPending}>
      <form className="dialog-form" onSubmit={submit} noValidate>
        <p className="hint">Einstand {fmt(position.avg_price)} {position.currency ?? ''}. Leer lassen, um ohne zu handeln.</p>
        <div className="form-grid">
          <Field id="l-sl" label="Stop-Loss"><input className="input num" id="l-sl" inputMode="decimal" value={stopLoss} onChange={(e) => setStopLoss(e.target.value)} /></Field>
          <Field id="l-tp" label="Kursziel"><input className="input num" id="l-tp" inputMode="decimal" value={takeProfit} onChange={(e) => setTakeProfit(e.target.value)} /></Field>
        </div>
        <Actions onCancel={onClose} busy={actions.limits.isPending} label="Speichern" busyLabel="Speichert …" error={error} />
      </form>
    </Dialog>
  );
}

function ResetDialog({ onClose, start, fee }: { onClose: () => void; start: number; fee: number }) {
  const actions = usePaperActions();
  const notify = useToast();
  const [balance, setBalance] = useState(String(start).replace('.', ','));
  const [orderFee, setOrderFee] = useState(String(fee).replace('.', ','));
  const [error, setError] = useState('');
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const b = amount(balance);
    const f = amount(orderFee);
    if (!b || b < 100) { setError('Bitte mindestens 100 € Spielgeld.'); return; }
    if (f === null || f < 0) { setError('Bitte eine Gebühr ab 0 € eingeben.'); return; }
    actions.reset.mutate({ start_balance: b, fee: f }, {
      onSuccess: () => { notify('Spielgeld-Konto neu gestartet'); onClose(); },
      onError: (e) => setError(e.message),
    });
  };
  return (
    <Dialog title="Spielgeld-Konto neu starten" onClose={onClose} busy={actions.reset.isPending}>
      <form className="dialog-form" onSubmit={submit} noValidate>
        <p className="hint">Alle Positionen, Aufträge und das Journal des Probehandels werden gelöscht. Dein echtes Depot bleibt unberührt.</p>
        <div className="form-grid">
          <Field id="r-balance" label="Spielgeld in €"><input className="input num" id="r-balance" inputMode="decimal" value={balance} onChange={(e) => setBalance(e.target.value)} /></Field>
          <Field id="r-fee" label="Gebühr je Auftrag in €"><input className="input num" id="r-fee" inputMode="decimal" value={orderFee} onChange={(e) => setOrderFee(e.target.value)} /></Field>
        </div>
        <Actions onCancel={onClose} busy={actions.reset.isPending} label="Neu starten" busyLabel="Startet …" error={error} />
      </form>
    </Dialog>
  );
}
