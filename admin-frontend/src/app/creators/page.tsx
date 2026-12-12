'use client';
import { useEffect, useState } from 'react';
import CreatorVideoPreview from '@/components/admin/CreatorVideoPreview';
import { api, ensureAccessToken } from '@/lib/api';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import { formatJalali } from '@/lib/i18n';
import { NumberInput } from '@/components/ui/NumericInput';
type Item = {
  id: number;
  display_name?: string;
  submitter?: string;
  title?: string;
  excerpt?: string;
  summary?: string;
  primary_product_id?: number;
  tagged?: number[];
  bio?: string;
  background?: string;
  has_sample?: boolean;
  links?: string[];
  status: string;
  created_at: string;
  review_note: string;
  blocks_json?: {
    type: string;
    text?: string;
    html?: string;
    product_id?: number;
  }[];
};
const names: Record<string, string> = {
  approve: 'تأیید',
  reject: 'رد',
  'request-changes': 'درخواست اصلاح',
  suspend: 'تعلیق',
  reactivate: 'فعال‌سازی مجدد',
  unpublish: 'لغو انتشار',
};
export default function Creators() {
  const { ready } = useRequireAdmin();
  const [kind, setKind] = useState('creators'),
    [rows, setRows] = useState<Item[]>([]),
    [msg, setMsg] = useState(''),
    [note, setNote] = useState(''),
    [videoTitle, setVideoTitle] = useState(''),
    [videoSummary, setVideoSummary] = useState(''),
    [product, setProduct] = useState(''),
    [busy, setBusy] = useState(false),
    [selected, setSelected] = useState<number>();
  async function load() {
    setRows(await api<Item[]>('/creator/admin/' + kind));
  }
  useEffect(() => {
    if (ready) {
      setSelected(undefined);
      setNote('');
      setRows([]);
      load().catch((e) => setMsg(e.message));
    }
  }, [ready, kind]);
  async function decide(id: number, action: string) {
    setBusy(true);
    try {
      const path = kind === 'moderation' ? 'moderation/article' : kind;
      await api('/creator/admin/' + path + '/' + id + '/' + action, {
        method: 'POST',
        body: JSON.stringify({
          reason: note,
          ...(kind === 'videos' && action === 'approve'
            ? { title: videoTitle, summary: videoSummary }
            : {}),
          product_id: product ? Number(product) : undefined,
        }),
      });
      await load();
      setSelected(undefined);
      setNote('');
      setMsg('تصمیم ثبت شد');
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (!ready) return null;
  return (
    <section className="stack">
      <h1>بررسی محتوای تولیدکنندگان</h1>
      <nav aria-label="صف بررسی">
        {[
          ['creators', 'پروفایل‌ها'],
          ['moderation', 'مقاله‌ها'],
          ['product-requests', 'درخواست کالا'],
          ['videos', 'ویدیوها'],
        ].map(([k, l]) => (
          <button
            key={k}
            className="btn secondary"
            onClick={() => setKind(k)}
            aria-pressed={kind === k}
          >
            {l}
          </button>
        ))}
      </nav>
      <p role="status">{msg}</p>
      {rows.map((r) => (
        <article key={r.id} className="card stack">
          <h2>{r.title || r.display_name}</h2>
          <p>
            {kind === 'creators'
              ? 'پروفایل'
              : (kind === 'videos'
                  ? 'ویدیو'
                  : kind === 'product-requests'
                    ? 'درخواست کالا'
                    : 'مقاله') +
                ' · ' +
                r.submitter}{' '}
            · {formatJalali(r.created_at)} · {r.status}
          </p>
          <button
            className="btn secondary"
            onClick={() => {
              setSelected(r.id);
              setVideoTitle(r.title || '');
              setVideoSummary(r.summary || '');
              setNote('');
            }}
          >
            پیش‌نمایش و بررسی
          </button>
          {selected === r.id && (
            <>
              {kind === 'videos' && (
                <>
                  <CreatorVideoPreview id={r.id} />
                  <p>
                    کالای اصلی {r.primary_product_id} · کالاهای مرتبط{' '}
                    {r.tagged?.join('، ') || 'ندارد'}
                  </p>
                  {r.status === 'pending_review' && (
                    <>
                      <label>
                        عنوان انتشار
                        <input
                          className="input"
                          value={videoTitle}
                          maxLength={180}
                          onChange={(e) => setVideoTitle(e.target.value)}
                        />
                      </label>
                      <label>
                        توضیح انتشار
                        <textarea
                          className="input"
                          value={videoSummary}
                          maxLength={1800}
                          onChange={(e) => setVideoSummary(e.target.value)}
                        />
                      </label>
                    </>
                  )}
                </>
              )}
              <p>{r.bio || r.excerpt}</p>
              <p>{r.background}</p>
              {r.has_sample && (
                <button
                  className="btn secondary"
                  onClick={async () => {
                    try {
                      const token = await ensureAccessToken();
                      const res = await fetch(
                        '/api/creator/admin/creators/' + r.id + '/sample',
                        { headers: { Authorization: 'Bearer ' + token } },
                      );
                      if (!res.ok) throw Error('نمونه‌کار در دسترس نیست');
                      const url = URL.createObjectURL(await res.blob());
                      const a = document.createElement('a');
                      a.href = url;
                      a.download = 'portfolio.pdf';
                      a.click();
                      setTimeout(() => URL.revokeObjectURL(url), 2000);
                    } catch (e) {
                      setMsg((e as Error).message);
                    }
                  }}
                >
                  دریافت نمونه‌کار
                </button>
              )}
              {r.links?.map((l) => (
                <a key={l} href={l} rel="noreferrer" target="_blank">
                  {l}
                </a>
              ))}
              {r.blocks_json?.map((b, i) => (
                <p key={i}>
                  {b.product_id
                    ? 'کالا ' + b.product_id
                    : b.text || b.html?.replace(/<[^>]*>/g, ' ')}
                </p>
              ))}
              {kind === 'product-requests' && (
                <label>
                  شناسهٔ کالای مرجع
                  <NumberInput ariaLabel="شناسهٔ کالای مرجع درخواست تولیدکننده" min={1} value={product ? Number(product) : null}
                    onChange={(value) => setProduct(value === null ? '' : String(value))} />
                </label>
              )}
              <label>
                دلیل تصمیم
                <textarea
                  className="input"
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                />
              </label>
              {(r.status === 'pending_review'
                ? ['approve', 'reject']
                : kind === 'videos' && r.status === 'approved'
                  ? ['unpublish']
                  : kind === 'product-requests' && r.status === 'submitted'
                    ? ['approve', 'reject']
                    : r.status === 'submitted'
                      ? ['approve', 'request-changes', 'reject']
                      : r.status === 'approved'
                        ? ['suspend']
                        : r.status === 'suspended'
                          ? ['reactivate']
                          : r.status === 'published'
                            ? ['unpublish']
                            : []
              ).map((a) => (
                <button
                  key={a}
                  className="btn secondary"
                  disabled={
                    busy ||
                    (!['approve', 'reactivate'].includes(a) && !note.trim())
                  }
                  onClick={() => decide(r.id, a)}
                >
                  {names[a]}
                </button>
              ))}
            </>
          )}
        </article>
      ))}
    </section>
  );
}
