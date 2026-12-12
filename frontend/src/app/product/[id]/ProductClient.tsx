'use client';
import { bk } from '@/lib/brand';
import { Fragment, useEffect, useRef, useState } from 'react';
import { useParams, useRouter } from 'next/navigation';
import Link from 'next/link';
import { api, ensureAccessToken } from '@/lib/api';
import { loginRequiredPath } from '@/lib/loginRequired';
import { t, formatToman } from '@/lib/i18n';
import { storefrontName, storefrontText } from '@/lib/display';
import { offerAvailability, stockView } from '@/lib/stock';
import { isPriceOnRequest, purchaseMode } from '@/lib/pricing';
import NotifyMe from '@/components/shop/NotifyMe';
import { useToast } from '@/context/ToastContext';
import { Skeleton } from '@/components/ui/Skeleton';
import Gallery from '@/components/ui/Gallery';
import { useCartUI } from '@/context/CartUIContext';
import ProductCard from '@/components/ui/ProductCard';
import StickyAtcBar from '@/components/shop/StickyAtcBar';
import FbtBundle from '@/components/shop/FbtBundle';
import SmartMirrorWidget from '@/components/shop/SmartMirrorWidget';
import { addRetailItem } from '@/lib/addRetailItem';
import Sku from '@/components/ui/Sku';
import type { MediaImage } from '@/lib/media';
import {VideoCards,type VideoCard} from '@/components/blog/CreatorVideos';
import ProductSections from '@/components/shop/ProductSections';
import ProductTastePlacements from '@/components/taste/ProductTastePlacements';
import ConsultCta from '@/components/shop/ConsultCta';
import BuyBox, { type PublicOffer } from '@/components/shop/BuyBox';
import { groupRows, specValue, type ArticleCard, type MiniProduct, type ProductContent, type SpecRow } from '@/lib/plan';
import WholesaleOffers from '@/components/shop/WholesaleOffers';
import { changeBuyMode, useBuyMode } from '@/lib/buyMode';
import { FEATURES } from '@/lib/features';
import { productOffer, safeJsonLd } from '@/lib/safe-jsonld.mjs';
import { placementOn, type TastePlacements } from '@/lib/tastePlacements';

type Product = {
  id: number; name_fa: string; description_fa: string; guide_fa?: string; specs_json: string;
  price_toman: number; has_wholesale?: boolean; seller_count?: number; price_on_request?: boolean; sku: string; image_path?: string | null;
  member_price_toman?: number | null;
  image_original_path?: string | null; images?: MediaImage[] | null; slug?: string | null;
  stock_status?: string; remaining?: number | null;
  product_type?: string;
  gallery_json?: string; avg_rating?: number; review_count?: number; subcategory_id?: number | null;
  content?: ProductContent; spec_rows?: SpecRow[]; product_type_label?: string;
  requires?: MiniProduct[]; articles?: ArticleCard[];
};
type Crumb = { cat?: { slug: string; name_fa: string }; sub?: { slug: string; name_fa: string } };
type Review = { id: number; user_name: string; rating: number; body_fa: string; created_at: string };

export default function ProductClient({
  initialProduct,
  initialVideos=[],
  initialRelated = [],
  initialReviews = [],
  initialError = '',
  trustBadges,
  tastePlacements,
}: {
  initialProduct: Product | null;
  initialVideos?:VideoCard[];
  initialRelated?: Product[];
  initialReviews?: Review[];
  initialError?: string;
  trustBadges?: { warranty?: boolean; fast_shipping?: boolean };
  tastePlacements?: TastePlacements;
}) {
  const params = useParams();
  const buyMode = useBuyMode();
  // URL may be /product/<slug> (#20); API calls always use the numeric id.
  const id = String(initialProduct?.id ?? params.id);
  const router = useRouter();
  const toast = useToast();
  const { flyFrom, setOpen } = useCartUI();
  const addBtn = useRef<HTMLDivElement>(null);
  const [p, setP] = useState<Product | null>(initialProduct);
  const [related, setRelated] = useState<Product[]>(initialRelated);
  const [reviews, setReviews] = useState<Review[]>(initialReviews);
  const [tab, setTab] = useState<'specs' | 'guide' | 'reviews'>(() => {
    const ip = initialProduct;
    let raw: Record<string, unknown> = {};
    try { raw = JSON.parse(ip?.specs_json || '{}'); } catch {}
    const any = (ip?.spec_rows || []).length > 0 || Object.keys(raw).some((k) => !k.startsWith('_'));
    return any ? 'specs' : (ip?.content?.installation || ip?.guide_fa) ? 'guide' : 'reviews';
  });
  const [err, setErr] = useState(initialError);
  const [busy, setBusy] = useState(false);
  const [rating, setRating] = useState(5);
  const [reviewBody, setReviewBody] = useState('');
  const [crumb, setCrumb] = useState<Crumb>({});
  // Phase 1: the seller (offer) chosen in the buy box; its price/stock win over the product's.
  const [offer, setOffer] = useState<PublicOffer | null>(null);
  const [memberPriceEligible, setMemberPriceEligible] = useState(false);
  const [earlyAccess, setEarlyAccess] = useState(false);
  const [clubAvailable, setClubAvailable] = useState(false);

  useEffect(() => {
    if (!FEATURES.club) return;
    let cancelled = false;
    api<{ enabled?: boolean }>('/club/plans', { auth: false })
      .then((result) => { if (!cancelled) setClubAvailable(result.enabled === true); })
      .catch(() => { if (!cancelled) setClubAvailable(false); });
    api<{ active: boolean; subscription?: { perks?: { type: string }[] } | null }>('/club/subscriptions/me')
      .then((result) => {
        const eligible = result.active === true && (result.subscription?.perks || []).some((perk) => perk.type === 'member_prices');
        if (!cancelled) setMemberPriceEligible(eligible);
      })
      .catch(() => { if (!cancelled) setMemberPriceEligible(false); });
    api<{ items?: { product_id: number; offer_id?: number | null }[] }>('/club/early-access')
      .then((result) => { if (!cancelled) setEarlyAccess((result.items || []).some((item) =>
        item.product_id === Number(id) && (item.offer_id == null || item.offer_id === offer?.id))); })
      .catch(() => { if (!cancelled) setEarlyAccess(false); });
    return () => { cancelled = true; };
  }, [id, offer?.id]);

  useEffect(() => {
    const sid = p?.subcategory_id;
    if (!sid) return;
    api<{ slug: string; name_fa: string; subcategories: { id: number; slug: string; name_fa: string; is_default?: boolean }[] }[]>('/catalog/categories', { auth: false })
      .then((cats) => {
        for (const c of cats || []) {
          const s = c.subcategories.find((x) => x.id === sid);
          if (s) { setCrumb({ cat: { slug: c.slug, name_fa: c.name_fa }, sub: s.is_default ? undefined : { slug: s.slug, name_fa: s.name_fa } }); return; }
        }
      })
      .catch(() => {});
  }, [p?.subcategory_id]);

  useEffect(() => {
    if (p) {
      try {
        const raw = localStorage.getItem(bk('recent_views')) || localStorage.getItem(bk('recent')) || '[]';
        const parsed = JSON.parse(raw);
        const ids: number[] = Array.isArray(parsed) && parsed[0] && typeof parsed[0] === 'object'
          ? parsed.map((x: any) => x.id)
          : parsed;
        const next = [{ id: p.id, ts: Date.now() }, ...ids.filter((x: number) => x !== p.id).map((x: number) => ({ id: x, ts: Date.now() }))].slice(0, 12);
        localStorage.setItem(bk('recent_views'), JSON.stringify(next));
        localStorage.setItem(bk('recent'), JSON.stringify(next.map((x) => x.id)));
      } catch {}
      api(`/catalog/products/${p.id}/view`, { method: 'POST', auth: false }).catch(() => {});
      return;
    }
    api<Product>(`/catalog/products/${id}`, { auth: false }).then((prod) => {
      setP(prod);
    }).catch((e) => setErr(e?.status === 404 ? 'این محصول پیدا نشد.' : String(e?.message || e)));
    api<Product[]>(`/catalog/products/${id}/related`, { auth: false }).then(setRelated).catch(() => {});
    api<Review[]>(`/catalog/products/${id}/reviews`, { auth: false }).then(setReviews).catch(() => {});
  }, [id, p]);

  async function add(selected: PublicOffer | null = offer) {
    setBusy(true);
    try {
      const authed = await addRetailItem(Number(id), selected?.id ?? null);
      flyFrom(addBtn.current);
      if (window.matchMedia('(max-width: 767px)').matches) router.push('/cart');
      else setOpen(true);
      toast.push(authed ? 'به سبد اضافه شد' : 'به سبد مهمان اضافه شد', 'ok');
    } catch (e: any) {
      toast.push(String(e.message || e), 'danger');
    } finally {
      setBusy(false);
    }
  }

  function addCompare() {
    const raw = localStorage.getItem(bk('compare')) || '[]';
    let arr: number[] = [];
    try { arr = JSON.parse(raw); } catch {}
    if (!arr.includes(Number(id))) arr.push(Number(id));
    arr = arr.slice(-4);
    localStorage.setItem(bk('compare'), JSON.stringify(arr));
    toast.push('به مقایسه اضافه شد', 'ok');
  }

  async function wish() {
    if (!(await ensureAccessToken())) { router.push(loginRequiredPath(`/product/${id}`, 'wishlist')); return; }
    await api('/orders/wishlist', { method: 'POST', body: JSON.stringify({ product_id: Number(id) }) });
    toast.push('به علاقه‌مندی اضافه شد', 'ok');
  }

  async function sendReview() {
    if (!(await ensureAccessToken())) { router.push(loginRequiredPath(`/product/${id}`, 'review')); return; }
    await api(`/catalog/products/${id}/reviews`, { method: 'POST', body: JSON.stringify({ rating, body_fa: reviewBody }) });
    toast.push('نظر شما ثبت شد و پس از تأیید نمایش داده می‌شود', 'ok');
    setReviewBody('');
  }

  if (err && !p) {
    return <div className="card" style={{ color: 'var(--color-danger)' }} role="alert">{err}</div>;
  }
  if (!p) {
    return (
      <div className="product-layout">
        <Skeleton style={{ aspectRatio: '4/3', width: '100%' }} />
        <div className="stack">
          <Skeleton style={{ height: 28, width: '60%' }} />
          <Skeleton style={{ height: 120, width: '100%' }} />
        </div>
      </div>
    );
  }

  let specs: Record<string, string> = {};
  try { specs = JSON.parse(p.specs_json || '{}'); } catch {}
  // Typed, grouped rows from the schema (empty values already dropped); legacy flat specs as fallback.
  const groups = groupRows(p.spec_rows || []);
  const legacy = Object.entries(specs).filter(([k, v]) => !k.startsWith('_') && String(v ?? '').trim() && typeof v !== 'object');
  const hasSpecs = groups.length > 0 || legacy.length > 0;
  const installation = p.content?.installation || p.guide_fa || '';
  let galleryExtra: string[] = [];
  try { galleryExtra = JSON.parse(p.gallery_json || '[]'); } catch {}
  const fromApi = (p.images || []).filter((im) => im && im.path);
  const gallery: MediaImage[] = fromApi.length
    ? fromApi
    : [p.image_path, ...galleryExtra.filter(Boolean)]
        .filter((v, i, a) => !!v && a.indexOf(v) === i)
        .map((path) => ({ path: path as string, original_path: p.image_original_path || (path as string) }));
  if (!gallery.length) gallery.push({ path: '/images/placeholders/product-demo.png?v=2' });
  const img = gallery[0].original_path || gallery[0].path;
  const isMirror = FEATURES.smartPlanner && /آینه|mirror/i.test(p.name_fa + p.sku + (p.description_fa || ''));
  const stock = stockView(p);
  const wholesaleOnly = FEATURES.wholesale && p.has_wholesale && p.price_toman == null && !p.seller_count;
  const regularPrice = offer?.price_toman ?? p.price_toman;
  const memberPrice = FEATURES.club && clubAvailable && (offer?.member_price_active !== false)
    ? (offer?.member_price_toman ?? p.member_price_toman ?? null) : null;
  const showMemberPrice = memberPrice != null && memberPrice > 0 && regularPrice != null && memberPrice < regularPrice;
  const displayedPrice = showMemberPrice && memberPriceEligible ? memberPrice! : regularPrice;

  const ld = {
    '@context': 'https://schema.org',
    '@type': 'Product',
    name: storefrontName(p.name_fa),
    sku: p.sku,
    image: img,
    offers: productOffer(isPriceOnRequest(p) || p.price_toman == null ? null : p.price_toman, offerAvailability(p)),
  };

  return (
    <div className="stack">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: safeJsonLd(ld) }} />
      <nav className="breadcrumb" aria-label="مسیر صفحه">
        <ol>
          <li><Link href="/">خانه</Link></li>
          <li><Link href="/shop">فروشگاه</Link></li>
          {crumb.cat && <li><Link href={`/category/${crumb.cat.slug}`}>{storefrontName(crumb.cat.name_fa)}</Link></li>}
          {crumb.cat && crumb.sub && <li><Link href={`/category/${crumb.cat.slug}/${crumb.sub.slug}`}>{storefrontName(crumb.sub.name_fa)}</Link></li>}
          <li><span aria-current="page" className="ellipsis" style={{ maxWidth: '16rem', display: 'inline-block' }}>{storefrontName(p.name_fa)}</span></li>
        </ol>
      </nav>
      <div className="product-layout">
        <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
          <Gallery images={gallery} alt={storefrontName(p.name_fa)} />
        </div>
        <div className="stack">
          <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
            <span className="badge"><Sku code={p.sku} /></span>
            {p.product_type_label && <span className="badge muted">{p.product_type_label}</span>}
            {trustBadges?.warranty === true && <span className="badge trust">گارانتی رسمی</span>}
            {trustBadges?.fast_shipping === true && <span className="badge trust">ارسال سریع</span>}
            {(p.avg_rating || 0) > 0 && <span className="badge">★ {p.avg_rating?.toFixed(1)} ({p.review_count})</span>}
          </div>
          <div className="row" style={{ flexWrap: 'wrap' }}>
            <h1 style={{ margin: 0 }}>{storefrontName(p.name_fa)}</h1>
            <button type="button" className="btn ghost sm" aria-label="افزودن به علاقه‌مندی‌ها" onClick={wish}>
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
                <path d="M12 20 4.3 12.5a5 5 0 0 1 7.7-6.3 5 5 0 0 1 7.7 6.3z" />
              </svg>
            </button>
            <button type="button" className="btn ghost sm" aria-label="افزودن به مقایسه" onClick={addCompare}>
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
                <path d="M3 8h17m-4-4 4 4-4 4M21 16H4m4-4-4 4 4 4" />
              </svg>
            </button>
          </div>
          {buyMode === 'wholesale' ? <WholesaleOffers productId={p.id} /> : wholesaleOnly ? (
            <div className="card stack">
              <p>این کالا فقط به‌صورت عمده فروخته می‌شود</p>
              <button className="btn" onClick={() => changeBuyMode('wholesale')}>رفتن به حالت عمده</button>
            </div>
          ) : <>
          <div className="price" style={{ fontSize: 'var(--text-2xl)' }}>
            {purchaseMode(p) === 'call' ? t.shop.call_for_price : <>
              {showMemberPrice && memberPriceEligible ? <><span className="muted" style={{ textDecoration: 'line-through', fontSize: 'var(--text-base)' }}>{formatToman(regularPrice!)} {t.shop.toman}</span>{' '}</> : null}
              {formatToman(displayedPrice)} {t.shop.toman}
            </>}
          </div>
          {showMemberPrice && !memberPriceEligible && <div className="card row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
            <span>✦ قیمت اعضا: {formatToman(memberPrice!)} {t.shop.toman}</span>
            <Link href="/club/plans">مشاهدهٔ اشتراک‌ها</Link>
          </div>}
          {earlyAccess && <span className="badge trust">دسترسی زودتر برای اعضای اشتراک</span>}
          <p className="muted" style={{ margin: 0 }}>{storefrontText(p.description_fa)}</p>
          {purchaseMode(p) !== 'call' && !offer && <div className={`badge stock ${stock.className}`}>{stock.label}</div>}
          <div className="row" style={{ flexWrap: 'wrap' }}>
            <div ref={addBtn} className="row">
            {purchaseMode(p) === 'call' ? (
              <>
                <Link className="btn lg" href="/consult">{t.shop.consult}</Link>
                <Link className="btn secondary" href="/support#contact">{t.shop.call_for_price}</Link>
              </>
            ) : (
              <button type="button" className="btn lg" onClick={() => void add()} disabled={busy || !(offer ? offer.in_stock : stock.inStock)}>{t.shop.add_to_cart}</button>
            )}
            </div>

          </div>
          {purchaseMode(p) !== 'call' && <BuyBox productId={p.id} onSelect={setOffer} onAdd={(row) => void add(row)} busy={busy} />}
          {purchaseMode(p) === 'oos' && !offer?.in_stock && <NotifyMe productId={Number(id)} />}
          </>}
        </div>
      </div>

      <ProductTastePlacements product={{ id: p.id, product_type: p.product_type }} placements={tastePlacements} />

      {isMirror && (
        <section className="stack">
          <h2 style={{ margin: 0 }}>پیش‌نمایش آینه هوشمند</h2>
          <SmartMirrorWidget />
          <Link href="/demo/smart-mirror" className="btn ghost sm">صفحه دموی کامل</Link>
        </section>
      )}

      <ProductSections
        videoSlot={<VideoCards videos={initialVideos}/>}
        content={p.content}
        requires={p.requires || []}
        articles={p.articles || []}
        showConsult={false}
        isFullHookah={p.product_type === 'complete-hookah' || (p.product_type === 'hookah' && String(specs.hookah_part || '').includes('قلیان کامل'))}
        showHookahBoxContents={FEATURES.hookahBuilder && placementOn(tastePlacements, 'hookah_box_contents')}
      />

      <div className="row product-tabs" role="tablist">
        {([['specs', 'مشخصات'], ['guide', 'راهنما'], ['reviews', 'نظرات']] as const)
          .filter(([k]) => (k === 'specs' ? hasSpecs : k === 'guide' ? !!installation : true))
          .map(([k, label]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} className={`chip ${tab === k ? 'active' : ''}`} onClick={() => setTab(k)}>{label}</button>
        ))}
      </div>
      {tab === 'specs' && hasSpecs && (
        <div className="card table-wrap">
          <table className="table">
            <tbody>
              {groups.length > 0
                ? groups.map((g) => (
                  <Fragment key={g.group}>
                    {groups.length > 1 && <tr><th colSpan={2} className="spec-group-title">{g.group}</th></tr>}
                    {g.rows.map((r) => <tr key={r.key}><th style={{ width: '40%' }}>{r.label}</th><td>{specValue(r)}</td></tr>)}
                  </Fragment>
                ))
                : legacy.map(([k, v]) => <tr key={k}><th style={{ width: '40%' }}>{k}</th><td>{String(v)}</td></tr>)}
            </tbody>
          </table>
        </div>
      )}
      {tab === 'guide' && installation && (
        <div className="card" style={{ whiteSpace: 'pre-wrap' }}>{installation}</div>
      )}
      {tab === 'reviews' && (
        <div className="stack">
          {reviews.map((r) => (
            <div key={r.id} className="card stack">
              <div className="row" style={{ justifyContent: 'space-between' }}>
                <strong>{r.user_name}</strong>
                <span>{'★'.repeat(r.rating)}</span>
              </div>
              <p style={{ margin: 0 }}>{r.body_fa}</p>
            </div>
          ))}
          {reviews.length === 0 && <p className="muted">هنوز نظری نیست.</p>}
          <div className="card stack">
            <strong>ثبت نظر</strong>
            <select className="input" aria-label="امتیاز شما" value={rating} onChange={(e) => setRating(Number(e.target.value))}>
              {[5,4,3,2,1].map((n) => <option key={n} value={n}>{n} ستاره</option>)}
            </select>
            <textarea className="input" aria-label="متن نظر" rows={3} value={reviewBody} onChange={(e) => setReviewBody(e.target.value)} placeholder="نظر شما…" />
            <button type="button" className="btn" onClick={sendReview}>ارسال</button>
          </div>
        </div>
      )}

      <ConsultCta />

      {buyMode === 'retail' && !wholesaleOnly && <div style={{ minHeight: 120 }}><FbtBundle productId={p.id} /></div>}

      {related.length > 0 && (
        <section className="stack related-section">
          <h2 style={{ margin: 0 }}>محصولات مرتبط</h2>
          <div className="related-row">
            {related.map((r) => <ProductCard key={r.id} p={r as any} variant="compact" />)}
          </div>
        </section>
      )}
      <RecentlyViewed exclude={p.id} />
      {buyMode === 'retail' && !wholesaleOnly && <StickyAtcBar
        visibleWhenRef={addBtn}
        price={displayedPrice}
        callForPrice={isPriceOnRequest(p)}
        disabled={purchaseMode(p) === 'call' || !(offer ? offer.in_stock : purchaseMode(p) === 'purchase')}
        busy={busy}
        onAdd={() => void add()}
        href={isPriceOnRequest(p) ? '/consult' : undefined}
        label={isPriceOnRequest(p) ? t.shop.consult : undefined}
      />}
    </div>
  );
}

function RecentlyViewed({ exclude }: { exclude: number }) {
  const [items, setItems] = useState<Product[]>([]);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    (async () => {
      try {
        const raw = localStorage.getItem(bk('recent_views')) || localStorage.getItem(bk('recent')) || '[]';
        const parsed = JSON.parse(raw);
        const ids: number[] = Array.isArray(parsed) && parsed[0] && typeof parsed[0] === 'object'
          ? parsed.map((x: any) => x.id)
          : parsed;
        const filtered = ids.filter((x) => x !== exclude).slice(0, 8);
        if (filtered.length) {
          const batch = await api<Product[]>(`/catalog/products/batch?ids=${filtered.join(',')}`, { auth: false });
          setItems(batch);
        }
      } catch {}
      finally { setReady(true); }
    })();
  }, [exclude]);
  if (!ready) return <div aria-hidden style={{ minHeight: 1 }} />;
  if (!items.length) return null;
  return (
    <section className="stack">
      <h2 style={{ margin: 0 }}>بازدیدهای اخیر</h2>
      <div className="grid grid-3">
        {items.map((r) => <ProductCard key={r.id} p={r as any} />)}
      </div>
    </section>
  );
}
