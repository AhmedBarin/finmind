import { useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { ApiError } from '../../api/client';
import { api } from '../../api/endpoints';
import type { ExtractedProfile, ProfileOverrides } from '../../api/types';
import { usePageMeta } from '../../components/Layout';
import { useOverlays } from '../../components/overlays';
import { ErrorBox, Icon, Notice, PageHead, PageSkeleton } from '../../components/ui';
import { arSummary, EXPERIENCE, GATING, GOAL, HORIZON, RISK, RISK_RANK, SECTORS, sectorName } from '../../lib/domain';
import { ord } from '../../lib/format';
import { t } from '../../lib/i18n';
import { prefersReducedMotion } from '../../lib/motion';
import { useSession } from '../../lib/session';
import { SectorChips } from '../profile/SectorChips';
import { useInterview } from './useInterview';

type Draft = Omit<ExtractedProfile, 'liquidity_floor_pct' | 'max_atr_pctl_cap'>;
const LISTS = ['excluded_sectors', 'preferred_sectors', 'excluded_tickers'] as const;
const SCALARS = ['risk_profile', 'investment_horizon', 'investment_goal', 'investment_experience'] as const;
const sameList = (a: string[], b: string[]) => JSON.stringify([...a].sort()) === JSON.stringify([...b].sort());

function Select<T extends string>({ id, label, map, value, onChange, hint }: {
  id: string; label: string; map: Record<T, string>; value: T; onChange: (v: T) => void; hint?: string;
}) {
  return (
    <div className="field"><label htmlFor={id}>{label}</label>
      <select className="select" id={id} value={value} onChange={(e) => onChange(e.target.value as T)}>
        {(Object.keys(map) as T[]).map((k) => <option key={k} value={k}>{map[k]}</option>)}
      </select>
      {hint && <span className="hint">{hint}</span>}
    </div>
  );
}

export function Review() {
  usePageMeta(['Interview', 'Review']);
  const iv = useInterview();
  if (iv.loading) return <PageSkeleton />;
  if (iv.loadError) return <ErrorBox error={iv.loadError} />;
  if (!iv.card) return <Navigate to="/interview" replace />;
  return <ReviewForm extracted={iv.card.extracted_parameters} title={iv.card.profile_summary_ar.title} impact={iv.card.profile_summary_ar.recommendation_engine_impact} sessionId={iv.id} onConfirmed={iv.reset} />;
}

function ReviewForm({ extracted, title, impact, sessionId, onConfirmed }: {
  extracted: ExtractedProfile; title: string; impact: string; sessionId: string; onConfirmed: () => void;
}) {
  const { profile, setProfile } = useSession();
  const { toast } = useOverlays();
  const navigate = useNavigate();
  const [d, setD] = useState<Draft>(() => ({ ...extracted, excluded_sectors: [...(extracted.excluded_sectors ?? [])], preferred_sectors: [...(extracted.preferred_sectors ?? [])], excluded_tickers: [...(extracted.excluded_tickers ?? [])] }));
  const [tickers, setTickers] = useState((extracted.excluded_tickers ?? []).join(', '));
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState(false);
  const [celebrate, setCelebrate] = useState(false);
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setD((x) => ({ ...x, [k]: v }));

  const raised = RISK_RANK[d.risk_profile] > RISK_RANK[extracted.risk_profile];
  const both = (d.preferred_sectors ?? []).filter((x) => (d.excluded_sectors ?? []).includes(x));
  const tickerList = tickers.split(/[\s,،]+/).map((x) => x.trim().toUpperCase()).filter(Boolean);
  const badTickers = tickerList.filter((x) => !/^[A-Z0-9]{3,6}(\.CA)?$/.test(x));
  const [floor, cap] = GATING[d.risk_profile];

  async function confirmProfile() {
    if (both.length || badTickers.length) { toast(t('Fix the highlighted fields to confirm.')); return; }
    if (raised && !ack) { toast(t('Tick the acknowledgement to raise your risk profile.')); return; }
    const draft = { ...d, excluded_tickers: tickerList };
    const overrides: ProfileOverrides = {};
    for (const k of SCALARS) if (draft[k] !== extracted[k]) (overrides as Record<string, unknown>)[k] = draft[k];
    for (const k of LISTS) if (!sameList(draft[k] ?? [], extracted[k] ?? [])) overrides[k] = draft[k];
    const firstTime = !profile;
    setBusy(true);
    try {
      const res = await api.investor.confirm({ session_id: sessionId, user_overrides: Object.keys(overrides).length ? overrides : null, accept_risk_disclaimer: raised, reason: null });
      if (firstTime) {
        // A short moment for the first confirmation. It plays before the
        // profile is stored because storing it swaps the shell and unmounts
        // this page. No browser (tests): no pause.
        setCelebrate(true);
        const hold = typeof matchMedia === 'undefined' ? 0 : prefersReducedMotion() ? 500 : 1400;
        await new Promise((r) => setTimeout(r, hold));
      }
      onConfirmed();
      setProfile(res.profile);
      toast(firstTime ? t('Profile confirmed. Your first recommendations are ready.') : t('Profile v{v} confirmed.', { v: res.profile.profile_version }));
      navigate(firstTime ? '/recommendations?first=1' : '/profile/history', { replace: true });
    } catch (err) {
      toast(err instanceof ApiError && err.code === 'risk_disclaimer_required' ? t('Tick the acknowledgement to raise your risk profile.') : err instanceof Error ? err.message : t('Failed'));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {celebrate && (
        <div className="celebrate" role="status">
          <div className="burst" aria-hidden="true">{Array.from({ length: 16 }, (_, k) => <i key={k} style={{ ['--k' as string]: k }} />)}</div>
          <svg className="celebrate-mark" viewBox="0 0 52 52" aria-hidden="true"><circle cx="26" cy="26" r="23" pathLength={1} /><path d="M15.5 27.5l7 7 14-15" pathLength={1} /></svg>
          <b className="h2">{t('Profile confirmed')}</b>
          <span className="sub">{t('Preparing your first recommendations…')}</span>
        </div>
      )}
      <PageHead eyebrow={profile ? t('New version') : t('Step 4 of 4')} title={t('Review your profile')} back={['/interview', t('Back to interview')]}
        lead={t('This is what FinMind understood. Change anything that’s wrong, then confirm. Until you do, nothing uses it.')} />
      <div className="grid g-side" style={{ alignItems: 'start' }}>
        <form className="card solid stack" style={{ gap: 28 }} noValidate onSubmit={(e) => e.preventDefault()}>
          <div><h2 className="h2">{t('Goals')}</h2></div>
          <div className="grid g2" style={{ gap: 20 }}>
            <Select id="rv-goal" label={t('Investment goal')} map={GOAL} value={d.investment_goal} onChange={(v) => set('investment_goal', v)} />
            <Select id="rv-horizon" label={t('Investment horizon')} map={HORIZON} value={d.investment_horizon} onChange={(v) => set('investment_horizon', v)} />
          </div>
          <hr className="divider" />
          <div><h2 className="h2">{t('Risk')}</h2><p className="meta">{t('Derived from what you said about your money and how you react to losses.')}</p></div>
          <div className="grid g2" style={{ gap: 20 }}>
            <Select id="rv-risk" label={t('Risk profile')} map={RISK} value={d.risk_profile} onChange={(v) => set('risk_profile', v)} hint={t('Raising it above what FinMind derived needs your explicit acknowledgement.')} />
            <Select id="rv-exp" label={t('Experience')} map={EXPERIENCE} value={d.investment_experience} onChange={(v) => set('investment_experience', v)} />
          </div>
          <div className="banner" style={{ background: 'var(--accent-tint)', borderColor: 'transparent' }}>
            <div><div className="eyebrow">{t('Gates for this risk profile')}</div><div className="big" style={{ marginTop: 6 }}>{RISK[d.risk_profile]}</div></div>
            <div className="meta" style={{ maxWidth: '34ch' }}>{t('Stocks must be in the top {floor}% of EGX30 by liquidity and at or below the {cap} ATR percentile.', { floor, cap: ord(cap) })}</div>
          </div>
          {raised && (
            <label className="row" style={{ gap: 10, fontSize: 14 }}>
              <input type="checkbox" id="rv-disc" checked={ack} onChange={(e) => setAck(e.target.checked)} style={{ width: 18, height: 18, accentColor: 'var(--ink)' }} />
              {t('I understand a higher risk profile allows more volatile stocks than my answers suggested.')}
            </label>
          )}
          <hr className="divider" />
          <div><h2 className="h2">{t('Sectors and exclusions')}</h2><p className="meta">{t('If you pick preferred sectors, only those sectors are evaluated. Excluded sectors and tickers are always blocked before scoring.')}</p></div>
          <SectorChips label={t('Preferred sectors')} name="preferred_sectors" options={SECTORS} value={d.preferred_sectors ?? []} onChange={(v) => set('preferred_sectors', v)} />
          <SectorChips label={t('Excluded sectors')} name="excluded_sectors" negative options={SECTORS} value={d.excluded_sectors ?? []} onChange={(v) => set('excluded_sectors', v)}
            error={both.length ? t('{list} can’t be both preferred and excluded.', { list: both.map(sectorName).join('، ') }) : undefined} />
          <div className="field"><label htmlFor="rv-tickers">{t('Excluded tickers')}</label>
            <input className="input" id="rv-tickers" dir="ltr" placeholder={t('For example ABUK, ORAS')} value={tickers} onChange={(e) => setTickers(e.target.value)} aria-invalid={badTickers.length > 0} />
            <span className="hint">{t('EGX codes, separated by commas.')}</span>
            {badTickers.length > 0 && <span className="err">{t('{list} doesn’t look like an EGX code.', { list: badTickers.join(', ') })}</span>}
          </div>
        </form>
        <aside className="stack" style={{ gap: 'var(--gap)', position: 'sticky', top: 120 }}>
          <section className="card">
            <div className="cardhead" style={{ marginBottom: 16 }}><div><h2 className="h2">{title}</h2><p className="meta">{t('From the interviewer · updates as you edit')}</p></div></div>
            <p className="ar" style={{ fontSize: 16.5 }}>{arSummary({ ...d, excluded_tickers: tickerList })}</p>
            <p className="ar meta" style={{ marginTop: 10 }}>{impact}</p>
          </section>
          <Notice tone="acc">{t('Confirming creates a new profile version and logs it in your audit history. Learned preferences can never change your risk settings on their own.')}</Notice>
          <button className="btn primary lg block" id="rv-confirm" onClick={confirmProfile} disabled={busy} aria-busy={busy}><Icon name="check" />{t('Confirm profile')}</button>
        </aside>
      </div>
    </>
  );
}
