export function Skeleton({ className = '', style }: { className?: string; style?: React.CSSProperties }) {
  return <div className={`skeleton ${className}`} style={style} aria-hidden />;
}

export function ProductCardSkeleton() {
  return (
    <div className="card stack">
      <Skeleton style={{ aspectRatio: '4/3', width: '100%' }} />
      <Skeleton style={{ height: 18, width: '70%' }} />
      <Skeleton style={{ height: 14, width: '40%' }} />
      <Skeleton style={{ height: 36, width: '100%' }} />
    </div>
  );
}
