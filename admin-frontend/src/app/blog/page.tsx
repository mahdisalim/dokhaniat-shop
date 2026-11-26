'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';

type Row = {
  id: number; slug: string; title_fa: string; excerpt_fa: string; status: 'draft' | 'scheduled' | 'published'; category_fa: string;
  cover_path?: string | null; reading_minutes: number; published_at?: string | null; publish_at?: string | null; updated_at?: string | null;
};
const STATUS: Record<Row['status'], { label: string; cls: string }> = {
  draft: { label: 'پیش‌نویس', cls: 'badge' }, scheduled: { label: 'زمان‌بندی‌شده', cls: 'badge trust' }, published: { label: 'منتشرشده', cls: 'badge ok' },
};
const faDate = (iso?: string | null) => { try { return iso ? new Date(iso).toLocaleDateString('fa-IR') : ''; } catch { return ''; } };

export default function BlogListPage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const [rows, setRows] = useState<Row[] | null>(null);
  const [status, setStatus] = useState('');

  useEffect(() => {
    if (!ready) return;
    api<Row[]>(`/catalog/admin/articles${status ? `?status=${status}` : ''}`).then(setRows).catch((e) => { setRows([]); toast.push(String(e.message || e), 'danger'); });
  }, [ready, status]); // eslint-disable-line

  if (!ready) return null;
  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <div>
          <h1 style={{ margin: 0 }}>بلاگ و راهنماها</h1>
          <p className="muted" style={{ margin: 0 }}>مقاله‌های منتشرشده در بخش «راهنماها»ی سایت (/guides) نمایش داده می‌شوند.</p>
        </div>
        <div className="row" style={{ gap: 8 }}><Link className="btn secondary" href="/blog/authors">نویسندگان</Link><Link className="btn" href="/blog/new">+ مقالهٔ جدید</Link></div>
      </div>
      <div className="row admin-tabs" style={{ gap: 6 }}>
        {[['', 'همه'], ['draft', 'پیش‌نویس'], ['scheduled', 'زمان‌بندی‌شده'], ['published', 'منتشرشده']].map(([k, l]) => (
          <button key={k} type="button" className={`chip${status === k ? ' active' : ''}`} onClick={() => setStatus(k)}>{l}</button>
        ))}
      </div>
      {rows === null && <p className="muted">در حال بارگذاری…</p>}
      {rows?.length === 0 && <div className="card"><p className="muted" style={{ margin: 0 }}>مقاله‌ای وجود ندارد.</p></div>}
      {rows?.map((a) => (
        <Link key={a.id} href={`/blog/${a.id}`} className="card cms-row" style={{ textDecoration: 'none', color: 'inherit' }}>
          {a.cover_path ? <img src={a.cover_path} alt="" width={96} height={54} style={{ borderRadius: 8, objectFit: 'cover' }} /> : null}
          <div className="cms-title">
            <h2>{a.title_fa}</h2>
            <span className="muted">
              {[a.category_fa, a.reading_minutes ? `${a.reading_minutes} دقیقه مطالعه` : '', a.status === 'scheduled' ? `انتشار: ${faDate(a.publish_at)}` : faDate(a.published_at || a.updated_at)].filter(Boolean).join(' · ')}
            </span>
          </div>
          <span className={STATUS[a.status]?.cls || 'badge'}>{STATUS[a.status]?.label || a.status}</span>
        </Link>
      ))}
    </div>
  );
}
