import { BRAND } from '@/lib/brand';
import type { Metadata } from 'next';
import ProjectsClient, { type ProjectsInitial } from './ProjectsClient';
import { fetchProjects, fetchSections } from '@/lib/server-catalog';

export const dynamic = 'force-dynamic';

type SP = { [k: string]: string | string[] | undefined };

export const metadata: Metadata = {
  title: 'پروژه‌های اجراشده',
  description: `نمونه‌کارهای واقعی ${BRAND.name} در خانه، ساختمان و هتل هوشمند به تفکیک بخش.`,
  alternates: { canonical: '/projects' },
};

export default async function ProjectsPage(props: { searchParams: Promise<SP> }) {
  const searchParams = await props.searchParams;
  const raw = searchParams.section;
  const section = (Array.isArray(raw) ? raw[0] : raw) || '';
  const qs = section ? `?category_slug=${encodeURIComponent(section)}` : '';
  const [cats, items] = await Promise.all([
    fetchSections<ProjectsInitial['cats']>(),
    fetchProjects<NonNullable<ProjectsInitial['items']>>(qs),
  ]);
  return <ProjectsClient initial={{ cats: cats || [], items: items ?? null, section }} />;
}
