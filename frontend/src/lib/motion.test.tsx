import { act, render, renderHook, screen } from '@testing-library/react';
import { CountUp, Ring } from '../components/ui';
import { prefersReducedMotion, useCountUp } from './motion';

function stubMatchMedia(reduced: boolean) {
  vi.stubGlobal('matchMedia', (q: string) => ({
    matches: q.includes('reduce') ? reduced : false, media: q,
    addEventListener: () => {}, removeEventListener: () => {},
  }));
}

describe('motion helpers', () => {
  afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });

  it('treats a browser without matchMedia as reduced motion', () => {
    vi.stubGlobal('matchMedia', undefined);
    expect(prefersReducedMotion()).toBe(true);
  });

  it('shows the final number at once when the user asks for reduced motion', () => {
    stubMatchMedia(true);
    const { result } = renderHook(() => useCountUp(42));
    expect(result.current).toBe(42);
  });

  it('counts up to the target and stops exactly on it', () => {
    stubMatchMedia(false);
    vi.useFakeTimers({ toFake: ['requestAnimationFrame', 'cancelAnimationFrame', 'performance'] });
    const { result } = renderHook(() => useCountUp(80, { duration: 500 }));
    expect(result.current).toBe(0);
    act(() => { vi.advanceTimersByTime(250); });
    expect(result.current).toBeGreaterThan(0);
    expect(result.current).toBeLessThan(80);
    act(() => { vi.advanceTimersByTime(400); });
    expect(result.current).toBe(80);
  });

  it('passes missing values through instead of animating them', () => {
    stubMatchMedia(false);
    const { result } = renderHook(() => useCountUp(null));
    expect(result.current).toBeNull();
  });
});

describe('animated components keep the real value readable', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('Ring shows its final score under reduced motion', () => {
    stubMatchMedia(true);
    render(<Ring value={73.4} />);
    expect(screen.getByRole('img', { name: 'Score 73 of 100' })).toHaveTextContent('73');
  });

  it('CountUp formats the final value under reduced motion', () => {
    stubMatchMedia(true);
    render(<p>Index <CountUp value={1234.5} format={(n) => n.toFixed(2)} /></p>);
    expect(screen.getByText('1234.50')).toBeInTheDocument();
  });
});
