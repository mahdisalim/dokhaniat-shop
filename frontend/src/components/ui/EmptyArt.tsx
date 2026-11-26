/**
 * Lightweight inline illustrations for empty states (theme tokens only, no raster images, so a
 * re-skin follows the active theme). Kinds: products (hookah), cart (bag), orders (box), wishlist.
 */
export type EmptyArtKind = 'products' | 'cart' | 'orders' | 'wishlist';

export default function EmptyArt({ kind = 'products', size = 168 }: { kind?: EmptyArtKind; size?: number }) {
  const ink = 'var(--text, #3d2817)';
  const gold = 'var(--color-gold, var(--cta, #c59949))';
  return (
    <svg width={size} height={size} viewBox="0 0 160 160" role="img" aria-hidden="true" focusable="false" className="empty-art">
      <circle cx="80" cy="80" r="74" fill="var(--primary-soft, #f7efe2)" />
      <circle cx="80" cy="80" r="74" fill="none" stroke="var(--color-border, #e4d8c4)" strokeWidth="2" />
      {kind === 'products' && (
        <g fill="none" stroke={ink} strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round">
          <path d="M70 40h20l-3 9h-14z" fill={gold} stroke={ink} />
          <path d="M80 49v26" />
          <path d="M72 62h16" />
          <path d="M80 75c-16 4-22 14-22 24 0 13 10 22 22 22s22-9 22-22c0-10-6-20-22-24z" fill="var(--bg-elevated, #fffbf3)" />
          <path d="M60 104c6 4 13 6 20 6s14-2 20-6" stroke={gold} />
          <path d="M98 88c10-2 18 2 22 10 3 6 8 8 12 6" />
          <circle cx="133" cy="103" r="3" fill={gold} stroke="none" />
          <path d="M66 33c-3-5 1-8 0-12M80 31c-3-5 1-9 0-14M94 33c-3-5 1-8 0-12" stroke={gold} strokeWidth="2.5" opacity=".8" />
        </g>
      )}
      {kind === 'cart' && (
        <g fill="none" stroke={ink} strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round">
          <path d="M50 62h60l-6 56H56z" fill="var(--bg-elevated, #fffbf3)" />
          <path d="M66 62v-8a14 14 0 0 1 28 0v8" />
          <path d="M62 84h36" stroke={gold} />
        </g>
      )}
      {kind === 'orders' && (
        <g fill="none" stroke={ink} strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round">
          <path d="M44 62l36-16 36 16v40l-36 16-36-16z" fill="var(--bg-elevated, #fffbf3)" />
          <path d="M44 62l36 16 36-16M80 78v40" />
          <path d="M62 54l36 16" stroke={gold} />
        </g>
      )}
      {kind === 'wishlist' && (
        <g fill="none" stroke={ink} strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round">
          <path d="M80 116s-34-20-34-44a18 18 0 0 1 34-8 18 18 0 0 1 34 8c0 24-34 44-34 44z" fill="var(--bg-elevated, #fffbf3)" />
          <path d="M64 70a8 8 0 0 1 8-8" stroke={gold} />
        </g>
      )}
    </svg>
  );
}
