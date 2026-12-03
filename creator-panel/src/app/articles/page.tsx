'use client';
import { FormEvent, useEffect, useState } from 'react';
import BlockEditor, { Block } from '@/components/blog/BlockEditor';
import { creatorApi, stateName } from '@/lib/creator';
import { BRAND } from '@/lib/brand';
type Article = {
  id: number;
  title: string;
  excerpt: string;
  blocks_json: Block[];
  status: string;
  review_note: string;
};
const empty = {
  id: 0,
  title: '',
  excerpt: '',
  blocks_json: [],
  status: 'draft',
  review_note: '',
};
export default function Articles() {
  const [rows, setRows] = useState<Article[]>(),
    [a, setA] = useState<Article>(empty),
    [msg, setMsg] = useState(''),
    [busy, setBusy] = useState(false);
  function reload() {
    return creatorApi<Article[]>('/articles').then(setRows);
  }
  useEffect(() => {
    reload().catch((e) => setMsg(e.message));
  }, []);
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    const send =
      (e.nativeEvent as SubmitEvent).submitter?.getAttribute('value') ===
      'submit';
    try {
      const saved = await creatorApi<Article>(
        a.id ? '/articles/' + a.id : '/articles',
        a.id ? 'PUT' : 'POST',
        a,
      );
      setA(saved);
      if (send) {
        await creatorApi('/articles/' + saved.id + '/submit', 'POST');
        setA(empty);
      }
      await reload();
      setMsg(send ? 'برای بررسی ارسال شد' : 'ذخیره شد');
    } catch (err) {
      setMsg((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="stack">
      <h1>مقاله‌ها</h1>
      <p role="status">{msg}</p>
      {rows && (
        <>
          <ul>
            {rows.map((r) => (
              <li key={r.id}>
                {r.title} · {stateName[r.status]} {r.review_note}{' '}
                {r.status === 'published' ? (
                  <a href={BRAND.shopUrl + '/guides/creator-article-' + r.id}>
                    مشاهده در فروشگاه
                  </a>
                ) : (
                  ['draft', 'rejected', 'needs_changes'].includes(r.status) && (
                    <button onClick={() => setA(r)}>ویرایش</button>
                  )
                )}
              </li>
            ))}
          </ul>
          <form onSubmit={save} className="card stack">
            <h2>{a.id ? 'ویرایش مقاله' : 'مقالهٔ جدید'}</h2>
            <label>
              عنوان
              <input
                className="input"
                required
                value={a.title}
                onChange={(e) => setA({ ...a, title: e.target.value })}
              />
            </label>
            <label>
              چکیده
              <textarea
                className="input"
                value={a.excerpt}
                onChange={(e) => setA({ ...a, excerpt: e.target.value })}
              />
            </label>
            <BlockEditor
              blocks={a.blocks_json}
              onChange={(b) => setA({ ...a, blocks_json: b })}
            />
            <button disabled={busy} className="btn secondary">
              ذخیرهٔ پیش‌نویس
            </button>
            <button value="submit" disabled={busy} className="btn">
              ارسال برای بررسی
            </button>
          </form>
        </>
      )}
    </section>
  );
}
