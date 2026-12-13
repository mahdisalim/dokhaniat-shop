'use client';
import ResponsiveTable from '@/components/admin/ResponsiveTable';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { formatJalali } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { useConfirm } from '@/context/ConfirmContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import { hasActiveEmailStaffRecipient } from '@/lib/staffRecipients.mjs';

type Attempt = { attempt_no: number; provider: string; ok: boolean; error: string; duration_ms: number; created_at: string | null };
type Msg = {
  id: number; event: string; event_fa: string; channel: string; audience: string; recipient: string; resolved_to: string;
  subject: string; status: string; attempts: number; max_attempts: number; provider: string; last_error: string;
  created_at: string | null; sent_at: string | null; next_attempt_at: string | null;
  data?: Record<string, unknown>; attempts_log?: Attempt[];
};
type Tpl = {
  event: string; channel: string; enabled: boolean; subject: string; body_text: string; body_html: string;
  customized: boolean; updated_at: string | null; updated_by: string; label: string; audience: string; vars: string[];
};
type Rcpt = { id: number; channel: string; address: string; label: string; events: string[]; enabled: boolean };
type Status = {
  providers: {
    email: { setting: string; active: string; smtp_host: string; smtp_port: number; smtp_user_set: boolean; smtp_password_set: boolean; mail_from: string };
    sms: { setting: string; active: string; api_key_set: boolean; sender_set: boolean; otp_template_set: boolean };
  };
  counts: Record<string, number>;
};
type Ev = { event: string; label: string; audience: string };

const STATUS_FA: Record<string, string> = {
  queued: 'در صف', sending: 'در حال ارسال', sent: 'ارسال شد', failed: 'ناموفق (تلاش دوباره)',
  dead: 'ناموفق نهایی', skipped: 'رد شد', expired: 'منقضی',
};
const CH_FA: Record<string, string> = { email: 'ایمیل', sms: 'پیامک' };
const AUD_FA: Record<string, string> = { customer: 'مشتری', staff: 'تیم', test: 'آزمایشی' };
const PROVIDER_FA: Record<string, string> = { devlog: 'DevLog (فقط لاگ)', smtp: 'SMTP', kavenegar: 'کاوه‌نگار', off: 'خاموش' };
type Tab = 'log' | 'templates' | 'recipients' | 'test';

function statusBadge(s: string) {
  const cls = s === 'sent' ? 'badge ok' : s === 'dead' || s === 'failed' ? 'badge danger' : 'badge';
  return <span className={cls}>{STATUS_FA[s] || s}</span>;
}

export default function NotificationsPage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const confirm = useConfirm();
  const [tab, setTab] = useState<Tab>('log');
  const [status, setStatus] = useState<Status | null>(null);
  const [events, setEvents] = useState<Ev[]>([]);

  // log
  const [items, setItems] = useState<Msg[]>([]);
  const [nextBefore, setNextBefore] = useState<number | null>(null);
  const [fStatus, setFStatus] = useState('');
  const [fChannel, setFChannel] = useState('');
  const [fEvent, setFEvent] = useState('');
  const [q, setQ] = useState('');
  const [open, setOpen] = useState<Msg | null>(null);

  // templates
  const [tpls, setTpls] = useState<Tpl[]>([]);
  const [edit, setEdit] = useState<Tpl | null>(null);
  const [preview, setPreview] = useState<{ subject: string; text: string; html: string } | null>(null);
  const [tplBusy, setTplBusy] = useState(false);

  // recipients
  const [rcpts, setRcpts] = useState<Rcpt[]>([]);
  const [staffEvents, setStaffEvents] = useState<{ event: string; label: string }[]>([]);
  const [recipientsLoaded, setRecipientsLoaded] = useState(false);
  const [nr, setNr] = useState<{ channel: string; address: string; label: string; events: string[] }>({ channel: 'email', address: '', label: '', events: ['*'] });

  // test
  const [test, setTest] = useState({ channel: 'email', address: '', event: 'test', message: '' });
  const [testRes, setTestRes] = useState<Msg | null>(null);
  const [testBusy, setTestBusy] = useState(false);

  const err = (e: any) => toast.push(String(e?.message || e), 'danger');

  async function loadStatus() {
    const [s, ev] = await Promise.all([
      api<Status>('/orders/admin/notify/status'),
      api<{ items: Ev[] }>('/orders/admin/notify/events'),
    ]);
    setStatus(s);
    setEvents(ev.items || []);
  }

  async function loadLog(append = false) {
    const qs = new URLSearchParams();
    if (fStatus) qs.set('status', fStatus);
    if (fChannel) qs.set('channel', fChannel);
    if (fEvent) qs.set('event', fEvent);
    if (q.trim()) qs.set('q', q.trim());
    if (append && nextBefore) qs.set('before_id', String(nextBefore));
    const r = await api<{ items: Msg[]; next_before_id: number | null }>(`/orders/admin/notify/messages?${qs.toString()}`);
    setItems((prev) => (append ? [...prev, ...(r.items || [])] : r.items || []));
    setNextBefore(r.next_before_id);
  }

  async function loadTemplates() {
    const r = await api<{ items: Tpl[] }>('/orders/admin/notify/templates');
    setTpls(r.items || []);
  }

  async function loadRecipients() {
    setRecipientsLoaded(false);
    const r = await api<{ items: Rcpt[]; staff_events: { event: string; label: string }[] }>('/orders/admin/notify/recipients');
    setRcpts(r.items || []);
    setStaffEvents(r.staff_events || []);
    setRecipientsLoaded(true);
  }

  useEffect(() => {
    if (!ready) return;
    loadStatus().catch(err);
    loadRecipients().catch(err);
  }, [ready]); // eslint-disable-line
  useEffect(() => {
    if (!ready) return;
    if (tab === 'log') loadLog().catch(err);
    if (tab === 'templates') loadTemplates().catch(err);
    if (tab === 'recipients') loadRecipients().catch(err);
  }, [ready, tab, fStatus, fChannel, fEvent]); // eslint-disable-line

  async function openMsg(id: number) {
    try { setOpen(await api<Msg>(`/orders/admin/notify/messages/${id}`)); } catch (e) { err(e); }
  }

  async function retry(id: number) {
    try {
      await api(`/orders/admin/notify/messages/${id}/retry`, { method: 'POST' });
      toast.push('دوباره در صف ارسال قرار گرفت', 'ok');
      await openMsg(id);
      await loadLog();
    } catch (e) { err(e); }
  }

  async function expireStale() {
    try {
      const preview = await api<{ count: number; older_than_hours: number }>('/orders/admin/notify/messages/expire-stale', {
        method: 'POST', body: JSON.stringify({ older_than_hours: 24, statuses: ['dead', 'skipped', 'failed'], dry_run: true }),
      });
      if (!preview.count) {
        toast.push('پیام قدیمی برای پاک‌سازی پیدا نشد', 'ok');
        return;
      }
      const accepted = await confirm({
        title: 'منقضی کردن پیام‌های قدیمی',
        message: `${preview.count.toLocaleString('fa-IR')} پیام ناموفق یا ردشده که بیش از ۲۴ ساعت از آن گذشته، منقضی می‌شود. هیچ پیامی دوباره ارسال نمی‌شود. ادامه می‌دهید؟`,
        danger: true,
      });
      if (!accepted) return;
      const result = await api<{ count: number }>('/orders/admin/notify/messages/expire-stale', {
        method: 'POST', body: JSON.stringify({ older_than_hours: 24, statuses: ['dead', 'skipped', 'failed'], dry_run: false }),
      });
      toast.push(`${result.count.toLocaleString('fa-IR')} پیام منقضی شد`, 'ok');
      await Promise.all([loadStatus(), loadLog()]);
    } catch (e) { err(e); }
  }

  async function saveTpl(e: React.FormEvent) {
    e.preventDefault();
    if (!edit) return;
    setTplBusy(true);
    try {
      const r = await api<Tpl>(`/orders/admin/notify/templates/${edit.event}/${edit.channel}`, {
        method: 'PUT',
        body: JSON.stringify({ enabled: edit.enabled, subject: edit.subject, body_text: edit.body_text, body_html: edit.body_html }),
      });
      toast.push('قالب ذخیره شد', 'ok');
      setEdit({ ...edit, ...r });
      await loadTemplates();
    } catch (e2) { err(e2); } finally { setTplBusy(false); }
  }

  async function resetTpl() {
    if (!edit) return;
    if (!(await confirm({ title: 'بازگردانی قالب پیش‌فرض', message: 'تغییرات این قالب پاک و متن پیش‌فرض جایگزین می‌شود.' }))) return;
    try {
      const r = await api<Tpl>(`/orders/admin/notify/templates/${edit.event}/${edit.channel}`, { method: 'DELETE' });
      setEdit({ ...edit, ...r });
      setPreview(null);
      toast.push('قالب پیش‌فرض بازگردانی شد', 'ok');
      await loadTemplates();
    } catch (e) { err(e); }
  }

  async function doPreview() {
    if (!edit) return;
    try {
      setPreview(await api(`/orders/admin/notify/templates/${edit.event}/preview`, {
        method: 'POST',
        body: JSON.stringify({ channel: edit.channel, subject: edit.subject, body_text: edit.body_text, body_html: edit.body_html }),
      }));
    } catch (e) { err(e); }
  }

  async function addRcpt(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api('/orders/admin/notify/recipients', { method: 'POST', body: JSON.stringify(nr) });
      setNr({ channel: nr.channel, address: '', label: '', events: ['*'] });
      toast.push('گیرنده اضافه شد', 'ok');
      await loadRecipients();
    } catch (e2) { err(e2); }
  }

  async function patchRcpt(r: Rcpt, body: Partial<Rcpt>) {
    try {
      await api(`/orders/admin/notify/recipients/${r.id}`, { method: 'PATCH', body: JSON.stringify(body) });
      await loadRecipients();
    } catch (e) { err(e); }
  }

  async function delRcpt(r: Rcpt) {
    if (!(await confirm({ title: 'حذف گیرنده', message: `${r.address} از فهرست گیرندگان تیم حذف شود؟`, danger: true }))) return;
    try {
      await api(`/orders/admin/notify/recipients/${r.id}`, { method: 'DELETE' });
      await loadRecipients();
    } catch (e) { err(e); }
  }

  async function sendTest(e: React.FormEvent) {
    e.preventDefault();
    setTestBusy(true);
    setTestRes(null);
    try {
      const r = await api<Msg>('/orders/admin/notify/test', { method: 'POST', body: JSON.stringify(test) });
      setTestRes(r);
      toast.push(r.status === 'sent' ? 'پیام آزمایشی ارسال شد' : `وضعیت: ${STATUS_FA[r.status] || r.status}`, r.status === 'sent' ? 'ok' : 'danger');
      await loadStatus();
    } catch (e2) { err(e2); } finally { setTestBusy(false); }
  }

  function toggleEv(list: string[], ev: string): string[] {
    if (ev === '*') return ['*'];
    const base = list.filter((x) => x !== '*');
    const next = base.includes(ev) ? base.filter((x) => x !== ev) : [...base, ev];
    return next.length ? next : ['*'];
  }

  if (!ready) return <p className="muted">…</p>;
  const p = status?.providers;
  const noActiveStaffEmailRecipient = recipientsLoaded && !hasActiveEmailStaffRecipient(rcpts);

  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>اعلان‌ها (ایمیل و پیامک)</h1>

      {noActiveStaffEmailRecipient && (
        <section
          className="card"
          role="alert"
          style={{ borderColor: 'var(--color-danger)', background: 'var(--color-danger-soft)', color: 'var(--color-danger)' }}
        >
          هیچ گیرندهٔ ایمیلیِ فعالی برای کارکنان تعریف نشده؛ ایمیل‌های کارکنان ارسال نمی‌شود.
        </section>
      )}

      {p && (
        <section className="card stack">
          <div className="cms-grid">
            <div className="stack" style={{ gap: 4 }}>
              <strong>ایمیل</strong>
              <div>ارسال‌کننده فعال: <span className={p.email.active === 'smtp' ? 'badge ok' : 'badge'}>{PROVIDER_FA[p.email.active] || p.email.active}</span></div>
              <div className="muted" style={{ fontSize: 13 }} dir="ltr">{p.email.smtp_host}:{p.email.smtp_port}</div>
              {p.email.active !== 'smtp' && (
                <p className="muted" style={{ margin: 0, fontSize: 13 }}>
                  تا وقتی SMTP_USER و SMTP_PASSWORD در فایل .env سرور پر نشده‌اند، ایمیل‌ها فقط در لاگ سرویس ثبت می‌شوند.
                </p>
              )}
            </div>
            <div className="stack" style={{ gap: 4 }}>
              <strong>پیامک</strong>
              <div>ارسال‌کننده فعال: <span className={p.sms.active === 'kavenegar' ? 'badge ok' : 'badge'}>{PROVIDER_FA[p.sms.active] || p.sms.active}</span></div>
              {p.sms.active !== 'kavenegar' && (
                <p className="muted" style={{ margin: 0, fontSize: 13 }}>با ثبت KAVENEGAR_API_KEY در .env، پیامک‌ها از کاوه‌نگار ارسال می‌شوند.</p>
              )}
            </div>
            <div className="stack" style={{ gap: 4 }}>
              <strong>وضعیت صف</strong>
              <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                {Object.entries(status!.counts).filter(([, v]) => v > 0).map(([k, v]) => (
                  <span key={k} className="badge">{STATUS_FA[k] || k}: {v.toLocaleString('fa-IR')}</span>
                ))}
              </div>
            </div>
          </div>
        </section>
      )}

      <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
        {([['log', 'گزارش ارسال'], ['templates', 'قالب‌ها'], ['recipients', 'گیرندگان تیم'], ['test', 'ارسال آزمایشی']] as [Tab, string][]).map(([k, l]) => (
          <button key={k} type="button" className={`chip ${tab === k ? 'active' : ''}`} onClick={() => setTab(k)}>{l}</button>
        ))}
      </div>

      {tab === 'log' && (
        <>
          <div className="row" style={{ justifyContent: 'flex-end' }}>
            <button type="button" className="btn sm secondary" onClick={expireStale}>پاک‌سازی پیام‌های قدیمی</button>
          </div>
          <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
            <select className="input" style={{ maxWidth: 180 }} value={fStatus} onChange={(e) => setFStatus(e.target.value)} aria-label="وضعیت">
              <option value="">همه وضعیت‌ها</option>
              {Object.entries(STATUS_FA).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
            <select className="input" style={{ maxWidth: 140 }} value={fChannel} onChange={(e) => setFChannel(e.target.value)} aria-label="کانال">
              <option value="">همه کانال‌ها</option>
              <option value="email">ایمیل</option>
              <option value="sms">پیامک</option>
            </select>
            <select className="input" style={{ maxWidth: 240 }} value={fEvent} onChange={(e) => setFEvent(e.target.value)} aria-label="رویداد">
              <option value="">همه رویدادها</option>
              {events.map((ev) => <option key={ev.event} value={ev.event}>{ev.label}</option>)}
            </select>
            <form className="row" onSubmit={(e) => { e.preventDefault(); loadLog().catch(err); }}>
              <input className="input" aria-label="جستجوی اعلان‌ها" placeholder="جستجوی گیرنده یا موضوع" value={q} onChange={(e) => setQ(e.target.value)} />
              <button type="submit" className="btn sm">جستجو</button>
            </form>
          </div>
          <div className="card table-wrap">
            <ResponsiveTable className="table">
              <thead><tr><th>#</th><th>رویداد</th><th>کانال</th><th>گیرنده</th><th>وضعیت</th><th>تلاش</th><th>زمان</th><th scope="col">عملیات</th></tr></thead>
              <tbody>
                {items.map((m) => (
                  <tr key={m.id}>
                    <td>{m.id}</td>
                    <td>{m.event_fa}<div className="muted" style={{ fontSize: 12 }}>{AUD_FA[m.audience] || m.audience}</div></td>
                    <td>{CH_FA[m.channel] || m.channel}</td>
                    <td dir="ltr" style={{ textAlign: 'right' }}>{m.resolved_to || m.recipient}</td>
                    <td>{statusBadge(m.status)}{m.last_error && m.status !== 'sent' && <div className="muted" style={{ fontSize: 12 }}>{m.last_error}</div>}</td>
                    <td>{m.attempts.toLocaleString('fa-IR')}</td>
                    <td>{m.created_at ? formatJalali(m.created_at) : '—'}</td>
                    <td><button type="button" className="btn sm secondary" onClick={() => openMsg(m.id)}>جزئیات</button></td>
                  </tr>
                ))}
              </tbody>
            </ResponsiveTable>
          </div>
          {!items.length && <p className="muted">پیامی ثبت نشده است.</p>}
          {nextBefore && (
            <div className="row" style={{ justifyContent: 'center' }}>
              <button type="button" className="btn sm secondary" onClick={() => loadLog(true).catch(err)}>موارد قدیمی‌تر</button>
            </div>
          )}
        </>
      )}

      {tab === 'templates' && (
        <div className="stack">
          <div className="card table-wrap">
            <ResponsiveTable className="table">
              <thead><tr><th>رویداد</th><th>کانال</th><th>مخاطب</th><th>وضعیت</th><th scope="col">عملیات</th></tr></thead>
              <tbody>
                {tpls.filter((t) => t.event !== 'test').map((t) => (
                  <tr key={`${t.event}-${t.channel}`}>
                    <td>{t.label}</td>
                    <td>{CH_FA[t.channel]}</td>
                    <td>{AUD_FA[t.audience] || t.audience}</td>
                    <td>
                      <span className={t.enabled ? 'badge ok' : 'badge danger'}>{t.enabled ? 'فعال' : 'غیرفعال'}</span>{' '}
                      {t.customized && <span className="badge">ویرایش‌شده</span>}
                    </td>
                    <td><button type="button" className="btn sm secondary" onClick={() => { setEdit({ ...t }); setPreview(null); }}>ویرایش</button></td>
                  </tr>
                ))}
              </tbody>
            </ResponsiveTable>
          </div>
        </div>
      )}

      {tab === 'recipients' && (
        <section className="card stack">
          {noActiveStaffEmailRecipient && (
            <section
              className="card"
              role="alert"
              style={{ borderColor: 'var(--color-danger)', background: 'var(--color-danger-soft)', color: 'var(--color-danger)' }}
            >
              هیچ گیرندهٔ ایمیلیِ فعالی برای کارکنان تعریف نشده؛ ایمیل‌های کارکنان ارسال نمی‌شود.
            </section>
          )}
          <p className="muted" style={{ margin: 0 }}>
            اعلان‌های تیم (سفارش جدید، درخواست مشاوره، تیکت جدید و …) برای این گیرندگان فرستاده می‌شود. شماره‌های «تلفن تیم فروش» در صفحه تنظیمات هم پیامک دریافت می‌کنند.
          </p>
          <div className="table-wrap">
            <ResponsiveTable className="table">
              <thead><tr><th>کانال</th><th>نشانی</th><th>برچسب</th><th>رویدادها</th><th>وضعیت</th><th scope="col">عملیات</th></tr></thead>
              <tbody>
                {rcpts.map((r) => (
                  <tr key={r.id}>
                    <td>{CH_FA[r.channel]}</td>
                    <td dir="ltr" style={{ textAlign: 'right' }}>{r.address}</td>
                    <td>{r.label || '—'}</td>
                    <td>
                      <div className="row" style={{ gap: 4, flexWrap: 'wrap' }}>
                        <button type="button" className={`chip ${r.events.includes('*') ? 'active' : ''}`} onClick={() => patchRcpt(r, { events: ['*'] })}>همه</button>
                        {staffEvents.map((ev) => (
                          <button key={ev.event} type="button" className={`chip ${!r.events.includes('*') && r.events.includes(ev.event) ? 'active' : ''}`}
                            onClick={() => patchRcpt(r, { events: toggleEv(r.events, ev.event) })}>{ev.label}</button>
                        ))}
                      </div>
                    </td>
                    <td>
                      <button type="button" className="btn sm secondary" onClick={() => patchRcpt(r, { enabled: !r.enabled })}>
                        {r.enabled ? 'غیرفعال کردن' : 'فعال کردن'}
                      </button>
                    </td>
                    <td><button type="button" className="btn sm danger" onClick={() => delRcpt(r)}>حذف</button></td>
                  </tr>
                ))}
              </tbody>
            </ResponsiveTable>
          </div>
          {!rcpts.length && <p className="muted">هنوز گیرنده‌ای ثبت نشده است.</p>}
          <form className="stack" onSubmit={addRcpt}>
            <h2 style={{ margin: 0, fontSize: '1.05rem' }}>افزودن گیرنده</h2>
            <div className="cms-grid">
              <div><label className="label" htmlFor="nr-ch">کانال</label>
                <select id="nr-ch" className="input" value={nr.channel} onChange={(e) => setNr({ ...nr, channel: e.target.value })}>
                  <option value="email">ایمیل</option>
                  <option value="sms">پیامک</option>
                </select></div>
              <div><label className="label" htmlFor="nr-addr">{nr.channel === 'email' ? 'ایمیل' : 'شماره موبایل'}</label>
                <input id="nr-addr" className="input" dir="ltr" required value={nr.address} onChange={(e) => setNr({ ...nr, address: e.target.value })}
                  placeholder={nr.channel === 'email' ? 'sales@example.com' : '09120000000'} /></div>
              <div><label className="label" htmlFor="nr-label">برچسب</label>
                <input id="nr-label" className="input" value={nr.label} onChange={(e) => setNr({ ...nr, label: e.target.value })} placeholder="مثلاً واحد فروش" /></div>
            </div>
            <div className="row" style={{ gap: 4, flexWrap: 'wrap' }}>
              <button type="button" className={`chip ${nr.events.includes('*') ? 'active' : ''}`} onClick={() => setNr({ ...nr, events: ['*'] })}>همه رویدادها</button>
              {staffEvents.map((ev) => (
                <button key={ev.event} type="button" className={`chip ${!nr.events.includes('*') && nr.events.includes(ev.event) ? 'active' : ''}`}
                  onClick={() => setNr({ ...nr, events: toggleEv(nr.events, ev.event) })}>{ev.label}</button>
              ))}
            </div>
            <button className="btn" type="submit">افزودن گیرنده</button>
          </form>
        </section>
      )}

      {tab === 'test' && (
        <section className="card stack">
          <p className="muted" style={{ margin: 0 }}>یک پیام با داده نمونه از همان مسیر واقعی ارسال می‌شود و نتیجه در گزارش ارسال ثبت می‌گردد.</p>
          <form className="stack" onSubmit={sendTest}>
            <div className="cms-grid">
              <div><label className="label" htmlFor="t-ch">کانال</label>
                <select id="t-ch" className="input" value={test.channel} onChange={(e) => setTest({ ...test, channel: e.target.value })}>
                  <option value="email">ایمیل</option>
                  <option value="sms">پیامک</option>
                </select></div>
              <div><label className="label" htmlFor="t-addr">{test.channel === 'email' ? 'ایمیل گیرنده' : 'شماره گیرنده'}</label>
                <input id="t-addr" className="input" dir="ltr" required value={test.address} onChange={(e) => setTest({ ...test, address: e.target.value })} /></div>
              <div><label className="label" htmlFor="t-ev">قالب</label>
                <select id="t-ev" className="input" value={test.event} onChange={(e) => setTest({ ...test, event: e.target.value })}>
                  {events.map((ev) => <option key={ev.event} value={ev.event}>{ev.label}</option>)}
                </select></div>
              <div><label className="label" htmlFor="t-msg">متن اضافه (اختیاری)</label>
                <input id="t-msg" className="input" value={test.message} onChange={(e) => setTest({ ...test, message: e.target.value })} /></div>
            </div>
            <button className="btn" type="submit" disabled={testBusy}>{testBusy ? '…' : 'ارسال آزمایشی'}</button>
          </form>
          {testRes && (
            <div className="stack" style={{ gap: 4 }}>
              <div>نتیجه: {statusBadge(testRes.status)} <span className="muted">({PROVIDER_FA[testRes.provider] || testRes.provider || '—'})</span></div>
              {testRes.last_error && <div className="muted">{testRes.last_error}</div>}
            </div>
          )}
        </section>
      )}

      {open && (
        <div className="confirm-dialog" role="dialog" aria-modal="true" aria-labelledby="msg-title" onClick={() => setOpen(null)}>
          <div className="card stack confirm-card" style={{ maxWidth: 640, width: '100%', maxHeight: '85vh', overflow: 'auto' }} onClick={(e) => e.stopPropagation()}>
            <h2 id="msg-title" style={{ margin: 0, fontSize: 18 }}>پیام #{open.id} — {open.event_fa}</h2>
            <div>وضعیت: {statusBadge(open.status)} · {CH_FA[open.channel]} · {AUD_FA[open.audience] || open.audience}</div>
            <div>گیرنده: <span dir="ltr">{open.resolved_to || open.recipient}</span></div>
            {open.subject && <div>موضوع: {open.subject}</div>}
            <div>ارسال‌کننده: {PROVIDER_FA[open.provider] || open.provider || '—'} · تلاش‌ها: {open.attempts.toLocaleString('fa-IR')} از {open.max_attempts.toLocaleString('fa-IR')}</div>
            {open.next_attempt_at && <div className="muted">تلاش بعدی: {formatJalali(open.next_attempt_at)}</div>}
            {open.last_error && <div className="muted">آخرین خطا: {open.last_error}</div>}
            {!!open.attempts_log?.length && (
              <div className="table-wrap">
                <ResponsiveTable className="table">
                  <thead><tr><th>تلاش</th><th>ارسال‌کننده</th><th>نتیجه</th><th>زمان</th></tr></thead>
                  <tbody>
                    {open.attempts_log.map((a) => (
                      <tr key={a.attempt_no}>
                        <td>{a.attempt_no.toLocaleString('fa-IR')}</td>
                        <td>{PROVIDER_FA[a.provider] || a.provider || '—'}</td>
                        <td>{a.ok ? <span className="badge ok">موفق</span> : <span className="badge danger">{a.error || 'ناموفق'}</span>}</td>
                        <td>{a.created_at ? formatJalali(a.created_at) : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </ResponsiveTable>
              </div>
            )}
            <div className="row" style={{ justifyContent: 'flex-end' }}>
              {(open.status === 'failed' || open.status === 'dead') && !open.event.startsWith('otp_') && (
                <button type="button" className="btn sm" onClick={() => retry(open.id)}>ارسال دوباره</button>
              )}
              <button type="button" className="btn secondary sm" onClick={() => setOpen(null)}>بستن</button>
            </div>
          </div>
        </div>
      )}

      {edit && (
        <div className="confirm-dialog" role="dialog" aria-modal="true" aria-labelledby="tpl-title">
          <form className="card stack confirm-card" style={{ maxWidth: 760, width: '100%', maxHeight: '90vh', overflow: 'auto' }} onSubmit={saveTpl}>
            <h2 id="tpl-title" style={{ margin: 0, fontSize: 18 }}>{edit.label} — {CH_FA[edit.channel]}</h2>
            <label className="row" style={{ gap: 8 }}>
              <input type="checkbox" checked={edit.enabled} onChange={(e) => setEdit({ ...edit, enabled: e.target.checked })} />
              ارسال این پیام فعال باشد
            </label>
            <p className="muted" style={{ margin: 0, fontSize: 13 }}>
              متغیرها: <span dir="ltr">{edit.vars.map((v) => `{${v}}`).join('  ')}</span>
            </p>
            {edit.channel === 'email' && (
              <div><label className="label" htmlFor="tpl-subj">موضوع</label>
                <input id="tpl-subj" className="input" value={edit.subject} onChange={(e) => setEdit({ ...edit, subject: e.target.value })} /></div>
            )}
            <div><label className="label" htmlFor="tpl-text">{edit.channel === 'email' ? 'متن ساده' : 'متن پیامک'}</label>
              <textarea id="tpl-text" className="input" rows={edit.channel === 'email' ? 5 : 3} value={edit.body_text} onChange={(e) => setEdit({ ...edit, body_text: e.target.value })} /></div>
            {edit.channel === 'email' && (
              <div><label className="label" htmlFor="tpl-html">متن HTML (داخل قالب ایمیل؛ دکمه: <span dir="ltr">{'{button:order_url:عنوان}'}</span>)</label>
                <textarea id="tpl-html" className="input" rows={8} dir="ltr" value={edit.body_html} onChange={(e) => setEdit({ ...edit, body_html: e.target.value })} /></div>
            )}
            {edit.event.startsWith('otp_') && edit.channel === 'sms' && (
              <p className="muted" style={{ margin: 0, fontSize: 13 }}>اگر KAVENEGAR_OTP_TEMPLATE تنظیم شود، کد با قالب تأییدشده کاوه‌نگار (Verify Lookup) فرستاده می‌شود و این متن استفاده نمی‌شود.</p>
            )}
            {preview && (
              <div className="stack" style={{ gap: 6 }}>
                {preview.subject && <div><strong>موضوع:</strong> {preview.subject}</div>}
                <pre className="card" style={{ whiteSpace: 'pre-wrap', margin: 0, fontFamily: 'inherit' }}>{preview.text}</pre>
                {preview.html && <iframe title="پیش‌نمایش ایمیل" sandbox="" srcDoc={preview.html} style={{ width: '100%', height: 420, border: '1px solid var(--border, #f0e9e2)', borderRadius: 12, background: '#fff' }} />}
              </div>
            )}
            <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
              <div className="row" style={{ gap: 8 }}>
                <button type="button" className="btn sm secondary" onClick={doPreview}>پیش‌نمایش</button>
                {edit.customized && <button type="button" className="btn sm secondary" onClick={resetTpl}>بازگردانی پیش‌فرض</button>}
              </div>
              <div className="row" style={{ gap: 8 }}>
                <button type="button" className="btn sm secondary" onClick={() => setEdit(null)}>بستن</button>
                <button type="submit" className="btn sm" disabled={tplBusy}>{tplBusy ? '…' : 'ذخیره قالب'}</button>
              </div>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
