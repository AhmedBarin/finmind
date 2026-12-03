/* Admin: monitoring runs and market-data health. Shown to users with role "admin". */
(function () {
'use strict';
const FM = window.FM, API = window.FMApi;
const { esc, ic, f0, f2, phead, tabs, empty, notice, toast, V } = FM;

const dur = r => { if (!r.started_at || !r.finished_at) return '—'; const s = (FM.toDate(r.finished_at) - FM.toDate(r.started_at)) / 1000; return s < 60 ? s.toFixed(1) + ' s' : (s / 60).toFixed(1) + ' min'; };
const ST = { completed: 'pos', success: 'pos', running: 'acc', failed: 'neg', partial: 'warn' };

V.admin = async (sub) => {
  if (!FM.S.me || FM.S.me.role !== 'admin') return { crumbs: ['Admin'], html: `${phead({ eyebrow: 'Operators only', title: 'Admin' })}<div class="card">${empty('lock', 'You don’t have access', 'This area is for FinMind operators (accounts with the admin role).')}</div>` };
  const head = phead({ eyebrow: 'Operators only', title: 'Admin', lead: 'Monitoring runs and market-data health. Investors never see this area.', actions: sub === 'data' ? '' : `<button class="btn primary" id="run-now">${ic('refresh')}Run monitoring now</button>` });
  let body = '', count = null;
  if (!sub) {
    const runs = await API.monitoring.runs(20); count = runs.length; const last = runs[0];
    body = `${last ? `<div class="stats four">${[['Last run', FM.fdt(last.started_at), esc(FM.sentence(last.status))], ['Rules evaluated', f0(last.rules_evaluated), 'in the last run'], ['Skipped', f0(last.rules_skipped), 'stale or missing data'], ['Triggered', f0(last.rules_triggered), `${f0(last.rules_errored)} errored`]].map(([a, b, c]) => `<div><div class="lbl">${a}</div><div class="big" style="margin-top:10px">${b}</div><div class="meta" style="margin-top:4px">${c}</div></div>`).join('')}</div>` : ''}
  <section class="card"><div class="cardhead"><div><h2 class="h2">Runs</h2><p class="meta">Scheduled after each session · deterministic, no AI model involved</p></div></div>${runs.length ? `<div class="tablewrap"><table class="tbl"><thead><tr><th>Run</th><th>Started</th><th>Status</th><th class="r">Evaluated</th><th class="r">Triggered</th><th class="r">Skipped</th><th class="r">Errored</th><th class="r hide-m">Duration</th></tr></thead><tbody>${runs.map(r => `<tr><td><b>${esc(r.id.slice(0, 8))}</b>${r.error_message ? `<div class="meta" style="white-space:normal">${esc(r.error_message)}</div>` : ''}</td><td>${FM.fdt(r.started_at)}</td><td><span class="pill ${ST[String(r.status).toLowerCase()] || ''}">${esc(FM.sentence(r.status))}</span></td><td class="r">${f0(r.rules_evaluated)}</td><td class="r">${f0(r.rules_triggered)}</td><td class="r">${f0(r.rules_skipped)}</td><td class="r">${f0(r.rules_errored)}</td><td class="r hide-m">${dur(r)}</td></tr>`).join('')}</tbody></table></div>` : empty('db', 'No runs yet', 'Runs appear after the scheduler fires or you run monitoring manually.')}</section>`;
  } else {
    const m = await FM.market(true);
    const fresh = m.stocks.filter(s => s.sessions_behind === 0).length, stale = m.stocks.filter(s => s.sessions_behind > 0), noSnap = m.stocks.filter(s => !s.snapshot || s.snapshot.data_quality_status !== 'valid'), unranked = m.stocks.filter(s => s.snapshot && s.snapshot.liquidity_rank_pct == null);
    body = `<div class="stats four">${[['Tickers tracked', m.count, `${esc(m.universe)} · ${esc(m.universe_version)}`], ['Fresh', fresh, `closed ${FM.fd(m.as_of)}`], ['Stale', stale.length, stale.map(s => s.symbol).join(', ') || 'None'], ['Not usable', noSnap.length, noSnap.map(s => s.symbol).join(', ') || 'Every snapshot valid']].map(([a, b, c], i) => `<div><div class="lbl">${a}</div><div class="big" style="margin-top:10px;${i >= 2 && b ? 'color:var(--warn)' : ''}">${b}</div><div class="meta" style="margin-top:4px">${c}</div></div>`).join('')}</div>
  <section class="card"><div class="cardhead"><div><h2 class="h2">Per-ticker freshness</h2><p class="meta">Latest stored close and newest snapshot for each ticker</p></div></div><div class="tablewrap"><table class="tbl"><thead><tr><th>Ticker</th><th>Last close</th><th class="r">Sessions behind</th><th>Snapshot</th><th class="r hide-m">Liquidity rank</th><th>Status</th></tr></thead><tbody>${m.stocks.map(s => { const sn = s.snapshot; return `<tr><td><span class="ticker">${s.symbol}</span></td><td>${FM.fdy(s.last_price_date)} · ${f2(s.last_close)}</td><td class="r">${s.sessions_behind ?? '—'}</td><td>${sn ? FM.fdy(sn.date) : '—'}</td><td class="r hide-m">${sn && sn.liquidity_rank_pct != null ? f0(sn.liquidity_rank_pct) : '—'}</td><td>${!sn ? '<span class="pill warn">No snapshot</span>' : sn.data_quality_status === 'valid' ? (s.sessions_behind ? '<span class="pill warn">Behind</span>' : '<span class="pill pos">Fresh</span>') : `<span class="pill warn">${esc(FM.sentence(sn.data_quality_status))}</span>`}</td></tr>`; }).join('')}</tbody></table></div></section>
  ${notice(`Quality failures stop a ticker from getting a recommendation or an alert until the data is fixed.${unranked.length ? ` ${unranked.length} ticker(s) have no liquidity rank, which blocks their recommendations.` : ''}`, 'warn')}`;
  }
  const t = tabs('admin', [['', 'Monitoring runs', count], ['data', 'Data health']], sub || '');
  return { crumbs: ['Admin', sub ? 'Data health' : 'Monitoring runs'], html: head + t + body };
};
document.addEventListener('click', async e => {
  const b = e.target.closest('#run-now'); if (!b) return;
  await FM.busy(b, async () => { try { await API.monitoring.runNow(); toast('Monitoring run started. Refreshing in a few seconds.'); setTimeout(() => { if (location.hash.startsWith('#admin')) FM.render(); }, 4000); } catch (err) { toast(err.message); } });
});
})();
