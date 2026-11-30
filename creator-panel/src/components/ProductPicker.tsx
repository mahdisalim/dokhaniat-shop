'use client';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';

export type PickedProduct = { id: number; name_fa: string; sku: string };

/** Small search-and-pick control for linking products (requires, blog related products, product block). */
export default function ProductPicker({
  onPick,
  exclude = [],
  placeholder = 'جستجوی نام یا SKU محصول…',
}: {
  onPick: (p: PickedProduct) => void;
  exclude?: number[];
  placeholder?: string;
}) {
  const [requestMsg, setRequestMsg] = useState('');
  const [sending, setSending] = useState(false);
  const [q, setQ] = useState('');
  const [items, setItems] = useState<PickedProduct[]>([]);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!open) return;
    const h = setTimeout(async () => {
      try {
        if (!q.trim()) {
          setItems([]);
          return;
        }
        const params = new URLSearchParams();
        if (q.trim()) params.set('q', q.trim());
        const r = await api<PickedProduct[]>(
          `/creator/products/search?${params}`,
        );
        setItems(r.filter((x) => !exclude.includes(x.id)));
      } catch {
        setItems([]);
      }
    }, 250);
    return () => clearTimeout(h);
  }, [q, open, exclude.join(',')]); // eslint-disable-line

  return (
    <div className="stack" style={{ gap: 6 }}>
      <input
        className="input"
        aria-label="جستجوی کالا"
        value={q}
        placeholder={placeholder}
        onFocus={() => setOpen(true)}
        onChange={(e) => {
          setQ(e.target.value);
          setOpen(true);
        }}
      />
      {open && (
        <div className="card stack" style={{ gap: 4, padding: 8 }}>
          {items.length === 0 && (
            <span className="muted" style={{ fontSize: 13 }}>
              محصولی پیدا نشد.
            </span>
          )}
          {q.trim() && !items.length && (
            <button
              type="button"
              className="btn ghost"
              disabled={sending}
              onClick={async () => {
                setSending(true);
                try {
                  await api('/creator/product-requests', {
                    method: 'POST',
                    body: JSON.stringify({ name: q }),
                  });
                  setRequestMsg('درخواست برای ادمین فرستاده شد');
                } catch (e) {
                  setRequestMsg((e as Error).message);
                } finally {
                  setSending(false);
                }
              }}
            >
              درخواست افزودن کالا
            </button>
          )}
          <span role="status">{requestMsg}</span>
          {items.map((it) => (
            <button
              key={it.id}
              type="button"
              className="btn sm ghost"
              style={{ justifyContent: 'space-between' }}
              onClick={() => {
                onPick(it);
                setOpen(false);
                setQ('');
              }}
            >
              <span>{it.name_fa}</span>
              <span className="muted" dir="ltr">
                {it.sku}
              </span>
            </button>
          ))}
          <button
            type="button"
            className="btn sm secondary"
            style={{ alignSelf: 'flex-start' }}
            onClick={() => setOpen(false)}
          >
            بستن
          </button>
        </div>
      )}
    </div>
  );
}
