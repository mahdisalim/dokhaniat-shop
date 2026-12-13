import type { Metadata } from 'next';
import Link from 'next/link';
import { cookies } from 'next/headers';
import { FEATURES } from '@/lib/features';
import WholesaleVendor from '@/components/shop/WholesaleVendor';
import SellerRating, { RatingVendor } from '@/components/shop/SellerRating';
import PlatformStoreMark from '@/components/shop/PlatformStoreMark';
import { notFound } from 'next/navigation';
import { fetchJson } from '@/lib/server-catalog';
import ProductCard, { type ProductCardData } from '@/components/ui/ProductCard';
import { MODE_FA, bandsText, etaText, type WeightBand } from '@/lib/delivery';
import { formatToman } from '@/lib/i18n';

type ModeTerms = { label_fa?: string; description_fa?: string; terms_fa?: string; handling_days?: number | null; rate_toman?: number | null;
  free_over_toman?: number | null; eta_days_min?: number | null; eta_days_max?: number | null; address?: string; hours_fa?: string; map_url?: string;
  origin_city?: string; methods?: ShipMethodPub[] };
type ShipMethodPub = { id: string; name_fa: string; pricing: 'flat' | 'weight'; flat_toman: number | null; bands: WeightBand[];
  free_over_toman: number | null; eta_days_min: number | null; eta_days_max: number | null; coverage: 'vendor_city' | 'nationwide' };

type VendorPage = {
  vendor: RatingVendor & { has_wholesale?: boolean; is_platform_store?: boolean; kind: string; fulfillment_modes: string[]; returns_policy_fa: string; city?: string; pickup_address?: string; logo_url?: string | null; delivery?: Record<string, ModeTerms> };
  products: (ProductCardData & { offer_id: number; in_stock: boolean })[];
};

export const dynamic = 'force-dynamic';

export async function generateMetadata(props: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const params = await props.params;
  const data = await fetchJson<VendorPage>(`/vendors/${encodeURIComponent(params.slug)}/products`);
  return data ? { title: `فروشگاه ${data.vendor.name_fa}`, alternates: { canonical: `/vendors/${params.slug}` } } : { title: 'فروشنده پیدا نشد' };
}

/** Public vendor page: name, logo, city and the vendor's active offers (only approved vendors with valid licences). */
export default async function VendorPublicPage(props: { params: Promise<{ slug: string }> }) {
  const params = await props.params;
  const cookieStore = await cookies();
  const wholesale = FEATURES.wholesale && cookieStore.get('buy_mode')?.value === 'wholesale';
  const channel = wholesale ? 'wholesale' : 'retail';
  const data = await fetchJson<VendorPage>(`/vendors/${encodeURIComponent(params.slug)}/products?channel=${channel}`);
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
          {v.is_platform_store && <PlatformStoreMark />}
        </div>
        <SellerRating vendor={v} />
        <div className="row" style={{ gap: 8 }}>
          {v.city && <span className="badge muted">{v.city}</span>}
          {v.fulfillment_modes.map((m) => <span key={m} className="badge">{MODE_FA[m] || m}</span>)}
        </div>
        {v.fulfillment_modes.includes('in_person_pickup') && v.pickup_address && <p className="muted" style={{ margin: 0 }}>محل تحویل حضوری: {v.pickup_address}</p>}
        {v.returns_policy_fa && <p className="muted" style={{ margin: 0 }}>{v.returns_policy_fa}</p>}
        {v.delivery && Object.keys(v.delivery).length ? (
          <details className="dlv-more">
            <summary>روش‌ها و شرایط تحویل این فروشنده</summary>
            <div className="stack" style={{ gap: 10 }}>
              {Object.entries(v.delivery).map(([m, d]) => (
                <div key={m} className="ret-card">
                  <strong>{d.label_fa || MODE_FA[m] || m}</strong>
                  {m === 'vendor_direct' && d.methods?.length ? (
                    <ul className="dlv-methods">
                      {d.methods.map((sm) => (
                        <li key={sm.id}>
                          <b>{sm.name_fa}</b>
                          <span className="muted">{sm.coverage === 'vendor_city' ? `فقط داخل ${d.origin_city || v.city || 'شهر فروشنده'}` : 'سراسر کشور'}{etaText(sm.eta_days_min, sm.eta_days_max) ? ` — ${etaText(sm.eta_days_min, sm.eta_days_max)}` : ''}</span>
                          <span className="muted">{sm.pricing === 'weight' ? `بر اساس وزن بسته — ${bandsText(sm.bands)}` : sm.flat_toman ? `${formatToman(sm.flat_toman)} تومان برای هر سفارش` : 'رایگان'}
                            {sm.free_over_toman != null ? ` — رایگان برای خرید بالای ${formatToman(sm.free_over_toman)} تومان` : ''}</span>
                        </li>
                      ))}
                    </ul>
                  ) : null}
                  {m !== 'vendor_direct' && etaText(d.eta_days_min, d.eta_days_max) ? <div className="muted">{etaText(d.eta_days_min, d.eta_days_max)}</div> : null}
                  {m === 'in_person_pickup' && d.hours_fa ? <div className="muted">ساعت تحویل: {d.hours_fa}</div> : null}
                  {m === 'platform_fulfilment' ? <div className="muted">همراه بقیهٔ سفارش شما یکجا توسط فروشگاه ارسال می‌شود.</div> : null}
                  {d.description_fa ? <p className="dlv-text">{d.description_fa}</p> : null}
                  {d.terms_fa ? <p className="dlv-text">{d.terms_fa}</p> : null}
                </div>
              ))}
            </div>
          </details>
        ) : null}
      </section>
      {FEATURES.wholesale && v.has_wholesale && <WholesaleVendor vendorId={v.id}
        onlyWholesale={!wholesale && !data.products.length} inWholesale={wholesale} />}
      <h2 style={{ margin: 0 }}>کالاهای این فروشنده ({data.products.length.toLocaleString('fa-IR')})</h2>
      {data.products.length === 0 ? v.has_wholesale && !wholesale ? null : <p className="muted">این فروشنده هنوز کالای فعالی ندارد.</p> : (
        <div className="grid grid-3">
          {data.products.map((p) => <ProductCard key={p.offer_id} p={p} channel={channel} />)}
        </div>
      )}
    </div>
  );
}
