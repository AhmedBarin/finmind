import { useState } from 'react';
import { Link } from 'react-router-dom';
import { usePageMeta } from '../../components/Layout';
import { Icon } from '../../components/ui';
import { firstName, useSession } from '../../lib/session';

const SLIDES = [
  {
    eyebrow: 'Step 1 · You', title: 'FinMind starts by understanding you',
    text: 'A few short questions in Arabic about your goal, horizon, and how much risk you can and want to take. Nothing is used until you review and confirm it.',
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
    eyebrow: 'Step 2 · Rules', title: 'Every EGX30 stock goes through the same gates',
    text: 'Data quality first, then your exclusions, liquidity and your risk band. Only then do the technical families count, and the decision never rests on one score.',
    art: (
      <div className="mini"><div className="list">
        {[['Data quality', 'Valid snapshot'], ['Your exclusions', 'Sector allowed'], ['Liquidity', 'Above your floor']].map(([n, m]) => (
          <div className="gate" key={n}><span className="gi pass">✓</span><div><b>{n}</b><div className="meta">{m}</div></div></div>
        ))}
      </div></div>
    ),
  },
  {
    eyebrow: 'Step 3 · Explained', title: 'Every answer shows its sources',
    text: 'Explanations cite the snapshot, news and profile version they used, with the data date. If something is missing or stale, FinMind says so instead of guessing.',
    art: (
      <div className="mini">
        <p className="ar" style={{ fontSize: 15.5 }}>اجتاز السهم كل البوابات، ودرجة الاتجاه أعلى من الحد الأدنى المطلوب لملفك.</p>
        <div className="row wrap" style={{ gap: 6, marginTop: 12 }}><span className="pill acc">Snapshot</span><span className="pill acc">News</span><span className="pill">Profile v1</span></div>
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
  const s = SLIDES[i]!, last = i === SLIDES.length - 1;
  return (
    <div className="welcome">
      <div className="card solid slide reveal" style={{ padding: 56 }}>
        {/* Keyed by slide so each one plays its entrance, in the direction of travel. */}
        <div className={`art slide-in ${dir}`} key={`art-${i}`}>{s.art}</div>
        <div className="stack" style={{ gap: 20 }}>
          <div className={`stack slide-in ${dir}`} style={{ gap: 20 }} key={`copy-${i}`}>
            <div className="eyebrow">{s.eyebrow}</div>
            <h1 className="h1">{i === 0 && `Hi ${firstName(user)}. `}{s.title}</h1>
            <p className="lead">{s.text}</p>
          </div>
          <div className="row between" style={{ marginTop: 16 }}>
            <div className="dots" aria-label={`Slide ${i + 1} of ${SLIDES.length}`}>{SLIDES.map((_, k) => <i key={k} className={k === i ? 'on' : ''} />)}</div>
            <div className="row">
              {i > 0 && <button className="btn ghost" onClick={() => setI(i - 1)}>Back</button>}
              {last ? <Link className="btn primary lg" to="/interview">Start your interview <Icon name="arrowR" /></Link>
                : <button className="btn primary lg" onClick={() => setI(i + 1)}>Next <Icon name="arrowR" /></button>}
            </div>
          </div>
        </div>
      </div>
      <p className="meta" style={{ textAlign: 'center', marginTop: 24 }}>About 3 minutes · You can stop and continue later</p>
    </div>
  );
}
