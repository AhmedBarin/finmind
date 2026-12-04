import { useState } from 'react';
import { Link } from 'react-router-dom';
import { usePageMeta } from '../../components/Layout';
import { Icon } from '../../components/ui';
import { t } from '../../lib/i18n';
import { firstName, useSession } from '../../lib/session';

// Built on each render so the text follows the UI language.
const slides = () => [
  {
    eyebrow: t('Step 1 · You'), title: t('FinMind starts by understanding you'),
    text: t('A few short questions in Arabic about your goal, horizon, and how much risk you can and want to take. Nothing is used until you review and confirm it.'),
    art: (
      <>
        <div className="mini chatmini">
          <div className="msg bot">ما هو هدفك الأساسي من الاستثمار؟</div><div className="msg me">تنمية رأس المال</div>
          <div className="msg bot">ما هي المدة الزمنية التي تنوي ترك أموالك مستثمرة فيها؟</div>
        </div>
        <div className="chips">{['قصير الأجل', 'متوسط الأجل', 'طويل الأجل'].map((c, i) => <span key={c} className="chip" aria-pressed={i === 2}>{c}</span>)}</div>
      </>
    ),
  },
  {
    eyebrow: t('Step 2 · Rules'), title: t('Every EGX30 stock goes through the same gates'),
    text: t('Data quality first, then your exclusions, liquidity and your risk band. Only then do the technical families count, and the decision never rests on one score.'),
    art: (
      <div className="mini"><div className="list">
        {[[t('Data quality'), t('Valid snapshot')], [t('Your exclusions'), t('Sector allowed')], [t('Liquidity'), t('Above your floor')]].map(([n, m]) => (
          <div className="gate" key={n}><span className="gi pass">✓</span><div><b>{n}</b><div className="meta">{m}</div></div></div>
        ))}
      </div></div>
    ),
  },
  {
    eyebrow: t('Step 3 · Explained'), title: t('Every answer shows its sources'),
    text: t('Explanations cite the snapshot, news and profile version they used, with the data date. If something is missing or stale, FinMind says so instead of guessing.'),
    art: (
      <div className="mini">
        <p className="ar" style={{ fontSize: 15.5 }}>اجتاز السهم كل البوابات، ودرجة الاتجاه أعلى من الحد الأدنى المطلوب لملفك.</p>
        <div className="row wrap" style={{ gap: 6, marginTop: 12 }}><span className="pill acc">{t('Snapshot')}</span><span className="pill acc">{t('News')}</span><span className="pill">{t('Profile v{v}', { v: 1 })}</span></div>
      </div>
    ),
  },
];

export function Welcome() {
  usePageMeta(['Welcome']);
  const { user } = useSession();
  const [i, setIndex] = useState(0);
  const [dir, setDir] = useState<'fwd' | 'back'>('fwd');
  const setI = (n: number) => { setDir(n < i ? 'back' : 'fwd'); setIndex(n); };
  const SLIDES = slides();
  const s = SLIDES[i]!, last = i === SLIDES.length - 1;
  return (
    <div className="welcome">
      <div className="card solid slide reveal" style={{ padding: 56 }}>
        {/* Keyed by slide so each one plays its entrance, in the direction of travel. */}
        <div className={`art slide-in ${dir}`} key={`art-${i}`}>{s.art}</div>
        <div className="stack" style={{ gap: 20 }}>
          <div className={`stack slide-in ${dir}`} style={{ gap: 20 }} key={`copy-${i}`}>
            <div className="eyebrow">{s.eyebrow}</div>
            <h1 className="h1">{i === 0 && `${t('Hi {name}.', { name: firstName(user) })} `}{s.title}</h1>
            <p className="lead">{s.text}</p>
          </div>
          <div className="row between" style={{ marginTop: 16 }}>
            <div className="dots" aria-label={t('Slide {i} of {n}', { i: i + 1, n: SLIDES.length })}>{SLIDES.map((_, k) => <i key={k} className={k === i ? 'on' : ''} />)}</div>
            <div className="row">
              {i > 0 && <button className="btn ghost" onClick={() => setI(i - 1)}>{t('Back')}</button>}
              {last ? <Link className="btn primary lg" to="/interview">{t('Start your interview')} <Icon name="arrowR" /></Link>
                : <button className="btn primary lg" onClick={() => setI(i + 1)}>{t('Next')} <Icon name="arrowR" /></button>}
            </div>
          </div>
        </div>
      </div>
      <p className="meta" style={{ textAlign: 'center', marginTop: 24 }}>{t('About 3 minutes · You can stop and continue later')}</p>
    </div>
  );
}
