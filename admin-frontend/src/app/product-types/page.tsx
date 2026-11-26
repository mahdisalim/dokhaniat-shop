'use client';
import { useEffect, useMemo, useState } from 'react';
import { api } from '@/lib/api';
import { useToast } from '@/context/ToastContext';
import { useConfirm } from '@/context/ConfirmContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import { KIND_LABEL, type FieldKind, type ProductType, type Schema, type SchemaField } from '@/lib/schema';

type FieldDraft = {
  id?: number; key: string; label_fa: string; kind: FieldKind; unit: string; options: string; group_fa: string;
  help_fa: string; filterable: boolean; comparable: boolean; aliases: string;
};
const EMPTY_FIELD: FieldDraft = { key: '', label_fa: '', kind: 'text', unit: '', options: '', group_fa: '', help_fa: '', filterable: false, comparable: true, aliases: '' };
const EMPTY_TYPE = { key: '', label_fa: '', description_fa: '', is_key_family: false, is_active: true };

function toDraft(f: SchemaField): FieldDraft {
  return {
    id: f.id, key: f.key, label_fa: f.label_fa, kind: f.kind, unit: f.unit || '', group_fa: f.group_fa || '', help_fa: f.help_fa || '',
    options: f.options.map((o) => (o.label && o.label !== o.value ? `${o.value}|${o.label}` : o.value)).join('\n'),
    filterable: f.filterable, comparable: f.comparable, aliases: (f.aliases || []).join('، '),
  };
}
function fromDraft(d: FieldDraft) {
  return {
    key: d.key.trim(), label_fa: d.label_fa.trim(), kind: d.kind, unit: d.unit.trim(), group_fa: d.group_fa.trim(), help_fa: d.help_fa.trim(),
    options: d.options.split('\n').map((l) => l.trim()).filter(Boolean).map((l) => {
      const [value, label] = l.split('|');
      return { value: value.trim(), label: (label || value).trim() };
    }),
    filterable: d.filterable, comparable: d.comparable,
    aliases: d.aliases.split(/[،,]/).map((x) => x.trim()).filter(Boolean),
  };
}

export default function ProductTypesPage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const confirmDlg = useConfirm();
  const [schema, setSchema] = useState<Schema | null>(null);
  const [sel, setSel] = useState<string>('');
  const [typeDraft, setTypeDraft] = useState<typeof EMPTY_TYPE & { isNew?: boolean }>({ ...EMPTY_TYPE });
  const [editingType, setEditingType] = useState(false);
  const [field, setField] = useState<FieldDraft | null>(null);
  const [busy, setBusy] = useState(false);

  async function load(keep?: string) {
    try {
      const s = await api<Schema>('/catalog/admin/spec-schema');
      setSchema(s);
      const k = keep ?? sel;
      if (!k || !(s.types.some((t) => t.key === k) || k === s.common_key)) setSel(s.types[0]?.key || s.common_key);
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
  }
  useEffect(() => { if (ready) load(); }, [ready]); // eslint-disable-line

  const common = schema?.common_key || '_common';
  const groups = schema?.groups || [];
  const fields = useMemo(() => (schema?.fields || []).filter((f) => f.type_key === sel).sort((a, b) => a.sort_order - b.sort_order || a.id - b.id), [schema, sel]);
  const selType = schema?.types.find((t) => t.key === sel);

  async function run(fn: () => Promise<unknown>, ok: string, keep?: string) {
    setBusy(true);
    try { await fn(); toast.push(ok, 'ok'); await load(keep); } catch (e: any) { toast.push(String(e.message || e), 'danger'); } finally { setBusy(false); }
  }

  function saveType() {
    const body = { ...typeDraft, key: typeDraft.key.trim(), label_fa: typeDraft.label_fa.trim(), sort_order: selType?.sort_order ?? 0, category_id: selType?.category_id ?? null };
    if (!body.key || !body.label_fa) { toast.push('کلید و عنوان نوع الزامی است', 'danger'); return; }
    if (typeDraft.isNew) {
      run(() => api('/catalog/admin/product-types', { method: 'POST', body: JSON.stringify({ ...body, sort_order: (schema?.types.length || 0) * 10, category_id: null }) }), 'نوع محصول اضافه شد', body.key).then(() => setEditingType(false));
    } else {
      run(() => api(`/catalog/admin/product-types/${sel}`, { method: 'PATCH', body: JSON.stringify(body) }), 'ذخیره شد', body.key).then(() => setEditingType(false));
    }
  }

  async function deleteType(t: ProductType) {
    if (!(await confirmDlg({ title: `حذف «${t.label_fa}»؟`, message: 'فیلدهای این نوع هم حذف می‌شوند. محصولاتی که این نوع را دارند باید نوع دیگری بگیرند.', danger: true }))) return;
    run(() => api(`/catalog/admin/product-types/${t.key}`, { method: 'DELETE' }), 'حذف شد', '');
  }

  function moveType(i: number, d: number) {
    const keys = (schema?.types || []).map((t) => t.key);
    const j = i + d;
    if (j < 0 || j >= keys.length) return;
    [keys[i], keys[j]] = [keys[j], keys[i]];
    run(() => api('/catalog/admin/product-types-order', { method: 'PUT', body: JSON.stringify({ keys }) }), 'ترتیب ذخیره شد');
  }

  function saveField() {
    if (!field) return;
    const body = fromDraft(field);
    if (!body.key || !body.label_fa) { toast.push('کلید و عنوان فیلد الزامی است', 'danger'); return; }
    if ((body.kind === 'enum' || body.kind === 'multi') && !body.options.length) { toast.push('برای فیلد انتخابی حداقل یک گزینه وارد کنید', 'danger'); return; }
    const req = field.id
      ? api(`/catalog/admin/type-fields/${field.id}`, { method: 'PATCH', body: JSON.stringify(body) })
      : api(`/catalog/admin/product-types/${sel}/fields`, { method: 'POST', body: JSON.stringify(body) });
    run(() => req, 'فیلد ذخیره شد').then(() => setField(null));
  }

  async function deleteField(f: SchemaField) {
    if (!(await confirmDlg({ title: `حذف فیلد «${f.label_fa}»؟`, message: 'مقدارهای ذخیره‌شده در محصولات پاک نمی‌شوند ولی دیگر در فرم و فروشگاه نمایش داده نمی‌شوند.', danger: true }))) return;
    run(() => api(`/catalog/admin/type-fields/${f.id}`, { method: 'DELETE' }), 'فیلد حذف شد');
  }

  function moveField(i: number, d: number) {
    const ids = fields.map((f) => f.id);
    const j = i + d;
    if (j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    run(() => api(`/catalog/admin/product-types/${sel}/fields-order`, { method: 'PUT', body: JSON.stringify({ ids }) }), 'ترتیب ذخیره شد');
  }

  if (!ready) return null;
  return (
    <div className="stack editor-page">
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <div>
          <h1 style={{ margin: 0 }}>انواع محصول و مشخصات</h1>
          <p className="muted" style={{ margin: 0 }}>برای هر نوع محصول فیلدهای مشخصات را تعریف کنید؛ فرم محصول، فیلترهای فروشگاه، مقایسه و انتخاب خودکار «خانه من» از همین‌جا خوانده می‌شوند.</p>
        </div>
        <button type="button" className="btn" onClick={() => { setTypeDraft({ ...EMPTY_TYPE, isNew: true }); setEditingType(true); }}>+ نوع محصول</button>
      </div>

      <div className="editor-layout">
        <aside className="card stack" style={{ flex: '0 1 280px', gap: 4 }} aria-label="انواع محصول">
          <button type="button" className={`chip${sel === common ? ' active' : ''}`} onClick={() => { setSel(common); setEditingType(false); setField(null); }}>فیلدهای عمومی (همهٔ محصولات)</button>
          {(schema?.types || []).map((t, i) => (
            <div key={t.key} className="row" style={{ gap: 4 }}>
              <button type="button" className={`chip${sel === t.key ? ' active' : ''}`} style={{ flex: 1, justifyContent: 'space-between' }}
                onClick={() => { setSel(t.key); setEditingType(false); setField(null); }}>
                <span>{t.label_fa}{!t.is_active && <span className="muted"> (غیرفعال)</span>}</span>
                <span className="muted">{t.product_count ?? ''}</span>
              </button>
              <span className="cms-order">
                <button type="button" className="btn ghost" aria-label="بالا" disabled={busy || i === 0} onClick={() => moveType(i, -1)}>▲</button>
                <button type="button" className="btn ghost" aria-label="پایین" disabled={busy || i === (schema?.types.length || 0) - 1} onClick={() => moveType(i, 1)}>▼</button>
              </span>
            </div>
          ))}
        </aside>

        <div className="stack" style={{ flex: '1 1 480px', minWidth: 0 }}>
          {editingType && (
            <section className="card stack">
              <h2 className="editor-h">{typeDraft.isNew ? 'نوع محصول جدید' : `ویرایش «${selType?.label_fa}»`}</h2>
              <div className="cms-grid">
                <div className="stack" style={{ gap: 4 }}>
                  <label className="label" htmlFor="t-label">عنوان</label>
                  <input id="t-label" className="input" value={typeDraft.label_fa} onChange={(e) => setTypeDraft({ ...typeDraft, label_fa: e.target.value })} />
                </div>
                <div className="stack" style={{ gap: 4 }}>
                  <label className="label" htmlFor="t-key">کلید (انگلیسی، مثل smart-plug)</label>
                  <input id="t-key" className="input" dir="ltr" value={typeDraft.key} disabled={!typeDraft.isNew} onChange={(e) => setTypeDraft({ ...typeDraft, key: e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, '') })} />
                </div>
                <div className="stack cms-wide" style={{ gap: 4 }}>
                  <label className="label" htmlFor="t-desc">توضیح (اختیاری)</label>
                  <input id="t-desc" className="input" value={typeDraft.description_fa} onChange={(e) => setTypeDraft({ ...typeDraft, description_fa: e.target.value })} />
                </div>
              </div>
              <label className="cms-check"><input type="checkbox" checked={typeDraft.is_active} onChange={(e) => setTypeDraft({ ...typeDraft, is_active: e.target.checked })} /> فعال</label>
              <label className="cms-check"><input type="checkbox" checked={typeDraft.is_key_family} onChange={(e) => setTypeDraft({ ...typeDraft, is_key_family: e.target.checked })} /> از خانوادهٔ کلیدها (برای فیلتر تعداد پل)</label>
              <div className="row" style={{ gap: 8 }}>
                <button type="button" className="btn sm" disabled={busy} onClick={saveType}>ذخیره</button>
                <button type="button" className="btn sm secondary" onClick={() => setEditingType(false)}>انصراف</button>
              </div>
            </section>
          )}

          <section className="card stack">
            <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
              <div>
                <h2 className="editor-h">{sel === common ? 'فیلدهای عمومی' : selType?.label_fa || '—'}</h2>
                <p className="muted" style={{ margin: 0, fontSize: 13 }}>
                  {sel === common ? 'این فیلدها در فرم همهٔ محصولات نمایش داده می‌شوند.' : `${fields.length} فیلد اختصاصی + فیلدهای عمومی`}
                </p>
              </div>
              <div className="row" style={{ gap: 6 }}>
                {selType && <button type="button" className="btn sm secondary" onClick={() => { setTypeDraft({ key: selType.key, label_fa: selType.label_fa, description_fa: selType.description_fa || '', is_key_family: selType.is_key_family, is_active: selType.is_active }); setEditingType(true); }}>ویرایش نوع</button>}
                {selType && <button type="button" className="btn sm ghost" disabled={busy} onClick={() => deleteType(selType)}>حذف نوع</button>}
                <button type="button" className="btn sm" onClick={() => setField({ ...EMPTY_FIELD })}>+ فیلد</button>
              </div>
            </div>

            {field && (
              <div className="cms-sub">
                <strong>{field.id ? `ویرایش «${field.label_fa}»` : 'فیلد جدید'}</strong>
                <div className="cms-grid">
                  <div className="stack" style={{ gap: 4 }}>
                    <label className="label" htmlFor="f-label">عنوان</label>
                    <input id="f-label" className="input" value={field.label_fa} onChange={(e) => setField({ ...field, label_fa: e.target.value })} />
                  </div>
                  <div className="stack" style={{ gap: 4 }}>
                    <label className="label" htmlFor="f-key">کلید (انگلیسی)</label>
                    <input id="f-key" className="input" dir="ltr" value={field.key} onChange={(e) => setField({ ...field, key: e.target.value.toLowerCase().replace(/[^a-z0-9_]/g, '') })} />
                  </div>
                  <div className="stack" style={{ gap: 4 }}>
                    <label className="label" htmlFor="f-kind">نوع مقدار</label>
                    <select id="f-kind" className="input" value={field.kind} onChange={(e) => setField({ ...field, kind: e.target.value as FieldKind })}>
                      {(schema?.kinds || (Object.keys(KIND_LABEL) as FieldKind[])).map((k) => <option key={k} value={k}>{KIND_LABEL[k] || k}</option>)}
                    </select>
                  </div>
                  {field.kind === 'number' && (
                    <div className="stack" style={{ gap: 4 }}>
                      <label className="label" htmlFor="f-unit">واحد (مثل ولت، وات، میلی‌متر)</label>
                      <input id="f-unit" className="input" value={field.unit} onChange={(e) => setField({ ...field, unit: e.target.value })} />
                    </div>
                  )}
                  <div className="stack" style={{ gap: 4 }}>
                    <label className="label" htmlFor="f-group">گروه</label>
                    <input id="f-group" className="input" list="spec-groups" value={field.group_fa} onChange={(e) => setField({ ...field, group_fa: e.target.value })} />
                    <datalist id="spec-groups">{groups.map((g) => <option key={g} value={g} />)}</datalist>
                  </div>
                  <div className="stack" style={{ gap: 4 }}>
                    <label className="label" htmlFor="f-help">راهنما (اختیاری)</label>
                    <input id="f-help" className="input" value={field.help_fa} onChange={(e) => setField({ ...field, help_fa: e.target.value })} />
                  </div>
                  {(field.kind === 'enum' || field.kind === 'multi') && (
                    <div className="stack cms-wide" style={{ gap: 4 }}>
                      <label className="label" htmlFor="f-opts">گزینه‌ها (هر گزینه در یک خط؛ برای کلید جدا: <span dir="ltr">value|عنوان</span>)</label>
                      <textarea id="f-opts" className="input" rows={4} value={field.options} onChange={(e) => setField({ ...field, options: e.target.value })} />
                    </div>
                  )}
                  <div className="stack cms-wide" style={{ gap: 4 }}>
                    <label className="label" htmlFor="f-alias">نام‌های جایگزین (برای تبدیل مشخصات قدیمی؛ با ویرگول جدا کنید)</label>
                    <input id="f-alias" className="input" value={field.aliases} onChange={(e) => setField({ ...field, aliases: e.target.value })} />
                  </div>
                </div>
                <label className="cms-check"><input type="checkbox" checked={field.filterable} onChange={(e) => setField({ ...field, filterable: e.target.checked })} /> فیلتر در فروشگاه</label>
                <label className="cms-check"><input type="checkbox" checked={field.comparable} onChange={(e) => setField({ ...field, comparable: e.target.checked })} /> نمایش در مقایسه</label>
                <div className="row" style={{ gap: 8 }}>
                  <button type="button" className="btn sm" disabled={busy} onClick={saveField}>ذخیرهٔ فیلد</button>
                  <button type="button" className="btn sm secondary" onClick={() => setField(null)}>انصراف</button>
                </div>
              </div>
            )}

            {fields.length === 0 && <p className="muted" style={{ margin: 0 }}>هنوز فیلدی برای این بخش تعریف نشده است.</p>}
            {fields.map((f, i) => (
              <div key={f.id} className="cms-row cms-sub" style={{ flexDirection: 'row' }}>
                <span className="cms-order">
                  <button type="button" className="btn ghost" aria-label="بالا" disabled={busy || i === 0} onClick={() => moveField(i, -1)}>▲</button>
                  <button type="button" className="btn ghost" aria-label="پایین" disabled={busy || i === fields.length - 1} onClick={() => moveField(i, 1)}>▼</button>
                </span>
                <div className="cms-title">
                  <strong>{f.label_fa}{f.unit ? <span className="muted"> ({f.unit})</span> : null}</strong>
                  <span className="muted">
                    <span dir="ltr">{f.key}</span> · {KIND_LABEL[f.kind] || f.kind}{f.group_fa ? ` · ${f.group_fa}` : ''}
                    {f.options.length ? ` · ${f.options.length} گزینه` : ''}{f.filterable ? ' · فیلتر' : ''}{f.live_options ? ' · گزینه‌ها از داده‌های سایت' : ''}
                  </span>
                </div>
                <div className="cms-actions">
                  <button type="button" className="btn sm secondary" onClick={() => setField(toDraft(f))}>ویرایش</button>
                  <button type="button" className="btn sm ghost" disabled={busy} onClick={() => deleteField(f)}>حذف</button>
                </div>
              </div>
            ))}
          </section>
        </div>
      </div>
    </div>
  );
}
