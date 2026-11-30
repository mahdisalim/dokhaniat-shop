'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { vapi, vblobUrl } from '@/lib/api';
import { useVendor } from '@/components/useVendor';
import { Empty, Loading } from '@/components/States';
import Msg from '@/components/Msg';

type Status = 'requested' | 'approved' | 'rejected' | 'suspended' | 'withdrawn';
type Action = 'approve' | 'reject' | 'suspend' | 'reactivate';
type Detail = {
  id: number; business_name: string; business_type: string; city: string; status: Status;
  buyer_note?: string; reason?: string; profile_updated: boolean; license_expired?: boolean;
  documents?: { id: number; kind: string }[];
};
const labels: Record<Action, string> = { approve: 'تأیید', reject: 'رد', suspend: 'تعلیق', reactivate: 'فعال‌سازی' };

function RequestCard({ row, onChange }: { row: Detail; onChange: () => void }) {
  const [detail, setDetail] = useState<Detail | null>(null);
  const [decision, setDecision] = useState<Action | null>(null);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const current = detail || row;
  const path = `/wholesale-requests/${row.id}`;

  function load() {
    setError('');
    vapi<Detail>(path).then(setDetail).catch((err: Error) => setError(err.message));
  }

  async function download(id: number) {
    try {
      const url = await vblobUrl(`/vendor${path}/documents/${id}`);
      const link = document.createElement('a');
      link.href = url;
      link.download = 'business-document';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function act(action: Action) {
    setBusy(true);
    setError('');
    try {
      await vapi(path + '/decision', { method: 'POST', body: JSON.stringify({ action, reason: reason.trim() || null }) });
      setDecision(null);
      setReason('');
      setDetail(null);
      onChange();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return <article className="card stack">
    <h2>{current.business_name}</h2>
    <p>{current.city}</p>
    {current.profile_updated && <span className="vp-pill">پروفایل به‌روز شد</span>}
    {current.license_expired && <span className="vp-pill">مجوز منقضی</span>}
    {current.buyer_note && <p>{current.buyer_note}</p>}
    {current.reason && <p>{current.reason}</p>}
    {detail ? current.documents?.map((doc) => <button key={doc.id} type="button" className="btn ghost"
      onClick={() => void download(doc.id)}>دریافت مدرک {doc.kind}</button>) :
      <button type="button" className="btn secondary" onClick={load}>مشاهدهٔ درخواست و مدارک</button>}
    {detail && current.status === 'requested' && <div className="row">
      <button className="btn" disabled={busy} type="button" onClick={() => void act('approve')}>تأیید</button>
      <button className="btn danger" disabled={busy} type="button" onClick={() => setDecision('reject')}>رد</button>
    </div>}
    {detail && current.status === 'approved' && <button className="btn danger" type="button"
      disabled={busy} onClick={() => setDecision('suspend')}>تعلیق</button>}
    {detail && current.status === 'suspended' && <button className="btn" type="button"
      disabled={busy} onClick={() => void act('reactivate')}>فعال‌سازی</button>}
    {decision && <form className="stack" onSubmit={(event) => { event.preventDefault(); void act(decision); }}>
      <label className="stack">دلیل {labels[decision]}
        <textarea className="input" required maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} />
      </label>
      <button className="btn danger" disabled={busy || !reason.trim()}>{labels[decision]}</button>
      <button className="btn ghost" type="button" onClick={() => { setDecision(null); setReason(''); }}>انصراف</button>
    </form>}
    <Msg kind="err" text={error} />
  </article>;
}

export default function WholesaleBuyers() {
  const { profile } = useVendor({ needApproved: true });
  const [tab, setTab] = useState('requested');
  const [rows, setRows] = useState<Detail[] | null>(null);
  const [error, setError] = useState('');
  function load() {
    setError('');
    vapi<Detail[]>('/wholesale-requests').then(setRows).catch((err: Error) => setError(err.message));
  }
  useEffect(() => { if (profile?.wholesale_enabled) load(); }, [profile?.wholesale_enabled]);
  if (!profile) return <Loading />;
  if (!profile.wholesale_enabled) return <Link href="/orders">بازگشت به سفارش‌ها</Link>;

  const tabs = [
    ['requested', `درخواست‌های جدید (${(rows?.filter((row) => row.status === 'requested').length ?? 0).toLocaleString('fa-IR')})`],
    ['approved', 'تأییدشده'], ['closed', 'ردشده و تعلیق'],
  ];
  const filtered = rows?.filter((row) => tab === 'closed' ? ['rejected', 'suspended'].includes(row.status) : row.status === tab);
  return <div className="stack">
    <Link href="/orders">سفارش‌ها</Link>
    <h1>خریداران عمده</h1>
    <nav className="row" aria-label="وضعیت درخواست‌ها">
      {tabs.map(([value, label]) => <button className={`chip ${tab === value ? 'active' : ''}`}
        aria-pressed={tab === value} onClick={() => setTab(value)} key={value}>{label}</button>)}
    </nav>
    {error && <><Msg kind="err" text={error} /><button className="btn secondary" onClick={load}>تلاش دوباره</button></>}
    {!rows && !error && <Loading />}
    {filtered?.length === 0 && <Empty title="هنوز درخواستی ندارید. وقتی فروش عمده روشن باشد، خریداران از صفحهٔ کالاها درخواست می‌دهند." />}
    {filtered?.map((row) => <RequestCard key={row.id} row={row} onChange={load} />)}
  </div>;
}
