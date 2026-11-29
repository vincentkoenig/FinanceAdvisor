// Übersicht. Frage der Seite: Wie viel habe ich, und was ist heute zu tun?
// Oben das Gesamtvermögen als grüne Leitfläche und daneben das Fällige (Sparpläne, bald endende
// Kündigungsfristen), darunter der Vermögensverlauf (ab dem ersten Kontostand), Sparziele, nächste Termine, Monatsfluss,
// Tages-Update, Bewegung heute (ohne Tageskurse: größte Positionen) und letzte Buchungen
// (auf dem Handy eingeklappt).
import { Suspense, lazy, useState } from 'react';
import { Link } from 'react-router';
import { useContracts } from '../../api/contracts';
import {
  type Booking, type DepotNews, useBookings, useBudgetSummary, useExecutePlan, useInsight, usePortfolioHistory, usePositions, useSavingsPlans, useTrades,
} from '../../api/overview';
import { CountUp } from '../../components/CountUp';
import { Fold } from '../../components/Fold';
import { Icon } from '../../components/Icon';
import { Loaded } from '../../components/Loaded';
import { MonthFlow } from '../../components/MonthFlow';
import { useToast } from '../../components/Toast';
import { dayShort, monthName, parseDay, pct, pctTone, tone } from '../../lib/format';
import { useMoney } from '../../lib/privacy';
import { dateLong, inDays, soonCancellable } from '../contracts/model';
import {
  dayChange, largestPositions, monthFlow, planDates, portfolioTotals, recentBookings, signedAmount, token, topMovers,
} from './model';

// Das braucht nicht jeder Besuch, darum nicht im Start der App
const WealthPanel = lazy(() => import('./WealthPanel').then((m) => ({ default: m.WealthPanel })));
const GoalsPanel = lazy(() => import('./GoalsPanel').then((m) => ({ default: m.GoalsPanel })));
const EventsPanel = lazy(() => import('./EventsPanel').then((m) => ({ default: m.EventsPanel })));
const BalancesDialog = lazy(() => import('../budget/BalancesDialog').then((m) => ({ default: m.BalancesDialog })));

export function HomePage() {
  const positions = usePositions();
  const summary = useBudgetSummary();
  const history = usePortfolioHistory();
  const trades = useTrades();
  const plans = useSavingsPlans();
  const bookings = useBookings();
  const insight = useInsight();
  const contracts = useContracts();
  const [balancesOpen, setBalancesOpen] = useState(false);
  const execute = useExecutePlan();
  const notify = useToast();
  const { eur, qty, text } = useMoney();
  const today = new Date();
  const month = monthName(today);

  const totals = positions.data ? portfolioTotals(positions.data) : null;
  const change = history.data && trades.data && totals ? dayChange(history.data, totals.value, trades.data, today) : null;
  const dates = plans.data ? planDates(plans.data, today) : null;
  const flow = summary.data && plans.data ? monthFlow(summary.data, plans.data, today) : null;
  const movers = positions.data ? topMovers(positions.data) : [];
  const soon = contracts.data ? soonCancellable(contracts.data.contracts) : [];

  const bookingAmount = (b: Booking) => eur(signedAmount(b), { sign: signedAmount(b) > 0 });

  const runPlan = (id: number) => execute.mutate(id, {
    onSuccess: (result) => notify(`Sparplan ausgeführt: ${qty(result.quantity)} Stück zu ${eur(result.price)}`),
    onError: (error) => notify(error.message, { error: true }),
  });

  // Die wichtigste Nachricht des Tages unter dem Titel
  const firstDue = dates?.due[0];
  const finding = (
    <>
      {firstDue && <><span className="signal">Sparplan {firstDue.plan.asset_name} seit {dayShort(firstDue.date)} fällig</span> · </>}
      {change && <span className="nowrap">Depot seit gestern <span className={tone(change.abs)}>{eur(change.abs, { sign: true })}</span></span>}
      {change && flow && !firstDue && ' · '}
      {flow && !firstDue && <span className="nowrap">im {month} {eur(flow.left)} übrig</span>}
    </>
  );

  return (
    <>
      <div className="title-row">
        <div className="text">
          <h1>Übersicht</h1>
          <p className="sub">{finding}</p>
        </div>
      </div>

      <div className="grid grid-3">
        <section className="panel hero span-2" aria-labelledby="h-net">
          <div className="hero-bar">
            <h2 className="lead-label" id="h-net">Gesamtvermögen</h2>
            <button className="btn btn-sm" onClick={() => setBalancesOpen(true)}>
              <Icon name="wallet" size={16} />{summary.data?.cash_balance === null ? 'Kontostand eintragen' : 'Kontostände'}
            </button>
          </div>
          <Loaded queries={[positions, summary]} shape="figure">
            {() => {
              const depot = totals!.value;
              // Ohne Kontostand ist Cash unbekannt: lieber nur das Depot als eine erfundene Summe
              const { cash_balance: cash, last_booking: lastBooking } = summary.data!;
              const total = depot + (cash ?? 0);
              const showShare = depot > 0 && cash !== null && cash > 0;
              return (
                <>
                  <div className="lead-figure"><CountUp value={total} format={eur} /></div>
                  {showShare && (
                    <div className="share-bar" role="img"
                      aria-label={`Depot ${Math.round((depot / total) * 100)} %, Cash ${Math.round((cash! / total) * 100)} %`}>
                      <span style={{ width: `${(depot / total) * 100}%`, background: 'var(--accent)' }} />
                      <span style={{ flex: 1, background: 'var(--hero-track)' }} />
                    </div>
                  )}
                  <p className="lead-sub num">
                    <span className="dot" style={{ background: 'var(--accent)' }} />Depot <b>{eur(depot)}</b>
                    {cash !== null && <><span className="dot dot-gap" style={{ background: 'var(--hero-track)' }} />Cash <b>{eur(cash)}</b></>}
                  </p>
                  {cash !== null && lastBooking && <p className="lead-sub">Umsätze bis {dateLong(lastBooking)} eingerechnet</p>}
                  <div className="strip">
                    <div>
                      <div className="kpi-label">Depot seit gestern</div>
                      {change
                        ? <><div className={`kpi-value ${tone(change.abs)}`}>{eur(change.abs, { sign: true })}</div>
                          <div className="kpi-sub">{change.pct === null ? 'kein Vortageswert' : pct(change.pct)}</div></>
                        : <><div className="kpi-value muted">–</div><div className="kpi-sub">{history.isPending || trades.isPending ? 'lädt …' : 'noch kein Verlauf'}</div></>}
                    </div>
                    <div>
                      <div className="kpi-label">Gewinn seit Kauf</div>
                      <div className="kpi-value">{eur(totals!.gain, { sign: true })}</div>
                      <div className="kpi-sub">
                        {totals!.gainPct === null ? 'noch keine Käufe' : `${pct(totals!.gainPct)} auf ${eur(totals!.cost, { digits: 0 })} Einstand`}
                      </div>
                    </div>
                    <div className="full">
                      <div className="kpi-label">Übrig im {month}</div>
                      <div className={`kpi-value${summary.data!.current_month_balance < 0 ? ' neg' : ''}`}>{eur(summary.data!.current_month_balance)}</div>
                      <div className="kpi-sub">von {eur(summary.data!.current_month_income)} Einnahmen</div>
                    </div>
                  </div>
                </>
              );
            }}
          </Loaded>
        </section>

        <section className="panel" aria-labelledby="h-todo">
          <div className="panel-head">
            <h2 id="h-todo">Zu tun</h2>
            {dates && dates.due.length > 0 && <span className="pill pill-signal">{dates.due.length} fällig</span>}
          </div>
          <Loaded queries={[plans, contracts]}>
            {() => dates!.due.length + dates!.upcoming.length + soon.length === 0
              ? <p className="empty-line">Nichts zu tun. Sparpläne legst du im <Link to="/portfolio" className="link">Portfolio</Link> an, Kündigungsfristen bei den <Link to="/contracts" className="link">Verträgen</Link>.</p>
              : (
                <div className="rows">
                  {dates!.due.map(({ plan, date }) => (
                    <div className="row" key={plan.id}>
                      <span className="signal-dot" aria-hidden="true" />
                      <div className="grow">
                        <span className="trunc">Sparplan {plan.asset_name}</span>
                        <span className="sub-line">{eur(plan.amount)} · fällig seit {dayShort(date)}</span>
                      </div>
                      <button className="btn btn-primary btn-sm" onClick={() => runPlan(plan.id)}
                        disabled={execute.isPending} aria-label={`Sparplan ${plan.asset_name} ausführen`}>
                        {execute.isPending && execute.variables === plan.id ? 'Läuft …' : 'Ausführen'}
                      </button>
                    </div>
                  ))}
                  {soon.map((c) => (
                    <div className="row" key={`contract-${c.id}`}>
                      <span className="signal-dot" aria-hidden="true" />
                      <div className="grow">
                        <span className="trunc">{c.name} kündbar</span>
                        <span className="sub-line">bis {dateLong(c.cancel_by!)} · {inDays(c.days_to_cancel!)}</span>
                      </div>
                      <Link to="/contracts" className="btn btn-sm" aria-label={`${c.name} bei den Verträgen ansehen`}>Ansehen</Link>
                    </div>
                  ))}
                  {dates!.upcoming.map(({ plan, date }) => (
                    <div className="row" key={plan.id}>
                      <div className="grow">
                        <span className="trunc">Sparplan {plan.asset_name}</span>
                        <span className="sub-line">{eur(plan.amount)} · am {dayShort(date)}</span>
                      </div>
                      <span className="pill">geplant</span>
                    </div>
                  ))}
                </div>
              )}
          </Loaded>
        </section>
      </div>

      <Suspense fallback={null}><WealthPanel /></Suspense>

      <Suspense fallback={null}><GoalsPanel /></Suspense>

      <Suspense fallback={null}><EventsPanel /></Suspense>

      <div className="grid grid-3">
        <Fold id="h-flow" className="span-2" title={`${month[0].toUpperCase()}${month.slice(1)} im Haushaltsbuch`}
          peek={flow ? eur(flow.left) : ''}
          action={<Link to="/budget" className="btn btn-text btn-sm">Öffnen</Link>}>
          <Loaded queries={[summary, plans]}>
            {() => <MonthFlow flow={flow!} />}
          </Loaded>
        </Fold>

        <Fold id="h-insight" title="Tages-Update"
          peek={insight.data?.content ? 'neu' : ''}
          action={insight.data?.created_at && <span className="meta">KI · {dayShort(insight.data.created_at)}</span>}>
          <Loaded queries={[insight]}>
            {() => insight.data!.content
              ? (
                <>
                  <p className="insight">{text(insight.data!.content)}</p>
                  {!!insight.data!.news?.length && <NewsList news={insight.data!.news} />}
                </>
              )
              : <p className="empty-line">Das Tages-Update erscheint jeden Morgen, sobald es Daten zu deinem Depot oder Haushaltsbuch gibt.</p>}
          </Loaded>
        </Fold>
      </div>

      <div className="grid grid-2">
        <Fold id="h-positions" title={movers.length ? 'Bewegung heute' : 'Größte Positionen'}
          peek={movers.length ? `${movers[0].symbol || movers[0].name} ${pct(movers[0].dayPct!)}` : positions.data?.length ? `${positions.data.length} im Depot` : ''}
          action={positions.data?.length ? <Link to="/portfolio" className="btn btn-text btn-sm">Alle {positions.data.length}</Link> : null}>
          <Loaded queries={[positions]}>
            {() => positions.data!.length === 0
              ? <p className="empty-line">Noch keine Positionen. Im <Link to="/portfolio" className="link">Portfolio</Link> legst du die erste an.</p>
              : movers.length ? (
                <div className="rows">
                  {movers.map((p) => (
                    <div className="row" key={p.asset_id}>
                      <span className="token" aria-hidden="true">{token(p.symbol, p.name)}</span>
                      <div className="grow">
                        <span className="trunc">{p.name}</span>
                        <span className="sub-line">{eur(p.value)}</span>
                      </div>
                      <DayBar pct={p.dayPct!} />
                      <div className="end">
                        <span className={pctTone(p.dayPct!)}>{pct(p.dayPct!)}</span>
                        <span className="sub-line">{eur(p.dayAbs!, { sign: true })}</span>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="rows">
                  {largestPositions(positions.data!).map((p) => (
                    <div className="row" key={p.asset_id}>
                      <span className="token" aria-hidden="true">{token(p.symbol, p.name)}</span>
                      <div className="grow">
                        <span className="trunc">{p.name}</span>
                        <span className="sub-line">{eur(p.value)}</span>
                      </div>
                      <div className="end">
                        <span className={tone(p.gain)}>{p.gainPct === null ? '–' : pct(p.gainPct)}</span>
                        <span className="sub-line">{eur(p.gain, { sign: true })} seit Kauf</span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
          </Loaded>
        </Fold>

        <Fold id="h-bookings" title="Letzte Buchungen"
          peek={bookings.data?.length ? bookingAmount(recentBookings(bookings.data, 1)[0]) : ''}
          action={bookings.data?.length ? <Link to="/budget" className="btn btn-text btn-sm">Alle {bookings.data.length}</Link> : null}>
          <Loaded queries={[bookings]}>
            {() => bookings.data!.length === 0
              ? <p className="empty-line">Noch keine Buchungen. Im <Link to="/budget" className="link">Haushaltsbuch</Link> trägst du Einnahmen und Ausgaben ein.</p>
              : (
                <div className="rows">
                  {recentBookings(bookings.data!).map((b) => (
                    <div className="row" key={b.id}>
                      <div className="grow">
                        <span className="trunc">{b.description || b.category_name || 'Buchung'}</span>
                        <span className="sub-line">
                          {[b.category_name, `${b.is_recurring ? 'monatlich ab ' : ''}${dayShort(parseDay(b.date))}`, b.is_paused ? 'pausiert' : null]
                            .filter(Boolean).join(' · ')}
                        </span>
                      </div>
                      <div className={`end${signedAmount(b) > 0 ? ' pos' : ''}`}>{bookingAmount(b)}</div>
                    </div>
                  ))}
                </div>
              )}
          </Loaded>
        </Fold>
      </div>

      {balancesOpen && <Suspense fallback={null}><BalancesDialog onClose={() => setBalancesOpen(false)} /></Suspense>}
    </>
  );
}

// Tagesbewegung als kleiner Balken um die Nulllinie; ±3 % füllen eine Hälfte
function DayBar({ pct }: { pct: number }) {
  const width = Math.min(Math.abs(pct) / 3, 1) * 50;
  return (
    <span className="daybar" aria-hidden="true">
      <span className={pct >= 0 ? 'up' : 'down'} style={{ width: `${width.toFixed(1)}%` }} />
    </span>
  );
}

// News zu den Depotpositionen unter dem Tages-Update: ein Satz pro Wert, darunter die Artikel.
// Die Links sind oft Google-Weiterleitungen, deshalb steht die Schlagzeile da, nicht die Domain.
// Berichten mehrere Quellen dieselbe Meldung, steht ihre Zahl daneben (wichtiger als Einzelmeldungen).
function NewsList({ news }: { news: DepotNews[] }) {
  const { text } = useMoney();
  return (
    <section className="news" aria-labelledby="news-title">
      <h3 id="news-title" className="news-title">News zu deinem Depot</h3>
      <ul>
        {news.map((item) => (
          <li key={item.asset_id}>
            <span className="strong">{item.name}</span>
            {(item.coverage ?? 0) > 1 && <span className="pill pill-news">{item.coverage} Quellen</span>}
            <p>{text(item.summary)}</p>
            <ul className="news-sources" aria-label={`Quellen zu ${item.name}`}>
              {item.sources.map((source) => (
                <li key={source.url}>
                  <a href={source.url} target="_blank" rel="noopener noreferrer">{source.title}</a>
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </section>
  );
}
