import Link from 'next/link';
import type { ReactNode } from 'react';

/**
 * Renders the catalog's already-sanitized inline HTML subset (b, i, a, br) as React elements.
 * No dangerouslySetInnerHTML: anything outside the subset is shown as plain text.
 */
const TOKEN = /<(\/?)(b|i|a|br)(\s+href="([^"]*)")?\s*\/?>/gi;

function safeHref(h: string): string {
  const v = h.replace(/&amp;/g, '&').trim();
  if (/^\/(?!\/)/.test(v) || /^https?:\/\//i.test(v) || /^(mailto|tel):/i.test(v)) return v;
  return '';
}

function decode(s: string): string {
  return s.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&');
}

type Node = { tag: 'root' | 'b' | 'i' | 'a'; href?: string; kids: (Node | string)[] };

function parse(html: string): Node {
  const root: Node = { tag: 'root', kids: [] };
  const stack: Node[] = [root];
  let last = 0;
  let m: RegExpExecArray | null;
  TOKEN.lastIndex = 0;
  while ((m = TOKEN.exec(html))) {
    if (m.index > last) stack[stack.length - 1].kids.push(decode(html.slice(last, m.index)));
    last = TOKEN.lastIndex;
    const closing = m[1] === '/';
    const tag = m[2].toLowerCase() as 'b' | 'i' | 'a' | 'br';
    if (tag === 'br') { stack[stack.length - 1].kids.push('\n'); continue; }
    if (closing) {
      const idx = stack.map((n) => n.tag).lastIndexOf(tag);
      if (idx > 0) stack.length = idx;
      continue;
    }
    const n: Node = { tag, kids: [], href: tag === 'a' ? safeHref(m[4] || '') : undefined };
    stack[stack.length - 1].kids.push(n);
    stack.push(n);
  }
  if (last < html.length) stack[stack.length - 1].kids.push(decode(html.slice(last)));
  return root;
}

function render(n: Node | string, key: number): ReactNode {
  if (typeof n === 'string') {
    if (!n.includes('\n')) return n;
    const parts = n.split('\n');
    return parts.map((p, i) => (i ? [<br key={`${key}-br-${i}`} />, p] : p));
  }
  const kids = n.kids.map((k, i) => render(k, i));
  if (n.tag === 'b') return <strong key={key}>{kids}</strong>;
  if (n.tag === 'i') return <em key={key}>{kids}</em>;
  if (n.tag === 'a') {
    if (!n.href) return <span key={key}>{kids}</span>;
    if (n.href.startsWith('/')) return <Link key={key} href={n.href}>{kids}</Link>;
    return <a key={key} href={n.href} target="_blank" rel="noopener noreferrer nofollow">{kids}</a>;
  }
  return <>{kids}</>;
}

export default function RichInline({ html }: { html: string }) {
  return <>{render(parse(String(html || '')), 0)}</>;
}
