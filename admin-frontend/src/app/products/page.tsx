'use client';
import ResponsiveTable from '@/components/admin/ResponsiveTable';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { t, formatToman } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import { useConfirm } from '@/context/ConfirmContext';
import { MoneyInput, NumberInput } from '@/components/ui/NumericInput';

type Product = {
  id: number; name_fa: string; sku: string; price_toman: number; price_on_request?: boolean; stock: number;
  on_hand?: number; reserved?: number;
  is_active: boolean; view_count?: number; builder_enabled?: boolean; low_stock_threshold?: number;
};
type ListOut = { items: Product[]; total: number; page: number; pages: number };

export default function ProductsPage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const confirm = useConfirm();
  const [data, setData] = useState<ListOut>({ items: [], total: 0, page: 1, pages: 1 });
  const [q, setQ] = useState('');
  const [active, setActive] = useState<string>('');
  const [sort, setSort] = useState('id');
  const [order, setOrder] = useState('desc');
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<number[]>([]);
  const [editPrice, setEditPrice] = useState<Record<number, number>>({});
  const [editStock, setEditStock] = useState<Record<number, number>>({});
  const [pct, setPct] = useState(0);
  const [confirmDel, setConfirmDel] = useState(false);
  const [trash, setTrash] = useState(false);

  async function refresh(p = page) {
    const params = new URLSearchParams({ page: String(p), page_size: '25', sort, order });
    if (q.trim()) params.set('q', q.trim());
    if (active === '1') params.set('is_active', 'true');
    if (active === '0') params.set('is_active', 'false');
    if (trash) params.set('trash', 'true');
    const r = await api<ListOut>(`/catalog/admin/products?${params}`);
    setData(r);
    const prices: Record<number, number> = {};
    const stocks: Record<number, number> = {};
    r.items.forEach((x) => { prices[x.id] = x.price_toman; stocks[x.id] = x.on_hand ?? x.stock; });
    setEditPrice(prices); setEditStock(stocks);
  }

  useEffect(() => { if (ready) refresh(1).then(() => setPage(1)).catch((e) => toast.push(String(e.message || e), 'danger')); }, [ready, sort, order, active, trash]); // eslint-disable-line

  async function saveInline(id: number) {
    const noteResult = await confirm({ title: 'ذخیرهٔ تغییر کالا', message: 'در صورت تغییر موجودی انبار، ثبت دلیل الزامی است.', reason: 'optional', reasonLabel: 'دلیل تغییر موجودی انبار' });
    if (noteResult === false) return;
    const note = typeof noteResult === 'string' ? noteResult : '';
    const current = data.items.find((x) => x.id === id);
    const prevOnHand = current?.on_hand ?? current?.stock;
    if (prevOnHand !== editStock[id] && !note.trim()) {
      toast.push('برای اصلاح موجودی انبار، ثبت دلیل الزامی است', 'danger');
      return;
    }
    await api(`/catalog/admin/products/${id}/price-stock`, {
      method: 'PATCH', body: JSON.stringify({ price_toman: editPrice[id], on_hand: editStock[id], note }),
    });
    toast.push('ذخیره شد', 'ok');
    await refresh(page);
  }

  async function bulk(action: string, payload: Record<string, unknown> = {}) {
    if (!selected.length) { toast.push('هیچ محصولی انتخاب نشده', 'danger'); return; }
    if (action === 'delete' && !confirmDel) { setConfirmDel(true); return; }
    const ids = [...selected];
    await api('/catalog/admin/products/bulk', {
      method: 'POST', body: JSON.stringify({ ids, action, payload }),
    });
    setSelected([]); setConfirmDel(false);
    if (action === 'delete') {
      toast.push(`${ids.length} محصول به سطل زباله رفت`, 'ok', {
        duration: 12000,
        actionLabel: 'بازگردانی',
        onAction: async () => {
          try {
            await api('/catalog/admin/products/bulk', { method: 'POST', body: JSON.stringify({ ids, action: 'restore' }) });
            toast.push('بازگردانی شد', 'ok');
            await refresh(page);
          } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
        },
      });
    } else {
      toast.push(action === 'restore' ? 'بازگردانی شد' : 'عملیات گروهی انجام شد', 'ok');
    }
    await refresh(page);
  }

  async function duplicate(id: number) {
    try {
      const row = await api<{ id: number }>(`/catalog/admin/products/${id}/duplicate`, { method: 'POST' });
      toast.push('کپی به‌صورت پیش‌نویس ساخته شد', 'ok');
      if (row?.id) window.location.href = `/products/${row.id}`;
      else await refresh(page);
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
  }

  function toggleAll() {
    if (selected.length === data.items.length) setSelected([]);
    else setSelected(data.items.map((p) => p.id));
  }

  if (!ready) return <p className="muted">…</p>;

  return (
    <div className="stack fade-up">
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <h1 style={{ margin: 0 }}>{t.admin.products}</h1>
        <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <span className="muted">{data.total} محصول</span>
          <Link className="btn" href="/products/new">افزودن محصول</Link>
        </div>
      </div>

      <div className="card row" style={{ flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
        <input className="input" aria-label="جستجوی کالاها" placeholder="جستجو نام / SKU" value={q} onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter') { setPage(1); refresh(1); } }} style={{ minWidth: 180 }} />
        <select className="input" aria-label="وضعیت کالا" value={active} onChange={(e) => setActive(e.target.value)} disabled={trash}>
          <option value="">همه وضعیت‌ها</option>
          <option value="1">فعال</option>
          <option value="0">غیرفعال</option>
        </select>
        <label className="cms-check"><input type="checkbox" checked={trash} onChange={(e) => { setTrash(e.target.checked); setPage(1); }} /> سطل زباله</label>
        <select className="input" aria-label="مرتب‌سازی کالاها" value={sort} onChange={(e) => setSort(e.target.value)}>
          <option value="id">شناسه</option>
          <option value="name">نام</option>
          <option value="price">قیمت</option>
          <option value="stock">موجودی</option>
          <option value="views">بازدید</option>
        </select>
        <select className="input" aria-label="جهت مرتب‌سازی" value={order} onChange={(e) => setOrder(e.target.value)}>
          <option value="desc">نزولی</option>
          <option value="asc">صعودی</option>
        </select>
        <button type="button" className="btn sm" onClick={() => { setPage(1); refresh(1); }}>اعمال</button>
      </div>

      <div className="card row" style={{ flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
        <strong>عملیات گروهی ({selected.length})</strong>
        <button type="button" className="btn sm secondary" onClick={() => bulk('activate')}>فعال</button>
        <button type="button" className="btn sm secondary" onClick={() => bulk('deactivate')}>غیرفعال</button>
        <NumberInput ariaLabel="درصد افزایش یا کاهش قیمت" value={pct} onChange={(value) => setPct(value ?? 0)} style={{ width: 90 }} title="درصد" />
        <button type="button" className="btn sm secondary" onClick={() => bulk('price_percent', { percent: pct })}>اعمال ٪ قیمت</button>
        {trash ? (
          <button type="button" className="btn sm secondary" onClick={() => bulk('restore')}>بازگردانی</button>
        ) : (
          <>
            <button type="button" className="btn danger sm"
              onClick={() => bulk('delete')}>{confirmDel ? 'تأیید حذف؟' : 'حذف'}</button>
            {confirmDel && <button type="button" className="btn sm ghost" onClick={() => setConfirmDel(false)}>انصراف</button>}
          </>
        )}
      </div>

      <div className="card table-wrap" role="region" aria-label="جدول کالاها" tabIndex={0}>
        <ResponsiveTable className="table admin-products-table">
          <thead>
            <tr>
              <th><input type="checkbox" aria-label="انتخاب همهٔ کالاهای این صفحه" checked={!!data.items.length && selected.length === data.items.length} onChange={toggleAll} /></th>
              <th>SKU</th><th>نام</th><th>قیمت</th><th>موجودی انبار</th><th>رزروشده</th><th>قابل فروش</th><th>بازدید</th><th scope="col">عملیات</th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((p) => (
              <tr key={p.id}>
                <td><input type="checkbox" aria-label={`انتخاب ${p.name_fa}`} checked={selected.includes(p.id)} onChange={() => setSelected((s) => s.includes(p.id) ? s.filter((x) => x !== p.id) : [...s, p.id])} /></td>
                <td>{p.sku}</td>
                <td><Link href={`/products/${p.id}`}>{p.name_fa}</Link>{!p.is_active && <div className="muted">غیرفعال</div>}</td>
                <td>{p.price_on_request ? <span>تماس بگیرید</span> : <MoneyInput className="input" ariaLabel="قیمت کالا به تومان" min={0} value={editPrice[p.id] ?? 0} onChange={(value) => setEditPrice({ ...editPrice, [p.id]: value ?? 0 })} />}</td>
                <td><NumberInput ariaLabel={`موجودی انبار کالای ${p.name_fa}`} min={0} value={editStock[p.id] ?? 0} onChange={(value) => setEditStock({ ...editStock, [p.id]: value ?? 0 })} /></td>
                <td>{p.reserved ?? 0}</td>
                <td>{p.stock}</td>
                <td>{p.view_count ?? 0}</td>
                <td className="row" style={{ gap: 4 }}>
                  <button className="btn sm secondary" onClick={() => saveInline(p.id)}>{t.common.save}</button>
                  <button type="button" className="btn sm secondary" onClick={() => duplicate(p.id)}>کپی</button>
                  <Link className="btn sm ghost" href={`/products/${p.id}`}>ویرایش</Link>
                </td>
              </tr>
            ))}
          </tbody>
        </ResponsiveTable>
      </div>
      <div className="row" style={{ justifyContent: 'center', gap: 8 }}>
        <button type="button" className="btn sm secondary" disabled={page <= 1} onClick={() => { const n = page - 1; setPage(n); refresh(n); }}>قبلی</button>
        <span className="muted">{page} / {data.pages}</span>
        <button type="button" className="btn sm secondary" disabled={page >= data.pages} onClick={() => { const n = page + 1; setPage(n); refresh(n); }}>بعدی</button>
      </div>
      {!data.items.length && <p className="muted">محصولی نیست</p>}
    </div>
  );
}
