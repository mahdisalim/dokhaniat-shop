import Link from 'next/link';
import EmptyArt, { type EmptyArtKind } from '@/components/ui/EmptyArt';

/** Intentional empty state: themed inline illustration, title, hint, optional actions. */
export default function EmptyState({
  art = 'products', title, body, actionHref, actionLabel, secondaryHref, secondaryLabel,
}: {
  art?: EmptyArtKind; title: string; body: string; actionHref?: string; actionLabel?: string;
  secondaryHref?: string; secondaryLabel?: string;
}) {
  return (
    <div className="empty-state card fade-up" role="status">
      <EmptyArt kind={art} />
      <div className="stack" style={{ gap: '0.35rem', maxWidth: '34rem' }}>
        <h2 style={{ margin: 0 }}>{title}</h2>
        <p className="muted" style={{ margin: 0 }}>{body}</p>
      </div>
      {(actionHref || secondaryHref) && (
        <div className="row" style={{ justifyContent: 'center' }}>
          {actionHref && actionLabel && <Link className="btn" href={actionHref}>{actionLabel}</Link>}
          {secondaryHref && secondaryLabel && <Link className="btn secondary" href={secondaryHref}>{secondaryLabel}</Link>}
        </div>
      )}
    </div>
  );
}
