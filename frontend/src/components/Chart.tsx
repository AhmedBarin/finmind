/** Price/index line chart with range buttons and a hover readout (ported from the mockup). */
import { useEffect, useMemo, useRef, useState } from 'react';
import { f2, fd, fdy, pct, dcls } from '../lib/format';
import { t, tx } from '../lib/i18n';
import { prefersReducedMotion } from '../lib/motion';

export const RANGES = { '1W': 5, '1M': 22, '3M': 64, '1Y': 250 } as const;
export type Range = keyof typeof RANGES;
export interface Series { dates: string[]; values: number[] }

const nice = (x: number) => {
  const p = 10 ** Math.floor(Math.log10(x)), f = x / p;
  return (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * p;
};

export function useChartRange(initial: Range = '3M') {
  return useState<Range>(initial);
}

export function RangeButtons({ value, onChange }: { value: Range; onChange: (r: Range) => void }) {
  return (
    <div className="seg" role="group" aria-label={t('Chart range')}>
      {(Object.keys(RANGES) as Range[]).map((r) => (
        <button key={r} aria-pressed={r === value} onClick={() => onChange(r)}>{tx(r)}</button>
      ))}
    </div>
  );
}

/** Change over the selected range, as a coloured delta. */
export function RangeChange({ series, range }: { series: Series; range: Range }) {
  const v = series.values.slice(-RANGES[range]);
  if (v.length < 2) return null;
  const ch = (v[v.length - 1]! / v[0]! - 1) * 100;
  return <span className={`delta ${dcls(ch)}`}>{t('{change} over {range}', { change: pct(ch), range: tx(range) })}</span>;
}

export function Chart({ series, range, label, tall = true }: { series: Series; range: Range; label: string; tall?: boolean }) {
  const host = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [hover, setHover] = useState<number | null>(null);
  const [animate, setAnimate] = useState(true);

  useEffect(() => {
    const el = host.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight || 300 }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  useEffect(() => {
    setAnimate(true);
    const t = setTimeout(() => setAnimate(false), 1200);
    return () => clearTimeout(t);
  }, [range, series]);

  const n = RANGES[range];
  const data = useMemo(() => series.values.slice(-n), [series, n]);
  const dates = useMemo(() => series.dates.slice(-n), [series, n]);
  const { w: W, h: H } = size;
  const draw = animate && !prefersReducedMotion();
  const pad = { l: 2, r: 64, t: 14, b: 30 };

  let body: React.ReactNode = null;
  if (W && data.length < 2) {
    body = <div className="empty" style={{ height: '100%', justifyContent: 'center' }}><p className="sub">{t('Not enough price history to draw a chart.')}</p></div>;
  } else if (W) {
    const mn = Math.min(...data), mx = Math.max(...data), sp = mx - mn || mx * 0.01 || 1;
    const lo = mn - sp * 0.12, hi = mx + sp * 0.12, step = nice((hi - lo) / 3);
    const ticks: number[] = [];
    for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(v);
    const count = data.length;
    const X = (i: number) => pad.l + (i * (W - pad.l - pad.r)) / (count - 1);
    const Y = (v: number) => pad.t + ((hi - v) / (hi - lo)) * (H - pad.t - pad.b);
    const line = 'M' + data.map((v, i) => `${X(i).toFixed(1)} ${Y(v).toFixed(1)}`).join(' L');
    const area = `${line} L${X(count - 1).toFixed(1)} ${H - pad.b} L${X(0).toFixed(1)} ${H - pad.b} Z`;
    const dec = step < 1 ? 2 : 0;
    const xi = [0, Math.round((count - 1) / 3), Math.round((2 * (count - 1)) / 3), count - 1];
    const last = data[count - 1]!, ex = X(count - 1), ey = Y(last), lt = f2(last), tw = lt.length * 7.4 + 14;
    const gid = `g-${label.replace(/\W/g, '')}`;
    const onMove = (e: React.PointerEvent) => {
      const r = host.current!.getBoundingClientRect();
      const i = Math.round(((e.clientX - r.left - pad.l) / (W - pad.l - pad.r)) * (count - 1));
      setHover(Math.max(0, Math.min(count - 1, i)));
    };
    body = (
      <>
        <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} role="img" aria-label={label}
          onPointerMove={onMove} onPointerDown={onMove} onPointerLeave={() => setHover(null)}>
          <defs>
            <linearGradient id={gid} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" style={{ stopColor: 'var(--accent)', stopOpacity: 0.22 }} />
              <stop offset="1" style={{ stopColor: 'var(--accent)', stopOpacity: 0 }} />
            </linearGradient>
          </defs>
          {ticks.map((v) => (
            <g key={v}>
              <line className="grid" x1={pad.l} x2={W - pad.r} y1={Y(v)} y2={Y(v)} />
              <text x={W - pad.r + 12} y={Y(v)} dominantBaseline="central">
                {v.toLocaleString('en-US', { minimumFractionDigits: dec, maximumFractionDigits: dec })}
              </text>
            </g>
          ))}
          {xi.map((i, k) => (
            <text key={k} x={X(i)} y={H - 6} textAnchor={k === 0 ? 'start' : k === 3 ? 'end' : 'middle'}>{fd(dates[i])}</text>
          ))}
          <path className={`area${draw ? ' draw' : ''}`} d={area} style={{ fill: `url(#${gid})` }} />
          <path className={`ln${draw ? ' draw' : ''}`} pathLength={1} d={line} />
          <g className={`endpt${draw ? ' draw' : ''}`}>
            <rect className="halo" x={ex - 9} y={ey - 9} width="18" height="18" rx="5" />
            <rect className="end" x={ex - 4.5} y={ey - 4.5} width="9" height="9" rx="2" />
            <g className="ptag"><rect x={W - pad.r + 6} y={ey - 11} width={tw} height="22" rx="6" /><text x={W - pad.r + 13} y={ey} dominantBaseline="central">{lt}</text></g>
          </g>
          {hover !== null && (
            // Moved with a transform so the crosshair glides between points.
            <g className="hover" style={{ transform: `translateX(${X(hover).toFixed(1)}px)` }}>
              <line className="xh" x1={0} x2={0} y1={pad.t} y2={H - pad.b} />
              <circle className="xd" r="5.5" cx={0} style={{ cy: `${Y(data[hover]!).toFixed(1)}px` } as React.CSSProperties} />
            </g>
          )}
        </svg>
        {hover !== null && (
          <div className="tip" style={{ left: Math.max(0, Math.min(W - 170, X(hover) - 85)) }}>
            {fdy(dates[hover])} · <b>{f2(data[hover])}</b>
          </div>
        )}
      </>
    );
  }
  return <div ref={host} dir="ltr" className={`chart${tall ? ' tall' : ''}${hover !== null ? ' on' : ''}`}>{body}</div>;
}
