'use client';
import { useEffect, useState } from 'react';
import { ensureAccessToken } from '@/lib/api';
export default function CreatorVideoPreview({ id }: { id: number }) {
  const [src, setSrc] = useState(''),
    [msg, setMsg] = useState('');
  useEffect(() => {
    const abort = new AbortController();
    let objectUrl = '';
    (async () => {
      try {
        const token = await ensureAccessToken();
        const r = await fetch('/api/creator/admin/videos/' + id + '/preview', {
          headers: { Authorization: 'Bearer ' + token },
          signal: abort.signal,
          cache: 'no-store',
        });
        if (!r.ok) throw Error('پیش‌نمایش آماده نیست');
        const blob = await r.blob();
        if (!abort.signal.aborted) {
          objectUrl = URL.createObjectURL(blob);
          setSrc(objectUrl);
        }
      } catch (e) {
        if (!abort.signal.aborted) setMsg((e as Error).message);
      }
    })();
    return () => {
      abort.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [id]);
  return src ? (
    <video
      controls
      playsInline
      src={src}
      style={{ width: '100%' }}
      aria-label="پیش‌نمایش ویدیو"
    />
  ) : (
    <p role="status">{msg || 'دریافت پیش‌نمایش'}</p>
  );
}
