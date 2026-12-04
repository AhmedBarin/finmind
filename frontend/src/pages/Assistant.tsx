import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ApiError } from '../api/client';
import { api } from '../api/endpoints';
import type { ChatResponse } from '../api/types';
import { usePageMeta } from '../components/Layout';
import { DecisionPill, PageHead, Typing } from '../components/ui';
import { confidenceText, limitationText } from '../lib/domain';
import { isArabic, symbolOf } from '../lib/format';
import { currentLocale, t } from '../lib/i18n';

const THREAD_KEY = 'finmind-copilot-thread';

const INLINE_TOKEN_RE = /(\*\*[^*]+\*\*|\*[^*]+\*|\[[^\]]+\]\(https?:\/\/[^)\s]+\)|<https?:\/\/[^>\s]+>|https?:\/\/[^\s)<>]+)/g;

function renderInline(text: string): ReactNode[] {
  const parts = text.split(INLINE_TOKEN_RE);
  return parts.filter(Boolean).map((part, i) => {
    const mdLink = part.match(/^\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)$/);
    if (mdLink) {
      return (
        <a key={i} href={mdLink[2]} target="_blank" rel="noreferrer" className="msg-link">
          {mdLink[1]}
        </a>
      );
    }
    const angleUrl = part.match(/^<(https?:\/\/[^>\s]+)>$/);
    if (angleUrl?.[1]) {
      let host = angleUrl[1];
      try { host = new URL(angleUrl[1]).hostname.replace(/^www\./, ''); } catch { /* keep full */ }
      return (
        <a key={i} href={angleUrl[1]} target="_blank" rel="noreferrer" className="msg-link">
          {host}
        </a>
      );
    }
    if (/^https?:\/\//.test(part)) {
      const clean = part.replace(/[.,;:!?]+$/, '');
      let host = clean;
      try { host = new URL(clean).hostname.replace(/^www\./, ''); } catch { /* keep full */ }
      return (
        <a key={i} href={clean} target="_blank" rel="noreferrer" className="msg-link">
          {host}
        </a>
      );
    }
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={i}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
      return <strong key={i}>{part.slice(1, -1)}</strong>;
    }
    return part;
  });
}

function normalizeTableLines(raw: string): string[] {
  return raw
    .split('\n')
    .filter((line) => !/^\s*\|?\s*[:-]{2,}\s*(\|\s*[:-]{2,}\s*)+\|?\s*$/.test(line))
    .map((line) => {
      if (line.includes('|')) {
        const cells = line.split('|').map((c) => c.trim()).filter(Boolean);
        if (cells.length >= 3) {
          // Skip markdown table header rows like "التاريخ | عنوان الخبر | المصدر"
          if (/^(التاريخ|date)$/i.test((cells[0] ?? '').replace(/[*_]/g, '').trim())) return '';
          return `- ${cells.join(' — ')}`;
        }
      }
      return line;
    });
}

function RichMessage({ text }: { text: string }) {
  const lines = normalizeTableLines(text);
  const blocks: ReactNode[] = [];
  let bullets: string[] = [];
  let para: string[] = [];

  const flushPara = () => {
    if (!para.length) return;
    const joined = para.join(' ').trim();
    if (joined) blocks.push(<p key={`p-${blocks.length}`}>{renderInline(joined)}</p>);
    para = [];
  };
  const flushBullets = () => {
    if (!bullets.length) return;
    blocks.push(
      <ul key={`u-${blocks.length}`}>
        {bullets.map((b, idx) => (
          <li key={idx}>{renderInline(b)}</li>
        ))}
      </ul>,
    );
    bullets = [];
  };

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line) {
      flushPara();
      flushBullets();
      continue;
    }
    const heading = line.match(/^#{1,4}\s+(.+)$/);
    if (heading?.[1]) {
      flushPara();
      flushBullets();
      blocks.push(<h4 key={`h-${blocks.length}`}>{renderInline(heading[1])}</h4>);
      continue;
    }
    const bullet = line.match(/^(?:[-•*]|\d+\.)\s+(.+)$/);
    if (bullet?.[1]) {
      flushPara();
      bullets.push(bullet[1]);
      continue;
    }
    flushBullets();
    para.push(line);
  }
  flushPara();
  flushBullets();

  return <div className="msg-rich">{blocks}</div>;
}

function CopilotCard({ response }: { response: ChatResponse }) {
  const replyText = response.reply.trim();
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
      <RichMessage text={replyText} />
      {rec?.decision && (
        <div className="cites">
          <DecisionPill decision={rec.decision} />
          {rec.confidence && <span>{confidenceText(rec.confidence)}</span>}
          {recSym && (
            <Link className="link" to={`/recommendations/stock/${recSym}`}>
              {t('Open {sym} record', { sym: recSym })}
            </Link>
          )}
        </div>
      )}
      {facts.length > 0 && (
        <div className="cites">
          {facts.slice(0, 6).map((f) => (
            <span key={`${f.label}-${f.value}`} dir="auto">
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
              >
                ↗ {c.title ?? c.article_id}
              </a>
            ) : (
              <span key={c.article_id}>{c.title ?? c.article_id}</span>
            ),
          )}
        </div>
      )}
      {response.limitations.length > 0 && <span className="disc" dir="auto">{response.limitations.map(limitationText).join(' ')}</span>}
      {response.disclaimer && <span className="disc" dir="auto">{response.disclaimer}</span>}
    </div>
  );
}

export function Assistant() {
  usePageMeta(['Assistant']);
  const [params] = useSearchParams();
  // An alert link starts its own conversation. Resuming the stored thread at
  // the same time let the loaded history replace the pending alert question,
  // and the answer then overwrote the old thread's last message.
  const [threadId, setThreadId] = useState(() => (params.get('alert') ? '' : sessionStorage.getItem(THREAD_KEY) ?? ''));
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
    if (alertId && !log.length) void ask(t('Explain this alert'), { alert_id: alertId });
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
    <PageHead eyebrow={t('FinMind Copilot')} title={t('Assistant')} lead={t('Ask naturally in Arabic or English about news, technical data, recommendations, and alerts.')} actions={<button className="btn" onClick={newChat}>{t('New chat')}</button>} />
    <section className="card solid" style={{ display: 'flex', flexDirection: 'column', gap: 16, minHeight: 600 }}>
      <div className="chat" ref={box} style={{ flex: 1, maxHeight: 600 }}>
        {!log.length && <div className="msg">{t('Ask about a stock, its news, an indicator, a recommendation, or an alert.')}</div>}
        {log.map((item, index) => <div key={index} style={{ display: 'contents' }}>
          <div className="msg me" dir="auto">{item.q}</div>
          {item.a && <CopilotCard response={item.a} />}
          {item.err !== undefined && <div className="msg"><b>{t('Unavailable')}</b><br />{item.err instanceof ApiError ? item.err.message : item.err instanceof Error ? item.err.message : String(item.err)}</div>}
        </div>)}
        {busy && <Typing />}
      </div>
      <div className="chips">{['هل أشتري البنك التجاري الدولي؟', currentLocale() === 'ar' ? 'كام مؤشر RSI لسهم COMI؟' : 'What is COMI’s RSI?', 'إيه آخر أخبار جهينة؟', 'اشرحلي بشكل مبسط'].map((q) => <button key={q} className="chip" disabled={busy} onClick={() => void ask(q)}>{q}</button>)}</div>
      <form className="composer" onSubmit={submit}><input className="input" value={text} onChange={(e) => setText(e.target.value)} placeholder={t('Ask in Arabic or English')} aria-label={t('Your question')} dir="auto" maxLength={4000} /><button className="btn primary" disabled={busy}>{t('Send')}</button></form>
    </section>
  </>;
}
