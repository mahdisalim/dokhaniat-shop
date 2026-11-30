'use client';
import ResponsiveTable from '@/components/admin/ResponsiveTable';
import { BRAND } from '@/lib/brand';
import { Suspense, useEffect, useMemo, useState } from 'react';
import { api, authFetch } from '@/lib/api';
import { apiPage, downloadCsv, qs as buildQs, todayStamp } from '@/lib/listing';
import { useConfirm } from '@/context/ConfirmContext';
import { useUserNames } from '@/hooks/useUserNames';
import { t, formatToman, formatJalali } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import sharedStatus from '@/design/status.json';
import { ORDER_STATUS_FA, ORDER_STATUSES, normalizeOrderStatus, statusFa } from '@/lib/status';

const sharedOrderStatus: Record<string, { tone: string }> = sharedStatus;

type Order = {
  id: number; status: string; total_toman: number; tracking_code?: string | null;
  created_at: string; user_id: number; shipping_address?: string; paid_at?: string | null;
};

const COLS = [
  { key: 'pending', label: 'در انتظار پذیرش' },
  { key: 'accepted', label: 'پذیرفته‌شده' },
  { key: 'preparing', label: 'در حال تهیه' },
  { key: 'packing', label: 'بسته‌بندی' },
  { key: 'shipped', label: 'ارسال‌شده' },
  { key: 'delivered', label: 'تحویل‌شده' },
] as const;

function OrdersPage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const search = useSearchParams();
  const [orders, setOrders] = useState<Order[]>([]);
  const [view, setView] = useState<'kanban' | 'list'>('kanban');
  const [invoiceId, setInvoiceId] = useState<number | null>(null);
  const [invoiceHtml, setInvoiceHtml] = useState('');
  const [q, setQ] = useState('');
  const [status, setStatusFilter] = useState('');
  const [channel, setChannel] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [total, setTotal] = useState<number | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [bulkTo, setBulkTo] = useState('');
  const [bulkBusy, setBulkBusy] = useState(false);
  const confirm = useConfirm();
  const names = useUserNames(orders.map((o) => o.user_id));

  useEffect(() => {
    const s = search.get('status') || '';
    if (s) setStatusFilter(normalizeOrderStatus(s));
  }, [search]);

  const filters = () => ({ q: q.trim(), status, channel, date_from: dateFrom, date_to: dateTo });

  async function refresh() {
    const r = await apiPage<Order>(`/orders/admin/orders${buildQs({ ...filters(), limit: 100 })}`);
    setOrders(r.items);
    setTotal(r.total);
    setNext(r.next);
    setSelected(new Set());
  }

  async function loadMore() {
    if (!next) return;
    setLoadingMore(true);
    try {
      const r = await apiPage<Order>(`/orders/admin/orders${buildQs({ ...filters(), limit: 100, before_id: next })}`);
      setOrders((xs) => [...xs, ...r.items.filter((o) => !xs.some((x) => x.id === o.id))]);
      setNext(r.next);
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
    finally { setLoadingMore(false); }
  }

  async function exportCsv() {
    try {
      await downloadCsv(`/orders/admin/orders/export.csv${buildQs(filters())}`, `${BRAND.key}-orders-${todayStamp()}.csv`);
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
  }

  function toggle(id: number) {
    setSelected((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  }

  async function applyBulk() {
    if (!bulkTo || !selected.size) return;
    const destructive = bulkTo === 'rejected' || bulkTo === 'cancelled';
    const answer = await confirm({
      title: `تغییر وضعیت ${selected.size} سفارش`,
      message: `وضعیت سفارش‌های انتخاب‌شده به «${statusFa(ORDER_STATUS_FA, bulkTo)}» تغییر می‌کند. سفارش‌هایی که این تغییر برایشان مجاز نیست، بدون تغییر می‌مانند.`,
      danger: destructive,
      reason: destructive ? 'required' : 'optional',
      confirmLabel: 'اعمال',
    });
    if (answer === false) return;
    setBulkBusy(true);
    try {
      const r = await api<{ ok: number[]; failed: { id: number; error: string }[] }>(`/orders/admin/orders/bulk-status`, {
        method: 'POST',
        body: JSON.stringify({ ids: Array.from(selected), status: bulkTo, note: typeof answer === 'string' ? answer : '' }),
      });
      if (r.ok.length) toast.push(`${r.ok.length} سفارش به‌روز شد`, 'ok');
      if (r.failed.length) toast.push(`${r.failed.length} سفارش تغییر نکرد: ${r.failed.slice(0, 3).map((f) => `#${f.id} ${f.error}`).join('، ')}`, 'danger');
      setBulkTo('');
      await refresh();
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
    finally { setBulkBusy(false); }
  }

  useEffect(() => {
    if (!ready) return;
    const tmr = setTimeout(() => { refresh().catch((e) => toast.push(String(e.message || e), 'danger')); }, 250);
    return () => clearTimeout(tmr);
  }, [ready, q, status, channel, dateFrom, dateTo]); // eslint-disable-line

  async function openInvoice(id: number) {
    setInvoiceId(id);
    setInvoiceHtml('در حال بارگذاری…');
    try {
      const res = await authFetch(`/orders/admin/orders/${id}/invoice.html`);
      setInvoiceHtml(await res.text());
    } catch (e: any) {
      setInvoiceHtml(String(e.message || e));
    }
  }

  const pendingCount = useMemo(
    () => orders.filter((o) => normalizeOrderStatus(o.status) === 'pending').length,
    [orders],
  );

  const byStatus = useMemo(() => {
    const m: Record<string, Order[]> = {};
    for (const c of COLS) m[c.key] = [];
    m.other = [];
    for (const o of orders) {
      const k = normalizeOrderStatus(o.status);
      if (m[k]) m[k].push(o);
      else m.other.push(o);
    }
    return m;
  }, [orders]);

  if (!ready) return <p className="muted">…</p>;

  return (
    <div className="stack fade-up">
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
        <h1 style={{ margin: 0 }}>{t.admin.orders}</h1>
        <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
          <input className="input" style={{ width: 220 }} placeholder="جستجوی شماره، پیگیری، آدرس…" value={q} onChange={(e) => setQ(e.target.value)} />
          <select className="input" style={{ width: 'auto' }} value={status} onChange={(e) => setStatusFilter(e.target.value)} aria-label="فیلتر وضعیت">
            <option value="">همه وضعیت‌ها</option>
            {ORDER_STATUSES.map((s) => <option key={s} value={s}>{statusFa(ORDER_STATUS_FA, s)}</option>)}
          </select>
          <button type="button" className={`chip ${view === 'kanban' ? 'active' : ''}`} onClick={() => setView('kanban')}>کانبان</button>
          <button type="button" className={`chip ${view === 'list' ? 'active' : ''}`} onClick={() => setView('list')}>لیست</button>
        </div>
      </div>

      <div className="row list-filters" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
        <label className="stack" style={{ gap: 2 }}>
          <span className="label">از تاریخ</span>
          <select className="input" style={{ width: 'auto' }} value={channel} aria-label="کانال فروش"
            onChange={(event) => setChannel(event.target.value)}>
            <option value="">همهٔ کانال‌ها</option><option value="retail">خرده</option><option value="wholesale">عمده</option>
          </select>
          <input type="date" className="input" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} aria-label="از تاریخ" />
        </label>
        <label className="stack" style={{ gap: 2 }}>
          <span className="label">تا تاریخ</span>
          <input type="date" className="input" value={dateTo} onChange={(e) => setDateTo(e.target.value)} aria-label="تا تاریخ" />
        </label>
        {(dateFrom || dateTo) && <button type="button" className="btn sm ghost" onClick={() => { setDateFrom(''); setDateTo(''); }}>پاک کردن تاریخ</button>}
        <span className="muted" style={{ marginInlineStart: 'auto' }}>
          {total != null ? `${orders.length.toLocaleString('fa-IR')} از ${total.toLocaleString('fa-IR')} سفارش` : ''}
        </span>
        <button type="button" className="btn sm secondary" onClick={exportCsv}>خروجی Excel (CSV)</button>
      </div>

      <div className="admin-tabs">
        <button type="button" className={`chip ${status === 'pending' ? 'active' : ''}`} onClick={() => setStatusFilter(status === 'pending' ? '' : 'pending')}>
          در انتظار پذیرش <span className="muted">({status === '' || status === 'pending' ? pendingCount : '…'})</span>
        </button>
        <button type="button" className={`chip ${status === 'rejected' ? 'active' : ''}`} onClick={() => setStatusFilter(status === 'rejected' ? '' : 'rejected')}>ردشده</button>
        <button type="button" className={`chip ${status === 'cancelled' ? 'active' : ''}`} onClick={() => setStatusFilter(status === 'cancelled' ? '' : 'cancelled')}>لغوشده</button>
      </div>

      {view === 'kanban' && (
        <div className="row" style={{ alignItems: 'flex-start', gap: 12, overflowX: 'auto' }}>
          {COLS.map((col) => (
            <div key={col.key} className="card stack" style={{ minWidth: 220, flex: '1 1 200px', background: 'var(--surface-2, #fcfaf8)' }}>
              <strong>{col.label} <span className="muted">({byStatus[col.key]?.length || 0})</span></strong>
              {(byStatus[col.key] || []).map((o) => (
                <div key={o.id} className="card stack" style={{ padding: 10 }}>
                  <div className="row" style={{ justifyContent: 'space-between' }}>
                    <strong>#{o.id}</strong>
                    <span className="muted" style={{ fontSize: 12 }}>{formatJalali(o.created_at)}</span>
                  </div>
                  <div>{formatToman(o.total_toman)}</div>
                  <div className="muted" style={{ fontSize: 12 }}>{names[o.user_id]?.full_name || names[o.user_id]?.email || `کاربر ${o.user_id}`}</div>
                  {o.paid_at ? <span className="badge ok">پرداخت‌شده</span> : <span className="badge muted">پرداخت نشده</span>}
                  <div className="row" style={{ gap: 6 }}>
                    <Link className="btn sm" href={`/orders/${o.id}`}>جزئیات و اقدام</Link>
                    <button type="button" className="btn sm secondary" onClick={() => openInvoice(o.id)}>فاکتور</button>
                  </div>
                </div>
              ))}
            </div>
          ))}
        </div>
      )}

      {view === 'list' && (
        <div className="row bulk-bar" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <span className="muted">{selected.size ? `${selected.size.toLocaleString('fa-IR')} انتخاب‌شده` : 'برای تغییر گروهی، سفارش‌ها را انتخاب کنید'}</span>
          <select className="input" style={{ width: 'auto' }} value={bulkTo} onChange={(e) => setBulkTo(e.target.value)} aria-label="وضعیت جدید" disabled={!selected.size}>
            <option value="">وضعیت جدید…</option>
            {ORDER_STATUSES.filter((s) => s !== 'pending' && s !== 'shipped').map((s) => <option key={s} value={s}>{statusFa(ORDER_STATUS_FA, s)}</option>)}
          </select>
          <button type="button" className="btn sm" disabled={!selected.size || !bulkTo || bulkBusy} onClick={applyBulk}>{bulkBusy ? '…' : 'اعمال روی انتخاب‌شده‌ها'}</button>
          {selected.size > 0 && <button type="button" className="btn sm ghost" onClick={() => setSelected(new Set())}>لغو انتخاب</button>}
        </div>
      )}

      {view === 'list' && (
        <div className="card table-wrap">
          <ResponsiveTable className="table">
            <thead><tr>
              <th style={{ width: 36 }}>
                <input type="checkbox" aria-label="انتخاب همه"
                  checked={orders.length > 0 && selected.size === orders.length}
                  onChange={(e) => setSelected(e.target.checked ? new Set(orders.map((o) => o.id)) : new Set())} />
              </th>
              <th>#</th><th>مشتری</th><th>مبلغ</th><th>وضعیت</th><th>پرداخت</th><th>پیگیری</th><th>تاریخ</th><th scope="col">عملیات</th></tr></thead>
            <tbody>
              {orders.map((o) => (
                <tr key={o.id} className={selected.has(o.id) ? 'is-selected' : ''}>
                  <td><input type="checkbox" aria-label={`انتخاب سفارش ${o.id}`} checked={selected.has(o.id)} onChange={() => toggle(o.id)} /></td>
                  <td>{o.id}</td>
                  <td title={names[o.user_id]?.email || ''}>{names[o.user_id]?.full_name || names[o.user_id]?.email || `کاربر ${o.user_id}`}</td>
                  <td>{formatToman(o.total_toman)}</td>
                  <td>
                    <span className="status-chip" data-tone={sharedOrderStatus[o.status]?.tone ?? sharedOrderStatus[normalizeOrderStatus(o.status)]?.tone ?? 'info'}>
                      {statusFa(ORDER_STATUS_FA, o.status)}
                    </span>
                  </td>
                  <td>{o.paid_at ? 'پرداخت‌شده' : '—'}</td>
                  <td>{o.tracking_code || '—'}</td>
                  <td>{formatJalali(o.created_at)}</td>
                  <td>
                    <div className="row" style={{ gap: 6 }}>
                      <Link className="btn sm" href={`/orders/${o.id}`}>جزئیات</Link>
                      <button type="button" className="btn sm secondary" onClick={() => openInvoice(o.id)}>فاکتور</button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </ResponsiveTable>
        </div>
      )}

      {next && (
        <div className="row" style={{ justifyContent: 'center' }}>
          <button type="button" className="btn secondary" onClick={loadMore} disabled={loadingMore}>{loadingMore ? '…' : 'نمایش سفارش‌های قدیمی‌تر'}</button>
        </div>
      )}

      {invoiceId && (
        <div className="card stack">
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <strong>فاکتور #{invoiceId}</strong>
            <button type="button" className="btn sm ghost" onClick={() => setInvoiceId(null)}>بستن</button>
          </div>
          <iframe title="invoice" srcDoc={invoiceHtml} style={{ width: '100%', minHeight: 420, border: '1px solid #ddd', borderRadius: 8 }} />
          <button type="button" className="btn sm" onClick={() => {
            const w = window.open('', '_blank');
            if (w) { w.document.write(invoiceHtml); w.document.close(); w.focus(); w.print(); }
          }}>چاپ</button>
        </div>
      )}
    </div>
  );
}

export default function OrdersPageWrapped() {
  return (
    <Suspense fallback={<p className="muted">…</p>}>
      <OrdersPage />
    </Suspense>
  );
}
