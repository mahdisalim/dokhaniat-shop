'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { NumberInput } from '@/components/ui/NumericInput';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import CommerceSettings from '@/components/admin/CommerceSettings';
import ContactListEditor from '@/components/admin/ContactListEditor';
import { contactEntries, firstValue, type ContactEntry, type SiteContact } from '@/lib/contact';

type WholesaleSettings = { enabled: boolean; document_types: { code: string; label_fa: string; platform_required?: boolean }[] };
type Gateway = { code: string; name_fa: string; is_enabled: boolean };
type Site = { site?: { contact?: SiteContact } };

export default function SettingsPage() {
  const { auth, ready } = useRequireAdmin();
  const toast = useToast();
  const [wholesale, setWholesale] = useState<WholesaleSettings | null>(null);
  const [phones, setPhones] = useState<ContactEntry[]>([]);
  const [emails, setEmails] = useState<ContactEntry[]>([]);
  const [addresses, setAddresses] = useState<ContactEntry[]>([]);
  const [whatsapp, setWhatsapp] = useState('');
  const [hours, setHours] = useState('');
  const [site, setSite] = useState<Site | null>(null);
  const [gateways, setGateways] = useState<Gateway[]>([]);
  const [dangerOpen, setDangerOpen] = useState(false);
  const [dangerTyped, setDangerTyped] = useState('');
  const [busy, setBusy] = useState(false);
  const [salesPhones, setSalesPhones] = useState('');
  const [salesBusy, setSalesBusy] = useState(false);
  const [lowStockThreshold, setLowStockThreshold] = useState(5);
  const [thresholdBusy, setThresholdBusy] = useState(false);

  async function load() {
    api<WholesaleSettings>('/orders/admin/wholesale/settings').then(setWholesale).catch(() => setWholesale(null));
    const [s, g, shop, display] = await Promise.all([
      api<Site>('/catalog/admin/site'),
      api<Gateway[]>('/payments/admin/gateways'),
      api<{ sales_phones: string[] }>('/orders/admin/shop-settings').catch(() => ({ sales_phones: [] as string[] })),
      api<{ public_low_stock_threshold: number }>('/catalog/admin/display-settings').catch(() => ({ public_low_stock_threshold: 5 })),
    ]);
    setSite(s);
    setSalesPhones((shop.sales_phones || []).join('\n'));
    setLowStockThreshold(Number(display.public_low_stock_threshold || 5));
    const c = s?.site?.contact || {};
    setPhones(contactEntries(c.phones, c.phone)); setEmails(contactEntries(c.emails, c.email)); setAddresses(contactEntries(c.addresses, c.address)); setWhatsapp(c.whatsapp || ''); setHours(c.hours || '');
    setGateways(Array.isArray(g) ? g : []);
  }

  useEffect(() => { if (ready) load().catch((e) => toast.push(String(e.message || e), 'danger')); }, [ready]); // eslint-disable-line

  async function saveContact(e: React.FormEvent) {
    e.preventDefault();
    if (!site) return;
    setBusy(true);
    try {
      const payload = JSON.parse(JSON.stringify(site));
      payload.site = payload.site || {};
      payload.site.contact = { ...(payload.site.contact || {}), phones, emails, addresses, phone: firstValue(phones), email: firstValue(emails), address: firstValue(addresses), whatsapp, hours };
      await api('/catalog/admin/site', { method: 'PUT', body: JSON.stringify({ payload }) });
      toast.push('اطلاعات تماس ذخیره شد', 'ok');
      await load();
    } catch (err: any) { toast.push(String(err.message || err), 'danger'); }
    finally { setBusy(false); }
  }

  async function toggleGw(code: string, is_enabled: boolean) {
    await api(`/payments/admin/gateways/${code}`, { method: 'PATCH', body: JSON.stringify({ is_enabled }) });
    await load();
  }

  async function clearDemoConfirmed() {
    const r = await api<{ products: number }>('/catalog/admin/clear-demo', { method: 'POST' });
    toast.push(`پاک شد: ${r.products} محصول`, 'ok');
    setDangerOpen(false);
    setDangerTyped('');
  }


  async function saveSalesPhones(e: React.FormEvent) {
    e.preventDefault();
    setSalesBusy(true);
    try {
      const phones = salesPhones.split(/\r?\n/).map((x) => x.trim()).filter(Boolean);
      const r = await api<{ sales_phones: string[] }>('/orders/admin/shop-settings', {
        method: 'PUT',
        body: JSON.stringify({ sales_phones: phones }),
      });
      setSalesPhones((r.sales_phones || []).join('\n'));
      toast.push('فهرست تلفن تیم فروش ذخیره شد', 'ok');
    } catch (err: any) {
      toast.push(String(err.message || err), 'danger');
    } finally {
      setSalesBusy(false);
    }
  }

  if (!ready) return <p className="muted">…</p>;

  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>تنظیمات</h1>

      <section className="card stack">
        <h2 style={{ margin: 0, fontSize: '1.05rem' }}>تماس پشتیبانی</h2>
        <p className="muted" style={{ margin: 0 }}>این مقادیر در فروشگاه به‌عنوان تلفن، ایمیل و آدرس پشتیبانی نمایش داده می‌شوند. برای هر مورد می‌توانید برچسب بگذارید (مثلاً دفتر تهران) و ترتیب را عوض کنید.</p>
        <form className="stack" onSubmit={saveContact}>
          <div className="cms-grid">
            <ContactListEditor
              title="تلفن‌ها"
              items={phones}
              valueDir="ltr"
              valuePlaceholder="مثلاً ۰۲۱-۱۲۳۴۵۶۷۸"
              addLabel="+ افزودن تلفن"
              onChange={setPhones}
            />
            <ContactListEditor
              title="ایمیل‌ها"
              items={emails}
              valueDir="ltr"
              valuePlaceholder="support@example.com"
              addLabel="+ افزودن ایمیل"
              onChange={setEmails}
            />
            <ContactListEditor
              title="آدرس‌ها"
              items={addresses}
              valuePlaceholder="نشانی کامل"
              addLabel="+ افزودن آدرس"
              onChange={setAddresses}
            />
            <div><label className="label" htmlFor="sup-wa">واتساپ</label>
              <input id="sup-wa" className="input" dir="ltr" placeholder="مثلاً ۰۹۱۲۱۲۳۴۵۶۷" value={whatsapp} onChange={(e) => setWhatsapp(e.target.value)} /></div>
            <div><label className="label" htmlFor="sup-hours">ساعات پاسخگویی</label>
              <input id="sup-hours" className="input" placeholder="مثلاً شنبه تا پنجشنبه، ۹ تا ۱۸" value={hours} onChange={(e) => setHours(e.target.value)} /></div>
          </div>
          <button className="btn" type="submit" disabled={busy}>{busy ? '…' : 'ذخیره تماس'}</button>
        </form>
      </section>

      <section className="card stack">
        <h2 style={{ margin: 0, fontSize: '1.05rem' }}>نمایش موجودی در فروشگاه</h2>
        <p className="muted" style={{ margin: 0 }}>
          اگر موجودی قابل‌فروش بیشتر از این عدد باشد، فقط «موجود» نشان داده می‌شود. از ۱ تا این عدد، «فقط N عدد باقی مانده» نمایش داده می‌شود. این مقدار جدا از آستانه هشدار موجودی هر محصول در پنل ادمین است.
        </p>
        <form className="stack" onSubmit={async (e) => {
          e.preventDefault();
          setThresholdBusy(true);
          try {
            const r = await api<{ public_low_stock_threshold: number }>('/catalog/admin/display-settings', {
              method: 'PUT', body: JSON.stringify({ public_low_stock_threshold: Number(lowStockThreshold) }),
            });
            setLowStockThreshold(r.public_low_stock_threshold);
            toast.push('آستانه نمایش موجودی ذخیره شد', 'ok');
          } catch (err: any) { toast.push(String(err.message || err), 'danger'); }
          finally { setThresholdBusy(false); }
        }}>
          <label className="label" htmlFor="low-stock-th">آستانه نمایش موجودی کم (عمومی)</label>
          <NumberInput id="low-stock-th" ariaLabel="آستانه نمایش موجودی کم" min={1} max={99} style={{ maxWidth: 140 }}
            value={lowStockThreshold} onChange={(value) => setLowStockThreshold(value ?? 5)} />
          <button className="btn" type="submit" disabled={thresholdBusy}>{thresholdBusy ? '…' : 'ذخیره آستانه نمایش'}</button>
        </form>
      </section>

      <section className="card stack">
        <h2>فروش عمده</h2>
        {wholesale ? <>
          <p>وضعیت کانال عمده‌فروشی، {wholesale.enabled ? 'فعال' : 'غیرفعال'}</p>
          <ul>{wholesale.document_types.map(doc => <li key={doc.code}>
            {doc.label_fa || doc.code}، {doc.platform_required ? 'الزامی برای همه' : 'به درخواست فروشنده'}
          </li>)}</ul>
          <p className="muted">وضعیت کانال و فهرست مدارک از تنظیمات محیط سرویس خوانده می‌شوند.</p>
        </> : <p role="status">تنظیمات فروش عمده در دسترس نیست.</p>}
      </section>
      <CommerceSettings />

      <section className="card stack">
        <h2 style={{ margin: 0, fontSize: '1.05rem' }}>تلفن تیم فروش</h2>
        <p className="muted" style={{ margin: 0 }}>
          این شماره‌ها پیامک‌های تیم (سفارش جدید، مشاوره، تیکت و …) را از سرویس اعلان‌ها دریافت می‌کنند. تا وقتی کاوه‌نگار تنظیم نشده، پیامک‌ها فقط در لاگ ثبت می‌شوند. گیرندگان ایمیلی و گزارش ارسال در صفحه <Link href="/notifications">اعلان‌ها</Link> است. هر خط یک شماره.
        </p>
        <form className="stack" onSubmit={saveSalesPhones}>
          <label className="label" htmlFor="sales-phones">شماره‌ها</label>
          <textarea id="sales-phones" className="input" rows={4} dir="ltr" value={salesPhones} onChange={(e) => setSalesPhones(e.target.value)} placeholder="هر خط یک شماره" />
          <button className="btn" type="submit" disabled={salesBusy}>{salesBusy ? '…' : 'ذخیره تلفن تیم فروش'}</button>
        </form>
      </section>

      <section className="card stack">
        <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
          <h2 style={{ margin: 0, fontSize: '1.05rem' }}>درگاه‌های پرداخت</h2>
          <Link href="/gateways" className="muted">صفحهٔ کامل درگاه‌ها</Link>
        </div>
        {gateways.map((g) => (
          <div key={g.code} className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
            <div><strong>{g.name_fa}</strong> <span className="badge">{g.code}</span></div>
            <button type="button" className="btn sm secondary" onClick={() => toggleGw(g.code, !g.is_enabled)}>
              {g.is_enabled ? 'غیرفعال کردن' : 'فعال کردن'}
            </button>
          </div>
        ))}
        {!gateways.length && <p className="muted">درگاهی ثبت نشده است.</p>}
      </section>

      <section id="settings-danger" className="danger-zone">
        <h3>منطقه خطر</h3>
        <p>پاک کردن داده دمو محصولات نمونه‌ای که با برچسب دمو ذخیره شده‌اند را حذف می‌کند. این کار برگشت‌ناپذیر است.</p>
        <button type="button" className="btn danger sm" onClick={() => { setDangerOpen(true); setDangerTyped(''); }}>
          پاک کردن داده دمو…
        </button>
      </section>

      {dangerOpen && (
        <div className="confirm-dialog" role="dialog" aria-modal="true" aria-labelledby="danger-title">
          <div className="card stack confirm-card">
            <h2 id="danger-title" style={{ margin: 0, fontSize: 18 }}>تأیید پاک کردن داده دمو</h2>
            <p className="muted" style={{ margin: 0 }}>برای تأیید، عبارت <strong>پاک شود</strong> را تایپ کنید.</p>
            <input className="input" value={dangerTyped} onChange={(e) => setDangerTyped(e.target.value)} placeholder="پاک شود" autoFocus />
            <div className="row" style={{ justifyContent: 'flex-end' }}>
              <button type="button" className="btn secondary sm" onClick={() => setDangerOpen(false)}>انصراف</button>
              <button type="button" className="btn danger sm" disabled={dangerTyped.trim() !== 'پاک شود'} onClick={clearDemoConfirmed}>حذف قطعی</button>
            </div>
            {auth?.full_name && <p className="muted" style={{ fontSize: 12, margin: 0 }}>کاربر: {auth.full_name}</p>}
          </div>
        </div>
      )}
    </div>
  );
}

