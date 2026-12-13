'use client';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { t } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import ContactListEditor from '@/components/admin/ContactListEditor';
import { editorItems, firstValue, type ContactEntry, type SiteContact } from '@/lib/contact';

type NavItem = { label: string; href: string };
type FaqItem = { q: string; a: string };
type FaqGroup = { id: string; title: string; items: FaqItem[] };
type SitePayload = {
  site?: {
    name?: string; name_en?: string; tagline?: string; logo?: string;
    seo?: { title?: string; description?: string; keywords?: string };
    contact?: SiteContact;
    nav?: NavItem[];
    footer?: { copyright?: string; columns?: { title?: string; links?: NavItem[] }[] };
  };
  home?: { hero?: { badge?: string; title?: string; body?: string; cta_label?: string; cta_href?: string; cta2_label?: string; cta2_href?: string; image?: string } };
  support?: { pages?: { slug?: string; title?: string; body?: string }[] };
  faq?: { title?: string; intro?: string; groups?: FaqGroup[] };
  [k: string]: unknown;
};

function clone<T>(v: T): T { return JSON.parse(JSON.stringify(v)); }

export default function SitePage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const [payload, setPayload] = useState<SitePayload | null>(null);
  const [jsonText, setJsonText] = useState('');
  const [advanced, setAdvanced] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!ready) return;
    api<SitePayload>('/catalog/admin/site')
      .then((site) => { setPayload(site); setJsonText(JSON.stringify(site, null, 2)); })
      .catch((e: any) => toast.push(String(e.message || e), 'danger'));
  }, [ready]); // eslint-disable-line

  function patch(mut: (p: SitePayload) => void) {
    setPayload((prev) => {
      if (!prev) return prev;
      const next = clone(prev);
      mut(next);
      return next;
    });
  }


  function setContactList(key: 'phones' | 'emails' | 'addresses', items: ContactEntry[]) {
    const scalarKey = key === 'phones' ? 'phone' : key === 'emails' ? 'email' : 'address';
    patch((p) => {
      p.site = { ...(p.site || {}), contact: { ...(p.site?.contact || {}), [key]: items, [scalarKey]: firstValue(items) } };
    });
  }

  function toggleAdvanced() {
    if (!advanced && payload) setJsonText(JSON.stringify(payload, null, 2));
    if (advanced) {
      try {
        const parsed = JSON.parse(jsonText);
        if (!parsed || typeof parsed !== 'object') throw new Error('invalid');
        setPayload(parsed);
      } catch {
        toast.push('JSON نامعتبر است؛ ابتدا آن را اصلاح کنید', 'danger');
        return;
      }
    }
    setAdvanced((v) => !v);
  }

  async function save() {
    let body = payload;
    if (advanced) {
      try { body = JSON.parse(jsonText); }
      catch { toast.push('JSON نامعتبر است', 'danger'); return; }
    }
    setBusy(true);
    try {
      await api('/catalog/admin/site', { method: 'PUT', body: JSON.stringify({ payload: body }) });
      toast.push('ذخیره شد', 'ok');
      if (body) { setPayload(body); setJsonText(JSON.stringify(body, null, 2)); }
    } catch (e: any) {
      toast.push(String(e.message || e), 'danger');
    } finally { setBusy(false); }
  }

  if (!ready) return <p className="muted">…</p>;
  if (!payload) return <div className="card skeleton" style={{ height: 240 }} />;

  const site = payload.site || {};
  const contact = (site.contact || {}) as SiteContact;
  const seo = site.seo || {};
  const hero = payload.home?.hero || {};
  const faq = payload.faq || { title: '', intro: '', groups: [] };
  const nav = site.nav || [];

  return (
    <div className="stack fade-up">
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <h1 style={{ margin: 0 }}>محتوای سایت</h1>
        <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
          <button type="button" className="btn sm secondary" onClick={toggleAdvanced}>
            {advanced ? 'بازگشت به فرم‌ها' : 'ویرایش JSON پیشرفته'}
          </button>
          <button type="button" className="btn" onClick={save} disabled={busy}>{busy ? '…' : t.common.save}</button>
        </div>
      </div>

      {advanced ? (
        <div className="card stack">
          <p className="muted" style={{ margin: 0 }}>ویرایش مستقیم JSON. بعد از ذخیره، فروشگاه همان محتوا را نشان می‌دهد.</p>
          <textarea className="input" aria-label="محتوای سایت به صورت JSON" rows={22} value={jsonText} onChange={(e) => setJsonText(e.target.value)} dir="ltr" style={{ fontFamily: 'ui-monospace, monospace', fontSize: 13 }} />
        </div>
      ) : (
        <>
          <section className="card stack">
            <h2 style={{ margin: 0, fontSize: '1.05rem' }}>شناسه و تماس</h2>
            <div className="cms-grid">
              <div><label className="label">نام فروشگاه</label>
                <input className="input" aria-label="نام فروشگاه" value={site.name || ''} onChange={(e) => patch((p) => { p.site = { ...(p.site || {}), name: e.target.value }; })} /></div>
              <div><label className="label">نام انگلیسی</label>
                <input className="input" aria-label="نام انگلیسی فروشگاه" dir="ltr" value={site.name_en || ''} onChange={(e) => patch((p) => { p.site = { ...(p.site || {}), name_en: e.target.value }; })} /></div>
              <div className="cms-wide"><label className="label">شعار</label>
                <input className="input" aria-label="شعار فروشگاه" value={site.tagline || ''} onChange={(e) => patch((p) => { p.site = { ...(p.site || {}), tagline: e.target.value }; })} /></div>
              <ContactListEditor
                title="تلفن‌ها"
                hint="هر شماره می‌تواند برچسب داشته باشد، مثلاً دفتر تهران. ترتیب همین‌جا عوض می‌شود."
                items={editorItems(contact.phones, contact.phone)}
                valueDir="ltr"
                valuePlaceholder="مثلاً ۰۲۱-۱۲۳۴۵۶۷۸"
                addLabel="+ افزودن تلفن"
                onChange={(items) => setContactList('phones', items)}
              />
              <ContactListEditor
                title="ایمیل‌ها"
                items={editorItems(contact.emails, contact.email)}
                valueDir="ltr"
                valuePlaceholder="support@example.com"
                addLabel="+ افزودن ایمیل"
                onChange={(items) => setContactList('emails', items)}
              />
              <ContactListEditor
                title="آدرس‌ها"
                items={editorItems(contact.addresses, contact.address)}
                valuePlaceholder="نشانی کامل"
                addLabel="+ افزودن آدرس"
                onChange={(items) => setContactList('addresses', items)}
              />
              <div><label className="label">واتساپ</label>
                <input className="input" aria-label="شماره یا پیوند واتساپ" dir="ltr" value={contact.whatsapp || ''} onChange={(e) => patch((p) => { p.site = { ...(p.site || {}), contact: { ...(p.site?.contact || {}), whatsapp: e.target.value } }; })} /></div>
              <div><label className="label">ساعات پاسخگویی</label>
                <input className="input" aria-label="ساعات پاسخ‌گویی" value={contact.hours || ''} onChange={(e) => patch((p) => { p.site = { ...(p.site || {}), contact: { ...(p.site?.contact || {}), hours: e.target.value } }; })} /></div>
            </div>
          </section>

          <section className="card stack">
            <h2 style={{ margin: 0, fontSize: '1.05rem' }}>سئو و صفحهٔ اول</h2>
            <label className="label">عنوان سئو</label>
            <input className="input" aria-label="عنوان سئو" value={seo.title || ''} onChange={(e) => patch((p) => { p.site = { ...(p.site || {}), seo: { ...(p.site?.seo || {}), title: e.target.value } }; })} />
            <label className="label">توضیح سئو</label>
            <textarea className="input" aria-label="توضیح سئو" rows={2} value={seo.description || ''} onChange={(e) => patch((p) => { p.site = { ...(p.site || {}), seo: { ...(p.site?.seo || {}), description: e.target.value } }; })} />
            <label className="label">عنوان قهرمان</label>
            <input className="input" aria-label="عنوان بنر اصلی" value={hero.title || ''} onChange={(e) => patch((p) => { p.home = { ...(p.home || {}), hero: { ...(p.home?.hero || {}), title: e.target.value } }; })} />
            <label className="label">متن قهرمان</label>
            <textarea className="input" aria-label="متن بنر اصلی" rows={3} value={hero.body || ''} onChange={(e) => patch((p) => { p.home = { ...(p.home || {}), hero: { ...(p.home?.hero || {}), body: e.target.value } }; })} />
            <div className="cms-grid">
              <div><label className="label">متن دکمه</label>
                <input className="input" aria-label="متن دکمهٔ بنر اصلی" value={hero.cta_label || ''} onChange={(e) => patch((p) => { p.home = { ...(p.home || {}), hero: { ...(p.home?.hero || {}), cta_label: e.target.value } }; })} /></div>
              <div><label className="label">لینک دکمه</label>
                <input className="input" aria-label="پیوند دکمهٔ بنر اصلی" dir="ltr" value={hero.cta_href || ''} onChange={(e) => patch((p) => { p.home = { ...(p.home || {}), hero: { ...(p.home?.hero || {}), cta_href: e.target.value } }; })} /></div>
            </div>
          </section>

          <section className="card stack">
            <h2 style={{ margin: 0, fontSize: '1.05rem' }}>منوی اصلی</h2>
            {nav.map((item, i) => (
              <div key={i} className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                <input className="input" aria-label="عنوان گزینهٔ منوی سایت" style={{ flex: 1, minWidth: 120 }} value={item.label} placeholder="عنوان"
                  onChange={(e) => patch((p) => { const n = [...(p.site?.nav || [])]; n[i] = { ...n[i], label: e.target.value }; p.site = { ...(p.site || {}), nav: n }; })} />
                <input className="input" aria-label="مسیر گزینهٔ منوی سایت" dir="ltr" style={{ flex: 1, minWidth: 120 }} value={item.href} placeholder="/path"
                  onChange={(e) => patch((p) => { const n = [...(p.site?.nav || [])]; n[i] = { ...n[i], href: e.target.value }; p.site = { ...(p.site || {}), nav: n }; })} />
                <button type="button" className="btn sm secondary" onClick={() => patch((p) => { p.site = { ...(p.site || {}), nav: (p.site?.nav || []).filter((_, j) => j !== i) }; })}>حذف</button>
              </div>
            ))}
            <button type="button" className="btn sm secondary" style={{ alignSelf: 'flex-start' }}
              onClick={() => patch((p) => { p.site = { ...(p.site || {}), nav: [...(p.site?.nav || []), { label: 'مورد جدید', href: '/' }] }; })}>+ مورد منو</button>
          </section>

          <section className="card stack">
            <h2 style={{ margin: 0, fontSize: '1.05rem' }}>سوالات متداول</h2>
            <label className="label">عنوان صفحه</label>
            <input className="input" aria-label="عنوان صفحهٔ پرسش‌های متداول" value={faq.title || ''} onChange={(e) => patch((p) => { p.faq = { ...(p.faq || {}), title: e.target.value, groups: p.faq?.groups || [] }; })} />
            <label className="label">مقدمه</label>
            <textarea className="input" aria-label="مقدمهٔ پرسش‌های متداول" rows={2} value={faq.intro || ''} onChange={(e) => patch((p) => { p.faq = { ...(p.faq || {}), intro: e.target.value, groups: p.faq?.groups || [] }; })} />
            {(faq.groups || []).map((g, gi) => (
              <div key={g.id || gi} className="card stack" style={{ background: 'var(--color-bg, #fcfaf8)' }}>
                <div className="row" style={{ justifyContent: 'space-between', gap: 8 }}>
                  <input className="input" aria-label="عنوان گروه پرسش‌های متداول" value={g.title} onChange={(e) => patch((p) => { const groups = [...(p.faq?.groups || [])]; groups[gi] = { ...groups[gi], title: e.target.value }; p.faq = { ...(p.faq || {}), groups }; })} />
                  <button type="button" className="btn sm secondary" onClick={() => patch((p) => { p.faq = { ...(p.faq || {}), groups: (p.faq?.groups || []).filter((_, j) => j !== gi) }; })}>حذف گروه</button>
                </div>
                {(g.items || []).map((it, ii) => (
                  <div key={ii} className="stack" style={{ gap: 4 }}>
                    <input className="input" aria-label="پرسش متداول" value={it.q} placeholder="سؤال"
                      onChange={(e) => patch((p) => { const groups = [...(p.faq?.groups || [])]; const items = [...(groups[gi].items || [])]; items[ii] = { ...items[ii], q: e.target.value }; groups[gi] = { ...groups[gi], items }; p.faq = { ...(p.faq || {}), groups }; })} />
                    <textarea className="input" aria-label="پاسخ پرسش متداول" rows={3} value={it.a} placeholder="پاسخ"
                      onChange={(e) => patch((p) => { const groups = [...(p.faq?.groups || [])]; const items = [...(groups[gi].items || [])]; items[ii] = { ...items[ii], a: e.target.value }; groups[gi] = { ...groups[gi], items }; p.faq = { ...(p.faq || {}), groups }; })} />
                    <button type="button" className="btn sm ghost" style={{ alignSelf: 'flex-start' }}
                      onClick={() => patch((p) => { const groups = [...(p.faq?.groups || [])]; groups[gi] = { ...groups[gi], items: (groups[gi].items || []).filter((_, j) => j !== ii) }; p.faq = { ...(p.faq || {}), groups }; })}>حذف سؤال</button>
                  </div>
                ))}
                <button type="button" className="btn sm secondary" onClick={() => patch((p) => {
                  const groups = [...(p.faq?.groups || [])];
                  groups[gi] = { ...groups[gi], items: [...(groups[gi].items || []), { q: '', a: '' }] };
                  p.faq = { ...(p.faq || {}), groups };
                })}>+ سؤال</button>
              </div>
            ))}
            <button type="button" className="btn sm" style={{ alignSelf: 'flex-start' }} onClick={() => patch((p) => {
              const id = `g-${Date.now()}`;
              p.faq = { ...(p.faq || {}), groups: [...(p.faq?.groups || []), { id, title: 'گروه جدید', items: [{ q: '', a: '' }] }] };
            })}>+ گروه سوالات</button>
          </section>

          <section className="card stack">
            <h2 style={{ margin: 0, fontSize: '1.05rem' }}>پاورقی</h2>
            <label className="label">متن کپی‌رایت</label>
            <input className="input" aria-label="متن کپی‌رایت پاورقی" value={site.footer?.copyright || ''} onChange={(e) => patch((p) => { p.site = { ...(p.site || {}), footer: { ...(p.site?.footer || {}), copyright: e.target.value } }; })} />
          </section>
        </>
      )}
    </div>
  );
}

