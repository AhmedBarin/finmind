import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '../api/endpoints';
import { useAlerts, useMarket } from '../api/hooks';
import type { Explanation, MarketStock } from '../api/types';
import { usePageMeta } from '../components/Layout';
import { DecisionPill, ErrorBox, Icon, Notice, PageHead, PageSkeleton, Typing } from '../components/ui';
import type { IconName } from '../components/icon-paths';
import { fd, fdy, isArabic, symbolOf, tickerOf } from '../lib/format';
import { useSession } from '../lib/session';
import { explainError, RoutedAnswer } from './markets/Stock';

type Mode = 'qa' | 'rec' | 'alert';
const MODES: [Mode, string, string, IconName][] = [
  ['qa', 'Stock questions', 'Plain questions about stored data for up to 5 stocks', 'search'],
  ['rec', 'Explain a recommendation', 'Why a stock got its result for your profile', 'recs'],
  ['alert', 'Explain an alert', 'The rule, the value observed and the evidence', 'bell'],
];
interface Line { me?: string; node?: ReactNode }

function detectTickers(q: string, stocks: MarketStock[]) {
  const up = q.toUpperCase();
  return stocks.filter((s) => new RegExp(`(^|[^A-Z])${s.symbol}([^A-Z]|$)`).test(up) || (s.name_en && q.toLowerCase().includes(s.name_en.toLowerCase()))).map((s) => s.symbol).slice(0, 5);
}
const ExplanationMsg = ({ x }: { x: Explanation }) => (
  <div className="msg ar">{x.explanation || x.summary}
    {x.facts.length > 0 && <div className="cites">{x.facts.slice(0, 6).map((f) => <span key={f}>{f}</span>)}</div>}
    <span className="disc">{x.disclaimer}</span></div>
);

export function Assistant() {
  usePageMeta(['Assistant']);
  const { profile } = useSession();
  const market = useMarket();
  const alerts = useAlerts(!!profile);
  const [params, setParams] = useSearchParams();
  const [mode, setMode] = useState<Mode>(params.get('alert') ? 'alert' : 'qa');
  const [picked, setPicked] = useState<string[]>([]);
  const [alertId, setAlertId] = useState(params.get('alert') ?? '');
  const [log, setLog] = useState<Line[]>([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { if (box.current) box.current.scrollTop = box.current.scrollHeight; }, [log, busy]);

  const stocks = market.data?.stocks ?? [];
  const sym = picked[0] ?? stocks[0]?.symbol ?? '';
  const alertList = alerts.data ?? [];
  const chosenAlert = alertList.find((a) => a.id === alertId) ?? alertList[0];

  const run = async (question: string, fn: () => Promise<ReactNode>) => {
    setBusy(true);
    setLog((l) => [...l, { me: question }]);
    let node: ReactNode;
    try { node = await fn(); } catch (e) { node = <div className="msg">{explainError(e)}</div>; }
    setLog((l) => [...l, { node }]);
    setBusy(false);
  };
  const askQuestion = (q: string) => run(q, async () => {
    const tickers = [...new Set([...detectTickers(q, stocks), ...(picked.length ? picked : [sym])])].slice(0, 5).map(tickerOf);
    const x = await api.explain.question(q, tickers, isArabic(q) ? 'ar' : 'en');
    return <RoutedAnswer x={x} sym={symbolOf(tickers[0])} />;
  });
  const explainRec = () => run(`Explain the ${sym} result`, async () => {
    const ev = (await api.recs.batch([tickerOf(sym)])).evaluations[0]!;
    const x = await api.explain.recommendation(ev.result, `asst-rec-${ev.recommendation_id}`);
    return <><div className="msg">{sym}: <DecisionPill decision={ev.result.decision} /> · <Link className="link" to={`/recommendations/stock/${sym}`}>open the record</Link></div><ExplanationMsg x={x} /></>;
  });
  const explainAlert = () => { if (!chosenAlert) return; void run(`Explain the ${symbolOf(chosenAlert.ticker)} alert: ${chosenAlert.reason}`, async () => <ExplanationMsg x={await api.explain.alert(chosenAlert)} />); };

  // Arriving from an alert's "Explain this alert" button.
  const autoRan = useRef(false);
  useEffect(() => {
    if (!autoRan.current && params.get('alert') && chosenAlert) { autoRan.current = true; explainAlert(); setParams({}, { replace: true }); }
  });

  if (market.isPending) return <PageSkeleton />;
  if (market.error) return <ErrorBox error={market.error} />;
  const submit = (e: FormEvent) => { e.preventDefault(); if (text.trim()) { void askQuestion(text.trim()); setText(''); } };
  const cur = MODES.find((m) => m[0] === mode)!;

  return (
    <>
      <PageHead eyebrow="Explanation agent" title="Assistant" lead="Explanations of your recommendations, alerts and stored data. Every answer lists the facts and records it used." />
      <div className="grid asst-grid" style={{ gridTemplateColumns: 'minmax(260px,.42fr) minmax(0,1fr)', alignItems: 'start' }}>
        <aside className="stack" style={{ gap: 6 }}>
          <div className="eyebrow" style={{ padding: '0 16px 8px' }}>Modes</div>
          {MODES.map(([k, t, d, i]) => (
            <button key={k} className="mode" aria-pressed={k === mode} onClick={() => { setMode(k); setLog([]); }}>
              <span className="ic"><Icon name={i} /></span><span><b style={{ display: 'block' }}>{t}</b><span className="meta">{d}</span></span>
            </button>
          ))}
          <div className="card tight" style={{ marginTop: 12 }}>
            {mode === 'alert' ? (
              <div className="field"><label htmlFor="as-alert">Alert</label>
                <select className="select" id="as-alert" value={chosenAlert?.id ?? ''} onChange={(e) => setAlertId(e.target.value)}>
                  {alertList.length ? alertList.map((a) => <option key={a.id} value={a.id}>{symbolOf(a.ticker)} · {a.reason} · {fd(a.created_at)}</option>) : <option value="">No alerts yet</option>}
                </select></div>
            ) : (
              <div className="field"><label htmlFor="as-tk">Stock{mode === 'qa' ? 's' : ''}</label>
                <select className="select" id="as-tk" multiple={mode === 'qa'} size={mode === 'qa' ? 4 : undefined}
                  value={mode === 'qa' ? (picked.length ? picked : [sym]) : sym}
                  onChange={(e) => setPicked([...e.target.selectedOptions].map((o) => o.value).slice(0, 5))}>
                  {stocks.map((s) => <option key={s.symbol} value={s.symbol}>{s.symbol} · {s.name_en}</option>)}
                </select>
                {mode === 'qa' && <span className="hint">Tickers you name in the question are added automatically.</span>}</div>
            )}
          </div>
        </aside>
        <section className="card solid" style={{ display: 'flex', flexDirection: 'column', gap: 16, minHeight: 600 }}>
          <div className="row between wrap"><span className="pill acc">{cur[1]}</span><span className="meta">Data as of {fdy(market.data.as_of)}</span></div>
          <div className="chat" ref={box} style={{ flex: 1, maxHeight: 560 }}>
            {log.length === 0 && <div className="msg">{mode === 'qa' ? 'Ask about RSI, regime, trend, liquidity or volatility for the stocks you pick. I only describe stored data.' : mode === 'rec' ? 'Pick a stock and tap the suggestion. I’ll explain its result for your profile.' : 'Pick an alert and press Explain.'}</div>}
            {log.map((l, i) => l.me ? <div key={i} className="msg me">{l.me}</div> : <div key={i} style={{ display: 'contents' }}>{l.node}</div>)}
            {busy && <Typing />}
          </div>
          <div className="chips">
            {mode === 'alert' ? <button className="chip" disabled={!chosenAlert || busy} onClick={explainAlert}>Explain this alert</button>
              : mode === 'rec' ? <button className="chip" disabled={busy} onClick={() => void explainRec()}>Explain the {sym} result</button>
              : [`What is ${sym}'s RSI?`, `What regime is ${sym} in?`, `How liquid is ${sym}?`].map((q) => <button key={q} className="chip" disabled={busy} onClick={() => void askQuestion(q)}>{q}</button>)}
          </div>
          {mode === 'qa' && (
            <form className="composer" onSubmit={submit}><input className="input" value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask in Arabic or English" aria-label="Your question" maxLength={4000} /><button className="btn primary" disabled={busy}>Send</button></form>
          )}
        </section>
      </div>
      <Notice>The assistant explains. It never changes a recommendation, and Stock Q&amp;A routes buy or sell questions to the rule-based result.</Notice>
    </>
  );
}
