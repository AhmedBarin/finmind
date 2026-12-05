import { f0, f2, fd, fdy, ord, pct, symbolOf, tickerOf } from './format';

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

describe('ord', () => {
  it('uses the right English ordinal suffix', () => {
    expect([1, 2, 3, 4, 11, 12, 13, 21, 22, 41, 72, 100, 101, 111].map(ord)).toEqual(
      ['1st', '2nd', '3rd', '4th', '11th', '12th', '13th', '21st', '22nd', '41st', '72nd', '100th', '101st', '111th'],
    );
    expect(ord(null)).toBe('—');
    expect(ord(40.6)).toBe('41st');
  });
});
