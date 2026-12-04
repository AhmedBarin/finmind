/** Low-level HTTP client: bearer token, JSON, and one error type for every failure. */
import { currentLocale, t, tx } from '../lib/i18n';

const TOKEN_KEY = 'fm-token';

function readToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY) ?? sessionStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

let token: string | null = readToken();

export const auth = {
  get token() {
    return token;
  },
  set(next: string | null, remember = true) {
    token = next;
    try {
      localStorage.removeItem(TOKEN_KEY);
      sessionStorage.removeItem(TOKEN_KEY);
      if (next) (remember ? localStorage : sessionStorage).setItem(TOKEN_KEY, next);
    } catch {
      /* storage blocked: the token lives in memory only */
    }
  },
};

export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;
  readonly path: string;

  constructor(status: number, detail: unknown, path: string) {
    super(ApiError.describe(status, detail));
    this.status = status;
    this.detail = detail;
    this.path = path;
  }

  /** Machine-readable code from ``{"detail": {"code": ...}}`` responses. */
  get code(): string | undefined {
    const d = this.detail as { code?: unknown } | null;
    return d && typeof d === 'object' && typeof d.code === 'string' ? d.code : undefined;
  }

  static describe(status: number, detail: unknown): string {
    if (status === 0) return t('Can’t reach the FinMind server. Check that it is running.');
    // Server messages are English. In Arabic show the known ones translated
    // and a plain explanation of the status for the rest.
    if (currentLocale() === 'ar') {
      const text = typeof detail === 'string' ? detail
        : detail && typeof detail === 'object' && !Array.isArray(detail) ? (detail as { code?: string }).code?.replace(/_/g, ' ') : undefined;
      const known = text !== undefined ? tx(text) : undefined;
      if (known !== undefined && known !== text) return known;
      return ApiError.statusText(status);
    }
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) return detail.map((d: { msg?: string }) => d.msg ?? JSON.stringify(d)).join('; ');
    if (detail && typeof detail === 'object') {
      const code = (detail as { code?: string }).code;
      return code ? code.replace(/_/g, ' ') : JSON.stringify(detail);
    }
    return `Request failed (${status})`;
  }

  static statusText(status: number): string {
    switch (status) {
      case 400: case 422: return t('Some of the details sent aren’t valid. Check them and try again.');
      case 401: return t('Your session has ended. Sign in again.');
      case 403: return t('You don’t have access to this.');
      case 404: return t('This wasn’t found.');
      case 409: return t('This conflicts with something that already exists.');
      case 429: return t('Too many requests. Wait a moment and try again.');
      case 503: return t('This service isn’t available right now');
      default: return t('Request failed ({status})', { status });
    }
  }
}

type Listener = () => void;
const unauthorized = new Set<Listener>();
export function onUnauthorized(fn: Listener): () => void {
  unauthorized.add(fn);
  return () => unauthorized.delete(fn);
}

export type Query = Record<string, string | number | boolean | null | undefined>;

export async function request<T>(
  method: 'GET' | 'POST' | 'PATCH' | 'DELETE',
  path: string,
  options: { body?: unknown; query?: Query; anonymous?: boolean } = {},
): Promise<T> {
  let url = path;
  if (options.query) {
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(options.query)) {
      if (v !== undefined && v !== null && v !== '') q.set(k, String(v));
    }
    const s = q.toString();
    if (s) url += `?${s}`;
  }
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (options.body !== undefined) headers['Content-Type'] = 'application/json';
  if (!options.anonymous && token) headers.Authorization = `Bearer ${token}`;

  let res: Response;
  try {
    res = await fetch(url, {
      method,
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    });
  } catch {
    throw new ApiError(0, null, path);
  }
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }
  if (!res.ok) {
    const detail = data && typeof data === 'object' && 'detail' in data ? (data as { detail: unknown }).detail : data;
    if (res.status === 401 && !options.anonymous) unauthorized.forEach((fn) => fn());
    throw new ApiError(res.status, detail, path);
  }
  return data as T;
}
