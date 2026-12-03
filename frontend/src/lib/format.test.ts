import { f0, f2, fd, fdy, pct, symbolOf, tickerOf } from './format';

describe('format', () => {
  it('formats numbers and handles missing values', () => {
    expect(f2(1234.5)).toBe('1,234.50');
    expect(f0('12.6')).toBe('13');
    expect(f2(null)).toBe('—');
    expect(pct(-1.234)).toBe('▼ 1.23%');
    expect(pct(0)).toBe('▲ 0.00%');
  });
  it('treats API dates as UTC days', () => {
    expect(fd('2026-12-03')).toBe('03 Dec');
    expect(fdy('2026-12-03')).toBe('03 Dec 2026');
    expect(fdy(null)).toBe('—');
  });
  it('maps between EGX symbols and price tickers', () => {
    expect(symbolOf('comi.ca')).toBe('COMI');
    expect(tickerOf('COMI')).toBe('COMI.CA');
    expect(tickerOf('COMI.CA')).toBe('COMI.CA');
  });
});
