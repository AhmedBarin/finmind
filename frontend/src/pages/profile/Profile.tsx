import { useQuery } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api } from '../../api/endpoints';
import type { Profile as ProfileT } from '../../api/types';
import { usePageMeta } from '../../components/Layout';
import { useOverlays } from '../../components/overlays';
import { Empty, ErrorBox, Icon, Motif, Notice, PageHead, PageSkeleton, Tabs } from '../../components/ui';
import { arSummary, EXPERIENCE, GOAL, HORIZON, RISK, SECTORS } from '../../lib/domain';
import { f0, fdt, ord, sentence } from '../../lib/format';
import { useSession } from '../../lib/session';
import { SectorChips } from './SectorChips';

type Field = [label: string, key: keyof ProfileT, map?: Record<string, string>];
const FIELDS: Field[] = [
  ['Risk profile', 'risk_profile', RISK], ['Goal', 'investment_goal', GOAL], ['Horizon', 'investment_horizon', HORIZON],
  ['Experience', 'investment_experience', EXPERIENCE], ['Preferred sectors', 'preferred_sectors'], ['Excluded sectors', 'excluded_sectors'], ['Excluded tickers', 'excluded_tickers'],
];
const show = (v: unknown, map?: Record<string, string>) => Array.isArray(v) ? (v.length ? v.join(', ') : 'None') : v == null ? '—' : map ? (map[String(v)] ?? String(v)) : String(v);
const CHANGE: Record<string, string> = { initial_creation: 'Profile created from the interview', user_edit: 'Constraints edited', re_profiling: 'Profile replaced after a new interview', preference_update: 'Preferences updated' };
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
      <PageHead eyebrow="Not confirmed yet" title="Profile" lead="Your profile appears here once you confirm it."
        actions={<Link className="btn ghost" to="/preferences"><Icon name="sliders" />Account settings</Link>} />
      <div className="card"><Empty icon="user" title="No confirmed profile" text="Finish the interview and confirm your profile. Until then, FinMind doesn’t use anything you said." action={<Link className="btn primary" to="/interview">Continue the interview</Link>} /></div>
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
      <PageHead eyebrow={`Version ${p.profile_version} · confirmed ${fdt(p.confirmed_at)}`} title={user?.full_name || user?.email}
        lead="Your confirmed investor profile. Every change creates a new version, and every step is logged."
        actions={<>
          <Link className="btn ghost" to="/preferences"><Icon name="sliders" />Account settings</Link>
          <Link className="btn" to="/interview"><Icon name="chat" />Retake interview</Link>
        </>} />
      <Tabs items={[
        { to: '/profile', label: 'Overview' }, { to: '/profile/constraints', label: 'Constraints' },
        { to: '/profile/history', label: 'History', count: auditList.length }, { to: '/profile/audit', label: 'Audit log', count: auditList.length },
        { to: '/profile/learned', label: 'Learned preferences', count: prefList.filter((x) => !x.user_validated).length || null },
      ]} />
      {tab === 'constraints' ? <Constraints profile={p} />
        : tab === 'history' ? (
          <section className="plain">
            <div className="cardhead"><div><h2 className="h2">Versions</h2><p className="meta">Each confirmed change, newest first, with what changed.</p></div></div>
            {auditList.length ? (
              <div className="timeline">
                {auditList.map((x, i) => {
                  const prev = (x.previous_state ?? {}) as Record<string, unknown>, next = x.new_state as Record<string, unknown>;
                  const diffs = x.previous_state ? FIELDS.filter(([, k]) => JSON.stringify(prev[k]) !== JSON.stringify(next[k])) : [];
                  return (
                    <div className="tl" key={x.id}>
                      <span className={`nd${i === 0 ? ' on' : ''}`}>v{String(next.profile_version ?? '')}</span>
                      <div>
                        <div className="row wrap" style={{ gap: 10 }}><b>{CHANGE[x.change_type] ?? sentence(x.change_type)}</b>{i === 0 ? <span className="pill pos">Active</span> : <span className="pill">Superseded</span>}</div>
                        <div className="meta">{fdt(x.created_at)} · by {x.changed_by}</div>
                        {x.reason && <div className="meta">“{x.reason}”</div>}
                        {diffs.length > 0 && (
                          <table className="tbl diff" style={{ marginTop: 10 }}><tbody>
                            {diffs.map(([l, k, map]) => <tr key={k}><td>{l}</td><td className="chg" style={{ whiteSpace: 'normal' }}><span className="diffold">{show(prev[k], map)}</span>{show(next[k], map)}</td></tr>)}
                          </tbody></table>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : <Empty icon="sliders" title="No history yet" text="Changes appear here once your profile changes." />}
          </section>
        ) : tab === 'audit' ? (
          <section className="card">
            <div className="cardhead"><div><h2 className="h2">Audit log</h2><p className="meta">Every change to your profile, newest first. Entries can’t be edited or deleted.</p></div></div>
            {auditList.length ? (
              <div className="tablewrap"><table className="tbl">
                <thead><tr><th>When</th><th>Event</th><th>By</th><th>Version</th><th className="hide-m">Reason</th></tr></thead>
                <tbody>{auditList.map((x) => (
                  <tr key={x.id}><td>{fdt(x.created_at)}</td><td style={{ whiteSpace: 'normal', minWidth: 220 }}>{CHANGE[x.change_type] ?? sentence(x.change_type)}</td>
                    <td><span className={`pill${x.changed_by === 'user' ? ' acc' : ''}`}>{sentence(x.changed_by)}</span></td>
                    <td>v{String((x.new_state as Record<string, unknown>).profile_version ?? '—')}</td><td className="hide-m meta" style={{ whiteSpace: 'normal' }}>{x.reason ?? '—'}</td></tr>
                ))}</tbody>
              </table></div>
            ) : <Empty icon="db" title="Nothing logged yet" text="Events appear here as soon as your profile changes." />}
          </section>
        ) : tab === 'learned' ? (
          <>
            <Notice tone="acc">Learned preferences come from your feedback on recommendations. They never change your risk profile, horizon or exclusions on their own.</Notice>
            <section className="card"><div className="list">
              {prefList.length ? prefList.map((l) => (
                <div className="li" key={l.id} style={{ alignItems: 'flex-start' }}>
                  <div style={{ minWidth: 0 }}>
                    <div className="row wrap" style={{ gap: 10 }}><b style={{ fontSize: 16 }}>{sentence(l.preference_key)}</b><span className={`pill ${l.user_validated ? 'pos' : 'warn'}`}>{l.user_validated ? 'Validated' : 'Suggested'}</span></div>
                    <div className="meta" style={{ marginTop: 6 }}>{Object.entries(l.preference_value).map(([k, v]) => `${sentence(k)}: ${Array.isArray(v) ? v.join(', ') : String(v)}`).join(' · ')}</div>
                    <div className="meta">Source: {sentence(l.source_event)} · updated {fdt(l.updated_at)}</div>
                  </div>
                  <div className="row" style={{ gap: 10, flex: 'none', minWidth: 170 }}><span className="meta" style={{ whiteSpace: 'nowrap' }}>Confidence</span><div className="meter" style={{ flex: 1 }}><i style={{ width: `${Math.round(l.confidence_score * 100)}%` }} /></div><b className="num">{Math.round(l.confidence_score * 100)}%</b></div>
                </div>
              )) : <Empty icon="sliders" title="No learned preferences yet" text="They appear when you give feedback on recommendations with the thumbs buttons." />}
            </div></section>
          </>
        ) : (
          <>
            {review.data?.needs_review && (
              <div className="banner">
                <div className="row" style={{ gap: 16 }}><span className="pill warn">Review</span><div><b>FinMind suggests reviewing your profile</b>{review.data.triggers.map((t, i) => <div key={i} className="meta ar">{t.message_ar}</div>)}</div></div>
                <Link className="btn sm" to="/interview">Review now</Link>
              </div>
            )}
            <div className="grid g-main" style={{ alignItems: 'start' }}>
              <section className="surface-main"><Motif />
                <div className="grid g2" style={{ gap: 32, marginBottom: 32, alignItems: 'end' }}>
                  <div style={{ gridColumn: '1/-1' }}><div className="eyebrow">Risk profile</div><div className="display" style={{ marginTop: 10 }}>{RISK[p.risk_profile]}</div></div>
                  <div><div className="row between"><span className="meta">Liquidity</span><b className="num">Top {f0(p.liquidity_floor_pct)}%</b></div><div className="meter" style={{ marginTop: 8 }}><i style={{ width: `${p.liquidity_floor_pct}%` }} /></div></div>
                  <div><div className="row between"><span className="meta">Max ATR percentile</span><b className="num">{ord(p.max_atr_pctl_cap)}</b></div><div className="meter" style={{ marginTop: 8 }}><i style={{ width: `${p.max_atr_pctl_cap}%`, background: 'var(--warn)' }} /></div></div>
                </div>
                <hr className="divider" style={{ marginBottom: 28 }} />
                <dl className="kv three">
                  <div><dt>Goal</dt><dd>{GOAL[p.investment_goal]}</dd></div><div><dt>Horizon</dt><dd>{HORIZON[p.investment_horizon]}</dd></div>
                  <div><dt>Experience</dt><dd>{EXPERIENCE[p.investment_experience]}</dd></div><div><dt>Preferred sectors</dt><dd>{show(p.preferred_sectors)}</dd></div>
                  <div><dt>Excluded sectors</dt><dd>{show(p.excluded_sectors)}</dd></div><div><dt>Excluded tickers</dt><dd>{show(p.excluded_tickers)}</dd></div>
                </dl>
              </section>
              <section className="plain"><div className="cardhead" style={{ marginBottom: 16 }}><h2 className="h2">ملخص ملفك</h2><span className="pill">Arabic</span></div><p className="ar" style={{ fontSize: 16.5 }}>{arSummary(p)}</p></section>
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
  const badTickers = list.filter((t) => !/^[A-Z0-9]{3,6}(\.CA)?$/.test(t));
  const same = (a: string[], b: string[] = []) => JSON.stringify([...a].sort()) === JSON.stringify([...b].sort());
  const next = p.profile_version + 1;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (both.length || badTickers.length) { toast('Fix the highlighted fields first.'); return; }
    if (same(pref, p.preferred_sectors) && same(excl, p.excluded_sectors) && same(list, p.excluded_tickers)) { toast('Nothing changed yet.'); return; }
    confirm({
      title: `Save version ${next}?`, okLabel: `Save version ${next}`, danger: false,
      text: 'Recommendations will start using the new sectors and tickers. The change is logged in your audit history.',
      onOk: async () => {
        try {
          const np = await api.investor.updateConstraints({ preferred_sectors: pref, excluded_sectors: excl, excluded_tickers: list, reason: reason || null });
          setProfile(np);
          toast(`Version ${np.profile_version} is active.`);
          navigate('/profile/history');
        } catch (err) { toast(err instanceof Error ? err.message : 'Failed'); }
      },
    });
  };

  return (
    <div className="grid g-side" style={{ alignItems: 'start' }}>
      <form className="card solid stack" style={{ gap: 26 }} noValidate onSubmit={submit}>
        <div><h2 className="h2">Sectors and tickers</h2><p className="meta">Risk, goal, horizon and experience come from your interview and change only by retaking it.</p></div>
        <SectorChips label="Preferred sectors" name="preferred_sectors" hint="If you choose any, only these sectors are evaluated." options={SECTORS} value={pref} onChange={setPref} />
        <SectorChips label="Excluded sectors" name="excluded_sectors" negative options={SECTORS} value={excl} onChange={setExcl} error={both.length ? `${both.join(', ')} can’t be both preferred and excluded.` : undefined} />
        <div className="field"><label htmlFor="cs-tickers">Excluded tickers</label>
          <input className="input" id="cs-tickers" value={tickers} onChange={(e) => setTickers(e.target.value)} placeholder="For example ABUK" aria-invalid={badTickers.length > 0} />
          {badTickers.length > 0 && <span className="err">{badTickers.join(', ')} doesn’t look like an EGX code.</span>}</div>
        <div className="field"><label htmlFor="cs-reason">Reason for the change <span className="meta">(optional)</span></label>
          <textarea className="textarea" id="cs-reason" maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="For example: I no longer want exposure to fertilizer companies." /></div>
        <div className="row">
          <button className="btn primary lg" type="submit" id="cs-save">Save as version {next}</button>
          <button className="btn ghost lg" type="button" onClick={() => { setPref(p.preferred_sectors ?? []); setExcl(p.excluded_sectors ?? []); setTickers((p.excluded_tickers ?? []).join(', ')); setReason(''); }}>Reset</button>
        </div>
      </form>
      <aside className="stack">
        <Notice tone="acc">Saving creates version {next} and logs the change. Recommendations are re-evaluated with it right away.</Notice>
        <div className="plain"><div className="meta">Fixed by your interview</div>
          <dl className="kv" style={{ marginTop: 16 }}><div><dt>Risk profile</dt><dd>{RISK[p.risk_profile]}</dd></div><div><dt>Horizon</dt><dd>{HORIZON[p.investment_horizon]}</dd></div></dl></div>
      </aside>
    </div>
  );
}
