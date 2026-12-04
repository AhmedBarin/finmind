/** Interview session state: server state from the Investor Agent plus the local transcript. */
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useCallback, useMemo, useState } from 'react';
import { ApiError } from '../../api/client';
import { api } from '../../api/endpoints';
import type { InterviewResponse } from '../../api/types';
import { t } from '../../lib/i18n';
import { interviewStore, type ChatLine } from '../../lib/storage';
import { useSession } from '../../lib/session';

export const WELCOME_AR = 'أهلاً بك في FinMind. لبدء إعداد ملفك الاستثماري في البورصة المصرية، ما هو هدفك الأساسي من الاستثمار؟ (الحفاظ على رأس المال، تحقيق دخل دوري من التوزيعات، تنمية رأس المال على المدى المتوسط والطويل، أم المضاربة السريعة؟)';

export const DIMENSIONS = [
  ['investment_goal', 'Goal'], ['investment_horizon', 'Horizon'], ['risk_profile', 'Risk'], ['investment_experience', 'Experience'],
  ['restrictions', 'Restrictions'],
] as const;

/** Quick replies. Each contains words the keyword extractor recognises (investor/extraction.py),
 *  so they work with or without an LLM configured. */
export const QUICK: Record<string, string[]> = {
  investment_goal: ['تنمية رأس المال', 'دخل دوري من التوزيعات', 'الحفاظ على رأس المال', 'مضاربة سريعة'],
  investment_horizon: ['طويل الأجل (أكثر من نصف سنة)', 'متوسط الأجل (من شهر إلى 6 شهور)', 'قصير الأجل (أيام إلى أسابيع)'],
  risk_profile: ['فلوس فايضة وأتحمل تقلبات معقولة', 'فائض كبير وأقبل المخاطرة العالية', 'فلوس طوارئ وأنا متحفظ'],
  investment_experience: ['خبرة متوسطة من سنة إلى 3 سنوات', 'مبتدئ، أقل من سنة', 'متقدم، أكثر من 3 سنوات'],
  restrictions: ['لا يوجد أي قيود', 'استبعاد قطاع البنوك', 'استبعاد قطاع التبغ'],
};

export function useInterview() {
  const { user } = useSession();
  const store = useMemo(() => interviewStore(user?.id ?? 'anon'), [user?.id]);
  const qc = useQueryClient();
  const [log, setLog] = useState<ChatLine[]>(() => store.log());
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Only resume from the server when this device already had a transcript on
  // mount. During a live interview the POST responses are the source of truth;
  // fetching then could race the first checkpoint and 404.
  const [resuming, setResuming] = useState(() => store.log().length > 0);

  const session = useQuery({
    queryKey: ['interview', store.id()],
    enabled: resuming,
    staleTime: Infinity,
    queryFn: async (): Promise<InterviewResponse | null> => {
      try {
        const r = await api.investor.session(store.id());
        if (r.state.is_confirmed) { store.reset(); setLog([]); setResuming(false); return null; }
        return r;
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) { store.reset(); setLog([]); setResuming(false); return null; }
        throw e;
      }
    },
  });

  const push = useCallback((line: ChatLine) => { store.push(line); setLog(store.log()); }, [store]);

  const send = useCallback(async (text: string) => {
    if (sending || !text.trim()) return;
    if (!store.log().length) push({ who: 'bot', text: WELCOME_AR });
    push({ who: 'me', text });
    setSending(true);
    setError(null);
    try {
      const r = await api.investor.message(store.id(), text);
      qc.setQueryData(['interview', store.id()], r);
      push({ who: r.state.detected_conflicts.length ? 'clar' : 'bot', text: r.agent_message_ar });
    } catch (e) {
      push({ who: 'clar', text: 'تعذّر إرسال إجابتك. حاول مرة أخرى.' });
      setError(e instanceof ApiError && e.status === 503 ? t('The interview service isn’t available. Check the server logs.') : e instanceof Error ? e.message : t('Failed'));
    } finally {
      setSending(false);
    }
  }, [sending, store, push, qc]);

  const reset = useCallback(() => {
    qc.removeQueries({ queryKey: ['interview'] });
    store.reset();
    setLog([]);
    setResuming(false);
  }, [store, qc]);

  const data = session.data ?? null;
  return {
    id: store.id(),
    log,
    state: data?.state ?? null,
    card: data?.summary_card ?? null,
    loading: resuming && session.isPending,
    loadError: session.error,
    sending,
    error,
    send,
    reset,
  };
}
