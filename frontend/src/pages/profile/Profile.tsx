import { useQuery } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api } from '../../api/endpoints';
import type { Profile as ProfileT } from '../../api/types';
import { usePageMeta } from '../../components/Layout';
import { useOverlays } from '../../components/overlays';
import { Empty, ErrorBox, Icon, Motif, Notice, PageHead, PageSkeleton, Tabs } from '../../components/ui';
import { arSummary, enumText, EXPERIENCE, GOAL, HORIZON, RISK, SECTORS, sectorName } from '../../lib/domain';
import { f0, fdt, ord } from '../../lib/format';
import { t, tx, type ArKey } from '../../lib/i18n';
import { useSession } from '../../lib/session';
import { SectorChips } from './SectorChips';

type Field = [label: ArKey, key: keyof ProfileT, map?: Record<string, string>];
const FIELDS: Field[] = [
  ['Risk profile', 'risk_profile', RISK], ['Goal', 'investment_goal', GOAL], ['Horizon', 'investment_horizon', HORIZON],
  ['Experience', 'investment_experience', EXPERIENCE], ['Preferred sectors', 'preferred_sectors'], ['Excluded sectors', 'excluded_sectors'], ['Excluded tickers', 'excluded_tickers'],
];
const show = (v: unknown, map?: Record<string, string>) => Array.isArray(v) ? (v.length ? v.map((x) => sectorName(String(x))).join('، ') : t('None')) : v == null ? '—' : map ? (map[String(v)] ?? String(v)) : String(v);
const CHANGE: Record<string, ArKey> = { initial_creation: 'Profile created from the interview', user_edit: 'Constraints edited', re_profiling: 'Profile replaced after a new interview', preference_update: 'Preferences updated' };
const changeText = (c: string) => (CHANGE[c] ? t(CHANGE[c]) : enumText(c));
const TAB_NAMES: Record<string, string> = { constraints: 'Constraints', history: 'History', audit: 'Audit log', learned: 'Learned preferences' };

export function Profile() {
  const { tab } = useParams();
  usePageMeta(['Profile', TAB_NAMES[tab ?? ''] ?? 'Overview']);
  const { user, profile } = useSession();
  const enabled = !!profile;
  const audit = useQuery({ queryKey: ['profile-audit', profile?.profile_version], queryFn: () => api.investor.audit(100), enabled });
  const prefs = useQuery({ queryKey: ['preferences'], queryFn: api.investor.preferences, enabled });
  const review = useQuery({ queryKey: ['review-status', profile?.profile_version], queryFn: api.investor.reviewStatus, enabled, retry: false });

  if (!profile) return (
    <>
      <PageHead eyebrow={t('Not confirmed yet')} title={t('Profile')} lead={t('Your profile appears here once you confirm it.')}
        actions={<Link className="btn ghost" to="/preferences"><Icon name="sliders" />{t('Account settings')}</Link>} />
      <div className="card"><Empty icon="user" title={t('No confirmed profile')} text={t('Finish the interview and confirm your profile. Until then, FinMind doesn’t use anything you said.')} action={<Link className="btn primary" to="/interview">{t('Continue the interview')}</Link>} /></div>
    </>
  );
  if (audit.isPending || prefs.isPending) return <PageSkeleton />;
  // A failed load showed empty history and preferences, as if there were none.
  const loadError = audit.error ?? prefs.error;
  if (loadError) return <ErrorBox error={loadError} onRetry={() => { void audit.refetch(); void prefs.refetch(); }} />;
  const auditList = audit.data ?? [], prefList = prefs.data ?? [];
  const p = profile;

  return (
    <>
      <PageHead eyebrow={t('Version {v} · confirmed {d}', { v: p.profile_version, d: fdt(p.confirmed_at) })} title={user?.full_name || user?.email}
        lead={t('Your confirmed investor profile. Every change creates a new version, and every step is logged.')}
        actions={<>
          <Link className="btn ghost" to="/preferences"><Icon name="sliders" />{t('Account settings')}</Link>
          <Link className="btn" to="/interview"><Icon name="chat" />{t('Retake interview')}</Link>
        </>} />
      <Tabs items={[
        { to: '/profile', label: t('Overview') }, { to: '/profile/constraints', label: t('Constraints') },
        { to: '/profile/history', label: t('History'), count: auditList.length }, { to: '/profile/audit', label: t('Audit log'), count: auditList.length },
        { to: '/profile/learned', label: t('Learned preferences'), count: prefList.filter((x) => !x.user_validated).length || null },
      ]} />
      {tab === 'constraints' ? <Constraints profile={p} />
        : tab === 'history' ? (
          <section className="plain">
            <div className="cardhead"><div><h2 className="h2">{t('Versions')}</h2><p className="meta">{t('Each confirmed change, newest first, with what changed.')}</p></div></div>
            {auditList.length ? (
              <div className="timeline">
                {auditList.map((x, i) => {
                  const prev = (x.previous_state ?? {}) as Record<string, unknown>, next = x.new_state as Record<string, unknown>;
                  const diffs = x.previous_state ? FIELDS.filter(([, k]) => JSON.stringify(prev[k]) !== JSON.stringify(next[k])) : [];
                  return (
                    <div className="tl" key={x.id}>
                      <span className={`nd${i === 0 ? ' on' : ''}`}>v{String(next.profile_version ?? '')}</span>
                      <div>
                        <div className="row wrap" style={{ gap: 10 }}><b>{changeText(x.change_type)}</b>{i === 0 ? <span className="pill pos">{t('Active')}</span> : <span className="pill">{t('Superseded')}</span>}</div>
                        <div className="meta">{fdt(x.created_at)} · {t('by {who}', { who: enumText(x.changed_by) })}</div>
                        {x.reason && <div className="meta" dir="auto">“{x.reason}”</div>}
                        {diffs.length > 0 && (
                          <table className="tbl diff" style={{ marginTop: 10 }}><tbody>
                            {diffs.map(([l, k, map]) => <tr key={k}><td>{t(l)}</td><td className="chg" style={{ whiteSpace: 'normal' }}><span className="diffold">{show(prev[k], map)}</span>{show(next[k], map)}</td></tr>)}
                          </tbody></table>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : <Empty icon="sliders" title={t('No history yet')} text={t('Changes appear here once your profile changes.')} />}
          </section>
        ) : tab === 'audit' ? (
          <section className="card">
            <div className="cardhead"><div><h2 className="h2">{t('Audit log')}</h2><p className="meta">{t('Every change to your profile, newest first. Entries can’t be edited or deleted.')}</p></div></div>
            {auditList.length ? (
              <div className="tablewrap"><table className="tbl">
                <thead><tr><th>{t('When')}</th><th>{t('Event')}</th><th>{t('By')}</th><th>{t('Version')}</th><th className="hide-m">{t('Reason')}</th></tr></thead>
                <tbody>{auditList.map((x) => (
                  <tr key={x.id}><td>{fdt(x.created_at)}</td><td style={{ whiteSpace: 'normal', minWidth: 220 }}>{changeText(x.change_type)}</td>
                    <td><span className={`pill${x.changed_by === 'user' ? ' acc' : ''}`}>{enumText(x.changed_by)}</span></td>
                    <td>v{String((x.new_state as Record<string, unknown>).profile_version ?? '—')}</td><td className="hide-m meta" dir="auto" style={{ whiteSpace: 'normal' }}>{x.reason ?? '—'}</td></tr>
                ))}</tbody>
              </table></div>
            ) : <Empty icon="db" title={t('Nothing logged yet')} text={t('Events appear here as soon as your profile changes.')} />}
          </section>
        ) : tab === 'learned' ? (
          <>
            <Notice tone="acc">{t('Learned preferences come from your feedback on recommendations. They never change your risk profile, horizon or exclusions on their own.')}</Notice>
            <section className="card"><div className="list">
              {prefList.length ? prefList.map((l) => (
                <div className="li" key={l.id} style={{ alignItems: 'flex-start' }}>
                  <div style={{ minWidth: 0 }}>
                    <div className="row wrap" style={{ gap: 10 }}><b style={{ fontSize: 16 }}>{l.preference_key.split(':').map(enumText).join(': ')}</b><span className={`pill ${l.user_validated ? 'pos' : 'warn'}`}>{l.user_validated ? t('Validated') : t('Suggested')}</span></div>
                    <div className="meta" style={{ marginTop: 6 }}>{Object.entries(l.preference_value).map(([k, v]) => `${enumText(k)}: ${Array.isArray(v) ? v.map((x) => tx(String(x))).join('، ') : tx(String(v))}`).join(' · ')}</div>
                    <div className="meta">{t('Source: {s} · updated {d}', { s: enumText(l.source_event), d: fdt(l.updated_at) })}</div>
                  </div>
                  <div className="row" style={{ gap: 10, flex: 'none', minWidth: 170 }}><span className="meta" style={{ whiteSpace: 'nowrap' }}>{t('Confidence')}</span><div className="meter" style={{ flex: 1 }}><i style={{ width: `${Math.round(l.confidence_score * 100)}%` }} /></div><b className="num">{Math.round(l.confidence_score * 100)}%</b></div>
                </div>
              )) : <Empty icon="sliders" title={t('No learned preferences yet')} text={t('They appear when you give feedback on recommendations with the thumbs buttons.')} />}
            </div></section>
          </>
        ) : (
          <>
            {review.data?.needs_review && (
              <div className="banner">
                <div className="row" style={{ gap: 16 }}><span className="pill warn">{t('Review')}</span><div><b>{t('FinMind suggests reviewing your profile')}</b>{review.data.triggers.map((tr, i) => <div key={i} className="meta ar">{tr.message_ar}</div>)}</div></div>
                <Link className="btn sm" to="/interview">{t('Review now')}</Link>
              </div>
            )}
            <div className="grid g-main" style={{ alignItems: 'start' }}>
              <section className="surface-main"><Motif />
                <div className="grid g2" style={{ gap: 32, marginBottom: 32, alignItems: 'end' }}>
                  <div style={{ gridColumn: '1/-1' }}><div className="eyebrow">{t('Risk profile')}</div><div className="display" style={{ marginTop: 10 }}>{RISK[p.risk_profile]}</div></div>
                  <div><div className="row between"><span className="meta">{t('Liquidity')}</span><b className="num">{t('Top {n}%', { n: f0(p.liquidity_floor_pct) })}</b></div><div className="meter" style={{ marginTop: 8 }}><i style={{ width: `${p.liquidity_floor_pct}%` }} /></div></div>
                  <div><div className="row between"><span className="meta">{t('Max ATR percentile')}</span><b className="num">{ord(p.max_atr_pctl_cap)}</b></div><div className="meter" style={{ marginTop: 8 }}><i style={{ width: `${p.max_atr_pctl_cap}%`, background: 'var(--warn)' }} /></div></div>
                </div>
                <hr className="divider" style={{ marginBottom: 28 }} />
                <dl className="kv three">
                  <div><dt>{t('Goal')}</dt><dd>{GOAL[p.investment_goal]}</dd></div><div><dt>{t('Horizon')}</dt><dd>{HORIZON[p.investment_horizon]}</dd></div>
                  <div><dt>{t('Experience')}</dt><dd>{EXPERIENCE[p.investment_experience]}</dd></div><div><dt>{t('Preferred sectors')}</dt><dd>{show(p.preferred_sectors)}</dd></div>
                  <div><dt>{t('Excluded sectors')}</dt><dd>{show(p.excluded_sectors)}</dd></div><div><dt>{t('Excluded tickers')}</dt><dd>{show(p.excluded_tickers)}</dd></div>
                </dl>
              </section>
              <section className="plain"><div className="cardhead" style={{ marginBottom: 16 }}><h2 className="h2">ملخص ملفك</h2><span className="pill">{t('Arabic')}</span></div><p className="ar" style={{ fontSize: 16.5 }}>{arSummary(p)}</p></section>
            </div>
          </>
        )}
    </>
  );
}

function Constraints({ profile: p }: { profile: ProfileT }) {
  const { setProfile } = useSession();
  const { toast, confirm } = useOverlays();
  const navigate = useNavigate();
  const [pref, setPref] = useState<string[]>(p.preferred_sectors ?? []);
  const [excl, setExcl] = useState<string[]>(p.excluded_sectors ?? []);
  const [tickers, setTickers] = useState((p.excluded_tickers ?? []).join(', '));
  const [reason, setReason] = useState('');
  const list = tickers.split(/[\s,،]+/).map((x) => x.trim().toUpperCase()).filter(Boolean);
  const both = pref.filter((x) => excl.includes(x));
  const badTickers = list.filter((x) => !/^[A-Z0-9]{3,6}(\.CA)?$/.test(x));
  const same = (a: string[], b: string[] = []) => JSON.stringify([...a].sort()) === JSON.stringify([...b].sort());
  const next = p.profile_version + 1;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (both.length || badTickers.length) { toast(t('Fix the highlighted fields first.')); return; }
    if (same(pref, p.preferred_sectors) && same(excl, p.excluded_sectors) && same(list, p.excluded_tickers)) { toast(t('Nothing changed yet.')); return; }
    confirm({
      title: t('Save version {v}?', { v: next }), okLabel: t('Save version {v}', { v: next }), danger: false,
      text: t('Recommendations will start using the new sectors and tickers. The change is logged in your audit history.'),
      onOk: async () => {
        try {
          const np = await api.investor.updateConstraints({ preferred_sectors: pref, excluded_sectors: excl, excluded_tickers: list, reason: reason || null });
          setProfile(np);
          toast(t('Version {v} is active.', { v: np.profile_version }));
          navigate('/profile/history');
        } catch (err) { toast(err instanceof Error ? err.message : t('Failed')); }
      },
    });
  };

  return (
    <div className="grid g-side" style={{ alignItems: 'start' }}>
      <form className="card solid stack" style={{ gap: 26 }} noValidate onSubmit={submit}>
        <div><h2 className="h2">{t('Sectors and tickers')}</h2><p className="meta">{t('Risk, goal, horizon and experience come from your interview and change only by retaking it.')}</p></div>
        <SectorChips label={t('Preferred sectors')} name="preferred_sectors" hint={t('If you choose any, only these sectors are evaluated.')} options={SECTORS} value={pref} onChange={setPref} />
        <SectorChips label={t('Excluded sectors')} name="excluded_sectors" negative options={SECTORS} value={excl} onChange={setExcl} error={both.length ? t('{list} can’t be both preferred and excluded.', { list: both.map(sectorName).join('، ') }) : undefined} />
        <div className="field"><label htmlFor="cs-tickers">{t('Excluded tickers')}</label>
          <input className="input" id="cs-tickers" value={tickers} onChange={(e) => setTickers(e.target.value)} placeholder={t('For example ABUK')} dir="ltr" aria-invalid={badTickers.length > 0} />
          {badTickers.length > 0 && <span className="err">{t('{list} doesn’t look like an EGX code.', { list: badTickers.join(', ') })}</span>}</div>
        <div className="field"><label htmlFor="cs-reason">{t('Reason for the change')} <span className="meta">{t('(optional)')}</span></label>
          <textarea className="textarea" id="cs-reason" maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t('For example: I no longer want exposure to fertilizer companies.')} dir="auto" /></div>
        <div className="row">
          <button className="btn primary lg" type="submit" id="cs-save">{t('Save as version {v}', { v: next })}</button>
          <button className="btn ghost lg" type="button" onClick={() => { setPref(p.preferred_sectors ?? []); setExcl(p.excluded_sectors ?? []); setTickers((p.excluded_tickers ?? []).join(', ')); setReason(''); }}>{t('Reset')}</button>
        </div>
      </form>
      <aside className="stack">
        <Notice tone="acc">{t('Saving creates version {v} and logs the change. Recommendations are re-evaluated with it right away.', { v: next })}</Notice>
        <div className="plain"><div className="meta">{t('Fixed by your interview')}</div>
          <dl className="kv" style={{ marginTop: 16 }}><div><dt>{t('Risk profile')}</dt><dd>{RISK[p.risk_profile]}</dd></div><div><dt>{t('Horizon')}</dt><dd>{HORIZON[p.investment_horizon]}</dd></div></dl></div>
      </aside>
    </div>
  );
}
