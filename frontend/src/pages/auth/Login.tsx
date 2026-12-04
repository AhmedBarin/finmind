import { useQuery } from '@tanstack/react-query';
import { useEffect, useState, type CSSProperties, type FormEvent } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { ApiError } from '../../api/client';
import { api } from '../../api/endpoints';
import { useOverlays } from '../../components/overlays';
import { LangSwitch } from '../../components/Layout';
import { Logo, Motif, Wordmark } from '../../components/ui';
import { t } from '../../lib/i18n';
import { returnTo } from '../../lib/returnTo';
import { useSession } from '../../lib/session';
import { AuthShowcase } from './AuthShowcase';

function GoogleMark() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
      <path fill="#4285F4" d="M23.49 12.27c0-.79-.07-1.54-.2-2.27H12v4.51h6.47a5.54 5.54 0 0 1-2.4 3.64v3.02h3.88c2.27-2.09 3.54-5.17 3.54-8.9Z" />
      <path fill="#34A853" d="M12 24c3.24 0 5.95-1.07 7.94-2.9l-3.88-3.02c-1.07.72-2.45 1.15-4.06 1.15-3.12 0-5.77-2.11-6.72-4.96H1.27v3.12A12 12 0 0 0 12 24Z" />
      <path fill="#FBBC05" d="M5.28 14.27A7.2 7.2 0 0 1 4.9 12c0-.79.14-1.56.38-2.27V6.61H1.27A12 12 0 0 0 0 12c0 1.94.46 3.77 1.27 5.39l4.01-3.12Z" />
      <path fill="#EA4335" d="M12 4.77c1.76 0 3.34.61 4.59 1.8l3.44-3.44C17.95 1.19 15.24 0 12 0A12 12 0 0 0 1.27 6.61l4.01 3.12C6.23 6.88 8.88 4.77 12 4.77Z" />
    </svg>
  );
}

/** Splits a headline into words that rise in one after another. Whole words
 *  keep Arabic letters joined. */
function wordsOf(text: string) {
  return text.split(' ').map((word, i, all) => (
    <span key={i}>
      <span className="w"><span style={{ '--i': i } as CSSProperties}>{word}</span></span>
      {i < all.length - 1 ? ' ' : null}
    </span>
  ));
}

export function Login() {
  const { signIn, signInWithToken } = useSession();
  const { toast } = useOverlays();
  const navigate = useNavigate();
  // The page the session expired on, so signing in again returns there.
  const back = returnTo(useLocation().state);
  const [mode, setMode] = useState<'signin' | 'create'>('signin');
  // Headings cross-fade only once the visitor switches mode, not on load.
  const [switched, setSwitched] = useState(false);
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [remember, setRemember] = useState(true);
  const [touched, setTouched] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [googleBusy, setGoogleBusy] = useState(false);
  // Offer Google only when the server has it configured; setup steps are
  // for whoever runs the server, not for the person signing in.
  const providers = useQuery({ queryKey: ['auth-providers'], queryFn: api.auth.providers, staleTime: Infinity, retry: false });
  const googleEnabled = providers.data?.google === true;
  const create = mode === 'create';
  document.title = t('FinMind Workspace');

  useEffect(() => {
    const hash = window.location.hash;
    if (!hash || hash.length < 2) return;
    const params = new URLSearchParams(hash.slice(1));
    const token = params.get('token');
    const oauthError = params.get('oauth_error');
    const isNew = params.get('new') === '1';
    const nextPath = params.get('next');
    window.history.replaceState(null, '', window.location.pathname + window.location.search);

    if (oauthError) {
      setError(oauthError);
      return;
    }
    if (token) {
      setGoogleBusy(true);
      void signInWithToken(token, true)
        .then((loadedProfile) => {
          toast(t('Signed in with Google.'));
          const dest = isNew || !loadedProfile ? '/welcome' : (nextPath?.replace(/^\/app/, '') || '/');
          navigate(dest, { replace: true });
        })
        .catch((err) => {
          setError(err instanceof Error ? err.message : t('Google sign-in failed.'));
        })
        .finally(() => setGoogleBusy(false));
    }
  }, [navigate, signInWithToken, toast]);

  const bad = { name: create && !name.trim(), email: !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim()), password: password.length < 8 };

  async function submit(e: FormEvent) {
    e.preventDefault();
    setTouched(true);
    if (bad.name || bad.email || bad.password) return;
    setBusy(true);
    setError(null);
    try {
      if (create) await api.auth.register(email.trim(), password, name.trim());
      await signIn(email.trim(), password, remember);
      toast(create ? t('Account created. Welcome, {name}.', { name: name.trim().split(/\s+/)[0] }) : t('Signed in as {email}', { email: email.trim() }));
      navigate(create ? '/welcome' : back ?? '/', { replace: true });
    } catch (err) {
      const status = err instanceof ApiError ? err.status : 0;
      setError(status === 401 ? t('That email and password don’t match an account.')
        : status === 409 ? t('An account with this email already exists. Sign in instead.')
        : err instanceof Error ? err.message : t('Something went wrong.'));
    } finally {
      setBusy(false);
    }
  }

  function continueWithGoogle() {
    setGoogleBusy(true);
    setError(null);
    window.location.assign('/api/v1/auth/google/login?next=/app/');
  }

  return (
    <>
      <div className="ambient" aria-hidden="true" />
      <div className="app" data-shell="auth">
        <div className="main"><main className="page">
          <div className="auth">
            <section
              className="auth-brand"
              aria-label={t('About FinMind')}
              style={{ color: 'var(--side-hi)' }}
            >
              <div className="glow" /><div className="glow2" /><Motif />
              <div className="row" style={{ gap: 14, position: 'relative' }}><Logo /><Wordmark height={20} /></div>
              <div className="auth-copy" style={{ position: 'relative' }}>
                <div className="eyebrow" style={{ color: 'var(--accent-2)' }}>{t('For investors on the Egyptian Exchange')}</div>
                <h1 className="auth-reveal" style={{ marginTop: 16 }}>{wordsOf(t('See the EGX through your own profile.'))}</h1>
                <p>{t('FinMind interviews you in Arabic, checks every stock against fixed technical and profile rules, and explains each result with the data it used.')}</p>
              </div>
              <AuthShowcase />
              <div className="props">
                <div><b>{t('Profile first')}</b><span>{t('A short interview in Arabic decides what fits you.')}</span></div>
                <div><b>{t('Rules, not hunches')}</b><span>{t('Data quality, liquidity and risk gates run before any score.')}</span></div>
                <div><b>{t('Explained')}</b><span>{t('Every result cites its snapshot, data date and profile version.')}</span></div>
              </div>
            </section>
            <section className="auth-form"><div className="box" data-switched={switched || undefined}>
              <div className="row" style={{ justifyContent: 'flex-end', marginBottom: -12 }}><LangSwitch /></div>
              <div className="stack" style={{ gap: 10 }}>
                <div className="eyebrow auth-swap" key={`${mode}-e`}>{create ? t('New to FinMind') : t('Welcome back')}</div>
                <h2 className="h1 auth-swap" key={`${mode}-h`} style={{ fontSize: 36 }}>{create ? t('Create your account') : t('Sign in to FinMind')}</h2>
                <p className="sub auth-swap" key={`${mode}-s`}>{create ? t('It takes about four minutes, including the interview.') : t('Pick up where you left off.')}</p>
              </div>
              <div className="seg" role="group" aria-label={t('Sign in or create account')} style={{ alignSelf: 'flex-start' }}>
                <button data-auth="signin" aria-pressed={!create} onClick={() => { setMode('signin'); setSwitched(true); setError(null); }}>{t('Sign in')}</button>
                <button data-auth="create" aria-pressed={create} onClick={() => { setMode('create'); setSwitched(true); setError(null); }}>{t('Create account')}</button>
              </div>
              {googleEnabled && <>
                <button className="btn lg block" type="button" id="au-google" onClick={continueWithGoogle} disabled={busy || googleBusy} aria-busy={googleBusy}>
                  <GoogleMark />{googleBusy ? t('Connecting to Google…') : t('Continue with Google')}
                </button>
                <div className="or">{t('or')}</div>
              </>}
              <form className="stack" style={{ gap: 18 }} noValidate onSubmit={submit}>
                {create && (
                  <div className="auth-unfold"><div className="field"><label htmlFor="au-name">{t('Full name')}</label>
                    <input className="input" id="au-name" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} aria-invalid={touched && bad.name} dir="auto" />
                    {touched && bad.name && <span className="err">{t('Enter your name.')}</span>}</div></div>
                )}
                <div className="field"><label htmlFor="au-email">{t('Email')}</label>
                  <input className="input" id="au-email" type="email" autoComplete="email" placeholder="you@example.com" dir="ltr" value={email} onChange={(e) => setEmail(e.target.value)} aria-invalid={touched && bad.email} />
                  {touched && bad.email && <span className="err">{t('Enter an email address like name@example.com.')}</span>}</div>
                <div className="field"><label htmlFor="au-pass">{t('Password')}</label>
                  <input className="input" id="au-pass" type="password" autoComplete={create ? 'new-password' : 'current-password'} value={password} onChange={(e) => setPassword(e.target.value)} aria-invalid={touched && bad.password} />
                  {touched && bad.password ? <span className="err">{t('Passwords are at least 8 characters.')}</span> : create && <span className="hint">{t('At least 8 characters.')}</span>}</div>
                <label className="row" style={{ gap: 10, fontSize: 14 }}>
                  <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} style={{ width: 18, height: 18, accentColor: 'var(--ink)' }} /> {t('Keep me signed in on this device')}
                </label>
                {error && <p className="formerr" role="alert">{error}</p>}
                <button className="btn primary lg block" type="submit" id="au-submit" disabled={busy || googleBusy} aria-busy={busy}>{create ? t('Create account') : t('Sign in')}</button>
              </form>
              <p className="meta" style={{ textAlign: 'center', borderTop: '1px solid var(--line)', paddingTop: 20 }}>{t('FinMind gives information, not personal investment advice.')}</p>
            </div></section>
          </div>
        </main></div>
      </div>
    </>
  );
}
