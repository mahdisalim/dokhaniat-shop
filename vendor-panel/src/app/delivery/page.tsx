'use client';
import { useEffect, useState } from 'react';
import { vapi } from '@/lib/api';
import { useVendor } from '@/components/useVendor';
import Msg from '@/components/Msg';
import { Loading } from '@/components/States';
import CityChips from '@/components/onboarding/CityChips';

type ModeInfo = { value: string; label_fa: string; hint_fa: string; allowed: boolean };
type VD = { description_fa: string; terms_fa: string; handling_days: number | null; rate_toman: number | null; free_over_toman: number | null;
  eta_days_min: number | null; eta_days_max: number | null; coverage_cities: string[] };
type PK = { address: string; hours_fa: string; map_url: string; handling_days: number | null; description_fa: string };
type Delivery = { modes: string[]; available_modes: ModeInfo[]; platform_fulfilment_allowed: boolean; vendor_direct: Partial<VD>;
  in_person_pickup: Partial<PK>; platform_fulfilment: { handover_note_fa: string }; missing: string[]; liability_fa: string };

const num = (v: string) => (v.trim() === '' ? null : Math.max(0, Math.floor(Number(v.replace(/[۰-۹]/g, (d) => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(d)))) || 0)));
const str = (v: number | null | undefined) => (v == null ? '' : String(v));

/** Phase 2b: the vendor writes their own delivery terms per mode (shown to buyers at checkout and on the shop page). */
export default function DeliveryPage() {
  const { profile } = useVendor();
  const [d, setD] = useState<Delivery | null>(null);
  const [modes, setModes] = useState<string[]>([]);
  const [vd, setVd] = useState<VD>({ description_fa: '', terms_fa: '', handling_days: null, rate_toman: null, free_over_toman: null, eta_days_min: null, eta_days_max: null, coverage_cities: [] });
  const [pk, setPk] = useState<PK>({ address: '', hours_fa: '', map_url: '', handling_days: null, description_fa: '' });
  const [pf, setPf] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ t: string; err?: boolean }>({ t: '' });

  function apply(r: Delivery) {
    setD(r); setModes(r.modes);
    setVd((x) => ({ ...x, ...r.vendor_direct, coverage_cities: r.vendor_direct.coverage_cities || [] } as VD));
    setPk((x) => ({ ...x, ...r.in_person_pickup } as PK));
    setPf(r.platform_fulfilment?.handover_note_fa || '');
  }
  useEffect(() => { if (profile) vapi<Delivery>('/me/delivery').then(apply).catch((e) => setMsg({ t: (e as Error).message, err: true })); }, [profile]);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setMsg({ t: '' });
    try {
      const r = await vapi<Delivery>('/me/delivery', { method: 'PUT', body: JSON.stringify({ modes, vendor_direct: vd, in_person_pickup: pk, platform_fulfilment: { handover_note_fa: pf } }) });
      apply(r);
      setMsg({ t: 'روش‌های ارسال ذخیره شد' });
    } catch (err) { setMsg({ t: (err as Error).message, err: true }); } finally { setBusy(false); }
  }
  if (!profile || !d) return <><Msg kind="err" text={msg.t} /><Loading /></>;
  const toggle = (m: string) => setModes(modes.includes(m) ? modes.filter((x) => x !== m) : [...modes, m]);
  return (
    <form className="stack" onSubmit={save}>
      <h1 style={{ margin: 0 }}>روش‌های ارسال</h1>
      <p className="muted" style={{ margin: 0 }}>برای هر روش، توضیح، شرایط، هزینه و زمان تحویل را خودتان بنویسید؛ همین متن هنگام خرید به مشتری نشان داده می‌شود.</p>
      {d.missing.length ? <Msg kind="err" text={`برای نمایش «ارسال توسط خودم» به مشتری، این مورد را کامل کنید: ${d.missing.join('، ')}`} /> : null}
      {d.available_modes.map((m) => {
        const on = modes.includes(m.value);
        return (
          <section key={m.value} className={`card vp-mode ${on ? 'on' : ''}`} aria-labelledby={`m-${m.value}`}>
            <label className="vp-mode-head">
              <input type="checkbox" checked={on} disabled={!m.allowed && !on} onChange={() => toggle(m.value)} />
              <span><b id={`m-${m.value}`}>{m.label_fa}</b><small className="muted">{m.allowed ? m.hint_fa : 'برای فعال‌شدن این روش با پشتیبانی فروشگاه هماهنگ کنید.'}</small></span>
            </label>
            {on && m.value === 'vendor_direct' && (
              <div className="vp-form">
                <div><label className="label" htmlFor="vr">هزینهٔ ارسال (تومان) *</label>
                  <input id="vr" className="input" inputMode="numeric" dir="ltr" value={str(vd.rate_toman)} onChange={(e) => setVd({ ...vd, rate_toman: num(e.target.value) })} aria-describedby="vr-h" />
                  <small id="vr-h" className="muted">برای ارسال رایگان صفر بنویسید.</small></div>
                <div><label className="label" htmlFor="vf">رایگان برای خرید بالای (تومان) <span className="muted">(اختیاری)</span></label>
                  <input id="vf" className="input" inputMode="numeric" dir="ltr" value={str(vd.free_over_toman)} onChange={(e) => setVd({ ...vd, free_over_toman: num(e.target.value) })} /></div>
                <div><label className="label" htmlFor="vmin">زمان تحویل — حداقل (روز کاری) *</label>
                  <input id="vmin" className="input" inputMode="numeric" dir="ltr" value={str(vd.eta_days_min)} onChange={(e) => setVd({ ...vd, eta_days_min: num(e.target.value) })} /></div>
                <div><label className="label" htmlFor="vmax">زمان تحویل — حداکثر (روز کاری) *</label>
                  <input id="vmax" className="input" inputMode="numeric" dir="ltr" value={str(vd.eta_days_max)} onChange={(e) => setVd({ ...vd, eta_days_max: num(e.target.value) })} /></div>
                <div className="full"><label className="label" htmlFor="vcov">شهرهای تحت پوشش *</label>
                  <CityChips id="vcov" value={vd.coverage_cities} onChange={(c) => setVd({ ...vd, coverage_cities: c })} /></div>
                <div className="full"><label className="label" htmlFor="vdesc">توضیح ارسال</label>
                  <textarea id="vdesc" className="input" rows={2} maxLength={2000} value={vd.description_fa} onChange={(e) => setVd({ ...vd, description_fa: e.target.value })} placeholder="مثلاً ارسال با پیک در تهران، پست پیشتاز برای شهرهای دیگر" /></div>
                <div className="full"><label className="label" htmlFor="vterms">شرایط ارسال</label>
                  <textarea id="vterms" className="input" rows={3} maxLength={2000} value={vd.terms_fa} onChange={(e) => setVd({ ...vd, terms_fa: e.target.value })} placeholder="مثلاً روزهای ارسال، ساعت تحویل، بسته‌بندی" /></div>
              </div>
            )}
            {on && m.value === 'in_person_pickup' && (
              <div className="vp-form">
                <div className="full"><label className="label" htmlFor="pa">نشانی محل تحویل *</label>
                  <textarea id="pa" className="input" rows={2} maxLength={2000} value={pk.address} onChange={(e) => setPk({ ...pk, address: e.target.value })} /></div>
                <div><label className="label" htmlFor="ph">ساعت‌های تحویل *</label>
                  <input id="ph" className="input" maxLength={300} value={pk.hours_fa} onChange={(e) => setPk({ ...pk, hours_fa: e.target.value })} placeholder="مثلاً شنبه تا پنجشنبه ۱۰ تا ۱۸" /></div>
                <div><label className="label" htmlFor="pm">پیوند نقشه <span className="muted">(اختیاری، https)</span></label>
                  <input id="pm" className="input" dir="ltr" inputMode="url" maxLength={500} value={pk.map_url} onChange={(e) => setPk({ ...pk, map_url: e.target.value })} /></div>
                <div><label className="label" htmlFor="pd">زمان آماده‌سازی (روز) <span className="muted">(اختیاری)</span></label>
                  <input id="pd" className="input" inputMode="numeric" dir="ltr" value={str(pk.handling_days)} onChange={(e) => setPk({ ...pk, handling_days: num(e.target.value) })} /></div>
                <div className="full"><label className="label" htmlFor="pdesc">توضیح</label>
                  <textarea id="pdesc" className="input" rows={2} maxLength={2000} value={pk.description_fa} onChange={(e) => setPk({ ...pk, description_fa: e.target.value })} /></div>
                <small className="full muted">هنگام تحویل، بررسی کالا توسط مشتری و هر ایراد ظاهری را در صفحهٔ سفارش ثبت می‌کنید.</small>
              </div>
            )}
            {on && m.value === 'platform_fulfilment' && (
              <div><label className="label" htmlFor="pfn">یادداشت برای مأمور جمع‌آوری <span className="muted">(اختیاری)</span></label>
                <input id="pfn" className="input" maxLength={500} value={pf} onChange={(e) => setPf(e.target.value)} placeholder="مثلاً زنگ واحد ۳، ساعت ۱۰ تا ۱۴" /></div>
            )}
          </section>
        );
      })}
      <p className="muted" style={{ margin: 0, fontSize: 'var(--text-sm)' }}>{d.liability_fa}</p>
      <Msg kind={msg.err ? 'err' : 'ok'} text={msg.t} />
      <div><button className="btn" disabled={busy || !modes.length}>ذخیره</button></div>
    </form>
  );
}
