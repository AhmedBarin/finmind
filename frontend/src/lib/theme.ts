/** Light / dark / system theme, saved on this device. */
import { useCallback, useEffect, useState } from 'react';

export type ThemeMode = 'system' | 'light' | 'dark';
const KEY = 'fm-theme';
const media = () => matchMedia('(prefers-color-scheme: dark)');

function apply(mode: ThemeMode) {
  const r = document.documentElement;
  if (mode === 'system') r.removeAttribute('data-theme');
  else r.setAttribute('data-theme', mode);
}
const saved = (): ThemeMode => {
  try {
    return (localStorage.getItem(KEY) as ThemeMode) || 'system';
  } catch {
    return 'system';
  }
};
apply(saved());

export function useTheme() {
  const [mode, setMode] = useState<ThemeMode>(saved);
  const [systemDark, setSystemDark] = useState(() => media().matches);
  useEffect(() => {
    const m = media(), on = () => setSystemDark(m.matches);
    m.addEventListener('change', on);
    return () => m.removeEventListener('change', on);
  }, []);
  const set = useCallback((m: ThemeMode) => {
    setMode(m);
    apply(m);
    try { localStorage.setItem(KEY, m); } catch { /* ignore */ }
  }, []);
  const dark = mode === 'dark' || (mode === 'system' && systemDark);
  return { mode, dark, set, toggle: () => set(dark ? 'light' : 'dark') };
}
