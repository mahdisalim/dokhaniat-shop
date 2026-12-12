'use client';

import { useEffect, useState } from 'react';
import { api, authFetch } from '@/lib/api';
import { FEATURES } from '@/lib/features';
import { formatJalali } from '@/lib/i18n';
import { NumberInput } from '@/components/ui/NumericInput';

type Profile = {
  id: number; business_name: string; city: string; blocked_by_admin: boolean; blocked_reason?: string;
  national_id_last4?: string; documents: { id: number; kind: string }[];
  decision_history?: { access_id: number; to_status: string; reason?: string; at: string }[];
  access_counts?: Record<string, number>;
};
type Relation = { id: number; vendor_id: number; profile_id: number; status: string };
const statuses: Record<string, string> = {
  requested: 'در انتظار تأیید فروشنده', approved: 'تأییدشده', rejected: 'ردشده', suspended: 'تعلیق', withdrawn: 'لغوشده',
};

export default function WholesaleBuyersPage() {
  const [profiles, setProfiles] = useState<Profile[] | null>(null);
  const [relations, setRelations] = useState<Relation[]>([]);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [query, setQuery] = useState('');
  const [vendor, setVendor] = useState('');
  const [status, setStatus] = useState('');
  const [reason, setReason] = useState('');
  const [identifier, setIdentifier] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const base = '/orders/admin/wholesale';

  function load() {
    setError('');
    const params = new URLSearchParams();
    if (vendor) params.set('vendor_id', vendor);
    if (status) params.set('status', status);
    Promise.all([api<Profile[]>(`${base}/profiles?q=${encodeURIComponent(query)}`), api<Relation[]>(`${base}/access?${params}`)])
      .then(([profiles, relations]) => { setProfiles(profiles); setRelations(relations); })
      .catch((err: Error) => setError(err.message));
  }
  useEffect(() => { if (FEATURES.wholesale) load(); }, []);

  function open(id: number) {
    setReason('');
    setIdentifier('');
    api<Profile>(`${base}/profiles/${id}`).then(setProfile).catch((err: Error) => setError(err.message));
  }

  async function act(action: 'block' | 'unblock' | 'reveal') {
    if (!profile || !reason.trim()) return;
    setError('');
    setBusy(true);
    try {
      const result = await api<Profile & { national_id?: string }>(`${base}/profiles/${profile.id}/${action}`, {
        method: 'POST', body: JSON.stringify({ reason }),
      });
      setReason('');
      if (action === 'reveal') setIdentifier(result.national_id || 'شناسه‌ای ثبت نشده است');
      else { setProfile({ ...profile, ...result }); load(); }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function download(id: number) {
    if (!profile) return;
    try {
      const result = await authFetch(`${base}/profiles/${profile.id}/documents/${id}/file`, { cache: 'no-store' });
      if (!result.ok) throw new Error('دریافت فایل ناموفق بود');
      const url = URL.createObjectURL(await result.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = 'business-document';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  if (!FEATURES.wholesale) return <p>فروش عمده فعال نیست</p>;
  return <div className="stack">
    <h1>خریداران عمده</h1>
    <form className="card row" onSubmit={(event) => { event.preventDefault(); load(); }}>
      <label className="stack">نام کسب‌وکار <input className="input" value={query} onChange={(event) => setQuery(event.target.value)} /></label>
      <label className="stack">شناسهٔ فروشنده <NumberInput ariaLabel="شناسهٔ فروشندهٔ خریدار عمده" min={1} value={vendor ? Number(vendor) : null}
        onChange={(value) => setVendor(value === null ? '' : String(value))} /></label>
      <label className="stack">وضعیت
        <select className="input" value={status} onChange={(event) => setStatus(event.target.value)}>
          <option value="">همه</option>
          {Object.entries(statuses).map(([key, label]) => <option value={key} key={key}>{label}</option>)}
        </select>
      </label>
      <button className="btn">جست‌وجو</button>
    </form>
    {error && <p role="alert">{error} <button className="btn secondary" onClick={load}>تلاش دوباره</button></p>}
    {!profiles && !error && <div className="card skeleton" style={{ height: 150 }} />}
    {profiles && <section className="card stack">
      <h2>پروفایل‌ها</h2>
      {!profiles.length && <p>پروفایلی پیدا نشد</p>}
      {profiles.map((item) => <button className="btn secondary" key={item.id} onClick={() => open(item.id)}>
        {item.business_name} · {item.city}{item.blocked_by_admin ? ' · مسدود' : ''}
      </button>)}
    </section>}
    {relations.length > 0 && <section className="card stack">
      <h2>درخواست‌ها</h2>
      {relations.map((item) => <button className="btn secondary" key={item.id} onClick={() => open(item.profile_id)}>
        فروشنده {item.vendor_id.toLocaleString('fa-IR')} · {statuses[item.status]}
      </button>)}
    </section>}
    {profile && <section className="card stack">
      <h2>{profile.business_name}</h2>
      <p>{profile.city}</p>
      {profile.blocked_reason && <p>{profile.blocked_reason}</p>}
      {profile.national_id_last4 && <p>چهار رقم آخر {profile.national_id_last4}</p>}
      {identifier && <p aria-live="polite"><bdi>{identifier}</bdi> <button className="btn ghost" onClick={() => setIdentifier('')}>پنهان کردن</button></p>}
      {profile.documents.map((doc) => <button className="btn secondary" key={doc.id} onClick={() => void download(doc.id)}>
        دریافت مدرک {doc.kind}
      </button>)}
      {!!profile.decision_history?.length && <ul>
        {profile.decision_history.map((item) => <li key={`${item.access_id}-${item.at}`}>
          {formatJalali(item.at)} · {statuses[item.to_status]} {item.reason}
        </li>)}
      </ul>}
      <label className="stack">دلیل اقدام <input className="input" value={reason} maxLength={500}
        onChange={(event) => setReason(event.target.value)} /></label>
      <div className="row">
        <button className="btn secondary" disabled={busy || !reason.trim()} onClick={() => void act('reveal')}>نمایش شناسهٔ کامل</button>
        <button className="btn danger" disabled={busy || !reason.trim()} onClick={() => void act(profile.blocked_by_admin ? 'unblock' : 'block')}>
          {profile.blocked_by_admin ? 'رفع مسدودی' : 'مسدودسازی اضطراری خریدار'}
        </button>
      </div>
    </section>}
  </div>;
}
