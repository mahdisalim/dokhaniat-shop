'use client';
import { useEffect, useMemo, useRef, useState } from 'react';
import { api } from '@/lib/api';

export type TagCount = { name_fa: string; slug: string; count: number; source?: string };

/** Light client mirror of the catalog's tag key (server normalizes for real on save). */
export function tagKey(t: string) {
  return t.normalize('NFC').replace(/ي|ى/g, 'ی').replace(/ك/g, 'ک').replace(/[\u200b\u200d\ufeff#_]/g, '')
    .replace(/[\s\u200c-]+/g, ' ').trim().toLowerCase();
}

/** Chips + autocomplete from existing tags (with counts) + one-click suggestions from the article text. */
export default function TagInput({ value, onChange, suggestFor }: {
  value: string[]; onChange: (v: string[]) => void;
  suggestFor: { title_fa: string; excerpt_fa: string; category_fa: string; blocks: unknown[] };
}) {
  const [all, setAll] = useState<TagCount[]>([]);
  const [sugg, setSugg] = useState<TagCount[]>([]);
  const [q, setQ] = useState('');
  const [open, setOpen] = useState(false);
  const [hi, setHi] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const have = useMemo(() => new Set(value.map(tagKey)), [value]);

  useEffect(() => { api<TagCount[]>('/catalog/admin/article-tags').then(setAll).catch(() => {}); }, []);

  // suggestions: debounced keyword match on the server (existing tags + category / product-type names)
  const sig = JSON.stringify([suggestFor, value]);
  useEffect(() => {
    if (!suggestFor.title_fa.trim()) { setSugg([]); return; }
    const h = setTimeout(() => {
      api<TagCount[]>('/catalog/admin/articles/suggest-tags', { method: 'POST', body: JSON.stringify({ ...suggestFor, tags: value }) })
        .then(setSugg).catch(() => setSugg([]));
    }, 900);
    return () => clearTimeout(h);
  }, [sig]); // eslint-disable-line

  useEffect(() => {
    const off = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('mousedown', off);
    return () => document.removeEventListener('mousedown', off);
  }, []);

  const matches = useMemo(() => {
    const k = tagKey(q);
    return all.filter((t) => !have.has(tagKey(t.name_fa)) && (!k || tagKey(t.name_fa).includes(k))).slice(0, 8);
  }, [all, q, have]);

  function add(raw: string) {
    const t = raw.replace(/\s+/g, ' ').trim().replace(/^#/, '');
    if (!t || have.has(tagKey(t)) || value.length >= 15) { setQ(''); return; }
    const existing = all.find((x) => tagKey(x.name_fa) === tagKey(t));
    onChange([...value, existing ? existing.name_fa : t.slice(0, 40)]);
    setQ(''); setHi(0);
  }

  function onKey(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'Enter' || e.key === ',' || e.key === '،') {
      e.preventDefault();
      if (open && matches[hi] && q.trim() && tagKey(matches[hi].name_fa).startsWith(tagKey(q))) add(matches[hi].name_fa);
      else add(q);
    } else if (e.key === 'ArrowDown') { e.preventDefault(); setOpen(true); setHi((h) => Math.min(h + 1, matches.length - 1)); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setHi((h) => Math.max(h - 1, 0)); }
    else if (e.key === 'Escape') setOpen(false);
    else if (e.key === 'Backspace' && !q && value.length) onChange(value.slice(0, -1));
  }

  const shownSugg = sugg.filter((s) => !have.has(tagKey(s.name_fa)));
  return (
    <div className="stack tag-input" style={{ gap: 6 }} ref={box}>
      <div className="tag-input-field input" onClick={() => box.current?.querySelector('input')?.focus()}>
        {value.map((t) => (
          <span key={t} className="tag-chip">#{t}
            <button type="button" aria-label={`حذف ${t}`} onClick={() => onChange(value.filter((x) => x !== t))}>×</button>
          </span>
        ))}
        <input id="a-tags" value={q} placeholder={value.length ? '' : 'برچسب را بنویسید و Enter بزنید'} autoComplete="off"
          role="combobox" aria-expanded={open && matches.length > 0} aria-controls="tag-input-list"
          onChange={(e) => { setQ(e.target.value); setOpen(true); setHi(0); }} onFocus={() => setOpen(true)} onKeyDown={onKey}
          onBlur={() => { if (q.trim()) add(q); }} />
      </div>
      {open && matches.length > 0 && (
        <ul id="tag-input-list" role="listbox" className="tag-input-list card">
          {matches.map((t, i) => (
            <li key={t.slug} role="option" aria-selected={i === hi} className={i === hi ? 'on' : ''}
              onMouseDown={(e) => { e.preventDefault(); add(t.name_fa); }}>
              <span>#{t.name_fa}</span><span className="muted">{t.count.toLocaleString('fa-IR')} مقاله</span>
            </li>
          ))}
        </ul>
      )}
      {shownSugg.length > 0 && (
        <div className="row tag-suggest" style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
          <span className="muted" style={{ fontSize: 12 }}>پیشنهاد:</span>
          {shownSugg.map((s) => (
            <button key={s.slug} type="button" className="tag-chip tag-chip--add" onClick={() => add(s.name_fa)}
              title={s.source === 'catalog' ? 'از نام دسته/نوع محصول' : `برچسب موجود (${s.count} مقاله)`}>+ {s.name_fa}</button>
          ))}
        </div>
      )}
    </div>
  );
}
