'use client';
import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { api } from '@/lib/api';
import { formatToman } from '@/lib/i18n';

type P = { id: number; name_fa: string; price_toman: number; image_path?: string | null; sku: string };

export default function LiveSearch() {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState('');
  const [items, setItems] = useState<P[]>([]);
  const [loading, setLoading] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setOpen(true);
        setTimeout(() => inputRef.current?.focus(), 50);
      }
      if (e.key === 'Escape') setOpen(false);
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  useEffect(() => {
    if (!open) return;
    const t = setTimeout(async () => {
      if (!q.trim()) { setItems([]); return; }
      setLoading(true);
      try {
        const r = await api<P[]>(`/catalog/search?q=${encodeURIComponent(q)}&limit=8`, { auth: false });
        setItems(r || []);
      } catch { setItems([]); }
      setLoading(false);
    }, 220);
    return () => clearTimeout(t);
  }, [q, open]);

  return (
    <>
      <button type="button" className="btn ghost sm search-trigger" onClick={() => { setOpen(true); setTimeout(() => inputRef.current?.focus(), 50); }} aria-label="جستجو">
        ⌕ <span className="hide-sm">جستجو</span> <kbd className="kbd hide-sm">Ctrl+K</kbd>
      </button>
      {open && (
        <div className="search-modal" role="dialog" aria-modal="true">
          <div className="search-panel card stack">
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <strong>جستجوی محصولات</strong>
              <button type="button" className="btn ghost sm" onClick={() => setOpen(false)}>Esc</button>
            </div>
            <input ref={inputRef} className="input" placeholder="نام یا SKU…" value={q} onChange={(e) => setQ(e.target.value)} />
            {loading && <div className="skeleton" style={{ height: 48 }} />}
            <div className="stack search-results">
              {items.map((p) => (
                <Link key={p.id} href={`/product/${p.id}`} className="search-row" onClick={() => setOpen(false)}>
                  <img src={p.image_path || '/images/logo.png?v=2'} alt="" width={48} height={48} />
                  <div style={{ flex: 1 }}>
                    <div>{p.name_fa}</div>
                    <div className="muted" style={{ fontSize: 12 }}>{p.sku}</div>
                  </div>
                  <strong>{formatToman(p.price_toman)}</strong>
                </Link>
              ))}
              {!loading && q && items.length === 0 && <p className="muted">نتیجه‌ای نیست.</p>}
            </div>
          </div>
          <div className="search-backdrop" onClick={() => setOpen(false)} />
        </div>
      )}
    </>
  );
}
