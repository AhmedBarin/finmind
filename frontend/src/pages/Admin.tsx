import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useParams } from 'react-router-dom';
import { api } from '../api/endpoints';
import { keys, useMarket } from '../api/hooks';
import type { MonitoringRun } from '../api/types';
import { usePageMeta } from '../components/Layout';
import { useOverlays } from '../components/overlays';
import { Empty, ErrorBox, Icon, Notice, PageHead, Skeleton, Tabs } from '../components/ui';
import { enumText } from '../lib/domain';
import { f0, f2, fd, fdt, fdy, toDate } from '../lib/format';
import { t, tn } from '../lib/i18n';
import { useSession } from '../lib/session';

const STATUS: Record<string, string> = { completed: 'pos', success: 'pos', running: 'acc', failed: 'neg', partial: 'warn' };
const duration = (r: MonitoringRun) => {
  const a = toDate(r.started_at), b = toDate(r.finished_at);
  if (!a || !b) return '—';
  const s = (b.getTime() - a.getTime()) / 1000;
  return s < 60 ? t('{s} s', { s: s.toFixed(1) }) : t('{m} min', { m: (s / 60).toFixed(1) });
};

export function Admin() {
  const { tab } = useParams();
  usePageMeta(['Admin', tab === 'data' ? 'Data health' : 'Monitoring runs']);
  const { isAdmin } = useSession();
  if (!isAdmin) return <><PageHead eyebrow={t('Operators only')} title={t('Admin')} /><div className="card"><Empty icon="lock" title={t('You don’t have access')} text={t('This area is for FinMind operators (accounts with the admin role).')} /></div></>;
  return (
    <>
      {tab === 'data' ? <PageHead eyebrow={t('Operators only')} title={t('Admin')} lead={t('Monitoring runs and market-data health. Investors never see this area.')} /> : <RunsHead />}
      <Tabs items={[{ to: '/admin', label: t('Monitoring runs') }, { to: '/admin/data', label: t('Data health') }]} />
      {tab === 'data' ? <DataHealth /> : <Runs />}
    </>
  );
}

function RunsHead() {
  const qc = useQueryClient();
  const { toast } = useOverlays();
  const run = useMutation({
    mutationFn: api.monitoring.runNow,
    onSuccess: () => { toast(t('Monitoring run started. Refreshing in a few seconds.')); setTimeout(() => void qc.invalidateQueries({ queryKey: ['runs'] }), 4000); setTimeout(() => void qc.invalidateQueries({ queryKey: keys.alerts }), 4000); },
    onError: (e) => toast(e.message),
  });
  return <PageHead eyebrow={t('Operators only')} title={t('Admin')} lead={t('Monitoring runs and market-data health. Investors never see this area.')}
    actions={<button className="btn primary" onClick={() => run.mutate()} disabled={run.isPending}><Icon name="refresh" />{t('Run monitoring now')}</button>} />;
}

function Runs() {
  const runs = useQuery({ queryKey: ['runs'], queryFn: () => api.monitoring.runs(20) });
  if (runs.isPending) return <Skeleton height={300} />;
  if (runs.error) return <ErrorBox error={runs.error} onRetry={() => void runs.refetch()} />;
  const list = runs.data, last = list[0];
  return (
    <>
      {last && (
        <div className="stats four">
          {([[t('Last run'), fdt(last.started_at), enumText(last.status)], [t('Rules evaluated'), f0(last.rules_evaluated), t('in the last run')], [t('Skipped'), f0(last.rules_skipped), t('stale or missing data')], [t('Triggered'), f0(last.rules_triggered), t('{n} errored', { n: f0(last.rules_errored) })]] as const).map(([a, b, c]) => (
            <div key={a}><div className="lbl">{a}</div><div className="big" style={{ marginTop: 10 }}>{b}</div><div className="meta" style={{ marginTop: 4 }}>{c}</div></div>
          ))}
        </div>
      )}
      <section className="card">
        <div className="cardhead"><div><h2 className="h2">{t('Runs')}</h2><p className="meta">{t('Scheduled after each session · deterministic, no AI model involved')}</p></div></div>
        {list.length ? (
          <div className="tablewrap"><table className="tbl">
            <thead><tr><th>{t('Run')}</th><th>{t('Started')}</th><th>{t('Status')}</th><th className="r">{t('Evaluated')}</th><th className="r">{t('Triggered')}</th><th className="r">{t('Skipped')}</th><th className="r">{t('Errored')}</th><th className="r hide-m">{t('Duration')}</th></tr></thead>
            <tbody>{list.map((r) => (
              <tr key={r.id}><td><b>{r.id.slice(0, 8)}</b>{r.error_message && <div className="meta" style={{ whiteSpace: 'normal' }}>{r.error_message}</div>}</td>
                <td>{fdt(r.started_at)}</td><td><span className={`pill ${STATUS[r.status.toLowerCase()] ?? ''}`}>{enumText(r.status)}</span></td>
                <td className="r">{f0(r.rules_evaluated)}</td><td className="r">{f0(r.rules_triggered)}</td><td className="r">{f0(r.rules_skipped)}</td><td className="r">{f0(r.rules_errored)}</td><td className="r hide-m">{duration(r)}</td></tr>
            ))}</tbody>
          </table></div>
        ) : <Empty icon="db" title={t('No runs yet')} text={t('Runs appear after the scheduler fires or you run monitoring manually.')} />}
      </section>
    </>
  );
}

function DataHealth() {
  const market = useMarket();
  if (market.isPending) return <Skeleton height={300} />;
  if (market.error) return <ErrorBox error={market.error} />;
  const m = market.data;
  const fresh = m.stocks.filter((s) => s.sessions_behind === 0).length;
  const stale = m.stocks.filter((s) => (s.sessions_behind ?? 0) > 0);
  const unusable = m.stocks.filter((s) => !s.snapshot || s.snapshot.data_quality_status !== 'valid');
  const unranked = m.stocks.filter((s) => s.snapshot && s.snapshot.liquidity_rank_pct == null);
  return (
    <>
      <div className="stats four">
        {([[t('Tickers tracked'), m.count, `${m.universe} · ${m.universe_version}`], [t('Fresh'), fresh, t('closed {d}', { d: fd(m.as_of) })], [t('Stale'), stale.length, stale.map((s) => s.symbol).join(', ') || t('None')], [t('Not usable'), unusable.length, unusable.map((s) => s.symbol).join(', ') || t('Every snapshot valid')]] as const).map(([a, b, c], i) => (
          <div key={a}><div className="lbl">{a}</div><div className="big" style={{ marginTop: 10, color: i >= 2 && b ? 'var(--warn)' : undefined }}>{b}</div><div className="meta" style={{ marginTop: 4 }}>{c}</div></div>
        ))}
      </div>
      <section className="card">
        <div className="cardhead"><div><h2 className="h2">{t('Per-ticker freshness')}</h2><p className="meta">{t('Latest stored close and newest snapshot for each ticker')}</p></div></div>
        <div className="tablewrap"><table className="tbl">
          <thead><tr><th>{t('Ticker')}</th><th>{t('Last close')}</th><th className="r">{t('Sessions behind')}</th><th>{t('Snapshot')}</th><th className="r hide-m">{t('Liquidity rank')}</th><th>{t('Status')}</th></tr></thead>
          <tbody>{m.stocks.map((s) => {
            const sn = s.snapshot;
            return (
              <tr key={s.symbol}><td><span className="ticker">{s.symbol}</span></td><td>{fdy(s.last_price_date)} · {f2(s.last_close)}</td><td className="r">{s.sessions_behind ?? '—'}</td>
                <td>{sn ? fdy(sn.date) : '—'}</td><td className="r hide-m">{sn?.liquidity_rank_pct != null ? f0(sn.liquidity_rank_pct) : '—'}</td>
                <td>{!sn ? <span className="pill warn">{t('No snapshot')}</span> : sn.data_quality_status === 'valid' ? (s.sessions_behind ? <span className="pill warn">{t('Behind')}</span> : <span className="pill pos">{t('Fresh')}</span>) : <span className="pill warn">{enumText(sn.data_quality_status)}</span>}</td></tr>
            );
          })}</tbody>
        </table></div>
      </section>
      <Notice tone="warn">{t('Quality failures stop a ticker from getting a recommendation or an alert until the data is fixed.')}{unranked.length > 0 && ` ${tn(unranked.length, '{n} ticker has no liquidity rank, which blocks its recommendations.', '{n} tickers have no liquidity rank, which blocks their recommendations.')}`}</Notice>
    </>
  );
}
