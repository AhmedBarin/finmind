import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useParams } from 'react-router-dom';
import { api } from '../api/endpoints';
import { keys, useMarket } from '../api/hooks';
import type { MonitoringRun } from '../api/types';
import { usePageMeta } from '../components/Layout';
import { useOverlays } from '../components/overlays';
import { Empty, ErrorBox, Icon, Notice, PageHead, Skeleton, Tabs } from '../components/ui';
import { f0, f2, fd, fdt, fdy, sentence, toDate } from '../lib/format';
import { useSession } from '../lib/session';

const STATUS: Record<string, string> = { completed: 'pos', success: 'pos', running: 'acc', failed: 'neg', partial: 'warn' };
const duration = (r: MonitoringRun) => {
  const a = toDate(r.started_at), b = toDate(r.finished_at);
  if (!a || !b) return '—';
  const s = (b.getTime() - a.getTime()) / 1000;
  return s < 60 ? `${s.toFixed(1)} s` : `${(s / 60).toFixed(1)} min`;
};

export function Admin() {
  const { tab } = useParams();
  usePageMeta(['Admin', tab === 'data' ? 'Data health' : 'Monitoring runs']);
  const { isAdmin } = useSession();
  if (!isAdmin) return <><PageHead eyebrow="Operators only" title="Admin" /><div className="card"><Empty icon="lock" title="You don’t have access" text="This area is for FinMind operators (accounts with the admin role)." /></div></>;
  return (
    <>
      {tab === 'data' ? <PageHead eyebrow="Operators only" title="Admin" lead="Monitoring runs and market-data health. Investors never see this area." /> : <RunsHead />}
      <Tabs items={[{ to: '/admin', label: 'Monitoring runs' }, { to: '/admin/data', label: 'Data health' }]} />
      {tab === 'data' ? <DataHealth /> : <Runs />}
    </>
  );
}

function RunsHead() {
  const qc = useQueryClient();
  const { toast } = useOverlays();
  const run = useMutation({
    mutationFn: api.monitoring.runNow,
    onSuccess: () => { toast('Monitoring run started. Refreshing in a few seconds.'); setTimeout(() => void qc.invalidateQueries({ queryKey: ['runs'] }), 4000); setTimeout(() => void qc.invalidateQueries({ queryKey: keys.alerts }), 4000); },
    onError: (e) => toast(e.message),
  });
  return <PageHead eyebrow="Operators only" title="Admin" lead="Monitoring runs and market-data health. Investors never see this area."
    actions={<button className="btn primary" onClick={() => run.mutate()} disabled={run.isPending}><Icon name="refresh" />Run monitoring now</button>} />;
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
          {([['Last run', fdt(last.started_at), sentence(last.status)], ['Rules evaluated', f0(last.rules_evaluated), 'in the last run'], ['Skipped', f0(last.rules_skipped), 'stale or missing data'], ['Triggered', f0(last.rules_triggered), `${f0(last.rules_errored)} errored`]] as const).map(([a, b, c]) => (
            <div key={a}><div className="lbl">{a}</div><div className="big" style={{ marginTop: 10 }}>{b}</div><div className="meta" style={{ marginTop: 4 }}>{c}</div></div>
          ))}
        </div>
      )}
      <section className="card">
        <div className="cardhead"><div><h2 className="h2">Runs</h2><p className="meta">Scheduled after each session · deterministic, no AI model involved</p></div></div>
        {list.length ? (
          <div className="tablewrap"><table className="tbl">
            <thead><tr><th>Run</th><th>Started</th><th>Status</th><th className="r">Evaluated</th><th className="r">Triggered</th><th className="r">Skipped</th><th className="r">Errored</th><th className="r hide-m">Duration</th></tr></thead>
            <tbody>{list.map((r) => (
              <tr key={r.id}><td><b>{r.id.slice(0, 8)}</b>{r.error_message && <div className="meta" style={{ whiteSpace: 'normal' }}>{r.error_message}</div>}</td>
                <td>{fdt(r.started_at)}</td><td><span className={`pill ${STATUS[r.status.toLowerCase()] ?? ''}`}>{sentence(r.status)}</span></td>
                <td className="r">{f0(r.rules_evaluated)}</td><td className="r">{f0(r.rules_triggered)}</td><td className="r">{f0(r.rules_skipped)}</td><td className="r">{f0(r.rules_errored)}</td><td className="r hide-m">{duration(r)}</td></tr>
            ))}</tbody>
          </table></div>
        ) : <Empty icon="db" title="No runs yet" text="Runs appear after the scheduler fires or you run monitoring manually." />}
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
        {([['Tickers tracked', m.count, `${m.universe} · ${m.universe_version}`], ['Fresh', fresh, `closed ${fd(m.as_of)}`], ['Stale', stale.length, stale.map((s) => s.symbol).join(', ') || 'None'], ['Not usable', unusable.length, unusable.map((s) => s.symbol).join(', ') || 'Every snapshot valid']] as const).map(([a, b, c], i) => (
          <div key={a}><div className="lbl">{a}</div><div className="big" style={{ marginTop: 10, color: i >= 2 && b ? 'var(--warn)' : undefined }}>{b}</div><div className="meta" style={{ marginTop: 4 }}>{c}</div></div>
        ))}
      </div>
      <section className="card">
        <div className="cardhead"><div><h2 className="h2">Per-ticker freshness</h2><p className="meta">Latest stored close and newest snapshot for each ticker</p></div></div>
        <div className="tablewrap"><table className="tbl">
          <thead><tr><th>Ticker</th><th>Last close</th><th className="r">Sessions behind</th><th>Snapshot</th><th className="r hide-m">Liquidity rank</th><th>Status</th></tr></thead>
          <tbody>{m.stocks.map((s) => {
            const sn = s.snapshot;
            return (
              <tr key={s.symbol}><td><span className="ticker">{s.symbol}</span></td><td>{fdy(s.last_price_date)} · {f2(s.last_close)}</td><td className="r">{s.sessions_behind ?? '—'}</td>
                <td>{sn ? fdy(sn.date) : '—'}</td><td className="r hide-m">{sn?.liquidity_rank_pct != null ? f0(sn.liquidity_rank_pct) : '—'}</td>
                <td>{!sn ? <span className="pill warn">No snapshot</span> : sn.data_quality_status === 'valid' ? (s.sessions_behind ? <span className="pill warn">Behind</span> : <span className="pill pos">Fresh</span>) : <span className="pill warn">{sentence(sn.data_quality_status)}</span>}</td></tr>
            );
          })}</tbody>
        </table></div>
      </section>
      <Notice tone="warn">Quality failures stop a ticker from getting a recommendation or an alert until the data is fixed.{unranked.length > 0 && ` ${unranked.length} ticker(s) have no liquidity rank, which blocks their recommendations.`}</Notice>
    </>
  );
}
