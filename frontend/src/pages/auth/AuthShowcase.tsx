import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { t, tx } from '../../lib/i18n';

interface ShowcaseStock {
  ticker: string;
  symbol: string;
  price: number;
  change: string;
  score: number;
  setup: string;
  path: string;
  tipY: number;
  bars: readonly number[];
}

/** Decorative sample figures for the sign-in page, not market data. Every
 *  path has the same commands, so one can morph into the next. */
const SHOWCASE_STOCKS: readonly ShowcaseStock[] = [
  {
    ticker: 'COMI.CA',
    symbol: 'COMI',
    price: 124.25,
    change: '+2.4%',
    score: 84,
    setup: 'Buy setup',
    path: 'M4 88 C 36 84, 52 68, 84 72 C 118 76, 134 46, 168 50 C 202 54, 218 34, 250 38 C 282 42, 304 18, 352 14',
    tipY: 14,
    bars: [38, 52, 44, 68, 61, 79, 72, 88, 95, 84],
  },
  {
    ticker: 'SWDY.CA',
    symbol: 'SWDY',
    price: 88.6,
    change: '+1.8%',
    score: 79,
    setup: 'Momentum',
    path: 'M4 92 C 42 86, 68 80, 96 64 C 128 48, 152 58, 186 44 C 218 30, 244 42, 278 28 C 306 18, 328 24, 352 20',
    tipY: 20,
    bars: [30, 42, 56, 48, 66, 74, 62, 80, 76, 86],
  },
  {
    ticker: 'TMGH.CA',
    symbol: 'TMGH',
    price: 61.4,
    change: '+3.1%',
    score: 91,
    setup: 'Breakout',
    path: 'M4 94 C 38 92, 62 76, 98 78 C 132 80, 156 54, 192 52 C 224 50, 248 26, 284 22 C 314 18, 332 12, 352 10',
    tipY: 10,
    bars: [34, 46, 52, 60, 72, 68, 84, 90, 96, 98],
  },
  {
    ticker: 'HRHO.CA',
    symbol: 'HRHO',
    price: 24.85,
    change: '+1.5%',
    score: 76,
    setup: 'Accumulate',
    path: 'M4 84 C 40 78, 72 86, 108 68 C 142 52, 168 64, 204 48 C 236 34, 268 40, 302 28 C 324 22, 338 26, 352 22',
    tipY: 22,
    bars: [44, 38, 52, 62, 54, 70, 66, 74, 72, 80],
  },
];

const TICKER_STRIP = [
  ...SHOWCASE_STOCKS,
  { symbol: 'ETEL', price: 36.1, change: '+0.9%' },
  ...SHOWCASE_STOCKS,
  { symbol: 'ETEL', price: 36.1, change: '+0.9%' },
];

const GATES = ['Data quality', 'Liquidity gate', 'Risk band'] as const;

/** How long each sample stock stays on screen. */
const HOLD_MS = 7000;
/** When each gate turns green after a stock appears. */
const GATE_AT_MS = [1100, 1650, 2200] as const;

const areaOf = (path: string) => `${path} L 352 108 L 4 108 Z`;
const easeOutExpo = (x: number) => (x >= 1 ? 1 : 1 - 2 ** (-10 * x));

function prefersReducedMotion() {
  return typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

/** Counts from the previous value to the new one. */
function useTween(value: number, ms = 1200) {
  const [shown, setShown] = useState(value);
  const from = useRef(value);
  useEffect(() => {
    const start = from.current;
    if (start === value || prefersReducedMotion()) {
      from.current = value;
      setShown(value);
      return;
    }
    let raf = 0;
    const t0 = performance.now();
    const step = (now: number) => {
      const k = easeOutExpo(Math.min(1, (now - t0) / ms));
      const v = start + (value - start) * k;
      from.current = v;
      setShown(v);
      if (k < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [value, ms]);
  return shown;
}

/** The sign-in hero: a slow contour field behind a sample signal card that
 *  tilts toward the pointer and morphs from one stock to the next. */
export function AuthShowcase() {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const cardRef = useRef<HTMLDivElement | null>(null);
  const [stockIdx, setStockIdx] = useState(0);
  const [gateStep, setGateStep] = useState(-1);
  const stock = SHOWCASE_STOCKS[stockIdx] ?? SHOWCASE_STOCKS[0]!;
  const price = useTween(stock.price);
  const score = useTween(stock.score);

  useEffect(() => {
    const timer = window.setInterval(() => setStockIdx((prev) => (prev + 1) % SHOWCASE_STOCKS.length), HOLD_MS);
    return () => window.clearInterval(timer);
  }, []);

  // The gates pass one after another each time a stock appears, then hold.
  useEffect(() => {
    setGateStep(-1);
    const timers = GATE_AT_MS.map((at, idx) => window.setTimeout(() => setGateStep(idx), at));
    return () => timers.forEach((id) => window.clearTimeout(id));
  }, [stockIdx]);

  // Background field and card tilt share one frame loop. The pointer is eased
  // so nothing snaps; under reduced motion one still frame is drawn.
  useEffect(() => {
    const canvas = canvasRef.current;
    const host = canvas?.parentElement;
    if (!canvas || !host) return;
    let ctx: CanvasRenderingContext2D | null;
    try {
      ctx = canvas.getContext('2d');
    } catch {
      ctx = null; // jsdom has no canvas
    }
    if (!ctx) return;
    const c = ctx;
    const still = prefersReducedMotion();

    let width = 0;
    let height = 0;
    let raf = 0;
    const target = { x: 0, y: 0, active: 0 };
    const eased = { x: 0, y: 0, active: 0 };
    const t0 = performance.now();

    const resize = () => {
      const rect = host.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = Math.max(1, rect.width);
      height = Math.max(1, rect.height);
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      c.setTransform(dpr, 0, 0, dpr, 0, 0);
      if (still) draw(0);
    };

    const LINES = 11;
    const draw = (time: number) => {
      c.clearRect(0, 0, width, height);
      const theme = document.documentElement.dataset.theme;
      const dark = theme === 'dark'
        || (theme !== 'light' && typeof window.matchMedia === 'function' && window.matchMedia('(prefers-color-scheme: dark)').matches);
      // Pointer position in canvas pixels, for the gentle bend under it.
      const pxp = (eased.x * 0.5 + 0.5) * width;
      const pyp = (eased.y * 0.5 + 0.5) * height;
      for (let i = 0; i < LINES; i += 1) {
        const k = i / (LINES - 1);
        const base = height * (0.22 + k * 0.62);
        const amp = 18 + 22 * Math.sin(k * Math.PI);
        const lime = i === 3 || i === 7;
        const grad = c.createLinearGradient(0, 0, width, 0);
        const alpha = dark
          ? (lime ? 0.22 : 0.09 + 0.07 * Math.sin(k * Math.PI))
          : (lime ? 0.14 : 0.07 + 0.06 * Math.sin(k * Math.PI));
        const rgb = dark
          ? (lime ? '220,231,161' : '141,164,208')
          : (lime ? '43,120,73' : '74,104,166');
        grad.addColorStop(0, `rgba(${rgb},0)`);
        grad.addColorStop(0.35, `rgba(${rgb},${alpha.toFixed(3)})`);
        grad.addColorStop(0.7, `rgba(${rgb},${(alpha * 0.8).toFixed(3)})`);
        grad.addColorStop(1, `rgba(${rgb},0)`);
        c.beginPath();
        for (let x = -10; x <= width + 20; x += 12) {
          const u = x / Math.max(width, 1);
          let y = base
            + Math.sin(u * 5.2 + time * 0.11 + i * 0.55) * amp
            + Math.sin(u * 11.3 - time * 0.07 + i * 1.3) * amp * 0.28;
          const dx = x - pxp;
          const dy = y - pyp;
          const near = Math.exp(-(dx * dx) / (2 * 140 * 140) - (dy * dy) / (2 * 120 * 120));
          y += near * eased.active * 16 * (dy >= 0 ? 1 : -1);
          if (x === -10) c.moveTo(x, y);
          else c.lineTo(x, y);
        }
        c.strokeStyle = grad;
        c.lineWidth = lime ? 1.3 : 1;
        c.stroke();
      }
    };

    const frame = (now: number) => {
      const ease = 0.06;
      eased.x += (target.x - eased.x) * ease;
      eased.y += (target.y - eased.y) * ease;
      eased.active += (target.active - eased.active) * 0.04;
      draw((now - t0) / 1000);
      const card = cardRef.current;
      if (card) {
        card.style.transform = `perspective(1100px) rotateX(${(-eased.y * 3.2).toFixed(3)}deg) rotateY(${(eased.x * 4.2).toFixed(3)}deg)`;
        const rect = card.getBoundingClientRect();
        const hostRect = host.getBoundingClientRect();
        const mx = (eased.x * 0.5 + 0.5) * hostRect.width - (rect.left - hostRect.left);
        const my = (eased.y * 0.5 + 0.5) * hostRect.height - (rect.top - hostRect.top);
        card.style.setProperty('--mx', `${mx.toFixed(1)}px`);
        card.style.setProperty('--my', `${my.toFixed(1)}px`);
        card.style.setProperty('--glare', eased.active.toFixed(3));
      }
      raf = requestAnimationFrame(frame);
    };

    const move = (e: PointerEvent) => {
      const rect = host.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      target.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      target.y = ((e.clientY - rect.top) / rect.height) * 2 - 1;
      target.active = 1;
    };
    const leave = () => {
      target.x = 0;
      target.y = 0;
      target.active = 0;
    };

    resize();
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(resize) : null;
    ro?.observe(host);
    window.addEventListener('resize', resize);
    if (!still) {
      host.addEventListener('pointermove', move);
      host.addEventListener('pointerleave', leave);
      raf = requestAnimationFrame(frame);
    }
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('resize', resize);
      host.removeEventListener('pointermove', move);
      host.removeEventListener('pointerleave', leave);
      ro?.disconnect();
    };
  }, []);

  // `d` and `cy` as CSS properties let Chromium morph between stocks;
  // other browsers fall back to the attributes and simply swap.
  const morph = (d: string) => ({ d: `path('${d}')` }) as CSSProperties;

  return (
    <>
      <canvas ref={canvasRef} className="auth-canvas" aria-hidden="true" />
      <div className="auth-stage" aria-hidden="true">
        <div className="auth-card" ref={cardRef}>
          <div className="auth-card-head">
            <span className="auth-live"><i />{t('Sample')} · <span key={stock.symbol} className="auth-swap">{stock.symbol}</span></span>
            <div className="auth-card-meta">
              <span className="auth-price num">{price.toFixed(2)} {t('EGP')} <em key={stock.change} className="auth-swap">{stock.change}</em></span>
              <span className="auth-tag">{t('Score {v}', { v: Math.round(score) })} · <span key={stock.setup} className="auth-swap">{tx(stock.setup)}</span></span>
            </div>
          </div>

          <div className="auth-chart" dir="ltr">
            <svg viewBox="0 0 360 110" preserveAspectRatio="none">
              <defs>
                <linearGradient id="authArea" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#4a68a6" style={{ stopColor: 'var(--auth-area-start)' }} stopOpacity="0.28" />
                  <stop offset="75%" stopColor="#2b7849" style={{ stopColor: 'var(--auth-area-end)' }} stopOpacity="0.07" />
                  <stop offset="100%" stopColor="#2b7849" style={{ stopColor: 'var(--auth-area-end)' }} stopOpacity="0" />
                </linearGradient>
                <linearGradient id="authLine" x1="0" y1="0" x2="1" y2="0">
                  <stop offset="0%" stopColor="#4a68a6" style={{ stopColor: 'var(--auth-line-start)' }} />
                  <stop offset="100%" stopColor="#2b7849" style={{ stopColor: 'var(--auth-line-end)' }} />
                </linearGradient>
              </defs>
              <line className="gridln" x1="0" y1="28" x2="360" y2="28" />
              <line className="gridln" x1="0" y1="58" x2="360" y2="58" />
              <line className="gridln" x1="0" y1="88" x2="360" y2="88" />
              <path className="area" d={areaOf(stock.path)} style={morph(areaOf(stock.path))} fill="url(#authArea)" />
              <path className="ln" pathLength={1} d={stock.path} style={morph(stock.path)} stroke="url(#authLine)" />
              <circle className="halo" cx="352" cy={stock.tipY} r="10" style={{ cy: stock.tipY } as CSSProperties} />
              <circle className="dot" cx="352" cy={stock.tipY} r="4" style={{ cy: stock.tipY } as CSSProperties} />
            </svg>
            <div className="auth-bars">
              {stock.bars.map((h, i) => (
                <i key={i} style={{ height: `${Math.round(h * 0.28)}px`, transitionDelay: `${i * 45}ms`, animationDelay: `${900 + i * 45}ms` }} />
              ))}
            </div>
          </div>

          <div className="auth-pills">
            {GATES.map((label, idx) => (
              <span key={label} className={`apill${idx <= gateStep ? ' done' : ''}`}>
                <i>{idx <= gateStep ? <b key={`${stockIdx}-${idx}`}>✓</b> : null}</i>{t(label)}
              </span>
            ))}
          </div>
        </div>

        <div className="auth-ticker-track" dir="ltr">
          <div className="auth-ticker-row">
            {TICKER_STRIP.map((item, idx) => (
              <span key={`${item.symbol}-${idx}`} className={item.symbol === stock.symbol ? 'on' : ''}>
                <b>{item.symbol}</b> {item.price.toFixed(2)} <em>{item.change}</em>
              </span>
            ))}
          </div>
        </div>
      </div>
    </>
  );
}
