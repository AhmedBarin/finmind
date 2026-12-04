/** Every backend route the UI calls, in one typed place. */
import { request, type Query } from './client';
import { currentLocale } from '../lib/i18n';
import type * as T from './types';

const V1 = '/api/v1';
const get = <R>(p: string, query?: Query) => request<R>('GET', p, { query });
const post = <R>(p: string, body: unknown = {}) => request<R>('POST', p, { body });

export const api = {
  auth: {
    providers: () => request<T.AuthProviders>('GET', `${V1}/auth/providers`, { anonymous: true }),
    register: (email: string, password: string, full_name: string) =>
      request<T.User>('POST', `${V1}/auth/register`, { body: { email, password, full_name }, anonymous: true }),
    login: (email: string, password: string) =>
      request<T.Token>('POST', `${V1}/auth/login`, { body: { email, password }, anonymous: true }),
    me: () => get<T.User>(`${V1}/auth/me`),
    updateMe: (body: T.UserUpdate) => request<T.User>('PATCH', `${V1}/auth/me`, { body }),
    deleteMe: () => request<void>('DELETE', `${V1}/auth/me`),
  },
  investor: {
    message: (session_id: string, message: string) =>
      post<T.InterviewResponse>(`${V1}/investor/interview/message`, { session_id, message }),
    session: (id: string) => get<T.InterviewResponse>(`${V1}/investor/interview/sessions/${id}`),
    activeProfile: () => get<T.Profile>(`${V1}/investor/profile/active`),
    confirm: (body: T.ConfirmRequest) => post<T.ConfirmedProfile>(`${V1}/investor/profile/confirm`, body),
    updateConstraints: (body: T.ConstraintsUpdate) =>
      request<T.Profile>('PATCH', `${V1}/investor/profile/constraints`, { body }),
    audit: (limit = 100) => get<T.AuditEntry[]>(`${V1}/investor/profile/audit`, { limit }),
    reviewStatus: () => get<T.ReviewStatus>(`${V1}/investor/profile/review-status`),
    preferences: () => get<T.LearnedPreference[]>(`${V1}/investor/preferences`),
    feedback: (feedback: T.Feedback, ticker: string) =>
      post<T.LearnedPreference>(`${V1}/investor/feedback`, { feedback, ticker }),
  },
  market: {
    overview: () => get<T.MarketOverview>(`${V1}/market/overview`),
  },
  technical: {
    latest: (t: string) => get<T.Snapshot>(`${V1}/technical/${encodeURIComponent(t)}/snapshots/latest`),
    history: (t: string, limit = 120) =>
      get<T.SnapshotHistory>(`${V1}/technical/${encodeURIComponent(t)}/snapshots`, { limit }),
    compare: (t: string, first: string, second: string) =>
      get<T.SnapshotComparison>(`${V1}/technical/${encodeURIComponent(t)}/snapshots/compare`, { first, second }),
    prices: (t: string, from: string, limit = 500) =>
      get<T.PriceHistory>(`${V1}/technical/${encodeURIComponent(t)}/prices`, { from, limit }),
  },
  recs: {
    batch: (tickers?: string[]) => post<T.BatchResponse>(`${V1}/recommendations/batch`, tickers ? { tickers } : {}),
    history: (limit = 200) => get<T.RecommendationHistory>(`${V1}/recommendations/history`, { limit }),
  },
  explain: {
    // Explanations come in the UI language. Follow-ups leave it out: the
    // server answers in the language of the question.
    recommendation: (recommendation: T.RecommendationResult, thread_id?: string) =>
      post<T.Explanation>(`${V1}/explanations/recommendation`, { recommendation, thread_id, language: currentLocale() }),
    alert: (alert: T.Alert) => post<T.Explanation>(`${V1}/explanations/alert`, { alert, language: currentLocale() }),
    followUp: (body: {
      question: string;
      subject_type: 'recommendation' | 'alert' | 'stock_qa';
      subject_id?: string;
      prior_context?: Record<string, unknown>;
      thread_id: string;
    }) => post<T.Explanation>(`${V1}/explanations/follow-up`, body),
    question: (question: string, tickers: string[], language: T.Language) =>
      post<T.RoutedQuestion>(`${V1}/explanations/question`, { question, tickers, language }),
  },
  news: {
    // The news tool takes at most 20 tickers per call, so the EGX30 feed is
    // fetched in chunks and merged newest first.
    recent: async (tickers: string[], lookback_hours: number): Promise<T.NewsToolResponse> => {
      const chunks: string[][] = [];
      for (let i = 0; i < tickers.length; i += NEWS_TICKERS_PER_CALL) chunks.push(tickers.slice(i, i + NEWS_TICKERS_PER_CALL));
      const parts = await Promise.all((chunks.length ? chunks : [[]]).map((chunk) =>
        post<T.NewsToolResponse>('/news/recent', { tickers: chunk, lookback_hours, limit: 20 })));
      return mergeNewsResponses(parts, 20);
    },
    search: (body: { query: string; tickers: string[]; start_at: string; end_at: string; limit: number }) =>
      post<T.NewsToolResponse>('/news/search', body),
    company: (ticker: string) =>
      post<T.NewsToolResponse>(`/news/companies/${encodeURIComponent(ticker)}/news`, { limit: 20 }),
    ask: (message: string, language: 'ar' | 'en') => post<T.NewsAgentResponse>('/news/ask', { message, language }),
  },
  chat: {
    send: (body: T.ChatRequest) => post<T.ChatResponse>(`${V1}/chat`, body),
    history: (threadId: string) => get<T.ChatHistoryResponse>(`${V1}/chat/threads/${encodeURIComponent(threadId)}`),
  },
  monitoring: {
    rules: () => get<T.Rule[]>(`${V1}/monitoring/rules`),
    createRule: (body: T.RuleCreate) => post<T.Rule>(`${V1}/monitoring/rules`, body),
    updateRule: (id: string, body: T.RuleUpdate) => request<T.Rule>('PATCH', `${V1}/monitoring/rules/${id}`, { body }),
    deleteRule: (id: string) => request<void>('DELETE', `${V1}/monitoring/rules/${id}`),
    alerts: () => get<T.Alert[]>(`${V1}/monitoring/alerts`, { limit: 100 }),
    ack: (id: string) => post(`${V1}/monitoring/alerts/${id}/acknowledge`),
    runs: (limit = 20) => get<T.MonitoringRun[]>(`${V1}/monitoring/admin/runs`, { limit }),
    runNow: () => post(`${V1}/monitoring/admin/run`),
  },
};

export const NEWS_TICKERS_PER_CALL = 20;

/** Merge chunked news responses: unique articles, newest first, worst status wins. */
export function mergeNewsResponses(parts: T.NewsToolResponse[], limit: number): T.NewsToolResponse {
  const first = parts[0]!;
  if (parts.length === 1) return first;
  const seen = new Set<string>();
  const articles = parts.flatMap((p) => p.data.articles)
    .filter((a) => (seen.has(a.article_id) ? false : (seen.add(a.article_id), true)))
    .sort((a, b) => Date.parse(b.published_at ?? '') - Date.parse(a.published_at ?? ''))
    .slice(0, limit);
  const status = parts.find((p) => p.status === 'unavailable')?.status
    ?? parts.find((p) => p.status === 'partial')?.status
    ?? (articles.length ? 'ok' : first.status);
  return {
    ...first,
    status,
    data: { ...first.data, articles, coverage_status: articles.length && first.data.coverage_status === 'no_relevant_news' ? 'available' : first.data.coverage_status },
    warnings: [...new Set(parts.flatMap((p) => p.warnings))],
    errors: [...new Set(parts.flatMap((p) => p.errors))],
  };
}
