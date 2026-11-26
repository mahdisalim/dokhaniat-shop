"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useToast } from "@/context/ToastContext";
import { useRequireAdmin } from "@/hooks/useRequireAdmin";
import ProjectForm from "@/components/admin/ProjectForm";

type Project = {
  id: number; slug: string; title_fa: string; summary_fa: string; body_fa?: string; city_fa: string;
  cover_path?: string | null; is_published?: boolean; sort_order?: number;
  category_ids?: number[]; subcategory_ids?: number[];
  sections?: { name_fa: string; href: string }[];
  images?: { id: number; before_path: string; after_path: string; caption_fa: string; sort_order: number }[];
};
type SecTree = { sections: { id: number; name_fa: string; subcategories: { id: number; name_fa: string; is_default: boolean }[] }[] };

export default function ProjectsAdminPage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const [items, setItems] = useState<Project[]>([]);
  const [tree, setTree] = useState<SecTree | null>(null);
  const [creating, setCreating] = useState(false);
  const [editId, setEditId] = useState<number | null>(null);

  async function refresh() {
    const [p, t] = await Promise.all([api<Project[]>("/catalog/admin/projects"), api<SecTree>("/catalog/admin/sections")]);
    setItems(p);
    setTree(t);
  }
  useEffect(() => { if (ready) refresh().catch((e) => toast.push(String(e.message || e), "danger")); }, [ready]); // eslint-disable-line

  if (!ready) return <p className="muted">…</p>;
  const editing = items.find((p) => p.id === editId) || null;

  return (
    <div className="stack fade-up">
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
        <h1 style={{ margin: 0 }}>پروژه‌ها (نمونه کار)</h1>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <button type="button" className="btn sm secondary" onClick={() => api("/catalog/admin/projects/seed-placeholders", { method: "POST" }).then(refresh).catch((e) => toast.push(String(e.message || e), "danger"))}>
            درج نمونهٔ قابل ویرایش
          </button>
          <button type="button" className="btn" onClick={() => { setCreating(true); setEditId(null); }}>افزودن پروژه</button>
        </div>
      </div>

      {creating && (
        <ProjectForm tree={tree} onCancel={() => setCreating(false)} onSaved={async () => { setCreating(false); await refresh(); }} />
      )}
      {editing && !creating && (
        <ProjectForm key={editing.id} tree={tree} initial={editing} onCancel={() => setEditId(null)} onSaved={async () => { setEditId(null); await refresh(); }} />
      )}

      {!items.length && !creating && <p className="muted">هنوز پروژه‌ای ثبت نشده است.</p>}
      {items.map((p) => (
        <div key={p.id} className="card stack">
          <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
            <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center" }}>
              {p.cover_path && <img src={p.cover_path} alt="" width={64} height={48} style={{ objectFit: "cover", borderRadius: 8 }} />}
              <div>
                <strong>{p.title_fa}</strong>
                <div className="muted" style={{ fontSize: 13 }}>{p.city_fa} · <span dir="ltr">{p.slug}</span></div>
              </div>
              {p.is_published ? <span className="badge">منتشر</span> : <span className="badge danger">پیش‌نویس</span>}
            </div>
            <button type="button" className="btn sm" onClick={() => { setCreating(false); setEditId(editId === p.id ? null : p.id); }}>
              {editId === p.id ? "بستن" : "ویرایش"}
            </button>
          </div>
          {!!p.sections?.length && (
            <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
              {p.sections.map((s) => <span key={s.href} className="badge">{s.name_fa}</span>)}
            </div>
          )}
          {p.summary_fa && <p style={{ margin: 0 }}>{p.summary_fa}</p>}
        </div>
      ))}
    </div>
  );
}
