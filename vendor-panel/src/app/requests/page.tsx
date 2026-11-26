'use client';
import { useCallback, useEffect, useState } from 'react';
import { toman, vapi } from '@/lib/api';
import { useVendor } from '@/components/useVendor';
import Msg from '@/components/Msg';
import { Empty, Loading } from '@/components/States';

type Req = { id: number; name_fa: string; brand: string; category_hint: string; status: string; admin_note: string; catalog_product_id: number | null; suggested_price_toman: number | null; created_at: string };
const ST: Record<string, string> = { pending: 'در انتظار بررسی', approved: 'تأیید شد', rejected: 'رد شد' };

export default function RequestsPage() {
  const { profile } = useVendor({ needApproved: true });
  const [rows, setRows] = useState<Req[]>([]);
  const [f, setF] = useState({ name_fa: '', brand: '', category_hint: '', description_fa: '', reference_url: '', suggested_price_toman: '' });
  const [msg, setMsg] = useState<{ t: string; err?: boolean }>({ t: '' });
  const load = useCallback(() => { vapi<Req[]>('/product-requests').then(setRows).catch((e) => setMsg({ t: (e as Error).message, err: true })); }, []);
  useEffect(() => { if (profile?.status === 'approved') load(); }, [profile, load]);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    try {
      await vapi('/product-requests', { method: 'POST', body: JSON.stringify({ ...f, suggested_price_toman: f.suggested_price_toman ? Number(f.suggested_price_toman) : null }) });
      setMsg({ t: 'درخواست ثبت شد و برای مدیر ارسال شد.' });
      setF({ name_fa: '', brand: '', category_hint: '', description_fa: '', reference_url: '', suggested_price_toman: '' });
      load();
    } catch (ex) { setMsg({ t: (ex as Error).message, err: true }); }
  }
  if (!profile) return <Loading />;
  return (
    <div className="stack">
      <h1 style={{ margin: 0 }}>درخواست کالای جدید</h1>
      <p className="muted" style={{ margin: 0 }}>اگر کالای شما در فهرست مرجع نیست، مشخصاتش را بفرستید. پس از تأیید مدیر، روی آن پیشنهاد ثبت می‌کنید.</p>
      <Msg kind={msg.err ? 'err' : 'ok'} text={msg.t} />
      <form className="card vp-form" onSubmit={submit}>
        <div><label className="label" htmlFor="rn">نام کالا</label><input id="rn" className="input" value={f.name_fa} onChange={set('name_fa')} required minLength={2} /></div>
        <div><label className="label" htmlFor="rb">برند</label><input id="rb" className="input" value={f.brand} onChange={set('brand')} /></div>
        <div><label className="label" htmlFor="rc">دسته پیشنهادی</label><input id="rc" className="input" value={f.category_hint} onChange={set('category_hint')} /></div>
        <div><label className="label" htmlFor="rp">قیمت پیشنهادی (تومان)</label><input id="rp" className="input" type="number" inputMode="numeric" min={1} value={f.suggested_price_toman} onChange={set('suggested_price_toman')} /></div>
        <div className="full"><label className="label" htmlFor="ru">لینک مرجع</label><input id="ru" className="input" dir="ltr" value={f.reference_url} onChange={set('reference_url')} /></div>
        <div className="full"><label className="label" htmlFor="rd">توضیحات</label><textarea id="rd" className="input" rows={3} value={f.description_fa} onChange={set('description_fa')} /></div>
        <div className="full"><button className="btn">ارسال درخواست</button></div>
      </form>
      <div className="card vp-table-wrap">
        {rows.length === 0 ? <Empty title="درخواستی ندارید" body="وقتی کالایی را در فهرست مرجع پیدا نکردید، از فرم بالا درخواست بدهید." /> : (
          <table className="table vp-rtable"><thead><tr><th>کالا</th><th>برند</th><th>قیمت پیشنهادی</th><th>وضعیت</th><th>یادداشت مدیر</th></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.id}><td data-label="کالا">{r.name_fa}</td><td data-label="برند">{r.brand || '—'}</td><td data-label="قیمت پیشنهادی">{r.suggested_price_toman ? toman(r.suggested_price_toman) : '—'}</td>
                <td data-label="وضعیت"><span className={`vp-pill ${r.status}`}>{ST[r.status] || r.status}</span>{r.catalog_product_id ? <div className="muted" style={{ fontSize: 12 }}>کالای مرجع #{r.catalog_product_id}</div> : null}</td>
                <td data-label="یادداشت مدیر">{r.admin_note || '—'}</td></tr>))}</tbody></table>
        )}
      </div>
    </div>
  );
}
