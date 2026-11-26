'use client';
import { useState } from 'react';
import { MODE_FA, Profile, SALES_FA } from '@/lib/api';

export type ProfileInput = {
  shop_name_fa: string; slug: string; contact_name: string; phone: string; email: string; city: string;
  address: string; description_fa: string; sales_mode: string; delivery_modes: string[]; pickup_address: string;
};

export const emptyProfile = (p?: Partial<Profile> | null): ProfileInput => ({
  shop_name_fa: p?.shop_name_fa || '', slug: p?.slug || '', contact_name: p?.contact_name || '', phone: p?.phone || '',
  email: p?.email || '', city: p?.city || '', address: p?.address || '', description_fa: p?.description_fa || '',
  sales_mode: p?.sales_mode || 'retail_only', delivery_modes: p?.delivery_modes?.length ? p.delivery_modes : ['vendor_shipping'],
  pickup_address: p?.pickup_address || '',
});

export default function ProfileForm({ initial, slugLocked, busy, submitLabel, onSubmit }: {
  initial: ProfileInput; slugLocked?: boolean; busy?: boolean; submitLabel: string; onSubmit: (v: ProfileInput) => void;
}) {
  const [v, setV] = useState<ProfileInput>(initial);
  const set = (k: keyof ProfileInput) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => setV({ ...v, [k]: e.target.value });
  const toggle = (m: string) => setV({ ...v, delivery_modes: v.delivery_modes.includes(m) ? v.delivery_modes.filter((x) => x !== m) : [...v.delivery_modes, m] });
  return (
    <form className="vp-form" onSubmit={(e) => { e.preventDefault(); onSubmit(v); }}>
      <div><label className="label" htmlFor="shop">نام فروشگاه</label><input id="shop" className="input" value={v.shop_name_fa} onChange={set('shop_name_fa')} required minLength={2} /></div>
      <div><label className="label" htmlFor="slug">نشانی فروشگاه (لاتین)</label>
        <input id="slug" className="input" dir="ltr" value={v.slug} onChange={set('slug')} disabled={slugLocked} required pattern="[a-z0-9][a-z0-9-]*[a-z0-9]" title="حروف کوچک لاتین، عدد و خط تیره" /></div>
      <div><label className="label" htmlFor="cn">نام مسئول</label><input id="cn" className="input" value={v.contact_name} onChange={set('contact_name')} /></div>
      <div><label className="label" htmlFor="ph">موبایل (برای اعلان سفارش)</label><input id="ph" className="input" dir="ltr" type="tel" inputMode="tel" autoComplete="tel" value={v.phone} onChange={set('phone')} /></div>
      <div><label className="label" htmlFor="em">ایمیل (برای اعلان سفارش)</label><input id="em" className="input" dir="ltr" type="email" autoComplete="email" value={v.email} onChange={set('email')} /></div>
      <div><label className="label" htmlFor="city">شهر</label><input id="city" className="input" value={v.city} onChange={set('city')} /></div>
      <div className="full"><label className="label" htmlFor="addr">نشانی</label><textarea id="addr" className="input" rows={2} value={v.address} onChange={set('address')} /></div>
      <div><label className="label" htmlFor="sm">نوع فروش</label>
        <select id="sm" className="select" value={v.sales_mode} onChange={set('sales_mode')}>
          {Object.entries(SALES_FA).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select></div>
      <fieldset className="full" style={{ border: 0, padding: 0, margin: 0 }}>
        <legend className="label">روش‌های تحویل</legend>
        <div className="row">
          {Object.entries(MODE_FA).map(([k, l]) => (
            <label key={k} className="vp-check"><input type="checkbox" checked={v.delivery_modes.includes(k)} onChange={() => toggle(k)} />{l}</label>
          ))}
        </div>
      </fieldset>
      {v.delivery_modes.includes('in_person_pickup') && (
        <div className="full"><label className="label" htmlFor="pk">نشانی تحویل حضوری</label><textarea id="pk" className="input" rows={2} value={v.pickup_address} onChange={set('pickup_address')} required /></div>
      )}
      <div className="full"><label className="label" htmlFor="ds">درباره فروشگاه</label><textarea id="ds" className="input" rows={3} value={v.description_fa} onChange={set('description_fa')} /></div>
      <div className="full"><button className="btn" disabled={busy || !v.delivery_modes.length}>{busy ? 'در حال ذخیره…' : submitLabel}</button></div>
    </form>
  );
}
