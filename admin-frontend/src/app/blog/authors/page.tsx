'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import AvatarPicker from '@/components/admin/blog/AvatarPicker';
import { type Author, type AuthorsResp, KIND_FA } from '@/lib/authors';

type Form = { id?: number; slug: string; display_name_fa: string; bio_fa: string; kind: string; avatar_preset: string; avatar_path: string | null; is_active: boolean };
const EMPTY: Form = { slug: '', display_name_fa: '', bio_fa: '', kind: 'person', avatar_preset: 'default', avatar_path: null, is_active: true };
const slugify = (s: string) => s.trim().toLowerCase().replace(/[^a-z0-9\s-]/g, '').replace(/\s+/g, '-').replace(/-+/g, '-').replace(/^-|-$/g, '');

export default function AuthorsPage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const [data, setData] = useState<AuthorsResp | null>(null);
  const [f, setF] = useState<Form | null>(null);
  const [busy, setBusy] = useState(false);
  const load = () => api<AuthorsResp>('/catalog/admin/authors').then(setData).catch((e) => { setData({ presets: ['default'], kinds: ['team', 'person'], items: [] }); toast.push(String(e.message || e), 'danger'); });
  useEffect(() => { if (ready) load(); }, [ready]); // eslint-disable-line

  const edit = (a: Author) => setF({ id: a.id, slug: a.slug, display_name_fa: a.name_fa, bio_fa: a.bio_fa, kind: a.kind, avatar_preset: a.avatar_preset, avatar_path: a.avatar_path, is_active: a.is_active });

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!f) return;
    setBusy(true);
    try {
      const { id, ...body } = f;
      await api(id ? `/catalog/admin/authors/${id}` : '/catalog/admin/authors', { method: id ? 'PATCH' : 'POST', body: JSON.stringify(body) });
      toast.push('نویسنده ذخیره شد', 'ok');
      setF(null); load();
    } catch (err: any) { toast.push(String(err.message || err), 'danger'); } finally { setBusy(false); }
  }

  if (!ready) return null;
  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
        <div className="stack" style={{ gap: 2 }}>
          <nav className="muted" style={{ fontSize: 13 }}><Link href="/blog">بلاگ و راهنماها</Link> / نویسندگان</nav>
          <h1 style={{ margin: 0 }}>نویسندگان</h1>
          <p className="muted" style={{ margin: 0 }}>نام و آواتاری که کنار هر مقاله نمایش داده می‌شود. آواتار آماده انتخاب کنید یا تصویر بارگذاری کنید.</p>
        </div>
        {!f && <button type="button" className="btn" onClick={() => setF({ ...EMPTY })}>نویسندهٔ جدید</button>}
      </div>

      {f && (
        <form className="card stack" onSubmit={save} aria-label={f.id ? 'ویرایش نویسنده' : 'نویسندهٔ جدید'}>
          <h2 style={{ margin: 0, fontSize: '1.1rem' }}>{f.id ? `ویرایش «${f.display_name_fa}»` : 'نویسندهٔ جدید'}</h2>
          <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 12 }}>
            <div className="stack" style={{ gap: 4 }}>
              <label className="label" htmlFor="au-name">نام نمایشی</label>
              <input id="au-name" className="input" required minLength={2} value={f.display_name_fa}
                onChange={(e) => setF({ ...f, display_name_fa: e.target.value })} />
            </div>
            <div className="stack" style={{ gap: 4 }}>
              <label className="label" htmlFor="au-slug">اسلاگ (لاتین)</label>
              <input id="au-slug" className="input" dir="ltr" required minLength={2} pattern="[a-z0-9]+(-[a-z0-9]+)*" value={f.slug}
                placeholder="content-team" onChange={(e) => setF({ ...f, slug: slugify(e.target.value) })} />
            </div>
            <div className="stack" style={{ gap: 4 }}>
              <label className="label" htmlFor="au-kind">نوع</label>
              <select id="au-kind" className="input" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
                {(data?.kinds || ['team', 'person']).map((k) => <option key={k} value={k}>{KIND_FA[k] || k}</option>)}
              </select>
            </div>
            <label className="row" style={{ gap: 8, alignItems: 'center', alignSelf: 'end' }}>
              <input type="checkbox" checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} /> فعال (نمایش در مقاله‌ها)
            </label>
          </div>
          <div className="stack" style={{ gap: 4 }}>
            <label className="label" htmlFor="au-bio">معرفی کوتاه (اختیاری)</label>
            <textarea id="au-bio" className="input" rows={2} maxLength={2000} value={f.bio_fa} onChange={(e) => setF({ ...f, bio_fa: e.target.value })} />
          </div>
          <span className="label">آواتار</span>
          <AvatarPicker presets={data?.presets || ['default']} preset={f.avatar_preset} path={f.avatar_path}
            onChange={(v) => setF({ ...f, ...v })} />
          <div className="row" style={{ gap: 8 }}>
            <button className="btn" disabled={busy}>{busy ? 'در حال ذخیره…' : 'ذخیره'}</button>
            <button type="button" className="btn ghost" onClick={() => setF(null)}>انصراف</button>
          </div>
        </form>
      )}

      <div className="card">
        {!data ? (
          <div className="stack" aria-busy="true">{[0, 1, 2].map((i) => <div key={i} className="skeleton" style={{ height: 44, borderRadius: 8 }} />)}</div>
        ) : data.items.length === 0 ? (
          <div className="stack" style={{ alignItems: 'center', textAlign: 'center', padding: '1.5rem 0' }}>
            <img src="/images/avatars/default.svg" alt="" width={64} height={64} />
            <strong>هنوز نویسنده‌ای تعریف نشده است</strong>
            <span className="muted">مقاله‌ها با نام متنی و آواتار پیش‌فرض فروشگاه نمایش داده می‌شوند.</span>
          </div>
        ) : (
          <ul className="stack" style={{ listStyle: 'none', margin: 0, padding: 0, gap: 0 }}>
            {data.items.map((a) => (
              <li key={a.id} className="row" style={{ justifyContent: 'space-between', alignItems: 'center', padding: '10px 0', borderBottom: '1px solid var(--color-border)' }}>
                <div className="row" style={{ gap: 10, alignItems: 'center' }}>
                  <img className="avatar-sm" src={a.avatar_url} alt="" width={36} height={36} />
                  <div className="stack" style={{ gap: 0 }}>
                    <strong>{a.name_fa}</strong>
                    <span className="muted" style={{ fontSize: 12 }} dir="ltr">{a.slug}</span>
                  </div>
                  <span className="badge">{KIND_FA[a.kind] || a.kind}</span>
                  {!a.is_active && <span className="badge danger">غیرفعال</span>}
                </div>
                <button type="button" className="btn sm secondary" onClick={() => edit(a)} aria-label={`ویرایش ${a.name_fa}`}>ویرایش</button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
