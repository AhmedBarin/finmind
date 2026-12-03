/** Alert detail drawer, shared by Home and the Alerts inbox. */
import { useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { keys, useAckAlert } from '../../api/hooks';
import type { Alert, Rule } from '../../api/types';
import { useOverlays } from '../../components/overlays';
import { Icon } from '../../components/ui';
import { coolText, RULE_KINDS, ruleText } from '../../lib/domain';
import { f2, fdt, sentence, symbolOf } from '../../lib/format';

function AlertBody({ a, rule, onAck, onExplain }: { a: Alert; rule?: Rule; onAck: () => void; onExplain: () => void }) {
  const sym = symbolOf(a.ticker);
  const max = Math.max(100, (a.current_value ?? 0) * 1.2, (a.threshold_value ?? 0) * 1.2);
  const pos = (v: number) => Math.min(100, Math.max(0, (v / max) * 100));
  const ev = (a.evidence ?? {}) as Record<string, unknown>;
  const th = a.threshold_value != null ? pos(a.threshold_value) : null;
  return (
    <>
      <div className="row wrap" style={{ gap: 8 }}>
        <span className="ticker">{sym}</span>
        <span className={`pill${a.acknowledged_at ? '' : ' warn'}`}>{a.acknowledged_at ? 'Read' : 'New'}</span>
        <span className="meta">{fdt(a.created_at)}</span>
      </div>
      {a.current_value != null && (
        <section className="card tight">
          <div className="eyebrow">{sentence(a.alert_type)}</div>
          <div className="row" style={{ gap: 12, alignItems: 'baseline', marginTop: 8 }}>
            <span className="big">{f2(a.current_value)}</span><span className="meta">observed · threshold {f2(a.threshold_value)}</span>
          </div>
          {th !== null && (
            <div className="thresh"><i style={{ width: `${pos(a.current_value)}%` }} />
              <b style={{ insetInlineStart: `${th}%` }}><span style={th < 15 ? { left: 0, translate: '0 0' } : th > 85 ? { left: 'auto', right: 0, translate: '0 0' } : undefined}>Threshold {f2(a.threshold_value)}</span></b>
            </div>
          )}
        </section>
      )}
      <dl className="kv">
        <div><dt>Rule</dt><dd>{rule ? ruleText(rule) : 'Deleted'}</dd></div>
        <div><dt>Rule type</dt><dd>{rule ? RULE_KINDS[rule.rule_type][0] : '—'}</dd></div>
        <div><dt>Severity</dt><dd>{sentence(a.severity.toLowerCase())}</dd></div>
        <div><dt>Monitoring run</dt><dd>{a.run_id ? a.run_id.slice(0, 8) : '—'}</dd></div>
        <div><dt>Cooldown</dt><dd>{rule ? coolText(rule.cooldown_minutes) : '—'}</dd></div>
        <div><dt>Data date</dt><dd>{String(ev.snapshot_date ?? ev.date ?? '—')}</dd></div>
      </dl>
      {Object.keys(ev).length > 0 && (
        <details><summary className="meta" style={{ cursor: 'pointer' }}>Evidence stored with the alert</summary>
          <pre style={{ whiteSpace: 'pre-wrap', fontSize: 12.5, color: 'var(--ink-2)' }}>{JSON.stringify(ev, null, 2)}</pre></details>
      )}
      <div className="row wrap">
        {!a.acknowledged_at && <button className="btn primary" onClick={onAck}>Mark as read</button>}
        <button className="btn" onClick={onExplain}><Icon name="asst" />Explain this alert</button>
        <Link className="btn ghost" to={`/markets/${sym}`}>Open {sym}</Link>
      </div>
    </>
  );
}

export function useAlertDrawer() {
  const { openDrawer, closeDrawer, toast } = useOverlays();
  const qc = useQueryClient();
  const ack = useAckAlert();
  const navigate = useNavigate();
  return (a: Alert) => {
    const rule = qc.getQueryData<Rule[]>(keys.rules)?.find((r) => r.id === a.rule_id);
    openDrawer(a.reason, (
      <AlertBody a={a} rule={rule}
        onAck={() => ack.mutate(a.id, { onSuccess: () => { closeDrawer(); toast('Alert marked as read'); }, onError: (e) => toast(e.message) })}
        onExplain={() => { closeDrawer(); navigate(`/assistant?alert=${a.id}`); }} />
    ));
  };
}
