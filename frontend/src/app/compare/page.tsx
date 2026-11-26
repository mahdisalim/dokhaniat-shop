'use client';
import { bk } from '@/lib/brand';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { formatToman } from '@/lib/i18n';
import { stockView } from '@/lib/stock';
import { productHref } from '@/lib/productHref';
import { isPriceOnRequest } from '@/lib/pricing';
import { storefrontName } from '@/lib/display';

type Col = { id: number; sku: string; slug?: string | null; name_fa: string; image_path?: string | null; price_toman: number; price_on_request?: boolean; product_type_label?: string };
type Row = { key: string; label: string; unit?: string; values: string[] };
type Live = { id: number; stock?: number; stock_status?: string; remaining?: number | null; avg_rating?: number };

function saved(): number[] {
  try { return (JSON.parse(localStorage.getItem(bk('compare')) || '[]') as number[]).filter((x) => Number.isInteger(x)).slice(-4); } catch { return []; }
}

export default function ComparePage() {
  const [ids, setIds] = useState<number[]>([]);
  const [cols, setCols] = useState<Col[]>([]);
  const [rows, setRows] = useState<Row[]>([]);
  const [live, setLive] = useState<Record<number, Live>>({});
  const [ready, setReady] = useState(false);

  useEffect(() => { setIds(saved()); }, []);

  useEffect(() => {
    if (!ids.length) { setCols([]); setRows([]); setReady(true); return; }
    const q = ids.join(',');
    // Aligned typed rows from the schema (rows empty for every product are dropped server-side).
    Promise.all([
      api<{ products: Col[]; rows: Row[] }>(`/catalog/compare?ids=${q}`, { auth: false }).catch(() => ({ products: [], rows: [] })),
      api<Live[]>(`/catalog/products/batch?ids=${q}`, { auth: false }).catch(() => [] as Live[]),
    ]).then(([c, b]) => {
      setCols(c.products); setRows(c.rows);
      setLive(Object.fromEntries((b || []).map((x) => [x.id, x])));
    }).finally(() => setReady(true));
  }, [ids]);

  function clear() { localStorage.setItem(bk('compare'), '[]'); setIds([]); }
  function remove(id: number) {
    const next = ids.filter((x) => x !== id);
    localStorage.setItem(bk('compare'), JSON.stringify(next));
    setIds(next);
  }

  const ratings = cols.some((p) => (live[p.id]?.avg_rating || 0) > 0);

  return (
    <div className="stack fade-up">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1 style={{ margin: 0 }}>مقایسه محصولات</h1>
        {ids.length > 0 && <button type="button" className="btn secondary sm" onClick={clear}>پاک کردن</button>}
      </div>
      {ready && cols.length < 2 && <p className="muted">۲ تا ۴ محصول را از صفحه محصول به مقایسه اضافه کنید.</p>}
      {cols.length >= 2 && (
        <div className="card table-wrap compare-table">
          <table className="table">
            <thead>
              <tr>
                <th>ویژگی</th>
                {cols.map((p) => (
                  <th key={p.id}>
                    <Link href={productHref(p)}>
                      <img src={p.image_path || '/images/logo.png?v=2'} alt="" width={72} height={72} style={{ borderRadius: 8, objectFit: 'contain' }} />
                      <div>{storefrontName(p.name_fa)}</div>
                    </Link>
                    <button type="button" className="btn ghost sm" onClick={() => remove(p.id)} aria-label={`حذف ${storefrontName(p.name_fa)} از مقایسه`}>حذف</button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              <tr><th>قیمت</th>{cols.map((p) => <td key={p.id}>{isPriceOnRequest(p) ? 'تماس بگیرید' : formatToman(p.price_toman)}</td>)}</tr>
              <tr><th>موجودی</th>{cols.map((p) => <td key={p.id}>{isPriceOnRequest(p) ? 'استعلام' : live[p.id] ? stockView(live[p.id] as any).label : '—'}</td>)}</tr>
              {ratings && <tr><th>امتیاز</th>{cols.map((p) => <td key={p.id}>{live[p.id]?.avg_rating ? live[p.id]!.avg_rating!.toFixed(1) : '—'}</td>)}</tr>}
              {rows.map((r) => (
                <tr key={r.key}>
                  <th>{r.label}{r.unit ? ` (${r.unit})` : ''}</th>
                  {r.values.map((v, i) => <td key={cols[i]?.id ?? i}>{v || '—'}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
