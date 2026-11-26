'use client';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { useToast } from '@/context/ToastContext';
import ProductPicker from './ProductPicker';

type Item = { product_id: number; name_fa: string; sku: string; note_fa: string };

/** «نیاز است»: infrastructure this product needs (e.g. a relay module or RSIP gateway). */
export default function RequiresEditor({ productId }: { productId: number }) {
  const toast = useToast();
  const [items, setItems] = useState<Item[]>([]);
  const [requiredBy, setRequiredBy] = useState<{ id: number; name_fa: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    api<{ items: (Record<string, unknown>)[]; required_by: { id: number; name_fa: string }[] }>(`/catalog/admin/products/${productId}/requires`)
      .then((r) => {
        setItems((r.items || []).map((x) => ({ product_id: Number(x.id ?? x.product_id), name_fa: String(x.name_fa || ''), sku: String(x.sku || ''), note_fa: String(x.note_fa || '') })));
        setRequiredBy(r.required_by || []);
      })
      .catch(() => setItems([]));
  }, [productId]);

  async function save() {
    setBusy(true);
    try {
      await api(`/catalog/admin/products/${productId}/requires`, { method: 'PUT', body: JSON.stringify({ items: items.map((x) => ({ product_id: x.product_id, note_fa: x.note_fa })) }) });
      setDirty(false);
      toast.push('«نیاز است» ذخیره شد', 'ok');
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); } finally { setBusy(false); }
  }

  return (
    <div className="stack">
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>کالاهایی که این کالا برای استفاده لازم دارد (مثلاً کویل یا کارتریج برای یک پاد). در صفحهٔ محصول در بلوک «نیاز است» و در سازندهٔ خانه هوشمند استفاده می‌شود.</p>
      {items.map((it, i) => (
        <div key={it.product_id} className="cms-sub">
          <div className="row" style={{ justifyContent: 'space-between', gap: 8 }}>
            <strong>{it.name_fa}</strong><span className="muted" dir="ltr">{it.sku}</span>
          </div>
          <input className="input" placeholder="توضیح کوتاه (اختیاری)" value={it.note_fa} maxLength={255}
            onChange={(e) => { setDirty(true); setItems(items.map((x, j) => j === i ? { ...x, note_fa: e.target.value } : x)); }} />
          <button type="button" className="btn sm ghost" style={{ alignSelf: 'flex-start' }} onClick={() => { setDirty(true); setItems(items.filter((_, j) => j !== i)); }}>حذف</button>
        </div>
      ))}
      <ProductPicker exclude={[productId, ...items.map((x) => x.product_id)]}
        onPick={(p) => { setDirty(true); setItems([...items, { product_id: p.id, name_fa: p.name_fa, sku: p.sku, note_fa: '' }]); }} />
      <button type="button" className="btn sm" style={{ alignSelf: 'flex-start' }} disabled={busy || !dirty} onClick={save}>ذخیرهٔ «نیاز است»</button>
      {requiredBy.length > 0 && (
        <p className="muted" style={{ margin: 0, fontSize: 13 }}>این محصول پیش‌نیازِ: {requiredBy.map((x) => x.name_fa).join('، ')}</p>
      )}
    </div>
  );
}
