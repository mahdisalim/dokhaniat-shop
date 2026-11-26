"use client";
import { BRAND } from '@/lib/brand';
import { useConfirm } from '@/context/ConfirmContext';
import { useEffect, useRef, useState } from "react";
import { api, apiUpload, apiUploadForm } from "@/lib/api";
import { useToast } from "@/context/ToastContext";
import { slugify } from "@/lib/slug";
import { IMG_ACCEPT, validateImageFile, prepareImageFile } from "@/lib/images";

type Pair = { id: number; before_path: string; after_path: string; caption_fa: string; sort_order: number };
type Project = {
  id: number; slug: string; title_fa: string; summary_fa: string; body_fa?: string; city_fa: string;
  cover_path?: string | null; is_published?: boolean; sort_order?: number;
  category_ids?: number[]; subcategory_ids?: number[];
  sections?: { name_fa: string; href: string }[];
  images?: Pair[];
};
type SecTree = { sections: { id: number; name_fa: string; subcategories: { id: number; name_fa: string; is_default: boolean }[] }[] };
type Links = { category_ids: number[]; subcategory_ids: number[] };

const EMPTY = { slug: "", title_fa: "", summary_fa: "", city_fa: "", body_fa: "", is_published: false };

function LinkPicker({ tree, value, onChange, idp }: { tree: SecTree | null; value: Links; onChange: (v: Links) => void; idp: string }) {
  const toggle = (key: keyof Links, id: number, on: boolean) =>
    onChange({ ...value, [key]: on ? [...value[key], id] : value[key].filter((x) => x !== id) });
  return (
    <div className="link-tree" role="group" aria-label="بخش‌های مرتبط">
      {(tree?.sections || []).map((c) => (
        <fieldset key={c.id}>
          <legend>
            <label>
              <input type="checkbox" id={`${idp}-c${c.id}`} checked={value.category_ids.includes(c.id)} onChange={(e) => toggle("category_ids", c.id, e.target.checked)} />
              {c.name_fa} (کل بخش)
            </label>
          </legend>
          <div className="opts">
            {c.subcategories.filter((s) => !s.is_default).map((s) => (
              <label key={s.id}>
                <input type="checkbox" checked={value.subcategory_ids.includes(s.id)} onChange={(e) => toggle("subcategory_ids", s.id, e.target.checked)} />
                {s.name_fa}
              </label>
            ))}
          </div>
        </fieldset>
      ))}
    </div>
  );
}

export default function ProjectForm({
  tree, initial, onSaved, onCancel,
}: {
  tree: SecTree | null;
  initial?: Project | null;
  onSaved: () => Promise<void>;
  onCancel?: () => void;
}) {
  const toast = useToast();
  const editing = !!initial?.id;
  const [form, setForm] = useState({ ...EMPTY, ...(initial ? {
    slug: initial.slug, title_fa: initial.title_fa, summary_fa: initial.summary_fa || "",
    city_fa: initial.city_fa || "", body_fa: initial.body_fa || "", is_published: !!initial.is_published,
  } : {}) });
  const [links, setLinks] = useState<Links>({
    category_ids: initial?.category_ids || [],
    subcategory_ids: initial?.subcategory_ids || [],
  });
  const [slugLocked, setSlugLocked] = useState(editing);
  const [cover, setCover] = useState<string | null>(initial?.cover_path || null);
  const [pairs, setPairs] = useState<Pair[]>(initial?.images || []);
  const [pendingCover, setPendingCover] = useState<File | null>(null);
  const [pendingCoverUrl, setPendingCoverUrl] = useState<string | null>(null);
  const [pendingPairs, setPendingPairs] = useState<{ key: string; before: File; after: File; beforeUrl: string; afterUrl: string; caption: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [confirmDel, setConfirmDel] = useState(false);
  const confirmDlg = useConfirm();

  const pendingCoverUrlRef = useRef(pendingCoverUrl);
  const pendingPairsRef = useRef(pendingPairs);
  pendingCoverUrlRef.current = pendingCoverUrl;
  pendingPairsRef.current = pendingPairs;
  useEffect(() => () => {
    if (pendingCoverUrlRef.current) URL.revokeObjectURL(pendingCoverUrlRef.current);
    pendingPairsRef.current.forEach((x) => { URL.revokeObjectURL(x.beforeUrl); URL.revokeObjectURL(x.afterUrl); });
  }, []);

  function pickImage(file: File | undefined, onOk: (f: File) => void) {
    if (!file) return;
    const err = validateImageFile(file);
    if (err) { toast.push(err, "danger"); return; }
    void prepareImageFile(file).then(onOk).catch((e) => toast.push(String(e.message || e), "danger"));
  }


  async function uploadAssets(id: number) {
    if (pendingCover) await apiUpload(`/catalog/admin/projects/${id}/cover`, pendingCover);
    for (const pair of pendingPairs) {
      const fd = new FormData();
      fd.append("before", pair.before);
      fd.append("after", pair.after);
      fd.append("caption_fa", pair.caption);
      await apiUploadForm(`/catalog/admin/projects/${id}/images/upload`, fd);
    }
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!form.title_fa.trim()) { toast.push("عنوان الزامی است", "danger"); return; }
    const slug = (form.slug.trim() || slugify(form.title_fa));
    if (!slug) { toast.push("اسلاگ را وارد کنید", "danger"); return; }
    setBusy(true);
    try {
      const body = {
        slug, title_fa: form.title_fa.trim(), summary_fa: form.summary_fa, body_fa: form.body_fa,
        city_fa: form.city_fa, is_published: form.is_published, cover_path: cover,
        ...links,
      };
      if (editing) {
        await api(`/catalog/admin/projects/${initial!.id}`, { method: "PATCH", body: JSON.stringify(body) });
        await uploadAssets(initial!.id);
        toast.push("ذخیره شد", "ok");
      } else {
        const created = await api<Project>("/catalog/admin/projects", { method: "POST", body: JSON.stringify({ ...body, cover_path: cover || null }) });
        await uploadAssets(created.id);
        toast.push(form.is_published ? "پروژه منتشر شد" : "پیش‌نویس ذخیره شد", "ok");
      }
      if (pendingCoverUrl) URL.revokeObjectURL(pendingCoverUrl);
      pendingPairs.forEach((x) => { URL.revokeObjectURL(x.beforeUrl); URL.revokeObjectURL(x.afterUrl); });
      setPendingCover(null); setPendingCoverUrl(null); setPendingPairs([]);
      await onSaved();
    } catch (err: unknown) {
      toast.push(err instanceof Error ? err.message : String(err), "danger");
    } finally {
      setBusy(false);
    }
  }

  async function addPairNow(before: File, after: File, caption: string) {
    if (!editing) return;
    const fd = new FormData();
    fd.append("before", before);
    fd.append("after", after);
    fd.append("caption_fa", caption);
    await apiUploadForm(`/catalog/admin/projects/${initial!.id}/images/upload`, fd);
    const fresh = await api<Project[]>("/catalog/admin/projects");
    const mine = fresh.find((x) => x.id === initial!.id);
    if (mine?.images) setPairs(mine.images);
  }

  async function removePair(id: number) {
    if (!editing) return;
    if (!(await confirmDlg({ title: "حذف تصویر پروژه", message: "این جفت تصویر قبل/بعد حذف می‌شود.", danger: true, confirmLabel: "حذف" }))) return;
    await api(`/catalog/admin/projects/${initial!.id}/images/${id}`, { method: "DELETE" });
    setPairs((xs) => xs.filter((x) => x.id !== id));
  }

  async function remove() {
    if (!editing) return;
    setBusy(true);
    try {
      await api(`/catalog/admin/projects/${initial!.id}`, { method: "DELETE" });
      toast.push("پروژه حذف شد", "ok");
      await onSaved();
    } catch (err: unknown) {
      toast.push(err instanceof Error ? err.message : String(err), "danger");
    } finally {
      setBusy(false);
      setConfirmDel(false);
    }
  }

  const previewCover = pendingCoverUrl || cover || "/images/placeholders/cat-1.png?v=2";

  return (
    <form className="editor-layout" onSubmit={save}>
      <div className="stack" style={{ flex: "1 1 480px", minWidth: 0 }}>
        <div className="card stack">
          <h2 className="editor-h">{editing ? "ویرایش پروژه" : "پروژه جدید"}</h2>
          <label className="label" htmlFor={`t-${initial?.id || "new"}`}>عنوان *</label>
          <input id={`t-${initial?.id || "new"}`} className="input" required value={form.title_fa}
            onChange={(e) => {
              const title_fa = e.target.value;
              setForm((f) => ({ ...f, title_fa, slug: slugLocked ? f.slug : slugify(title_fa) }));
            }} />
          <label className="label" htmlFor={`s-${initial?.id || "new"}`}>اسلاگ *</label>
          <input id={`s-${initial?.id || "new"}`} className="input" dir="ltr" required value={form.slug}
            onChange={(e) => { setSlugLocked(true); setForm({ ...form, slug: e.target.value }); }} />
          <label className="label">شهر</label>
          <input className="input" value={form.city_fa} onChange={(e) => setForm({ ...form, city_fa: e.target.value })} />
          <label className="cms-check">
            <input type="checkbox" checked={form.is_published} onChange={(e) => setForm({ ...form, is_published: e.target.checked })} />
            انتشار در فروشگاه
          </label>
          <label className="label">خلاصه</label>
          <textarea className="input" rows={3} value={form.summary_fa} onChange={(e) => setForm({ ...form, summary_fa: e.target.value })} />
          <label className="label">شرح کامل</label>
          <textarea className="input" rows={5} value={form.body_fa} onChange={(e) => setForm({ ...form, body_fa: e.target.value })} />
          <label className="label">تصویر شاخص</label>
          <div className="row" style={{ gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <label className="btn sm secondary" style={{ cursor: "pointer" }}>
              آپلود تصویر شاخص
              <input type="file" accept={IMG_ACCEPT} className="sr-only" onChange={(e) => pickImage(e.target.files?.[0], (f) => {
                if (pendingCoverUrl) URL.revokeObjectURL(pendingCoverUrl);
                setPendingCover(f);
                setPendingCoverUrl(URL.createObjectURL(f));
                e.target.value = "";
              })} />
            </label>
          </div>
          <strong style={{ fontSize: 14 }}>زوج تصویر قبل / بعد</strong>
          <label className="btn sm secondary" style={{ cursor: "pointer", alignSelf: "flex-start" }}>
            افزودن زوج تصویر
            <input type="file" accept={IMG_ACCEPT} className="sr-only" multiple onChange={async (e) => {
              const files = Array.from(e.target.files || []);
              e.target.value = "";
              if (files.length < 2) { toast.push("دو فایل انتخاب کنید: اول قبل، دوم بعد", "danger"); return; }
              const before = files[0]; const after = files[1];
              const err = validateImageFile(before) || validateImageFile(after);
              if (err) { toast.push(err, "danger"); return; }
              if (editing) {
                try { await addPairNow(before, after, ""); toast.push("زوج تصویر اضافه شد", "ok"); }
                catch (err2: unknown) { toast.push(err2 instanceof Error ? err2.message : String(err2), "danger"); }
              } else {
                setPendingPairs((xs) => [...xs, {
                  key: `${before.name}-${after.name}-${Math.random()}`,
                  before, after,
                  beforeUrl: URL.createObjectURL(before),
                  afterUrl: URL.createObjectURL(after),
                  caption: "",
                }]);
              }
            }} />
          </label>
          <p className="muted" style={{ margin: 0, fontSize: 13 }}>دو فایل با هم انتخاب کنید (اول قبل، دوم بعد). PNG/JPG/WEBP/GIF/AVIF تا ۸ مگابایت.</p>
          <div className="stack">
            {pairs.map((im) => (
              <div key={im.id} className="row" style={{ gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                <img src={im.before_path} alt="قبل" width={96} height={72} style={{ objectFit: "cover", borderRadius: 8 }} />
                <span>←</span>
                <img src={im.after_path} alt="بعد" width={96} height={72} style={{ objectFit: "cover", borderRadius: 8 }} />
                {im.caption_fa && <span className="muted">{im.caption_fa}</span>}
                <button type="button" className="btn sm ghost" onClick={() => removePair(im.id).catch((e) => toast.push(String(e.message || e), "danger"))}>حذف</button>
              </div>
            ))}
            {pendingPairs.map((im) => (
              <div key={im.key} className="row" style={{ gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                <img src={im.beforeUrl} alt="قبل" width={96} height={72} style={{ objectFit: "cover", borderRadius: 8 }} />
                <span>←</span>
                <img src={im.afterUrl} alt="بعد" width={96} height={72} style={{ objectFit: "cover", borderRadius: 8 }} />
                <span className="badge">در انتظار ذخیره</span>
                <button type="button" className="btn sm ghost" onClick={() => {
                  URL.revokeObjectURL(im.beforeUrl); URL.revokeObjectURL(im.afterUrl);
                  setPendingPairs((xs) => xs.filter((x) => x.key !== im.key));
                }}>حذف</button>
              </div>
            ))}
          </div>
          <strong style={{ fontSize: 14 }}>بخش‌های مرتبط</strong>
          <LinkPicker tree={tree} value={links} onChange={setLinks} idp={editing ? `p${initial!.id}` : "new"} />
          <div className="row" style={{ justifyContent: "flex-end", gap: 8, flexWrap: "wrap" }}>
            {editing && <button type="button" className="btn sm danger" onClick={() => setConfirmDel(true)} disabled={busy}>حذف پروژه</button>}
            {onCancel && <button type="button" className="btn sm secondary" onClick={onCancel}>انصراف</button>}
            <button className="btn" type="submit" disabled={busy}>{busy ? "در حال ذخیره…" : (editing ? "ذخیره" : "ایجاد")}</button>
          </div>
        </div>
      </div>
      <aside className="card stack preview-card" aria-label="پیش‌نمایش پروژه">
        <strong>پیش‌نمایش</strong>
        <img src={previewCover} alt="" />
        <div className="row" style={{ gap: 6 }}>
          {form.is_published ? <span className="badge">منتشر</span> : <span className="badge danger">پیش‌نویس</span>}
          {form.city_fa && <span className="muted">{form.city_fa}</span>}
        </div>
        <div style={{ fontWeight: 700 }}>{form.title_fa || "عنوان پروژه"}</div>
        <div className="muted" style={{ fontSize: 13 }}>{form.summary_fa.slice(0, 160)}</div>
        {editing && form.is_published && (
          <a className="btn sm ghost" href={`${BRAND.shopUrl}/projects/${form.slug}`} target="_blank" rel="noreferrer">باز کردن در فروشگاه</a>
        )}
      </aside>
      {confirmDel && (
        <div className="confirm-dialog" role="dialog" aria-modal="true">
          <div className="card stack confirm-card">
            <h2 style={{ margin: 0, fontSize: 18 }}>حذف این پروژه؟</h2>
            <p className="muted" style={{ margin: 0 }}>این کار برگشت‌پذیر نیست.</p>
            <div className="row" style={{ justifyContent: "flex-end", gap: 8 }}>
              <button type="button" className="btn sm secondary" onClick={() => setConfirmDel(false)}>انصراف</button>
              <button type="button" className="btn sm danger" disabled={busy} onClick={remove}>حذف قطعی</button>
            </div>
          </div>
        </div>
      )}
    </form>
  );
}
