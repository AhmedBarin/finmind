/** Friendly aliases over the generated OpenAPI types (npm run api:types). */
import type { components } from './schema';

type S = components['schemas'];

export type User = S['UserResponse'];
export type UserUpdate = S['UserUpdateRequest'];
export type AuthProviders = S['AuthProvidersResponse'];
export type Token = S['TokenResponse'];

export type Profile = S['InvestorProfilePayload'];
export type RiskProfile = S['RiskProfile'];
export type Goal = S['InvestmentGoal'];
export type Horizon = S['InvestmentHorizon'];
export type Experience = S['InvestmentExperience'];
export type InterviewResponse = S['InterviewMessageResponse'];
export type InterviewState = S['InterviewStateView'];
export type SummaryCard = S['HITLSummaryCard'];
export type ExtractedProfile = S['ExtractedProfileParameters'];
/** Request bodies with optional fields (types are generated required-by-default). */
export type ProfileOverrides = Partial<S['ProfileOverrides']>;
export type ConfirmRequest = Omit<S['SessionConfirmRequest'], 'user_overrides'> & { user_overrides: ProfileOverrides | null };
export type ConfirmedProfile = S['ConfirmedProfileResponse'];
export type ConstraintsUpdate = S['ConstraintsUpdateRequest'];
export type AuditEntry = S['ProfileAuditLogRead'];
export type LearnedPreference = S['LearnedPreferenceRead'];
export type ReviewStatus = S['ProfileReviewStatus'];
export type Feedback = S['RecommendationFeedbackRequest']['feedback'];

export type MarketOverview = S['MarketOverviewRead'];
export type MarketStatus = S['MarketStatusRead'];
export type MarketStock = S['MarketStockRead'];
export type MarketIndex = S['MarketIndexRead'];

export type Snapshot = S['TechnicalSnapshotRead-Output'];
export type SnapshotHistory = S['TechnicalSnapshotHistoryRead'];
export type SnapshotComparison = S['TechnicalSnapshotComparisonRead'];
export type PriceHistory = S['StockPriceHistoryRead'];

export type Decision = S['RecommendationDecision'];
export type Confidence = S['ConfidenceLevel'];
export type RecommendationResult = S['RecommendationResult'];
export type Evaluation = S['RecommendationEvaluationResponse'];
export type BatchResponse = S['RecommendationBatchResponse'];
export type RecommendationAudit = S['RecommendationAuditRead'];
export type RecommendationHistory = S['RecommendationHistoryRead'];
export type FamilyResult = S['FamilyResult'];

export type ExplanationFailureReason =
  | 'llm_not_configured'
  | 'model_request_failed'
  | 'invalid_structured_response'
  | 'ungrounded_explanation';
export type Explanation = S['ExplanationResponse'] & {
  /** Optional server-owned reason for a deterministic explanation fallback. */
  failure_reason?: ExplanationFailureReason | null;
};
export type RoutedQuestion = S['RoutedQuestionResponse'];
export type Language = S['ExplanationLanguage'];

export type NewsToolResponse = S['ToolResponse'];
export type NewsArticle = S['NewsToolArticle'];
export type NewsAgentResponse = S['NewsAgentResponse'];
export interface ChatRequest { message: string; thread_id?: string; context_hint?: Record<string, unknown>; }
export interface ChatRecommendationSummary {
  id?: string;
  ticker?: string;
  decision?: Decision;
  confidence?: string;
  reasons?: string[];
  what_would_change_it?: string[];
}
export interface ChatStockQASummary {
  answer?: string;
  facts?: Array<{ label: string; value: string }>;
  data_date?: string | null;
}
export interface ChatNewsSummary {
  status?: string;
  answer?: string;
  citations?: Array<{ article_id: string; title?: string; source_url?: string }>;
}
export interface ChatResponse {
  thread_id: string; language: 'ar' | 'en'; intents: string[]; resolved_tickers: string[];
  reply: string;
  recommendation?: ChatRecommendationSummary | null;
  explanation?: Explanation | null;
  stock_qa?: ChatStockQASummary | null;
  news?: ChatNewsSummary | null;
  alert?: Explanation | null;
  follow_up_suggestions: string[]; limitations: string[]; disclaimer?: string; generated_at: string;
}
export interface ChatHistoryResponse { thread_id: string; turns: Array<{ role: 'user' | 'assistant'; message: string; response?: ChatResponse | null }>; }

export type Rule = S['RuleResponse'];
export type RuleCreate = S['RuleCreateRequest'];
export type RuleUpdate = Partial<S['RuleUpdateRequest']>;
export type RuleType = S['RuleType'];
export type RuleParams = RuleCreate['parameters'];
export type Alert = S['AlertResponse'];

/** /api/v1/monitoring/admin/runs returns an untyped list in the backend. */
export interface MonitoringRun {
  id: string;
  started_at: string | null;
  finished_at: string | null;
  status: string;
  rules_evaluated: number;
  rules_triggered: number;
  rules_skipped: number;
  rules_errored: number;
  error_message: string | null;
}
