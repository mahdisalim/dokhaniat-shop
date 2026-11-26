'use client';
import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { ApiError, getAuth, Profile, vapi } from '@/lib/api';
import ProfileForm, { emptyProfile, ProfileInput } from '@/components/ProfileForm';
import Msg from '@/components/Msg';
import Steps from '@/components/Steps';
import { Loading } from '@/components/States';

export default function ApplyPage() {
  const router = useRouter();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [ok, setOk] = useState('');

  useEffect(() => {
    if (!getAuth()) { router.replace('/signup'); return; }
    vapi<Profile>('/me').then(setProfile).catch((e: ApiError) => { if (e.status === 401) router.replace('/login'); }).finally(() => setLoaded(true));
  }, [router]);

  async function submit(v: ProfileInput) {
    setBusy(true); setErr(''); setOk('');
    try {
      const p = await vapi<Profile>('/applications', { method: 'POST', body: JSON.stringify(v) });
      setProfile(p);
      setOk('درخواست شما ثبت شد و پس از بررسی مدیر فعال می‌شود.');
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }

  if (!loaded) return <Loading />;
  if (profile?.status === 'approved') {
    return <div className="card stack"><Msg kind="ok" text="فروشگاه شما تأیید شده است." /><a className="btn" href="/">رفتن به داشبورد</a></div>;
  }
  if (profile?.status === 'suspended') {
    return <div className="card stack"><h1 style={{ margin: 0 }}>فروشگاه تعلیق است</h1><Msg kind="err" text={profile.admin_note || 'برای پیگیری با پشتیبانی تماس بگیرید.'} /></div>;
  }
  return (
    <div className="stack">
      <Steps current={profile?.status === 'pending' ? 2 : 1} />
      <h1 style={{ margin: 0 }}>درخواست فروشندگی</h1>
      <p className="muted" style={{ margin: 0 }}>نشانی فروشگاه بعداً قابل تغییر نیست و در آدرس صفحهٔ عمومی شما استفاده می‌شود. موبایل و ایمیل برای اعلان سفارش‌های جدید است.</p>
      {profile?.status === 'pending' && <Msg text={`وضعیت: ${profile.status_fa}. تا زمان بررسی می‌توانید اطلاعات را اصلاح کنید.`} />}
      {profile?.status === 'rejected' && <Msg kind="err" text={`درخواست قبلی رد شد${profile.admin_note ? `: ${profile.admin_note}` : ''}. می‌توانید اصلاح و دوباره ارسال کنید.`} />}
      <Msg kind="ok" text={ok} />
      <Msg kind="err" text={err} />
      <div className="card">
        <ProfileForm key={profile?.id || 0} initial={emptyProfile(profile)} busy={busy} submitLabel={profile ? 'ارسال دوباره درخواست' : 'ارسال درخواست'} onSubmit={submit} />
      </div>
    </div>
  );
}
