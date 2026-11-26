'use client';
import { useState } from 'react';
import { apiUpload } from '@/lib/api';
import { IMG_ACCEPT } from '@/lib/images';
import { PRESET_FA, presetUrl } from '@/lib/authors';

/** Choose a preset theme avatar or upload a photo (upload wins; remove it to fall back to the preset). */
export default function AvatarPicker({
  presets, preset, path, onChange,
}: {
  presets: string[]; preset: string; path: string | null;
  onChange: (v: { avatar_preset: string; avatar_path: string | null }) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const current = path || presetUrl(preset);

  async function upload(file?: File | null) {
    if (!file) return;
    setBusy(true); setErr('');
    try {
      const r = await apiUpload<{ src: string; srcset: string }>('/catalog/admin/blog/images', file);
      // smallest variant from the srcset is plenty for an avatar
      const small = (r.srcset || '').split(',').map((x) => x.trim().split(' ')[0]).filter(Boolean)[0];
      onChange({ avatar_preset: preset, avatar_path: small || r.src });
    } catch (e: any) { setErr(String(e?.message || e)); } finally { setBusy(false); }
  }

  return (
    <div className="avatar-picker stack" style={{ gap: 10 }}>
      <div className="row" style={{ gap: 12, alignItems: 'center' }}>
        <img src={current} alt="آواتار فعلی" width={72} height={72} className="avatar-lg" />
        <div className="stack" style={{ gap: 6 }}>
          <label className="btn sm secondary" style={{ cursor: busy ? 'progress' : 'pointer' }}>
            {busy ? 'در حال بارگذاری…' : 'بارگذاری تصویر'}
            <input type="file" accept={IMG_ACCEPT} hidden disabled={busy} onChange={(e) => upload(e.target.files?.[0])} />
          </label>
          {path && <button type="button" className="btn sm ghost" onClick={() => onChange({ avatar_preset: preset, avatar_path: null })}>حذف تصویر و استفاده از آواتار آماده</button>}
          <span className="muted" style={{ fontSize: 12 }}>تصویر مربعی، حداقل ۲۰۰×۲۰۰ پیکسل.</span>
        </div>
      </div>
      {err && <div role="alert" style={{ color: 'var(--color-danger)', background: 'var(--color-danger-soft)', padding: '8px 12px', borderRadius: 8 }}>{err}</div>}
      <div role="radiogroup" aria-label="آواتارهای آماده" className="avatar-presets">
        {presets.map((k) => {
          const on = !path && preset === k;
          return (
            <button key={k} type="button" role="radio" aria-checked={on} className={`avatar-preset${on ? ' on' : ''}`}
              onClick={() => onChange({ avatar_preset: k, avatar_path: null })} title={PRESET_FA[k] || k}>
              <img src={presetUrl(k)} alt="" width={48} height={48} />
              <span>{PRESET_FA[k] || k}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
