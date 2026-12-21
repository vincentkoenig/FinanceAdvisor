// Ab welchem Tag Einnahmen zum nächsten Monat zählen. Wer sein Gehalt am Monatsende bekommt, sieht
// es so im Budget des Monats, für den es gedacht ist. An den Buchungen selbst ändert sich nichts.
import { useState, type FormEvent } from 'react';
import { useBudgetSettings } from '../../api/budget';
import { Dialog } from '../../components/Dialog';
import { Actions, Field } from '../../components/form';
import { useToast } from '../../components/Toast';

const DAYS = Array.from({ length: 14 }, (_, i) => 15 + i);

export function MonthRuleDialog({ value, onClose }: { value: number | null; onClose: () => void }) {
  const save = useBudgetSettings();
  const notify = useToast();
  const [day, setDay] = useState(value ? String(value) : '');

  const submit = (event: FormEvent) => {
    event.preventDefault();
    save.mutate(day ? Number(day) : null, {
      onSuccess: () => {
        notify(day ? `Einnahmen ab dem ${day}. zählen zum nächsten Monat` : 'Einnahmen zählen in ihrem Kalendermonat');
        onClose();
      },
    });
  };

  return (
    <Dialog title="Einnahmen am Monatsende" onClose={onClose} busy={save.isPending}>
      <form className="dialog-form" onSubmit={submit}>
        <p className="muted">Kommt dein Gehalt am 28. November, zählt es als Geld für Dezember. Das Datum der Buchung bleibt gleich.</p>
        <Field id="income-from" label="Zum nächsten Monat zählen">
          <select className="select" id="income-from" value={day} onChange={(e) => setDay(e.target.value)}>
            <option value="">Nie, immer nach Kalendermonat</option>
            {DAYS.map((d) => <option key={d} value={d}>Einnahmen ab dem {d}.</option>)}
          </select>
        </Field>
        <Actions onCancel={onClose} busy={save.isPending} label="Speichern" busyLabel="Speichert …" error={save.error?.message} />
      </form>
    </Dialog>
  );
}
