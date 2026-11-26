import Link from 'next/link';

export function Loading({ rows = 3, label = 'در حال بارگذاری…' }: { rows?: number; label?: string }) {
  return (
    <div className="stack" role="status" aria-live="polite">
      <span className="sr-only">{label}</span>
      {Array.from({ length: rows }).map((_, i) => <div key={i} className="vp-skel" style={{ height: i === 0 ? 32 : 64 }} />)}
    </div>
  );
}

export function Empty({ title, body, href, cta }: { title: string; body?: string; href?: string; cta?: string }) {
  return (
    <div className="vp-empty">
      <b>{title}</b>
      {body && <span>{body}</span>}
      {href && cta && <div><Link className="btn" href={href}>{cta}</Link></div>}
    </div>
  );
}
