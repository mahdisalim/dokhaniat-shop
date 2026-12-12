'use client';

import { FormEvent, useEffect, useState } from 'react';
import { vapi } from '@/lib/api';
import { useVendor } from '@/components/useVendor';
import { NumberInput } from '@/components/ui/NumericInput';

type Creator = { partner_id: number; creator_user_id: number };
type Invite = { id: number; partner_id: number; creator_user_id: number | null; creator_status: string;
  scope: string; scope_id: number | null; rate_bp: number; terms_text_fa: string; status: string;
  starts_at: string | null; ends_at: string | null };

const statusFa: Record<string, string> = { invited: 'دعوت‌شده', accepted: 'پذیرفته‌شده', declined: 'ردشده' };
function iso(value: string) { return value ? new Date(value).toISOString() : null; }

export default function VendorAffiliatePage() {
  const { loading: vendorLoading, profile, error: vendorError } = useVendor({ needApproved: true });
  const [creators, setCreators] = useState<Creator[]>([]);
  const [invites, setInvites] = useState<Invite[]>([]);
  const [partnerId, setPartnerId] = useState('');
  const [scope, setScope] = useState('all');
  const [scopeId, setScopeId] = useState('');
  const [rateBp, setRateBp] = useState('');
  const [terms, setTerms] = useState('');
  const [startsAt, setStartsAt] = useState('');
  const [endsAt, setEndsAt] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);

  async function load() {
    const [active, rows] = await Promise.all([
      vapi<Creator[]>('/club/affiliate-creators'),
      vapi<Invite[]>('/club/affiliate-invites'),
    ]);
    setCreators(active); setInvites(rows);
    if (!partnerId && active[0]) setPartnerId(String(active[0].partner_id));
  }
  useEffect(() => { void load().catch((error) => setMessage(error.message || 'دریافت اطلاعات همکاری انجام نشد')); }, []);

  async function createInvite(event: FormEvent) {
    event.preventDefault(); setBusy(true); setMessage('');
    try {
      const body: Record<string, unknown> = {
        partner_id: Number(partnerId), scope, rate_bp: Number(rateBp), terms_text_fa: terms,
        starts_at: iso(startsAt), ends_at: iso(endsAt),
      };
      if (scope !== 'all') body.scope_id = Number(scopeId);
      await vapi('/club/affiliate-invites', { method: 'POST', body: JSON.stringify(body) });
      await load(); setMessage('دعوت برای تولیدکننده ثبت شد.');
    } catch (error: any) { setMessage(error.message || 'ثبت دعوت انجام نشد'); }
    finally { setBusy(false); }
  }

  if (vendorLoading || !profile) return <main className="container stack" role="status">{vendorError || 'در حال بررسی دسترسی…'}</main>;
  return <main className="container stack" style={{ paddingBlock: 28 }}>
    <h1>دعوت تولیدکننده برای همکاری در فروش</h1>
    {message && <p className="card" role="status">{message}</p>}
    <form className="card stack" onSubmit={createInvite}>
      <label className="label">تولیدکنندهٔ تأییدشده
        <select className="input" value={partnerId} onChange={(e) => setPartnerId(e.target.value)} required>
          {creators.map((creator) => <option key={creator.partner_id} value={creator.partner_id}>
            شناسهٔ همکار {creator.partner_id} · شناسهٔ کاربر {creator.creator_user_id}
          </option>)}
        </select>
      </label>
      <label className="label">محدودهٔ دعوت
        <select className="input" value={scope} onChange={(e) => { setScope(e.target.value); setScopeId(''); }}>
          <option value="all">همهٔ کالاهای فروشگاه</option><option value="category">یک دسته</option><option value="product">یک کالا</option>
        </select>
      </label>
      {scope !== 'all' && <label className="label">شناسهٔ {scope === 'category' ? 'دسته' : 'کالا'}
        <NumberInput ariaLabel="شناسهٔ فروشگاه برای دعوت" min={1} value={scopeId ? Number(scopeId) : null} onChange={(value) => setScopeId(value === null ? '' : String(value))} required />
      </label>}
      <label className="label">نرخ ویژه (نقطهٔ پایه، ۱۰۰ یعنی ۱٪)
        <NumberInput ariaLabel="نرخ کمیسیون دعوت بر حسب واحد پایه" min={1} max={10000} value={rateBp ? Number(rateBp) : null} onChange={(value) => setRateBp(value === null ? '' : String(value))} required />
      </label>
      <label className="label">شرایطی که تولیدکننده باید ببیند
        <textarea className="input" rows={3} maxLength={2000} value={terms} onChange={(e) => setTerms(e.target.value)} />
      </label>
      <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 220px), 1fr))', gap: 12 }}>
        <label className="label">شروع، اختیاری<input className="input" type="datetime-local" value={startsAt} onChange={(e) => setStartsAt(e.target.value)} /></label>
        <label className="label">پایان، اختیاری<input className="input" type="datetime-local" value={endsAt} onChange={(e) => setEndsAt(e.target.value)} /></label>
      </div>
      <button className="btn" disabled={busy || creators.length === 0 || !rateBp || (scope !== 'all' && !scopeId)}>ارسال دعوت</button>
    </form>
    <section className="card stack">
      <h2>دعوت‌های ثبت‌شده</h2>
      {!invites.length && <p className="muted">دعوتی ثبت نشده است.</p>}
      {invites.map((row) => <article className="card stack" key={row.id}>
        <p>همکار {row.partner_id} · {row.scope}{row.scope_id ? ` #${row.scope_id}` : ''} · {(row.rate_bp / 100).toLocaleString('fa-IR')}٪</p>
        {row.terms_text_fa && <p>{row.terms_text_fa}</p>}
        <p>وضعیت: {statusFa[row.status] || row.status}</p>
      </article>)}
    </section>
  </main>;
}
