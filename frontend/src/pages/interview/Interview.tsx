import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { usePageMeta } from '../../components/Layout';
import { useOverlays } from '../../components/overlays';
import { ErrorBox, Icon, Logo, Notice, PageHead, PageSkeleton, Typing } from '../../components/ui';
import { EXPERIENCE, GOAL, HORIZON, RISK } from '../../lib/domain';
import { t, tx } from '../../lib/i18n';
import { useSession } from '../../lib/session';
import { DIMENSIONS, QUICK, useInterview, WELCOME_AR } from './useInterview';

/** Short draft label for the restrictions topic, e.g. "2 excluded · 1 preferred". */
export function restrictionsLabel(p: { excluded_sectors: string[]; excluded_tickers: string[]; preferred_sectors: string[] }): string {
  const excluded = p.excluded_sectors.length + p.excluded_tickers.length;
  const parts = [excluded && t('{n} excluded', { n: excluded }), p.preferred_sectors.length && t('{n} preferred', { n: p.preferred_sectors.length })].filter(Boolean);
  return parts.length ? parts.join(' · ') : t('None');
}

export function Interview() {
  usePageMeta(['Account', 'Interview']);
  const { profile } = useSession();
  const { toast, confirm } = useOverlays();
  const iv = useInterview();
  const [text, setText] = useState('');
  // Only offer "resume or start over" for an interview left unfinished earlier,
  // not after the first answer of a new one.
  const [showResume, setShowResume] = useState(() => iv.log.length > 0);
  const chat = useRef<HTMLDivElement>(null);

  useEffect(() => { if (chat.current) chat.current.scrollTop = chat.current.scrollHeight; }, [iv.log, iv.sending]);
  useEffect(() => { if (iv.error) toast(iv.error); }, [iv.error, toast]);

  if (iv.loading) return <PageSkeleton />;
  if (iv.loadError) return <ErrorBox error={iv.loadError} />;

  const step = iv.state?.current_step ?? 'investment_goal';
  const answered = iv.state ? DIMENSIONS.filter(([k]) => !iv.state!.missing_dimensions.includes(k)).length : 0;
  const done = !!iv.card;
  const p = iv.card?.extracted_parameters;
  const values: Record<string, string | undefined> = p ? {
    investment_goal: GOAL[p.investment_goal], investment_horizon: HORIZON[p.investment_horizon],
    risk_profile: RISK[p.risk_profile], investment_experience: EXPERIENCE[p.investment_experience],
    restrictions: restrictionsLabel(p),
  } : {};
  const lines = iv.log.length ? iv.log : [{ who: 'bot' as const, text: WELCOME_AR }];
  const options = iv.sending || done ? [] : QUICK[step] ?? [];
  const startOver = () => confirm({
    title: t('Start the interview over?'), text: t('Your answers in this interview will be discarded. A confirmed profile is not affected.'),
    okLabel: t('Start over'), onOk: () => { iv.reset(); toast(t('Started a new interview.')); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); const v = text.trim(); if (v) { setText(''); void iv.send(v); } };

  return (
    <>
      <PageHead eyebrow={profile ? t('Retake · creates a new profile version') : t('Step 3 of 4 · About 3 minutes')} title={t('Tell FinMind how you invest')}
        lead={t('Answer in Arabic by tapping an option or typing in your own words. FinMind turns your answers into a profile draft you can edit before confirming.')} />
      {showResume && iv.log.length > 0 && !done && (
        <div className="banner">
          <div className="row" style={{ gap: 16 }}><span className="pill acc">{t('Saved')}</span>
            <div><b>{t('You’ve answered {a} of {n} topics', { a: answered, n: DIMENSIONS.length })}</b><div className="meta">{t('Your answers are kept on the server until you confirm or start over.')}</div></div></div>
          <div className="row"><button className="btn ghost" onClick={startOver}>{t('Start over')}</button><button className="btn primary" onClick={() => setShowResume(false)}>{t('Continue')}</button></div>
        </div>
      )}
      <div className="grid g-side">
        <section className="card solid" style={{ display: 'flex', flexDirection: 'column', gap: 18, height: 'min(680px, calc(100vh - 220px))', minHeight: 520 }}>
          <div className="row between">
            <div className="row">
              <span className="avatar" style={{ background: 'var(--ink)', color: 'var(--bg)', width: 40, height: 40 }}><Logo size={16} /></span>
              <div><b>{t('FinMind interviewer')}</b><div className="meta">{t('Arabic · structured answers')}</div></div>
            </div>
            {iv.log.length > 0 && <button className="btn ghost sm" onClick={startOver}>{t('Start over')}</button>}
          </div>
          <div className="chat rtl" ref={chat} style={{ flex: 1 }} aria-live="polite">
            {lines.map((l, i) => <div key={i} className={`msg${l.who === 'me' ? ' me' : ''}${l.who === 'clar' ? ' clar' : ''}`} style={{ whiteSpace: 'pre-line' }}>{l.text}</div>)}
            {iv.sending && <Typing />}
          </div>
          <div className="chips" id="int-chips" dir="rtl">
            {options.map((o, i) => <button key={o} className="chip" data-opt={i} onClick={() => void iv.send(o)}>{o}</button>)}
          </div>
          {!done && (
            <form className="composer" onSubmit={submit}>
              <input className="input ar" value={text} onChange={(e) => setText(e.target.value)} placeholder="اكتب إجابتك هنا…" aria-label={t('Type your answer')} dir="rtl" maxLength={2000} disabled={iv.sending} />
              <button className="btn primary" type="submit" disabled={iv.sending}>{t('Send')}</button>
            </form>
          )}
        </section>
        <aside className="stack" style={{ gap: 'var(--gap)' }}>
          <section className="card" id="int-draft">
            <div className="cardhead" style={{ marginBottom: 18 }}>
              <div><h2 className="h2">{t('Profile draft')}</h2><p className="meta">{done ? t('All topics covered. Review and confirm next.') : t('{a} of {n} topics covered', { a: answered, n: DIMENSIONS.length })}</p></div>
              <span className={`pill ${done ? 'acc' : 'warn'}`}>{done ? t('Ready to review') : t('In progress')}</span>
            </div>
            <div className="progress" style={{ marginBottom: 8 }}><i style={{ width: `${(answered / DIMENSIONS.length) * 100}%` }} /></div>
            <div className="list">
              {DIMENSIONS.map(([k, label]) => {
                const got = iv.state && !iv.state.missing_dimensions.includes(k);
                return (
                  <div className="li" style={{ padding: '14px 0' }} key={k}>
                    <span className="sub">{tx(label)}</span>
                    <b style={{ textAlign: 'end', fontSize: 14.5 }}>
                      {values[k] ?? (got ? <span className="pill pos">{t('Captured')}</span> : step === k ? <span className="pill acc">{t('Now')}</span> : <span className="sub">{t('Not yet')}</span>)}
                    </b>
                  </div>
                );
              })}
              {iv.state && iv.state.detected_conflicts.length > 0 && <div className="li" style={{ padding: '14px 0' }}><span className="sub">{t('Needs clarifying')}</span><b><span className="pill warn">{t('Conflict')}</span></b></div>}
              {iv.state?.safety_cap_applied && <div className="li" style={{ padding: '14px 0' }}><span className="sub">{t('Safety cap')}</span><b><span className="pill warn">{t('Risk capped')}</span></b></div>}
            </div>
            {done
              ? <Link className="btn primary block lg" id="to-review" to="/review" style={{ marginTop: 22 }}>{t('Review profile')} <Icon name="arrowR" /></Link>
              : <button className="btn primary block lg" style={{ marginTop: 22, opacity: 0.45 }} onClick={() => toast(t('Answer all the questions first.'))}>{t('Review profile')} <Icon name="arrowR" /></button>}
          </section>
          <Notice>{t('FinMind doesn’t recommend stocks during the interview. Your profile only becomes active after you review and confirm it.')}</Notice>
        </aside>
      </div>
    </>
  );
}
