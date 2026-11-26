import Link from 'next/link';

export default function EmptyState({
  image, title, body, actionHref, actionLabel,
}: {
  image: string; title: string; body: string; actionHref?: string; actionLabel?: string;
}) {
  return (
    <div className="empty-state card fade-up">
      <img src={image} alt="" width={280} height={210} loading="lazy" />
      <div>
        <h2 style={{ margin: '0 0 0.35rem' }}>{title}</h2>
        <p className="muted" style={{ margin: 0 }}>{body}</p>
      </div>
      {actionHref && actionLabel && <Link className="btn" href={actionHref}>{actionLabel}</Link>}
    </div>
  );
}
