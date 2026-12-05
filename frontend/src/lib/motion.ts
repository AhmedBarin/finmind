/** Motion helpers. Every helper settles on the final state at once when the
 * user asks for reduced motion or the browser API is missing (tests, old
 * browsers), so animation never hides or delays real data. */
import { useCallback, useEffect, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { useNavigate } from 'react-router-dom';

export const prefersReducedMotion = () =>
  typeof matchMedia === 'undefined' || matchMedia('(prefers-reduced-motion: reduce)').matches;

const canAnimate = () => typeof requestAnimationFrame !== 'undefined' && !prefersReducedMotion();

const easeOutCubic = (t: number) => 1 - (1 - t) ** 3;

/** Tweens a number to `target`. The first render animates from 0, later
 * changes animate from the value on screen. Non-finite targets pass through. */
export function useCountUp(target: number | null | undefined, { duration = 900 }: { duration?: number } = {}) {
  const animate = typeof target === 'number' && Number.isFinite(target) && canAnimate();
  const [value, setValue] = useState<number | null | undefined>(animate ? 0 : target);
  const shown = useRef<number>(animate ? 0 : (target ?? 0));

  useEffect(() => {
    if (typeof target !== 'number' || !Number.isFinite(target) || !canAnimate()) {
      shown.current = target ?? 0;
      setValue(target);
      return;
    }
    const from = shown.current;
    if (from === target) { setValue(target); return; }
    const start = performance.now();
    let frame = 0;
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / duration);
      const v = t >= 1 ? target : from + (target - from) * easeOutCubic(t);
      shown.current = v;
      setValue(v);
      if (t < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [target, duration]);

  return value;
}

export type VTDoc = Document & { startViewTransition?: (cb: () => void) => { finished: Promise<void> } };

/** Switches the theme with a circular reveal growing from `origin` (the
 * toggle button). `update` must change the DOM synchronously. */
export function themeReveal(origin: HTMLElement | null, update: () => void) {
  const doc = document as VTDoc;
  if (!doc.startViewTransition || prefersReducedMotion()) { update(); return; }
  const root = document.documentElement;
  const r = origin?.getBoundingClientRect();
  root.style.setProperty('--vt-x', `${r ? r.left + r.width / 2 : innerWidth / 2}px`);
  root.style.setProperty('--vt-y', `${r ? r.top + r.height / 2 : 0}px`);
  root.classList.add('theme-vt');
  void doc.startViewTransition(update).finished.finally(() => root.classList.remove('theme-vt'));
}

/** navigate() inside a view transition. `hero` (or its [data-vt-hero] child)
 * morphs into the next page's `.vt-hero` title. Falls back to a plain
 * navigation without browser support or with reduced motion. */
export function useTransitionNavigate() {
  const navigate = useNavigate();
  return useCallback((to: string, opts: { replace?: boolean; hero?: Element | null } = {}) => {
    const doc = document as VTDoc;
    if (!doc.startViewTransition || prefersReducedMotion()) { navigate(to, { replace: opts.replace }); return; }
    // Duplicate names abort a transition, so skip the morph when this page
    // already shows a title with that name.
    const src = document.querySelector('.vt-hero') ? null
      : opts.hero instanceof HTMLElement && opts.hero.matches('[data-vt-hero]') ? opts.hero
      : opts.hero?.querySelector<HTMLElement>('[data-vt-hero]') ?? null;
    if (src) src.style.viewTransitionName = 'vt-hero';
    const vt = doc.startViewTransition(() => flushSync(() => navigate(to, { replace: opts.replace })));
    void vt.finished.finally(() => { if (src) src.style.viewTransitionName = ''; });
  }, [navigate]);
}

/** Feeds the pointer position to `.glow` surfaces as --mx/--my, for the soft
 * light that follows the cursor (one passive listener for the whole app). */
export function usePointerGlow() {
  useEffect(() => {
    if (prefersReducedMotion() || !matchMedia('(hover: hover)').matches) return;
    const onMove = (e: PointerEvent) => {
      const el = (e.target as Element | null)?.closest?.<HTMLElement>('.glow');
      if (!el) return;
      const r = el.getBoundingClientRect();
      el.style.setProperty('--mx', `${e.clientX - r.left}px`);
      el.style.setProperty('--my', `${e.clientY - r.top}px`);
    };
    document.addEventListener('pointermove', onMove, { passive: true });
    return () => document.removeEventListener('pointermove', onMove);
  }, []);
}
