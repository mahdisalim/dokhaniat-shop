'use client';
import { BRAND } from '@/lib/brand';
import { Suspense, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { api } from '@/lib/api';
import SectionIcon from '@/components/sections/SectionIcon';
import { storefrontName, storefrontText } from '@/lib/display';
import { consultHref } from '@/lib/sections';

type Project = {
  id: number; slug: string; title_fa: string; summary_fa: string; city_fa: string; cover_path?: string;
  images: { before_path: string; after_path: string; caption_fa: string }[];
  sections?: { name_fa: string; href: string }[];
};
type Cat = { id: number; slug: string; name_fa: string; icon?: string; consult_type?: string };
export type ProjectsInitial = { cats: Cat[]; items: Project[] | null; section: string };

function ProjectsInner({ initial }: { initial?: ProjectsInitial }) {
  const sp = useSearchParams();
  const router = useRouter();
  const section = sp.get('section') || '';
  const [cats, setCats] = useState<Cat[]>(initial?.cats || []);
  const [items, setItems] = useState<Project[] | null>(initial?.items ?? null);
  const [err, setErr] = useState('');
  // Server-rendered list (#20/#18): no skeleton swap on first paint.
  const skip = useRef<string | null>(initial?.items ? initial.section : null);

  useEffect(() => {
    if (initial?.cats?.length) return;
    api<Cat[]>('/catalog/sections', { auth: false }).then((r) => setCats(r || [])).catch(() => setCats([]));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (skip.current !== null && skip.current === section) { skip.current = null; return; }
    skip.current = null;
    setItems(null);
    const qs = section ? `?category_slug=${encodeURIComponent(section)}` : '';
    api<Project[]>(`/catalog/projects${qs}`, { auth: false })
      .then((r) => { setItems(r || []); setErr(''); })
      .catch((e) => { setErr(String(e.message || e)); setItems([]); });
  }, [section]);

  const current = cats.find((c) => c.slug === section);

  return (
    <div className="stack fade-up sec-page">
      <nav className="breadcrumb" aria-label="مسیر صفحه">
        <ol>
          <li><Link href="/">خانه</Link></li>
          <li>{current ? <Link href="/projects">پروژه‌ها</Link> : <span aria-current="page">پروژه‌های اجراشده</span>}</li>
          {current && <li><span aria-current="page">{storefrontName(current.name_fa)}</span></li>}
        </ol>
      </nav>
      <header className="stack" style={{ gap: '0.35rem' }}>
        <h1 style={{ margin: 0 }}>پروژه‌های اجراشده{current ? ` · ${storefrontName(current.name_fa)}` : ''}</h1>
        <p className="muted" style={{ margin: 0 }}>نمونه‌کارهای واقعی {BRAND.name} به تفکیک بخش.</p>
      </header>
      {cats.length > 0 && (
        <div className="filter-options" role="group" aria-label="فیلتر بخش">
          <button type="button" className={`chip ${!section ? 'active' : ''}`} aria-pressed={!section} onClick={() => router.replace('/projects', { scroll: false })}>همه</button>
          {cats.map((c) => (
            <button key={c.slug} type="button" className={`chip chip-icon ${section === c.slug ? 'active' : ''}`} aria-pressed={section === c.slug}
              onClick={() => router.replace(`/projects?section=${c.slug}`, { scroll: false })}>
              <SectionIcon name={c.icon} size={16} />{storefrontName(c.name_fa)}
            </button>
          ))}
        </div>
      )}
      {err && <div className="card form-alert" role="alert">{err}</div>}
      {items === null && <div className="proj-grid">{[0, 1, 2].map((i) => <div key={i} className="skeleton" style={{ height: 260, borderRadius: 16 }} />)}</div>}
      {items && !err && items.length === 0 && (
        <div className="sec-empty card">
          <div className="sec-empty-icon" aria-hidden="true"><SectionIcon name="folder" size={32} /></div>
          <div className="stack" style={{ gap: '0.35rem' }}>
            <strong>{current ? 'هنوز پروژه‌ای در این بخش منتشر نشده است' : 'هنوز پروژه‌ای منتشر نشده است'}</strong>
            <p className="muted" style={{ margin: 0 }}>پروژه‌های واقعی پس از انتشار در این صفحه نمایش داده می‌شوند. برای پروژهٔ خودتان می‌توانید درخواست مشاوره ثبت کنید.</p>
          </div>
          <Link className="btn" href={consultHref(current?.consult_type || 'general', current?.slug)}>درخواست مشاوره</Link>
        </div>
      )}
      {items && items.length > 0 && (
        <ul className="proj-grid">
          {items.map((p) => (
            <li key={p.id}>
              <Link href={`/projects/${p.slug}`} className="proj-card card card-hover">
                <img src={p.cover_path || p.images[0]?.after_path || '/images/sections/smart-building.svg'} alt={storefrontName(p.title_fa)} width={480} height={300} loading="lazy" />
                <div className="proj-body">
                  <strong>{storefrontName(p.title_fa)}</strong>
                  {p.city_fa && <span className="muted">{p.city_fa}</span>}
                  {p.summary_fa && <p className="muted ellipsis-2" style={{ margin: 0 }}>{storefrontText(p.summary_fa)}</p>}
                  {!!p.sections?.length && (
                    <span className="row" style={{ gap: '0.3rem' }}>
                      {p.sections.slice(0, 3).map((s) => <span key={s.href} className="badge">{storefrontName(s.name_fa)}</span>)}
                    </span>
                  )}
                </div>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function ProjectsClient({ initial }: { initial?: ProjectsInitial }) {
  return <Suspense fallback={<p className="muted">…</p>}><ProjectsInner initial={initial} /></Suspense>;
}
