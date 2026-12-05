import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { api } from '../../api/endpoints';
import { keys, useAckAlert, useAlerts, useMarket, useRules } from '../../api/hooks';
import type { Rule } from '../../api/types';
import { usePageMeta } from '../../components/Layout';
import { useOverlays } from '../../components/overlays';
import { Empty, ErrorBox, Icon, Notice, PageHead, PageSkeleton, Tabs } from '../../components/ui';
import { alertReason, coolText, RULE_KINDS, ruleText, severityText } from '../../lib/domain';
import { f2, fdt, fdy, symbolOf } from '../../lib/format';
import { t } from '../../lib/i18n';
import { useAlertDrawer } from './AlertDetail';
import { RuleBuilder } from './RuleBuilder';

export function Alerts() {
  const { tab } = useParams();
  const rulesTab = tab === 'rules';
  usePageMeta(['Alerts', rulesTab ? 'Rules' : 'Inbox']);
  const alerts = useAlerts(true);
  const rules = useRules(true);
  const market = useMarket();
  const ack = useAckAlert();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const { openDrawer, closeDrawer, toast, confirm } = useOverlays();
  const openAlert = useAlertDrawer();
  const [ackingAll, setAckingAll] = useState(false);

  // Deep link from the palette: /alerts?open=<id>
  useEffect(() => {
    const id = params.get('open');
    const a = id && alerts.data?.find((x) => x.id === id);
    if (a && rules.data) { openAlert(a); setParams({}, { replace: true }); }
  }, [params, alerts.data, rules.data]); // eslint-disable-line react-hooks/exhaustive-deps

  if (alerts.isPending || rules.isPending) return <PageSkeleton />;
  const err = alerts.error ?? rules.error;
  if (err) return <ErrorBox error={err} onRetry={() => { void alerts.refetch(); void rules.refetch(); }} />;
  const alertList = alerts.data!, ruleList = rules.data!;
  const unread = alertList.filter((a) => !a.acknowledged_at);
  const ruleById = new Map(ruleList.map((r) => [r.id, r]));

  const builder = (rule?: Rule) => openDrawer(rule ? t('Edit rule') : t('New rule'), (
    <RuleBuilder rule={rule} stocks={market.data?.stocks ?? []} onError={toast}
      onDone={(msg) => { closeDrawer(); toast(msg); if (!rulesTab) navigate('/alerts/rules'); }} />
  ));
  const remove = (r: Rule) => confirm({
    title: t('Delete this rule?'), okLabel: t('Delete rule'),
    text: t('“{name}” will stop running. Past alerts from it stay in your inbox. This can’t be undone.', { name: `${symbolOf(r.ticker)} · ${ruleText(r)}` }),
    onOk: async () => {
      try { await api.monitoring.deleteRule(r.id); await qc.invalidateQueries({ queryKey: keys.rules }); toast(t('Rule deleted')); }
      catch (e) { toast(e instanceof Error ? e.message : t('Failed')); }
    },
  });
  const ackAll = async () => {
    setAckingAll(true);
    await Promise.allSettled(unread.map((a) => api.monitoring.ack(a.id)));
    await qc.invalidateQueries({ queryKey: keys.alerts });
    setAckingAll(false);
    toast(t('All alerts marked as read'));
  };

  return (
    <>
      <PageHead eyebrow={t('Monitoring · runs after each EGX session')} title={t('Alerts')}
        lead={t('Your rules are checked deterministically on validated end-of-day data. Stocks with stale data are skipped, never alerted.')}
        actions={rulesTab ? <button className="btn primary" id="rule-new" onClick={() => builder()}><Icon name="plus" />{t('New rule')}</button>
          : <button className="btn" onClick={ackAll} disabled={!unread.length || ackingAll}>{t('Mark all as read')}</button>} />
      <Tabs items={[{ to: '/alerts', label: t('Inbox'), count: unread.length || null }, { to: '/alerts/rules', label: t('Rules'), count: ruleList.length }]} />
      {!rulesTab ? (
        <section className="card">
          {alertList.length ? (
            <div className="list">
              {alertList.map((a) => {
                const r = ruleById.get(a.rule_id), isNew = !a.acknowledged_at;
                return (
                  <div key={a.id} className="li clickrow" style={{ alignItems: 'flex-start' }} onClick={() => openAlert(a)}>
                    <div className="row" style={{ gap: 20, alignItems: 'flex-start', minWidth: 0 }}>
                      <span className={`dot${isNew ? ' warn' : ''}`} style={{ marginTop: 9, opacity: isNew ? 1 : 0.3 }} />
                      <div style={{ minWidth: 0 }}>
                        <div className="row wrap" style={{ gap: 10 }}>
                          <span className="ticker">{symbolOf(a.ticker)}</span>
                          <span className={`pill${isNew ? ' warn' : ''}`}>{isNew ? t('New') : t('Read')}</span>
                          <span className={`pill ${a.severity === 'CRITICAL' ? 'neg' : a.severity === 'WARNING' ? 'warn' : ''}`}>{severityText(a.severity)}</span>
                        </div>
                        <b style={{ display: 'block', marginTop: 8, fontSize: 16 }}>{alertReason(a.reason)}</b>
                        {a.current_value != null && <div className="meta">{t('Observed {v} · threshold {th}', { v: f2(a.current_value), th: f2(a.threshold_value) })}</div>}
                        <div className="meta">{fdt(a.created_at)} · {r ? ruleText(r) : t('Deleted rule')}</div>
                      </div>
                    </div>
                    <div className="row" style={{ flex: 'none' }}>
                      {isNew && <button className="btn sm hide-m" onClick={(e) => { e.stopPropagation(); ack.mutate(a.id, { onSuccess: () => toast(t('Alert marked as read')) }); }}>{t('Mark read')}</button>}
                      <Icon name="arrowR" />
                    </div>
                  </div>
                );
              })}
            </div>
          ) : <Empty icon="bell" title={t('No alerts yet')} text={t('Alerts appear here after one of your rules triggers in a monitoring run.')} action={<Link className="btn" to="/alerts/rules">{t('Manage rules')}</Link>} />}
        </section>
      ) : (
        <>
          <section className="card">
            {ruleList.length ? (
              <div className="list">
                {ruleList.map((r) => (
                  <div className="li" key={r.id}>
                    <div className="row" style={{ gap: 20, minWidth: 0 }}>
                      <span className="ticker" style={{ width: 52 }}>{symbolOf(r.ticker)}</span>
                      <div style={{ minWidth: 0 }}><b>{ruleText(r)}</b><div className="meta">{RULE_KINDS[r.rule_type][0]} · {t('repeat after {d}', { d: coolText(r.cooldown_minutes) })} · {t('created {d}', { d: fdy(r.created_at) })}</div></div>
                    </div>
                    <div className="row" style={{ flex: 'none', gap: 6 }}>
                      <button className="iconbtn" aria-label={t('Edit rule')} onClick={() => builder(r)}><Icon name="edit" /></button>
                      <button className="iconbtn" aria-label={t('Delete rule')} data-del={r.id} onClick={() => remove(r)}><Icon name="trash" /></button>
                    </div>
                  </div>
                ))}
              </div>
            ) : <Empty icon="bell" title={t('No rules yet')} text={t('Create a rule to get an alert when a condition is met.')} action={<button className="btn primary" onClick={() => builder()}>{t('New rule')}</button>} />}
          </section>
          <Notice>{t('Rules are evaluated after each session (Sunday to Thursday) on validated data. FinMind never uses an AI model to decide whether a rule fired.')}</Notice>
        </>
      )}
    </>
  );
}
