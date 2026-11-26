'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { api } from '@/lib/api';
import { formatJalali, formatToman } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import UserPicker from '@/components/admin/UserPicker';
import DateRange from '@/components/admin/DateRange';
import { apiPage, qs } from '@/lib/listing';
import { useConfirm } from '@/context/ConfirmContext';

type Consult = {
  id: number; status: string; contact_name?: string; phone?: string; note_fa?: string;
  created_at?: string; converted_order_id?: number | null; user_id?: number | null;
  package_snapshot?: { total_toman?: number; items?: unknown[]; tier?: string };
  email?: string; project_type?: string; project_type_fa?: string; section_slug?: string;
  details_fa?: { key: string; label_fa: string; value_fa: string }[];
  quotes?: { id: number; quote_number: string; version: number; status: string; status_fa: string }[];
};
type CType = { key: string; label_fa: string };
const STATUS_FA: Record<string, string> = { new: 'جدید', in_progress: 'در حال پیگیری', done: 'انجام‌شده', cancelled: 'لغوشده' };

const STATUSES = ['new', 'in_progress', 'done', 'cancelled'];

export default function ConsultationsPage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const router = useRouter();
  const [items, setItems] = useState<Consult[]>([]);
  const [filter, setFilter] = useState('');
  const [attachId, setAttachId] = useState<Record<number, string>>({});
  const [ptype, setPtype] = useState('');
  const [types, setTypes] = useState<CType[]>([]);
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [total, setTotal] = useState<number | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [moreBusy, setMoreBusy] = useState(false);
  const confirm = useConfirm();

  useEffect(() => {
    if (ready) api<CType[]>('/orders/consultations/types', { auth: false }).then((r) => setTypes(r || [])).catch(() => setTypes([]));
  }, [ready]);

  async function openQuote(c: Consult) {
    const uid = Number(attachId[c.id]) || c.user_id || undefined;
    try {
      if (uid && uid !== c.user_id) {
        await api(`/orders/admin/consultations/${c.id}`, { method: 'PATCH', body: JSON.stringify({ attach_user_id: uid }) });
      }
      const q = await api<{ id: number }>('/orders/admin/quotes', { method: 'POST', body: JSON.stringify({ consultation_id: c.id }) });
      router.push(`/quotes/${q.id}`);
    } catch (e: any) {
      toast.push(String(e.message || e), 'danger');
    }
  }

  const filters = () => ({ status: filter, project_type: ptype, date_from: from, date_to: to });

  async function refresh() {
    const r = await apiPage<Consult>(`/orders/admin/consultations${qs({ ...filters(), limit: 50 })}`);
    setItems(r.items);
    setTotal(r.total);
    setNext(r.next);
  }

  async function more() {
    if (!next) return;
    setMoreBusy(true);
    try {
      const r = await apiPage<Consult>(`/orders/admin/consultations${qs({ ...filters(), limit: 50, before_id: next })}`);
      setItems((xs) => [...xs, ...r.items.filter((x) => !xs.some((y) => y.id === x.id))]);
      setNext(r.next);
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
    finally { setMoreBusy(false); }
  }
  useEffect(() => { if (ready) refresh().catch((e) => toast.push(String(e.message || e), 'danger')); }, [ready, filter, ptype, from, to]); // eslint-disable-line

  async function patch(id: number, body: Record<string, unknown>) {
    if (body.status === 'cancelled' && !(await confirm({ title: `لغو درخواست مشاوره #${id}`, message: 'این درخواست به وضعیت «لغوشده» می‌رود.', danger: true, confirmLabel: 'لغو درخواست' }))) {
      await refresh();
      return;
    }
    if (body.lead_only && !(await confirm({ title: `بستن درخواست #${id} به‌عنوان لید`, message: 'درخواست بدون پیش‌فاکتور بسته می‌شود.', confirmLabel: 'بستن' }))) return;
    await api(`/orders/admin/consultations/${id}`, { method: 'PATCH', body: JSON.stringify(body) });
    toast.push('به‌روز شد', 'ok');
    await refresh();
  }

  if (!ready) return <p className="muted">…</p>;

  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>درخواست‌های مشاوره</h1>
      <p className="muted">برای صدور پیش‌فاکتور ابتدا مشتری را به درخواست وصل کنید. تبدیل مستقیم به سفارش حذف شده است.</p>
      <div className="row" style={{ flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
        <div className="row" style={{ flexWrap: 'wrap' }} role="group" aria-label="وضعیت">
          <button type="button" className={`chip ${!filter ? 'active' : ''}`} aria-pressed={!filter} onClick={() => setFilter('')}>همه</button>
          {STATUSES.map((s) => (
            <button key={s} type="button" className={`chip ${filter === s ? 'active' : ''}`} aria-pressed={filter === s} onClick={() => setFilter(s)}>{STATUS_FA[s] || s}</button>
          ))}
        </div>
        <label className="sr-only" htmlFor="ptype">نوع پروژه</label>
        <select id="ptype" className="input" style={{ width: 'auto', minWidth: 180 }} value={ptype} onChange={(e) => setPtype(e.target.value)}>
          <option value="">همهٔ انواع پروژه</option>
          {types.map((t) => <option key={t.key} value={t.key}>{t.label_fa}</option>)}
        </select>
      </div>
      <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'flex-end', justifyContent: 'space-between' }}>
        <DateRange from={from} to={to} onChange={(a, b) => { setFrom(a); setTo(b); }} />
        <span className="muted">{total != null ? `${items.length.toLocaleString('fa-IR')} از ${total.toLocaleString('fa-IR')}` : ''}</span>
      </div>
      <div className="stack">
        {items.map((c) => (
          <div key={c.id} className="card stack">
            <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
              <strong>#{c.id} · {c.contact_name || 'بدون نام'} <span className="badge">{c.project_type_fa || c.project_type || 'عمومی'}</span></strong>
              <span className="muted">{c.created_at ? formatJalali(c.created_at) : ''}</span>
            </div>
            <div className="row" style={{ flexWrap: 'wrap', gap: 12 }}>
              <span dir="ltr">{c.phone}</span>
              {c.email && <span dir="ltr">{c.email}</span>}
              {c.section_slug && <span className="muted">از: <span dir="ltr">{c.section_slug}</span></span>}
              <span className="muted">user: {c.user_id ?? 'مهمان'}</span>
              {c.package_snapshot?.total_toman != null && <span>{formatToman(c.package_snapshot.total_toman)}</span>}
              {c.converted_order_id && <span className="badge ok">سفارش {c.converted_order_id}</span>}
            </div>
            {!!c.details_fa?.length && (
              <dl className="consult-detail">
                {c.details_fa.map((d) => (
                  <div key={d.key} style={{ display: 'contents' }}><dt>{d.label_fa}</dt><dd>{d.value_fa}</dd></div>
                ))}
              </dl>
            )}
            {c.note_fa && <p style={{ margin: 0 }}>{c.note_fa}</p>}
            <div className="row" style={{ flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
              <select className="input" style={{ width: 'auto' }} aria-label="وضعیت" value={c.status} onChange={(e) => patch(c.id, { status: e.target.value })}>
                {STATUSES.map((s) => <option key={s} value={s}>{STATUS_FA[s] || s}</option>)}
              </select>
              <UserPicker
                valueId={attachId[c.id] ? Number(attachId[c.id]) : (c.user_id || null)}
                label="اتصال به مشتری"
                onChange={(u) => setAttachId({ ...attachId, [c.id]: u ? String(u.id) : '' })}
              />
              {c.quotes?.map((q) => (
                <Link key={q.id} className="btn sm secondary" href={`/quotes/${q.id}`}>مشاهده پیش‌فاکتور {q.quote_number}</Link>
              ))}
              <button type="button" className="btn sm" disabled={!(Number(attachId[c.id]) || c.user_id)}
                onClick={() => openQuote(c)}>
                ساخت پیش‌فاکتور
              </button>
              <button type="button" className="btn sm ghost" disabled={c.status === 'done'}
                onClick={() => patch(c.id, { lead_only: true })}>
                بستن به‌عنوان لید
              </button>
            </div>
          </div>
        ))}
      </div>
      {!items.length && <p className="muted">درخواستی نیست</p>}
      {next && (
        <div className="row" style={{ justifyContent: 'center' }}>
          <button type="button" className="btn secondary" onClick={more} disabled={moreBusy}>{moreBusy ? '…' : 'نمایش موارد قدیمی‌تر'}</button>
        </div>
      )}
    </div>
  );
}
