/* FinMind API client. One place for auth headers, errors and endpoint paths. */
(function () {
  'use strict';
  const TOKEN_KEY = 'fm-token';

  function readToken() {
    try { return localStorage.getItem(TOKEN_KEY) || sessionStorage.getItem(TOKEN_KEY); } catch (e) { return null; }
  }
  function writeToken(token, remember) {
    try {
      localStorage.removeItem(TOKEN_KEY); sessionStorage.removeItem(TOKEN_KEY);
      if (token) (remember ? localStorage : sessionStorage).setItem(TOKEN_KEY, token);
    } catch (e) { /* storage blocked: token lives only in memory */ }
    memToken = token;
  }
  let memToken = readToken();

  class ApiError extends Error {
    constructor(status, detail, path) {
      super(ApiError.message(status, detail));
      this.status = status; this.detail = detail; this.path = path;
    }
    static message(status, detail) {
      if (status === 0) return 'Can’t reach the FinMind server. Check that it is running.';
      if (typeof detail === 'string') return detail;
      if (detail && typeof detail === 'object') {
        if (Array.isArray(detail)) return detail.map(d => d.msg || JSON.stringify(d)).join('; ');
        if (detail.code) return detail.code.replace(/_/g, ' ');
        return JSON.stringify(detail);
      }
      return `Request failed (${status})`;
    }
  }

  let onUnauthorized = () => {};

  async function request(method, path, body, { auth = true, query } = {}) {
    let url = path;
    if (query) {
      const q = new URLSearchParams();
      Object.entries(query).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== '') q.set(k, v); });
      const s = q.toString(); if (s) url += '?' + s;
    }
    const headers = { Accept: 'application/json' };
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (auth && memToken) headers.Authorization = 'Bearer ' + memToken;
    let res;
    try {
      res = await fetch(url, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });
    } catch (e) {
      throw new ApiError(0, null, path);
    }
    if (res.status === 204) return null;
    let data = null;
    const text = await res.text();
    if (text) { try { data = JSON.parse(text); } catch (e) { data = text; } }
    if (!res.ok) {
      const detail = data && typeof data === 'object' && 'detail' in data ? data.detail : data;
      if (res.status === 401 && auth) onUnauthorized();
      throw new ApiError(res.status, detail, path);
    }
    return data;
  }

  const get = (p, o) => request('GET', p, undefined, o);
  const post = (p, b, o) => request('POST', p, b === undefined ? {} : b, o);
  const patch = (p, b, o) => request('PATCH', p, b, o);
  const del = (p, o) => request('DELETE', p, undefined, o);

  const V1 = '/api/v1';
  window.FMApi = {
    ApiError,
    hasToken: () => !!memToken,
    setToken: writeToken,
    onUnauthorized(fn) { onUnauthorized = fn; },

    auth: {
      register: (email, password, full_name) => post(`${V1}/auth/register`, { email, password, full_name }, { auth: false }),
      login: (email, password) => post(`${V1}/auth/login`, { email, password }, { auth: false }),
      me: () => get(`${V1}/auth/me`),
    },
    investor: {
      message: (session_id, message) => post(`${V1}/investor/interview/message`, { session_id, message }),
      session: (id) => get(`${V1}/investor/interview/sessions/${id}`),
      activeProfile: () => get(`${V1}/investor/profile/active`),
      confirm: (body) => post(`${V1}/investor/profile/confirm`, body),
      updateConstraints: (body) => patch(`${V1}/investor/profile/constraints`, body),
      history: () => get(`${V1}/investor/profile/history`),
      audit: (limit = 100) => get(`${V1}/investor/profile/audit`, { query: { limit } }),
      reviewStatus: () => get(`${V1}/investor/profile/review-status`),
      preferences: () => get(`${V1}/investor/preferences`),
      feedback: (feedback, ticker) => post(`${V1}/investor/feedback`, { feedback, ticker }),
    },
    market: {
      overview: () => get(`${V1}/market/overview`),
    },
    technical: {
      latest: (t) => get(`${V1}/technical/${encodeURIComponent(t)}/snapshots/latest`),
      history: (t, query) => get(`${V1}/technical/${encodeURIComponent(t)}/snapshots`, { query }),
      compare: (t, first, second) => get(`${V1}/technical/${encodeURIComponent(t)}/snapshots/compare`, { query: { first, second } }),
      prices: (t, query) => get(`${V1}/technical/${encodeURIComponent(t)}/prices`, { query }),
    },
    recs: {
      evaluate: (ticker) => post(`${V1}/recommendations`, { ticker }),
      batch: (tickers) => post(`${V1}/recommendations/batch`, tickers ? { tickers } : {}),
      history: (query) => get(`${V1}/recommendations/history`, { query }),
      audit: (id) => get(`${V1}/recommendations/${id}`),
    },
    explain: {
      recommendation: (recommendation, thread_id) => post(`${V1}/explanations/recommendation`, { recommendation, thread_id }),
      alert: (alert) => post(`${V1}/explanations/alert`, { alert }),
      followUp: (body) => post(`${V1}/explanations/follow-up`, body),
      stockQa: (question, tickers, language) => post(`${V1}/explanations/stock-qa`, { question, tickers, language }),
      question: (question, tickers, language) => post(`${V1}/explanations/question`, { question, tickers, language }),
    },
    news: {
      recent: (tickers, lookback_hours) => post('/news/recent', { tickers, lookback_hours, limit: 20 }),
      search: (body) => post('/news/search', body),
      // The route validates the body before copying the path ticker, so send it in both.
      company: (ticker, body) => post(`/news/companies/${encodeURIComponent(ticker)}/news`, { ticker, ...(body || {}) }),
      ask: (message, language) => post('/news/ask', { message, language }),
    },
    monitoring: {
      rules: () => get(`${V1}/monitoring/rules`),
      createRule: (body) => post(`${V1}/monitoring/rules`, body),
      updateRule: (id, body) => patch(`${V1}/monitoring/rules/${id}`, body),
      deleteRule: (id) => del(`${V1}/monitoring/rules/${id}`),
      alerts: (query) => get(`${V1}/monitoring/alerts`, { query }),
      ack: (id) => post(`${V1}/monitoring/alerts/${id}/acknowledge`),
      runs: (limit = 20) => get(`${V1}/monitoring/admin/runs`, { query: { limit } }),
      runNow: () => post(`${V1}/monitoring/admin/run`),
    },
  };
})();
