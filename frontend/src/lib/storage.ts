/** Per-user, per-device storage: interview session, transcript and watchlist. */
import { useCallback, useEffect, useState } from 'react';
import { uuid } from './format';

const read = <T,>(k: string, d: T): T => {
  try {
    const v = localStorage.getItem(k);
    return v ? (JSON.parse(v) as T) : d;
  } catch {
    return d;
  }
};
const write = (k: string, v: unknown) => {
  try {
    if (v === undefined) localStorage.removeItem(k);
    else localStorage.setItem(k, JSON.stringify(v));
  } catch {
    /* ignore */
  }
};

export interface ChatLine { who: 'bot' | 'me' | 'clar'; text: string }

export function interviewStore(userId: string) {
  const idKey = `fm-interview-id-${userId}`, logKey = `fm-interview-log-${userId}`;
  return {
    id(): string {
      let id = read<string | null>(idKey, null);
      if (!id) { id = uuid(); write(idKey, id); }
      return id;
    },
    log: () => read<ChatLine[]>(logKey, []),
    push(line: ChatLine) { write(logKey, [...read<ChatLine[]>(logKey, []), line].slice(-60)); },
    reset() { write(idKey, undefined); write(logKey, undefined); },
  };
}

const WATCH_EVENT = 'fm-watch-change';
const notifyWatch = () => {
  if (typeof window !== 'undefined') window.dispatchEvent(new Event(WATCH_EVENT));
};

export function watchlist(userId: string) {
  const key = `fm-watch-${userId}`;
  return {
    list: () => read<string[]>(key, []),
    has: (s: string) => read<string[]>(key, []).includes(s),
    toggle(s: string): boolean {
      const l = read<string[]>(key, []);
      const i = l.indexOf(s);
      if (i < 0) l.push(s); else l.splice(i, 1);
      write(key, l);
      notifyWatch();
      return i < 0;
    },
  };
}

export function useWatchlist(userId: string) {
  const [items, setItems] = useState<string[]>(() => watchlist(userId).list());
  useEffect(() => {
    const sync = () => setItems(watchlist(userId).list());
    sync();
    window.addEventListener(WATCH_EVENT, sync);
    window.addEventListener('storage', sync);
    return () => {
      window.removeEventListener(WATCH_EVENT, sync);
      window.removeEventListener('storage', sync);
    };
  }, [userId]);
  return {
    items,
    has: (s: string) => items.includes(s),
    toggle: (s: string) => watchlist(userId).toggle(s),
  };
}

export interface StoredQaItem<A> {
  q: string;
  a?: A;
  err?: unknown;
}

export function usePersistedQaLog<A>(storageKey: string) {
  const [state, setState] = useState<{ key: string; items: StoredQaItem<A>[] }>(() => ({
    key: storageKey,
    items: read<StoredQaItem<A>[]>(storageKey, []),
  }));

  useEffect(() => {
    setState((prev) =>
      prev.key === storageKey ? prev : { key: storageKey, items: read<StoredQaItem<A>[]>(storageKey, []) },
    );
  }, [storageKey]);

  const currentItems =
    state.key === storageKey ? state.items : read<StoredQaItem<A>[]>(storageKey, []);

  const setLog = useCallback(
    (updater: StoredQaItem<A>[] | ((prev: StoredQaItem<A>[]) => StoredQaItem<A>[])) => {
      setState((prev) => {
        const base = prev.key === storageKey ? prev.items : read<StoredQaItem<A>[]>(storageKey, []);
        const next = typeof updater === 'function' ? updater(base) : updater;
        const persistable = next
          .filter((item) => item.a !== undefined)
          .slice(-30)
          .map((item) => ({ q: item.q, a: item.a }));
        write(storageKey, persistable.length ? persistable : undefined);
        return { key: storageKey, items: next };
      });
    },
    [storageKey],
  );

  return [currentItems, setLog] as const;
}

export function clearUserStorage(userId: string) {
  write(`fm-interview-id-${userId}`, undefined);
  write(`fm-interview-log-${userId}`, undefined);
  write(`fm-watch-${userId}`, undefined);
  try {
    const prefixes = [`fm-stock-ask-${userId}-`, `fm-rec-followups-${userId}-`];
    for (let i = localStorage.length - 1; i >= 0; i -= 1) {
      const k = localStorage.key(i);
      if (k && prefixes.some((p) => k.startsWith(p))) localStorage.removeItem(k);
    }
  } catch {
    /* ignore */
  }
  notifyWatch();
}
