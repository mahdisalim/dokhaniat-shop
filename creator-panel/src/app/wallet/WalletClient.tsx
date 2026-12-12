'use client';

import { FormEvent, useEffect, useState } from 'react';
import { creatorApi } from '@/lib/creator';
import { MoneyInput, NumberInput } from '@/components/ui/NumericInput';
import PlatformOffersPanel from './PlatformOffersPanel';

type WalletEntry = { id: number; txn_id: number; kind: string; kind_fa: string; amount_toman: number; bucket: string; note_fa: string; created_at: string | null };
type Withdrawal = { id: number; amount_toman: number; status: string; iban_masked: string; review_note: string; created_at: string | null };
type WalletInfo = {
  balances: Record<string, number>;
  gift_campaigns?: { id: number; name_fa: string; trigger: string; starts_on: string; ends_on: string;
    gift_valid_days: number | null; min_topup_toman: number | null; bonus_bp: number | null; fixed_amount: number | null }[];
  entries: WalletEntry[];
  payouts: Withdrawal[];
  withdrawals_enabled: boolean;
  withdrawal_rules: { min_toman: number | null; max_per_day_toman: number | null; max_requests_per_day: number | null };
  payout_account: { iban_masked: string; holder_name: string; bank_name: string };
};
type Statement = {
  holder_type: string; holder_id: string; jalali_year: number; jalali_month: number;
  opening_by_bucket_toman: Record<string, number>; closing_by_bucket_toman: Record<string, number>;
  entries: { transaction_id: number; created_at: string; kind: string; reference_type: string | null;
    reference_id: string | null; bucket: string; amount_toman: number; note_fa: string }[];
};

const money = (value: number) => `${new Intl.NumberFormat('fa-IR').format(value || 0)} تومان`;
const statusFa: Record<string, string> = {
  requested: 'در انتظار بررسی', approved: 'تأییدشده', batched: 'در دستهٔ واریز', paid: 'واریز شد',
  failed: 'ناموفق', rejected: 'رد شد', cancelled: 'لغو شد', expired: 'منقضی شد',
};
const dateFa = (value: string | null) => value ? new Date(value).toLocaleDateString('fa-IR') : '—';
const jalaliDate = (value: string) => new Date(`${value}T12:00:00Z`).toLocaleDateString('fa-IR-u-ca-persian', { timeZone: 'UTC' });
const currentJalaliMonth = () => {
  const parts = new Intl.DateTimeFormat('en-US-u-ca-persian', { year: 'numeric', month: 'numeric', timeZone: 'Asia/Tehran' }).formatToParts(new Date());
  return { year: parts.find((part) => part.type === 'year')?.value || '1405', month: parts.find((part) => part.type === 'month')?.value || '1' };
};
const statementDate = (value: string) => new Intl.DateTimeFormat('fa-IR-u-ca-persian', {
  dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Tehran',
}).format(new Date(value));
const statementCell = (value: unknown) => {
  let text = String(value ?? '');
  if (/^[\t\r ]*[=+\-@]/.test(text)) text = `'${text}`;
  return `"${text.replace(/"/g, '""')}"`;
};
const escapeHtml = (value: unknown) => String(value ?? '').replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char] || char));
function saveStatement(statement: Statement, format: 'csv' | 'html') {
  const { jalali_year: year, jalali_month: month } = statement;
  const buckets = new Set([...Object.keys(statement.opening_by_bucket_toman), ...Object.keys(statement.closing_by_bucket_toman)]);
  const rows = statement.entries.map((entry) => [statementDate(entry.created_at), entry.transaction_id, entry.kind, entry.bucket,
    entry.amount_toman, `${entry.reference_type || ''}:${entry.reference_id || ''}`, entry.note_fa]);
  let content = '';
  let type = '';
  if (format === 'csv') {
    const fileRows = [
      ['صورت‌حساب کیف پول', `${year}/${month}`],
      ['مانده آغاز دوره', 'سطل', 'مبلغ تومان'],
      ...[...buckets].map((bucket) => ['مانده آغاز دوره', bucket, statement.opening_by_bucket_toman[bucket] || 0]),
      ['گردش', 'تاریخ و ساعت شمسی تهران', 'تراکنش', 'نوع', 'سطل', 'مبلغ تومان', 'مرجع', 'توضیحات'],
      ...rows,
      ['مانده پایان دوره', 'سطل', 'مبلغ تومان'],
      ...[...buckets].map((bucket) => ['مانده پایان دوره', bucket, statement.closing_by_bucket_toman[bucket] || 0]),
    ];
    content = `\ufeff${fileRows.map((row) => row.map(statementCell).join(',')).join('\r\n')}`;
    type = 'text/csv;charset=utf-8';
  } else {
    content = `<!doctype html><html lang="fa" dir="rtl"><meta charset="utf-8"><title>صورت‌حساب ${year}/${month}</title><style>body{font-family:Tahoma,sans-serif;margin:2rem;color:#17212b}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccd3d9;padding:.5rem;text-align:right}th{background:#edf1f4}</style><h1>صورت‌حساب کیف پول</h1><p>دورهٔ شمسی ${year}/${month}</p><table><thead><tr><th>تاریخ و ساعت شمسی تهران</th><th>تراکنش</th><th>نوع</th><th>سطل</th><th>مبلغ (تومان)</th><th>مرجع</th><th>توضیحات</th></tr></thead><tbody>${rows.map((row) => `<tr>${row.map((cell) => `<td>${escapeHtml(cell)}</td>`).join('')}</tr>`).join('')}</tbody></table><h2>ماندهٔ آغاز دوره</h2><ul>${[...buckets].map((bucket) => `<li>${escapeHtml(bucket)}: ${escapeHtml(statement.opening_by_bucket_toman[bucket] || 0)} تومان</li>`).join('')}</ul><h2>ماندهٔ پایان دوره</h2><ul>${[...buckets].map((bucket) => `<li>${escapeHtml(bucket)}: ${escapeHtml(statement.closing_by_bucket_toman[bucket] || 0)} تومان</li>`).join('')}</ul></html>`;
    type = 'text/html;charset=utf-8';
  }
  const url = URL.createObjectURL(new Blob([content], { type }));
  const anchor = document.createElement('a'); anchor.href = url;
  anchor.download = `wallet-statement-${year}-${String(month).padStart(2, '0')}.${format}`; anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function WalletPage() {
  const [wallet, setWallet] = useState<WalletInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [reload, setReload] = useState(0);
  const [busy, setBusy] = useState(false);
  const [iban, setIban] = useState('');
  const [holderName, setHolderName] = useState('');
  const [bankName, setBankName] = useState('');
  const [amount, setAmount] = useState('');
  const jalaliMonth = currentJalaliMonth();
  const [statementYear, setStatementYear] = useState(jalaliMonth.year);
  const [statementMonth, setStatementMonth] = useState(jalaliMonth.month);
  const [statementBusy, setStatementBusy] = useState(false);
  const [statementMessage, setStatementMessage] = useState('');

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    creatorApi<WalletInfo>('/me/wallet')
      .then((result) => {
        if (!active) return;
        setWallet(result);
        setHolderName(result.payout_account?.holder_name || '');
        setBankName(result.payout_account?.bank_name || '');
      })
      .catch((reason: Error) => { if (active) setError(reason.message || 'اطلاعات مالی فعلاً در دسترس نیست.'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [reload]);

  async function saveAccount(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setMessage('');
    try {
      const saved = await creatorApi<WalletInfo['payout_account']>('/me/wallet/payout-account', 'PUT', {
        iban: iban.trim(), holder_name: holderName.trim(), bank_name: bankName.trim(),
      });
      setIban('');
      setWallet((current) => current ? { ...current, payout_account: saved } : current);
      setMessage('اطلاعات حساب تسویه ذخیره شد.');
    } catch (reason) { setMessage(reason instanceof Error ? reason.message : 'ذخیرهٔ حساب تسویه انجام نشد.'); }
    finally { setBusy(false); }
  }

  async function requestWithdrawal(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = Number(amount);
    if (!Number.isSafeInteger(value) || value <= 0) { setMessage('مبلغ را به تومان و به‌صورت عدد صحیح وارد کنید.'); return; }
    setBusy(true); setMessage('');
    try {
      await creatorApi('/me/wallet/withdrawals', 'POST', {
        amount_toman: value, idempotency_key: `creator-withdraw:${crypto.randomUUID()}`,
      });
      setAmount('');
      setMessage('درخواست برداشت برای بررسی ثبت شد.');
      setReload((current) => current + 1);
    } catch (reason) { setMessage(reason instanceof Error ? reason.message : 'ثبت درخواست برداشت انجام نشد.'); }
    finally { setBusy(false); }
  }

  async function downloadStatement(format: 'csv' | 'html') {
    const year = Number(statementYear), month = Number(statementMonth);
    if (!Number.isInteger(year) || !Number.isInteger(month) || year < 1300 || year > 1600 || month < 1 || month > 12) {
      setStatementMessage('سال و ماه شمسی را بررسی کنید.'); return;
    }
    setStatementBusy(true); setStatementMessage('');
    try {
      const statement = await creatorApi<Statement>(`/me/wallet/statement?year=${year}&month=${month}`);
      saveStatement(statement, format);
      setStatementMessage(`صورت‌حساب ${year}/${month} آماده شد.`);
    } catch (reason) { setStatementMessage(reason instanceof Error ? reason.message : 'دریافت صورت‌حساب انجام نشد.'); }
    finally { setStatementBusy(false); }
  }

  if (loading) return <section className="stack"><h1>کیف پول</h1><p role="status">در حال دریافت اطلاعات…</p></section>;
  if (!wallet) return <section className="stack"><h1>کیف پول</h1><p className="card" role="alert">{error || 'اطلاعات مالی فعلاً در دسترس نیست.'}</p></section>;
  const b = wallet.balances || {};

  return <section className="stack">
    <h1>کیف پول</h1>
    <p>موجودی و درخواست‌های تسویهٔ همکاری در فروش شما.</p>
    {error && <p className="card" role="alert">{error}</p>}
    {message && <p className="card" role="status">{message}</p>}

    <div className="card stack" aria-label="موجودی کیف پول">
      <h2>موجودی</h2>
      <p>در انتظار قطعی‌شدن: <b>{money(b.pending || 0)}</b></p>
      <p>قابل برداشت: <b>{money(b.payable || 0)}</b></p>
      <p>در حال تسویه: <b>{money(b.in_payout || 0)}</b></p>
      <p>واریزشده: <b>{money(b.paid || 0)}</b></p>
      {b.gift ? <p>هدیهٔ غیرقابل برداشت: <b>{money(b.gift)}</b></p> : null}
    </div>

    <div className="card stack" aria-labelledby="wallet-statement-title">
      <h2 id="wallet-statement-title">صورت‌حساب ماهانهٔ کیف پول</h2>
      <p className="muted">گزارش گردش و مانده‌ها بر اساس ماه شمسی.</p>
      <div className="row wrap">
        <label className="stack">سال شمسی<NumberInput ariaLabel="سال شمسی صورت‌حساب" min={1300} max={1600} value={statementYear ? Number(statementYear) : null} onChange={(value) => setStatementYear(value === null ? '' : String(value))} /></label>
        <label className="stack">ماه<NumberInput ariaLabel="ماه صورت‌حساب" min={1} max={12} value={statementMonth ? Number(statementMonth) : null} onChange={(value) => setStatementMonth(value === null ? '' : String(value))} /></label>
        <button type="button" className="btn secondary" disabled={statementBusy} onClick={() => void downloadStatement('csv')}>دریافت CSV</button>
        <button type="button" className="btn secondary" disabled={statementBusy} onClick={() => void downloadStatement('html')}>دریافت HTML</button>
      </div>
      {statementMessage && <p className="muted" role="status">{statementMessage}</p>}
    </div>

    {!!wallet.gift_campaigns?.length && <div className="card stack">
      <h2>کمپین‌های فعال برای شما</h2>
      {wallet.gift_campaigns.map((campaign) => <article className="card stack" key={campaign.id}>
        <strong>{campaign.name_fa}</strong>
        <p className="muted">تا {jalaliDate(campaign.ends_on)}</p>
        {campaign.trigger === 'topup_bonus' && <p className="muted">
          {campaign.fixed_amount !== null ? `هدیهٔ ثابت ${money(campaign.fixed_amount)}` : `هدیهٔ ${new Intl.NumberFormat('fa-IR').format(campaign.bonus_bp || 0)} واحد پایه از مبلغ شارژ`}
          {campaign.min_topup_toman !== null ? `، حداقل شارژ ${money(campaign.min_topup_toman)}` : ''}
        </p>}
        {campaign.gift_valid_days !== null && <p className="muted">هدیهٔ دریافتی تا {new Intl.NumberFormat('fa-IR').format(campaign.gift_valid_days)} روز قابل استفاده است.</p>}
      </article>)}
    </div>}

    {['1', 'true', 'yes', 'on'].includes((process.env.NEXT_PUBLIC_FEATURE_WALLET_OFFERS || '').toLowerCase())
      && <PlatformOffersPanel />}

    <div className="card stack">
      <h2>حساب بانکی تسویه</h2>
      {wallet.payout_account?.iban_masked
        ? <p>{wallet.payout_account.holder_name}{wallet.payout_account.bank_name ? ` · ${wallet.payout_account.bank_name}` : ''} · <span dir="ltr">{wallet.payout_account.iban_masked}</span></p>
        : <p className="muted">برای ثبت درخواست برداشت، شبای معتبر ثبت کنید.</p>}
      <form className="stack" onSubmit={(event) => void saveAccount(event)}>
        <label className="stack">شمارهٔ شبا
          <input className="input" dir="ltr" autoComplete="off" value={iban} onChange={(event) => setIban(event.target.value)} placeholder="IR…" minLength={24} maxLength={34} required />
        </label>
        <label className="stack">نام صاحب حساب
          <input className="input" autoComplete="name" value={holderName} onChange={(event) => setHolderName(event.target.value)} minLength={2} maxLength={255} required />
        </label>
        <label className="stack">نام بانک
          <input className="input" value={bankName} onChange={(event) => setBankName(event.target.value)} maxLength={128} />
        </label>
        <button className="btn" disabled={busy}>{busy ? 'در حال ذخیره…' : 'ذخیرهٔ حساب تسویه'}</button>
      </form>
    </div>

    {wallet.withdrawals_enabled && <form className="card stack" onSubmit={(event) => void requestWithdrawal(event)}>
      <h2>درخواست برداشت</h2>
      <p className="muted">فقط موجودی قابل برداشت استفاده می‌شود. هدیه و مبالغ در انتظار قطعی‌شدن قابل برداشت نیستند.</p>
      {wallet.withdrawal_rules?.min_toman ? <p>حداقل درخواست: {money(wallet.withdrawal_rules.min_toman)}</p> : null}
      <label className="stack">مبلغ به تومان
        <MoneyInput ariaLabel="مبلغ برداشت به تومان" min={1} value={amount ? Number(amount) : null}
          onChange={(value) => setAmount(value === null ? '' : String(value))} disabled={busy || !wallet.payout_account?.iban_masked} required />
      </label>
      <button className="btn" disabled={busy || !wallet.payout_account?.iban_masked}>{busy ? 'در حال ثبت…' : 'ثبت درخواست برداشت'}</button>
    </form>}

    <div className="card stack">
      <h2>درخواست‌های برداشت</h2>
      {!wallet.payouts?.length ? <p className="muted">درخواستی ثبت نشده است.</p> : wallet.payouts.map((item) =>
        <article className="row" key={item.id}>
          <span>#{new Intl.NumberFormat('fa-IR').format(item.id)} · {dateFa(item.created_at)}</span>
          <b>{money(item.amount_toman)}</b>
          <span>{statusFa[item.status] || item.status}</span>
          {item.review_note && <span className="muted">{item.review_note}</span>}
        </article>)}
    </div>

    <div className="card stack">
      <h2>گردش کیف پول</h2>
      {!wallet.entries?.length ? <p className="muted">گردشی برای نمایش وجود ندارد.</p> : wallet.entries.map((entry) =>
        <article className="row" key={entry.id}>
          <span>تراکنش #{new Intl.NumberFormat('fa-IR').format(entry.txn_id)} · {dateFa(entry.created_at)}</span>
          <span>{entry.kind_fa || entry.kind}{entry.note_fa && entry.note_fa !== entry.kind_fa ? ` · ${entry.note_fa}` : ''}</span>
          <span>{entry.bucket}</span>
          <b>{entry.amount_toman < 0 ? '− ' : '+ '}{money(Math.abs(entry.amount_toman))}</b>
        </article>)}
    </div>
  </section>;
}
