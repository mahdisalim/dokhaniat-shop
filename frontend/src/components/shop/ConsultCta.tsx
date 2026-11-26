import { BRAND } from '@/lib/brand';
import Link from 'next/link';

/** One consult call-to-action card used by product, article, kit and builder pages (existing card + btn tokens). */
export default function ConsultCta({
  title = 'برای انتخاب دقیق مشاوره بگیرید',
  text = `کارشناسان ${BRAND.name} بر اساس فضاها و نیازهای شما تجهیزات و زیرساخت لازم را مشخص می‌کنند.`,
  label = 'درخواست مشاوره',
  href = '/consult',
}: { title?: string; text?: string; label?: string; href?: string }) {
  return (
    <section className="card stack consult-cta" aria-label={title}>
      <h2 style={{ margin: 0, fontSize: 'var(--text-lg)' }}>{title}</h2>
      {text && <p className="muted" style={{ margin: 0 }}>{text}</p>}
      <div className="row"><Link className="btn" href={href}>{label}</Link></div>
    </section>
  );
}
