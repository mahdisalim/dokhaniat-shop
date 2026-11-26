'use client';
import { useEffect, useState } from 'react';
import { privateFileUrl, VDoc } from '@/lib/vendors';

/** Document preview for reviewers: images inline (fetched with the admin token), PDF opens in a new tab. */
export default function PrivateThumb({ doc }: { doc: VDoc }) {
  const [url, setUrl] = useState('');
  const img = doc.mime.startsWith('image/');
  useEffect(() => {
    let u = '';
    if (img && doc.file_url) privateFileUrl(doc.file_url).then((x) => { u = x; setUrl(x); }).catch(() => undefined);
    return () => { if (u) URL.revokeObjectURL(u); };
  }, [doc.file_url, img]);
  async function open() {
    if (!doc.file_url) return;
    const w = window.open('', '_blank');
    try { const u = url || (await privateFileUrl(doc.file_url)); if (w) w.location.href = u; else window.location.href = u; } catch { w?.close(); }
  }
  return (
    <button type="button" className="rv-thumb" onClick={open} aria-label={`باز کردن ${doc.original_name || doc.title}`}>
      {img && url ? <img src={url} alt="" /> : <span aria-hidden="true">{img ? '…' : 'PDF'}</span>}
    </button>
  );
}
