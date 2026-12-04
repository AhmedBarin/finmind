import { useEffect, useRef, useState } from 'react';
import { t, tx } from '../../lib/i18n';

interface ShowcaseStock {
  ticker: string;
  symbol: string;
  name: string;
  price: string;
  change: string;
  score: number;
  setup: string;
  path: string;
  area: string;
  tipY: number;
  bars: readonly number[];
}

/** Decorative sample figures for the sign-in page, not market data. */
const SHOWCASE_STOCKS: readonly ShowcaseStock[] = [
  {
    ticker: 'COMI.CA',
    symbol: 'COMI',
    name: 'Commercial Int. Bank',
    price: '124.25',
    change: '+2.4%',
    score: 84,
    setup: 'Buy setup',
    path: 'M4 88 C 36 84, 52 68, 84 72 C 118 76, 134 46, 168 50 C 202 54, 218 34, 250 38 C 282 42, 304 18, 352 14',
    area: 'M4 88 C 36 84, 52 68, 84 72 C 118 76, 134 46, 168 50 C 202 54, 218 34, 250 38 C 282 42, 304 18, 352 14 L 352 108 L 4 108 Z',
    tipY: 14,
    bars: [38, 52, 44, 68, 61, 79, 72, 88, 95, 84],
  },
  {
    ticker: 'SWDY.CA',
    symbol: 'SWDY',
    name: 'Elsewedy Electric',
    price: '88.60',
    change: '+1.8%',
    score: 79,
    setup: 'Momentum',
    path: 'M4 92 C 42 86, 68 80, 96 64 C 128 48, 152 58, 186 44 C 218 30, 244 42, 278 28 C 306 18, 328 24, 352 20',
    area: 'M4 92 C 42 86, 68 80, 96 64 C 128 48, 152 58, 186 44 C 218 30, 244 42, 278 28 C 306 18, 328 24, 352 20 L 352 108 L 4 108 Z',
    tipY: 20,
    bars: [30, 42, 56, 48, 66, 74, 62, 80, 76, 86],
  },
  {
    ticker: 'TMGH.CA',
    symbol: 'TMGH',
    name: 'Talaat Moustafa Group',
    price: '61.40',
    change: '+3.1%',
    score: 91,
    setup: 'Breakout',
    path: 'M4 94 C 38 92, 62 76, 98 78 C 132 80, 156 54, 192 52 C 224 50, 248 26, 284 22 C 314 18, 332 12, 352 10',
    area: 'M4 94 C 38 92, 62 76, 98 78 C 132 80, 156 54, 192 52 C 224 50, 248 26, 284 22 C 314 18, 332 12, 352 10 L 352 108 L 4 108 Z',
    tipY: 10,
    bars: [34, 46, 52, 60, 72, 68, 84, 90, 96, 98],
  },
  {
    ticker: 'HRHO.CA',
    symbol: 'HRHO',
    name: 'EFG Holding',
    price: '24.85',
    change: '+1.5%',
    score: 76,
    setup: 'Accumulate',
    path: 'M4 84 C 40 78, 72 86, 108 68 C 142 52, 168 64, 204 48 C 236 34, 268 40, 302 28 C 324 22, 338 26, 352 22',
    area: 'M4 84 C 40 78, 72 86, 108 68 C 142 52, 168 64, 204 48 C 236 34, 268 40, 302 28 C 324 22, 338 26, 352 22 L 352 108 L 4 108 Z',
    tipY: 22,
    bars: [44, 38, 52, 62, 54, 70, 66, 74, 72, 80],
  },
];

const TICKER_STRIP = [
  ...SHOWCASE_STOCKS,
  { symbol: 'ETEL', price: '36.10', change: '+0.9%' },
  ...SHOWCASE_STOCKS,
  { symbol: 'ETEL', price: '36.10', change: '+0.9%' },
];

const GATES = ['Data quality', 'Liquidity gate', 'Risk band'] as const;

interface Particle {
  x: number;
  y: number;
  vx: number;
  vy: number;
  r: number;
  lime: boolean;
}

/** Animated background market network + auto-cycling EGX signal card for the login hero. */
export function AuthShowcase({ pointer }: { pointer: { x: number; y: number } }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const pointerRef = useRef(pointer);
  const [stockIdx, setStockIdx] = useState(0);
  const [gateStep, setGateStep] = useState(0);

  useEffect(() => {
    pointerRef.current = pointer;
  }, [pointer]);

  useEffect(() => {
    const stockTimer = window.setInterval(() => {
      setStockIdx((prev) => (prev + 1) % SHOWCASE_STOCKS.length);
      setGateStep(0);
    }, 3400);
    const gateTimer = window.setInterval(() => {
      setGateStep((prev) => (prev + 1) % GATES.length);
    }, 950);
    return () => {
      window.clearInterval(stockTimer);
      window.clearInterval(gateTimer);
    };
  }, []);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    let ctx: CanvasRenderingContext2D | null = null;
    try {
      ctx = canvas.getContext('2d');
    } catch {
      ctx = null;
    }
    if (!ctx) return;

    let width = 0;
    let height = 0;
    let raf = 0;
    let t = 0;

    const particles: Particle[] = Array.from({ length: 26 }, (_, i) => ({
      x: ((i * 73) % 100) / 100,
      y: ((i * 41) % 100) / 100,
      vx: (((i % 5) - 2) * 0.00055) || 0.00042,
      vy: (((i % 3) - 1) * 0.00048) || -0.00036,
      r: 1.5 + (i % 3) * 0.9,
      lime: i % 3 === 0,
    }));

    const resize = () => {
      const parent = canvas.parentElement;
      if (!parent) return;
      const rect = parent.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = Math.max(1, rect.width);
      height = Math.max(1, rect.height);
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    resize();
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(resize) : null;
    if (ro && canvas.parentElement) ro.observe(canvas.parentElement);
    window.addEventListener('resize', resize);

    const drawWave = (baseY: number, amp: number, freq: number, speed: number, color: string, lw: number) => {
      ctx.beginPath();
      const step = 18;
      for (let x = 0; x <= width + step; x += step) {
        const y =
          baseY
          + Math.sin(x * freq + t * speed) * amp
          + Math.cos(x * freq * 0.55 - t * speed * 0.7) * (amp * 0.45);
        if (x === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.strokeStyle = color;
      ctx.lineWidth = lw;
      ctx.stroke();
    };

    const tick = () => {
      t += 0.022;
      ctx.clearRect(0, 0, width, height);

      const px = pointerRef.current.x * 16;
      const py = pointerRef.current.y * 12;

      drawWave(height * 0.42 + py * 0.3, 24, 0.008, 1.3, 'rgba(141,164,208,0.16)', 1.6);
      drawWave(height * 0.48 + py * 0.5, 18, 0.011, 1.8, 'rgba(220,231,161,0.13)', 1.2);
      drawWave(height * 0.62 - py * 0.25, 28, 0.0065, 1.0, 'rgba(141,164,208,0.10)', 1.2);

      for (let i = 0; i < particles.length; i += 1) {
        const p = particles[i]!;
        p.x += p.vx;
        p.y += p.vy;
        if (p.x < 0 || p.x > 1) p.vx *= -1;
        if (p.y < 0 || p.y > 1) p.vy *= -1;

        const cx = p.x * width + px * (p.lime ? 0.8 : 0.4);
        const cy = p.y * height + py * (p.lime ? 0.8 : 0.4);

        for (let j = i + 1; j < particles.length; j += 1) {
          const q = particles[j]!;
          const qx = q.x * width + px * (q.lime ? 0.8 : 0.4);
          const qy = q.y * height + py * (q.lime ? 0.8 : 0.4);
          const dist = Math.hypot(cx - qx, cy - qy);
          if (dist < 135) {
            ctx.beginPath();
            ctx.moveTo(cx, cy);
            ctx.lineTo(qx, qy);
            ctx.strokeStyle = `rgba(141,164,208,${((1 - dist / 135) * 0.18).toFixed(3)})`;
            ctx.lineWidth = 1;
            ctx.stroke();
          }
        }

        ctx.beginPath();
        ctx.arc(cx, cy, p.r, 0, Math.PI * 2);
        ctx.fillStyle = p.lime ? 'rgba(220,231,161,0.55)' : 'rgba(141,164,208,0.48)';
        ctx.fill();
      }

      raf = window.requestAnimationFrame(tick);
    };

    raf = window.requestAnimationFrame(tick);
    return () => {
      window.cancelAnimationFrame(raf);
      window.removeEventListener('resize', resize);
      ro?.disconnect();
    };
  }, []);

  const stock = SHOWCASE_STOCKS[stockIdx] ?? SHOWCASE_STOCKS[0]!;

  return (
    <>
      <canvas ref={canvasRef} className="auth-canvas" aria-hidden="true" />
      <div className="auth-stage" aria-hidden="true">
        <div
          className="auth-card"
          style={{
            transform: `perspective(900px) rotateX(${(-pointer.y * 4).toFixed(2)}deg) rotateY(${(pointer.x * 5).toFixed(2)}deg)`,
          }}
        >
          <div className="auth-card-head">
            <span className="auth-live"><i />{t('Sample')} · {stock.symbol}</span>
            <div className="auth-card-meta">
              <span className="auth-price num">{stock.price} {t('EGP')} <em>{stock.change}</em></span>
              <span className="auth-tag">{t('Score {v}', { v: stock.score })} · {tx(stock.setup)}</span>
            </div>
          </div>

          <div className="auth-chart" key={stock.ticker} dir="ltr">
            <div className="auth-scan" />
            <svg viewBox="0 0 360 110" preserveAspectRatio="none">
              <defs>
                <linearGradient id="authArea" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#8da4d0" stopOpacity="0.46" />
                  <stop offset="75%" stopColor="#dce7a1" stopOpacity="0.12" />
                  <stop offset="100%" stopColor="#dce7a1" stopOpacity="0" />
                </linearGradient>
                <linearGradient id="authLine" x1="0" y1="0" x2="1" y2="0">
                  <stop offset="0%" stopColor="#8da4d0" />
                  <stop offset="100%" stopColor="#dce7a1" />
                </linearGradient>
              </defs>
              <line className="gridln" x1="0" y1="28" x2="360" y2="28" />
              <line className="gridln" x1="0" y1="58" x2="360" y2="58" />
              <line className="gridln" x1="0" y1="88" x2="360" y2="88" />
              <path className="area" d={stock.area} fill="url(#authArea)" />
              <path className="ln" pathLength={1} d={stock.path} stroke="url(#authLine)" />
              <circle className="halo" cx="352" cy={stock.tipY} r="10" />
              <circle className="dot" cx="352" cy={stock.tipY} r="4.5" />
            </svg>
            <div className="auth-bars">
              {stock.bars.map((h, i) => (
                <i
                  key={i}
                  style={{
                    height: `${Math.round(h * 0.28)}px`,
                    animationDelay: `${i * 0.09}s`,
                  }}
                />
              ))}
            </div>
          </div>

          <div className="auth-pills">
            {GATES.map((label, idx) => (
              <span key={label} className={`apill ${idx <= gateStep ? 'done' : ''} ${idx === gateStep ? 'scan' : ''}`}>
                <i>{idx <= gateStep ? '✓' : '•'}</i>{t(label)}
              </span>
            ))}
          </div>
        </div>

        <div className="auth-ticker-track" dir="ltr">
          <div className="auth-ticker-row">
            {TICKER_STRIP.map((item, idx) => (
              <span key={`${item.symbol}-${idx}`} className={item.symbol === stock.symbol ? 'on' : ''}>
                <b>{item.symbol}</b> {item.price} <em>{item.change}</em>
              </span>
            ))}
          </div>
        </div>
      </div>
    </>
  );
}
