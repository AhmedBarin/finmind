import { act, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { Locked } from '../pages/Locked';
import { limitationText, qualityFlagText, RISK, ruleText } from './domain';
import { fd, fdy, ord } from './format';
import { currentLocale, detectLocale, LocaleProvider, t, tn, tx, useLocale, type Locale } from './i18n';

vi.mock('../components/Layout', () => ({ usePageMeta: () => undefined }));

let setLocale: (l: Locale) => void = () => {};
function Grab() {
  setLocale = useLocale().set;
  return null;
}
const switchTo = (l: Locale) => act(() => setLocale(l));

describe('i18n', () => {
  beforeEach(() => { render(<LocaleProvider><Grab /></LocaleProvider>); });
  afterEach(() => { switchTo('en'); localStorage.clear(); vi.restoreAllMocks(); });

  it('detects the saved choice first, then the browser language, then English', () => {
    const langs = vi.spyOn(navigator, 'languages', 'get');
    langs.mockReturnValue(['ar-EG', 'en']);
    expect(detectLocale()).toBe('ar');
    langs.mockReturnValue(['fr-FR', 'en-US']);
    expect(detectLocale()).toBe('en');
    localStorage.setItem('fm-locale', 'ar');
    expect(detectLocale()).toBe('ar');
    langs.mockReturnValue(['ar']);
    localStorage.setItem('fm-locale', 'en');
    expect(detectLocale()).toBe('en');
  });

  it('sets the page language and direction and remembers the choice', () => {
    switchTo('ar');
    expect(currentLocale()).toBe('ar');
    expect(document.documentElement.lang).toBe('ar');
    expect(document.documentElement.dir).toBe('rtl');
    expect(localStorage.getItem('fm-locale')).toBe('ar');
    switchTo('en');
    expect(document.documentElement.dir).toBe('ltr');
    expect(localStorage.getItem('fm-locale')).toBe('en');
  });

  it('translates text and fills placeholders', () => {
    expect(t('Open {sym}', { sym: 'COMI' })).toBe('Open COMI');
    switchTo('ar');
    expect(t('Open {sym}', { sym: 'COMI' })).toBe('فتح COMI');
    expect(tx('Not a known string')).toBe('Not a known string');
    expect(RISK.moderate).toBe('معتدل');
    expect(ruleText({ rule_type: 'rsi_threshold', parameters: { threshold: 70, direction: 'above' } })).toContain('70');
  });

  it('translates server limitations and data-quality flags', () => {
    expect(limitationText('Recommendation price data is stale.')).toBe('Recommendation price data is stale.');
    expect(qualityFlagText('zero_volume_sessions')).toBe('Zero volume sessions');
    switchTo('ar');
    expect(limitationText('Recommendation price data is stale.')).toBe('بيانات الأسعار لهذه التوصية: قديمة.');
    expect(limitationText('The new technical snapshot is unavailable.')).toBe('أحدث لقطة فنية غير متاحة.');
    expect(limitationText('Similarity is not a probability and does not predict future returns.')).toBe('التشابه ليس احتمالًا ولا يتنبأ بالعوائد المستقبلية.');
    expect(limitationText('Something new from the server.')).toBe('Something new from the server.');
    expect(qualityFlagText('inconsistent_ohlc')).toBe('سعر فتح أو إغلاق خارج نطاق اليوم');
  });

  it('uses the six Arabic plural forms', () => {
    const results = (n: number) => tn(n, '{n} result', '{n} results');
    expect(results(1)).toBe('1 result');
    expect(results(3)).toBe('3 results');
    switchTo('ar');
    expect(results(0)).toBe('لا توجد نتائج');
    expect(results(1)).toBe('نتيجة واحدة');
    expect(results(2)).toBe('نتيجتان');
    expect(results(3)).toBe('3 نتائج');
    expect(results(11)).toBe('11 نتيجة');
    expect(results(100)).toBe('100 نتيجة');
  });

  it('formats dates with Arabic month names and Western digits', () => {
    expect(fdy('2026-12-03')).toBe('03 Dec 2026');
    expect(ord(41)).toBe('41st');
    switchTo('ar');
    expect(fd('2026-12-03')).toBe('03 ديسمبر');
    expect(fdy('2026-12-03')).toBe('03 ديسمبر 2026');
    expect(ord(41)).toBe('41');
  });

  it('renders a screen in Arabic', () => {
    switchTo('ar');
    render(<MemoryRouter><Locked name="Markets" /></MemoryRouter>);
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('الأسواق');
    expect(screen.getByRole('link', { name: 'متابعة المقابلة' })).toBeInTheDocument();
  });
});
