"use client";
import { BRAND, bev } from '@/lib/brand';
import { useConfirm } from '@/context/ConfirmContext';
import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, apiUpload } from "@/lib/api";
import { formatToman } from "@/lib/i18n";
import { useToast } from "@/context/ToastContext";
import { useRequireAdmin } from "@/hooks/useRequireAdmin";
import { slugify } from "@/lib/slug";
import { IMG_ACCEPT, validateImageFile, prepareImageFile } from "@/lib/images";
import { fieldsForType, isEmptyValue, type Schema } from "@/lib/schema";
import TypedSpecFields from "./TypedSpecFields";
import ProductContentEditor, { parseContent, type ProductContent } from "./ProductContentEditor";
import { MoneyInput, NumberInput } from "@/components/ui/NumericInput";
import RequiresEditor from "./RequiresEditor";

type Img = { id: number; path: string; sort_order: number; alt_fa: string };
type Sub = { id: number; name_fa: string; is_default: boolean; is_active: boolean };
type Sec = { id: number; name_fa: string; subcategories: Sub[] };
type Product = Record<string, unknown> & {
  id?: number;
  name_fa?: string;
  sku?: string;
  description_fa?: string;
  guide_fa?: string;
  specs_json?: string;
  price_toman?: number;
  price_on_request?: boolean;
  stock?: number;
  on_hand?: number;
  reserved?: number;
  is_active?: boolean;
  slug?: string | null;
  meta_title_fa?: string;
  meta_description_fa?: string;
  subcategory_id?: number | null;
  image_path?: string | null;
  low_stock_threshold?: number;
  weight_grams?: number | null;
  builder_enabled?: boolean;
  builder_needs_json?: string;
  builder_rooms_json?: string;
  builder_qty_rule?: string;
  builder_prereq_skus_json?: string;
  builder_supports_wired?: boolean;
  builder_supports_wireless?: boolean;
  builder_tier?: string;
  builder_why_template_fa?: string;
  builder_alt_skus_json?: string;
  builder_priority_tags_json?: string;
  product_type?: string;
  content_json?: string;
};

type Pending = { key: string; file: File; url: string };

const EMPTY: Product = {
  name_fa: "",
  sku: "",
  description_fa: "",
  guide_fa: "",
  specs_json: "{}",
  price_toman: 0,
  price_on_request: false,
  stock: 0,
  on_hand: 0,
  reserved: 0,
  is_active: true,
  slug: "",
  meta_title_fa: "",
  meta_description_fa: "",
  subcategory_id: null,
  low_stock_threshold: 5,
  builder_enabled: false,
  builder_needs_json: "[]",
  builder_rooms_json: "[]",
  builder_qty_rule: "per_room",
  builder_prereq_skus_json: "[]",
  builder_supports_wired: true,
  builder_supports_wireless: true,
  builder_tier: "standard",
  builder_why_template_fa: "",
  builder_alt_skus_json: "[]",
  builder_priority_tags_json: "[]",
  product_type: "",
  content_json: "{}",
};

function parseSpecs(raw: string | undefined): { key: string; value: string }[] {
  try {
    const o = JSON.parse(raw || "{}");
    if (o && typeof o === "object" && !Array.isArray(o)) {
      const rows = Object.entries(o).map(([k, v]) => ({ key: k, value: v == null ? "" : String(v) }));
      return rows.length ? rows : [{ key: "", value: "" }];
    }
  } catch { /* ignore */ }
  return [{ key: "", value: "" }];
}

function specsToJson(rows: { key: string; value: string }[], typed: Record<string, unknown> = {}, typedKeys: string[] = []): string {
  const o: Record<string, unknown> = {};
  for (const k of typedKeys) {
    if (!isEmptyValue(typed[k])) o[k] = typed[k];
  }
  for (const r of rows) {
    const k = r.key.trim();
    if (k && !(k in o)) o[k] = r.value;
  }
  return JSON.stringify(o, null, 2);
}

function cleanContent(c: ProductContent): string {
  const lines = (xs?: string[]) => (xs || []).map((x) => x.trim()).filter(Boolean);
  return JSON.stringify({
    ...c,
    features: lines(c.features), in_box: lines(c.in_box), use_cases: lines(c.use_cases),
    faq: (c.faq || []).filter((x) => x.q.trim() && x.a.trim()),
    downloads: (c.downloads || []).filter((x) => x.label.trim() && x.url.trim()),
  });
}

function FieldError({ msg }: { msg?: string }) {
  if (!msg) return null;
  return <p className="field-error" role="alert">{msg}</p>;
}

export default function ProductForm({ mode, productId }: { mode: "create" | "edit"; productId?: number }) {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const router = useRouter();
  const [p, setP] = useState<Product>(EMPTY);
  const [stockNote, setStockNote] = useState('');
  const [ledger, setLedger] = useState<{ reason: string; delta_on_hand: number; delta_reserved: number; order_id?: number | null; note?: string; created_at?: string | null }[]>([]);
  const initialOnHand = useRef<number | null>(null);
  const [images, setImages] = useState<Img[]>([]);
  const [pending, setPending] = useState<Pending[]>([]);
  const [tree, setTree] = useState<Sec[]>([]);
  const [extra, setExtra] = useState<number[]>([]);
  const [catId, setCatId] = useState<number | "">("");
  const [slugLocked, setSlugLocked] = useState(mode === "edit");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(mode === "create");
  const [confirmDel, setConfirmDel] = useState(false);
  const confirmDlg = useConfirm();
  const [squareCrop, setSquareCrop] = useState(false);
  const [autoNote, setAutoNote] = useState("");
  const skipAuto = useRef(true);
  const [specs, setSpecs] = useState<{ key: string; value: string }[]>([{ key: "", value: "" }]);
  const [schema, setSchema] = useState<Schema | null>(null);
  const [typed, setTyped] = useState<Record<string, unknown>>({});
  const [content, setContent] = useState<ProductContent>({});
  const typedKeys = useMemo(() => fieldsForType(schema, String(p.product_type || "")).map((f) => f.key), [schema, p.product_type]);

  function setField<K extends string>(k: K, v: unknown) {
    setP((prev) => ({ ...prev, [k]: v }));
    setErrors((e) => {
      if (!e[k]) return e;
      const n = { ...e };
      delete n[k];
      return n;
    });
  }

  function onName(v: string) {
    setField("name_fa", v);
    if (!slugLocked) setField("slug", slugify(v, String(p.sku || "")));
  }
  function onSku(v: string) {
    setField("sku", v);
    if (!slugLocked && !p.name_fa) setField("slug", slugify("", v));
    else if (!slugLocked && !(p.slug || "").trim()) setField("slug", slugify(String(p.name_fa || ""), v));
  }

  async function load() {
    skipAuto.current = true;
    const [t, sch] = await Promise.all([
      api<{ sections: Sec[] }>("/catalog/admin/sections"),
      api<Schema>("/catalog/admin/spec-schema").catch(() => null),
    ]);
    setTree(t.sections || []);
    setSchema(sch);
    if (mode !== "edit" || !productId) return;
    const prev = await api<{ product: Product; images: Img[]; subcategory_ids: number[] }>(`/catalog/admin/products/${productId}/preview`);
    const prod = prev.product || {};
    const loaded = { ...EMPTY, ...prod, slug: prod.slug || "", on_hand: prod.on_hand ?? prod.stock ?? 0, reserved: prod.reserved ?? 0 };
    setP(loaded);
    initialOnHand.current = Number(loaded.on_hand || 0);
    api<{ items: typeof ledger }>(`/catalog/admin/products/${productId}/inventory-ledger`).then((r) => setLedger(r.items || [])).catch(() => setLedger([]));

    setImages(prev.images || []);
    setExtra((prev.subcategory_ids || []).filter((id) => id !== prod.subcategory_id));
    {
      // typed fields of this product's type go to the dynamic form, anything else stays as free rows
      const keys = new Set(fieldsForType(sch, String(prod.product_type || "")).map((f) => f.key));
      let raw: Record<string, unknown> = {};
      try { raw = JSON.parse(String(prod.specs_json || "{}")) || {}; } catch { raw = {}; }
      const tv: Record<string, unknown> = {};
      const free: Record<string, unknown> = {};
      Object.entries(raw).forEach(([k, v]) => { if (keys.has(k)) tv[k] = v; else free[k] = v; });
      setTyped(tv);
      setSpecs(parseSpecs(JSON.stringify(free)));
      setContent(parseContent(prod.content_json));
    }
    setSlugLocked(!!prod.slug);
    const subId = prod.subcategory_id;
    const parent = (t.sections || []).find((s) => s.subcategories.some((sc) => sc.id === subId));
    if (parent) setCatId(parent.id);
  }

  const pendingRef = useRef(pending);
  pendingRef.current = pending;

  useEffect(() => {
    if (!ready) return;
    load().then(() => setLoaded(true)).catch((e) => toast.push(String(e.message || e), "danger"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, mode, productId]);

  useEffect(() => () => { pendingRef.current.forEach((x) => URL.revokeObjectURL(x.url)); }, []);

  // Restore a local draft for unsaved new products
  useEffect(() => {
    if (mode !== "create" || !ready) return;
    try {
      const raw = localStorage.getItem(bev('product-draft-v1'));
      if (!raw) return;
      const d = JSON.parse(raw);
      if (d?.p) setP((prev) => ({ ...prev, ...d.p }));
      if (Array.isArray(d?.specs)) setSpecs(d.specs);
      if (d?.typed && typeof d.typed === "object") setTyped(d.typed);
      if (d?.content && typeof d.content === "object") setContent(d.content);
    } catch { /* ignore */ }
  }, [mode, ready]);

  useEffect(() => {
    if (mode !== "create") return;
    const t = setTimeout(() => {
      try { localStorage.setItem(bev('product-draft-v1'), JSON.stringify({ p, specs, extra, typed, content })); } catch { /* ignore */ }
    }, 800);
    return () => clearTimeout(t);
  }, [mode, p, specs, extra, typed, content]);

  useEffect(() => {
    if (mode !== "edit" || !loaded) return;
    if (skipAuto.current) { skipAuto.current = false; return; }
    const handle = setTimeout(async () => {
      if (busy || !validate()) return;
      try {
        const id = productId as number;
        await api(`/catalog/admin/products/${id}/full`, { method: "PATCH", body: JSON.stringify(payload()) });
        setAutoNote("ذخیره خودکار انجام شد");
        setTimeout(() => setAutoNote(""), 2500);
      } catch { /* keep manual save for errors */ }
    }, 2000);
    return () => clearTimeout(handle);
  }, [p, extra, specs, typed, content, mode, loaded]); // eslint-disable-line

  const subsOfCat = useMemo(() => {
    const c = tree.find((s) => s.id === catId);
    return c?.subcategories || [];
  }, [tree, catId]);

  const visibleSubs = subsOfCat.filter((s) => !s.is_default);
  const defaultSub = subsOfCat.find((s) => s.is_default);

  function onCategory(id: number | "") {
    setCatId(id);
    if (id === "") { setField("subcategory_id", null); return; }
    const c = tree.find((s) => s.id === id);
    const vis = (c?.subcategories || []).filter((s) => !s.is_default);
    const def = (c?.subcategories || []).find((s) => s.is_default);
    if (vis.length === 0 && def) setField("subcategory_id", def.id);
    else setField("subcategory_id", null);
  }

  function validate(): boolean {
    const e: Record<string, string> = {};
    if (!String(p.name_fa || "").trim()) e.name_fa = "نام محصول الزامی است";
    if (!String(p.sku || "").trim()) e.sku = "کد کالا (SKU) الزامی است";
    if (p.price_toman != null && Number(p.price_toman) < 0) e.price_toman = "قیمت نمی‌تواند منفی باشد";
    if ((p.on_hand ?? p.stock) != null && Number(p.on_hand ?? p.stock) < 0) e.stock = "موجودی انبار نمی‌تواند منفی باشد";
    if (productId && initialOnHand.current != null && Number((p.on_hand ?? p.stock) || 0) !== initialOnHand.current && !stockNote.trim()) e.stock_note = "برای تغییر موجودی انبار، ثبت دلیل الزامی است";
    try { JSON.parse(specsToJson(specs, typed, typedKeys)); } catch { e.specs = "مشخصات نامعتبر است"; }
    setErrors(e);
    return Object.keys(e).length === 0;
  }

  function payload() {
    return {
      name_fa: String(p.name_fa || "").trim(),
      sku: String(p.sku || "").trim(),
      description_fa: p.description_fa || "",
      guide_fa: p.guide_fa || "",
      specs_json: specsToJson(specs, typed, typedKeys),
      product_type: String(p.product_type || ""),
      content_json: cleanContent(content),
      price_toman: Number(p.price_toman || 0),
      price_on_request: !!p.price_on_request,
      stock: Number((p.on_hand ?? p.stock) || 0),
      stock_note: stockNote.trim(),
      is_active: !!p.is_active,
      slug: (p.slug || "").trim() || null,
      meta_title_fa: p.meta_title_fa || "",
      meta_description_fa: p.meta_description_fa || "",
      subcategory_id: p.subcategory_id || null,
      low_stock_threshold: Number(p.low_stock_threshold ?? 5),
      weight_grams: p.weight_grams ? Math.max(1, Math.floor(Number(p.weight_grams))) : null,
      builder_enabled: !!p.builder_enabled,
      builder_needs_json: p.builder_needs_json || "[]",
      builder_rooms_json: p.builder_rooms_json || "[]",
      builder_qty_rule: p.builder_qty_rule || "per_room",
      builder_prereq_skus_json: p.builder_prereq_skus_json || "[]",
      builder_supports_wired: !!p.builder_supports_wired,
      builder_supports_wireless: !!p.builder_supports_wireless,
      builder_tier: p.builder_tier || "standard",
      builder_why_template_fa: p.builder_why_template_fa || "",
      builder_alt_skus_json: p.builder_alt_skus_json || "[]",
      builder_priority_tags_json: p.builder_priority_tags_json || "[]",
    };
  }

  async function uploadPending(id: number, files: Pending[]) {
    for (const item of files) {
      await apiUpload(`/catalog/admin/products/${id}/images`, item.file);
    }
  }

  async function save(opts?: { is_active?: boolean }) {
    if (!validate()) { toast.push("لطفاً فیلدهای الزامی را کامل کنید", "danger"); return; }
    setBusy(true);
    try {
      if (mode === "create") {
        const created = await api<Product>("/catalog/admin/products", { method: "POST", body: JSON.stringify({ ...payload(), ...(opts?.is_active !== undefined ? { is_active: opts.is_active } : {}) }) });
        const id = created.id as number;
        const extras = extra.filter((x) => x !== Number(created.subcategory_id));
        if (extras.length) {
          await api(`/catalog/admin/products/${id}/subcategories`, { method: "PUT", body: JSON.stringify({ subcategory_ids: extras }) });
        }
        if (pending.length) await uploadPending(id, pending);
        try { localStorage.removeItem(bev('product-draft-v1')); } catch { /* ignore */ }
        toast.push("محصول ایجاد شد", "ok");
        pending.forEach((x) => URL.revokeObjectURL(x.url));
        setPending([]);
        router.push(`/products/${id}`);
        return;
      }
      const id = productId as number;
      await api(`/catalog/admin/products/${id}/full`, { method: "PATCH", body: JSON.stringify({ ...payload(), ...(opts?.is_active !== undefined ? { is_active: opts.is_active } : {}) }) });
      await api(`/catalog/admin/products/${id}/subcategories`, {
        method: "PUT",
        body: JSON.stringify({ subcategory_ids: extra.filter((x) => x !== Number(p.subcategory_id)) }),
      });
      toast.push("ذخیره شد", "ok");
      await load();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      if (msg.includes("کد کالا") || msg.toLowerCase().includes("sku")) setErrors((e) => ({ ...e, sku: msg }));
      else if (msg.includes("اسلاگ") || msg.toLowerCase().includes("slug")) setErrors((e) => ({ ...e, slug: msg }));
      toast.push(msg, "danger");
    } finally {
      setBusy(false);
    }
  }

  async function stageFiles(list: FileList | null) {
    if (!list?.length) return;
    const next: Pending[] = [];
    for (const raw of Array.from(list)) {
      const err = validateImageFile(raw);
      if (err) { toast.push(err, "danger"); continue; }
      try {
        const file = await prepareImageFile(raw, { square: squareCrop });
        next.push({ key: `${file.name}-${file.size}-${Math.random()}`, file, url: URL.createObjectURL(file) });
      } catch (e: unknown) {
        toast.push(e instanceof Error ? e.message : String(e), "danger");
      }
    }
    if (!next.length) return;
    if (mode === "create") setPending((prev) => [...prev, ...next]);
    else {
      try {
        for (const item of next) {
          await apiUpload(`/catalog/admin/products/${productId}/images`, item.file);
          URL.revokeObjectURL(item.url);
        }
        toast.push("تصویر آپلود شد", "ok");
        await load();
      } catch (err: unknown) {
        toast.push(err instanceof Error ? err.message : String(err), "danger");
        next.forEach((x) => URL.revokeObjectURL(x.url));
      }
    }
  }

  async function reorder(ids: number[]) {
    if (mode !== "edit" || !productId) return;
    await api(`/catalog/admin/products/${productId}/images/reorder`, { method: "POST", body: JSON.stringify({ image_ids: ids }) });
    await load();
  }

  function move(id: number, dir: -1 | 1) {
    const ids = images.map((i) => i.id);
    const from = ids.indexOf(id);
    const to = from + dir;
    if (from < 0 || to < 0 || to >= ids.length) return;
    const copy = [...ids];
    const [x] = copy.splice(from, 1);
    copy.splice(to, 0, x);
    reorder(copy).catch((e) => toast.push(String(e.message || e), "danger"));
  }

  async function makePrimary(id: number) {
    if (mode !== "edit" || !productId) return;
    await api(`/catalog/admin/products/${productId}/images/${id}/primary`, { method: "POST" });
    toast.push("تصویر اصلی تنظیم شد", "ok");
    await load();
  }

  async function removeImage(id: number) {
    if (mode !== "edit" || !productId) return;
    if (!(await confirmDlg({ title: "حذف تصویر", message: "این تصویر از گالری محصول حذف می‌شود.", danger: true, confirmLabel: "حذف" }))) return;
    await api(`/catalog/admin/products/${productId}/images/${id}`, { method: "DELETE" });
    await load();
  }

  async function removeProduct() {
    if (!productId) return;
    setBusy(true);
    try {
      await api(`/catalog/admin/products/${productId}`, { method: "DELETE" });
      toast.push("محصول حذف شد", "ok");
      router.push("/products");
    } catch (err: unknown) {
      toast.push(err instanceof Error ? err.message : String(err), "danger");
    } finally {
      setBusy(false);
      setConfirmDel(false);
    }
  }

  const previewSrc = images[0]?.path || pending[0]?.url || (p.image_path as string) || "/images/placeholders/product-demo.png?v=2";
  const catName = tree.find((s) => s.id === catId)?.name_fa;
  const subName = subsOfCat.find((s) => s.id === p.subcategory_id)?.name_fa;

  if (!ready || !loaded) return <p className="muted">…</p>;

  return (
    <div className="stack fade-up editor-page">
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
        <div>
          <Link href="/products" className="muted">← محصولات</Link>
          <h1 style={{ margin: "0.25rem 0 0" }}>{mode === "create" ? "افزودن محصول" : (p.name_fa || "ویرایش محصول")}</h1>
        </div>
        <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center" }}>
          {autoNote ? <span className="muted" style={{ fontSize: 12 }}>{autoNote}</span> : null}
          {mode === "edit" && (
            <>
              <button type="button" className="btn sm secondary" disabled={busy} onClick={async () => {
                try {
                  const row = await api<{ id: number }>(`/catalog/admin/products/${productId}/duplicate`, { method: "POST" });
                  toast.push("کپی پیش‌نویس ساخته شد", "ok");
                  if (row?.id) router.push(`/products/${row.id}`);
                } catch (e: unknown) { toast.push(e instanceof Error ? e.message : String(e), "danger"); }
              }}>کپی محصول</button>
              <button type="button" className="btn sm danger" onClick={() => setConfirmDel(true)} disabled={busy}>حذف محصول</button>
            </>
          )}
          <button type="button" className="btn sm secondary" disabled={busy} onClick={() => { setField("is_active", false); void save({ is_active: false }); }}>ذخیره پیش‌نویس</button>
          <button type="button" className="btn" onClick={() => { if (mode === "edit") setField("is_active", true); void save(mode === "edit" ? { is_active: true } : undefined); }} disabled={busy}>
            {busy ? "در حال ذخیره…" : (mode === "create" ? "ایجاد محصول" : "انتشار")}
          </button>
        </div>
      </div>

      <div className="editor-layout">
        <div className="stack" style={{ flex: "1 1 480px", minWidth: 0 }}>
          <section className="card stack">
            <h2 className="editor-h">اطلاعات اصلی</h2>
            <label className="label" htmlFor="p-name">نام *</label>
            <input id="p-name" className="input" value={String(p.name_fa || "")} onChange={(e) => onName(e.target.value)} required maxLength={255} />
            <FieldError msg={errors.name_fa} />
            <label className="label" htmlFor="p-sku">کد کالا (SKU) *</label>
            <input id="p-sku" className="input" dir="ltr" value={String(p.sku || "")} onChange={(e) => onSku(e.target.value)} required maxLength={64} />
            <FieldError msg={errors.sku} />
            <label className="cms-check"><input type="checkbox" checked={!!p.is_active} onChange={(e) => setField("is_active", e.target.checked)} /> انتشار در فروشگاه</label>
            <label className="label" htmlFor="p-desc">توضیح</label>
            <textarea id="p-desc" className="input" rows={4} value={String(p.description_fa || "")} onChange={(e) => setField("description_fa", e.target.value)} />
            <label className="label" htmlFor="p-guide">راهنما</label>
            <textarea id="p-guide" className="input" rows={3} value={String(p.guide_fa || "")} onChange={(e) => setField("guide_fa", e.target.value)} />
          </section>

          <section className="card stack">
            <h2 className="editor-h">قیمت و موجودی</h2>
            <div className="cms-grid">
              <div>
                <label className="cms-check" style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 8 }}>
                  <input type="checkbox" checked={!!p.price_on_request} onChange={(e) => setField("price_on_request", e.target.checked)} />
                  تماس بگیرید (بدون قیمت و سفارش آنلاین)
                </label>
                <label className="label" htmlFor="p-price">قیمت (تومان)</label>
                <MoneyInput id="p-price" ariaLabel="قیمت کالا (تومان)" min={0} disabled={!!p.price_on_request} value={p.price_on_request ? null : Number(p.price_toman || 0)} onChange={(value) => setField("price_toman", value ?? 0)} />
                <FieldError msg={errors.price_toman} />
                {p.price_on_request ? <p className="muted" style={{ margin: 0, fontSize: 12 }}>با روشن بودن این گزینه، در فروشگاه «تماس بگیرید» نشان داده می‌شود و افزودن به سبد ممکن نیست.</p> : null}
              </div>
              <div>
                <label className="label" htmlFor="p-stock">موجودی انبار</label>
                <NumberInput id="p-stock" ariaLabel="موجودی انبار" min={0} value={Number((p.on_hand ?? p.stock) || 0)} onChange={(value) => setField("on_hand", value ?? 0)} />
                <FieldError msg={errors.stock} />
                <p className="muted" style={{ margin: 0, fontSize: 12 }}>رزروشده: {Number(p.reserved || 0)} — قابل فروش: {Math.max(0, Number((p.on_hand ?? p.stock) || 0) - Number(p.reserved || 0))}</p>
              </div>
              <div>
                <label className="label" htmlFor="p-stock-note">دلیل اصلاح موجودی</label>
                <input id="p-stock-note" className="input" value={stockNote} onChange={(e) => setStockNote(e.target.value)} placeholder="مثلاً شمارش انبار" />
                <FieldError msg={errors.stock_note} />
              </div>
              <div>
                <label className="label" htmlFor="p-low">آستانه کم‌موجودی</label>
                <NumberInput id="p-low" ariaLabel="آستانهٔ کم‌موجودی" min={0} value={Number(p.low_stock_threshold ?? 5)} onChange={(value) => setField("low_stock_threshold", value ?? 0)} />
              </div>
              <div>
                <label className="label" htmlFor="p-weight">وزن بسته‌بندی‌شده (گرم) <span className="muted">(اختیاری)</span></label>
                <NumberInput id="p-weight" ariaLabel="وزن بسته‌بندی‌شده به گرم" min={1} dir="ltr" value={p.weight_grams ?? null}
                  onChange={(value) => setField("weight_grams", value)} aria-describedby="p-weight-h" />
                <small id="p-weight-h" className="muted">برای روش‌های ارسال وزنی فروشنده‌ها؛ هر فروشنده می‌تواند وزن بستهٔ خودش را جداگانه بگذارد.</small>
              </div>
            </div>
          </section>

          {!!productId && (
            <section className="card stack">
              <h2 className="editor-h">تاریخچه موجودی</h2>
              {!ledger.length && <p className="muted" style={{ margin: 0 }}>هنوز حرکتی ثبت نشده است.</p>}
              {!!ledger.length && (
                <div className="table-wrap">
                  <table className="table">
                    <thead><tr><th>زمان</th><th>نوع</th><th>انبار</th><th>رزرو</th><th>سفارش</th><th>یادداشت</th></tr></thead>
                    <tbody>
                      {ledger.map((row, i) => (
                        <tr key={i}>
                          <td>{row.created_at ? new Date(row.created_at).toLocaleString("fa-IR") : "—"}</td>
                          <td>{row.reason}</td>
                          <td>{row.delta_on_hand}</td>
                          <td>{row.delta_reserved}</td>
                          <td>{row.order_id || "—"}</td>
                          <td>{row.note || "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          )}

          <section className="card stack">
            <h2 className="editor-h">دسته‌بندی</h2>
            <div className="cms-grid">
              <div>
                <label className="label" htmlFor="p-cat">بخش</label>
                <select id="p-cat" className="input" value={catId} onChange={(e) => onCategory(e.target.value ? Number(e.target.value) : "")}>
                  <option value="">— انتخاب بخش —</option>
                  {tree.map((c) => <option key={c.id} value={c.id}>{c.name_fa}</option>)}
                </select>
              </div>
              <div>
                <label className="label" htmlFor="p-sub">زیربخش</label>
                <select id="p-sub" className="input" value={p.subcategory_id ?? ""} onChange={(e) => setField("subcategory_id", e.target.value ? Number(e.target.value) : null)} disabled={catId === ""}>
                  <option value="">— انتخاب زیربخش —</option>
                  {visibleSubs.map((s) => <option key={s.id} value={s.id}>{s.name_fa}</option>)}
                  {defaultSub && visibleSubs.length === 0 && <option value={defaultSub.id}>بدون زیربخش (پیش‌فرض بخش)</option>}
                </select>
              </div>
            </div>
            {!!tree.length && (
              <div className="link-tree">
                <p className="muted" style={{ margin: 0, fontSize: 13 }}>نمایش همزمان در زیربخش‌های دیگر (اختیاری، حداکثر ۱۲):</p>
                {tree.map((c) => {
                  const subs = c.subcategories.filter((sc) => !sc.is_default);
                  if (!subs.length) return null;
                  return (
                    <fieldset key={c.id}>
                      <legend>{c.name_fa}</legend>
                      <div className="opts">
                        {subs.map((sc) => {
                          const isPrimary = Number(p.subcategory_id) === sc.id;
                          return (
                            <label key={sc.id}>
                              <input type="checkbox" disabled={isPrimary} checked={isPrimary || extra.includes(sc.id)}
                                onChange={(e) => setExtra((x) => e.target.checked ? [...x, sc.id] : x.filter((v) => v !== sc.id))} />
                              {sc.name_fa}{isPrimary ? " (اصلی)" : ""}
                            </label>
                          );
                        })}
                      </div>
                    </fieldset>
                  );
                })}
              </div>
            )}
          </section>

          <section className="card stack">
            <h2 className="editor-h">تصاویر</h2>
            <p className="muted" style={{ margin: 0, fontSize: 13 }}>PNG، JPG، WEBP، GIF یا AVIF — حداکثر ۸ مگابایت. تصویرها قبل از آپلود فشرده می‌شوند. تصویر اول، تصویر اصلی فروشگاه است مگر تصویر دیگری را اصلی کنید.</p>
            <label className="cms-check"><input type="checkbox" checked={squareCrop} onChange={(e) => setSquareCrop(e.target.checked)} /> برش مربعی هنگام افزودن</label>
            <label className="btn sm secondary" style={{ cursor: "pointer", alignSelf: "flex-start" }}>
              افزودن تصویر
              <input type="file" accept={IMG_ACCEPT} multiple className="sr-only" onChange={(e) => { stageFiles(e.target.files); e.target.value = ""; }} />
            </label>
            <div className="gallery-grid">
              {images.map((img, idx) => {
                const isPrimary = (p.image_path && img.path === p.image_path) || (!p.image_path && idx === 0);
                return (
                  <div key={img.id} className={`img-tile${isPrimary ? " is-primary" : ""}`} draggable
                    onDragStart={(e) => e.dataTransfer.setData("text/plain", String(img.id))}
                    onDragOver={(e) => e.preventDefault()}
                    onDrop={(e) => {
                      e.preventDefault();
                      const from = Number(e.dataTransfer.getData("text/plain"));
                      const ids = images.map((i) => i.id);
                      const a = ids.indexOf(from); const b = ids.indexOf(img.id);
                      if (a < 0 || b < 0 || a === b) return;
                      const copy = [...ids]; const [x] = copy.splice(a, 1); copy.splice(b, 0, x);
                      reorder(copy).catch((err) => toast.push(String(err.message || err), "danger"));
                    }}>
                    <img src={img.path} alt={img.alt_fa || ""} />
                    {isPrimary && <span className="badge">اصلی</span>}
                    <div className="img-actions">
                      <button type="button" className="btn sm secondary" aria-label="بالا" disabled={idx === 0} onClick={() => move(img.id, -1)}>▲</button>
                      <button type="button" className="btn sm secondary" aria-label="پایین" disabled={idx === images.length - 1} onClick={() => move(img.id, 1)}>▼</button>
                      {!isPrimary && <button type="button" className="btn sm" onClick={() => makePrimary(img.id).catch((e) => toast.push(String(e.message || e), "danger"))}>اصلی</button>}
                      <button type="button" className="btn sm ghost" onClick={() => removeImage(img.id).catch((e) => toast.push(String(e.message || e), "danger"))}>حذف</button>
                    </div>
                  </div>
                );
              })}
              {pending.map((item, idx) => (
                <div key={item.key} className={`img-tile${images.length === 0 && idx === 0 ? " is-primary" : ""}`}>
                  <img src={item.url} alt="" />
                  <span className="badge">در انتظار ذخیره</span>
                  <div className="img-actions">
                    <button type="button" className="btn sm ghost" onClick={() => {
                      URL.revokeObjectURL(item.url);
                      setPending((xs) => xs.filter((x) => x.key !== item.key));
                    }}>حذف</button>
                  </div>
                </div>
              ))}
            </div>
            {mode === "edit" && <p className="muted" style={{ fontSize: 13 }}>برای مرتب‌سازی بکشید یا از پیکان‌ها استفاده کنید.</p>}
          </section>

          <section className="card stack">
            <h2 className="editor-h">نوع محصول و مشخصات فنی</h2>
            <label className="label" htmlFor="p-type">نوع محصول</label>
            <select id="p-type" className="input" value={String(p.product_type || "")} onChange={(e) => setField("product_type", e.target.value)}>
              <option value="">— بدون نوع (فقط فیلدهای عمومی) —</option>
              {(schema?.types || []).filter((t) => t.is_active || t.key === p.product_type).map((t) => <option key={t.key} value={t.key}>{t.label_fa}</option>)}
            </select>
            <p className="muted" style={{ margin: 0, fontSize: 13 }}>نوع محصول فیلدهای مشخصات، فیلترهای فروشگاه و انتخاب خودکار در «خانه من» را تعیین می‌کند. فیلدها از صفحهٔ <Link href="/product-types">انواع محصول و مشخصات</Link> قابل ویرایش‌اند.</p>
            <TypedSpecFields schema={schema} typeKey={String(p.product_type || "")} values={typed} onChange={(k, v) => setTyped((x) => ({ ...x, [k]: v }))} />
            <FieldError msg={errors.specs} />
            <details>
              <summary className="label" style={{ cursor: "pointer" }}>مشخصات دیگر (آزاد)</summary>
              <div className="stack" style={{ marginTop: 8 }}>
            {specs.map((row, i) => (
              <div key={i} className="row" style={{ gap: 8, flexWrap: "wrap" }}>
                <input className="input" aria-label="عنوان مشخصهٔ محصول" placeholder="عنوان (مثلاً ولتاژ)" value={row.key} style={{ flex: "1 1 160px" }}
                  onChange={(e) => setSpecs((rs) => rs.map((r, j) => j === i ? { ...r, key: e.target.value } : r))} />
                <input className="input" aria-label="مقدار مشخصهٔ محصول" placeholder="مقدار" value={row.value} style={{ flex: "1 1 160px" }}
                  onChange={(e) => setSpecs((rs) => rs.map((r, j) => j === i ? { ...r, value: e.target.value } : r))} />
                <button type="button" className="btn sm ghost" onClick={() => setSpecs((rs) => rs.filter((_, j) => j !== i).length ? rs.filter((_, j) => j !== i) : [{ key: "", value: "" }])}>حذف</button>
              </div>
            ))}
            <button type="button" className="btn sm secondary" style={{ alignSelf: "flex-start" }} onClick={() => setSpecs((rs) => [...rs, { key: "", value: "" }])}>+ مشخصه</button>
              </div>
            </details>
          </section>

          <section className="card stack">
            <h2 className="editor-h">بخش‌های صفحهٔ محصول</h2>
            <ProductContentEditor value={content} onChange={setContent} />
          </section>

          <section className="card stack">
            <h2 className="editor-h">نیاز است</h2>
            {mode === "edit" && productId ? <RequiresEditor productId={productId} /> : <p className="muted" style={{ margin: 0, fontSize: 13 }}>پس از ذخیرهٔ محصول می‌توانید پیش‌نیازها را اضافه کنید.</p>}
          </section>

          <section className="card stack">
            <h2 className="editor-h">آدرس و SEO</h2>
            <label className="label" htmlFor="p-slug">اسلاگ (آدرس)</label>
            <input id="p-slug" className="input" dir="ltr" value={String(p.slug || "")} onChange={(e) => { setSlugLocked(true); setField("slug", e.target.value); }} />
            <FieldError msg={errors.slug} />
            <p className="muted" style={{ margin: 0, fontSize: 13 }}>اگر خالی بماند از نام یا SKU ساخته می‌شود. با تغییر دستی قفل می‌شود.</p>
            <label className="label" htmlFor="p-mt">عنوان متا</label>
            <input id="p-mt" className="input" value={String(p.meta_title_fa || "")} onChange={(e) => setField("meta_title_fa", e.target.value)} maxLength={255} />
            <label className="label" htmlFor="p-md">توضیح متا</label>
            <textarea id="p-md" className="input" rows={2} value={String(p.meta_description_fa || "")} onChange={(e) => setField("meta_description_fa", e.target.value)} maxLength={512} />
          </section>

          <details className="card">
            <summary className="editor-h" style={{ cursor: "pointer" }}>تگ‌های قدیمی سازنده (اختیاری؛ انتخاب خودکار بر اساس نوع و مشخصات است)</summary>
            <div className="stack" style={{ marginTop: 12 }}>
              <label className="cms-check"><input type="checkbox" checked={!!p.builder_enabled} onChange={(e) => setField("builder_enabled", e.target.checked)} /> شرکت در موتور سازنده</label>
              <label className="label">needs JSON</label>
              <input className="input" aria-label="نیازهای موتور سازنده به صورت JSON" dir="ltr" value={String(p.builder_needs_json || "[]")} onChange={(e) => setField("builder_needs_json", e.target.value)} />
              <label className="label">rooms JSON</label>
              <input className="input" aria-label="اتاق‌های پشتیبانی‌شده در JSON" dir="ltr" value={String(p.builder_rooms_json || "[]")} onChange={(e) => setField("builder_rooms_json", e.target.value)} />
              <label className="label">qty rule</label>
              <input className="input" aria-label="قاعدهٔ محاسبهٔ تعداد" dir="ltr" value={String(p.builder_qty_rule || "per_room")} onChange={(e) => setField("builder_qty_rule", e.target.value)} />
              <label className="label">prereq SKUs JSON</label>
              <input className="input" aria-label="شناسه‌های پیش‌نیاز کالا به صورت JSON" dir="ltr" value={String(p.builder_prereq_skus_json || "[]")} onChange={(e) => setField("builder_prereq_skus_json", e.target.value)} />
              <label className="label">tier</label>
              <select className="input" aria-label="سطح محصول در موتور سازنده" value={String(p.builder_tier || "standard")} onChange={(e) => setField("builder_tier", e.target.value)}>
                <option value="economy">اقتصادی</option>
                <option value="standard">استاندارد</option>
                <option value="pro">حرفه‌ای</option>
              </select>
              <label className="label">why template</label>
              <input className="input" aria-label="الگوی دلیل پیشنهاد" value={String(p.builder_why_template_fa || "")} onChange={(e) => setField("builder_why_template_fa", e.target.value)} />
              <label className="cms-check"><input type="checkbox" checked={!!p.builder_supports_wired} onChange={(e) => setField("builder_supports_wired", e.target.checked)} /> سیمی</label>
              <label className="cms-check"><input type="checkbox" checked={!!p.builder_supports_wireless} onChange={(e) => setField("builder_supports_wireless", e.target.checked)} /> بی‌سیم</label>
            </div>
          </details>
        </div>

        <aside className="card stack preview-card" aria-label="پیش‌نمایش فروشگاه">
          <strong>پیش‌نمایش فروشگاه</strong>
          <img src={previewSrc} alt="" />
          <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
            {p.is_active ? <span className="badge">منتشر</span> : <span className="badge danger">پیش‌نویس / پنهان</span>}
            {p.sku && <span className="muted" dir="ltr">{String(p.sku)}</span>}
          </div>
          <div style={{ fontWeight: 700 }}>{p.name_fa || "نام محصول"}</div>
          <div className="price">{p.price_on_request ? "تماس بگیرید" : formatToman(Number(p.price_toman || 0))}</div>
          {(catName || subName) && <div className="muted" style={{ fontSize: 13 }}>{[catName, subName && subName !== catName ? subName : null].filter(Boolean).join(" / ")}</div>}
          <div className="muted" style={{ fontSize: 13 }}>{String(p.description_fa || "").slice(0, 160)}</div>
          {mode === "edit" && productId && (
            <a className="btn sm ghost" href={`${BRAND.shopUrl}/product/${productId}`} target="_blank" rel="noreferrer">باز کردن در فروشگاه</a>
          )}
        </aside>
      </div>

      {confirmDel && (
        <div className="confirm-dialog" role="dialog" aria-modal="true" aria-labelledby="del-title">
          <div className="card stack confirm-card">
            <h2 id="del-title" style={{ margin: 0, fontSize: 18 }}>حذف این محصول؟</h2>
            <p className="muted" style={{ margin: 0 }}>این کار محصول را از فروشگاه حذف می‌کند و برگشت‌پذیر نیست.</p>
            <div className="row" style={{ justifyContent: "flex-end", gap: 8 }}>
              <button type="button" className="btn sm secondary" onClick={() => setConfirmDel(false)}>انصراف</button>
              <button type="button" className="btn sm danger" disabled={busy} onClick={removeProduct}>حذف قطعی</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
