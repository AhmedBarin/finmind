import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { ApiError } from '../../api/client';
import { api } from '../../api/endpoints';
import { useOverlays } from '../../components/overlays';
import { Logo, Motif, Wordmark } from '../../components/ui';
import { useSession } from '../../lib/session';

export function Login() {
  const { signIn } = useSession();
  const { toast } = useOverlays();
  const navigate = useNavigate();
  const [mode, setMode] = useState<'signin' | 'create'>('signin');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [remember, setRemember] = useState(true);
  const [touched, setTouched] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const create = mode === 'create';
  document.title = 'FinMind Workspace';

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
      toast(create ? `Account created. Welcome, ${name.trim().split(/\s+/)[0]}.` : `Signed in as ${email.trim()}`);
      navigate(create ? '/welcome' : '/', { replace: true });
    } catch (err) {
      const status = err instanceof ApiError ? err.status : 0;
      setError(status === 401 ? 'That email and password don’t match an account.'
        : status === 409 ? 'An account with this email already exists. Sign in instead.'
        : err instanceof Error ? err.message : 'Something went wrong.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="ambient" aria-hidden="true" />
      <div className="app" data-shell="auth">
        <div className="main"><main className="page">
          <div className="auth">
            <section className="auth-brand" aria-label="About FinMind" style={{ color: 'var(--side-hi)' }}>
              <div className="glow" /><div className="glow2" /><Motif />
              <div className="row" style={{ gap: 14, position: 'relative' }}><Logo /><Wordmark height={20} /></div>
              <div style={{ position: 'relative' }}>
                <div className="eyebrow" style={{ color: 'var(--accent-2)' }}>For investors on the Egyptian Exchange</div>
                <h1 style={{ marginTop: 16 }}>See the EGX through your own profile.</h1>
                <p>FinMind interviews you in Arabic, checks every stock against fixed technical and profile rules, and explains each result with the data it used.</p>
              </div>
              <div className="props">
                <div><b>Profile first</b><span>A short interview in Arabic decides what fits you.</span></div>
                <div><b>Rules, not hunches</b><span>Data quality, liquidity and risk gates run before any score.</span></div>
                <div><b>Explained</b><span>Every result cites its snapshot, data date and profile version.</span></div>
              </div>
            </section>
            <section className="auth-form"><div className="box">
              <div className="stack" style={{ gap: 10 }}>
                <div className="eyebrow">{create ? 'New to FinMind' : 'Welcome back'}</div>
                <h2 className="h1" style={{ fontSize: 36 }}>{create ? 'Create your account' : 'Sign in to FinMind'}</h2>
                <p className="sub">{create ? 'It takes about four minutes, including the interview.' : 'Pick up where you left off.'}</p>
              </div>
              <div className="seg" role="group" aria-label="Sign in or create account" style={{ alignSelf: 'flex-start' }}>
                <button data-auth="signin" aria-pressed={!create} onClick={() => { setMode('signin'); setError(null); }}>Sign in</button>
                <button data-auth="create" aria-pressed={create} onClick={() => { setMode('create'); setError(null); }}>Create account</button>
              </div>
              <form className="stack" style={{ gap: 18 }} noValidate onSubmit={submit}>
                {create && (
                  <div className="field"><label htmlFor="au-name">Full name</label>
                    <input className="input" id="au-name" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} aria-invalid={touched && bad.name} />
                    {touched && bad.name && <span className="err">Enter your name.</span>}</div>
                )}
                <div className="field"><label htmlFor="au-email">Email</label>
                  <input className="input" id="au-email" type="email" autoComplete="email" placeholder="you@example.com" value={email} onChange={(e) => setEmail(e.target.value)} aria-invalid={touched && bad.email} />
                  {touched && bad.email && <span className="err">Enter an email address like name@example.com.</span>}</div>
                <div className="field"><label htmlFor="au-pass">Password</label>
                  <input className="input" id="au-pass" type="password" autoComplete={create ? 'new-password' : 'current-password'} value={password} onChange={(e) => setPassword(e.target.value)} aria-invalid={touched && bad.password} />
                  {touched && bad.password ? <span className="err">Passwords are at least 8 characters.</span> : create && <span className="hint">At least 8 characters.</span>}</div>
                <label className="row" style={{ gap: 10, fontSize: 14 }}>
                  <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} style={{ width: 18, height: 18, accentColor: 'var(--ink)' }} /> Keep me signed in on this device
                </label>
                {error && <p className="formerr" role="alert">{error}</p>}
                <button className="btn primary lg block" type="submit" id="au-submit" disabled={busy} aria-busy={busy}>{create ? 'Create account' : 'Sign in'}</button>
              </form>
              <p className="meta" style={{ textAlign: 'center', borderTop: '1px solid var(--line)', paddingTop: 20 }}>FinMind gives information, not personal investment advice.</p>
            </div></section>
          </div>
        </main></div>
      </div>
    </>
  );
}
