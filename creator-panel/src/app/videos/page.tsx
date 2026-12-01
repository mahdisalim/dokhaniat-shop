'use client';
import { FormEvent, useEffect, useState } from 'react';
import { creatorApi, stateName } from '@/lib/creator';
import { getAuth } from '@/lib/api';
import { BRAND } from '@/lib/brand';
import ProductPicker, { PickedProduct } from '@/components/ProductPicker';

type Video = {
  id: number;
  title: string;
  summary: string;
  kind: string;
  primary_product_id: number;
  tagged: number[];
  status: string;
  reason: string;
  duration_ms: number | null;
  view_count: number;
  public_id: number | null;
  deleted_at: string | null;
};
type Placement = {
  target_type: string;
  target_id: number;
  title?: string;
  role: string;
  href?: string | null;
  deleted?: boolean;
};
function VideoCover({ id, title }: { id: number; title: string }) {
  const [src, setSrc] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    let objectUrl = '';
    fetch('/api/creator/videos/' + id + '/cover', {
      headers: { Authorization: 'Bearer ' + getAuth()?.access_token },
      signal: controller.signal,
    })
      .then(async (response) => {
        if (!response.ok) return;
        const blob = await response.blob();
        if (controller.signal.aborted) return;
        objectUrl = URL.createObjectURL(blob);
        setSrc(objectUrl);
      })
      .catch(() => {});
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [id]);
  return src ? (
    <img
      src={src}
      width={120}
      height={68}
      style={{ objectFit: 'cover' }}
      alt={title}
    />
  ) : null;
}

const blank = {
  title: '',
  summary: '',
  kind: 'intro',
  primary_product_id: 0,
  tagged: [] as number[],
};
const kinds: Record<string, string> = {
  intro: 'معرفی',
  review: 'نقد',
  comparison: 'مقایسه',
  tutorial: 'آموزش',
};
export default function Videos() {
  const [rows, setRows] = useState<Video[]>(),
    [form, setForm] = useState(blank),
    [selected, setSelected] = useState<Video>(),
    [file, setFile] = useState<File>(),
    [msg, setMsg] = useState(''),
    [progress, setProgress] = useState(0),
    [busy, setBusy] = useState(false),
    [places, setPlaces] = useState<Placement[]>([]),
    [tags, setTags] = useState(false);
  const reload = () => creatorApi<Video[]>('/videos').then(setRows);
  useEffect(() => {
    reload().catch((e) => setMsg(e.message));
  }, []);
  useEffect(() => {
    if (!rows?.some((v) => v.status === 'processing')) return;
    const timer = setInterval(
      () => reload().catch((e) => setMsg(e.message)),
      2500,
    );
    return () => clearInterval(timer);
  }, [rows]);
  const active = rows?.find((v) => v.id === selected?.id);
  async function select(v: Video) {
    setSelected(v);
    setForm({ ...v });
    setFile(undefined);
    setProgress(0);
    try {
      setPlaces(
        await creatorApi<Placement[]>('/videos/' + v.id + '/placements'),
      );
    } catch (e) {
      setMsg((e as Error).message);
    }
  }
  async function upload(id: number, source: File) {
    const path = '/videos/' + id + '/upload';
    const session = await creatorApi<{
      total: number;
      offset: number;
      chunks: { offset: number; sha: string }[];
    }>(path);
    if (session.total && session.total !== source.size)
      throw Error('برای ادامه همان فایل قبلی را انتخاب کنید');
    const digestOf = async (blob: Blob) =>
      Array.from(
        new Uint8Array(
          await crypto.subtle.digest('SHA-256', await blob.arrayBuffer()),
        ),
        (n) => n.toString(16).padStart(2, '0'),
      ).join('');
    for (const [i, previous] of session.chunks.entries()) {
      const end = session.chunks[i + 1]?.offset ?? session.offset;
      if ((await digestOf(source.slice(previous.offset, end))) !== previous.sha)
        throw Error('محتوای فایل با بخش بارگذاری‌شده متفاوت است');
    }
    let offset = session.offset;
    while (offset < source.size) {
      const part = source.slice(offset, offset + 4 * 1024 * 1024);
      const sha = await digestOf(part);
      const res = await fetch(
        '/api/creator' + path + '?offset=' + offset + '&total=' + source.size,
        {
          method: 'POST',
          headers: {
            Authorization: 'Bearer ' + getAuth()?.access_token,
            'Content-Type': 'application/octet-stream',
            'X-Chunk-SHA256': sha,
          },
          body: part,
        },
      );
      if (!res.ok)
        throw Error(
          'بارگذاری کامل نشد. همان فایل را انتخاب کنید و ادامه دهید.',
        );
      offset = (await res.json()).offset;
      setProgress(Math.round((offset / source.size) * 100));
    }
  }
  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg('');
    try {
      if (!form.primary_product_id) throw Error('کالای اصلی را انتخاب کنید');
      const v = await creatorApi<Video>(
        selected ? '/videos/' + selected.id : '/videos',
        selected ? 'PUT' : 'POST',
        form,
      );
      setSelected(v);
      await reload();
      if (file) await upload(v.id, file);
      await reload();
      setMsg(file ? 'فایل برای پردازش فرستاده شد' : 'پیش‌نویس ذخیره شد');
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function action(v: Video, kind: string) {
    try {
      await creatorApi('/videos/' + v.id + '/' + kind, 'POST');
      await reload();
      setMsg('ثبت شد');
    } catch (e) {
      setMsg((e as Error).message);
    }
  }
  function pick(p: PickedProduct) {
    setForm(
      tags
        ? {
            ...form,
            tagged: [...new Set([...form.tagged, p.id])].filter(
              (id) => id !== form.primary_product_id,
            ),
          }
        : {
            ...form,
            primary_product_id: p.id,
            tagged: form.tagged.filter((id) => id !== p.id),
          },
    );
  }
  return (
    <section className="stack">
      <h1>ویدیوهای من</h1>
      <p role="status">{msg}</p>
      {rows && (
        <>
          {!rows.length && <p>اولین ویدیوی خود را برای یک کالا بسازید.</p>}
          <ul>
            {rows.map((v) => (
              <li key={v.id}>
                {v.duration_ms && !v.deleted_at ? (
                  <VideoCover id={v.id} title={v.title} />
                ) : null}
                <span>{v.view_count.toLocaleString('fa-IR')} بازدید</span>
                <button className="btn ghost" onClick={() => select(v)}>
                  {v.title}
                </button>{' '}
                {v.deleted_at ? 'حذف شد' : stateName[v.status] || v.status}{' '}
                {v.reason}
                {v.status === 'approved' && !v.deleted_at && (
                  <a href={BRAND.shopUrl + '/videos/' + v.public_id}>
                    مشاهده در فروشگاه
                  </a>
                )}
                {!!v.duration_ms &&
                  ['draft', 'rejected'].includes(v.status) &&
                  !v.deleted_at && (
                    <label>
                      کاور سفارشی (اختیاری)
                      <input
                        type="file"
                        accept="image/jpeg,image/png,image/webp"
                        onChange={async (e) => {
                          const file = e.target.files?.[0];
                          if (!file) return;
                          const data = new FormData();
                          data.set('file', file);
                          try {
                            const res = await fetch(
                              '/api/creator/videos/' + v.id + '/cover',
                              {
                                method: 'PUT',
                                body: data,
                                headers: {
                                  Authorization:
                                    'Bearer ' + getAuth()?.access_token,
                                },
                              },
                            );
                            setMsg(res.ok ? 'کاور ذخیره شد' : 'کاور ذخیره نشد');
                          } catch {
                            setMsg('ارتباط برقرار نشد');
                          }
                        }}
                      />
                    </label>
                  )}
                {v.duration_ms &&
                  ['draft', 'rejected'].includes(v.status) &&
                  !v.deleted_at && (
                    <button className="btn" onClick={() => action(v, 'submit')}>
                      ارسال برای بررسی
                    </button>
                  )}
                {v.deleted_at && (
                  <button onClick={() => action(v, 'restore')}>بازیابی</button>
                )}
              </li>
            ))}
          </ul>
          {selected && (
            <section className="card">
              <h2>کجاها نمایش داده می‌شود</h2>
              {selected.status !== 'approved' && (
                <p>بعد از انتشار اینجا نمایش داده می‌شود</p>
              )}
              {places.map((p) => (
                <p key={p.target_type + p.target_id}>
                  {
                    {
                      primary: 'کالای اصلی',
                      tagged: 'کالای مرتبط',
                      embedded: 'مقاله',
                      profile: 'پروفایل شما',
                    }[p.role as 'primary' | 'tagged' | 'embedded' | 'profile']
                  }
                  {' · '}
                  {p.href ? (
                    <a href={BRAND.shopUrl + p.href}>{p.title}</a>
                  ) : p.deleted ? (
                    'کالای اصلی حذف شد؛ کالای دیگری انتخاب کنید'
                  ) : (
                    p.title || 'کالا ' + p.target_id
                  )}
                </p>
              ))}
              <button
                className="btn secondary"
                onClick={() => {
                  setSelected(undefined);
                  setForm(blank);
                  setPlaces([]);
                  setFile(undefined);
                }}
              >
                ساخت ویدیوی جدید
              </button>
            </section>
          )}
          {(!active ||
            ['draft', 'uploading', 'rejected', 'approved'].includes(
              active.status,
            )) && (
            <form className="stack" onSubmit={save}>
              <section className="card stack">
                <h2>کالاهای مرتبط</h2>
                <label>
                  <input
                    type="checkbox"
                    checked={tags}
                    onChange={(e) => setTags(e.target.checked)}
                  />{' '}
                  انتخاب کالای مقایسه
                </label>
                <ProductPicker onPick={pick} />
                <p>
                  کالای اصلی {form.primary_product_id || 'انتخاب نشده'} ·
                  کالاهای مرتبط {form.tagged.join('، ')}
                </p>
              </section>
              <section className="card">
                <h2>فایل ویدیو</h2>
                <label>
                  انتخاب یا ادامهٔ بارگذاری
                  <input
                    type="file"
                    accept="video/mp4,video/quicktime,video/webm"
                    onChange={(e) => setFile(e.target.files?.[0])}
                  />
                </label>
                {busy && (
                  <progress
                    value={progress}
                    max={100}
                    aria-label="پیشرفت بارگذاری"
                  />
                )}
              </section>
              <section className="card stack">
                <h2>مشخصات ویدیو</h2>
                <label>
                  عنوان
                  <input
                    className="input"
                    required
                    value={form.title}
                    onChange={(e) =>
                      setForm({ ...form, title: e.target.value })
                    }
                  />
                </label>
                <label>
                  معرفی کوتاه
                  <textarea
                    className="input"
                    value={form.summary}
                    onChange={(e) =>
                      setForm({ ...form, summary: e.target.value })
                    }
                  />
                </label>
                <label>
                  نوع ویدیو
                  <select
                    className="input"
                    value={form.kind}
                    onChange={(e) => setForm({ ...form, kind: e.target.value })}
                  >
                    {Object.entries(kinds).map(([v, n]) => (
                      <option key={v} value={v}>
                        {n}
                      </option>
                    ))}
                  </select>
                </label>
              </section>
              <button className="btn" disabled={busy}>
                {active?.status === 'approved'
                  ? 'ذخیرهٔ نسخهٔ جدید'
                  : 'ذخیره و بارگذاری'}
              </button>
            </form>
          )}
        </>
      )}
    </section>
  );
}
