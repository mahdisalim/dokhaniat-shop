'use client';
import { useBuyMode } from '@/lib/buyMode';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import { bev } from '@/lib/brand';
import { api } from '@/lib/api';
import { formatToman } from '@/lib/i18n';
import { storefrontName } from '@/lib/display';
import SectionIcon from '@/components/sections/SectionIcon';
import { productHref } from '@/lib/productHref';
import Sku from '@/components/ui/Sku';
import Portal from '@/components/ui/Portal';
import { isPriceOnRequest } from '@/lib/pricing';

type P = { id: number; name_fa: string; price_toman: number; price_on_request?: boolean; image_path?: string | null; sku: string };
type S = { kind: string; name_fa: string; tagline_fa?: string; parent_fa?: string; href: string; icon?: string };

export default function LiveSearch() {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState('');
  const [items, setItems] = useState<P[]>([]);
  const [secs, setSecs] = useState<S[]>([]);
  const [loading, setLoading] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const desktopInputRef = useRef<HTMLInputElement>(null);
  const router = useRouter();
  const mode = useBuyMode();
  const goAll = () => { const v = q.trim(); if (!v) return; setOpen(false); router.push(`/shop?q=${encodeURIComponent(v)}`); };

  function openSearch() {
    setOpen(true);
    setTimeout(() => inputRef.current?.focus(), 40);
  }

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        openSearch();
      }
      if (e.key === 'Escape') setOpen(false);
    }
    window.addEventListener('keydown', onKey);
    const searchEvent = bev('search');
    window.addEventListener(searchEvent, openSearch);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener(searchEvent, openSearch);
    };
  }, []);

  useEffect(() => {
    if (!open) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => { document.body.style.overflow = prev; };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const t = setTimeout(async () => {
      if (!q.trim()) { setItems([]); setSecs([]); return; }
      setLoading(true);
      try {
        const r = await api<{ products: P[]; sections: S[] }>(`/catalog/search/suggest?q=${encodeURIComponent(q.trim().slice(0, 80))}&limit=8&mode=${mode}`, { auth: false });
        setItems(r?.products || []);
        setSecs(r?.sections || []);
      } catch { setItems([]); setSecs([]); }
      setLoading(false);
    }, 220);
    return () => clearTimeout(t);
  }, [q, open, mode]);

  return (
    <>
      <label className="header-search hide-mobile">
        <span className="header-search-icon" aria-hidden>⌕</span>
        <input
          ref={desktopInputRef}
          className="header-search-input"
          type="search"
          placeholder="جستجوی کالا، برند یا دسته…"
          aria-label="جستجوی کالا"
          value={q}
          onChange={(e) => { setQ(e.target.value); if (!open) setOpen(true); }}
          onFocus={openSearch}
        />
      </label>

      <button
        type="button"
        className="icon-btn search-trigger show-mobile-only"
        onClick={openSearch}
        aria-label="جستجو"
      >
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden><circle cx="10.5" cy="10.5" r="5.5" /><path d="m14.5 14.5 5 5" /></svg>
      </button>

      {open && (
        <Portal>
        <div className="search-modal" role="dialog" aria-modal="true" aria-label="جستجوی کالا">
          <div className="search-panel card stack">
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <strong>جستجو</strong>
              <button type="button" className="btn secondary sm" onClick={() => setOpen(false)} aria-label="بستن جستجو">بستن</button>
            </div>
            <div className="search-panel-field">
              <span className="header-search-icon" aria-hidden>⌕</span>
              <input
                ref={inputRef}
                className="input"
                type="search"
                inputMode="search"
                enterKeyHint="search"
                autoComplete="off"
                placeholder="جستجوی کالا، برند یا دسته…"
                aria-label="عبارت جستجو"
                value={q}
                onChange={(e) => setQ(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); goAll(); } }}
              />
            </div>
            {loading && (
              <div className="stack" style={{ gap: 8 }}>
                <div className="skeleton" style={{ height: 52 }} />
                <div className="skeleton" style={{ height: 52 }} />
              </div>
            )}
            <div className="stack search-results" aria-live="polite">
              {secs.length > 0 && <div className="search-group-title">دسته‌بندی‌ها</div>}
              {secs.map((s2) => (
                <Link key={s2.href} href={s2.href} className="search-row search-row-sec" onClick={() => setOpen(false)}>
                  <span className="search-sec-icon" aria-hidden><SectionIcon name={s2.icon} size={20} /></span>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div className="ellipsis">{storefrontName(s2.name_fa)}</div>
                    <div className="muted ellipsis" style={{ fontSize: 12 }}>{s2.parent_fa ? `${s2.parent_fa} · ` : ''}{s2.tagline_fa}</div>
                  </div>
                </Link>
              ))}
              {items.length > 0 && secs.length > 0 && <div className="search-group-title">محصولات</div>}
              {items.map((p) => (
                <Link key={p.id} href={productHref(p)} className="search-row" onClick={() => setOpen(false)}>
                  <img src={p.image_path || '/images/placeholders/product-demo.png?v=2'} alt="" width={48} height={48} />
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div className="ellipsis">{storefrontName(p.name_fa)}</div>
                    <div className="muted" style={{ fontSize: 12 }}><Sku code={p.sku} /></div>
                  </div>
                  <strong className="price-inline">{isPriceOnRequest(p) ? "تماس بگیرید" : <>{formatToman(p.price_toman)} <span>تومان</span></>}</strong>
                </Link>
              ))}
              {!loading && q && items.length === 0 && secs.length === 0 && (
                <p className="muted">نتیجه‌ای پیدا نشد. عبارت دیگری امتحان کنید یا <Link href="/shop" onClick={() => setOpen(false)}>همهٔ کالاها</Link> را ببینید.</p>
              )}
              {!loading && q.trim() && items.length > 0 && (
                <Link href={`/shop?q=${encodeURIComponent(q.trim())}`} className="search-all" onClick={() => setOpen(false)}>نمایش همهٔ نتایج در فروشگاه ←</Link>
              )}
            </div>
          </div>
          <div className="search-backdrop" onClick={() => setOpen(false)} />
        </div>
        </Portal>
      )}
    </>
  );
}
