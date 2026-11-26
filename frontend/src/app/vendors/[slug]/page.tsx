import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import { fetchJson } from '@/lib/server-catalog';
import ProductCard, { type ProductCardData } from '@/components/ui/ProductCard';

type VendorPage = {
  vendor: { id: number; slug: string; name_fa: string; kind: string; fulfillment_modes: string[]; returns_policy_fa: string; city?: string; pickup_address?: string; logo_url?: string | null };
  products: (ProductCardData & { offer_id: number; in_stock: boolean })[];
};
const MODE_FA: Record<string, string> = { platform_shipping: 'ارسال از انبار مرکزی', vendor_shipping: 'ارسال توسط فروشنده', in_person_pickup: 'تحویل حضوری' };

export const dynamic = 'force-dynamic';

export async function generateMetadata({ params }: { params: { slug: string } }): Promise<Metadata> {
  const data = await fetchJson<VendorPage>(`/vendors/${encodeURIComponent(params.slug)}/products`);
  return data ? { title: `فروشگاه ${data.vendor.name_fa}`, alternates: { canonical: `/vendors/${params.slug}` } } : { title: 'فروشنده پیدا نشد' };
}

/** Public vendor page: name, logo, city and the vendor's active offers (only approved vendors with valid licences). */
export default async function VendorPublicPage({ params }: { params: { slug: string } }) {
  const data = await fetchJson<VendorPage>(`/vendors/${encodeURIComponent(params.slug)}/products`);
  if (!data) notFound();
  const v = data.vendor;
  return (
    <div className="stack">
      <nav className="breadcrumb" aria-label="مسیر صفحه">
        <ol><li><Link href="/">خانه</Link></li><li><Link href="/shop">فروشگاه</Link></li><li><span aria-current="page">{v.name_fa}</span></li></ol>
      </nav>
      <section className="card stack">
        <div className="row" style={{ gap: 12, flexWrap: 'nowrap' }}>
          {v.logo_url && <img src={v.logo_url} alt={`لوگوی ${v.name_fa}`} width={64} height={64} className="vendor-logo" />}
          <h1 style={{ margin: 0 }}>{v.name_fa}</h1>
        </div>
        <div className="row" style={{ gap: 8 }}>
          {v.city && <span className="badge muted">{v.city}</span>}
          {v.fulfillment_modes.map((m) => <span key={m} className="badge">{MODE_FA[m] || m}</span>)}
        </div>
        {v.fulfillment_modes.includes('in_person_pickup') && v.pickup_address && <p className="muted" style={{ margin: 0 }}>محل تحویل حضوری: {v.pickup_address}</p>}
        {v.returns_policy_fa && <p className="muted" style={{ margin: 0 }}>{v.returns_policy_fa}</p>}
      </section>
      <h2 style={{ margin: 0 }}>کالاهای این فروشنده ({data.products.length.toLocaleString('fa-IR')})</h2>
      {data.products.length === 0 ? <p className="muted">این فروشنده هنوز کالای فعالی ندارد.</p> : (
        <div className="grid grid-3">
          {data.products.map((p) => <ProductCard key={p.offer_id} p={p} />)}
        </div>
      )}
    </div>
  );
}
