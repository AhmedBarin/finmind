import { usePageMeta } from '../../components/Layout';
import { Icon, PageHead } from '../../components/ui';
import { fdy, sentence } from '../../lib/format';
import { useSession } from '../../lib/session';
import { useTheme, type ThemeMode } from '../../lib/theme';

export function Preferences() {
  usePageMeta(['Preferences']);
  const { user, signOut } = useSession();
  const theme = useTheme();
  return (
    <>
      <PageHead eyebrow="Account" title="Preferences" lead="How FinMind looks on this device, and your account." />
      <div className="grid g2" style={{ alignItems: 'start' }}>
        <section className="card stack" style={{ gap: 28 }}>
          <div><h2 className="h2">Appearance</h2><p className="meta">Saved on this device.</p></div>
          <div className="field"><span className="flabel">Theme</span>
            <div className="seg" role="group" aria-label="Theme">
              {(['system', 'light', 'dark'] as ThemeMode[]).map((m) => <button key={m} aria-pressed={theme.mode === m} onClick={() => theme.set(m)}>{sentence(m)}</button>)}
            </div></div>
          <div className="field"><span className="flabel">Language</span>
            <div className="seg" role="group" aria-label="Language"><button aria-pressed="true">English</button><button disabled title="Coming soon">العربية · coming soon</button></div>
            <span className="hint">The interview and explanations are already in Arabic.</span></div>
        </section>
        <section className="card stack" style={{ gap: 16 }}>
          <div><h2 className="h2">Account</h2></div>
          <dl className="kv">
            <div><dt>Name</dt><dd>{user?.full_name ?? '—'}</dd></div><div><dt>Email</dt><dd>{user?.email}</dd></div>
            <div><dt>Role</dt><dd>{sentence(user?.role)}</dd></div><div><dt>Member since</dt><dd>{fdy(user?.created_at)}</dd></div>
          </dl>
          <div><button className="btn" onClick={signOut}><Icon name="out" />Sign out</button></div>
        </section>
      </div>
    </>
  );
}
