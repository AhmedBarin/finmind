import { useEffect, useState, type FormEvent } from 'react';
import { api } from '../../api/endpoints';
import { usePageMeta } from '../../components/Layout';
import { useOverlays } from '../../components/overlays';
import { Icon, PageHead } from '../../components/ui';
import { fdy, sentence } from '../../lib/format';
import { useSession } from '../../lib/session';
import { clearUserStorage } from '../../lib/storage';
import { useTheme, type ThemeMode } from '../../lib/theme';

export function Preferences() {
  usePageMeta(['Preferences']);
  const { user, setUser, signOut } = useSession();
  const { toast, confirm } = useOverlays();
  const theme = useTheme();
  const [name, setName] = useState(user?.full_name ?? '');
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    setName(user?.full_name ?? '');
  }, [user?.full_name]);

  async function saveName(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      const updated = await api.auth.updateMe({ full_name: name.trim() || null });
      setUser(updated);
      toast('Account name saved.');
    } catch (err) {
      toast(err instanceof Error ? err.message : 'Could not update account.');
    } finally {
      setSaving(false);
    }
  }

  function requestDeleteAccount() {
    confirm({
      title: 'Delete your account?',
      text: 'This permanently deletes your account, investor profile, monitoring rules, alerts, and recommendation history. This cannot be undone.',
      okLabel: 'Delete account',
      danger: true,
      onOk: async () => {
        setDeleting(true);
        try {
          await api.auth.deleteMe();
          if (user?.id) clearUserStorage(user.id);
          signOut();
          toast('Your account has been deleted.');
        } catch (err) {
          toast(err instanceof Error ? err.message : 'Could not delete account.');
        } finally {
          setDeleting(false);
        }
      },
    });
  }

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
        <section className="card stack" style={{ gap: 22 }}>
          <div><h2 className="h2">Account</h2></div>
          <dl className="kv three">
            <div style={{ gridColumn: '1 / -1' }}><dt>Email</dt><dd>{user?.email}</dd></div>
            <div><dt>Sign-in method</dt><dd>{user?.auth_provider === 'google' ? 'Google' : 'Email & password'}</dd></div>
            <div><dt>Role</dt><dd>{sentence(user?.role)}</dd></div>
            <div><dt>Member since</dt><dd>{fdy(user?.created_at)}</dd></div>
          </dl>
          <form className="row wrap" style={{ gap: 10, alignItems: 'flex-end' }} onSubmit={saveName}>
            <div className="field" style={{ flex: 1, minWidth: 200 }}>
              <label htmlFor="pref-name">Full name</label>
              <input className="input" id="pref-name" maxLength={100} value={name} onChange={(e) => setName(e.target.value)} placeholder="Your name" />
            </div>
            <button className="btn primary" type="submit" id="pref-save" disabled={saving || name.trim() === (user?.full_name ?? '').trim()} aria-busy={saving}>
              {saving ? 'Saving…' : 'Save name'}
            </button>
          </form>
          <hr className="divider" />
          <div className="row wrap between" style={{ gap: 12 }}>
            <button className="btn" type="button" id="pref-signout" onClick={signOut}><Icon name="out" />Sign out</button>
            <button className="btn danger" type="button" id="pref-delete" disabled={deleting} aria-busy={deleting} onClick={requestDeleteAccount}>
              <Icon name="trash" />{deleting ? 'Deleting…' : 'Delete account'}
            </button>
          </div>
        </section>
      </div>
    </>
  );
}
