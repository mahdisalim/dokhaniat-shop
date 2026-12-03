'use client';
import { useEffect, useState, FormEvent } from 'react';
import { getAuth } from '@/lib/api';
import EmailCheck from '@/components/EmailCheck';
import { creatorApi, Profile, stateName } from '@/lib/creator';
export default function CreatorProfile() {
  const [verified, setVerified] = useState(false);
  const [cats, setCats] = useState<{ id: number; name_fa: string }[]>([]);
  const [p, setP] = useState<Profile | null>(),
    [msg, setMsg] = useState(''),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    creatorApi<typeof cats>('/categories')
      .then(setCats)
      .catch((e) => setMsg(e.message));
    creatorApi<Profile | null>('/me/profile')
      .then(setP)
      .catch((e) => setMsg(e.message));
  }, []);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const send =
      (e.nativeEvent as SubmitEvent).submitter?.getAttribute('value') ===
      'submit';
    setBusy(true);
    try {
      const data = {
        display_name: f.get('name'),
        slug: f.get('slug'),
        bio: f.get('bio'),
        background: f.get('background'),
        topics: f.getAll('topics').map(Number),
        links: String(f.get('links')).split(/\s+/).filter(Boolean),
        content_kinds: f.getAll('kind'),
        consent: f.has('consent'),
      };
      let saved = await creatorApi<Profile>('/me/profile', 'PUT', data);
      const image = f.get('avatar');
      if (image instanceof File && image.size) {
        const upload = new FormData();
        upload.set('file', image);
        const res = await fetch('/api/creator/me/avatar', {
          method: 'POST',
          headers: { Authorization: 'Bearer ' + getAuth()?.access_token },
          body: upload,
        });
        if (!res.ok) throw Error('تصویر ذخیره نشد');
        saved = await res.json();
      }
      const sample = f.get('sample');
      if (sample instanceof File && sample.size) {
        const upload = new FormData();
        upload.set('file', sample);
        const res = await fetch('/api/creator/me/sample', {
          method: 'POST',
          headers: { Authorization: 'Bearer ' + getAuth()?.access_token },
          body: upload,
        });
        if (!res.ok) throw Error('نمونه‌کار PDF ذخیره نشد');
      }
      if (send) saved = await creatorApi<Profile>('/me/submit', 'POST');
      setP(saved);
      setMsg(send ? 'برای بررسی ارسال شد' : 'ذخیره شد');
    } catch (err) {
      setMsg((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const locked =
    p && !['needs_changes', 'draft', 'rejected'].includes(p.status);
  return (
    <section className="stack">
      <h1>تکمیل حساب تولیدکننده</h1>
      <EmailCheck onVerified={setVerified} />
      {p && (
        <p>
          {stateName[p.status]} {p.review_note}
        </p>
      )}
      <p role="status">{msg}</p>
      {p !== undefined && (
        <form key={p?.id || 0} className="card stack" onSubmit={submit}>
          <fieldset disabled={!!locked || busy} className="stack">
            <legend>معرفی عمومی و نمونه‌کار (اختیاری)</legend>
            <label>
              نام نمایشی
              <input
                name="name"
                defaultValue={p?.display_name}
                className="input"
              />
            </label>
            <label>
              نشانی پروفایل
              <input
                dir="ltr"
                name="slug"
                pattern="[a-z0-9][a-z0-9\-]{0,62}"
                defaultValue={p?.slug}
                className="input"
              />
            </label>
            <label>
              عکس پروفایل
              <input
                type="file"
                name="avatar"
                accept="image/jpeg,image/png,image/webp"
              />
            </label>
            <label>
              فایل اختیاری نمونه‌کار (PDF تا ۴ مگابایت)
              <input type="file" name="sample" accept="application/pdf" />
            </label>
            <label>
              رزومه و سابقهٔ فعالیت
              <textarea
                name="background"
                className="input"
                maxLength={3000}
                defaultValue={p?.background}
              />
            </label>
            <label>
              دربارهٔ من
              <textarea name="bio" defaultValue={p?.bio} className="input" />
            </label>
            <fieldset>
              <legend>دسته‌های تخصصی</legend>
              {cats.map((c) => (
                <label key={c.id}>
                  <input
                    type="checkbox"
                    name="topics"
                    value={c.id}
                    defaultChecked={p?.topics.includes(c.id)}
                  />{' '}
                  {c.name_fa}
                </label>
              ))}
            </fieldset>
            <label>
              پیوندهای نمونه‌کار (هر خط یک نشانی HTTPS)
              <textarea
                dir="ltr"
                name="links"
                defaultValue={p?.links.join('\n')}
                className="input"
              />
            </label>
            {['article', 'video'].map((k) => (
              <label key={k}>
                <input
                  type="checkbox"
                  name="kind"
                  value={k}
                  defaultChecked={
                    p ? p.content_kinds.includes(k) : k === 'article'
                  }
                />{' '}
                {k === 'video' ? 'ویدیو' : 'مقاله'}
              </label>
            ))}
            <label>
              <input type="checkbox" name="consent" defaultChecked={!!p} /> حقوق
              انتشار نمونه‌کار را دارم
            </label>
            <button className="btn ghost" value="save">
              ذخیرهٔ پیش‌نویس
            </button>
            <button className="btn" value="submit" disabled={!verified}>
              ارسال برای بررسی
            </button>
          </fieldset>
        </form>
      )}
    </section>
  );
}
