'use client';
import ResponsiveTable from '@/components/admin/ResponsiveTable';
import { BRAND } from '@/lib/brand';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { formatJalali, formatToman } from '@/lib/i18n';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import { useToast } from '@/context/ToastContext';
import { apiPage, downloadCsv, qs, todayStamp } from '@/lib/listing';
import { useUserNames } from '@/hooks/useUserNames';
import DateRange from '@/components/admin/DateRange';
import { Suspense } from 'react';

type Q = {
  id: number; quote_number: string; version: number; status: string; status_fa: string;
  total_toman: number; consultation_id: number; user_id: number; sent_at?: string | null; created_at?: string | null;
  renewal_requested_at?: string | null; reserve_inventory?: boolean;
};

const STATUS_CHIPS: [string, string][] = [
  ['', 'همه'], ['draft', 'پیش‌نویس'], ['sent', 'ارسال‌شده'], ['changes_requested', 'درخواست تغییر'],
  ['expired', 'منقضی'], ['accepted', 'تأییدشده'], ['rejected', 'ردشده'],
];

function Inner() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const sp = useSearchParams();
  const consult = sp.get('consultation_id') || '';
  const [rows, setRows] = useState<Q[]>([]);
  const [status, setStatus] = useState('');
  const [search, setSearch] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [total, setTotal] = useState<number | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const names = useUserNames(rows.map((r) => r.user_id));

  const filters = () => ({ status, consultation_id: consult, q: search.trim(), date_from: from, date_to: to });

  useEffect(() => {
    if (!ready) return;
    const t = setTimeout(() => {
      apiPage<Q>(`/orders/admin/quotes${qs({ ...filters(), limit: 100 })}`)
        .then((r) => { setRows(r.items); setTotal(r.total); setNext(r.next); })
        .catch((e) => { setRows([]); toast.push(String(e.message || e), 'danger'); });
    }, 250);
    return () => clearTimeout(t);
  }, [ready, status, consult, search, from, to]); // eslint-disable-line

  async function more() {
    if (!next) return;
    setBusy(true);
    try {
      const r = await apiPage<Q>(`/orders/admin/quotes${qs({ ...filters(), limit: 100, before_id: next })}`);
      setRows((xs) => [...xs, ...r.items.filter((x) => !xs.some((y) => y.id === x.id))]);
      setNext(r.next);
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
    finally { setBusy(false); }
  }

  async function exportCsv() {
    try { await downloadCsv(`/orders/admin/quotes/export.csv${qs(filters())}`, `${BRAND.key}-quotes-${todayStamp()}.csv`); }
    catch (e: any) { toast.push(String(e.message || e), 'danger'); }
  }

  if (!ready) return <p className="muted">…</p>;
  return (
    <div className="stack fade-up">
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <h1 style={{ margin: 0 }}>پیش‌فاکتورها</h1>
        <input className="input" style={{ width: 220 }} aria-label="جستجوی پیش‌فاکتورها" placeholder="جستجوی شماره پیش‌فاکتور…" value={search} onChange={(e) => setSearch(e.target.value)} />
      </div>
      <div className="row" style={{ flexWrap: 'wrap', gap: 8 }}>
        {STATUS_CHIPS.map(([s, label]) => (
          <button key={s || 'all'} type="button" className={`chip ${status === s ? 'active' : ''}`} onClick={() => setStatus(s)}>{label}</button>
        ))}
      </div>
      <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'flex-end', justifyContent: 'space-between' }}>
        <DateRange from={from} to={to} onChange={(a, b) => { setFrom(a); setTo(b); }} />
        <div className="row" style={{ gap: 8, alignItems: 'center' }}>
          <span className="muted">{total != null ? `${rows.length.toLocaleString('fa-IR')} از ${total.toLocaleString('fa-IR')}` : ''}</span>
          <button type="button" className="btn sm secondary" onClick={exportCsv}>خروجی Excel (CSV)</button>
        </div>
      </div>
      <div className="card table-wrap">
        <ResponsiveTable className="table">
          <thead><tr><th>شماره</th><th>نسخه</th><th>وضعیت</th><th>مبلغ</th><th>مشتری</th><th>مشاوره</th><th>تاریخ</th><th scope="col">عملیات</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td dir="ltr" style={{ textAlign: 'right' }}>{r.quote_number}{r.renewal_requested_at ? <span className="badge">تمدید</span> : null}{r.reserve_inventory ? <span className="badge">رزرو</span> : null}</td>
                <td>{r.version}</td>
                <td>{r.status_fa}</td>
                <td>{formatToman(r.total_toman)}</td>
                <td>{names[r.user_id]?.full_name || names[r.user_id]?.email || `کاربر ${r.user_id}`}</td>
                <td>#{r.consultation_id}</td>
                <td>{r.created_at ? formatJalali(r.created_at) : '—'}</td>
                <td><Link href={`/quotes/${r.id}`}>مشاهده</Link></td>
              </tr>
            ))}
          </tbody>
        </ResponsiveTable>
        {!rows.length && <p className="muted">موردی نیست</p>}
      </div>
      {next && (
        <div className="row" style={{ justifyContent: 'center' }}>
          <button type="button" className="btn secondary" onClick={more} disabled={busy}>{busy ? '…' : 'نمایش موارد قدیمی‌تر'}</button>
        </div>
      )}
    </div>
  );
}

export default function QuotesListPage() {
  return <Suspense fallback={<p className="muted">…</p>}><Inner /></Suspense>;
}
