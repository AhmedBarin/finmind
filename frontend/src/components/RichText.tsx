import type { CSSProperties, ReactNode } from 'react';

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
    // A marker left without its pair is noise, not content.
    return part.replaceAll('**', '');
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

/** One line of model text (a fact or bullet): bold and links, no blocks. */
export const RichLine = ({ text }: { text: string }) => <span>{renderInline(text)}</span>;

/** Model text with its light markdown shown as bold, bullets, headings and links. */
export function RichText({ text, className = '', style }: { text: string; className?: string; style?: CSSProperties }) {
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

  return <div className={className ? `msg-rich ${className}` : 'msg-rich'} style={style}>{blocks}</div>;
}
