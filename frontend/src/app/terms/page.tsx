'use client';

import { useEffect, useState } from 'react';
import { api } from '@/lib/api';

type TermsDocument = { version: string; title: string; sections: { heading: string; content: string }[] };

export default function TermsPage() {
  const [document, setDocument] = useState<TermsDocument | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    api<TermsDocument>('/auth/terms?persona=customer', { auth: false })
      .then((value) => { if (active) setDocument(value); })
      .catch(() => { if (active) setError('متن قوانین بارگذاری نشد؛ کمی بعد دوباره تلاش کنید.'); });
    return () => { active = false; };
  }, []);

  return (
    <article className="card stack" style={{ maxWidth: 820, margin: '0 auto' }}>
      <h1>{document?.title || 'قوانین و مقررات'}</h1>
      {document ? <p className="muted">نسخهٔ {document.version}</p> : error ? <p role="alert">{error}</p> : <p role="status">در حال دریافت متن…</p>}
      {document?.sections.map((section) => (
        <section className="stack" key={section.heading}>
          <h2>{section.heading}</h2>
          <p style={{ whiteSpace: 'pre-wrap', lineHeight: 1.9, margin: 0 }}>{section.content}</p>
        </section>
      ))}
    </article>
  );
}
