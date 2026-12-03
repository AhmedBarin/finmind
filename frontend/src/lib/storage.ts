/** Per-user, per-device storage: interview session, transcript and watchlist. */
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
      return i < 0;
    },
  };
}

export function clearUserStorage(userId: string) {
  write(`fm-interview-id-${userId}`, undefined);
  write(`fm-interview-log-${userId}`, undefined);
  write(`fm-watch-${userId}`, undefined);
}
