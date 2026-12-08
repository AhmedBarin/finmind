/** Small presentational building blocks used across screens. */
import { useId, type ReactNode } from 'react';
import { Link, NavLink } from 'react-router-dom';
import { ApiError } from '../api/client';
import type { Decision, MarketStatus } from '../api/types';
import { DEC, type Gate } from '../lib/domain';
import { t, useLocale } from '../lib/i18n';
import { useCountUp } from '../lib/motion';
import { ICONS, type IconName } from './icon-paths';

export function Icon({ name, className = 'i' }: { name: IconName; className?: string }) {
  return <svg className={className} data-icon={name} viewBox="0 0 24 24" aria-hidden="true" dangerouslySetInnerHTML={{ __html: ICONS[name] }} />;
}

export function Logo({ ink = false, size = 24 }: { ink?: boolean; size?: number }) {
  const uid = useId();
  const fill = ink ? 'var(--ink)' : '#f3f2ef';
  const id = `fmc-${uid}`;
  return (
    <svg viewBox="8 4 84 92" width={size} height={(size * 28) / 24} aria-hidden="true" style={{ flex: 'none' }}>
      <clipPath id={id}><rect y="8" width="100" height="84" /></clipPath>
      <rect x="14" y="8" width="12" height="84" style={{ fill }} />
      <path clipPath={`url(#${id})`} d="M20 20 L50 64 L80 20" fill="none" style={{ stroke: fill }} strokeWidth="12" strokeMiterlimit="10" />
      <rect x="74" y="8" width="12" height="64" fill="#8da4d0" />
    </svg>
  );
}

export function Wordmark({ color = '#f3f2ef', height = 18 }: { color?: string; height?: number }) {
  return (
    <svg className="wm" viewBox="0 0 353 80" height={height} aria-label="FinMind">
      <g style={{ fill: color }}>
        <rect x="0" y="0" width="11" height="80" /><rect x="0" y="0" width="46" height="11" /><rect x="0" y="34" width="37" height="11" />
        <rect x="55" y="24" width="11" height="56" /><rect x="77" y="24" width="11" height="56" /><rect x="133" y="0" width="11" height="80" />
        <rect x="198" y="0" width="11" height="80" /><rect x="220" y="24" width="11" height="56" /><rect x="242" y="24" width="11" height="56" />
        <rect x="342" y="0" width="11" height="80" />
      </g>
      <rect x="55" y="2" width="11" height="11" fill="#8da4d0" /><rect x="220" y="2" width="11" height="11" fill="#8da4d0" />
      <g fill="none" style={{ stroke: color }} strokeWidth="11">
        <path d="M82.5 80 V46.5 A17 17 0 0 1 116.5 46.5 V80" /><path d="M138.5 9 L171 66 L203.5 9" strokeMiterlimit="10" />
        <path d="M247.5 80 V46.5 A17 17 0 0 1 281.5 46.5 V80" /><circle cx="325" cy="52" r="22.5" />
      </g>
    </svg>
  );
}

export function Motif() {
  return (
    <svg className="motif" viewBox="8 4 84 92" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.2">
      <rect x="14" y="8" width="12" height="84" /><path d="M20 20 L50 64 L80 20" /><path d="M26 22 L50 57 L74 22" />
      <rect x="74" y="8" width="12" height="64" style={{ stroke: 'var(--accent)' }} />
    </svg>
  );
}

export const Pill = ({ tone = '', large, children }: { tone?: string; large?: boolean; children: ReactNode }) => (
  <span className={`pill ${tone}${large ? ' lg' : ''}`}>{children}</span>
);

export function DecisionPill({ decision, large }: { decision: Decision; large?: boolean }) {
  const [label, tone, glyph] = DEC[decision];
  return <span className={`pill dec ${tone}${large ? ' lg' : ''}`}>{glyph} {label}</span>;
}

export function MarketStatusBadge({ status }: { status?: MarketStatus | null }) {
  const { locale } = useLocale();
  if (!status) return null;
  const normalized = status.status.trim().toLowerCase();
  const label = normalized === 'open'
    ? t('EGX Open')
    : normalized === 'closed'
      ? t('EGX Closed')
      : locale === 'ar' && status.status_ar
        ? status.status_ar
        : status.status;
  return (
    <span className={`pill ${status.is_open ? 'pos' : ''}`} title={status.status_date ?? undefined}>
      <i className={`dot ${status.is_open ? 'pos' : ''}`} aria-hidden="true" />
      {label}
    </span>
  );
}

export function Spark({ data, tone, height = 40 }: { data: (number | null | undefined)[]; tone?: string; height?: number }) {
  const d = data.filter((v): v is number => typeof v === 'number' && Number.isFinite(v));
  const w = 120;
  if (d.length < 2) return <svg className="spark" style={{ height }} viewBox={`0 0 ${w} ${height}`} aria-hidden="true" />;
  const mn = Math.min(...d), mx = Math.max(...d), sp = mx - mn || 1;
  const pts = d.map((v, i) => `${((i / (d.length - 1)) * w).toFixed(1)},${(height - 3 - ((v - mn) / sp) * (height - 6)).toFixed(1)}`);
  const col = tone === 'neg' ? 'var(--neg)' : tone === 'pos' ? 'var(--pos)' : 'var(--muted)';
  return (
    <svg className="spark" style={{ height }} viewBox={`0 0 ${w} ${height}`} preserveAspectRatio="none" aria-hidden="true">
      <path d={`M${pts.join(' L')}`} style={{ stroke: col }} vectorEffect="non-scaling-stroke" pathLength={1} />
    </svg>
  );
}

export function Ring({ value, size = 64, stroke = 6 }: { value: number | null | undefined; size?: number; stroke?: number }) {
  const v = Math.max(0, Math.min(100, Math.round(value ?? 0)));
  const shown = useCountUp(v, { duration: 1100 });
  const r = (size - stroke) / 2, c = 2 * Math.PI * r, h = size / 2;
  return (
    <svg className="ring" width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={t('Score {v} of 100', { v })}>
      <circle className="trk" cx={h} cy={h} r={r} fill="none" strokeWidth={stroke} />
      <circle className="val" cx={h} cy={h} r={r} fill="none" strokeWidth={stroke} strokeDasharray={c.toFixed(2)} strokeDashoffset={(c * (1 - v / 100)).toFixed(2)} transform={`rotate(-90 ${h} ${h})`} style={{ ['--c' as string]: c.toFixed(2) }} />
      <text x="50%" y="50%" textAnchor="middle" dominantBaseline="central" style={{ fontSize: Math.round(size / 4) }}>{Math.round(shown ?? v)}</text>
    </svg>
  );
}

export const Notice = ({ tone = '', children }: { tone?: string; children: ReactNode }) => (
  <div className={`notice ${tone}`}><Icon name="info" /><span>{children}</span></div>
);

export function PageHead({ eyebrow, title, lead, actions, back, hero }: {
  eyebrow?: ReactNode; title: ReactNode; lead?: ReactNode; actions?: ReactNode; back?: [string, string];
  /** The title is the target of a view-transition morph from a list. */
  hero?: boolean;
}) {
  return (
    <header className="phead" data-anim="head">
      <div>
        {back && <Link className="back" to={back[0]}><Icon name="arrowL" />{back[1]}</Link>}
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h1 className={`h1${hero ? ' vt-hero' : ''}`} id="page-title">{title}</h1>
        {lead && <p className="lead">{lead}</p>}
      </div>
      {actions && <div className="actions">{actions}</div>}
    </header>
  );
}

/** NavLink sets aria-current="page" on the active tab, which the CSS styles. */
export function Tabs({ items }: { items: { to: string; label: string; count?: number | null }[] }) {
  return (
    <nav className="tabs" aria-label={t('Sections')}>
      {items.map((t) => (
        <NavLink key={t.to} to={t.to} end className="tab">
          {({ isActive }) => <>
            {t.label}{t.count != null && <span className="count">{t.count}</span>}
            {isActive && <i className="tab-hl" aria-hidden="true" />}
          </>}
        </NavLink>
      ))}
    </nav>
  );
}

export const Empty = ({ icon, title, text, action }: { icon: IconName; title: string; text: string; action?: ReactNode }) => (
  <div className="empty"><div className="ic"><Icon name={icon} /></div><h3 className="h3">{title}</h3><p className="sub">{text}</p>{action}</div>
);

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const e = error instanceof ApiError ? error : null;
  const title = e?.status === 503 ? t('This service isn’t available right now') : e?.status === 0 ? t('Can’t reach the server') : t('Something went wrong');
  return (
    <div className="card errorbox" role="alert">
      <h3 className="h3">{title}</h3>
      <p className="sub">{error instanceof Error ? error.message : t('Unknown error')}</p>
      {e && e.status > 0 && <code>{e.path} · HTTP {e.status}</code>}
      {onRetry && <button className="btn" onClick={onRetry}><Icon name="refresh" />{t('Try again')}</button>}
    </div>
  );
}

/** A number that counts up to its value (under a second); `format` renders
 * each frame. With reduced motion it shows the final value at once. */
export function CountUp({ value, format = (n) => String(Math.round(n)) }: { value: number | null | undefined; format?: (n: number) => string }) {
  const shown = useCountUp(value);
  return <span className="countup">{format((typeof value === 'number' && Number.isFinite(value) ? shown ?? value : value) as number)}</span>;
}

export const Skeleton = ({ height = 120, width }: { height?: number; width?: string }) => (
  <div className="skel" style={{ height, width }} />
);
export const PageSkeleton = () => (
  <div className="loading-page"><Skeleton height={90} /><Skeleton height={280} /><Skeleton height={180} /></div>
);

const GI = { pass: ['Pass', 'pass', '✓'], warn: ['Partial', 'warn', '–'], fail: ['Fail', 'fail', '✕'], skip: ['Not checked', '', '·'] } as const;
const giLabel = (k: keyof typeof GI) => t(GI[k][0]);
export function GateList({ gates }: { gates: Gate[] }) {
  return (
    <div className="list">
      {gates.map((g) => {
        const [, cls, glyph] = GI[g.status];
        const label = giLabel(g.status);
        return (
          <div className="gate" key={g.name}>
            <span className={`gi ${cls}`} aria-label={label}>{glyph}</span>
            <div><b>{g.name}</b><div className="meta">{g.detail}</div></div>
            <span className={`pill ${cls === 'pass' ? 'pos' : cls === 'fail' ? 'neg' : cls === 'warn' ? 'warn' : ''} hide-m`}>{label}</span>
          </div>
        );
      })}
    </div>
  );
}

export const Meter = ({ value, color }: { value: number | null | undefined; color?: string }) => (
  <div className="meter"><i style={{ width: `${Math.max(0, Math.min(100, value ?? 0))}%`, background: color }} /></div>
);

/** Typing dots used while an agent answers. */
export const Typing = () => <div className="msg"><span className="typing"><i /><i /><i /></span></div>;
