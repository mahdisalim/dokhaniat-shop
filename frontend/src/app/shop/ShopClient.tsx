'use client';
import { changeBuyMode, getMode, useBuyMode, type BuyMode } from '@/lib/buyMode';
import { FEATURES } from '@/lib/features';
import { Suspense, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { api } from '@/lib/api';
import { guestHeaders } from '@/lib/guest';
import { recommendedProductIds, sortByTasteOrder } from '@/lib/tasteSort.mjs';
import { t } from '@/lib/i18n';
import ProductCard, { ProductCardData } from '@/components/ui/ProductCard';
import { ProductCardSkeleton } from '@/components/ui/Skeleton';
import EmptyState from '@/components/ui/EmptyState';
import SectionIcon from '@/components/sections/SectionIcon';
import { consultHref, visibleSubs } from '@/lib/sections';
import { storefrontName, storefrontText, toFaDigits } from '@/lib/display';
import '@/styles/home.css';
import '@/styles/sections.css';

type Sub = { id: number; name_fa: string; slug: string; is_default?: boolean; tagline_fa?: string };
type Cat = {
  id: number; name_fa: string; slug: string; subcategories: Sub[]; icon?: string;
  image_path?: string | null; description_fa?: string | null; tagline_fa?: string; consult_type?: string;
};

const SORTS = [
  { v: 'newest', l: 'جدیدترین' },
  { v: 'price_asc', l: 'ارزان‌ترین' },
  { v: 'price_desc', l: 'گران‌ترین' },
  { v: 'rating', l: 'بیشترین امتیاز' },
  { v: 'popular', l: 'پربازدیدترین' },
  { v: 'taste', l: 'مناسب شما' },
];

export type ShopCat = Cat;
export type ShopInitial = { cats: Cat[]; products: ProductCardData[] | null; key: string; mode: BuyMode };

type State = { cat: string; sub: string; q: string; sort: string; inStock: boolean; type: string; productIds: string; spec: Record<string, string[]> };
type FacetOpt = { value: string; label_fa: string; count: number };
type Facet = { key: string; label_fa: string; kind?: string; unit?: string; range?: { min: number | null; max: number | null } | null; options: FacetOpt[] };
type Facets = { types: { key: string; label_fa: string; count: number }[]; facets: Facet[]; schema_scoped?: boolean };
type TasteDimension = { items?: { id: number }[] };
type TasteRecommendation = {
  recommendations?: {
    by_dimension?: TasteDimension[];
    by_type?: { by_dimension?: TasteDimension[] }[];
  };
};

function toggle(list: string[], v: string): string[] {
  return list.includes(v) ? list.filter((x) => x !== v) : [...list, v];
}

/** Typed-schema filters: product type + every filterable field with 2+ values here (empty groups hidden). */
function FacetFilters({ facets, st, update }: { facets: Facets | null; st: State; update: (p: Partial<State>) => void }) {
  if (!facets) return null;
  const types = st.type ? st.type.split(',') : [];
  return (
    <>
      {facets.types.length > 1 && (
        <fieldset className="filter-group">
          <legend className="label">نوع کالا</legend>
          <div className="filter-options">
            {facets.types.map((x) => (
              <button key={x.key} type="button" className={`chip ${types.includes(x.key) ? 'active' : ''}`} aria-pressed={types.includes(x.key)}
                onClick={() => update({ type: toggle(types, x.key).join(','), spec: {} })}>
                {x.label_fa} <span className="muted">({toFaDigits(x.count)})</span>
              </button>
            ))}
          </div>
        </fieldset>
      )}
      {facets.facets.map((f) => {
        const cur = st.spec[f.key] || [];
        if (f.kind === 'number') return <RangeFacet key={f.key} f={f} cur={cur} onChange={(v) => update({ spec: { ...st.spec, [f.key]: v } })} />;
        return (
          <fieldset key={f.key} className="filter-group">
            <legend className="label">{f.label_fa}{f.unit ? ` (${f.unit})` : ''}</legend>
            {f.options.length ? (
              <div className="filter-options">
                {f.options.map((o) => (
                  <button key={o.value} type="button" className={`chip ${cur.includes(o.value) ? 'active' : ''} ${o.count ? '' : 'chip-empty'}`} aria-pressed={cur.includes(o.value)}
                    onClick={() => update({ spec: { ...st.spec, [f.key]: toggle(cur, o.value) } })}>
                    {o.label_fa} <span className="muted">({toFaDigits(o.count)})</span>
                  </button>
                ))}
              </div>
            ) : (
              <p className="muted filter-none">با اضافه شدن کالا، گزینه‌ها اینجا نمایش داده می‌شوند.</p>
            )}
          </fieldset>
        );
      })}
    </>
  );
}

/** Number facet: min–max inputs, sent as spec.<key>=min..max */
function RangeFacet({ f, cur, onChange }: { f: Facet; cur: string[]; onChange: (v: string[]) => void }) {
  const [lo0, hi0] = (cur.find((x) => x.includes('..')) || '..').split('..');
  const [lo, setLo] = useState(lo0);
  const [hi, setHi] = useState(hi0);
  useEffect(() => { setLo(lo0); setHi(hi0); }, [lo0, hi0]);
  const apply = () => onChange(lo || hi ? [`${lo}..${hi}`] : []);
  const ph = (v: number | null | undefined, d: string) => (v === null || v === undefined ? d : toFaDigits(String(v)));
  return (
    <fieldset className="filter-group">
      <legend className="label">{f.label_fa}{f.unit ? ` (${f.unit})` : ''}</legend>
      <div className="filter-range">
        <input className="input" inputMode="numeric" aria-label={`حداقل ${f.label_fa}`} placeholder={`از ${ph(f.range?.min, '')}`} value={lo}
          onChange={(e) => setLo(e.target.value.replace(/[^\d.]/g, ''))} onBlur={apply} onKeyDown={(e) => { if (e.key === 'Enter') apply(); }} />
        <span aria-hidden>تا</span>
        <input className="input" inputMode="numeric" aria-label={`حداکثر ${f.label_fa}`} placeholder={`${ph(f.range?.max, '')}`} value={hi}
          onChange={(e) => setHi(e.target.value.replace(/[^\d.]/g, ''))} onBlur={apply} onKeyDown={(e) => { if (e.key === 'Enter') apply(); }} />
      </div>
    </fieldset>
  );
}

function Filters({
  cats, st, update, onClose, count, facets, tasteSortAvailable, buyMode, selectBuyMode,
}: { cats: Cat[]; st: State; update: (p: Partial<State>) => void; onClose?: () => void; count: number; facets: Facets | null; tasteSortAvailable: boolean; buyMode: BuyMode; selectBuyMode: (mode: BuyMode) => void }) {
  const subs = visibleSubs(cats.find((c) => c.slug === st.cat)?.subcategories);
  const [qLocal, setQLocal] = useState(st.q);
  useEffect(() => { setQLocal(st.q); }, [st.q]);
  useEffect(() => {
    const h = setTimeout(() => { if (qLocal !== st.q) update({ q: qLocal }); }, 300);
    return () => clearTimeout(h);
  }, [qLocal]); // eslint-disable-line react-hooks/exhaustive-deps
  const idp = onClose ? 'm' : 'd';
  return (
    <div className="stack shop-filters">
      {FEATURES.wholesale && <fieldset className="filter-group">
        <legend className="label">نوع خرید</legend>
        <div className="filter-options" role="group" aria-label="نوع خرید">
          <button type="button" className={`chip ${buyMode === 'retail' ? 'active' : ''}`} aria-pressed={buyMode === 'retail'} onClick={() => selectBuyMode('retail')}>خرده</button>
          <button type="button" className={`chip ${buyMode === 'wholesale' ? 'active' : ''}`} aria-pressed={buyMode === 'wholesale'} onClick={() => selectBuyMode('wholesale')}>عمده</button>
        </div>
      </fieldset>}
      <div>
        <label className="label" htmlFor={`shop-q-${idp}`}>جستجو</label>
        <input id={`shop-q-${idp}`} type="search" className="input" placeholder="نام کالا، برند یا کد…" value={qLocal} onChange={(e) => setQLocal(e.target.value)} />
      </div>
      <fieldset className="filter-group">
        <legend className="label">دسته‌بندی</legend>
        <div className="filter-options">
          <button type="button" className={`chip ${!st.cat ? 'active' : ''}`} aria-pressed={!st.cat} onClick={() => update({ cat: '', sub: '' })}>همهٔ دسته‌ها</button>
          {cats.map((c) => (
            <button key={c.id} type="button" className={`chip chip-icon ${st.cat === c.slug ? 'active' : ''}`} aria-pressed={st.cat === c.slug}
              onClick={() => update({ cat: c.slug, sub: '' })}>
              <SectionIcon name={c.icon} size={16} />
              {storefrontName(c.name_fa)}
            </button>
          ))}
        </div>
      </fieldset>
      {!!subs.length && (
        <fieldset className="filter-group">
          <legend className="label">زیر‌دسته</legend>
          <div className="filter-options">
            <button type="button" className={`chip ${!st.sub ? 'active' : ''}`} aria-pressed={!st.sub} onClick={() => update({ sub: '' })}>همه</button>
            {subs.map((s) => (
              <button key={s.id} type="button" className={`chip ${st.sub === s.slug ? 'active' : ''}`} aria-pressed={st.sub === s.slug} onClick={() => update({ sub: s.slug })}>
                {storefrontName(s.name_fa)}
              </button>
            ))}
          </div>
        </fieldset>
      )}
      <FacetFilters facets={facets} st={st} update={update} />
      <div>
        <label className="label" htmlFor={`shop-sort-${idp}`}>مرتب‌سازی</label>
        <select id={`shop-sort-${idp}`} className="input" value={st.sort} onChange={(e) => update({ sort: e.target.value })}>
          {SORTS.filter((s) => s.v !== 'taste' || tasteSortAvailable).map((s) => <option key={s.v} value={s.v}>{s.l}</option>)}
        </select>
      </div>
      <label className="check-row">
        <input type="checkbox" checked={st.inStock} onChange={(e) => update({ inStock: e.target.checked })} />
        فقط کالاهای موجود
      </label>
      {onClose && <button type="button" className="btn block" onClick={onClose}>نمایش {toFaDigits(count)} نتیجه</button>}
    </div>
  );
}

function ShopInner({ initial }: { initial?: ShopInitial }) {
  const sp = useSearchParams();
  const router = useRouter();
  const [cats, setCats] = useState<Cat[]>(initial?.cats || []);
  const [products, setProducts] = useState<ProductCardData[]>(initial?.products || []);
  const [loading, setLoading] = useState(!initial?.products);
  // Server-rendered first page (#20): skip the first client fetch when it matches.
  const skipKey = useRef<string | null>(initial?.products ? `${initial.mode}|${initial.key}` : null);
  const [err, setErr] = useState('');
  const [sheetOpen, setSheetOpen] = useState(false);
  const sheetRef = useRef<HTMLDivElement>(null);

  const savedBuyMode = useBuyMode();
  const [hydrated, setHydrated] = useState(false);
  useEffect(() => { setHydrated(true); }, []);
  const requestedMode = sp.get('mode');
  const urlMode = FEATURES.wholesale && (requestedMode === 'retail' || requestedMode === 'wholesale') ? requestedMode : null;
  const buyMode: BuyMode = urlMode || (hydrated ? savedBuyMode : initial?.mode || 'retail');
  useEffect(() => {
    if (!FEATURES.wholesale) return;
    if (urlMode) {
      if (getMode() !== urlMode) changeBuyMode(urlMode);
      return;
    }
    // Give the initial history entry a mode so browser Back restores it too.
    const url = new URL(window.location.href);
    url.searchParams.set('mode', getMode());
    window.history.replaceState(null, '', `${url.pathname}${url.search}${url.hash}`);
  }, [urlMode, savedBuyMode]);

  function selectBuyMode(mode: BuyMode) {
    if (mode === buyMode) return;
    const query = new URLSearchParams(sp.toString());
    query.set('mode', mode);
    // Keep the mobile sheet mounted while a channel change creates history.
    window.history.pushState(null, '', `/shop?${query}`);
  }
  const [wholesaleOnlyCount, setWholesaleOnlyCount] = useState(0);
  const [tasteSortAvailable, setTasteSortAvailable] = useState(false);
  const [tasteOrder, setTasteOrder] = useState<number[]>([]);

  useEffect(() => {
    if (!FEATURES.tasteTest || buyMode !== 'retail') {
      setTasteSortAvailable(false);
      setTasteOrder([]);
      return;
    }
    let current = true;
    api<{ tests?: TasteRecommendation[] }>('/catalog/taste/me/recommendations', { headers: guestHeaders() })
      .then(({ tests }) => {
        if (!current) return;
        const activeTests = Array.isArray(tests) ? tests : [];
        setTasteSortAvailable(activeTests.length > 0);
        setTasteOrder(recommendedProductIds(activeTests));
      })
      .catch(() => {
        if (current) { setTasteSortAvailable(false); setTasteOrder([]); }
      });
    return () => { current = false; };
  }, [buyMode]);

  const legacyCatId = sp.get('category') ? Number(sp.get('category')) : null;
  const st: State = {
    cat: sp.get('category_slug') || (legacyCatId ? (cats.find((c) => c.id === legacyCatId)?.slug || '') : ''),
    sub: sp.get('sub') || '',
    q: sp.get('q') || '',
    sort: sp.get('sort') === 'taste' && !tasteSortAvailable ? 'newest' : (sp.get('sort') || 'newest'),
    inStock: sp.get('in_stock') === '1',
    type: sp.get('product_type') || '',
    productIds: sp.get('product_ids') || '',
    spec: Object.fromEntries(Array.from(sp.entries()).filter(([k, v]) => k.startsWith('spec.') && v).map(([k, v]) => [k.slice(5), v.split(',')])),
  };
  const specQs = Object.entries(st.spec).filter(([, v]) => v.length).sort().map(([k, v]) => `${k}=${v.join(',')}`).join('&');
  const [facets, setFacets] = useState<Facets | null>(null);

  useEffect(() => {
    if (initial?.cats?.length) return;
    api<Cat[]>('/catalog/categories', { auth: false })
      .then(setCats)
      .catch((e) => setErr(String(e.message || e)));
  }, []);

  const key = `${buyMode}|${st.cat}|${st.sub}|${st.q}|${st.sort}|${st.inStock}|${legacyCatId}|${st.type}|${st.productIds}|${specQs}`;
  const facetKey = `${buyMode}|${st.cat}|${st.sub}|${st.q}|${st.type}`;
  useEffect(() => {
    const params = new URLSearchParams(buyMode === 'wholesale' ? { mode: buyMode } : {});
    if (st.cat) params.set('category_slug', st.cat);
    if (st.sub) params.set('subcategory_slug', st.sub);
    if (st.q.trim()) params.set('q', st.q.trim());
    if (st.type) params.set('product_type', st.type);
    api<Facets>(`/catalog/products/facets?${params}`, { auth: false }).then(setFacets).catch(() => setFacets(null));
  }, [facetKey]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (skipKey.current !== null && skipKey.current === key) { skipKey.current = null; return; }
    skipKey.current = null;
    setLoading(true);
    const params = new URLSearchParams(buyMode === 'wholesale' ? { mode: buyMode } : {});
    if (st.cat) params.set('category_slug', st.cat);
    else if (legacyCatId) params.set('category_id', String(legacyCatId));
    if (st.sub) params.set('subcategory_slug', st.sub);
    if (st.q.trim()) params.set('q', st.q.trim());
    if (st.sort !== 'newest' && st.sort !== 'taste') params.set('sort', st.sort);
    if (st.inStock) params.set('in_stock', 'true');
    if (st.type) params.set('product_type', st.type);
    if (st.productIds) params.set('product_ids', st.productIds);
    for (const [k, v] of Object.entries(st.spec)) if (v.length) params.set(`spec.${k}`, v.join(','));
    const qs = params.toString() ? `?${params}` : '';
    let current = true;
    api<ProductCardData[]>(`/catalog/products${qs}`, { auth: false })
      .then((r) => { if (current) { setProducts(r); setErr(''); } })
      .catch((e) => { if (current) setErr(String(e.message || e)); })
      .finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    setWholesaleOnlyCount(0);
    if (!FEATURES.wholesale || buyMode !== 'retail' || !st.q.trim()) return;
    let current = true;
    api<{ count: number }>(`/catalog/search/wholesale-only-count?q=${encodeURIComponent(st.q.trim())}`, { auth: false })
      .then(({ count }) => { if (current) setWholesaleOnlyCount(count); }).catch(() => {});
    return () => { current = false; };
  }, [st.q, buyMode]);

  function update(p: Partial<State>) {
    const next = { ...st, ...p };
    const q = new URLSearchParams();
    if (FEATURES.wholesale) q.set('mode', buyMode);
    if (next.cat) q.set('category_slug', next.cat);
    if (next.sub) q.set('sub', next.sub);
    if (next.q.trim()) q.set('q', next.q.trim());
    if (next.sort && next.sort !== 'newest') q.set('sort', next.sort);
    if (next.inStock) q.set('in_stock', '1');
    if (p.cat !== undefined && p.cat !== st.cat) { next.type = ''; next.spec = {}; }
    if (p.sub !== undefined && p.sub !== st.sub) { next.spec = {}; }
    if (next.type) q.set('product_type', next.type);
    if (next.productIds) q.set('product_ids', next.productIds);
    for (const [k, v] of Object.entries(next.spec)) if (v.length) q.set(`spec.${k}`, v.join(','));
    window.history.replaceState(null, '', q.toString() ? `/shop?${q}` : '/shop');
  }

  useEffect(() => {
    if (!sheetOpen) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    sheetRef.current?.querySelector<HTMLElement>('input,button')?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setSheetOpen(false); };
    document.addEventListener('keydown', onKey);
    return () => { document.body.style.overflow = prev; document.removeEventListener('keydown', onKey); };
  }, [sheetOpen]);

  const activeCat = cats.find((c) => c.slug === st.cat) || null;
  const activeSub = visibleSubs(activeCat?.subcategories).find((s) => s.slug === st.sub) || null;
  const specCount = Object.values(st.spec).reduce((n, v) => n + v.length, 0);
  const filterCount = useMemo(() => (st.cat ? 1 : 0) + (st.sub ? 1 : 0) + (st.q.trim() ? 1 : 0) + (st.inStock ? 1 : 0) + (st.type ? st.type.split(',').length : 0) + (st.productIds ? 1 : 0) + specCount, [st.cat, st.sub, st.q, st.inStock, st.type, st.productIds, specCount]);
  const optLabel = (key: string, v: string) => facets?.facets.find((f) => f.key === key)?.options.find((o) => o.value === v)?.label_fa || v;
  const typeLabel = (k: string) => facets?.types.find((x) => x.key === k)?.label_fa || k;
  const title = activeSub ? storefrontName(activeSub.name_fa) : activeCat ? storefrontName(activeCat.name_fa) : t.shop.title;
  const visibleProducts = useMemo(() => {
    if (st.sort !== 'taste' || !tasteOrder.length) return products;
    return sortByTasteOrder(products, tasteOrder);
  }, [products, st.sort, tasteOrder]);

  return (
    <div className="stack fade-up" style={{ gap: '1.25rem' }}>
      <nav className="breadcrumb" aria-label="مسیر صفحه">
        <ol>
          <li><Link href="/">خانه</Link></li>
          <li>{activeCat ? <Link href="/shop">فروشگاه</Link> : <span aria-current="page">فروشگاه</span>}</li>
          {activeCat && <li>{activeSub ? <Link href={`/shop?category_slug=${activeCat.slug}`}>{storefrontName(activeCat.name_fa)}</Link> : <span aria-current="page">{storefrontName(activeCat.name_fa)}</span>}</li>}
          {activeSub && <li><span aria-current="page">{storefrontName(activeSub.name_fa)}</span></li>}
        </ol>
      </nav>

      <div className="shop-head">
        <div className="stack" style={{ gap: '0.25rem' }}>
          <h1 style={{ margin: 0 }}>{title}</h1>
          <p className="muted" style={{ margin: 0 }}>
            {activeSub?.tagline_fa ? storefrontText(activeSub.tagline_fa) : activeCat?.tagline_fa ? storefrontText(activeCat.tagline_fa) : 'فیلتر بر اساس بخش، زیربخش، موجودی یا جستجو'}
          </p>
          {activeCat && (
            <Link className="block-more" href={activeSub ? `/category/${activeCat.slug}/${activeSub.slug}` : `/category/${activeCat.slug}`}>
              معرفی کامل، کاربردها و مزایا ←
            </Link>
          )}
        </div>
        <div className="shop-head-side">
          <span className="muted shop-count" aria-live="polite">{loading ? 'در حال بارگذاری…' : products.length ? `${toFaDigits(products.length)} کالا` : ''}</span>
          <button type="button" className="btn secondary shop-filters-mobile-trigger" onClick={() => setSheetOpen(true)} aria-haspopup="dialog">
            فیلترها{filterCount ? ` (${toFaDigits(filterCount)})` : ''}
          </button>
        </div>
      </div>

      {filterCount > 0 && (
        <div className="active-filters" aria-label="فیلترهای فعال">
          {activeCat && <button type="button" className="pill" onClick={() => update({ cat: '', sub: '' })} aria-label={`حذف فیلتر ${storefrontName(activeCat.name_fa)}`}>{storefrontName(activeCat.name_fa)} <span aria-hidden="true">✕</span></button>}
          {activeSub && <button type="button" className="pill" onClick={() => update({ sub: '' })} aria-label={`حذف فیلتر ${storefrontName(activeSub.name_fa)}`}>{storefrontName(activeSub.name_fa)} <span aria-hidden="true">✕</span></button>}
          {st.q.trim() && <button type="button" className="pill" onClick={() => update({ q: '' })} aria-label={`حذف جستجو «${st.q}»`}>«{st.q}» <span aria-hidden="true">✕</span></button>}
          {st.inStock && <button type="button" className="pill" onClick={() => update({ inStock: false })} aria-label="حذف فیلتر فقط موجود">فقط موجود <span aria-hidden="true">✕</span></button>}
          {st.type && st.type.split(',').map((k) => (
            <button key={`t-${k}`} type="button" className="pill" onClick={() => update({ type: st.type.split(',').filter((x) => x !== k).join(','), spec: {} })} aria-label={`حذف فیلتر ${typeLabel(k)}`}>{typeLabel(k)} <span aria-hidden="true">✕</span></button>
          ))}
          {st.productIds && <button type="button" className="pill" onClick={() => update({ productIds: '' })} aria-label="حذف فیلتر کالاهای پیشنهادی">کالاهای پیشنهادی <span aria-hidden="true">✕</span></button>}
          {Object.entries(st.spec).flatMap(([k, vs]) => vs.map((v) => (
            <button key={`s-${k}-${v}`} type="button" className="pill" onClick={() => update({ spec: { ...st.spec, [k]: vs.filter((x) => x !== v) } })} aria-label={`حذف فیلتر ${optLabel(k, v)}`}>{optLabel(k, v)} <span aria-hidden="true">✕</span></button>
          )))}
          <button type="button" className="pill pill-clear" onClick={() => router.replace('/shop', { scroll: false })}>پاک کردن همه</button>
        </div>
      )}

      <div className="shop-layout">
        <aside className="card shop-filters-desktop" aria-label="فیلترها">
          <Filters cats={cats} st={st} update={update} count={products.length} facets={facets} tasteSortAvailable={tasteSortAvailable && FEATURES.tasteTest} buyMode={buyMode} selectBuyMode={selectBuyMode} />
        </aside>

        <div className="stack">
          {!!wholesaleOnlyCount && <button className="btn secondary" onClick={() => selectBuyMode('wholesale')}>
            {wholesaleOnlyCount.toLocaleString('fa-IR')} کالای دیگر فقط به‌صورت عمده فروخته می‌شود — دیدن در حالت عمده
          </button>}
          {err && <div className="card" style={{ color: 'var(--color-danger)', background: 'var(--color-danger-soft)' }} role="alert">{err}</div>}
          <div className="grid grid-3">
            {loading && Array.from({ length: 6 }).map((_, i) => <ProductCardSkeleton key={i} />)}
            {!loading && visibleProducts.map((p) => <ProductCard key={p.id} p={p} channel={buyMode} />)}
          </div>
          {!loading && !products.length && !err && (
            buyMode === 'wholesale' ? (
              <div className="card stack">
                <p>هنوز کالای عمده‌ای در این دسته نیست</p>
                <button className="btn secondary" onClick={() => selectBuyMode('retail')}>دیدن همین دسته در حالت خرده</button>
              </div>
            ) : activeCat ? (
              <div className="sec-empty card">
                <div className="sec-empty-icon" aria-hidden="true"><SectionIcon name={activeCat.icon} size={32} /></div>
                <div className="stack" style={{ gap: '0.35rem' }}>
                  <strong>{filterCount > 1 ? 'کالایی با این فیلترها پیدا نشد' : 'کالاهای این دسته به‌زودی اضافه می‌شوند'}</strong>
                  <p className="muted" style={{ margin: 0 }}>فیلترها را تغییر دهید؛ اگر دنبال کالای خاصی هستید، استعلام بگیرید.</p>
                </div>
                <div className="row" style={{ justifyContent: 'center' }}>
                  <Link className="btn" href={consultHref(activeCat.consult_type || 'general', activeCat.slug)}>استعلام کالا</Link>
                  <button type="button" className="btn secondary" onClick={() => router.replace('/shop', { scroll: false })}>نمایش همهٔ محصولات</button>
                </div>
              </div>
            ) : (
              <EmptyState
                art="products"
                title={filterCount ? t.shop.empty : 'کالاها به‌زودی توسط فروشنده‌ها اضافه می‌شوند'}
                body={filterCount ? 'عبارت جستجو یا فیلترها را تغییر دهید.' : 'دسته‌بندی‌های دیگر را بررسی کنید یا دربارهٔ کالای موردنظر استعلام بگیرید.'}
                actionHref={filterCount ? undefined : '/#mk-cats'}
                actionLabel={filterCount ? undefined : 'مشاهدهٔ دسته‌بندی‌ها'}
                secondaryHref={filterCount ? '/shop' : '/consult'}
                secondaryLabel={filterCount ? 'پاک کردن فیلترها' : 'استعلام کالا'}
              />
            )
          )}
        </div>
      </div>

      {sheetOpen && createPortal(
        <>
          <div className="filter-backdrop" onClick={() => setSheetOpen(false)} aria-hidden />
          <div className="filter-sheet" role="dialog" aria-modal="true" aria-label="فیلترها" ref={sheetRef}>
            <div className="handle" />
            <div className="row" style={{ justifyContent: 'space-between', marginBottom: '0.75rem' }}>
              <h2 style={{ margin: 0, fontSize: 'var(--text-xl)' }}>فیلترها</h2>
              <button type="button" className="btn sm secondary" onClick={() => setSheetOpen(false)}>بستن</button>
            </div>
            <Filters cats={cats} st={st} update={update} onClose={() => setSheetOpen(false)} count={products.length} facets={facets} tasteSortAvailable={tasteSortAvailable && FEATURES.tasteTest} buyMode={buyMode} selectBuyMode={selectBuyMode} />
          </div>
        </>,
        document.body,
      )}
    </div>
  );
}

export default function ShopClient({ initial }: { initial?: ShopInitial }) {
  return (
    <Suspense fallback={<div className="grid grid-3">{Array.from({ length: 6 }).map((_, i) => <ProductCardSkeleton key={i} />)}</div>}>
      <ShopInner initial={initial} />
    </Suspense>
  );
}
