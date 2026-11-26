'use client';
import { BRAND, bev } from '@/lib/brand';
import { useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { api, apiUpload } from '@/lib/api';
import { useToast } from '@/context/ToastContext';
import { useConfirm } from '@/context/ConfirmContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import { IMG_ACCEPT } from '@/lib/images';
import BlockEditor, { type Block } from './BlockEditor';
import ProductPicker from '../ProductPicker';
import TagInput from './TagInput';
import { type Author, type AuthorsResp, DEFAULT_AVATAR } from '@/lib/authors';

type Status = 'draft' | 'scheduled' | 'published';
type Form = {
  slug: string; title_fa: string; excerpt_fa: string; status: Status; publish_at: string; category_fa: string; tags: string[];
  author_fa: string; author_id: number | null; cover_path: string; cover_srcset: string; meta_title_fa: string; meta_description_fa: string;
  products: { id: number; name_fa: string }[]; blocks: Block[];
};
const EMPTY: Form = {
  slug: '', title_fa: '', excerpt_fa: '', status: 'draft', publish_at: '', category_fa: '', tags: [], author_fa: `تیم ${BRAND.name}`, author_id: null,
  cover_path: '', cover_srcset: '', meta_title_fa: '', meta_description_fa: '', products: [], blocks: [],
};
const STATUS_FA: Record<Status, string> = { draft: 'پیش‌نویس', scheduled: 'زمان‌بندی‌شده', published: 'منتشرشده' };

function slugify(s: string) {
  return s.trim().toLowerCase().replace(/[^a-z0-9\s-]/g, '').replace(/\s+/g, '-').replace(/-+/g, '-').replace(/^-|-$/g, '');
}
function toLocalInput(iso?: string | null) {
  if (!iso) return '';
  const d = new Date(iso);
  const p = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}
function storeOrigin() {
  if (typeof window === 'undefined') return '';
  return `${window.location.protocol}//${window.location.host.replace(/^admin\./, '')}`;
}

export default function BlogEditor({ articleId }: { articleId?: number }) {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const confirmDlg = useConfirm();
  const router = useRouter();
  const [f, setF] = useState<Form>(EMPTY);
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [device, setDevice] = useState<'desktop' | 'mobile'>('desktop');
  const [pview, setPview] = useState<'article' | 'card'>('article');
  const [preview, setPreview] = useState<Record<string, unknown> | null>(null);
  const [pErr, setPErr] = useState('');
  const [frameReady, setFrameReady] = useState(false);
  const frame = useRef<HTMLIFrameElement>(null);
  const slugTouched = useRef(!!articleId);

  const set = (patch: Partial<Form>) => { setF((x) => ({ ...x, ...patch })); setDirty(true); };
  const [authors, setAuthors] = useState<Author[]>([]);
  useEffect(() => { if (ready) api<AuthorsResp>('/catalog/admin/authors').then((d) => setAuthors(d.items)).catch(() => setAuthors([])); }, [ready]); // eslint-disable-line
  const author = authors.find((x) => x.id === f.author_id) || null;

  useEffect(() => {
    if (!ready || !articleId) return;
    api<any>(`/catalog/admin/articles/${articleId}`).then((a) => {
      const cards = a.product_cards || {};
      setF({
        slug: a.slug, title_fa: a.title_fa, excerpt_fa: a.excerpt_fa || '', status: a.status, publish_at: toLocalInput(a.publish_at),
        category_fa: a.category_fa || '', tags: a.tags || [], author_fa: a.author_fa || '', author_id: a.author_id ?? null,
        cover_path: a.cover_path || '', cover_srcset: a.cover_srcset || '', meta_title_fa: a.meta_title_fa || '', meta_description_fa: a.meta_description_fa || '',
        products: (a.products || []).map((p: any) => ({ id: p.id, name_fa: p.name_fa })),
        blocks: (a.blocks || []).map((b: any) => (b.type === 'product' ? { ...b, name_fa: cards[String(b.product_id)]?.name_fa } : b)),
      });
    }).catch((e) => toast.push(String(e.message || e), 'danger'));
  }, [ready, articleId]); // eslint-disable-line

  // suggestions only re-run when text-ish content changes (debounced in TagInput)
  const suggestBlocks = useMemo(() => f.blocks.filter((b) => b.type !== 'product'), [f.blocks]);

  function body() {
    return {
      slug: f.slug.trim(), title_fa: f.title_fa.trim(), excerpt_fa: f.excerpt_fa, status: f.status,
      publish_at: f.status === 'scheduled' && f.publish_at ? new Date(f.publish_at).toISOString() : null,
      category_fa: f.category_fa, tags: f.tags, author_fa: f.author_fa, author_id: f.author_id,
      cover_path: f.cover_path || '', cover_srcset: f.cover_srcset, meta_title_fa: f.meta_title_fa, meta_description_fa: f.meta_description_fa,
      product_ids: f.products.map((p) => p.id),
      blocks: f.blocks.filter((b) => b.type !== 'product' || b.product_id).map((b) => (b.type === 'product' ? { type: 'product', product_id: b.product_id } : b)),
    };
  }

  // live preview: sanitized storefront payload from the catalog, rendered by the storefront itself in the iframe
  useEffect(() => {
    if (!ready) return;
    const h = setTimeout(async () => {
      if (!f.title_fa.trim()) { setPErr('برای پیش‌نمایش، عنوان مقاله را وارد کنید.'); return; }
      try {
        const d = await api<Record<string, unknown>>('/catalog/admin/articles/preview', { method: 'POST', body: JSON.stringify({ ...body(), slug: body().slug || 'preview', status: f.status === 'scheduled' && !f.publish_at ? 'draft' : f.status }) });
        setPreview(d); setPErr('');
      } catch (e: any) { setPErr(String(e.message || e)); }
    }, 600);
    return () => clearTimeout(h);
  }, [f, ready]); // eslint-disable-line

  useEffect(() => {
    function onMsg(e: MessageEvent) {
      if (e.origin !== storeOrigin()) return;
      if (e.data?.type === bev('preview-ready')) setFrameReady(true);
    }
    window.addEventListener('message', onMsg);
    return () => window.removeEventListener('message', onMsg);
  }, []);
  useEffect(() => {
    if (!preview || !frameReady || !frame.current?.contentWindow) return;
    frame.current.contentWindow.postMessage({ type: bev('article-preview'), article: preview, view: pview }, storeOrigin());
  }, [preview, frameReady, pview, device]);

  async function save(status?: Status) {
    const b = { ...body(), ...(status ? { status } : {}) };
    if (!b.title_fa) { toast.push('عنوان مقاله الزامی است', 'danger'); return; }
    if (!b.slug) { toast.push('اسلاگ (آدرس) الزامی است', 'danger'); return; }
    if (b.status === 'scheduled' && !b.publish_at) { toast.push('برای زمان‌بندی، تاریخ و ساعت انتشار را وارد کنید', 'danger'); return; }
    if (b.status === 'published' && f.status !== 'published' && !(await confirmDlg({ title: 'انتشار مقاله؟', message: 'مقاله بلافاصله در بخش راهنماهای سایت نمایش داده می‌شود.' }))) return;
    setBusy(true);
    try {
      if (articleId) {
        await api(`/catalog/admin/articles/${articleId}`, { method: 'PATCH', body: JSON.stringify(b) });
        if (status) setF((x) => ({ ...x, status }));
        toast.push('مقاله ذخیره شد', 'ok');
      } else {
        const r = await api<{ id: number }>('/catalog/admin/articles', { method: 'POST', body: JSON.stringify(b) });
        toast.push('مقاله ایجاد شد', 'ok');
        router.push(`/blog/${r.id}`);
      }
      setDirty(false);
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); } finally { setBusy(false); }
  }

  async function remove() {
    if (!articleId || !(await confirmDlg({ title: 'حذف مقاله؟', message: 'این کار برگشت‌پذیر نیست.', danger: true }))) return;
    try { await api(`/catalog/admin/articles/${articleId}`, { method: 'DELETE' }); toast.push('مقاله حذف شد', 'ok'); router.push('/blog'); }
    catch (e: any) { toast.push(String(e.message || e), 'danger'); }
  }

  async function uploadCover(file?: File | null) {
    if (!file) return;
    try { const r = await apiUpload<{ src: string; srcset: string }>('/catalog/admin/blog/images', file); set({ cover_path: r.src, cover_srcset: r.srcset }); }
    catch (e: any) { toast.push(String(e.message || e), 'danger'); }
  }

  const reading = Number((preview as any)?.reading_minutes || 0);
  const seoTitle = (f.meta_title_fa || f.title_fa || 'عنوان مقاله').trim();
  const seoDesc = (f.meta_description_fa || f.excerpt_fa || '').trim();
  const url = useMemo(() => `${storeOrigin().replace(/^https?:\/\//, '')}/guides/${f.slug || 'slug'}`, [f.slug]);

  if (!ready) return null;
  return (
    <div className="stack editor-page">
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <div>
          <Link href="/blog" className="muted">← بلاگ و راهنماها</Link>
          <h1 style={{ margin: 0 }}>{articleId ? 'ویرایش مقاله' : 'مقالهٔ جدید'}</h1>
          <span className="muted" style={{ fontSize: 13 }}>
            وضعیت: {STATUS_FA[f.status]}{reading ? ` · زمان مطالعه حدود ${reading} دقیقه` : ''}{dirty ? ' · تغییرات ذخیره نشده' : ''}
          </span>
        </div>
        <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
          <button type="button" className="btn secondary" disabled={busy} onClick={() => save('draft')}>ذخیرهٔ پیش‌نویس</button>
          <button type="button" className="btn" disabled={busy} onClick={() => save()}>ذخیره</button>
          {articleId && <button type="button" className="btn ghost" onClick={remove}>حذف</button>}
        </div>
      </div>

      <div className="editor-layout blog-editor">
        <div className="stack" style={{ flex: '1 1 460px', minWidth: 0 }}>
          <section className="card stack">
            <label className="label" htmlFor="a-title">عنوان</label>
            <input id="a-title" className="input" style={{ fontSize: '1.15rem', fontWeight: 700 }} value={f.title_fa}
              onChange={(e) => set({ title_fa: e.target.value, ...(slugTouched.current ? {} : { slug: slugify(e.target.value) || f.slug }) })} />
            <label className="label" htmlFor="a-slug">اسلاگ (آدرس انگلیسی)</label>
            <input id="a-slug" className="input" dir="ltr" value={f.slug} placeholder="what-is-bms" onChange={(e) => { slugTouched.current = true; set({ slug: slugify(e.target.value) }); }} />
            <label className="label" htmlFor="a-exc">خلاصه (در کارت مقاله و نتایج جستجو)</label>
            <textarea id="a-exc" className="input" rows={3} maxLength={1000} value={f.excerpt_fa} onChange={(e) => set({ excerpt_fa: e.target.value })} />
          </section>

          <section className="card stack">
            <h2 className="editor-h">متن مقاله</h2>
            <BlockEditor blocks={f.blocks} onChange={(blocks) => set({ blocks })} />
          </section>

          <section className="card stack">
            <h2 className="editor-h">انتشار و دسته‌بندی</h2>
            <div className="cms-grid">
              <div className="stack" style={{ gap: 4 }}>
                <label className="label" htmlFor="a-status">وضعیت</label>
                <select id="a-status" className="input" value={f.status} onChange={(e) => set({ status: e.target.value as Status })}>
                  <option value="draft">پیش‌نویس</option>
                  <option value="scheduled">زمان‌بندی‌شده</option>
                  <option value="published">منتشرشده</option>
                </select>
              </div>
              {f.status === 'scheduled' && (
                <div className="stack" style={{ gap: 4 }}>
                  <label className="label" htmlFor="a-at">زمان انتشار</label>
                  <input id="a-at" type="datetime-local" className="input" dir="ltr" value={f.publish_at} onChange={(e) => set({ publish_at: e.target.value })} />
                </div>
              )}
              <div className="stack" style={{ gap: 4 }}>
                <label className="label" htmlFor="a-cat">دسته</label>
                <input id="a-cat" className="input" list="blog-cats" value={f.category_fa} onChange={(e) => set({ category_fa: e.target.value })} />
                <datalist id="blog-cats">{['راهنمای خرید', 'نگهداری', 'معرفی کالا', 'اخبار'].map((c) => <option key={c} value={c} />)}</datalist>
              </div>
              <div className="stack" style={{ gap: 4, gridColumn: '1 / -1' }}>
                <label className="label" htmlFor="a-tags">برچسب‌ها</label>
                <TagInput value={f.tags} onChange={(tags) => set({ tags })}
                  suggestFor={{ title_fa: f.title_fa, excerpt_fa: f.excerpt_fa, category_fa: f.category_fa, blocks: suggestBlocks }} />
              </div>
              <div className="stack" style={{ gap: 4, gridColumn: '1 / -1' }}>
                <label className="label" htmlFor="a-author-id">نویسنده</label>
                <div className="row" style={{ gap: 10, alignItems: 'center' }}>
                  <img className="avatar-sm" src={author?.avatar_url || DEFAULT_AVATAR} alt="" width={36} height={36} />
                  <select id="a-author-id" className="input" style={{ flex: 1, minWidth: 180 }} value={f.author_id ?? ''}
                    onChange={(e) => { const id = e.target.value ? Number(e.target.value) : null; const au = authors.find((x) => x.id === id); set({ author_id: id, ...(au ? { author_fa: au.name_fa } : {}) }); }}>
                    <option value="">نام دلخواه (آواتار پیش‌فرض)</option>
                    {authors.filter((x) => x.is_active || x.id === f.author_id).map((x) => <option key={x.id} value={x.id}>{x.name_fa}</option>)}
                  </select>
                  <Link className="btn sm ghost" href="/blog/authors" target="_blank">مدیریت نویسندگان</Link>
                </div>
                {!f.author_id && (
                  <input id="a-author" aria-label="نام نویسنده" className="input" value={f.author_fa} placeholder="نام نویسنده" onChange={(e) => set({ author_fa: e.target.value })} />
                )}
              </div>
            </div>
            <span className="label">تصویر شاخص</span>
            {f.cover_path ? <img src={f.cover_path} alt="" style={{ maxWidth: 320, borderRadius: 12, aspectRatio: '16/9', objectFit: 'cover' }} /> : <span className="muted" style={{ fontSize: 13 }}>بدون تصویر؛ کارت مقاله با طرح پیش‌فرض نمایش داده می‌شود.</span>}
            <div className="row" style={{ gap: 6 }}>
              <input type="file" accept={IMG_ACCEPT} onChange={(e) => uploadCover(e.target.files?.[0])} />
              {f.cover_path && <button type="button" className="btn sm ghost" onClick={() => set({ cover_path: '', cover_srcset: '' })}>حذف تصویر</button>}
            </div>
            <span className="label">محصولات مرتبط</span>
            {f.products.map((p) => (
              <div key={p.id} className="row" style={{ justifyContent: 'space-between' }}>
                <span>{p.name_fa}</span>
                <button type="button" className="btn sm ghost" onClick={() => set({ products: f.products.filter((x) => x.id !== p.id) })}>حذف</button>
              </div>
            ))}
            <ProductPicker exclude={f.products.map((p) => p.id)} onPick={(p) => set({ products: [...f.products, { id: p.id, name_fa: p.name_fa }] })} />
          </section>

          <section className="card stack">
            <h2 className="editor-h">سئو</h2>
            <label className="label" htmlFor="a-mt">عنوان سئو <span className="muted">({seoTitle.length}/60)</span></label>
            <input id="a-mt" className="input" maxLength={255} placeholder={f.title_fa} value={f.meta_title_fa} onChange={(e) => set({ meta_title_fa: e.target.value })} />
            <label className="label" htmlFor="a-md">توضیح سئو <span className="muted">({seoDesc.length}/160)</span></label>
            <textarea id="a-md" className="input" rows={2} maxLength={512} placeholder={f.excerpt_fa} value={f.meta_description_fa} onChange={(e) => set({ meta_description_fa: e.target.value })} />
            <div className="seo-snippet" aria-label="پیش‌نمایش نتیجهٔ گوگل">
              <div className="seo-url" dir="ltr">{url}</div>
              <div className="seo-title">{seoTitle.length > 60 ? `${seoTitle.slice(0, 60)}…` : seoTitle}</div>
              <div className="seo-desc">{seoDesc ? (seoDesc.length > 160 ? `${seoDesc.slice(0, 160)}…` : seoDesc) : 'خلاصه یا توضیح سئو را وارد کنید.'}</div>
            </div>
          </section>
        </div>

        <aside className="card stack blog-preview" aria-label="پیش‌نمایش زنده">
          <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 6 }}>
            <strong>پیش‌نمایش زنده</strong>
            <div className="row" style={{ gap: 4 }}>
              <button type="button" className={`chip${pview === 'article' ? ' active' : ''}`} onClick={() => setPview('article')}>مقاله</button>
              <button type="button" className={`chip${pview === 'card' ? ' active' : ''}`} onClick={() => setPview('card')}>کارت</button>
              <button type="button" className={`chip${device === 'desktop' ? ' active' : ''}`} onClick={() => setDevice('desktop')}>دسکتاپ</button>
              <button type="button" className={`chip${device === 'mobile' ? ' active' : ''}`} onClick={() => setDevice('mobile')}>موبایل</button>
            </div>
          </div>
          {pErr && <p className="muted" style={{ margin: 0, fontSize: 13 }}>{pErr}</p>}
          <div className={`blog-frame-wrap ${device}`}>
            <iframe ref={frame} title="پیش‌نمایش مقاله" src={`${storeOrigin()}/guides/preview`} className="blog-frame" />
          </div>
          <span className="muted" style={{ fontSize: 12 }}>پیش‌نمایش با همان اجزای فروشگاه رندر می‌شود و چیزی ذخیره نمی‌کند.</span>
        </aside>
      </div>
    </div>
  );
}
