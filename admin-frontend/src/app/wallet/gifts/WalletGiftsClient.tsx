'use client';

import { FormEvent, useCallback, useEffect, useMemo, useState } from 'react';
import { api } from '@/lib/api';
import { formatJalali } from '@/lib/jalali-display';
import { jalaliDateToIso } from '@/lib/jalali-date';
import { MoneyInput, NumberInput } from '@/components/ui/NumericInput';

type Holder = 'customer' | 'vendor' | 'creator';
type Trigger = 'topup_bonus' | 'manual_grant';
type Campaign = {
  id: number; name_fa: string; holder_types: Holder[]; trigger: Trigger; bonus_bp: number | null;
  fixed_amount: number | null; min_topup_toman: number | null; max_bonus_per_txn: number | null;
  max_bonus_per_holder: number | null; total_budget_toman: number | null; spent_toman: number;
  starts_on: string; ends_on: string; gift_valid_days: number | null; active: boolean;
};
type Grant = {
  id: number; campaign_id: number; holder_type: Holder; holder_id: string; amount_toman: number;
  status: string; requested_by: string; created_at: string | null;
};

const holders: { value: Holder; label: string }[] = [
  { value: 'customer', label: 'مشتری' }, { value: 'vendor', label: 'فروشنده' }, { value: 'creator', label: 'تولیدکننده' },
];
const money = (value: number | null) => value === null ? '—' : `${new Intl.NumberFormat('fa-IR').format(value)} تومان`;
const dateFa = (value: string | null) => value ? formatJalali(`${value}T12:00:00Z`) : '—';
const emptyNumber = (value: string) => value.trim() === '' ? null : Number(value);

export default function WalletGiftsClient() {
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [grants, setGrants] = useState<Grant[]>([]);
  const [name, setName] = useState('');
  const [targetTypes, setTargetTypes] = useState<Holder[]>(['customer']);
  const [trigger, setTrigger] = useState<Trigger>('topup_bonus');
  const [fixedAmount, setFixedAmount] = useState('');
  const [bonusBp, setBonusBp] = useState('');
  const [minimum, setMinimum] = useState('');
  const [perTxn, setPerTxn] = useState('');
  const [perHolder, setPerHolder] = useState('');
  const [budget, setBudget] = useState('');
  const [validDays, setValidDays] = useState('');
  const [startsOn, setStartsOn] = useState('');
  const [endsOn, setEndsOn] = useState('');
  const [active, setActive] = useState(false);
  const [grantCampaignId, setGrantCampaignId] = useState('');
  const [grantHolderType, setGrantHolderType] = useState<Holder>('customer');
  const [grantHolderId, setGrantHolderId] = useState('');
  const [grantRequestKey, setGrantRequestKey] = useState('');
  const [rejectReasons, setRejectReasons] = useState<Record<number, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const reload = useCallback(async () => {
    setError('');
    try {
      const [campaignResult, grantResult] = await Promise.all([
        api<{ campaigns: Campaign[] }>('/wallet/admin/gift-campaigns'),
        api<{ grants: Grant[] }>('/wallet/admin/gift-grants?status=proposed'),
      ]);
      setCampaigns(campaignResult.campaigns || []);
      setGrants(grantResult.grants || []);
      if (!grantCampaignId) {
        const manual = (campaignResult.campaigns || []).find((item) => item.trigger === 'manual_grant');
        if (manual) setGrantCampaignId(String(manual.id));
      }
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'اطلاعات کمپین‌ها بارگذاری نشد.'); }
  }, [grantCampaignId]);

  useEffect(() => { void reload(); }, [reload]);

  const selectedCampaign = useMemo(() => campaigns.find((item) => String(item.id) === grantCampaignId), [campaigns, grantCampaignId]);

  useEffect(() => {
    if (selectedCampaign && !selectedCampaign.holder_types.includes(grantHolderType)) {
      setGrantHolderType(selectedCampaign.holder_types[0] || 'customer');
    }
  }, [selectedCampaign, grantHolderType]);

  async function submitCampaign(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(''); setNotice('');
    try {
      const fixed = emptyNumber(fixedAmount);
      const bp = trigger === 'manual_grant' ? null : emptyNumber(bonusBp);
      const optionalNumber = (value: string) => {
        const parsed = emptyNumber(value);
        if (parsed !== null && (!Number.isSafeInteger(parsed) || parsed <= 0)) throw new Error('محدودیت‌ها را به‌صورت عدد صحیح مثبت وارد کنید.');
        return parsed;
      };
      if (!targetTypes.length) throw new Error('حداقل یک نوع دارنده را انتخاب کنید.');
      if (trigger === 'manual_grant' && fixed === null) throw new Error('برای هدیهٔ دستی، مبلغ ثابت لازم است.');
      if ((fixed === null) === (bp === null)) throw new Error('دقیقاً یکی از مبلغ ثابت یا درصد هدیه را وارد کنید.');
      for (const value of [fixed, bp]) if (value !== null && (!Number.isSafeInteger(value) || value <= 0)) throw new Error('مبلغ یا درصد هدیه باید عدد صحیح مثبت باشد.');
      const payload = {
        name_fa: name.trim(), holder_types: targetTypes, trigger,
        fixed_amount: fixed, bonus_bp: bp,
        min_topup_toman: trigger === 'topup_bonus' ? optionalNumber(minimum) : null,
        max_bonus_per_txn: optionalNumber(perTxn), max_bonus_per_holder: optionalNumber(perHolder),
        total_budget_toman: optionalNumber(budget), gift_valid_days: optionalNumber(validDays),
        starts_on: jalaliDateToIso(startsOn), ends_on: jalaliDateToIso(endsOn), active,
      };
      const created = await api<Campaign>('/wallet/admin/gift-campaigns', { method: 'POST', body: JSON.stringify(payload) });
      setNotice(`کمپین «${created.name_fa}» ثبت شد.`);
      setName(''); setFixedAmount(''); setBonusBp(''); setMinimum(''); setPerTxn(''); setPerHolder('');
      setBudget(''); setValidDays(''); setStartsOn(''); setEndsOn(''); setActive(false);
      await reload();
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'ثبت کمپین انجام نشد.'); }
    finally { setBusy(false); }
  }

  async function toggleActive(campaign: Campaign) {
    setBusy(true); setError(''); setNotice('');
    try {
      await api(`/wallet/admin/gift-campaigns/${campaign.id}/active`, {
        method: 'PUT', body: JSON.stringify({ active: !campaign.active }),
      });
      setNotice(campaign.active ? 'کمپین غیرفعال شد.' : 'کمپین فعال شد.');
      await reload();
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'تغییر وضعیت انجام نشد.'); }
    finally { setBusy(false); }
  }

  async function submitGrant(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedCampaign) { setError('ابتدا کمپین هدیهٔ دستی را انتخاب کنید.'); return; }
    setBusy(true); setError(''); setNotice('');
    try {
      const grant = await api<Grant>(`/wallet/admin/gift-campaigns/${selectedCampaign.id}/grants`, {
        method: 'POST', body: JSON.stringify({ holder_type: grantHolderType, holder_id: grantHolderId.trim(), request_key: grantRequestKey || crypto.randomUUID() }),
      });
      setGrantRequestKey('');
      setGrantHolderId('');
      setNotice(grant.status === 'proposed' ? 'درخواست هدیه برای بررسی ثبت شد.' : 'هدیه به کیف پول اضافه شد.');
      await reload();
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'ثبت هدیه انجام نشد.'); }
    finally { setBusy(false); }
  }

  async function decideGrant(grant: Grant, status: 'approved' | 'rejected') {
    const reason_fa = rejectReasons[grant.id] || '';
    if (status === 'rejected' && reason_fa.trim().length < 3) { setError('برای رد درخواست، دلیل کوتاهی بنویسید.'); return; }
    setBusy(true); setError(''); setNotice('');
    try {
      await api(`/wallet/admin/gift-grants/${grant.id}/decision`, {
        method: 'PUT', body: JSON.stringify({ status, reason_fa }),
      });
      setNotice(status === 'approved' ? 'هدیه تأیید و به کیف پول اضافه شد.' : 'درخواست هدیه رد شد و بودجه آزاد شد.');
      await reload();
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'بررسی درخواست انجام نشد.'); }
    finally { setBusy(false); }
  }

  return <div className="admin-page stack" dir="rtl">
    <header className="page-head">
      <div><h1>کمپین‌های هدیهٔ کیف پول</h1><p className="muted">هدیه‌ها در سطل غیرقابل‌برداشت ثبت می‌شوند؛ تاریخ‌ها بر اساس روز تهران محاسبه می‌شوند.</p></div>
    </header>
    {error && <div className="notice error" role="alert">{error}</div>}
    {notice && <div className="notice success" role="status">{notice}</div>}

    <section className="card stack">
      <h2>ساخت کمپین</h2>
      <form className="stack" onSubmit={(event) => void submitCampaign(event)}>
        <label className="stack">نام کمپین
          <input className="input" value={name} onChange={(event) => setName(event.target.value)} minLength={2} maxLength={160} required />
        </label>
        <fieldset className="stack" style={{ border: 0, padding: 0, margin: 0 }}>
          <legend className="label">نوع دارنده</legend>
          <div className="row wrap">{holders.map((item) => <label className="row" key={item.value}>
            <input type="checkbox" checked={targetTypes.includes(item.value)} onChange={(event) => setTargetTypes((current) => event.target.checked
              ? [...current, item.value] : current.filter((value) => value !== item.value))} />{item.label}
          </label>)}</div>
        </fieldset>
        <label className="stack">نوع کمپین
          <select className="input" value={trigger} onChange={(event) => setTrigger(event.target.value as Trigger)}>
            <option value="topup_bonus">هدیه پس از شارژ تأییدشده</option>
            <option value="manual_grant">هدیهٔ دستی مدیر</option>
          </select>
        </label>
        <div className="row wrap">
          <label className="stack">مبلغ ثابت هدیه به تومان
            <MoneyInput ariaLabel="مبلغ ثابت هدیه به تومان" min={1} value={emptyNumber(fixedAmount)} onChange={(value) => setFixedAmount(value === null ? '' : String(value))} />
          </label>
          <label className="stack">درصد هدیه (واحد پایه؛ ۱۰۰ یعنی ۱٪)
            <NumberInput ariaLabel="درصد هدیه بر پایهٔ واحد پایه" min={1} value={emptyNumber(bonusBp)} onChange={(value) => setBonusBp(value === null ? '' : String(value))} disabled={trigger === 'manual_grant'} />
          </label>
          <label className="stack">حداقل مبلغ شارژ به تومان
            <MoneyInput ariaLabel="حداقل مبلغ شارژ به تومان" min={1} value={emptyNumber(minimum)} onChange={(value) => setMinimum(value === null ? '' : String(value))} disabled={trigger === 'manual_grant'} />
          </label>
        </div>
        <div className="row wrap">
          <label className="stack">سقف هدیه برای هر تراکنش
            <MoneyInput ariaLabel="سقف مبلغ هدیه برای هر تراکنش به تومان" min={1} value={emptyNumber(perTxn)} onChange={(value) => setPerTxn(value === null ? '' : String(value))} />
          </label>
          <label className="stack">سقف هدیه برای هر دارنده
            <MoneyInput ariaLabel="سقف مبلغ هدیه برای هر دارنده به تومان" min={1} value={emptyNumber(perHolder)} onChange={(value) => setPerHolder(value === null ? '' : String(value))} />
          </label>
          <label className="stack">بودجهٔ کل کمپین
            <MoneyInput ariaLabel="بودجهٔ کل کمپین به تومان" min={1} value={emptyNumber(budget)} onChange={(value) => setBudget(value === null ? '' : String(value))} />
          </label>
          <label className="stack">اعتبار هدیه به روز، خالی یعنی بدون انقضا
            <NumberInput ariaLabel="اعتبار هدیه به روز" min={1} value={emptyNumber(validDays)} onChange={(value) => setValidDays(value === null ? '' : String(value))} />
          </label>
        </div>
        <div className="row wrap">
          <label className="stack">شروع (شمسی، سال/ماه/روز)
            <input className="input" dir="ltr" placeholder="۱۴۰۵/۰۹/۲۰" value={startsOn} onChange={(event) => setStartsOn(event.target.value)} required />
          </label>
          <label className="stack">پایان (شمسی، روز پایانی هم شامل است)
            <input className="input" dir="ltr" placeholder="۱۴۰۵/۰۹/۳۰" value={endsOn} onChange={(event) => setEndsOn(event.target.value)} required />
          </label>
          <label className="row"><input type="checkbox" checked={active} onChange={(event) => setActive(event.target.checked)} />فعال باشد</label>
        </div>
        <button className="btn" disabled={busy}>{busy ? 'در حال ثبت…' : 'ثبت کمپین'}</button>
      </form>
    </section>

    <section className="card stack">
      <div className="section-head"><div><h2>کمپین‌ها</h2><p className="muted">سقف و بودجهٔ خالی یعنی محدودیتی برای آن مورد تنظیم نشده است.</p></div>
        <button className="btn secondary sm" disabled={busy} onClick={() => void reload()}>به‌روزرسانی</button></div>
      {!campaigns.length ? <p className="muted">کمپینی ثبت نشده است.</p> : campaigns.map((item) => (
        <article className="card stack" key={item.id}>
          <div className="row between wrap"><strong>{item.name_fa}</strong><span className="badge">{item.active ? 'فعال' : 'خاموش'}</span>
            <span>{item.trigger === 'topup_bonus' ? 'هدیهٔ شارژ' : 'هدیهٔ دستی'}</span>
            <span>{item.holder_types.map((holder) => holders.find((candidate) => candidate.value === holder)?.label || holder).join('، ')}</span>
            <button type="button" className={`btn sm ${item.active ? 'secondary' : ''}`} disabled={busy} onClick={() => void toggleActive(item)}>{item.active ? 'خاموش‌کردن' : 'فعال‌کردن'}</button>
          </div>
          <div className="row wrap muted"><span>بازه: {dateFa(item.starts_on)} تا {dateFa(item.ends_on)}</span>
            <span>هدیه: {item.fixed_amount !== null ? money(item.fixed_amount) : `${new Intl.NumberFormat('fa-IR').format(item.bonus_bp || 0)} واحد پایه`}</span>
            {item.min_topup_toman !== null && <span>حداقل شارژ: {money(item.min_topup_toman)}</span>}
            {item.total_budget_toman !== null && <span>بودجه: {money(item.spent_toman)} از {money(item.total_budget_toman)}</span>}
            {item.max_bonus_per_txn !== null && <span>سقف هر تراکنش: {money(item.max_bonus_per_txn)}</span>}
            {item.max_bonus_per_holder !== null && <span>سقف هر دارنده: {money(item.max_bonus_per_holder)}</span>}
            {item.gift_valid_days !== null && <span>مهلت خرج: {new Intl.NumberFormat('fa-IR').format(item.gift_valid_days)} روز</span>}
          </div>
        </article>
      ))}
    </section>

    <section className="card stack">
      <h2>اعطای دستی</h2>
      <p className="muted">مبلغ از تنظیم کمپین خوانده می‌شود و به موجودی قابل‌برداشت اضافه نمی‌شود.</p>
      <form className="row wrap" onSubmit={(event) => void submitGrant(event)}>
        <label className="stack">کمپین
          <select className="input" value={grantCampaignId} onChange={(event) => setGrantCampaignId(event.target.value)} required>
            {campaigns.filter((item) => item.trigger === 'manual_grant').map((item) => <option key={item.id} value={item.id}>{item.name_fa}</option>)}
          </select>
        </label>
        <label className="stack">نوع دارنده
          <select className="input" value={grantHolderType} onChange={(event) => setGrantHolderType(event.target.value as Holder)} required>
            {holders.filter((item) => !selectedCampaign || selectedCampaign.holder_types.includes(item.value)).map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
          </select>
        </label>
        <label className="stack">شناسهٔ دارنده
          <input className="input" value={grantHolderId} onChange={(event) => setGrantHolderId(event.target.value)} maxLength={128} required />
        </label>
        <button className="btn" disabled={busy || !selectedCampaign}>{busy ? 'در حال ثبت…' : 'ثبت هدیه'}</button>
      </form>
      {!campaigns.some((item) => item.trigger === 'manual_grant') && <p className="muted">برای اعطای دستی، ابتدا کمپین هدیهٔ دستی بسازید.</p>}
    </section>

    <section className="card stack">
      <h2>درخواست‌های در انتظار بررسی</h2>
      {!grants.length ? <p className="muted">درخواست معوقی وجود ندارد.</p> : grants.map((grant) => (
        <article className="card stack" key={grant.id}>
          <div className="row between wrap"><strong>{holders.find((item) => item.value === grant.holder_type)?.label} #{grant.holder_id}</strong>
            <span>{money(grant.amount_toman)}</span><span className="muted">درخواست‌دهنده: {grant.requested_by}</span></div>
          <div className="row wrap">
            <button className="btn sm" disabled={busy} onClick={() => void decideGrant(grant, 'approved')}>تأیید هدیه</button>
            <input className="input" aria-label={`دلیل رد هدیه ${grant.id}`} placeholder="دلیل رد به فارسی" value={rejectReasons[grant.id] || ''}
              onChange={(event) => setRejectReasons((current) => ({ ...current, [grant.id]: event.target.value }))} />
            <button className="btn danger sm" disabled={busy} onClick={() => void decideGrant(grant, 'rejected')}>رد درخواست</button>
          </div>
        </article>
      ))}
    </section>
  </div>;
}
