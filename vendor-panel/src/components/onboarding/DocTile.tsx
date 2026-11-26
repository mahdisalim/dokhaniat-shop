'use client';
import { useEffect, useState } from 'react';
import { vblobUrl } from '@/lib/api';
import type { Doc } from './types';

const kb = (n: number) => (n >= 1048576 ? `${(n / 1048576).toLocaleString('fa-IR', { maximumFractionDigits: 1 })} مگابایت` : `${Math.max(1, Math.round(n / 1024)).toLocaleString('fa-IR')} کیلوبایت`);

/** A private document: thumbnail (images, fetched with the session), status, view / delete. */
export default function DocTile({ doc, onDelete, canDelete }: { doc: Doc; onDelete?: () => void; canDelete?: boolean }) {
  const [thumb, setThumb] = useState('');
  const img = doc.mime.startsWith('image/');
  useEffect(() => {
    let url = '';
    if (img && doc.file_url) vblobUrl(doc.file_url).then((u) => { url = u; setThumb(u); }).catch(() => undefined);
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [doc.file_url, img]);
  async function view() {
    if (!doc.file_url) return;
    const w = window.open('', '_blank');
    try {
      const u = await vblobUrl(doc.file_url);
      if (w) w.location.href = u; else window.location.href = u;
    } catch { w?.close(); }
  }
  return (
    <div className={`vp-doc ${doc.status}`}>
      <button type="button" className="vp-doc-thumb" onClick={view} aria-label={`مشاهدهٔ ${doc.original_name || doc.title}`}>
        {img && thumb ? <img src={thumb} alt="" /> : <span aria-hidden="true">{img ? '🖼' : 'PDF'}</span>}
      </button>
      <div className="vp-doc-meta">
        <b>{doc.original_name || doc.title || 'فایل'}</b>
        <small className="muted">{kb(doc.size_bytes)} · <span className={`vp-pill ${doc.status}`}>{doc.status_fa}</span></small>
        {doc.status === 'rejected' && doc.reject_reason && <small className="vp-reason">دلیل: {doc.reject_reason}</small>}
      </div>
      {canDelete && doc.status !== 'approved' && onDelete && (
        <button type="button" className="btn ghost sm" onClick={onDelete} aria-label={`حذف ${doc.original_name || doc.title}`}>حذف</button>
      )}
    </div>
  );
}
