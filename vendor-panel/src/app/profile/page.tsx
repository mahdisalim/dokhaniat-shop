'use client';
import { useCallback, useEffect, useState } from 'react';
import { Profile, SALES_FA, vapi } from '@/lib/api';
import { useVendor } from '@/components/useVendor';
import ProfileForm, { emptyProfile, ProfileInput } from '@/components/ProfileForm';
import Msg from '@/components/Msg';
import { Empty, Loading } from '@/components/States';
import { BRAND } from '@/lib/brand';

type Doc = { id: number; kind: string; title: string; note: string; status: string; created_at: string };
const KINDS: Record<string, string> = { business_license: 'جواز کسب', national_id: 'کارت ملی', tax: 'گواهی مالیاتی', other: 'سایر' };

export default function ProfilePage() {
  const { profile, reload } = useVendor();
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ t: string; err?: boolean }>({ t: '' });
  const [docs, setDocs] = useState<Doc[]>([]);
  const [doc, setDoc] = useState({ kind: 'business_license', title: '', note: '' });
  const loadDocs = useCallback(() => { vapi<Doc[]>('/me/documents').then(setDocs).catch(() => setDocs([])); }, []);
  useEffect(() => { if (profile) loadDocs(); }, [profile, loadDocs]);
  async function save(v: ProfileInput) {
    setBusy(true);
    const { slug: _slug, ...rest } = v;
    try { await vapi<Profile>('/me', { method: 'PATCH', body: JSON.stringify(rest) }); setMsg({ t: 'پروفایل ذخیره شد' }); reload(); }
    catch (e) { setMsg({ t: (e as Error).message, err: true }); } finally { setBusy(false); }
  }
  async function addDoc(e: React.FormEvent) {
    e.preventDefault();
    try { await vapi('/me/documents', { method: 'POST', body: JSON.stringify(doc) }); setDoc({ ...doc, title: '', note: '' }); loadDocs(); }
    catch (ex) { setMsg({ t: (ex as Error).message, err: true }); }
  }
  if (!profile) return <Loading />;
  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1 style={{ margin: 0 }}>پروفایل فروشگاه</h1>
        <span className={`vp-pill ${profile.status}`}>{profile.status_fa}</span>
      </div>
      <p className="muted" style={{ margin: 0 }}>نوع فروش فعلی: {SALES_FA[profile.sales_mode]}.
        {profile.status === 'approved' && <> صفحهٔ عمومی: <a dir="ltr" style={{ textDecoration: 'underline' }} href={`${BRAND.shopUrl}/vendors/${profile.slug}`}>{`/vendors/${profile.slug}`}</a></>}</p>
      <Msg kind={msg.err ? 'err' : 'ok'} text={msg.t} />
      <div className="card"><ProfileForm key={profile.id} initial={emptyProfile(profile)} slugLocked busy={busy} submitLabel="ذخیره تغییرات" onSubmit={save} /></div>
      <div className="card stack">
        <h2 style={{ margin: 0, fontSize: '1.1rem' }}>مدارک</h2>
        <p className="muted" style={{ margin: 0 }}>فعلاً فقط مشخصات مدرک ثبت می‌شود؛ بارگذاری فایل در فاز بعد فعال می‌شود.</p>
        <form className="vp-form" onSubmit={addDoc}>
          <div><label className="label" htmlFor="dk">نوع</label>
            <select id="dk" className="select" value={doc.kind} onChange={(e) => setDoc({ ...doc, kind: e.target.value })}>{Object.entries(KINDS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
          <div><label className="label" htmlFor="dt">عنوان / شماره</label><input id="dt" className="input" value={doc.title} onChange={(e) => setDoc({ ...doc, title: e.target.value })} required /></div>
          <div className="full"><label className="label" htmlFor="dn">توضیح</label><input id="dn" className="input" value={doc.note} onChange={(e) => setDoc({ ...doc, note: e.target.value })} /></div>
          <div className="full"><button className="btn secondary">ثبت مدرک</button></div>
        </form>
        {docs.length > 0 && <table className="table"><thead><tr><th>نوع</th><th>عنوان</th><th>وضعیت</th></tr></thead>
          <tbody>{docs.map((d) => <tr key={d.id}><td>{KINDS[d.kind] || d.kind}</td><td>{d.title}</td><td>ثبت‌شده</td></tr>)}</tbody></table>}
      </div>
    </div>
  );
}
