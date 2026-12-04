/** Number, date and ticker formatting shared across the app. Numbers keep
 * Western digits in both languages (as EGX screens do); dates use Arabic month
 * names when the UI is in Arabic. */
import { currentLocale } from './i18n';

export type Num = number | string | null | undefined;

export const num = (v: Num): number | null => {
  if (v === null || v === undefined || v === '') return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
};
export const f2 = (v: Num) => {
  const n = num(v);
  return n === null ? '—' : n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
};
export const f1 = (v: Num) => {
  const n = num(v);
  return n === null ? '—' : n.toFixed(1);
};
export const f0 = (v: Num) => {
  const n = num(v);
  return n === null ? '—' : Math.round(n).toLocaleString('en-US');
};
/** Rounded English ordinal: 41 → "41st", 72 → "72nd", 13 → "13th". Arabic
 * phrases put the rank after a noun ("المئين 41"), so it is the bare number. */
export const ord = (v: Num) => {
  const n = num(v);
  if (n === null) return '—';
  const r = Math.round(n), tens = r % 100;
  if (currentLocale() === 'ar') return String(r);
  const suffix = tens >= 11 && tens <= 13 ? 'th' : ({ 1: 'st', 2: 'nd', 3: 'rd' } as Record<number, string>)[r % 10] ?? 'th';
  return `${r}${suffix}`;
};
export const pct = (v: Num) => {
  const n = num(v);
  return n === null ? '—' : `${n >= 0 ? '▲' : '▼'} ${Math.abs(n).toFixed(2)}%`;
};
export const dcls = (v: Num): '' | 'pos' | 'neg' => {
  const n = num(v);
  return n === null ? '' : n >= 0 ? 'pos' : 'neg';
};

const MON_EN = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
// Month names as used in Egypt.
const MON_AR = ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو', 'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر'];
const mon = (i: number) => (currentLocale() === 'ar' ? MON_AR : MON_EN)[i];
/** API dates are "2026-12-03" (treated as UTC days) or full ISO timestamps. */
export const toDate = (v: string | null | undefined): Date | null => {
  if (!v) return null;
  const d = new Date(v.length === 10 ? `${v}T00:00:00Z` : v);
  return Number.isNaN(d.getTime()) ? null : d;
};
/** Day, month and year of an API value: a date-only value is that calendar
 * day; a timestamp is the local day it happened (00:30 in Cairo is already
 * the next day in local time, though still the previous one in UTC). */
const dayParts = (v: string | null | undefined): [number, number, number] | null => {
  const d = toDate(v);
  if (!d || !v) return null;
  return v.length === 10 ? [d.getUTCDate(), d.getUTCMonth(), d.getUTCFullYear()] : [d.getDate(), d.getMonth(), d.getFullYear()];
};
export const fd = (v: string | null | undefined) => {
  const p = dayParts(v);
  return p ? `${String(p[0]).padStart(2, '0')} ${mon(p[1])}` : '—';
};
export const fdy = (v: string | null | undefined) => {
  const p = dayParts(v);
  return p ? `${fd(v)} ${p[2]}` : '—';
};
/** Local date and time for timestamps. */
export const fdt = (v: string | null | undefined) => {
  const d = toDate(v);
  if (!d) return '—';
  const p = (n: number) => String(n).padStart(2, '0');
  return `${p(d.getDate())} ${mon(d.getMonth())} ${d.getFullYear()}${currentLocale() === 'ar' ? '،' : ','} ${p(d.getHours())}:${p(d.getMinutes())}`;
};
export const sentence = (s: string | null | undefined) => {
  const t = String(s ?? '').replace(/_/g, ' ');
  return t.charAt(0).toUpperCase() + t.slice(1);
};
export const isArabic = (s: string) => /[؀-ۿ]/.test(s);

/** "COMI.CA" -> "COMI" (companies use bare codes; prices and snapshots use .CA). */
export const symbolOf = (t: string | null | undefined) => String(t ?? '').toUpperCase().replace(/\.CA$/, '');
export const tickerOf = (sym: string) => (sym.includes('.') ? sym.toUpperCase() : `${sym.toUpperCase()}.CA`);

export const daysAgoIso = (n: number) => {
  const d = new Date();
  d.setDate(d.getDate() - n);
  return d.toISOString().slice(0, 10);
};
export const uuid = () =>
  typeof crypto !== 'undefined' && 'randomUUID' in crypto
    ? crypto.randomUUID()
    : 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
        const r = (Math.random() * 16) | 0;
        return (c === 'x' ? r : (r & 3) | 8).toString(16);
      });
