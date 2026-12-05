/** Ctrl/⌘ K command palette: pages, EGX30 stocks and alerts. */
import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAlerts, useMarket } from '../api/hooks';
import { alertReason, companyName } from '../lib/domain';
import { f2, fd, symbolOf } from '../lib/format';
import { t, tx } from '../lib/i18n';
import { useSession } from '../lib/session';

const PAGES: [string, string][] = [
  ['/', 'Home'], ['/recommendations', 'Recommendations'], ['/recommendations/evaluate', 'Evaluate a stock'],
  ['/recommendations/history', 'Recommendation history'], ['/markets', 'Markets'], ['/news', 'News'],
  ['/news/search', 'Search news'], ['/assistant', 'Assistant'],
  ['/alerts', 'Alerts inbox'], ['/alerts/rules', 'Alert rules'], ['/profile', 'Profile'],
  ['/profile/constraints', 'Edit constraints'], ['/profile/history', 'Profile history'], ['/profile/audit', 'Audit log'],
  ['/profile/learned', 'Learned preferences'], ['/interview', 'Interview'], ['/preferences', 'Preferences'],
];
interface Item { group: string; label: string; hint: string; to: string; search?: string }

export function Palette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { profile, isAdmin } = useSession();
  const market = useMarket();
  const alerts = useAlerts(!!profile);
  const navigate = useNavigate();
  const [q, setQ] = useState('');
  const [sel, setSel] = useState(0);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => { if (open) { setQ(''); setSel(0); setTimeout(() => input.current?.focus(), 30); } }, [open]);

  const items = useMemo<Item[]>(() => {
    const pages = [...PAGES, ...(isAdmin ? ([['/admin', 'Admin · monitoring runs'], ['/admin/data', 'Admin · data health']] as [string, string][]) : [])];
    const all: Item[] = [
      ...pages.map(([to, label]) => ({ group: t('Pages'), label: tx(label), hint: t('Page'), to, search: label })),
      ...(market.data?.stocks ?? []).map((s) => ({
        group: t('EGX30 stocks'), label: `${s.symbol} · ${companyName(s)}`, hint: s.last_close != null ? t('EGP {price}', { price: f2(s.last_close) }) : '',
        to: `/markets/${s.symbol}`, search: `${s.name_en ?? ''} ${s.name_ar ?? ''}`,
      })),
      ...(alerts.data ?? []).map((a) => ({ group: t('Alerts'), label: `${symbolOf(a.ticker)} · ${alertReason(a.reason)}`, hint: fd(a.created_at), to: `/alerts?open=${a.id}` })),
    ];
    // Match the shown label and, for pages and stocks, the other language too.
    const needle = q.trim().toLowerCase();
    return all.filter((i) => `${i.label} ${i.search ?? ''}`.toLowerCase().includes(needle)).slice(0, 60);
  }, [q, market.data, alerts.data, isAdmin]);

  const go = (i: Item | undefined) => { if (!i) return; onClose(); navigate(i.to); };
  let group = '';
  return (
    <div className={`palette${open ? ' open' : ''}`} role="dialog" aria-modal="true" aria-label={t('Search')} aria-hidden={!open}>
      <div className="pin">
        <svg className="i" viewBox="0 0 24 24"><circle cx="10.8" cy="10.8" r="6.8" /><path d="m16 16 5 5" /></svg>
        <input ref={input} value={q} placeholder={t('Search EGX stocks and pages')} aria-label={t('Search')} autoComplete="off"
          onChange={(e) => { setQ(e.target.value); setSel(0); }}
          onKeyDown={(e) => {
            if (e.key === 'ArrowDown') { e.preventDefault(); setSel((s) => Math.min(s + 1, items.length - 1)); }
            else if (e.key === 'ArrowUp') { e.preventDefault(); setSel((s) => Math.max(s - 1, 0)); }
            else if (e.key === 'Enter') go(items[sel]);
            else if (e.key === 'Escape') onClose();
          }} />
        <kbd>Esc</kbd>
      </div>
      <ul role="listbox">
        {items.length === 0 && <li className="grp">{t('No matches')}</li>}
        {items.flatMap((i, idx) => {
          const out = [];
          if (i.group !== group) { group = i.group; out.push(<li key={`g-${group}`} className="grp" role="presentation">{group}</li>); }
          out.push(
            <li key={`${i.group}-${i.label}`} role="option" aria-selected={idx === sel} onClick={() => go(i)} onMouseEnter={() => setSel(idx)}>
              <span>{i.label}</span><span className="meta num">{i.hint}</span>
            </li>,
          );
          return out;
        })}
      </ul>
    </div>
  );
}
