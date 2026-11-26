'use client';
import { useParams } from 'next/navigation';
import BlogEditor from '@/components/admin/blog/BlogEditor';

export default function EditArticlePage() {
  const params = useParams();
  const id = Number(params.id);
  if (!id) return <p className="muted">مقاله نامعتبر است</p>;
  return <BlogEditor articleId={id} />;
}
