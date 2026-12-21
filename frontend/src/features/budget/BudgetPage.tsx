// Haushaltsbuch. Frage der Seite: Wie viel bleibt diesen Monat übrig?
// Oben die Bilanz des Monats (Einnahmen − Ausgaben = übrig) mit dem Monatsfluss, daneben Ausgaben oder
// Einnahmen nach Kategorie (umschaltbar),
// darunter alle Buchungen des Monats. Mit den Pfeilen geht es in andere Monate.
import { useState } from 'react';
import { Link } from 'react-router';
import { useBank } from '../../api/bank';
import { type Category, useCategories, useMonthBookings, usePayeeReview, useTogglePause } from '../../api/budget';
import { type Booking, useBudgetSummary, useSavingsPlans } from '../../api/overview';
import { CountUp } from '../../components/CountUp';
import { Icon } from '../../components/Icon';
import { Loaded } from '../../components/Loaded';
import { MonthFlow } from '../../components/MonthFlow';
import { useToast } from '../../components/Toast';
import { dayShort, isoDay, monthKey, parseDay } from '../../lib/format';
import { useMoney } from '../../lib/privacy';
import { monthFlow, signedAmount } from '../home/model';
import { PriceChanges } from '../contracts/PriceChanges';
import { BalancesDialog } from './BalancesDialog';
import { MonthRuleDialog } from './MonthRuleDialog';
import { GoalsSection } from './Goals';
import { NamesDialog } from './NamesDialog';
import { AddBookingDialog, DeleteBookingDialog, EditBookingDialog } from './dialogs';
import {
  asSummary, byCategory, counts, dayInMonth, daysForAverage, mainCategory, monthStart, monthTotals, sortBookings,
} from './model';
import '../../components/table.css';
import './budget.css';

const monthLabel = (month: Date) => month.toLocaleDateString('de-DE', { month: 'long', year: 'numeric' });
const monthOnly = (month: Date) => month.toLocaleDateString('de-DE', { month: 'long' });
const dayMonth = (iso: string) => parseDay(iso).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit' });

type Open = { type: 'add' } | { type: 'rule' } | { type: 'balances' } | { type: 'names' } | { type: 'edit'; booking: Booking } | { type: 'delete'; booking: Booking } | null;

export function BudgetPage() {
  const { eur } = useMoney();
  const today = new Date();
  const [offset, setOffset] = useState(0);
  const month = monthStart(today, offset);
  const key = monthKey(month);
  const current = offset === 0;
  const bookings = useMonthBookings(key);
  const categories = useCategories();
  const summary = useBudgetSummary();
  const plans = useSavingsPlans();
  const bank = useBank();
  const unsure = usePayeeReview().data?.length ?? 0;
  const waiting = bank.data?.review_count ?? 0;
  const [open, setOpen] = useState<Open>(null);
  const [kind, setKind] = useState<'expense' | 'income'>('expense');

  const totals = bookings.data ? monthTotals(bookings.data, month) : null;
  // Neue Buchungen im laufenden Monat auf heute, sonst auf den Ersten des gezeigten Monats
  const defaultDate = current ? isoDay(today) : isoDay(month);

  const switcher = (
    <div className="month-switch" role="group" aria-label="Monat">
      <button className="icon-btn" onClick={() => setOffset((o) => o - 1)} aria-label="Vorheriger Monat"><Icon name="left" size={16} /></button>
      <span aria-live="polite">{monthLabel(month)}</span>
      <button className="icon-btn" onClick={() => setOffset((o) => o + 1)} aria-label="Nächster Monat"><Icon name="right" size={16} /></button>
    </div>
  );

  return (
    <>
      <div className="title-row">
        <div className="text">
          <h1>Haushaltsbuch</h1>
        </div>
        <div className="actions">
          {switcher}
          <Link to="/budget/import" className="btn"><Icon name="upload" size={16} />Importieren</Link>
          <button className="btn btn-primary" onClick={() => setOpen({ type: 'add' })}><Icon name="plus" size={16} />Buchung</button>
        </div>
      </div>

      {waiting > 0 && (
        <div className="bank-waiting" role="status">
          <span><Icon name="refresh" size={16} />{waiting === 1 ? '1 Umsatz vom Bankabruf wartet' : `${waiting} Umsätze vom Bankabruf warten`} auf deine Prüfung</span>
          <Link to="/budget/import?source=bank" className="btn btn-sm btn-primary">Prüfen</Link>
        </div>
      )}

      <PriceChanges only="booking" />

      <div className="grid grid-3">
        <section className="panel hero span-2" aria-labelledby="h-left">
          <div className="hero-bar">
            <h2 className="lead-label" id="h-left">{current ? `${monthOnly(month)} bisher` : `Bilanz ${monthLabel(month)}`}</h2>
            <button className="btn btn-sm" onClick={() => setOpen({ type: 'balances' })}><Icon name="wallet" size={16} />Kontostände</button>
          </div>
          <Loaded queries={[bookings]} shape="figure">
            {() => (
              <>
                <div className={`lead-figure${totals!.left < 0 ? ' neg' : ''}`}><CountUp value={totals!.left} format={eur} /></div>
                <p className="lead-equation num">
                  Einnahmen {eur(totals!.income)} − Ausgaben {eur(totals!.fixed + totals!.variable)}
                </p>
                {current && totals!.income === 0 && totals!.left < 0 && (
                  <p className="lead-sub">Für {monthOnly(month)} sind noch keine Einnahmen gebucht, darum steht hier ein Minus.</p>
                )}
                <p className="lead-sub num">
                  {!summary.data ? 'Cash-Bestand lädt …'
                    : summary.data.cash_balance === null ? 'Kontostand noch nicht eingetragen'
                      : <>Cash-Bestand insgesamt {eur(summary.data.cash_balance)}</>}
                </p>
                {summary.data?.income_from_day !== undefined && (
                  <p className="lead-sub">
                    {summary.data.income_from_day
                      ? <>Einnahmen ab dem {summary.data.income_from_day}. zählen zum nächsten Monat · </>
                      : <>Einnahmen zählen in ihrem Kalendermonat · </>}
                    <button type="button" className="link lead-link" onClick={() => setOpen({ type: 'rule' })}>Ändern</button>
                  </p>
                )}
                <div className="hero-flow">
                  {/* Sparpläne kennen nur ihre letzte Ausführung, darum zählen sie nur im laufenden Monat */}
                  <MonthFlow flow={monthFlow(asSummary(totals!, 0), current ? plans.data ?? [] : [], month)} />
                </div>
              </>
            )}
          </Loaded>
        </section>

        <section className="panel" aria-labelledby="h-cat">
          <div className="panel-head"><h2 id="h-cat">{kind === 'expense' ? 'Ausgaben' : 'Einnahmen'} nach Kategorie</h2></div>
          <div className="segmented kind-switch" role="group" aria-label="Ausgaben oder Einnahmen">
            <button type="button" aria-pressed={kind === 'expense'} onClick={() => setKind('expense')}>Ausgaben</button>
            <button type="button" aria-pressed={kind === 'income'} onClick={() => setKind('income')}>Einnahmen</button>
          </div>
          <Loaded queries={[bookings, categories]}>
            {() => {
              const rows = byCategory(bookings.data!, categories.data!, month, kind);
              if (rows.length === 0) return <p className="empty-line">Keine {kind === 'expense' ? 'Ausgaben' : 'Einnahmen'} im {monthOnly(month)}.</p>;
              const spent = totals!.fixed + totals!.variable;
              const max = rows[0].value;
              return (
                <>
                  <ol className="bar-list num">
                    {rows.map((r, i) => (
                      <li key={r.label}>
                        <span className="trunc">{r.label}</span>
                        <span className="strong">{eur(r.value)}</span>
                        <span className="bar" style={{ width: `${(r.value / max) * 100}%`, background: i === 0 ? (kind === 'income' ? 'var(--positive)' : 'var(--accent)') : 'var(--chart-muted)' }} />
                      </li>
                    ))}
                  </ol>
                  {kind === 'expense'
                    ? (
                      <>
                        <div className="row total-row"><span className="grow">Ausgaben gesamt</span><span className="end strong">{eur(spent)}</span></div>
                        <div className="row"><span className="grow muted">Im Schnitt pro Tag</span><span className="end">{eur(spent / daysForAverage(month, today))}</span></div>
                      </>
                    )
                    : <div className="row total-row"><span className="grow">Einnahmen gesamt</span><span className="end strong">{eur(totals!.income)}</span></div>}
                </>
              );
            }}
          </Loaded>
        </section>
      </div>

      <GoalsSection />

      <section className="panel" aria-labelledby="h-bookings">
        <div className="panel-head">
          <h2 id="h-bookings">Buchungen</h2>
          {bookings.data && <span className="meta">{bookings.data.length} im {monthOnly(month)}</span>}
          {unsure > 0 && <button className="btn btn-sm" onClick={() => setOpen({ type: 'names' })}>{unsure === 1 ? '1 Namen' : `${unsure} Namen`} prüfen</button>}
        </div>
        <Loaded queries={[bookings, categories]}>
          {() => bookings.data!.length === 0
            ? (
              <p className="empty-line">
                Keine Buchungen im {monthOnly(month)}. {current ? 'Mit „Buchung“ trägst du Einnahmen und Ausgaben ein.' : 'Wiederkehrende Buchungen erscheinen, sobald sie laufen.'}
              </p>
            )
            : <Bookings bookings={sortBookings(bookings.data!, month)} month={month} categories={categories.data!}
                onEdit={(booking) => setOpen({ type: 'edit', booking })} onDelete={(booking) => setOpen({ type: 'delete', booking })} />}
        </Loaded>
      </section>

      {open?.type === 'balances' && <BalancesDialog onClose={() => setOpen(null)} />}
      {open?.type === 'names' && <NamesDialog onClose={() => setOpen(null)} />}
      {open?.type === 'rule' && <MonthRuleDialog value={summary.data?.income_from_day ?? null} onClose={() => setOpen(null)} />}
      {open?.type === 'add' && <AddBookingDialog defaultDate={defaultDate} onClose={() => setOpen(null)} />}
      {open?.type === 'edit' && <EditBookingDialog booking={open.booking} onClose={() => setOpen(null)} />}
      {open?.type === 'delete' && <DeleteBookingDialog booking={open.booking} onClose={() => setOpen(null)} />}
    </>
  );
}

type BookingsProps = { bookings: Booking[]; month: Date; categories: Category[]; onEdit: (b: Booking) => void; onDelete: (b: Booking) => void };

function Bookings({ bookings, month, categories, onEdit, onDelete }: BookingsProps) {
  const { eur } = useMoney();
  const toggle = useTogglePause();
  // Buchung, deren Originaltext gerade offen ist
  const [shown, setShown] = useState<number | null>(null);
  const notify = useToast();
  const name = (b: Booking) => b.description || b.category_name || 'Buchung';
  const label = (b: Booking) => b.original
    ? <button type="button" className="trunc name-toggle" aria-expanded={shown === b.id} title="Text der Bank zeigen"
        onClick={() => setShown(shown === b.id ? null : b.id)}>{name(b)}</button>
    : <span className="trunc" title={name(b)}>{name(b)}</span>;
  const bankText = (b: Booking) => b.original && shown === b.id && <span className="sub-line bank-text">{b.original}</span>;
  const amount = (b: Booking) => eur(signedAmount(b), { sign: signedAmount(b) > 0 });
  const where = (b: Booking) => {
    const main = mainCategory(b.category_id, categories);
    return main && main.name !== b.category_name ? `${main.name} · ${b.category_name}` : b.category_name ?? '';
  };
  const pause = (b: Booking) => toggle.mutate(b.id, {
    onSuccess: (result) => notify(result.is_paused ? `${name(b)} pausiert, zählt ab diesem Monat nicht mehr` : `${name(b)} läuft wieder`),
    onError: (error) => notify(error.message, { error: true }),
  });
  // Aus Sicht des gezeigten Monats: pausiert erst später, dann zählt sie hier noch
  const paused = (b: Booking) => b.is_paused && !counts(b, month);
  const actions = (b: Booking) => (
    <>
      {b.is_recurring && (
        <button className="icon-btn" onClick={() => pause(b)} disabled={toggle.isPending}
          aria-label={`${name(b)} ${b.is_paused ? 'fortsetzen' : 'pausieren'}`} title={b.is_paused ? 'Fortsetzen' : 'Pausieren'}>
          <Icon name={b.is_paused ? 'play' : 'pause'} size={16} />
        </button>
      )}
      <button className="icon-btn" onClick={() => onEdit(b)} aria-label={`${name(b)} bearbeiten`} title="Bearbeiten"><Icon name="edit" size={16} /></button>
      <button className="icon-btn" onClick={() => onDelete(b)} aria-label={`${name(b)} löschen`} title="Löschen"><Icon name="trash" size={16} /></button>
    </>
  );

  return (
    <>
      <div className="table-wrap desktop-only">
        <table className="table table-fixed">
          <thead>
            <tr>
              <th className="r date-col">Datum</th><th>Buchung</th><th className="r amount-col">Betrag</th>
              <th className="r actions-col"><span className="sr-only">Aktionen</span></th>
            </tr>
          </thead>
          <tbody>
            {bookings.map((b) => (
              <tr key={b.id} className={paused(b) ? 'is-paused' : undefined}>
                <td className="r muted">{dayMonth(dayInMonth(b, month))}</td>
                <td>
                  <span className="booking-name">
                    {label(b)}
                    {b.is_recurring && <span className="pill pill-inline">{paused(b) ? 'pausiert' : 'monatlich'}</span>}
                    {b.is_transfer && <span className="pill pill-inline">Umbuchung</span>}
                    {b.carried_from && <span className="pill pill-inline">zählt für {monthOnly(month)}</span>}
                  </span>
                  <span className="sub-line trunc">{where(b)}</span>
                  {bankText(b)}
                </td>
                <td className={`r strong${signedAmount(b) > 0 ? ' pos' : ''}`}>{amount(b)}</td>
                <td className="r nowrap">{actions(b)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="rows only-phone">
        {bookings.map((b) => (
          <div className={`row${paused(b) ? ' is-paused' : ''}`} key={b.id}>
            <div className="grow">
              {label(b)}
              <span className="sub-line">
                {[dayShort(dayInMonth(b, month)), (b.category_type === 'income' ? null : mainCategory(b.category_id, categories)?.name) ?? b.category_name, b.is_recurring ? (paused(b) ? 'pausiert' : 'monatlich') : null, b.is_transfer ? 'Umbuchung' : null, b.carried_from ? `zählt für ${monthOnly(month)}` : null]
                  .filter(Boolean).join(' · ')}
              </span>
              {bankText(b)}
            </div>
            <span className={`end strong${signedAmount(b) > 0 ? ' pos' : ''}`}>{amount(b)}</span>
            {actions(b)}
          </div>
        ))}
      </div>
    </>
  );
}
