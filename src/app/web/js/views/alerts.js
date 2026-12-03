/* Alerts inbox and monitoring rules (create, edit, delete). */
(function () {
'use strict';
const FM = window.FM, API = window.FMApi;
const { $, $$, esc, ic, f2, phead, tabs, empty, notice, toast, openDrawer, closeDrawer, confirmModal, V, KINDS, ruleText } = FM;

let pendingRuleBuilder = false;
FM.openRuleBuilderNext = () => { pendingRuleBuilder = true; };

V.alerts = async (sub) => {
  if (!FM.S.profile) return FM.lockedPage('Alerts');
  const [alerts, rules] = await Promise.all([FM.alerts(true), FM.rules(true), FM.market()]);
  const unread = alerts.filter(a => !a.acknowledged_at).length;
  const head = phead({ eyebrow: 'Monitoring · runs after each EGX session', title: 'Alerts', lead: 'Your rules are checked deterministically on validated end-of-day data. Stocks with stale data are skipped, never alerted.', actions: sub === 'rules' ? `<button class="btn primary" id="rule-new">${ic('plus')}New rule</button>` : `<button class="btn" id="ack-all" ${unread ? '' : 'disabled'}>Mark all as read</button>` });
  const t = tabs('alerts', [['', 'Inbox', unread || null], ['rules', 'Rules', rules.length]], sub || '');
  const ruleById = Object.fromEntries(rules.map(r => [r.id, r]));
  let body = '';
  if (!sub) {
    body = `<section class="card">${alerts.length ? `<div class="list">${alerts.map(a => { const r = ruleById[a.rule_id], isNew = !a.acknowledged_at; return `<div class="li clickrow" data-alert="${a.id}" style="align-items:flex-start"><div class="row" style="gap:20px;align-items:flex-start;min-width:0"><span class="dot ${isNew ? 'warn' : ''}" style="margin-top:9px;${isNew ? '' : 'opacity:.3'}"></span><div style="min-width:0"><div class="row wrap" style="gap:10px"><span class="ticker">${FM.symbolOf(a.ticker)}</span>${isNew ? '<span class="pill warn">New</span>' : '<span class="pill">Read</span>'}<span class="pill ${a.severity === 'CRITICAL' ? 'neg' : a.severity === 'WARNING' ? 'warn' : ''}">${esc(FM.sentence(a.severity.toLowerCase()))}</span></div><b style="display:block;margin-top:8px;font-size:16px">${esc(a.reason)}</b>${a.current_value != null ? `<div class="meta">Observed ${f2(a.current_value)} · threshold ${f2(a.threshold_value)}</div>` : ''}<div class="meta">${FM.fdt(a.created_at)} · ${r ? esc(ruleText(r)) : 'Deleted rule'}</div></div></div><div class="row" style="flex:none">${isNew ? `<button class="btn sm hide-m" data-ack="${a.id}">Mark read</button>` : ''}${ic('arrowR')}</div></div>`; }).join('')}</div>` : empty('bell', 'No alerts yet', 'Alerts appear here after one of your rules triggers in a monitoring run.', '<a class="btn" href="#alerts-rules">Manage rules</a>')}</section>`;
  } else {
    body = `<section class="card">${rules.length ? `<div class="list">${rules.map(r => `<div class="li"><div class="row" style="gap:20px;min-width:0"><span class="ticker" style="width:52px">${FM.symbolOf(r.ticker)}</span><div style="min-width:0"><b>${esc(ruleText(r))}</b><div class="meta">${esc(KINDS[r.rule_type] || r.rule_type)} · repeat after ${FM.coolText(r.cooldown_minutes)} · created ${FM.fdy(r.created_at)}</div></div></div><div class="row" style="flex:none;gap:6px"><button class="iconbtn" data-edit="${r.id}" aria-label="Edit rule">${ic('edit')}</button><button class="iconbtn" data-del="${r.id}" aria-label="Delete rule">${ic('trash')}</button></div></div>`).join('')}</div>` : empty('bell', 'No rules yet', 'Create a rule to get an alert when a condition is met.', '<button class="btn primary" id="rule-new">New rule</button>')}</section>
  ${notice('Rules are evaluated after each session (Sunday to Thursday) on validated data. FinMind never uses an AI model to decide whether a rule fired.')}`;
  }
  return { crumbs: ['Alerts', sub ? 'Rules' : 'Inbox'], html: head + t + body, init() { if (pendingRuleBuilder && sub === 'rules') { pendingRuleBuilder = false; setTimeout(() => ruleBuilder(), 250); } } };
};

function openAlert(id) {
  const a = (FM.S.alerts || []).find(x => x.id === id); if (!a) return;
  const r = (FM.S.rules || []).find(x => x.id === a.rule_id), sym = FM.symbolOf(a.ticker);
  const max = Math.max(100, (a.current_value || 0) * 1.2, (a.threshold_value || 0) * 1.2);
  const pos = v => Math.min(100, Math.max(0, v / max * 100));
  const ev = a.evidence || {};
  openDrawer(a.reason, `<div class="row wrap" style="gap:8px"><span class="ticker">${sym}</span>${!a.acknowledged_at ? '<span class="pill warn">New</span>' : '<span class="pill">Read</span>'}<span class="meta">${FM.fdt(a.created_at)}</span></div>
 ${a.current_value != null ? `<section class="card tight"><div class="eyebrow">${esc(FM.sentence(a.alert_type))}</div><div class="row" style="gap:12px;align-items:baseline;margin-top:8px"><span class="big">${f2(a.current_value)}</span><span class="meta">observed · threshold ${f2(a.threshold_value)}</span></div>
  ${a.threshold_value != null ? `<div class="thresh"><i style="width:${pos(a.current_value)}%"></i><b style="inset-inline-start:${pos(a.threshold_value)}%"><span style="${pos(a.threshold_value) < 15 ? 'left:0;translate:0 0' : pos(a.threshold_value) > 85 ? 'left:auto;right:0;translate:0 0' : ''}">Threshold ${f2(a.threshold_value)}</span></b></div>` : ''}</section>` : ''}
 <dl class="kv"><div><dt>Rule</dt><dd>${r ? esc(ruleText(r)) : 'Deleted'}</dd></div><div><dt>Rule type</dt><dd>${r ? esc(KINDS[r.rule_type]) : '—'}</dd></div><div><dt>Severity</dt><dd>${esc(FM.sentence(a.severity.toLowerCase()))}</dd></div><div><dt>Monitoring run</dt><dd>${a.run_id ? String(a.run_id).slice(0, 8) : '—'}</dd></div><div><dt>Cooldown</dt><dd>${r ? FM.coolText(r.cooldown_minutes) : '—'}</dd></div><div><dt>Data date</dt><dd>${esc(ev.snapshot_date || ev.date || ev.as_of || '—')}</dd></div></dl>
 ${Object.keys(ev).length ? `<details><summary class="meta" style="cursor:pointer">Evidence stored with the alert</summary><pre style="white-space:pre-wrap;font-size:12.5px;color:var(--ink-2)">${esc(JSON.stringify(ev, null, 2))}</pre></details>` : ''}
 <div class="row wrap">${!a.acknowledged_at ? `<button class="btn primary" data-ack="${a.id}">Mark as read</button>` : ''}<button class="btn" data-alert-ask="${a.id}">${ic('asst')}Explain this alert</button><a class="btn ghost" href="#stock-${sym}">Open ${sym}</a></div>`);
}
FM.openAlert = openAlert;

function ruleBuilder(rule) {
  const m = FM.S.market, p0 = rule ? rule.parameters : { threshold: 70, direction: 'above' };
  let kind = rule ? rule.rule_type : 'rsi_threshold';
  const fields = k => { const p = (rule && rule.rule_type === k) ? p0 : {}; const dirSeg = (v, any) => `<div class="field"><span class="flabel">Direction</span><div class="seg" id="rb-dir" role="group">${(any ? [['any', 'Either'], ['above', 'Rises'], ['below', 'Falls']] : [['above', 'Above'], ['below', 'Below']]).map(([x, l]) => `<button type="button" data-v="${x}" aria-pressed="${(v || (any ? 'any' : 'above')) === x}">${l}</button>`).join('')}</div></div>`;
    if (k === 'rsi_threshold') return `<div class="field"><label for="rb-v">RSI threshold</label><input class="input" id="rb-v" inputmode="decimal" value="${p.threshold ?? 70}"><span class="hint">Between 0 and 100, for example 70.</span><span class="err" hidden></span></div>${dirSeg(p.direction)}`;
    if (k === 'price_ma_cross') return `<div class="field"><span class="flabel">Moving average</span><div class="seg" id="rb-ma" role="group">${[20, 50].map(x => `<button type="button" data-v="${x}" aria-pressed="${(p.ma_period || 20) === x}">SMA ${x}</button>`).join('')}</div></div>${dirSeg(p.direction)}`;
    if (k === 'volatility_threshold') return `<div class="field"><label for="rb-v">ATR percentile above</label><input class="input" id="rb-v" inputmode="decimal" value="${p.atr_pct_threshold ?? 75}"><span class="hint">Greater than 0, up to 100.</span><span class="err" hidden></span></div>`;
    return `<div class="field"><label for="rb-v">Change of at least (points)</label><input class="input" id="rb-v" inputmode="decimal" value="${p.delta_threshold ?? 10}"><span class="hint">Setup score change between two sessions.</span><span class="err" hidden></span></div>${dirSeg(p.direction || 'any', true)}`; };
  const curTicker = rule ? rule.ticker : (m.stocks[0] || {}).ticker;
  openDrawer(rule ? 'Edit rule' : 'New rule', `<form id="rb-form" class="stack" style="gap:22px" novalidate>
  <div class="field"><label for="rb-t">Stock</label><select class="select" id="rb-t" ${rule ? 'disabled' : ''}>${m.stocks.map(s => `<option value="${s.ticker}" ${s.ticker === curTicker ? 'selected' : ''}>${s.symbol} · ${esc(s.name_en || '')}</option>`).join('')}</select>${rule ? '<span class="hint">To watch another stock, create a new rule.</span>' : ''}</div>
  <div class="field"><span class="flabel">Rule type</span><div class="stack" style="gap:8px" id="rb-kind">${Object.entries(KINDS).map(([k, l]) => `<button type="button" class="mode" data-kind="${k}" aria-pressed="${k === kind}" style="padding:12px 14px"><span><b style="display:block;font-size:14.5px">${l}</b><span class="meta">${{ rsi_threshold: 'RSI (14) goes above or below a level', price_ma_cross: 'Close crosses SMA 20 or SMA 50', volatility_threshold: 'ATR percentile rises above a level', score_change: 'Setup score moves by a number of points' }[k]}</span></span></button>`).join('')}</div></div>
  <div id="rb-fields" class="stack" style="gap:22px">${fields(kind)}</div>
  <div class="field"><label for="rb-cool">Don’t repeat for</label><select class="select" id="rb-cool">${FM.COOLDOWNS.map(([v, l]) => `<option value="${v}" ${rule && rule.cooldown_minutes === v ? 'selected' : !rule && v === 1440 ? 'selected' : ''}>${l}</option>`).join('')}</select></div>
  ${notice('Checked after each EGX session on validated end-of-day data.')}
  <div class="row"><button class="btn primary lg" type="submit" id="rb-save">${rule ? 'Save changes' : 'Create rule'}</button><button class="btn ghost lg" type="button" id="rb-cancel">Cancel</button></div></form>`, () => {
    $('#rb-kind').addEventListener('click', e => { const b = e.target.closest('[data-kind]'); if (!b) return; kind = b.dataset.kind; $$('#rb-kind [data-kind]').forEach(x => x.setAttribute('aria-pressed', x === b)); $('#rb-fields').innerHTML = fields(kind); });
    $('#rb-fields').addEventListener('click', e => { const b = e.target.closest('.seg button'); if (!b) return; $$('button', b.parentElement).forEach(x => x.setAttribute('aria-pressed', x === b)); });
    $('#rb-cancel').addEventListener('click', closeDrawer);
    $('#rb-form').addEventListener('submit', async e => {
      e.preventDefault(); const vEl = $('#rb-v'), v = vEl ? parseFloat(vEl.value) : null; const segv = id => { const b = $(`#${id} [aria-pressed="true"]`); return b ? b.dataset.v : null; };
      const fail = msg => { vEl.setAttribute('aria-invalid', 'true'); const er = vEl.parentElement.querySelector('.err'); er.textContent = msg; er.hidden = false; vEl.focus(); };
      let p;
      if (kind === 'rsi_threshold') { if (!(v > 0 && v < 100)) return fail('Enter a number between 0 and 100, for example 70.'); p = { rule_type: kind, threshold: v, direction: segv('rb-dir') }; }
      else if (kind === 'price_ma_cross') p = { rule_type: kind, ma_period: +segv('rb-ma'), direction: segv('rb-dir') };
      else if (kind === 'volatility_threshold') { if (!(v > 0 && v <= 100)) return fail('Enter a percentile greater than 0 and up to 100.'); p = { rule_type: kind, atr_pct_threshold: v }; }
      else { if (!(v > 0)) return fail('Enter a number of points greater than 0.'); const d = segv('rb-dir'); p = { rule_type: kind, delta_threshold: v, direction: d === 'any' ? null : d }; }
      const ticker = $('#rb-t').value, cooldown_minutes = +$('#rb-cool').value;
      const name = `${FM.symbolOf(ticker)} · ${ruleText({ rule_type: kind, parameters: p })}`;
      await FM.busy($('#rb-save'), async () => {
        try {
          if (rule) await API.monitoring.updateRule(rule.id, { name, parameters: p, cooldown_minutes });
          else await API.monitoring.createRule({ name, ticker, parameters: p, cooldown_minutes });
          toast(rule ? 'Rule updated: ' + name : 'Rule created: ' + name);
          closeDrawer(); FM.S.rules = null;
          if (location.hash !== '#alerts-rules') location.hash = 'alerts-rules'; else FM.render();
        } catch (err) { toast(err.message); }
      });
    });
  });
}
document.addEventListener('click', async e => {
  const al = e.target.closest('[data-alert]'); if (al && !e.target.closest('[data-ack]')) openAlert(al.dataset.alert);
  const a = e.target.closest('[data-ack]'); if (a) { try { await API.monitoring.ack(a.dataset.ack); } catch (err) { if (err.status !== 409) { toast(err.message); return; } } closeDrawer(); FM.S.alerts = null; await FM.render(); toast('Alert marked as read'); }
  const all = e.target.closest('#ack-all'); if (all) { await FM.busy(all, async () => { const open = (FM.S.alerts || []).filter(x => !x.acknowledged_at); await Promise.allSettled(open.map(x => API.monitoring.ack(x.id))); }); FM.S.alerts = null; await FM.render(); toast('All alerts marked as read'); }
  const q = e.target.closest('[data-alert-ask]'); if (q) { const x = (FM.S.alerts || []).find(y => y.id === q.dataset.alertAsk); closeDrawer(); if (x) FM.askAssistantAboutAlert(x); }
  if (e.target.closest('#rule-new')) { await FM.market(); ruleBuilder(); }
  const ed = e.target.closest('[data-edit]'); if (ed) { await FM.market(); ruleBuilder((FM.S.rules || []).find(r => r.id === ed.dataset.edit)); }
  const del = e.target.closest('[data-del]'); if (del) { const r = (FM.S.rules || []).find(x => x.id === del.dataset.del); confirmModal('Delete this rule?', `“${FM.symbolOf(r.ticker)} · ${ruleText(r)}” will stop running. Past alerts from it stay in your inbox. This can’t be undone.`, 'Delete rule', async () => { try { await API.monitoring.deleteRule(r.id); FM.S.rules = null; FM.render(); toast('Rule deleted'); } catch (err) { toast(err.message); } }); }
});
})();
