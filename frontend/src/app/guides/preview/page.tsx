import type { Metadata } from 'next';
import PreviewClient from './PreviewClient';
import '@/styles/sections.css';

export const metadata: Metadata = { title: 'پیش‌نمایش مقاله', robots: { index: false, follow: false } };

export default function ArticlePreviewPage() {
  return <PreviewClient />;
}
