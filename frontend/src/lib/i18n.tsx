/** English / Arabic UI language with right-to-left layout, saved on this device.
 *
 * English text is the translation key: `t('Markets')` returns the Arabic entry
 * from `i18n/ar.ts` when Arabic is on. The Arabic dictionary is keyed by that
 * same text, so `t()` only accepts strings that have a translation and a
 * missing one fails the type check. */
import { Fragment, createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';
import { flushSync } from 'react-dom';
import { ar as arDict, type ArKey, type PluralForms } from '../i18n/ar';
export type { ArKey };
import { prefersReducedMotion, type VTDoc } from './motion';

export type Locale = 'en' | 'ar';
const ar: Record<string, string | PluralForms> = arDict;
const KEY = 'fm-locale';

const savedLocale = (): Locale | null => {
  try {
    const v = localStorage.getItem(KEY);
    return v === 'ar' || v === 'en' ? v : null;
  } catch {
    return null;
  }
};
/** Saved choice first, then the browser's languages, then English. */
export function detectLocale(): Locale {
  const saved = savedLocale();
  if (saved) return saved;
  const langs = typeof navigator === 'undefined' ? [] : navigator.languages?.length ? navigator.languages : [navigator.language];
  return langs.some((l) => /^ar\b/i.test(l ?? '')) ? 'ar' : 'en';
}

let current: Locale = detectLocale();
export const currentLocale = () => current;
export const isRtl = () => current === 'ar';
/** The "go forward" arrow for inline text links: → in English, ← in Arabic. */
export const fwd = () => (current === 'ar' ? '←' : '→');
/** BCP 47 tag for Intl formatting; Arabic keeps Western digits. */
export const intlLocale = () => (current === 'ar' ? 'ar-EG-u-nu-latn' : 'en-GB');

function apply(l: Locale) {
  current = l;
  if (typeof document === 'undefined') return;
  const r = document.documentElement;
  r.lang = l;
  r.dir = l === 'ar' ? 'rtl' : 'ltr';
}
apply(current);

type Vars = Record<string, string | number | null | undefined>;
const fill = (s: string, vars?: Vars) =>
  vars ? s.replace(/\{(\w+)\}/g, (m, k: string) => (vars[k] === undefined || vars[k] === null ? m : String(vars[k]))) : s;

/** Translate English UI text. `{name}` placeholders are filled from `vars`. */
export function t(key: ArKey, vars?: Vars): string {
  if (current === 'en') return fill(key, vars);
  const v = ar[key] ?? key;
  return fill(typeof v === 'string' ? v : v.other, vars);
}

/** Plural-aware text. `one` / `other` are the English forms ("{n} alert" /
 * "{n} alerts"); the Arabic entry for `other` holds all six Arabic forms. */
export function tn(n: number, one: string, other: ArKey, vars?: Vars): string {
  const all = { n: n.toLocaleString(current === 'ar' ? 'ar-EG-u-nu-latn' : 'en-US'), ...vars };
  if (current === 'en') return fill(n === 1 ? one : other, all);
  const v = ar[other] ?? other;
  if (typeof v === 'string') return fill(v, all);
  const rule = new Intl.PluralRules('ar').select(n) as keyof PluralForms;
  return fill(v[rule] ?? v.other, all);
}

/** Translate text that is only known at run time (labels from maps). Unknown
 * text is returned unchanged. */
export function tx(key: string, vars?: Vars): string {
  return key in ar ? t(key as ArKey, vars) : fill(key, vars);
}

interface LocaleCtx { locale: Locale; dir: 'ltr' | 'rtl'; set: (l: Locale) => void }
const Ctx = createContext<LocaleCtx>({ locale: 'en', dir: 'ltr', set: () => {} });

export function LocaleProvider({ children }: { children: ReactNode }) {
  const [locale, setLocale] = useState<Locale>(current);
  useEffect(() => { apply(locale); }, [locale]);
  const set = useCallback((l: Locale) => {
    try { localStorage.setItem(KEY, l); } catch { /* ignore */ }
    const update = () => flushSync(() => { apply(l); setLocale(l); });
    const doc = document as VTDoc;
    // Cross-fade the whole page between the two languages where supported.
    // A hidden page can't run a transition (its promises reject), so it
    // switches at once.
    if (doc.startViewTransition && !prefersReducedMotion() && !document.hidden) {
      const vt = doc.startViewTransition(update) as { finished: Promise<void>; ready?: Promise<void> };
      vt.ready?.catch(() => {});
      vt.finished.catch(() => {});
    } else update();
  }, []);
  // Keyed on the locale: a language switch re-renders every screen, so text
  // read from module-level helpers (labels, formatters) is always current.
  return (
    <Ctx.Provider value={{ locale, dir: locale === 'ar' ? 'rtl' : 'ltr', set }}>
      <Fragment key={locale}>{children}</Fragment>
    </Ctx.Provider>
  );
}

export const useLocale = () => useContext(Ctx);
