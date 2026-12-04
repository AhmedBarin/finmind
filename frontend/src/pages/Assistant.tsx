import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ApiError } from '../api/client';
import { api } from '../api/endpoints';
import type { ChatResponse } from '../api/types';
import { usePageMeta } from '../components/Layout';
import { DecisionPill, PageHead, Typing } from '../components/ui';
import { isArabic, symbolOf } from '../lib/format';

const THREAD_KEY = 'finmind-copilot-thread';

function presentAgentText(value: string): string {
  return value
    .split('\n')
    .filter((line) => !/^\s*\|?\s*-{2,}/.test(line))
    .map((line) => {
      const cells = line.split('|').map((cell) => cell.trim()).filter(Boolean);
      if (cells.length >= 3) return `• ${cells.join(' — ')}`;
      return line
        .replace(/\*\*/g, '')
        .replace(/\[([^\]]+)\]\(([^)]+)\)/g, '$1 ($2)');
    })
    .join('\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

function CopilotCard({ response }: { response: ChatResponse }) {
  const replyText = presentAgentText(response.reply);
  const rtl = isArabic(replyText);
  const rawFacts: Array<{ label: string; value: string }> = response.stock_qa?.facts ?? [];
  const facts = rawFacts.filter(
    (f) => f.value && f.value.length <= 120 && !replyText.includes(`${f.label}: ${f.value}`),
  );
  const citations: Array<{ article_id: string; title?: string; source_url?: string }> =
    response.news?.citations ?? [];
  const rec = response.recommendation;
  const recSym = rec?.ticker ? symbolOf(rec.ticker) : '';

  return (
    <div className={rtl ? 'msg ar' : 'msg'}>
      <div style={{ whiteSpace: 'pre-wrap' }}>{replyText}</div>
      {rec?.decision && (
        <div className="cites">
          <DecisionPill decision={rec.decision} />
          {rec.confidence && <span>{rec.confidence} confidence</span>}
          {recSym && (
            <Link className="link" to={`/recommendations/stock/${recSym}`}>
              Open {recSym} record
            </Link>
          )}
        </div>
      )}
      {facts.length > 0 && (
        <div className="cites">
          {facts.slice(0, 6).map((f) => (
            <span key={`${f.label}-${f.value}`}>
              {f.label}: {f.value}
            </span>
          ))}
        </div>
      )}
      {citations.length > 0 && (
        <div className="cites">
          {citations.map((c) =>
            c.source_url ? (
              <a
                key={c.article_id}
                href={c.source_url}
                target="_blank"
                rel="noreferrer"
                className="link"
              >
                {c.title ?? c.article_id}
              </a>
            ) : (
              <span key={c.article_id}>{c.title ?? c.article_id}</span>
            ),
          )}
        </div>
      )}
      {response.limitations.length > 0 && <span className="disc">{response.limitations.join(' ')}</span>}
      {response.disclaimer && <span className="disc">{response.disclaimer}</span>}
    </div>
  );
}

export function Assistant() {
  usePageMeta(['Assistant']);
  const [params] = useSearchParams();
  const [threadId, setThreadId] = useState(() => sessionStorage.getItem(THREAD_KEY) ?? '');
  const [log, setLog] = useState<Array<{ q: string; a?: ChatResponse; err?: unknown }>>([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { if (box.current) box.current.scrollTop = box.current.scrollHeight; }, [log, busy]);
  useEffect(() => {
    if (!threadId || log.length) return;
    void api.chat.history(threadId).then((history) => {
      setLog(history.turns.reduce<Array<{ q: string; a?: ChatResponse }>>((items, turn) => {
        if (turn.role === 'user') items.push({ q: turn.message });
        else if (turn.response) {
          const last = items.at(-1);
          if (last) last.a = turn.response;
        }
        return items;
      }, []));
    }).catch(() => {
      sessionStorage.removeItem(THREAD_KEY);
      setThreadId('');
    });
  }, [threadId, log.length]);
  useEffect(() => {
    const alertId = params.get('alert');
    if (alertId && !log.length) void ask('Explain my latest alert', { alert_id: alertId });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const ask = async (question: string, context_hint?: Record<string, unknown>) => {
    setBusy(true); setLog((old) => [...old, { q: question }]);
    try {
      const answer = await api.chat.send({ message: question, thread_id: threadId || undefined, context_hint });
      setThreadId(answer.thread_id); sessionStorage.setItem(THREAD_KEY, answer.thread_id);
      setLog((old) => [...old.slice(0, -1), { q: question, a: answer }]);
    } catch (err) { setLog((old) => [...old.slice(0, -1), { q: question, err }]); }
    finally { setBusy(false); }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); if (text.trim()) { void ask(text.trim()); setText(''); } };
  const newChat = () => { sessionStorage.removeItem(THREAD_KEY); setThreadId(''); setLog([]); };

  return <>
    <PageHead eyebrow="FinMind Copilot" title="Assistant" lead="Ask naturally in Arabic or English about news, technical data, recommendations, and alerts." actions={<button className="btn" onClick={newChat}>New chat</button>} />
    <section className="card solid" style={{ display: 'flex', flexDirection: 'column', gap: 16, minHeight: 600 }}>
      <div className="chat" ref={box} style={{ flex: 1, maxHeight: 600 }}>
        {!log.length && <div className="msg">Ask about a stock, its news, an indicator, a recommendation, or an alert.</div>}
        {log.map((item, index) => <div key={index} style={{ display: 'contents' }}>
          <div className="msg me">{item.q}</div>
          {item.a && <CopilotCard response={item.a} />}
          {item.err !== undefined && <div className="msg"><b>Unavailable</b><br />{item.err instanceof ApiError ? item.err.message : item.err instanceof Error ? item.err.message : String(item.err)}</div>}
        </div>)}
        {busy && <Typing />}
      </div>
      <div className="chips">{['هل أشتري البنك التجاري الدولي؟', 'What is COMI’s RSI?', 'إيه آخر أخبار جهينة؟', 'اشرحلي بشكل مبسط'].map((q) => <button key={q} className="chip" disabled={busy} onClick={() => void ask(q)}>{q}</button>)}</div>
      <form className="composer" onSubmit={submit}><input className="input" value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask in Arabic or English" aria-label="Your question" maxLength={4000} /><button className="btn primary" disabled={busy}>Send</button></form>
    </section>
  </>;
}
