/** App shell (sidebar, top bar, bottom bar, palette) and the onboarding shell. */
import { createContext, useContext, useEffect, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom';
import { useAlerts, useMarket } from '../api/hooks';
import { RISK } from '../lib/domain';
import { fd } from '../lib/format';
import { t, tx, useLocale } from '../lib/i18n';
import { prefersReducedMotion, themeReveal, usePointerGlow, useTransitionNavigate, type VTDoc } from '../lib/motion';
import { initials, useSession } from '../lib/session';
import { useTheme } from '../lib/theme';
import { useOverlays } from './overlays';
import { Palette } from './Palette';
import { Icon, Logo, MarketStatusBadge, Wordmark } from './ui';
import type { IconName } from './icon-paths';

type NavItem = [to: string, label: string, icon: IconName, locked?: boolean];
const NAV: [string, NavItem[]][] = [
  ['Workspace', [['/', 'Home', 'home'], ['/recommendations', 'Recommendations', 'recs', true], ['/assistant', 'Assistant', 'asst']]],
  ['Markets', [['/markets', 'Markets', 'markets', true], ['/news', 'News', 'news'], ['/alerts', 'Alerts', 'bell', true]]],
  ['Account', [['/profile', 'Profile', 'user'], ['/interview', 'Interview', 'chat'], ['/preferences', 'Preferences', 'sliders']]],
];
const ADMIN: [string, NavItem[]] = ['Admin', [['/admin', 'Admin', 'admin']]];

/** Turns in-app link clicks into view transitions where the browser supports
 * them. Preventing the default in the capture phase makes React Router's Link
 * skip its own navigation while still running the link's onClick. A link (or
 * its [data-vt-scope] card) can mark an element with data-vt-hero to morph it
 * into the next page's title. */
function useLinkTransitions() {
  const go = useTransitionNavigate();
  const loc = useLocation();
  const here = useRef('');
  here.current = loc.pathname + loc.search + loc.hash;
  useEffect(() => {
    if (!(document as VTDoc).startViewTransition) return;
    const onClick = (e: MouseEvent) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || prefersReducedMotion()) return;
      const a = (e.target as Element | null)?.closest?.('a[href]');
      if (!(a instanceof HTMLAnchorElement) || (a.target && a.target !== '_self') || a.hasAttribute('download') || a.origin !== location.origin) return;
      if (a.pathname !== '/app' && !a.pathname.startsWith('/app/')) return;
      const to = (a.pathname.slice(4) || '/') + a.search + a.hash;
      e.preventDefault();
      go(to, { replace: to === here.current, hero: a.querySelector('[data-vt-hero]') ? a : a.closest('[data-vt-scope]') });
    };
    document.addEventListener('click', onClick, true);
    return () => document.removeEventListener('click', onClick, true);
  }, [go]);
}

function NavEntry({ item, unread }: { item: NavItem; unread: number }) {
  const { profile } = useSession();
  const [to, label, icon, lockable] = item;
  const locked = !profile && lockable;
  return (
    <NavLink to={to} end={to === '/'} className={`nav${locked ? ' locked' : ''}`} title={locked ? t('{label} (confirm your profile to unlock)', { label: tx(label) }) : tx(label)}>
      {({ isActive }) => <>
        {isActive && <i className="nav-hl" aria-hidden="true" />}
        <Icon name={icon} /><span className="lbl">{tx(label)}</span>
        {locked && <Icon name="lock" className="i lock" />}
        {!locked && to === '/alerts' && unread > 0 && <span className="count" key={unread}>{unread}</span>}
      </>}
    </NavLink>
  );
}

export function AppShell() {
  const [crumbs, setCrumbs] = useState<string[]>([]);
  const { user, profile, isAdmin, signOut } = useSession();
  const market = useMarket();
  const alerts = useAlerts(!!profile);
  const theme = useTheme();
  const lang = useLocale();
  const [railHover, setRailHover] = useState(false);
  const railTimer = useRef<number | null>(null);
  const { openDrawer, closeDrawer } = useOverlays();
  const [pal, setPal] = useState(false);
  const [menu, setMenu] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  // The sidebar's own account menu opens upward from the name at its foot.
  // It lives outside the sidebar, which clips overflow, and is placed from
  // the trigger's position when it opens.
  const [sideMenu, setSideMenu] = useState<{ bottom: number; start: number; width: number } | null>(null);
  const sideFootRef = useRef<HTMLButtonElement>(null);
  const sideMenuRef = useRef<HTMLDivElement>(null);
  const [scrolled, setScrolled] = useState(false);
  const loc = useLocation();
  const unread = (alerts.data ?? []).filter((a) => !a.acknowledged_at).length;
  const groups = isAdmin ? [...NAV, ADMIN] : NAV;
  useLinkTransitions();
  usePointerGlow();

  const onRailEnter = () => {
    if (railTimer.current !== null) {
      window.clearTimeout(railTimer.current);
      railTimer.current = null;
    }
    setRailHover(true);
  };
  const onRailLeave = () => {
    if (railTimer.current !== null) window.clearTimeout(railTimer.current);
    railTimer.current = window.setTimeout(() => {
      setRailHover(false);
      railTimer.current = null;
    }, 180);
  };
  useEffect(() => () => {
    if (railTimer.current !== null) window.clearTimeout(railTimer.current);
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); setPal((p) => !p); }
      else if (e.key === 'Escape') { setPal(false); setMenu(false); setSideMenu(null); }
    };
    const onScroll = () => setScrolled(scrollY > 8);
    onScroll();
    document.addEventListener('keydown', onKey);
    addEventListener('scroll', onScroll, { passive: true });
    return () => { document.removeEventListener('keydown', onKey); removeEventListener('scroll', onScroll); };
  }, []);
  useEffect(() => {
    if (!menu) return;
    const onPointerDown = (e: PointerEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) setMenu(false);
    };
    document.addEventListener('pointerdown', onPointerDown);
    return () => document.removeEventListener('pointerdown', onPointerDown);
  }, [menu]);
  useEffect(() => {
    if (!sideMenu) return;
    const onPointerDown = (e: PointerEvent) => {
      const target = e.target as Node;
      if (!sideMenuRef.current?.contains(target) && !sideFootRef.current?.contains(target)) setSideMenu(null);
    };
    const close = () => setSideMenu(null);
    document.addEventListener('pointerdown', onPointerDown);
    addEventListener('resize', close);
    return () => { document.removeEventListener('pointerdown', onPointerDown); removeEventListener('resize', close); };
  }, [sideMenu]);
  useEffect(() => { setMenu(false); setSideMenu(null); setPal(false); scrollTo({ top: 0 }); }, [loc.pathname]);
  const toggleSideMenu = () => {
    if (sideMenu) { setSideMenu(null); return; }
    const r = sideFootRef.current?.getBoundingClientRect();
    if (!r) return;
    const rtl = document.documentElement.dir === 'rtl';
    setMenu(false);
    setSideMenu({ bottom: innerHeight - r.top + 8, start: rtl ? innerWidth - r.right : r.left, width: Math.max(r.width, 220) });
  };
  const accountItems = (close: () => void) => <>
    <div className="who"><b>{user?.full_name}</b>{user?.email}</div><hr />
    <Link to="/profile" onClick={close}><Icon name="user" />{t('Profile')}</Link>
    <Link to="/preferences" onClick={close}><Icon name="sliders" />{t('Preferences')}</Link>
    <button type="button" lang={lang.locale === 'ar' ? 'en' : 'ar'} onClick={() => { close(); lang.set(lang.locale === 'ar' ? 'en' : 'ar'); }}><Icon name="globe" />{lang.locale === 'ar' ? 'English' : 'العربية'}</button><hr />
    <button type="button" onClick={() => { close(); signOut(); }}><Icon name="out" />{t('Sign out')}</button>
  </>;

  const m = market.data;
  const fresh = m ? m.stocks.filter((s) => s.sessions_behind === 0).length : 0;
  const mac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform);
  const sideOpen = railHover || !!sideMenu;

  return (
    <>
      <div className="ambient" aria-hidden="true" />
      <div className={`app${sideOpen ? ' rail-open' : ''}`} data-shell="app">
        <header className={`topbar${scrolled ? ' scrolled' : ''}`}>
          <div className="topbar-start">
            <Link to="/" className="topbrand" aria-label="FinMind"><Logo ink size={22} /><Wordmark color="var(--ink)" height={15} /></Link>
            <span className="topsep" aria-hidden="true" />
            <div className="crumbs"><Crumbs items={crumbs} /></div>
          </div>
          <button className="search" onClick={() => setPal(true)} aria-label={t('Search stocks and pages')}>
            <Icon name="search" /><span>{t('Search stocks, pages, alerts')}</span><kbd>{mac ? '⌘K' : 'Ctrl K'}</kbd>
          </button>
          <div className="topbar-end">
            <MarketStatusBadge status={m?.market_status} />
            {m?.as_of && (
              <span className="datachip" title={t('Latest stored end-of-day close')}>
                <i className={`dot ${fresh === m.count ? 'pos' : 'warn'}`} />{t('Data {date} · {fresh}/{count} fresh', { date: fd(m.as_of), fresh, count: m.count })}
              </span>
            )}
            <button className="iconbtn" id="theme-btn" onClick={(e) => themeReveal(e.currentTarget, () => flushSync(theme.toggle))} aria-label={t('Switch light or dark mode')}>
              {theme.dark
                ? <svg className="i" key="sun" viewBox="0 0 24 24"><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></svg>
                : <svg className="i" key="moon" viewBox="0 0 24 24"><path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5Z" /></svg>}
            </button>
            <Link className="iconbtn" to="/alerts" aria-label={t('Alerts')}><Icon name="bell" />{profile && unread > 0 && <span className="badge" key={unread}>{unread}</span>}</Link>
            <div className="rel" ref={menuRef}>
              <button className="avatar" aria-haspopup="true" aria-expanded={menu} aria-label={t('Account menu')} onClick={() => { setSideMenu(null); setMenu((v) => !v); }}>{initials(user)}</button>
              <div className="menu" hidden={!menu}>{accountItems(() => setMenu(false))}</div>
            </div>
          </div>
        </header>
        <aside className={`side${sideOpen ? ' open' : ''}${sideMenu ? ' keep' : ''}`} aria-label={t('Main navigation')} onMouseEnter={onRailEnter} onMouseLeave={onRailLeave}>
          <Link to="/" className="side-brand" aria-label="FinMind">
            <Logo ink size={22} />
            <Wordmark color="var(--rail-hi)" height={14} />
          </Link>
          {groups.map(([g, items]) => (
            <div key={g} style={{ display: 'contents' }}>
              <div className="navlabel">{tx(g)}</div>
              {items.map((i) => <NavEntry key={i[0]} item={i} unread={unread} />)}
            </div>
          ))}
          <button type="button" className="side-foot" ref={sideFootRef} aria-haspopup="true" aria-expanded={!!sideMenu} onClick={toggleSideMenu}>
            <span className="avatar">{initials(user)}</span>
            <div><b>{user?.full_name || user?.email}</b><span>{profile ? t('Profile v{v} · {risk}', { v: profile.profile_version, risk: RISK[profile.risk_profile] }) : t('Profile not confirmed')}</span></div>
          </button>
        </aside>
        {sideMenu && (
          <div className="menu side-menu" ref={sideMenuRef} style={{ bottom: sideMenu.bottom, insetInlineStart: sideMenu.start, width: sideMenu.width }}>
            {accountItems(() => setSideMenu(null))}
          </div>
        )}
        <div className="main">
          <main className="page" tabIndex={-1}><CrumbCtx.Provider value={setCrumbs}><Outlet /></CrumbCtx.Provider></main>
        </div>
        <nav className="bottombar" aria-label={t('Main navigation')}>
          {([['/', 'Home', 'home'], ['/recommendations', 'Picks', 'recs', true], ['/markets', 'Markets', 'markets', true], ['/assistant', 'Assistant', 'asst']] as NavItem[]).map((i) => <NavEntry key={i[0]} item={i} unread={unread} />)}
          <button className="nav" onClick={() => openDrawer(t('Menu'), (
            <div className="stack" style={{ gap: 4 }}>
              {groups.flatMap(([, items]) => items).map(([to, label, icon]) => (
                <Link key={to} className="btn ghost" style={{ justifyContent: 'flex-start', height: 52 }} to={to} onClick={closeDrawer}><Icon name={icon} />{tx(label)}</Link>
              ))}
            </div>
          ))}><Icon name="more" /><span className="lbl">{t('More')}</span></button>
        </nav>
      </div>
      {pal && <div className="scrim open" onClick={() => setPal(false)} />}
      <Palette open={pal} onClose={() => setPal(false)} />
    </>
  );
}

const STEPS: [string, string][] = [['Account', '/login'], ['Welcome', '/welcome'], ['Interview', '/interview'], ['Review', '/review']];
export function OnboardingShell() {
  const { signOut } = useSession();
  const loc = useLocation();
  const idx = STEPS.findIndex((s) => s[1] === loc.pathname);
  useLinkTransitions();
  return (
    <>
      <div className="ambient" aria-hidden="true" />
      <div className="app" data-shell="onb">
        <header className="onbbar">
          <div className="row" style={{ gap: 12 }}><Logo ink /><Wordmark color="var(--ink)" height={16} /></div>
          <ol className="stepper" style={{ listStyle: 'none', margin: 0, padding: 0 }}>
            {STEPS.map(([label], i) => (
              <li key={label} style={{ display: 'contents' }}>
                {i > 0 && <span className="bar" aria-hidden="true" />}
                <span className={`st ${i < idx ? 'done' : i === idx ? 'cur' : ''}`} aria-current={i === idx ? 'step' : undefined}><i>{i < idx ? '✓' : i + 1}</i><span>{tx(label)}</span></span>
              </li>
            ))}
          </ol>
          <LangSwitch /><button className="btn ghost sm" onClick={signOut}>{t('Sign out')}</button>
        </header>
        <div className="main"><main className="page" tabIndex={-1}><Outlet /></main></div>
      </div>
    </>
  );
}

const CrumbCtx = createContext<(c: string[]) => void>(() => {});
/** Each page names itself: breadcrumbs in the top bar and the document title. */
export function usePageMeta(crumbs: string[]) {
  const set = useContext(CrumbCtx);
  const key = crumbs.join('\u0000');
  useEffect(() => {
    const shown = key.split('\u0000').map((c) => tx(c));
    set(shown);
    document.title = `${shown[shown.length - 1] ?? 'FinMind'} · ${t('FinMind Workspace')}`;
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
}

/** Compact EN | ع switch for screens without the account menu. */
export function LangSwitch() {
  const { locale, set } = useLocale();
  return (
    <div className="seg langsw" role="group" aria-label={t('Language')}>
      <button type="button" lang="en" aria-pressed={locale === 'en'} onClick={() => set('en')}>EN</button>
      <button type="button" lang="ar" aria-pressed={locale === 'ar'} onClick={() => set('ar')}>ع</button>
    </div>
  );
}

const Crumbs = ({ items }: { items: string[] }) => (
  <>{items.map((c, i) => i === items.length - 1 ? <b key={i}>{c}</b> : <span key={i} style={{ display: 'contents' }}><span>{c}</span><span aria-hidden="true">/</span></span>)}</>
);
