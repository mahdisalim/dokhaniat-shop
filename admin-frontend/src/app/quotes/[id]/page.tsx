'use client';
import ResponsiveTable from '@/components/admin/ResponsiveTable';
import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useParams, useRouter } from 'next/navigation';
import { api } from '@/lib/api';
import { MoneyInput, NumberInput } from '@/components/ui/NumericInput';
import { formatJalali, formatToman } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';

type Line = {
  id?: number; kind: string; product_id?: number | null; sku?: string; name_fa: string;
  unit_price_toman: number; qty: number; discount_kind: string; discount_value: number;
  note: string; sort_order: number; line_total_toman?: number;
  available_stock?: number | null;
};
type Quote = {
  id: number; quote_number: string; version: number; status: string; status_fa: string;
  consultation_id: number; user_id: number;
  manual_discount_kind: string; manual_discount_value: number; manual_discount_reason: string;
  discount_code?: string | null; discount_code_toman: number; discount_code_amount: number;
  subtotal_toman: number; manual_discount_toman: number; total_toman: number;
  change_request_note?: string; renewal_requested_at?: string | null;
  valid_until?: string | null; converted_order_id?: number | null;
  reserve_inventory?: boolean;
  inventory_hold_state?: string;
  inventory_hold_until?: string | null;
  stock_warning?: boolean;
  stock_warnings?: { product_id: number; qty: number; available?: number; name_fa?: string; sku?: string }[];
  lines: Line[];
  consultation?: { id: number; contact_name: string; phone: string; email: string; note_fa: string; project_type?: string } | null;
};
type ProductHit = { id: number; sku: string; name_fa: string; price_toman: number; stock?: number };

export default function QuoteBuilderPage() {
  const { ready } = useRequireAdmin();
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const toast = useToast();
  const [q, setQ] = useState<Quote | null>(null);
  const [qsearch, setQsearch] = useState('');
  const [hits, setHits] = useState<ProductHit[]>([]);
  const [code, setCode] = useState('');
  const [validity, setValidity] = useState('48h');
  const [customUntil, setCustomUntil] = useState('');
  const [busy, setBusy] = useState(false);
  const saveTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const draft = q?.status === 'draft';

  const load = useCallback(() => {
    return api<Quote>(`/orders/admin/quotes/${id}`).then((row) => {
      setQ(row);
      if (row.discount_code) setCode(row.discount_code);
    });
  }, [id]);

  useEffect(() => { if (ready) load().catch((e) => toast.push(String(e.message || e), 'danger')); }, [ready, load]); // eslint-disable-line

  async function searchProducts(term: string) {
    setQsearch(term);
    if (!term.trim()) { setHits([]); return; }
    const rows = await api<ProductHit[] | { items: ProductHit[] }>(`/catalog/admin/products?q=${encodeURIComponent(term)}`);
    setHits(Array.isArray(rows) ? rows : (rows.items || []));
  }

  function scheduleSave(next: Quote) {
    setQ(next);
    if (!draft) return;
    if (saveTimer.current) clearTimeout(saveTimer.current);
    saveTimer.current = setTimeout(() => persist(next), 500);
  }

  async function persist(next: Quote) {
    try {
      const body = {
        lines: next.lines.map((ln, i) => ({
          kind: ln.kind, product_id: ln.product_id, sku: ln.sku || '', name_fa: ln.name_fa,
          unit_price_toman: ln.unit_price_toman, qty: ln.qty,
          discount_kind: ln.discount_kind, discount_value: ln.discount_value,
          note: ln.note || '', sort_order: i,
        })),
        manual_discount_kind: next.manual_discount_kind,
        manual_discount_value: next.manual_discount_value,
        manual_discount_reason: next.manual_discount_reason,
        reserve_inventory: !!next.reserve_inventory,
      };
      const row = await api<Quote>(`/orders/admin/quotes/${id}`, { method: 'PATCH', body: JSON.stringify(body) });
      setQ(row);
    } catch (e: any) {
      toast.push(String(e.message || e), 'danger');
    }
  }

  function updateLine(idx: number, patch: Partial<Line>) {
    if (!q) return;
    const lines = q.lines.map((ln, i) => i === idx ? { ...ln, ...patch } : ln);
    scheduleSave({ ...q, lines });
  }
  function removeLine(idx: number) {
    if (!q) return;
    scheduleSave({ ...q, lines: q.lines.filter((_, i) => i !== idx) });
  }
  function move(idx: number, dir: -1 | 1) {
    if (!q) return;
    const j = idx + dir;
    if (j < 0 || j >= q.lines.length) return;
    const lines = [...q.lines];
    const [it] = lines.splice(idx, 1);
    lines.splice(j, 0, it);
    scheduleSave({ ...q, lines });
  }
  function addProduct(p: ProductHit) {
    if (!q) return;
    const lines = [...q.lines, {
      kind: 'product', product_id: p.id, sku: p.sku, name_fa: p.name_fa,
      unit_price_toman: p.price_toman, qty: 1, discount_kind: 'none', discount_value: 0, note: '', sort_order: q.lines.length,
    }];
    setHits([]); setQsearch('');
    scheduleSave({ ...q, lines });
  }
  function addService() {
    if (!q) return;
    const lines = [...q.lines, {
      kind: 'service', product_id: null, sku: '', name_fa: 'هزینه خدمات',
      unit_price_toman: 0, qty: 1, discount_kind: 'none', discount_value: 0, note: '', sort_order: q.lines.length,
    }];
    scheduleSave({ ...q, lines });
  }

  async function applyCode() {
    setBusy(true);
    try {
      const row = await api<Quote>(`/orders/admin/quotes/${id}/apply-code`, { method: 'POST', body: JSON.stringify({ code }) });
      setQ(row);
      toast.push('کد اعمال شد', 'ok');
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
    finally { setBusy(false); }
  }
  async function send() {
    if (q && saveTimer.current) { clearTimeout(saveTimer.current); await persist(q); }
    setBusy(true);
    try {
      const row = await api<Quote>(`/orders/admin/quotes/${id}/send`, {
        method: 'POST', body: JSON.stringify({ validity, custom_until: validity === 'custom' ? customUntil : null, reserve_inventory: !!q?.reserve_inventory }),
      });
      setQ(row);
      toast.push('پیش‌فاکتور ارسال شد', 'ok');
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
    finally { setBusy(false); }
  }
  async function toggleReserve(on: boolean) {
    if (!q) return;
    const next = { ...q, reserve_inventory: on };
    setQ(next);
    setBusy(true);
    try {
      const row = await api<Quote>(`/orders/admin/quotes/${id}`, { method: 'PATCH', body: JSON.stringify({ reserve_inventory: on }) });
      setQ(row);
    } catch (e: any) {
      setQ(q);
      toast.push(String(e.message || e), 'danger');
    } finally { setBusy(false); }
  }

  function validityLabel() {
    return validity === '24h' ? '۲۴ ساعت' : validity === '48h' ? '۴۸ ساعت' : validity === '3d' ? '۳ روز' : validity === '7d' ? '۷ روز' : (customUntil || 'تاریخ سفارشی');
  }

  async function revise() {
    setBusy(true);
    try {
      const row = await api<Quote>(`/orders/admin/quotes/${id}/revise`, { method: 'POST' });
      toast.push('نسخه جدید ساخته شد', 'ok');
      router.push(`/quotes/${row.id}`);
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
    finally { setBusy(false); }
  }

  if (!ready || !q) return <p className="muted">…</p>;
  const c = q.consultation;

  return (
    <div className="stack fade-up">
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
        <h1 style={{ margin: 0 }}>{q.quote_number} · نسخه {q.version}</h1>
        <span className="badge">{q.status_fa}</span>
      </div>
      <div className="row" style={{ gap: 16, alignItems: 'flex-start', flexWrap: 'wrap' }}>
        <aside className="card stack" style={{ flex: '1 1 280px', maxWidth: 420 }}>
          <h2 style={{ margin: 0, fontSize: 16 }}>درخواست مشتری</h2>
          {c ? (
            <>
              <div><strong>{c.contact_name || 'بدون نام'}</strong></div>
              <div dir="ltr">{c.phone}</div>
              {c.email ? <div dir="ltr">{c.email}</div> : null}
              {c.note_fa ? <p style={{ margin: 0 }}>{c.note_fa}</p> : null}
              <Link href="/consultations">بازگشت به مشاوره‌ها</Link>
            </>
          ) : <p className="muted">مشاوره #{q.consultation_id}</p>}
          {q.change_request_note ? <div className="card" style={{ background: 'var(--surface-2, #fcfaf8)' }}><strong>درخواست تغییر:</strong> {q.change_request_note}</div> : null}
          {q.renewal_requested_at ? <div className="badge">درخواست تمدید ثبت شده</div> : null}
        </aside>
        <div className="stack" style={{ flex: '2 1 420px' }}>
          <div className="card stack" style={{ border: '1px solid var(--color-primary, #be8837)', background: 'var(--surface-2, #fcfaf8)' }}>
            <h2 style={{ margin: 0, fontSize: 16 }}>رزرو موجودی</h2>
            <p className="muted" style={{ margin: 0 }}>
              به‌صورت پیش‌فرض فقط قیمت اقلام قفل می‌شود و موجودی هنگام پرداخت رزرو می‌گردد. با فعال‌کردن این گزینه، تعداد درج‌شده در پیش‌فاکتور از موجودی قابل‌فروش کم می‌شود (تا پایان اعتبار).
            </p>
            <label className="row" style={{ gap: 8, alignItems: 'center' }}>
              <input type="checkbox" checked={!!q.reserve_inventory} disabled={busy || !['draft','sent','changes_requested'].includes(q.status)}
                onChange={(e) => toggleReserve(e.target.checked)} />
              <strong>رزرو موجودی</strong>
            </label>
            {q.reserve_inventory && (() => {
              const holdUntil = q.inventory_hold_until || q.valid_until;
              return holdUntil
                ? <div>رزرو تا <strong>{formatJalali(holdUntil)}</strong> معتبر است{q.inventory_hold_state === 'held' ? ' — وضعیت: رزرو فعال' : ''}</div>
                : <div className="muted">پس از ارسال، موجودی تا پایان مدت اعتبار انتخاب‌شده ({validityLabel()}) رزرو می‌شود.</div>;
            })()}
            {q.inventory_hold_state === 'held' && <span className="badge">رزرو فعال</span>}
            {q.stock_warning && (
              <div role="status" style={{ color: 'var(--color-danger)' }}>
                موجودی فعلی برخی اقلام کمتر از تعداد این پیش‌فاکتور است.
                {(q.stock_warnings || []).map((w) => (
                  <div key={w.product_id} className="muted">{w.name_fa || w.sku}: قابل فروش {w.available ?? 0} / درخواستی {w.qty}</div>
                ))}
              </div>
            )}
          </div>
          {draft && (
            <div className="card stack">
              <label className="label" htmlFor="pq">افزودن از کاتالوگ</label>
              <input id="pq" className="input" aria-label="جستجوی محصول برای پیش‌فاکتور" value={qsearch} onChange={(e) => searchProducts(e.target.value)} placeholder="جستجوی محصول…" />
              {!!hits.length && (
                <ul className="stack" style={{ listStyle: 'none', margin: 0, padding: 0 }}>
                  {hits.slice(0, 8).map((p) => (
                    <li key={p.id}>
                      <button type="button" className="btn ghost" style={{ width: '100%', textAlign: 'right' }} onClick={() => addProduct(p)}>
                        {p.name_fa} — {formatToman(p.price_toman)} {p.stock != null ? <span className="muted">(قابل فروش {p.stock})</span> : null}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              <button type="button" className="btn secondary sm" onClick={addService}>افزودن هزینه خدمات</button>
            </div>
          )}
          <div className="card table-wrap">
            <ResponsiveTable>
              <thead><tr><th>شرح</th><th>تعداد</th><th>موجودی قابل فروش</th><th>قیمت</th><th>تخفیف خط</th><th>یادداشت</th><th scope="col">عملیات</th></tr></thead>
              <tbody>
                {q.lines.map((ln, i) => (
                  <tr key={ln.id || i}>
                    <td>
                      {draft && ln.kind === 'service' ? (
                        <input className="input" aria-label="شرح خدمت" value={ln.name_fa} onChange={(e) => updateLine(i, { name_fa: e.target.value })} />
                      ) : <>{ln.name_fa}{ln.kind === 'service' ? ' (خدمات)' : ''}</>}
                    </td>
                    <td>{draft ? <NumberInput ariaLabel="تعداد ردیف پیش‌فاکتور" min={1} style={{ width: 72 }} value={ln.qty} onChange={(value) => updateLine(i, { qty: value ?? 1 })} /> : ln.qty}</td>
                    <td>
                      {ln.kind === 'service' || !ln.product_id ? '—' : (
                        ln.available_stock == null ? '…' : (
                          <span style={ln.qty > (ln.available_stock || 0) ? { color: 'var(--color-danger)' } : undefined}>
                            {ln.available_stock}
                          </span>
                        )
                      )}
                    </td>
                    <td>
                      {draft && ln.kind === 'service' ? (
                        <MoneyInput ariaLabel="قیمت واحد خدمت به تومان" min={0} style={{ width: 110 }} value={ln.unit_price_toman} onChange={(value) => updateLine(i, { unit_price_toman: value ?? 0 })} />
                      ) : formatToman(ln.unit_price_toman)}
                    </td>
                    <td>
                      {draft ? (
                        <div className="row" style={{ gap: 4 }}>
                          <select className="input" style={{ width: 90 }} aria-label="نوع تخفیف ردیف" value={ln.discount_kind} onChange={(e) => updateLine(i, { discount_kind: e.target.value })}>
                            <option value="none">بدون</option>
                            <option value="percent">٪</option>
                            <option value="amount">مبلغ</option>
                          </select>
                          {ln.discount_kind !== 'none' && (
                            {ln.discount_kind === 'amount'
                              ? <MoneyInput ariaLabel="مبلغ تخفیف ردیف به تومان" min={0} style={{ width: 80 }} value={ln.discount_value} onChange={(value) => updateLine(i, { discount_value: value ?? 0 })} />
                              : <NumberInput ariaLabel="درصد تخفیف ردیف" min={0} style={{ width: 80 }} value={ln.discount_value} onChange={(value) => updateLine(i, { discount_value: value ?? 0 })} />}
                          )}
                        </div>
                      ) : (ln.discount_kind === 'none' ? '—' : `${ln.discount_kind === 'percent' ? `${ln.discount_value}٪` : formatToman(ln.discount_value)}`)}
                    </td>
                    <td>{draft ? <input className="input" aria-label="یادداشت ردیف" value={ln.note} onChange={(e) => updateLine(i, { note: e.target.value })} /> : (ln.note || '—')}</td>
                    <td>
                      {draft && (
                        <div className="row" style={{ gap: 4 }}>
                          <button type="button" className="btn ghost sm" onClick={() => move(i, -1)}>↑</button>
                          <button type="button" className="btn ghost sm" onClick={() => move(i, 1)}>↓</button>
                          <button type="button" className="btn danger sm" onClick={() => removeLine(i)}>حذف</button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </ResponsiveTable>
          </div>
          <div className="card stack">
            <h2 style={{ margin: 0, fontSize: 16 }}>تخفیف دستی کل پیش‌فاکتور</h2>
            <div className="row" style={{ flexWrap: 'wrap' }}>
              <select className="input" style={{ width: 140 }} disabled={!draft} aria-label="نوع تخفیف کل" value={q.manual_discount_kind}
                onChange={(e) => scheduleSave({ ...q, manual_discount_kind: e.target.value })}>
                <option value="none">بدون تخفیف</option>
                <option value="percent">درصد</option>
                <option value="amount">مبلغ</option>
              </select>
              {q.manual_discount_kind !== 'none' && (
                {q.manual_discount_kind === 'amount'
                  ? <MoneyInput ariaLabel="مبلغ تخفیف کل به تومان" min={0} disabled={!draft} style={{ width: 120 }} value={q.manual_discount_value} onChange={(value) => scheduleSave({ ...q, manual_discount_value: value ?? 0 })} />
                  : <NumberInput ariaLabel="درصد تخفیف کل" min={0} disabled={!draft} style={{ width: 120 }} value={q.manual_discount_value} onChange={(value) => scheduleSave({ ...q, manual_discount_value: value ?? 0 })} />}
              )}
              <input className="input" placeholder="دلیل تخفیف" disabled={!draft} value={q.manual_discount_reason}
                onChange={(e) => scheduleSave({ ...q, manual_discount_reason: e.target.value })} />
            </div>
            <div className="row" style={{ flexWrap: 'wrap' }}>
              <input className="input" dir="ltr" placeholder="کد تخفیف" value={code} onChange={(e) => setCode(e.target.value)} />
              <button type="button" className="btn secondary sm" disabled={busy} onClick={applyCode}>اعمال کد</button>
            </div>
            <div className="row" style={{ justifyContent: 'space-between' }}><span>جمع جزء</span><span>{formatToman(q.subtotal_toman)}</span></div>
            {q.manual_discount_toman > 0 && <div className="row" style={{ justifyContent: 'space-between' }}><span>تخفیف دستی</span><span>− {formatToman(q.manual_discount_toman)}</span></div>}
            {q.discount_code_toman > 0 && <div className="row" style={{ justifyContent: 'space-between' }}><span>کد {q.discount_code}</span><span>− {formatToman(q.discount_code_toman)}</span></div>}
            <div className="row" style={{ justifyContent: 'space-between' }}><strong>مبلغ نهایی</strong><strong>{formatToman(q.total_toman)}</strong></div>
          </div>
          {draft && (
            <div className="card stack">
              <h2 style={{ margin: 0, fontSize: 16 }}>ارسال و اعتبار</h2>
              <div className="row" style={{ flexWrap: 'wrap' }}>
                {['24h','48h','3d','7d','custom'].map((v) => (
                  <button key={v} type="button" className={`chip ${validity === v ? 'active' : ''}`} onClick={() => setValidity(v)}>
                    {v === '24h' ? '۲۴ ساعت' : v === '48h' ? '۴۸ ساعت' : v === '3d' ? '۳ روز' : v === '7d' ? '۷ روز' : 'سفارشی'}
                  </button>
                ))}
              </div>
              {validity === 'custom' && (
                <input className="input" type="datetime-local" aria-label="پایان اعتبار" value={customUntil} onChange={(e) => setCustomUntil(e.target.value)} />
              )}
              <button type="button" className="btn lg" disabled={busy || !q.lines.length} onClick={send}>ارسال پیش‌فاکتور</button>
            </div>
          )}
          {!draft && (
            <div className="row" style={{ flexWrap: 'wrap', gap: 8 }}>
              {q.valid_until ? <span className="muted">اعتبار تا {formatJalali(q.valid_until)}</span> : null}
              {q.converted_order_id ? <Link href={`/orders/${q.converted_order_id}`}>سفارش #{q.converted_order_id}</Link> : null}
              <button type="button" className="btn" disabled={busy} onClick={revise}>صدور نسخه جدید با قیمت‌های فعلی</button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
