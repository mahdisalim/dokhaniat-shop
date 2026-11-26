'use client';
import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { ApiError, getAuth, Profile, vapi } from '@/lib/api';
import Msg from '@/components/Msg';
import Steps from '@/components/Steps';
import { Loading } from '@/components/States';

const slugify = (s: string) => s.toLowerCase().replace(/[^a-z0-9-]+/g, '-').replace(/-+/g, '-').replace(/^-|-$/g, '').slice(0, 64);

/** Start of the application: shop name + public address; the rest happens in the onboarding wizard. */
export default function ApplyPage() {
  const router = useRouter();
  const [loaded, setLoaded] = useState(false);
  const [name, setName] = useState('');
  const [slug, setSlug] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  useEffect(() => {
    if (!getAuth()) { router.replace('/signup'); return; }
    vapi<Profile>('/me')
      .then((p) => router.replace(p.status === 'approved' ? '/' : '/onboarding'))
      .catch((e: ApiError) => { if (e.status === 401) router.replace('/login'); else setLoaded(true); });
  }, [router]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErr('');
    try {
      await vapi<Profile>('/applications', { method: 'POST', body: JSON.stringify({ shop_name_fa: name, slug }) });
      router.push('/onboarding');
    } catch (ex) { setErr((ex as Error).message); setBusy(false); }
  }

  if (!loaded) return <Loading />;
  return (
    <div className="card stack vp-auth">
      <Steps current={1} />
      <h1 style={{ margin: 0 }}>شروع ثبت‌نام فروشگاه</h1>
      <p className="muted" style={{ margin: 0 }}>نام و نشانی فروشگاه را انتخاب کنید؛ در مرحلهٔ بعد هویت، مجوزها، حساب بانکی و شیوهٔ ارسال را کامل می‌کنید.</p>
      <form className="stack" onSubmit={submit}>
        <div><label className="label" htmlFor="shop">نام فروشگاه</label>
          <input id="shop" className="input" value={name} onChange={(e) => setName(e.target.value)} required minLength={2} /></div>
        <div><label className="label" htmlFor="slug">نشانی فروشگاه (لاتین)</label>
          <input id="slug" className="input" dir="ltr" value={slug} onChange={(e) => setSlug(slugify(e.target.value))} required minLength={2}
            pattern="[a-z0-9][a-z0-9\-]*[a-z0-9]" title="حروف کوچک لاتین، عدد و خط تیره" aria-describedby="slug-h" />
          <small id="slug-h" className="muted">در آدرس صفحهٔ عمومی فروشگاه استفاده می‌شود و بعد از تأیید قابل تغییر نیست.</small></div>
        <Msg kind="err" text={err} />
        <button className="btn block" disabled={busy}>{busy ? 'در حال ثبت…' : 'ادامه'}</button>
      </form>
    </div>
  );
}
