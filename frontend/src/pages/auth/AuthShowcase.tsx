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
  nodes: readonly [number, number][];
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
    nodes: [[84, 72], [168, 50], [250, 38]],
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
    nodes: [[96, 64], [186, 44], [278, 28]],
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
    nodes: [[98, 78], [192, 52], [284, 22]],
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
    nodes: [[108, 68], [204, 48], [302, 28]],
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
const HOLD_MS = 6500;
/** When each gate turns green after a stock appears. */
const GATE_AT_MS = [650, 1150, 1650] as const;

const RING_RADIUS = 13;
const RING_CIRCUMFERENCE = 2 * Math.PI * RING_RADIUS;
const PARTICLE_COUNT = 24;
const HEADER_TICKS = 10;

const areaOf = (path: string) => `${path} L 352 108 L 4 108 Z`;
const easeOutExpo = (x: number) => (x >= 1 ? 1 : 1 - 2 ** (-10 * x));

/** Counts from the previous value to the new one. */
function useTween(value: number, ms = 1100) {
  const [shown, setShown] = useState(value);
  const from = useRef(value);
  useEffect(() => {
    const start = from.current;
    if (start === value || typeof requestAnimationFrame === 'undefined') {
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

function ScoreRing({ score, ready }: { score: number; ready: boolean }) {
  const clamped = Math.max(0, Math.min(100, score));
  const offset = RING_CIRCUMFERENCE * (1 - clamped / 100);
  return (
    <span className={`auth-score-ring${ready ? ' ready' : ''}`}>
      <svg viewBox="0 0 32 32" aria-hidden="true">
        <circle className="track" cx="16" cy="16" r={RING_RADIUS} />
        <circle
          className="arc"
          cx="16"
          cy="16"
          r={RING_RADIUS}
          strokeDasharray={RING_CIRCUMFERENCE}
          strokeDashoffset={offset}
        />
      </svg>
      <span className="num">{Math.round(clamped)}</span>
    </span>
  );
}

/** The sign-in hero: an ambient wave contour + signal particle field behind a
 *  sample EGX30 pipeline card that responds to the pointer on desktop and stays
 *  crisp and animated on mobile portrait too. */
export function AuthShowcase() {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const cardRef = useRef<HTMLDivElement | null>(null);
  const [stockIdx, setStockIdx] = useState(0);
  const [gateStep, setGateStep] = useState(-1);
  const stock = SHOWCASE_STOCKS[stockIdx] ?? SHOWCASE_STOCKS[0]!;
  const price = useTween(stock.price);
  const score = useTween(stock.score);
  const allPassed = gateStep >= GATES.length - 1;
  const gateProgress = Math.max(0, ((gateStep + 1) / GATES.length) * 100);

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

  // Background wave contour, floating signal motes, and card spotlight share
  // one animation loop, pausing automatically when the tab is hidden.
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
    const canHover = typeof window.matchMedia === 'function' && window.matchMedia('(hover: hover)').matches;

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
      draw((performance.now() - t0) / 1000);
    };

    const LINES = 13;
    const waveY = (u: number, time: number, lineIdx: number, base: number, amp: number) =>
      base
      + Math.sin(u * 5.0 + time * 0.48 + lineIdx * 0.55) * amp
      + Math.sin(u * 10.6 - time * 0.30 + lineIdx * 1.25) * amp * 0.32;

    const draw = (time: number) => {
      c.clearRect(0, 0, width, height);
      const theme = document.documentElement.dataset.theme;
      const dark = theme === 'dark'
        || (theme !== 'light' && typeof window.matchMedia === 'function' && window.matchMedia('(prefers-color-scheme: dark)').matches);

      // Blend subtle autonomous motion when pointer isn't hovering so mobile feels alive.
      const orbitX = Math.sin(time * 0.45) * 0.42;
      const orbitY = Math.cos(time * 0.34) * 0.28;
      const blendX = eased.x * eased.active + orbitX * (1 - eased.active);
      const blendY = eased.y * eased.active + orbitY * (1 - eased.active);
      const pxp = (blendX * 0.5 + 0.5) * width;
      const pyp = (blendY * 0.5 + 0.5) * height;
      const bendStrength = Math.max(0.55, eased.active);

      for (let i = 0; i < LINES; i += 1) {
        const k = i / (LINES - 1);
        // Span from upper header backdrop (4%) down to bottom (92%) so the area above the card moves visibly too.
        const base = height * (0.04 + k * 0.88);
        const amp = (width < 520 ? 11 : 16) + (width < 520 ? 13 : 20) * Math.sin(k * Math.PI);
        const lime = i === 1 || i === 4 || i === 9;
        const grad = c.createLinearGradient(0, 0, width, 0);
        const alpha = dark
          ? (lime ? 0.24 : 0.11 + 0.08 * Math.sin(k * Math.PI))
          : (lime ? 0.21 : 0.095 + 0.07 * Math.sin(k * Math.PI));
        const rgb = dark
          ? (lime ? '220,231,161' : '141,164,208')
          : (lime ? '43,120,73' : '74,104,166');
        grad.addColorStop(0, `rgba(${rgb},0)`);
        grad.addColorStop(0.24, `rgba(${rgb},${alpha.toFixed(3)})`);
        grad.addColorStop(0.76, `rgba(${rgb},${(alpha * 0.88).toFixed(3)})`);
        grad.addColorStop(1, `rgba(${rgb},0)`);
        c.beginPath();
        for (let x = -10; x <= width + 20; x += 12) {
          const u = x / Math.max(width, 1);
          let y = waveY(u, time, i, base, amp);
          const dx = x - pxp;
          const dy = y - pyp;
          const near = Math.exp(-(dx * dx) / (2 * 145 * 145) - (dy * dy) / (2 * 125 * 125));
          y += near * bendStrength * 18 * (dy >= 0 ? 1 : -1);
          if (x === -10) c.moveTo(x, y);
          else c.lineTo(x, y);
        }
        c.strokeStyle = grad;
        c.lineWidth = lime ? 1.45 : 1;
        c.stroke();
      }

      // Subtle rising telemetry ticks in the upper header zone behind the hero text.
      for (let m = 0; m < HEADER_TICKS; m += 1) {
        const u = ((m / HEADER_TICKS) + time * 0.015) % 1;
        const x = u * width;
        const driftY = height * (0.08 + ((m * 37) % 32) / 100) + Math.sin(time * 0.75 + m * 1.4) * 10;
        const barH = 12 + 14 * (0.5 + 0.5 * Math.sin(time * 1.1 + m * 2.1));
        const fade = Math.sin(u * Math.PI) * (0.55 + 0.45 * Math.sin(time * 0.9 + m));
        const lime = m % 3 === 0;
        const rgb = dark
          ? (lime ? '220,231,161' : '141,164,208')
          : (lime ? '43,120,73' : '74,104,166');
        const tickAlpha = (dark ? 0.22 : 0.16) * fade;
        const tickGrad = c.createLinearGradient(x, driftY - barH, x, driftY);
        tickGrad.addColorStop(0, `rgba(${rgb},0)`);
        tickGrad.addColorStop(0.5, `rgba(${rgb},${tickAlpha.toFixed(3)})`);
        tickGrad.addColorStop(1, `rgba(${rgb},0)`);
        c.beginPath();
        c.moveTo(x, driftY - barH);
        c.lineTo(x, driftY);
        c.strokeStyle = tickGrad;
        c.lineWidth = 1.5;
        c.stroke();
      }

      // Luminous data nodes with comet tails drifting smoothly along the waves (including top band).
      for (let j = 0; j < PARTICLE_COUNT; j += 1) {
        const lime = j % 3 === 0;
        const lineIdx = lime ? ([1, 4, 9][j % 3] ?? 4) : (j % LINES);
        const k = lineIdx / (LINES - 1);
        const base = height * (0.04 + k * 0.88);
        const amp = (width < 520 ? 11 : 16) + (width < 520 ? 13 : 20) * Math.sin(k * Math.PI);
        const u = ((j / PARTICLE_COUNT) + time * (0.022 + (j % 4) * 0.006)) % 1;
        const x = u * width;
        const y = waveY(u, time, lineIdx, base, amp);
        const tailU = Math.max(0, u - 0.035);
        const tailX = tailU * width;
        const tailY = waveY(tailU, time, lineIdx, base, amp);
        const edgeFade = Math.sin(u * Math.PI);
        const pulse = 0.6 + 0.4 * Math.sin(time * 1.9 + j * 1.7);
        const rgb = dark
          ? (lime ? '220,231,161' : '163,184,224')
          : (lime ? '43,120,73' : '74,104,166');
        const glowAlpha = (dark ? 0.36 : 0.26) * edgeFade * pulse;
        const coreAlpha = (dark ? 0.78 : 0.62) * edgeFade * pulse;
        const r = lime ? 2.2 : 1.7;

        const tailGrad = c.createLinearGradient(tailX, tailY, x, y);
        tailGrad.addColorStop(0, `rgba(${rgb},0)`);
        tailGrad.addColorStop(1, `rgba(${rgb},${(coreAlpha * 0.55).toFixed(3)})`);
        c.beginPath();
        c.moveTo(tailX, tailY);
        c.lineTo(x, y);
        c.strokeStyle = tailGrad;
        c.lineWidth = r;
        c.stroke();

        // Subtle radar pulse ring on a few upper/mid nodes
        if (j % 5 === 0) {
          const ringPhase = (time * 0.42 + j * 0.25) % 1;
          const ringR = r * (1.8 + ringPhase * 6.5);
          const ringAlpha = (1 - ringPhase) * 0.32 * edgeFade;
          c.beginPath();
          c.arc(x, y, ringR, 0, Math.PI * 2);
          c.strokeStyle = `rgba(${rgb},${ringAlpha.toFixed(3)})`;
          c.lineWidth = 1;
          c.stroke();
        }

        c.beginPath();
        c.arc(x, y, r * 2.9, 0, Math.PI * 2);
        c.fillStyle = `rgba(${rgb},${glowAlpha.toFixed(3)})`;
        c.fill();
        c.beginPath();
        c.arc(x, y, r, 0, Math.PI * 2);
        c.fillStyle = `rgba(${rgb},${coreAlpha.toFixed(3)})`;
        c.fill();
      }
    };

    const frame = (now: number) => {
      if (document.hidden) {
        raf = 0;
        return;
      }
      const ease = 0.065;
      eased.x += (target.x - eased.x) * ease;
      eased.y += (target.y - eased.y) * ease;
      eased.active += (target.active - eased.active) * 0.05;
      const elapsed = (now - t0) / 1000;
      draw(elapsed);
      const card = cardRef.current;
      if (card) {
        if (canHover && width >= 760) {
          card.style.transform = `perspective(1100px) rotateX(${(-eased.y * 3.2).toFixed(3)}deg) rotateY(${(eased.x * 4.2).toFixed(3)}deg)`;
        } else {
          card.style.transform = '';
        }
        const rect = card.getBoundingClientRect();
        const hostRect = host.getBoundingClientRect();
        const orbitX = Math.sin(elapsed * 0.35) * 0.35;
        const orbitY = Math.cos(elapsed * 0.27) * 0.25;
        const spotX = eased.x * eased.active + orbitX * (1 - eased.active);
        const spotY = eased.y * eased.active + orbitY * (1 - eased.active);
        const mx = (spotX * 0.5 + 0.5) * hostRect.width - (rect.left - hostRect.left);
        const my = (spotY * 0.5 + 0.5) * hostRect.height - (rect.top - hostRect.top);
        card.style.setProperty('--mx', `${mx.toFixed(1)}px`);
        card.style.setProperty('--my', `${my.toFixed(1)}px`);
        card.style.setProperty('--glare', Math.max(0.28, eased.active).toFixed(3));
      }
      raf = requestAnimationFrame(frame);
    };

    const startLoop = () => {
      if (!document.hidden && !raf) {
        raf = requestAnimationFrame(frame);
      }
    };

    const move = (e: PointerEvent) => {
      if (e.pointerType !== 'mouse') return;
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
    const onVis = () => {
      if (!document.hidden) startLoop();
    };

    resize();
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(resize) : null;
    ro?.observe(host);
    window.addEventListener('resize', resize);
    document.addEventListener('visibilitychange', onVis);
    host.addEventListener('pointermove', move);
    host.addEventListener('pointerleave', leave);
    startLoop();
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('resize', resize);
      document.removeEventListener('visibilitychange', onVis);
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
        <div className={`auth-card${allPassed ? ' ready' : ''}`} ref={cardRef}>
          <div className="auth-cycle-bar">
            <span key={stockIdx} style={{ animationDuration: `${HOLD_MS}ms` }} />
          </div>

          <div className="auth-card-head">
            <div className="auth-live-wrap">
              <span className="auth-live"><i />{t('Sample')} · <span key={stock.symbol} className="auth-swap">{stock.symbol}</span></span>
              <span className="auth-dots">
                {SHOWCASE_STOCKS.map((s, idx) => (
                  <i key={s.symbol} className={idx === stockIdx ? 'on' : ''} />
                ))}
              </span>
            </div>
            <div className="auth-card-meta">
              <span className="auth-price num">{price.toFixed(2)} {t('EGP')} <em key={stock.change} className="auth-swap">{stock.change}</em></span>
              <span className="auth-tag">{t('Score {v}', { v: Math.round(score) })} · <span key={stock.setup} className="auth-swap">{tx(stock.setup)}</span></span>
              <ScoreRing score={score} ready={allPassed} />
            </div>
          </div>

          <div className="auth-chart" dir="ltr">
            <div className="auth-scan" />
            <svg viewBox="0 0 360 110" preserveAspectRatio="none">
              <defs>
                <linearGradient id="authArea" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#4a68a6" style={{ stopColor: 'var(--auth-area-start)' }} stopOpacity="0.32" />
                  <stop offset="75%" stopColor="#2b7849" style={{ stopColor: 'var(--auth-area-end)' }} stopOpacity="0.09" />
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
              <line className="targetln" x1="0" y1={stock.tipY} x2="360" y2={stock.tipY} style={{ transform: `translateY(0px)` }} />
              <path className="area" d={areaOf(stock.path)} style={morph(areaOf(stock.path))} fill="url(#authArea)" />
              <path className="ln" pathLength={1} d={stock.path} style={morph(stock.path)} stroke="url(#authLine)" />
              {stock.nodes.map(([nx, ny], i) => (
                <circle
                  key={i}
                  className="node"
                  cx={nx}
                  cy={ny}
                  r="2.4"
                  style={{ cx: nx, cy: ny } as CSSProperties}
                />
              ))}
              <circle className="halo" cx="352" cy={stock.tipY} r="10" style={{ cy: stock.tipY } as CSSProperties} />
              <circle className="dot" cx="352" cy={stock.tipY} r="4" style={{ cy: stock.tipY } as CSSProperties} />
            </svg>
            <div className="auth-bars">
              {stock.bars.map((h, i) => (
                <i key={i} style={{ height: `${Math.round(h * 0.28)}px`, transitionDelay: `${i * 45}ms`, animationDelay: `${450 + i * 40}ms` }} />
              ))}
            </div>
          </div>

          <div className="auth-gate-rail">
            <span style={{ width: `${gateProgress}%` }} />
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
