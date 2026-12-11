import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ApiError } from '../../api/client';
import { api } from '../../api/endpoints';
import { keys, useMarket } from '../../api/hooks';
import type { Evaluation, Explanation } from '../../api/types';
import { usePageMeta } from '../../components/Layout';
import { useOverlays } from '../../components/overlays';
import { RichLine, RichText } from '../../components/RichText';
import { DecisionPill, ErrorBox, GateList, Icon, MarketStatusBadge, Motif, Notice, PageHead, PageSkeleton, Ring, Skeleton, Typing } from '../../components/ui';
import { companyName, enumText, FAMILIES, gatesFor, HAS_RESULT, limitationText, notAdvice, RISK, sectorName } from '../../lib/domain';
import { currentLocale, t, tx } from '../../lib/i18n';
import { f0, f1, f2, fdy, isArabic, symbolOf, tickerOf } from '../../lib/format';
import { useOptionalUserId, useSession } from '../../lib/session';
import { usePersistedQaLog, useWatchlist } from '../../lib/storage';
import { useFeedback } from './RecCard';

export function ExplainUnavailable({ error }: { error: unknown }) {
  const detail = error instanceof Error ? error.message : '';
  const notConfigured = error instanceof ApiError && error.status === 503 && /not configured/i.test(detail);
  const arLocale = currentLocale() === 'ar';
  return <Notice tone="warn"><b>{arLocale ? (notConfigured ? 'خدمة الشرح غير متاحة.' : 'تعذر إنشاء الشرح.') : (notConfigured ? 'Explanation service unavailable.' : 'Explanation could not be generated.')}</b>{' '}
    {arLocale ? (notConfigured ? 'نموذج الشرح غير مُعدّ، لكن التوصية أعلاه ما زالت متاحة.' : 'التوصية أعلاه ما زالت متاحة؛ حاول مرة أخرى لاحقاً.') : (notConfigured ? 'The explanation model is not configured. The recommendation above is still valid.' : 'The recommendation above is still available; try again later.')}</Notice>;
}

function ExplanationStatus({ x }: { x: Explanation }) {
  if (x.status !== 'unavailable' && !x.failure_reason) return null;
  const arLocale = currentLocale() === 'ar';
  const labels: Record<string, string> = arLocale ? {
    llm_not_configured: 'نموذج الشرح غير مُعدّ.',
    model_request_failed: 'تعذر الوصول إلى نموذج الشرح.',
    invalid_structured_response: 'أعاد نموذج الشرح استجابة غير صالحة.',
    ungrounded_explanation: 'تعذر ربط الشرح بالبيانات المسجلة.',
  } : {
    llm_not_configured: 'Explanation model is not configured.',
    model_request_failed: 'The explanation model request failed.',
    invalid_structured_response: 'The explanation model returned an invalid response.',
    ungrounded_explanation: 'The generated explanation could not be grounded in the recorded data.',
  };
  return <Notice tone="warn"><b>{labels[x.failure_reason ?? ''] ?? (arLocale ? 'الشرح غير متاح.' : 'Explanation unavailable.')}</b>{' '}
    {arLocale ? 'يظهر أدناه شرح حتمي من النتيجة المسجلة، ولم يتغير قرار التوصية.' : 'A deterministic explanation from the recorded result is shown below. The recommendation itself was not changed.'}</Notice>;
}

export function RecDetail() {
  const sym = symbolOf(useParams().symbol);
  usePageMeta(['Recommendations', sym]);
  const { user, profile } = useSession();
  const { toast } = useOverlays();
  const watch = useWatchlist(user?.id ?? 'anon');
  const watching = watch.has(sym);
  const market = useMarket();
  const qc = useQueryClient();
  const fb = useFeedback(sym);
  const evaluation = useQuery({
    queryKey: ['evaluation', sym],
    queryFn: async () => {
      const ev = (await api.recs.batch([tickerOf(sym)])).evaluations[0]!;
      qc.setQueryData<Record<string, Evaluation>>(keys.evaluations, (m) => (m ? { ...m, [sym]: ev } : m));
      return ev;
    },
    // Show the list's evaluation at once (so the page, and its title for the
    // view-transition morph, render immediately) while the fresh one loads.
    placeholderData: () => qc.getQueryData<Record<string, Evaluation>>(keys.evaluations)?.[sym],
  });
  const ev = evaluation.data;
  // The explanation and follow-ups wait for the fresh record, so the model is
  // asked once, about the record the page settles on.
  const fresh = !!ev && !evaluation.isPlaceholderData;
  const thread = fresh ? `rec-${ev.recommendation_id}` : '';
  const explanation = useQuery({
    queryKey: ['explanation', ev?.recommendation_id, currentLocale()],
    enabled: fresh,
    retry: false,
    staleTime: Infinity,
    queryFn: () => api.explain.recommendation(ev!.result, thread),
  });

  if (evaluation.isPending) return <PageSkeleton />;
  if (evaluation.error) return <ErrorBox error={evaluation.error} onRetry={() => void evaluation.refetch()} />;
  const r = ev!.result, has = HAS_RESULT.includes(r.decision), s = market.data?.stocks.find((x) => x.symbol === sym), ind = r.indicators ?? {};

  return (
    <>
      <PageHead back={['/recommendations', t('Recommendations')]} eyebrow={`${s?.sector ? sectorName(s.sector) : 'EGX'} · data ${fdy(r.trading_date)}`}
        title={companyName(s) || sym} hero lead={has ? t('Why FinMind reached this result, with every input it used.') : t('Why this stock has no recommendation today.')}
        actions={<>
          <MarketStatusBadge status={market.data?.market_status} />
          <button className={`btn${watching ? ' on' : ''}`} onClick={() => {
            const added = watch.toggle(sym);
            toast(added ? t('{sym} added to your watchlist on this device', { sym }) : t('{sym} removed from your watchlist', { sym }));
          }}><Icon name="star" />{watching ? t('Watching') : t('Watch')}</button>
          <Link className="btn" to={`/markets/${sym}`}>{t('Stock page')}</Link>
          {has && <>
            <button className={`btn${fb.given === 'good_timing' ? ' on' : ''}`} onClick={() => void fb.send('good_timing')}><Icon name="thumbUp" />{t('Useful')}</button>
            <button className={`btn${fb.given === 'not_interested' ? ' on' : ''}`} onClick={() => void fb.send('not_interested')}><Icon name="thumbDn" />{t('Not for me')}</button>
          </>}
        </>} />
      <section className="surface-main"><Motif />
        <div className="grid g4 keep2" style={{ alignItems: 'center' }}>
          <div className="stack" style={{ gap: 10 }}><div className="eyebrow">{t('Decision')}</div><div><DecisionPill decision={r.decision} large /></div></div>
          <div className="stack" style={{ gap: 6 }}><div className="eyebrow">{t('Confidence')}</div><div className="big">{has ? enumText(r.confidence) : '—'}</div></div>
          <div className="stack" style={{ gap: 6 }}><div className="eyebrow">{t('Setup score')}</div><div className="row" style={{ gap: 14 }}>{r.setup_score != null ? <><Ring value={r.setup_score} size={56} stroke={5} /><span className="meta">{t('of 100')}</span></> : <div className="big">—</div>}</div></div>
          <div className="stack" style={{ gap: 6 }}><div className="eyebrow">{t('Regime')}</div><div className="h2">{r.regime ? enumText(r.regime) : t('Unknown')}</div></div>
        </div>
      </section>
      <div className="grid g2" style={{ alignItems: 'start' }}>
        <section className="plain"><div className="cardhead"><div><h2 className="h2">{t('Gates')}</h2><p className="meta">{t('Applied in order. A failed hard gate stops the evaluation.')}</p></div></div><GateList gates={gatesFor(r, profile)} /></section>
        <div className="stack" style={{ gap: 'var(--gap)' }}>
          <section className="plain">
            <div className="cardhead"><div><h2 className="h2">{t('Family scores')}</h2><p className="meta">{t('0 to 100 · the marker is your profile’s minimum')}</p></div></div>
            {FAMILIES.map(([k, n]) => {
              const f = r.families[k] ?? {};
              return (
                <div className="fam" key={k}><span>{n}</span>
                  <div className="meter" style={{ position: 'relative' }}>
                    <i style={{ width: `${Math.max(0, Math.min(100, f.score ?? 0))}%`, background: f.passed ? 'var(--accent)' : 'var(--warn)' }} />
                    {f.min_required != null && <b style={{ position: 'absolute', top: -3, bottom: -3, width: 2, background: 'var(--ink)', insetInlineStart: `${f.min_required}%` }} />}
                  </div>
                  <b className="num" style={{ textAlign: 'end' }}>{f.score != null ? f0(f.score) : '—'}</b>
                </div>
              );
            })}
          </section>
          {(r.what_would_change_it?.length ?? 0) > 0 && (
            <section className="plain"><div className="cardhead"><div><h2 className="h2">{t('What would change it')}</h2><p className="meta">{t('From the engine’s rules')}</p></div></div>
              <ul className="why">{r.what_would_change_it!.map((w) => <li key={w}>{tx(w)}</li>)}</ul></section>
          )}
          <section className="plain"><div className="cardhead"><div><h2 className="h2">Data used</h2><p className="meta">The main data behind this result</p></div></div>
            <dl className="kv">
              <div><dt>{t('Risk profile')}</dt><dd>{RISK[profile!.risk_profile]}</dd></div>
              <div><dt>{t('Data as of')}</dt><dd>{fdy(r.data_quality.last_price_date)}</dd></div>
              <div><dt>{t('Data status')}</dt><dd>{enumText(r.data_quality.price_status)}</dd></div>
              <div><dt>Close · RSI · ADX</dt><dd>{f2(ind.close)} · {f1(ind.rsi14)} · {f1(ind.adx14)}</dd></div>
            </dl></section>
        </div>
      </div>
      <section className="plain"><div className="grid g-side" style={{ alignItems: 'start' }}>
        <div className="stack">
          <div className="row between"><h2 className="h2">{t('Explanation')}</h2><span className="pill acc">{t('Explanation agent')}</span></div>
          {explanation.isPending ? <Skeleton height={90} /> : explanation.error ? <ExplainUnavailable error={explanation.error} /> : <><ExplanationStatus x={explanation.data!} /><ExplanationText x={explanation.data!} /></>}
        </div>
        {fresh ? <FollowUps ev={ev!} thread={thread} /> : <Skeleton height={160} />}
      </div></section>
      <Notice>{notAdvice()}</Notice>
    </>
  );
}

/** Right-to-left only for Arabic text: English answers (an English follow-up
 * question gets one) read left-to-right. */
const ar = (text: string, base = '') => [base, isArabic(text) ? 'ar' : ''].filter(Boolean).join(' ');

export function ExplanationText({ x }: { x: Explanation }) {
  const body = x.explanation || x.summary;
  return (
    <>
      <RichText text={body} className={ar(body)} style={{ fontSize: 17 }} />
      {x.facts.length > 0 && <ul className={ar(x.facts.join(' '), 'why')}>{x.facts.map((f) => <li key={f}><RichLine text={f} /></li>)}</ul>}
      {x.limitations.length > 0 && <p className="meta">{x.limitations.map(limitationText).join(' ')}</p>}
      <p className={ar(x.disclaimer, 'meta')}>{x.disclaimer}</p>
    </>
  );
}

export function FollowUps({ ev, thread }: { ev: Evaluation; thread: string }) {
  const userId = useOptionalUserId();
  const [log, setLog] = usePersistedQaLog<Explanation>(
    `fm-rec-followups-${userId}-${ev.recommendation_id}`,
  );
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { if (box.current) box.current.scrollTop = box.current.scrollHeight; }, [log, busy]);
  const ask = async (q: string) => {
    setBusy(true);
    setLog((l) => [...l, { q }]);
    try {
      const a = await api.explain.followUp({ question: q, subject_type: 'recommendation', subject_id: ev.recommendation_id, prior_context: { recommendation: ev.result }, thread_id: thread });
      setLog((l) => [...l.slice(0, -1), { q, a }]);
    } catch (err) {
      setLog((l) => [...l.slice(0, -1), { q, err }]);
    } finally { setBusy(false); }
  };
  return (
    <div className="stack" style={{ gap: 14 }}>
      <h3 className="h3">{t('Ask a follow-up')}</h3>
      <span className="linkchip"><Icon name="recs" />{t('Linked to this record')}</span>
      <div className="chat" ref={box} style={{ maxHeight: 300 }}>
        {log.map((m, i) => (
          <div key={i} style={{ display: 'contents' }}>
            <div className="msg me">{m.q}</div>
            {m.a && <div className={ar(m.a.explanation || m.a.summary, 'msg')}>{m.a.status === 'unavailable' && <b>{currentLocale() === 'ar' ? 'شرح حتمي: ' : 'Fallback explanation: '}</b>}<RichText text={m.a.explanation || m.a.summary} /><span className="disc">{m.a.disclaimer}</span></div>}
            {m.err !== undefined && <div className="msg">{m.err instanceof ApiError && m.err.status === 503 ? t('Follow-ups need the explanation agent, which isn’t configured on this server.') : m.err instanceof Error ? m.err.message : t('Failed')}</div>}
          </div>
        ))}
        {busy && <Typing />}
      </div>
      <div className="chips">{[t('What would change this result?'), t('Which gate was closest to failing?')].map((q) => <button key={q} className="chip" disabled={busy} onClick={() => void ask(q)}>{q}</button>)}</div>
      <form className="composer" onSubmit={(e) => { e.preventDefault(); if (text.trim()) { void ask(text.trim()); setText(''); } }}>
        <input className="input" value={text} onChange={(e) => setText(e.target.value)} placeholder={t('Ask a follow-up')} maxLength={4000} />
        <button className="btn primary" disabled={busy || !text.trim()}>{t('Send')}</button>
      </form>
      <p className="meta">{t('Follow-ups reuse this result. They never change the decision.')}</p>
    </div>
  );
}
