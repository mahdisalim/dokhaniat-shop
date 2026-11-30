'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { createPortal } from 'react-dom';
import { formatToman, t } from '@/lib/i18n';

export default function StickyAtcBar({
  visibleWhenRef,
  price,
  disabled,
  busy,
  onAdd,
  label = 'افزودن به سبد',
  callForPrice = false,
  href,
}: {
  visibleWhenRef: React.RefObject<HTMLElement | null>;
  price: number;
  disabled?: boolean;
  busy?: boolean;
  onAdd: () => void;
  label?: string;
  callForPrice?: boolean;
  href?: string;
}) {
  const [show, setShow] = useState(false);
  useEffect(() => {
    const el = visibleWhenRef.current;
    if (!el || typeof IntersectionObserver === 'undefined') return;
    const io = new IntersectionObserver(([e]) => setShow(!e.isIntersecting), { threshold: 0.15 });
    io.observe(el);
    return () => io.disconnect();
  }, [visibleWhenRef]);
  if (!show) return null;
  return createPortal(
    <div className="sticky-atc-bar" role="region" aria-label={callForPrice ? t.shop.call_for_price : "افزودن سریع به سبد"}>
      <strong>{callForPrice ? t.shop.call_for_price : formatToman(price)}</strong>
      {callForPrice && href ? (
        <Link className="btn" href={href}>{label || t.shop.consult}</Link>
      ) : (
        <button type="button" className="btn" disabled={disabled || busy} onClick={onAdd}>{label}</button>
      )}
    </div>, document.body,
  );
}
