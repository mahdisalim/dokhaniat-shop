'use client';
import { bev } from '@/lib/brand';
import { useEffect, useState } from 'react';
import type { Article } from '@/lib/plan';
import ArticleView from '@/components/blog/ArticleView';
import ArticleCard from '@/components/blog/ArticleCard';

/**
 * Admin live preview. Receives the sanitized preview payload (from the catalog's admin preview API) via
 * postMessage from the admin host only, and renders it with the storefront's own article components.
 */
function allowedOrigin(origin: string): boolean {
  if (typeof window === 'undefined') return false;
  const host = window.location.host;
  return origin === window.location.origin || origin === `http://admin.${host}` || origin === `https://admin.${host}`;
}

export default function PreviewClient() {
  const [a, setA] = useState<Article | null>(null);
  const [view, setView] = useState<'article' | 'card'>('article');
  useEffect(() => {
    function onMsg(e: MessageEvent) {
      if (!allowedOrigin(e.origin)) return;
      const d = e.data;
      if (!d || d.type !== bev('article-preview') || typeof d.article !== 'object') return;
      setA(d.article as Article);
      if (d.view === 'card' || d.view === 'article') setView(d.view);
    }
    window.addEventListener('message', onMsg);
    if (window.parent !== window) window.parent.postMessage({ type: bev('preview-ready') }, '*');
    return () => window.removeEventListener('message', onMsg);
  }, []);
  if (!a) return <p className="muted">در انتظار پیش‌نمایش…</p>;
  if (view === 'card') {
    return <div style={{ maxWidth: 360 }}><ArticleCard a={a} linked={false} /></div>;
  }
  return <ArticleView a={a} preview />;
}
