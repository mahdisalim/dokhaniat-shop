'use client';
import Link from 'next/link';
import { useEffect, useId, useRef, useState } from 'react';
import { api } from '@/lib/api';
import { isPriceOnRequest } from '@/lib/pricing';
import { formatToman } from '@/lib/i18n';
import { storefrontName, storefrontText } from '@/lib/display';
import SectionIcon from '@/components/sections/SectionIcon';
import { BUILDER_HREF, consultCopy, consultHref } from '@/lib/sections';
import { FEATURES } from '@/lib/features';
import { productHref } from '@/lib/productHref';
import { tasteNavLinks, type TastePlacements } from '@/lib/tastePlacements';

type Featured = { id: number; name_fa: string; price_toman: number; price_on_request?: boolean; image_path?: string | null };
type Sub = { id: number; name_fa: string; slug: string; tagline_fa?: string; icon?: string; show_builder?: boolean; is_default?: boolean };
type Cat = {
  id: number; name_fa: string; slug: string; icon?: string | null; tagline_fa?: string; consult_type?: string;
  subcategories: Sub[]; featured: Featured[];
};

export default function MegaMenu() {
  const [open, setOpen] = useState(false);
  const [cats, setCats] = useState<Cat[]>([]);
  const [active, setActive] = useState<number | null>(null);
  const [loading, setLoading] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [placements, setPlacements] = useState<TastePlacements>();
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelId = useId();

  useEffect(() => {
    if (!open || loaded) return;
    let cancelled = false;
    (async () => {
      setLoading(true);
      try {
        const [r, site] = await Promise.all([
          api<Cat[]>('/catalog/mega-menu', { auth: false }),
          api<{ site?: { taste_placements?: TastePlacements } }>('/catalog/site', { auth: false }).catch(() => null),
        ]);
        if (!cancelled) {
          setCats(r || []);
          setPlacements(site?.site?.taste_placements);
          setLoaded(true);
          if (r?.length) setActive((prev) => prev ?? r[0].id);
        }
      } catch {
        if (!cancelled) setCats([]);
      }
      if (!cancelled) setLoading(false);
    })();
    return () => { cancelled = true; };
  }, [open, loaded]);

  useEffect(() => {
    function onDoc(e: MouseEvent) {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false);
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape' && open) { setOpen(false); triggerRef.current?.focus(); }
    }
    document.addEventListener('mousedown', onDoc);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDoc);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  const current = cats.find((c) => c.id === active) || cats[0];
  const close = () => setOpen(false);

  function onCatKey(e: React.KeyboardEvent<HTMLButtonElement>, idx: number) {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    e.preventDefault();
    const next = (idx + (e.key === 'ArrowDown' ? 1 : -1) + cats.length) % cats.length;
    const el = rootRef.current?.querySelectorAll<HTMLButtonElement>('.mega-cat-btn')[next];
    el?.focus();
  }

  const subs = (current?.subcategories || []).filter((s) => !s.is_default);
  const tasteLinks = current ? tasteNavLinks(current.slug, placements, FEATURES.tasteTest, FEATURES.hookahBuilder) : [];
  const copy = consultCopy(current?.consult_type || 'general');

  return (
    <div className="mega" ref={rootRef}>
      <button
        ref={triggerRef}
        type="button"
        className={`btn ghost mega-trigger${open ? ' is-open' : ''}`}
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((v) => !v)}
      >
        {FEATURES.projects ? 'محصولات و راهکارها' : 'دسته‌بندی کالاها'}
        <span aria-hidden style={{ marginInlineStart: 6 }}>{open ? '▴' : '▾'}</span>
      </button>
      {open && (
        <div id={panelId} className="mega-panel" role="dialog" aria-label="منوی دسته‌بندی کالاها">
          {loading && (
            <div className="mega-inner mega-loading">
              <div className="skeleton" style={{ height: 260, width: '100%' }} />
            </div>
          )}
          {!loading && (
            <div className="mega-inner">
              <nav className="mega-cats" aria-label="بخش‌های اصلی">
                <ul className="mega-cat-list">
                  {cats.map((c, i) => {
                    const selected = current?.id === c.id;
                    return (
                      <li key={c.id}>
                        <button
                          type="button"
                          className={`mega-cat-btn${selected ? ' is-active' : ''}`}
                          onMouseEnter={() => setActive(c.id)}
                          onFocus={() => setActive(c.id)}
                          onClick={() => setActive(c.id)}
                          onKeyDown={(e) => onCatKey(e, i)}
                          aria-pressed={selected}
                        >
                          <span className="mega-cat-icon" aria-hidden><SectionIcon name={c.icon} size={20} /></span>
                          <span className="mega-cat-name">{storefrontName(c.name_fa)}</span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
                <Link href={FEATURES.projects ? '/solutions' : '/shop'} className="mega-all" onClick={close}>{FEATURES.projects ? 'همهٔ بخش‌ها ←' : 'همهٔ کالاها ←'}</Link>
              </nav>

              <div className="mega-detail" aria-live="polite">
                {current ? (
                  <>
                    <div className="mega-detail-head">
                      <div>
                        <h3 className="mega-detail-title">{storefrontName(current.name_fa)}</h3>
                        {current.tagline_fa && <p className="mega-detail-tagline">{storefrontText(current.tagline_fa)}</p>}
                      </div>
                      <Link href={`/category/${current.slug}`} className="mega-view-all" onClick={close}>
                        {FEATURES.projects ? 'معرفی بخش' : 'مشاهدهٔ همه'}
                      </Link>
                    </div>

                    {subs.length > 0 ? (
                      <ul className="mega-subs mega-subs-rich">
                        {subs.map((s) => (
                          <li key={s.id}>
                            <Link href={`/category/${current.slug}/${s.slug}`} onClick={close}>
                              <span className="mega-sub-icon" aria-hidden><SectionIcon name={s.icon} size={18} /></span>
                              <span className="mega-sub-text">
                                <span className="mega-sub-name">{storefrontName(s.name_fa)}</span>
                                {s.tagline_fa && <span className="mega-sub-tag">{storefrontText(s.tagline_fa)}</span>}
                              </span>
                            </Link>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="muted" style={{ margin: 0 }}>
                        این بخش زیربخش ندارد؛ همهٔ انواع در صفحهٔ بخش نمایش داده می‌شوند.
                      </p>
                    )}

                    <div className="mega-foot">
                      <div className="mega-products">
                        {(current.featured || []).slice(0, 2).map((p) => (
                          <Link key={p.id} href={productHref(p)} className="mega-product-card" onClick={close}>
                            <div className="mega-product-img">
                              <img src={p.image_path || '/images/placeholders/product-demo.png?v=2'} alt="" width={120} height={90} />
                            </div>
                            <div className="mega-product-body">
                              <div className="mega-product-title ellipsis" title={storefrontName(p.name_fa)}>{storefrontName(p.name_fa)}</div>
                              <div className="mega-product-price">{isPriceOnRequest(p) ? "تماس بگیرید" : `${formatToman(p.price_toman)} تومان`}</div>
                            </div>
                          </Link>
                        ))}
                      </div>
                      <div className="mega-ctas">
                        {tasteLinks.map((item) => (
                          <Link key={item.href} href={item.href} className="btn sm secondary" onClick={close}>{item.label}</Link>
                        ))}
                        {FEATURES.smartPlanner && subs.some((s) => s.show_builder) && (
                          <Link href={BUILDER_HREF} className="btn sm" onClick={close}>خانهٔ هوشمند من</Link>
                        )}
                        <Link href={`/shop?category_slug=${current.slug}`} className="btn sm" onClick={close}>فیلتر و خرید</Link>
                        {FEATURES.consult && (
                          <Link href={consultHref(current.consult_type || 'general', current.slug)} className="btn sm secondary" onClick={close}>
                            {copy.label}
                          </Link>
                        )}
                      </div>
                    </div>
                  </>
                ) : (
                  <p className="muted">بخشی موجود نیست.</p>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
