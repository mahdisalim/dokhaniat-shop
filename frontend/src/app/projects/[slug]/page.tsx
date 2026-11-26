'use client';
import { useEffect, useState } from 'react';
import { useParams } from 'next/navigation';
import Link from 'next/link';
import { api } from '@/lib/api';
import BeforeAfterSlider from '@/components/shop/BeforeAfterSlider';
import { storefrontName, storefrontText } from '@/lib/display';

type Project = {
  id: number; slug: string; title_fa: string; summary_fa: string; body_fa: string; city_fa: string; cover_path?: string;
  images: { before_path: string; after_path: string; caption_fa: string }[];
  sections?: { name_fa: string; href: string }[];
};

export default function ProjectDetailPage() {
  const params = useParams();
  const slug = String(params.slug);
  const [p, setP] = useState<Project | null>(null);
  const [err, setErr] = useState('');
  useEffect(() => {
    api<Project>(`/catalog/projects/${slug}`, { auth: false }).then(setP).catch((e) => setErr(String(e.message || e)));
  }, [slug]);
  if (err) {
    return (
      <div className="sec-empty card">
        <strong>پروژه پیدا نشد</strong>
        <Link className="btn secondary" href="/projects">بازگشت به پروژه‌ها</Link>
      </div>
    );
  }
  if (!p) return <div className="skeleton" style={{ height: 320, borderRadius: 16 }} aria-busy="true" />;
  return (
    <article className="stack fade-up sec-page">
      <nav className="breadcrumb" aria-label="مسیر صفحه">
        <ol>
          <li><Link href="/">خانه</Link></li>
          <li><Link href="/projects">پروژه‌ها</Link></li>
          <li><span aria-current="page">{storefrontName(p.title_fa)}</span></li>
        </ol>
      </nav>
      <header className="stack" style={{ gap: '0.35rem' }}>
        <h1 style={{ margin: 0 }}>{storefrontName(p.title_fa)}</h1>
        {p.city_fa && <p className="muted" style={{ margin: 0 }}>{p.city_fa}</p>}
        {!!p.sections?.length && (
          <div className="row" style={{ gap: '0.4rem' }} aria-label="بخش‌های مرتبط">
            {p.sections.map((s) => <Link key={s.href} href={s.href} className="sibling-chip">{storefrontName(s.name_fa)}</Link>)}
          </div>
        )}
      </header>
      {p.cover_path && <img src={p.cover_path} alt={storefrontName(p.title_fa)} style={{ width: '100%', maxHeight: 460, objectFit: 'cover', borderRadius: 16 }} />}
      {(p.body_fa || p.summary_fa) && <p style={{ lineHeight: 1.9, whiteSpace: 'pre-line' }}>{storefrontText(p.body_fa || p.summary_fa)}</p>}
      {(p.images || []).map((im, i) => (
        <BeforeAfterSlider key={i} before={im.before_path} after={im.after_path} caption={im.caption_fa} />
      ))}
      <div className="row">
        <Link className="btn" href="/consult">درخواست مشاوره برای پروژهٔ مشابه</Link>
        <Link className="btn secondary" href="/projects">همهٔ پروژه‌ها</Link>
      </div>
    </article>
  );
}
