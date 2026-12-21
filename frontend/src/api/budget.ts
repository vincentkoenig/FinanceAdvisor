// Haushaltsbuch: Kategorien, Buchungen eines Monats, neue Buchung, Pausieren und Löschen.
// Jede Änderung lädt alle Buchungslisten und die Monatszusammenfassung (auch die der Übersicht) neu.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from './client';
import { type Booking, type CategoryType, keys } from './overview';

export type Category = { id: number; name: string; type: CategoryType; parent_id: number | null; is_transfer?: boolean };

export const budgetKeys = {
  categories: ['categories'] as const,
  // Beginnt wie keys.bookings, damit das Neuladen aller Buchungen auch die Monatslisten trifft
  month: (month: string) => [...keys.bookings, month] as const,
};

const minute = 60_000;

export const useCategories = () =>
  useQuery({ queryKey: budgetKeys.categories, queryFn: () => api<Category[]>('/me/categories'), staleTime: 10 * minute });

/** Buchungen eines Monats ("2026-10"); wiederkehrende stehen in jedem Monat, in dem sie laufen */
export const useMonthBookings = (month: string) =>
  useQuery({ queryKey: budgetKeys.month(month), queryFn: () => api<Booking[]>(`/me/transactions?month=${month}`), staleTime: minute });

function useRefresh() {
  const client = useQueryClient();
  return () => Promise.all([keys.bookings, keys.budgetSummary, keys.balances, keys.wealth].map((queryKey) => client.invalidateQueries({ queryKey })));
}

/** Ab welchem Tag Einnahmen zum nächsten Monat zählen (null = nach Kalendermonat) */
export function useBudgetSettings() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (income_from_day: number | null) =>
      api<{ income_from_day: number | null }>('/me/budget/settings', { method: 'PUT', body: { income_from_day } }),
    onSuccess: refresh,
  });
}

/** Empfänger, deren Name nicht sicher erkannt wurde */
export type PayeeReview = { key: string; name: string; original: string; count: number; last_date: string };
type PayeeName = { key: string; name: string };

export const usePayeeReview = () =>
  // Beginnt wie keys.bookings: ändert sich mit jeder Buchung
  useQuery({ queryKey: [...keys.bookings, 'names'], queryFn: () => api<PayeeReview[]>('/me/payees/review'), staleTime: minute });

export function useSavePayees() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (names: PayeeName[]) => api('/me/payees', { method: 'PUT', body: { names } }),
    onSuccess: refresh,
  });
}

/** Vorschläge der KI; gespeichert wird dabei nichts */
export const useSuggestPayees = () =>
  useMutation({ mutationFn: (names: string[]) => api<{ suggestions: PayeeName[] }>('/me/payees/suggest', { method: 'POST', body: { keys: names } }) });

export type NewBooking = {
  category_id: number;
  amount: number;
  description: string | null;
  date: string;
  is_recurring: boolean;
  end_date: string | null;
};

export function useAddBooking() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (body: NewBooking) => api('/me/transactions', { method: 'POST', body }),
    onSuccess: refresh,
  });
}

export type BookingChange = { category_id: number; description: string | null; same_description: boolean };

/** Kategorie und Beschreibung ändern; same_description: auch alle Buchungen mit derselben Beschreibung */
export function useUpdateBooking() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: BookingChange }) =>
      api<{ message: string; updated: number }>(`/me/transactions/${id}`, { method: 'PUT', body }),
    onSuccess: refresh,
  });
}

export function useTogglePause() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (id: number) => api<{ is_paused: boolean }>(`/me/transactions/${id}/toggle-pause`, { method: 'POST' }),
    onSuccess: refresh,
  });
}

export function useDeleteBooking() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (id: number) => api(`/me/transactions/${id}`, { method: 'DELETE' }),
    onSuccess: refresh,
  });
}

export type NewCategory = { name: string; type: CategoryType; parent_id: number | null };

export function useAddCategory() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: NewCategory) => api<{ message: string; category_id: number }>('/me/categories', { method: 'POST', body }),
    onSuccess: () => client.invalidateQueries({ queryKey: budgetKeys.categories }),
  });
}

/** Umbenennen und/oder verschieben (parent_id null = eigene Hauptkategorie); Buchungen wandern mit */
export function useUpdateCategory() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: { name: string; parent_id: number | null } }) =>
      api<{ message: string }>(`/me/categories/${id}`, { method: 'PUT', body }),
    // Kategorienamen stehen auch in den Buchungslisten
    onSuccess: () => Promise.all([budgetKeys.categories, keys.bookings].map((queryKey) => client.invalidateQueries({ queryKey }))),
  });
}

/** Löscht samt Unterkategorien; der Server lehnt ab, solange Buchungen daran hängen */
export function useDeleteCategory() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => api<{ message: string }>(`/me/categories/${id}`, { method: 'DELETE' }),
    onSuccess: () => client.invalidateQueries({ queryKey: budgetKeys.categories }),
  });
}

/** Für neue Konten: die Standardkategorien anlegen */
export function useDefaultCategories() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => api('/me/categories/init-defaults', { method: 'POST' }),
    onSuccess: () => client.invalidateQueries({ queryKey: budgetKeys.categories }),
  });
}
