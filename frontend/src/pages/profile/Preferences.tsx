import { useEffect, useState, type FormEvent } from 'react';
import { api } from '../../api/endpoints';
import { usePageMeta } from '../../components/Layout';
import { useOverlays } from '../../components/overlays';
import { Icon, PageHead } from '../../components/ui';
import { enumText } from '../../lib/domain';
import { fdy } from '../../lib/format';
import { t, useLocale, type Locale } from '../../lib/i18n';
import { useSession } from '../../lib/session';
import { clearUserStorage } from '../../lib/storage';
import { useTheme, type ThemeMode } from '../../lib/theme';

export function Preferences() {
  usePageMeta(['Preferences']);
  const { user, setUser, signOut } = useSession();
  const { toast, confirm } = useOverlays();
  const theme = useTheme();
  const lang = useLocale();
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
      toast(t('Account name saved.'));
    } catch (err) {
      toast(err instanceof Error ? err.message : t('Could not update account.'));
    } finally {
      setSaving(false);
    }
  }

  function requestDeleteAccount() {
    confirm({
      title: t('Delete your account?'),
      text: t('This permanently deletes your account, investor profile, monitoring rules, alerts, and recommendation history. This cannot be undone.'),
      okLabel: t('Delete account'),
      danger: true,
      onOk: async () => {
        setDeleting(true);
        try {
          await api.auth.deleteMe();
          if (user?.id) clearUserStorage(user.id);
          signOut();
          toast(t('Your account has been deleted.'));
        } catch (err) {
          toast(err instanceof Error ? err.message : t('Could not delete account.'));
        } finally {
          setDeleting(false);
        }
      },
    });
  }

  return (
    <>
      <PageHead eyebrow={t('Account')} title={t('Preferences')} lead={t('How FinMind looks on this device, and your account.')} />
      <div className="grid g2" style={{ alignItems: 'start' }}>
        <section className="card stack" style={{ gap: 28 }}>
          <div><h2 className="h2">{t('Appearance')}</h2><p className="meta">{t('Saved on this device.')}</p></div>
          <div className="field"><span className="flabel">{t('Theme')}</span>
            <div className="seg" role="group" aria-label={t('Theme')}>
              {(['system', 'light', 'dark'] as ThemeMode[]).map((m) => <button key={m} aria-pressed={theme.mode === m} onClick={() => theme.set(m)}>{enumText(m)}</button>)}
            </div></div>
          <div className="field"><span className="flabel">{t('Language')} <span lang={lang.locale === 'ar' ? 'en' : 'ar'} className="meta">· {lang.locale === 'ar' ? 'Language' : 'اللغة'}</span></span>
            <div className="seg" role="group" aria-label={t('Language')} id="pref-lang">
              {([['en', 'English'], ['ar', 'العربية']] as [Locale, string][]).map(([l, label]) => <button key={l} lang={l} aria-pressed={lang.locale === l} onClick={() => lang.set(l)}>{label}</button>)}
            </div>
            <span className="hint">{t('Changes the whole interface. Explanations follow the language you choose, and chat replies follow the language you write in.')}</span></div>
        </section>
        <section className="card stack" style={{ gap: 22 }}>
          <div><h2 className="h2">{t('Account')}</h2></div>
          <dl className="kv three">
            <div style={{ gridColumn: '1 / -1' }}><dt>{t('Email')}</dt><dd>{user?.email}</dd></div>
            <div><dt>{t('Sign-in method')}</dt><dd>{user?.auth_provider === 'google' ? 'Google' : t('Email & password')}</dd></div>
            <div><dt>{t('Role')}</dt><dd>{user?.role ? enumText(user.role) : '—'}</dd></div>
            <div><dt>{t('Member since')}</dt><dd>{fdy(user?.created_at)}</dd></div>
          </dl>
          <form className="row wrap" style={{ gap: 10, alignItems: 'flex-end' }} onSubmit={saveName}>
            <div className="field" style={{ flex: 1, minWidth: 200 }}>
              <label htmlFor="pref-name">{t('Full name')}</label>
              <input className="input" id="pref-name" maxLength={100} value={name} onChange={(e) => setName(e.target.value)} placeholder={t('Your name')} dir="auto" />
            </div>
            <button className="btn primary" type="submit" id="pref-save" disabled={saving || name.trim() === (user?.full_name ?? '').trim()} aria-busy={saving}>
              {saving ? t('Saving…') : t('Save name')}
            </button>
          </form>
          <hr className="divider" />
          <div className="row wrap between" style={{ gap: 12 }}>
            <button className="btn" type="button" id="pref-signout" onClick={signOut}><Icon name="out" />{t('Sign out')}</button>
            <button className="btn danger" type="button" id="pref-delete" disabled={deleting} aria-busy={deleting} onClick={requestDeleteAccount}>
              <Icon name="trash" />{deleting ? t('Deleting…') : t('Delete account')}
            </button>
          </div>
        </section>
      </div>
    </>
  );
}
