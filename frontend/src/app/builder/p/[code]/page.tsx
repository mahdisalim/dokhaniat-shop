'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useParams, useRouter } from 'next/navigation';
import { api, loadAuth } from '@/lib/api';
import { formatToman } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { getGuestToken, setGuestToken } from '@/lib/guest';
import ConsultCta from '@/components/shop/ConsultCta';

type Item = {
  product_id: number; sku: string; name_fa: string; qty: number; unit_price_toman?: number;
  room?: string; room_label?: string; need?: string; need_label?: string; why_fa?: string;
  consult?: boolean; price_on_request?: boolean; is_prereq?: boolean; slug?: string; replaced_from?: string;
};
type Saved = { share_code: string; share_path: string; selected_tier: string; editable_items: Item[]; total_toman: number };

export default function SharedPackagePage() {
  const { code } = useParams<{ code: string }>();
  const toast = useToast();
  const router = useRouter();
  const [data, setData] = useState<Saved | null>(null);
  const [items, setItems] = useState<Item[]>([]);
  const [err, setErr] = useState('');

  useEffect(() => {
    if (!code) return;
    api<Saved>(`/orders/packages/${code}`, { auth: false })
      .then(async (d) => {
        setData(d);
        setItems(d.editable_items || []);
        // Re-check availability: unavailable items → closest available match or a consult line.
        try {
          const r = await api<{ items: Item[] }>('/catalog/builder/refresh', {
            method: 'POST', auth: false, body: JSON.stringify({ items: d.editable_items || [], tier: d.selected_tier }),
          });
          if (Array.isArray(r.items)) setItems(r.items);
        } catch {}
      })
      .catch(() => setErr('بسته یافت نشد یا منقضی شده'));
  }, [code]);

  const priced = items.filter((i) => !i.consult && !i.price_on_request && (i.unit_price_toman || 0) > 0);
  const unpriced = items.some((i) => i.consult || i.price_on_request || !(i.unit_price_toman || 0));
  const total = priced.reduce((s, i) => s + (i.unit_price_toman || 0) * i.qty, 0);
  const groups: { key: string; label: string; items: Item[] }[] = [];
  for (const it of items) {
    const key = it.is_prereq ? '_infra' : (it.room || '_home');
    const label = it.is_prereq ? 'زیرساخت سیستم' : (it.room_label || it.room || 'کل خانه');
    let g = groups.find((x) => x.key === key);
    if (!g) { g = { key, label, items: [] }; groups.push(g); }
    g.items.push(it);
  }

  async function toCart() {
    let token = getGuestToken();
    if (!token) {
      const g = await api<{ guest_token: string }>('/orders/guest/cart', { method: 'POST', auth: false });
      token = g.guest_token;
      setGuestToken(token);
    }
    await api(`/orders/packages/${code}/to-cart`, {
      method: 'POST', auth: !!loadAuth(), headers: loadAuth() ? {} : { 'X-Guest-Token': token }, body: '{}',
    });
    toast.push(loadAuth() ? 'به سبد اضافه شد' : 'به سبد مهمان اضافه شد — برای پرداخت وارد شوید', 'ok');
    router.push('/cart');
  }

  if (err) return <div className="card"><p>{err}</p></div>;
  if (!data) return <div className="muted">در حال بارگذاری…</div>;

  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>فهرست پیشنهادی خانهٔ هوشمند</h1>
      <p className="muted" style={{ margin: 0 }}>کد اشتراک: {data.share_code}</p>
      <div className="card stack">
        {groups.map((g) => (
          <section key={g.key} className="stack builder-room" aria-label={g.label}>
            <h2 className="builder-room-title">{g.label}</h2>
            {g.items.map((it, i) => (
              <div key={`${g.key}-${it.sku}-${i}`} className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                {it.consult ? (
                  <span><strong>{it.need_label || it.name_fa}</strong> — <span className="muted">{it.why_fa || 'برای این بخش مشاوره بگیرید'}</span></span>
                ) : (
                  <span>
                    <Link href={`/product/${it.slug || it.product_id}`}>{it.name_fa}</Link> × {it.qty}
                    {it.replaced_from && <span className="muted"> (جایگزین گزینهٔ ناموجود)</span>}
                  </span>
                )}
                <span>{it.consult ? <span className="badge accent">مشاوره</span> : (it.price_on_request || !(it.unit_price_toman || 0)) ? 'تماس بگیرید' : formatToman((it.unit_price_toman || 0) * it.qty)}</span>
              </div>
            ))}
          </section>
        ))}
        <strong>{total > 0 && !unpriced ? `جمع: ${formatToman(total)} تومان` : 'قیمت پس از مشاوره'}</strong>
        {priced.length > 0 && (
          <div className="row">
            <button type="button" className="btn secondary" onClick={toCart}>افزودن موارد قیمت‌دار به سبد</button>
          </div>
        )}
      </div>
      <ConsultCta title="برای این فهرست مشاوره بگیرید" text="فهرست را در صفحهٔ خانهٔ هوشمند من دوباره بسازید یا مستقیم درخواست مشاوره ثبت کنید." />
    </div>
  );
}
