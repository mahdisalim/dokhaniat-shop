'use client';

import { FormEvent, useCallback, useEffect, useState } from 'react';
import { getAuth } from '@/lib/api';
import { creatorApi } from '@/lib/creator';
import { NumberInput } from '@/components/ui/NumericInput';

type Affiliate = { applied: boolean; id?: number; status?: string; kind?: string; payout_mode?: string;
  links?: { code: string; target_path: string; active: boolean }[] };
type Commission = { order_id: number; base_toman: number; rate_percent: number; rate_bp: number;
  platform_amount_toman: number; vendor_amount_toman: number; amount_toman: number; status: string };
type Report = { clicks: number; commissions: Commission[]; pending_toman: number; approved_toman: number };
type Invite = { id: number; vendor_id: number; scope: string; scope_id: number | null; rate_bp: number;
  terms_text_fa: string; status: string; starts_at: string | null; ends_at: string | null };

const toman = (value: number) => `${Number(value || 0).toLocaleString('fa-IR')} تومان`;
const statusFa: Record<string, string> = { pending: 'در انتظار', approved: 'تأییدشده', paid: 'پرداخت‌شده',
  payout_requested: 'درخواست پرداخت', payout_rejected: 'رد پرداخت', reversed: 'برگشت‌خورده',
  invited: 'دعوت‌شده', accepted: 'پذیرفته‌شده', declined: 'ردشده' };

export default function AffiliatePage() {
  const [affiliate, setAffiliate] = useState<Affiliate>();
  const [report, setReport] = useState<Report>();
  const [invites, setInvites] = useState<Invite[]>([]);
  const [ageConfirmed, setAgeConfirmed] = useState(false);
  const [targetPath, setTargetPath] = useState('/');
  const [productId, setProductId] = useState('');
  const [vendorId, setVendorId] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [siteOrigin, setSiteOrigin] = useState('');

  const load = useCallback(async () => {
    const current = await creatorApi<Affiliate>('/me/affiliate');
    setAffiliate(current);
    if (current.applied) {
      const [r, i] = await Promise.all([
        creatorApi<Report>('/me/affiliate/report'),
        creatorApi<Invite[]>('/me/affiliate/invites'),
      ]);
      setReport(r);
      setInvites(i);
    }
  }, []);

  useEffect(() => {
    setSiteOrigin(window.location.origin);
    if (!getAuth()) { location.replace('/login'); return; }
    void load().catch((error) => setMessage(error.message || 'دریافت اطلاعات همکاری در فروش انجام نشد'));
  }, [load]);

  async function apply() {
    setBusy(true); setMessage('');
    try {
      await creatorApi('/me/affiliate/apply', 'POST', { kind: 'creator', age_confirmed: ageConfirmed });
      await load();
      setMessage('درخواست همکاری ثبت شد. پس از تأیید مدیر، لینک‌ها فعال می‌شوند.');
    } catch (error: any) { setMessage(error.message || 'ثبت درخواست انجام نشد'); }
    finally { setBusy(false); }
  }

  async function createLink(event: FormEvent) {
    event.preventDefault(); setBusy(true); setMessage('');
    try {
      const body: Record<string, unknown> = { target_path: targetPath.trim() || '/' };
      if (productId) body.product_id = Number(productId);
      if (vendorId) body.vendor_id = Number(vendorId);
      await creatorApi('/me/affiliate/links', 'POST', body);
      setProductId(''); setVendorId('');
      await load();
      setMessage('لینک ساخته شد.');
    } catch (error: any) { setMessage(error.message || 'ساخت لینک انجام نشد'); }
    finally { setBusy(false); }
  }

  async function respond(inviteId: number, action: 'accept' | 'decline') {
    setBusy(true); setMessage('');
    try {
      await creatorApi(`/me/affiliate/invites/${inviteId}`, 'PUT', { action });
      await load();
    } catch (error: any) { setMessage(error.message || 'ثبت پاسخ دعوت انجام نشد'); }
    finally { setBusy(false); }
  }

  return <section className="stack">
    <h1>همکاری در فروش</h1>
    <p>وضعیت درخواست، لینک‌های معرفی، دعوت فروشگاه‌ها و کمیسیون‌های ثبت‌شده را ببینید.</p>
    {message && <p className="card" role="status">{message}</p>}
    {!affiliate?.applied ? <div className="card stack">
      <h2>درخواست همکاری</h2>
      <label className="row"><input type="checkbox" checked={ageConfirmed} onChange={(e) => setAgeConfirmed(e.target.checked)} /> تأیید می‌کنم شرایط سنی برنامه را دارم.</label>
      <button className="btn" disabled={busy || !ageConfirmed} onClick={() => void apply()}>ثبت درخواست</button>
    </div> : <>
      <div className="card stack">
        <h2>وضعیت حساب</h2>
        <p>وضعیت: {statusFa[affiliate.status || ''] || affiliate.status}</p>
        <p>روش تسویه: {affiliate.payout_mode === 'cash' ? 'نقدی' : 'امتیازی'}</p>
      </div>
      {affiliate.status === 'active' && <>
        <form className="card stack" onSubmit={createLink}>
          <h2>ساخت لینک معرفی</h2>
          <label className="label">مسیر مقصد<input className="input" value={targetPath} onChange={(e) => setTargetPath(e.target.value)} maxLength={500} placeholder="/product/123" /></label>
          <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 220px), 1fr))', gap: 12 }}>
            <label className="label">شناسه کالا، اختیاری<NumberInput ariaLabel="شناسهٔ کالای مقصد، اختیاری" min={1} value={productId ? Number(productId) : null} onChange={(value) => setProductId(value === null ? '' : String(value))} /></label>
            <label className="label">شناسه فروشگاه، فقط با دعوت پذیرفته‌شده<NumberInput ariaLabel="شناسهٔ فروشگاه مقصد، فقط با دعوت پذیرفته‌شده" min={1} value={vendorId ? Number(vendorId) : null} onChange={(value) => setVendorId(value === null ? '' : String(value))} /></label>
          </div>
          <button className="btn" disabled={busy}>ساخت لینک</button>
        </form>
        <div className="card stack">
          <h2>لینک‌های من</h2>
          {!affiliate.links?.length && <p className="muted">هنوز لینکی نساخته‌اید.</p>}
          {affiliate.links?.map((link) => <p key={link.code} dir="ltr">{`${siteOrigin}/r/${link.code}`} · {link.target_path} · {link.active ? 'فعال' : 'غیرفعال'}</p>)}
        </div>
        <div className="card stack">
          <h2>دعوت فروشگاه‌ها</h2>
          {!invites.length && <p className="muted">دعوتی ندارید.</p>}
          {invites.map((invite) => <article className="card stack" key={invite.id}>
            <p>فروشگاه {invite.vendor_id} · دامنه: {invite.scope}{invite.scope_id ? ` #${invite.scope_id}` : ''} · نرخ ویژه: {(invite.rate_bp / 100).toLocaleString('fa-IR')}٪</p>
            {invite.terms_text_fa && <p>{invite.terms_text_fa}</p>}
            {invite.starts_at && <p>شروع: {new Date(invite.starts_at).toLocaleDateString('fa-IR')}</p>}
            {invite.ends_at && <p>پایان: {new Date(invite.ends_at).toLocaleDateString('fa-IR')}</p>}
            <p>وضعیت: {statusFa[invite.status] || invite.status}</p>
            {invite.status === 'invited' && <div className="row">
              <button className="btn" disabled={busy} onClick={() => void respond(invite.id, 'accept')}>پذیرش دعوت</button>
              <button className="btn secondary" disabled={busy} onClick={() => void respond(invite.id, 'decline')}>رد دعوت</button>
            </div>}
          </article>)}
        </div>
        <div className="card stack">
          <h2>گزارش</h2>
          <p>کلیک‌ها: {Number(report?.clicks || 0).toLocaleString('fa-IR')}</p>
          <p>کمیسیون تأییدنشده: {toman(report?.pending_toman || 0)}</p>
          <p>کمیسیون قابل پرداخت: {toman(report?.approved_toman || 0)}</p>
          <div className="vp-table-wrap"><table><thead><tr><th>سفارش</th><th>مبنای محاسبه</th><th>درصد</th><th>سهم پلتفرم</th><th>سهم فروشگاه</th><th>کمیسیون</th><th>وضعیت</th></tr></thead>
            <tbody>{report?.commissions.map((row, i) => <tr key={`${row.order_id}-${i}`}>
              <td>{row.order_id.toLocaleString('fa-IR')}</td><td>{toman(row.base_toman)}</td>
              <td>{((row.rate_bp || row.rate_percent * 100) / 100).toLocaleString('fa-IR')}٪</td>
              <td>{toman(row.platform_amount_toman)}</td><td>{toman(row.vendor_amount_toman)}</td>
              <td>{toman(row.amount_toman)}</td><td>{statusFa[row.status] || row.status}</td>
            </tr>)}</tbody></table></div>
        </div>
      </>}
    </>}
  </section>;
}
