'use client';
import { useEffect, useMemo, useState } from 'react';
import { api, apiUpload } from '@/lib/api';
import { prepareImageFile } from '@/lib/images';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';

type Node = {
  id: number; slug: string; name_fa: string; tagline_fa: string; description_fa: string;
  image_path: string | null; icon: string; applications: string[]; benefits: string[];
  consult_type: string; sort_order: number; is_active: boolean; product_count?: number;
  page_kind?: string; show_builder?: boolean; is_default?: boolean;
};
type Cat = Node & { subcategories: Node[] };
type Tree = { sections: Cat[]; consult_types: string[]; page_kinds: string[] };

const CT_LABEL: Record<string, string> = {
  '': 'ارث‌بری از بخش', general: 'عمومی', product_inquiry: 'استعلام کالا', wholesale: 'خرید عمده', vendor_lead: 'همکاری / فروشنده شوید', smart_home: 'خانه هوشمند (پکیج)', bms: 'BMS', hotel: 'هتل',
  building: 'ساختمان', smart_lock: 'دستگیره هوشمند', industrial: 'صنعتی', solar: 'خورشیدی',
};
const ICONS = ['cigarette', 'cigar', 'hookah', 'vape', 'pipe', 'lighter', 'leaf', 'ashtray', 'bottle', 'coal', 'paper', 'box', 'gift', 'building', 'dashboard', 'home', 'hotel', 'switch', 'module', 'energy', 'shield', 'sparkle', 'lock', 'factory', 'sensor', 'people', 'asset', 'folder', 'sun', 'battery', 'panel', 'sunhome'];

type Draft = {
  name_fa: string; slug: string; tagline_fa: string; description_fa: string; image_path: string; icon: string;
  applications: string; benefits: string; consult_type: string; is_active: boolean; page_kind: string; show_builder: boolean;
};
const toDraft = (n: Node): Draft => ({
  name_fa: n.name_fa, slug: n.slug, tagline_fa: n.tagline_fa || '', description_fa: n.description_fa || '',
  image_path: n.image_path || '', icon: n.icon || '', applications: (n.applications || []).join('\n'),
  benefits: (n.benefits || []).join('\n'), consult_type: n.consult_type || '', is_active: n.is_active,
  page_kind: n.page_kind || 'products', show_builder: !!n.show_builder,
});

function Editor({ node, kind, consultTypes, pageKinds, onSaved, onCancel }: {
  node: Node; kind: 'category' | 'subcategory'; consultTypes: string[]; pageKinds: string[];
  onSaved: () => Promise<void>; onCancel: () => void;
}) {
  const toast = useToast();
  const [d, setD] = useState<Draft>(toDraft(node));
  const [busy, setBusy] = useState(false);
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setD((x) => ({ ...x, [k]: v }));
  const base = kind === 'category' ? `/catalog/admin/sections/categories/${node.id}` : `/catalog/admin/sections/subcategories/${node.id}`;
  const fid = `${kind}-${node.id}`;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!d.name_fa.trim()) { toast.push('نام الزامی است', 'danger'); return; }
    setBusy(true);
    try {
      const body: Record<string, unknown> = {
        name_fa: d.name_fa, slug: d.slug, tagline_fa: d.tagline_fa, description_fa: d.description_fa,
        image_path: d.image_path, icon: d.icon, consult_type: d.consult_type, is_active: d.is_active,
        applications: d.applications.split('\n').map((s) => s.trim()).filter(Boolean),
        benefits: d.benefits.split('\n').map((s) => s.trim()).filter(Boolean),
      };
      if (kind === 'subcategory') { body.page_kind = d.page_kind; body.show_builder = d.show_builder; }
      await api(base, { method: 'PATCH', body: JSON.stringify(body) });
      toast.push('ذخیره شد', 'ok');
      await onSaved();
    } catch (err: any) { toast.push(String(err.message || err), 'danger'); }
    finally { setBusy(false); }
  }

  async function upload(f: File | undefined) {
    if (!f) return;
    try {
      const readyFile = await prepareImageFile(f);
      const r = await apiUpload<{ image_path: string }>(`${base}/image`, readyFile);
      set('image_path', r.image_path);
      toast.push('تصویر آپلود شد', 'ok');
    } catch (err: any) { toast.push(String(err.message || err), 'danger'); }
  }

  return (
    <form className="cms-editor stack" onSubmit={save} aria-label={`ویرایش ${node.name_fa}`}>
      <div className="cms-grid">
        <div><label className="label" htmlFor={`${fid}-name`}>نام *</label>
          <input id={`${fid}-name`} className="input" value={d.name_fa} onChange={(e) => set('name_fa', e.target.value)} required maxLength={255} /></div>
        <div><label className="label" htmlFor={`${fid}-slug`}>اسلاگ (آدرس)</label>
          <input id={`${fid}-slug`} className="input" dir="ltr" value={d.slug} onChange={(e) => set('slug', e.target.value)} pattern="[a-z0-9][a-z0-9-]*" /></div>
        <div className="cms-wide"><label className="label" htmlFor={`${fid}-tag`}>شعار کوتاه</label>
          <input id={`${fid}-tag`} className="input" value={d.tagline_fa} onChange={(e) => set('tagline_fa', e.target.value)} maxLength={255} /></div>
        <div className="cms-wide"><label className="label" htmlFor={`${fid}-desc`}>توضیحات</label>
          <textarea id={`${fid}-desc`} className="input" rows={4} value={d.description_fa} onChange={(e) => set('description_fa', e.target.value)} maxLength={8000} /></div>
        <div><label className="label" htmlFor={`${fid}-apps`}>کاربردها (هر خط یک مورد)</label>
          <textarea id={`${fid}-apps`} className="input" rows={5} value={d.applications} onChange={(e) => set('applications', e.target.value)} /></div>
        <div><label className="label" htmlFor={`${fid}-ben`}>مزایا (هر خط یک مورد)</label>
          <textarea id={`${fid}-ben`} className="input" rows={5} value={d.benefits} onChange={(e) => set('benefits', e.target.value)} /></div>
        <div><label className="label" htmlFor={`${fid}-icon`}>آیکن</label>
          <select id={`${fid}-icon`} className="input" value={d.icon} onChange={(e) => set('icon', e.target.value)}>
            <option value="">پیش‌فرض</option>
            {ICONS.map((i) => <option key={i} value={i}>{i}</option>)}
          </select></div>
        <div><label className="label" htmlFor={`${fid}-ct`}>نوع فرم مشاوره</label>
          <select id={`${fid}-ct`} className="input" value={d.consult_type} onChange={(e) => set('consult_type', e.target.value)}>
            {(kind === 'subcategory' ? ['', ...consultTypes] : consultTypes).map((c) => <option key={c} value={c}>{CT_LABEL[c] || c}</option>)}
          </select></div>
        {kind === 'subcategory' && (
          <div><label className="label" htmlFor={`${fid}-pk`}>نوع صفحه</label>
            <select id={`${fid}-pk`} className="input" value={d.page_kind} onChange={(e) => set('page_kind', e.target.value)}>
              {pageKinds.map((k) => <option key={k} value={k}>{k === 'projects' ? 'پروژه‌ها' : 'محصولات'}</option>)}
            </select></div>
        )}
        <div className="cms-wide">
          <label className="label" htmlFor={`${fid}-img`}>تصویر</label>
          <div className="row" style={{ gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            {d.image_path && <img src={d.image_path} alt="" width={96} height={64} style={{ objectFit: 'cover', borderRadius: 8 }} />}
            <input id={`${fid}-img`} className="input" aria-label="مسیر تصویر دسته‌بندی" dir="ltr" style={{ flex: '1 1 220px' }} placeholder="/images/... یا /media/..." value={d.image_path} onChange={(e) => set('image_path', e.target.value)} />
            <label className="btn sm secondary" style={{ cursor: 'pointer' }}>
              آپلود
              <input type="file" aria-label="انتخاب تصویر دسته‌بندی" accept="image/png,image/jpeg,image/webp,image/gif,image/avif" className="sr-only" onChange={(e) => upload(e.target.files?.[0])} />
            </label>
          </div>
        </div>
        <label className="cms-check"><input type="checkbox" checked={d.is_active} onChange={(e) => set('is_active', e.target.checked)} /> نمایش در سایت</label>
        {kind === 'subcategory' && (
          <label className="cms-check"><input type="checkbox" checked={d.show_builder} onChange={(e) => set('show_builder', e.target.checked)} /> نمایش ابزار «خانه هوشمند من»</label>
        )}
      </div>
      <div className="row" style={{ justifyContent: 'flex-end', gap: 8 }}>
        <button type="button" className="btn sm secondary" onClick={onCancel}>انصراف</button>
        <button type="submit" className="btn sm" disabled={busy}>{busy ? 'در حال ذخیره…' : 'ذخیره'}</button>
      </div>
    </form>
  );
}

export default function CategoriesPage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const [tree, setTree] = useState<Tree | null>(null);
  const [editing, setEditing] = useState<string>('');
  const [adding, setAdding] = useState<number | null>(null);
  const [newSub, setNewSub] = useState({ slug: '', name_fa: '', tagline_fa: '' });
  const [openCat, setOpenCat] = useState<number | null>(null);
  const [addingSection, setAddingSection] = useState(false);
  const [newSection, setNewSection] = useState({ slug: '', name_fa: '', tagline_fa: '', consult_type: 'general' });
  const [pendingDelete, setPendingDelete] = useState<{ kind: 'category' | 'subcategory'; id: number; name: string; count: number } | null>(null);
  const [reassignTo, setReassignTo] = useState<number | ''>('');

  async function refresh() {
    setTree(await api<Tree>('/catalog/admin/sections'));
  }
  useEffect(() => { if (ready) refresh().catch((e: any) => toast.push(String(e.message || e), 'danger')); }, [ready]); // eslint-disable-line

  async function move(kind: 'category' | 'subcategory', list: Node[], idx: number, dir: -1 | 1) {
    const j = idx + dir;
    if (j < 0 || j >= list.length) return;
    const ids = list.map((n) => n.id);
    [ids[idx], ids[j]] = [ids[j], ids[idx]];
    try {
      await api('/catalog/admin/sections/reorder', { method: 'POST', body: JSON.stringify({ kind, ids }) });
      await refresh();
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
  }

  async function toggle(kind: 'category' | 'subcategory', n: Node) {
    const path = kind === 'category' ? `/catalog/admin/sections/categories/${n.id}` : `/catalog/admin/sections/subcategories/${n.id}`;
    try {
      await api(path, { method: 'PATCH', body: JSON.stringify({ is_active: !n.is_active }) });
      toast.push(n.is_active ? 'پنهان شد' : 'نمایش داده شد', 'ok');
      await refresh();
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
  }

  async function addSection(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api('/catalog/admin/sections/categories', { method: 'POST', body: JSON.stringify(newSection) });
      toast.push('بخش اضافه شد', 'ok');
      setNewSection({ slug: '', name_fa: '', tagline_fa: '', consult_type: 'general' });
      setAddingSection(false);
      await refresh();
    } catch (err: any) { toast.push(String(err.message || err), 'danger'); }
  }

  async function addSub(e: React.FormEvent, catId: number) {
    e.preventDefault();
    try {
      await api(`/catalog/admin/sections/categories/${catId}/subcategories`, { method: 'POST', body: JSON.stringify(newSub) });
      toast.push('زیربخش اضافه شد', 'ok');
      setNewSub({ slug: '', name_fa: '', tagline_fa: '' });
      setAdding(null);
      await refresh();
    } catch (err: any) { toast.push(String(err.message || err), 'danger'); }
  }


  async function askDelete(kind: 'category' | 'subcategory', id: number, name: string, count: number) {
    setReassignTo('');
    setPendingDelete({ kind, id, name, count });
  }

  async function confirmDelete() {
    if (!pendingDelete) return;
    try {
      const path = pendingDelete.kind === 'category'
        ? `/catalog/admin/sections/categories/${pendingDelete.id}`
        : `/catalog/admin/sections/subcategories/${pendingDelete.id}`;
      const qs = reassignTo ? `?reassign_to=${reassignTo}` : '';
      await api(`${path}${qs}`, { method: 'DELETE' });
      toast.push('حذف شد', 'ok');
      setPendingDelete(null);
      await refresh();
    } catch (err: any) { toast.push(String(err.message || err), 'danger'); }
  }

  const sections = useMemo(() => tree?.sections || [], [tree]);
  if (!ready) return <p className="muted">…</p>;

  return (
    <div className="stack fade-up">
      <div className="row" style={{ justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: 8 }}>
        <div className="stack" style={{ gap: 4 }}>
          <h1 style={{ margin: 0 }}>بخش‌ها و زیربخش‌ها</h1>
          <p className="muted" style={{ margin: 0 }}>متن، تصویر، ترتیب و نمایش هر بخش را مدیریت کنید. محصولات از صفحهٔ ویرایش محصول و پروژه‌ها از صفحهٔ پروژه‌ها به بخش‌ها لینک می‌شوند.</p>
        </div>
        {!addingSection && (
          <button type="button" className="btn sm" onClick={() => setAddingSection(true)}>+ بخش جدید</button>
        )}
      </div>
      {addingSection && tree && (
        <form className="card stack" onSubmit={addSection} aria-label="بخش جدید">
          <h2 className="account-section-title" style={{ margin: 0, fontSize: '1.05rem' }}>افزودن بخش سطح‌اول</h2>
          <div className="cms-grid">
            <div><label className="label" htmlFor="ns-sec-name">نام *</label>
              <input id="ns-sec-name" className="input" required value={newSection.name_fa} onChange={(e) => setNewSection({ ...newSection, name_fa: e.target.value })} /></div>
            <div><label className="label" htmlFor="ns-sec-slug">اسلاگ *</label>
              <input id="ns-sec-slug" className="input" dir="ltr" required pattern="[a-z0-9][a-z0-9-]*" value={newSection.slug} onChange={(e) => setNewSection({ ...newSection, slug: e.target.value.toLowerCase() })} /></div>
            <div className="cms-wide"><label className="label" htmlFor="ns-sec-tag">شعار کوتاه</label>
              <input id="ns-sec-tag" className="input" value={newSection.tagline_fa} onChange={(e) => setNewSection({ ...newSection, tagline_fa: e.target.value })} /></div>
            <div><label className="label" htmlFor="ns-sec-ct">نوع فرم مشاوره</label>
              <select id="ns-sec-ct" className="input" value={newSection.consult_type} onChange={(e) => setNewSection({ ...newSection, consult_type: e.target.value })}>
                {(tree.consult_types || ['general']).map((ct) => <option key={ct} value={ct}>{CT_LABEL[ct] || ct}</option>)}
              </select></div>
          </div>
          <div className="row" style={{ justifyContent: 'flex-end', gap: 8 }}>
            <button type="button" className="btn sm secondary" onClick={() => setAddingSection(false)}>انصراف</button>
            <button type="submit" className="btn sm">افزودن بخش</button>
          </div>
        </form>
      )}
      {!tree && <div className="skeleton" style={{ height: 240 }} />}
      {sections.map((c, ci) => {
        const subs = c.subcategories;
        const visible = subs.filter((s) => !s.is_default);
        const isOpen = openCat === c.id;
        return (
          <section key={c.id} className={`card stack cms-section${c.is_active ? '' : ' is-hidden'}`} aria-labelledby={`cms-c-${c.id}`}>
            <div className="cms-row">
              <div className="cms-order" role="group" aria-label="ترتیب">
                <button type="button" className="btn sm secondary" aria-label={`انتقال ${c.name_fa} به بالا`} disabled={ci === 0} onClick={() => move('category', sections, ci, -1)}>▲</button>
                <button type="button" className="btn sm secondary" aria-label={`انتقال ${c.name_fa} به پایین`} disabled={ci === sections.length - 1} onClick={() => move('category', sections, ci, 1)}>▼</button>
              </div>
              <div className="cms-title">
                <h2 id={`cms-c-${c.id}`}>{c.name_fa}</h2>
                <span className="muted" dir="ltr">/category/{c.slug}</span>
                <span className="muted">{c.product_count ?? 0} محصول · {visible.length} زیربخش · {CT_LABEL[c.consult_type] || c.consult_type}</span>
              </div>
              <div className="cms-actions">
                {!c.is_active && <span className="badge danger">پنهان</span>}
                <button type="button" className="btn sm secondary" onClick={() => toggle('category', c)}>{c.is_active ? 'پنهان کردن' : 'نمایش'}</button>
                <button type="button" className="btn sm" onClick={() => setEditing(editing === `c${c.id}` ? '' : `c${c.id}`)} aria-expanded={editing === `c${c.id}`}>ویرایش</button>
                <button type="button" className="btn sm secondary" onClick={() => askDelete('category', c.id, c.name_fa, c.product_count || 0)}>حذف</button>
                <button type="button" className="btn sm secondary" onClick={() => setOpenCat(isOpen ? null : c.id)} aria-expanded={isOpen}>{isOpen ? 'بستن زیربخش‌ها' : 'زیربخش‌ها'}</button>
              </div>
            </div>
            {editing === `c${c.id}` && tree && (
              <Editor node={c} kind="category" consultTypes={tree.consult_types} pageKinds={tree.page_kinds}
                onSaved={async () => { setEditing(''); await refresh(); }} onCancel={() => setEditing('')} />
            )}
            {isOpen && (
              <div className="stack cms-subs">
                {!visible.length && <p className="muted" style={{ margin: 0 }}>این بخش زیربخش ندارد و مستقیم به صفحهٔ محصولات می‌رود.</p>}
                {visible.map((s) => {
                  const si = visible.indexOf(s);
                  return (
                    <div key={s.id} className={`cms-sub${s.is_active ? '' : ' is-hidden'}`}>
                      <div className="cms-row">
                        <div className="cms-order" role="group" aria-label="ترتیب">
                          <button type="button" className="btn sm secondary" aria-label={`انتقال ${s.name_fa} به بالا`} disabled={si === 0} onClick={() => move('subcategory', visible, si, -1)}>▲</button>
                          <button type="button" className="btn sm secondary" aria-label={`انتقال ${s.name_fa} به پایین`} disabled={si === visible.length - 1} onClick={() => move('subcategory', visible, si, 1)}>▼</button>
                        </div>
                        <div className="cms-title">
                          <strong>{s.name_fa}</strong>
                          <span className="muted" dir="ltr">/category/{c.slug}/{s.slug}</span>
                          <span className="muted">
                            {s.page_kind === 'projects' ? 'صفحهٔ پروژه‌ها' : `${s.product_count ?? 0} محصول`}
                            {s.show_builder ? ' · ابزار پکیج' : ''} · {CT_LABEL[s.consult_type] || s.consult_type}
                          </span>
                        </div>
                        <div className="cms-actions">
                          {!s.is_active && <span className="badge danger">پنهان</span>}
                          <button type="button" className="btn sm secondary" onClick={() => toggle('subcategory', s)}>{s.is_active ? 'پنهان کردن' : 'نمایش'}</button>
                          <button type="button" className="btn sm" onClick={() => setEditing(editing === `s${s.id}` ? '' : `s${s.id}`)} aria-expanded={editing === `s${s.id}`}>ویرایش</button>
                          <button type="button" className="btn sm secondary" onClick={() => askDelete('subcategory', s.id, s.name_fa, s.product_count || 0)}>حذف</button>
                        </div>
                      </div>
                      {editing === `s${s.id}` && tree && (
                        <Editor node={s} kind="subcategory" consultTypes={tree.consult_types} pageKinds={tree.page_kinds}
                          onSaved={async () => { setEditing(''); await refresh(); }} onCancel={() => setEditing('')} />
                      )}
                    </div>
                  );
                })}
                {adding === c.id ? (
                  <form className="cms-sub stack" onSubmit={(e) => addSub(e, c.id)} aria-label="زیربخش جدید">
                    <div className="cms-grid">
                      <div><label className="label" htmlFor={`ns-name-${c.id}`}>نام *</label>
                        <input id={`ns-name-${c.id}`} className="input" required value={newSub.name_fa} onChange={(e) => setNewSub({ ...newSub, name_fa: e.target.value })} /></div>
                      <div><label className="label" htmlFor={`ns-slug-${c.id}`}>اسلاگ *</label>
                        <input id={`ns-slug-${c.id}`} className="input" dir="ltr" required pattern="[a-z0-9][a-z0-9-]*" value={newSub.slug} onChange={(e) => setNewSub({ ...newSub, slug: e.target.value.toLowerCase() })} /></div>
                      <div className="cms-wide"><label className="label" htmlFor={`ns-tag-${c.id}`}>شعار کوتاه</label>
                        <input id={`ns-tag-${c.id}`} className="input" value={newSub.tagline_fa} onChange={(e) => setNewSub({ ...newSub, tagline_fa: e.target.value })} /></div>
                    </div>
                    <div className="row" style={{ justifyContent: 'flex-end', gap: 8 }}>
                      <button type="button" className="btn sm secondary" onClick={() => setAdding(null)}>انصراف</button>
                      <button type="submit" className="btn sm">افزودن</button>
                    </div>
                  </form>
                ) : (
                  <button type="button" className="btn sm secondary" style={{ alignSelf: 'flex-start' }} onClick={() => setAdding(c.id)}>+ زیربخش جدید</button>
                )}
              </div>
            )}
          </section>
        );
      })}

      {pendingDelete && tree && (
        <div className="card stack" role="dialog" aria-label="تأیید حذف">
          <strong>حذف «{pendingDelete.name}»</strong>
          {pendingDelete.count > 0 ? (
            <>
              <p style={{ margin: 0 }}>این مورد {pendingDelete.count} محصول دارد. ابتدا زیربخش مقصد را انتخاب کنید.</p>
              <label className="label" htmlFor="reassign">انتقال محصولات به</label>
              <select id="reassign" className="input" value={reassignTo} onChange={(e) => setReassignTo(e.target.value ? Number(e.target.value) : '')}>
                <option value="">انتخاب زیربخش…</option>
                {sections.flatMap((sec) => sec.subcategories.filter((s) => !(pendingDelete.kind === 'subcategory' && s.id === pendingDelete.id) && !(pendingDelete.kind === 'category' && sec.id === pendingDelete.id)).map((s) => (
                  <option key={s.id} value={s.id}>{sec.name_fa} / {s.name_fa}{s.is_default ? ' (پیش‌فرض)' : ''}</option>
                )))}
              </select>
            </>
          ) : <p style={{ margin: 0 }} className="muted">محصولی به این مورد وصل نیست.</p>}
          <div className="row" style={{ justifyContent: 'flex-end', gap: 8 }}>
            <button type="button" className="btn sm secondary" onClick={() => setPendingDelete(null)}>انصراف</button>
            <button type="button" className="btn sm" style={{ background: 'var(--color-danger, #b91c1c)', color: '#fff' }}
              disabled={pendingDelete.count > 0 && !reassignTo} onClick={confirmDelete}>تأیید حذف</button>
          </div>
        </div>
      )}
    </div>
  );
}
