// Namen prüfen: Empfänger, deren Namen FinTrack nicht sicher erkannt hat. Der Nutzer bessert nach oder
// holt sich Vorschläge der KI; gespeichert wird nur, was er übernimmt. Ein Name gilt für alle Buchungen
// des Empfängers, der Text der Bank bleibt erhalten.
import { useState } from 'react';
import { usePayeeReview, useSavePayees, useSuggestPayees } from '../../api/budget';
import { Dialog } from '../../components/Dialog';
import { Loaded } from '../../components/Loaded';
import { useToast } from '../../components/Toast';

// So viele auf einmal, damit das Prüfen überschaubar bleibt
const PAGE = 15;

export function NamesDialog({ onClose }: { onClose: () => void }) {
  const review = usePayeeReview();
  const save = useSavePayees();
  const suggest = useSuggestPayees();
  const notify = useToast();
  const [edited, setEdited] = useState<Record<string, string>>({});
  const shown = (review.data ?? []).slice(0, PAGE);
  const total = review.data?.length ?? 0;
  const value = (key: string, name: string) => edited[key] ?? name;
  const entries = shown.map((p) => ({ key: p.key, name: value(p.key, p.name).trim() })).filter((e) => e.name);
  const busy = save.isPending || suggest.isPending;
  const error = save.error?.message ?? suggest.error?.message;

  const askAi = () => {
    save.reset();
    suggest.mutate(shown.map((p) => p.key), {
      onSuccess: ({ suggestions }) => {
        setEdited((old) => ({ ...old, ...Object.fromEntries(suggestions.map((s) => [s.key, s.name])) }));
        notify(suggestions.length ? 'Vorschläge eingetragen, bitte prüfen' : 'Die KI hatte keine Vorschläge');
      },
    });
  };
  const confirm = () => {
    suggest.reset();
    save.mutate(entries, {
      onSuccess: () => {
        notify(entries.length === 1 ? '1 Name übernommen' : `${entries.length} Namen übernommen`);
        if (total <= PAGE) onClose();
      },
    });
  };

  return (
    <Dialog title="Namen prüfen" onClose={onClose} busy={busy}>
      <Loaded queries={[review]}>
        {() => total === 0
          ? <p className="empty-line">Alle Namen sind geprüft.</p>
          : (
            <>
              <p className="muted">Bei {total === 1 ? 'einem Empfänger' : `${total} Empfängern`} ist sich FinTrack nicht sicher. Ein Name gilt für alle Buchungen des Empfängers.</p>
              <div className="names-list">
                {shown.map((p) => (
                  <div className="field" key={p.key}>
                    <input className="input" aria-label={`Name für ${p.original}`} maxLength={80} value={value(p.key, p.name)}
                      disabled={busy} onChange={(e) => setEdited((old) => ({ ...old, [p.key]: e.target.value }))} />
                    <p className="hint bank-text">{p.count > 1 && `${p.count}× · `}{p.original}</p>
                  </div>
                ))}
              </div>
              <button type="button" className="btn" onClick={askAi} disabled={busy}>{suggest.isPending ? 'Fragt die KI …' : 'KI-Vorschläge holen'}</button>
              <p className="hint">Dafür gehen die gekürzten Texte an OpenAI, ohne IBAN, Nummern und Beträge.</p>
              {error && <p className="err" role="alert">{error}</p>}
              <div className="dialog-actions">
                <button type="button" className="btn" onClick={onClose} disabled={busy}>Schließen</button>
                <button type="button" className="btn btn-primary" onClick={confirm} disabled={busy || entries.length === 0}>
                  {save.isPending ? 'Speichert …' : entries.length === 1 ? '1 Name übernehmen' : `${entries.length} Namen übernehmen`}
                </button>
              </div>
            </>
          )}
      </Loaded>
    </Dialog>
  );
}
