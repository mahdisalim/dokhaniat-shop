'use client';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';

export type AdminUser = {
  id: number;
  full_name: string;
  email?: string | null;
  phone?: string | null;
  role: string;
  realm?: string;
  is_active: boolean;
};

export default function UserPicker({
  valueId,
  onChange,
  label = 'مشتری',
}: {
  valueId?: number | null;
  onChange: (user: AdminUser | null) => void;
  label?: string;
}) {
  const [q, setQ] = useState('');
  const [rows, setRows] = useState<AdminUser[]>([]);
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState<AdminUser | null>(null);

  useEffect(() => {
    if (!valueId) { setPicked(null); return; }
    if (picked?.id === valueId) return;
    api<AdminUser>(`/auth/users/${valueId}?realm=customer`).then(setPicked).catch(() => setPicked(null));
  }, [valueId]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const term = q.trim();
    if (term.length < 1) { setRows([]); return; }
    const t = setTimeout(() => {
      api<AdminUser[]>(`/auth/admin/users?q=${encodeURIComponent(term)}&realm=customer&limit=15`)
        .then((r) => setRows(Array.isArray(r) ? r : []))
        .catch(() => setRows([]));
    }, 250);
    return () => clearTimeout(t);
  }, [q]);

  function choose(u: AdminUser) {
    setPicked(u);
    setQ('');
    setRows([]);
    setOpen(false);
    onChange(u);
  }

  function clear() {
    setPicked(null);
    setQ('');
    onChange(null);
  }

  const labelOf = (u: AdminUser) =>
    [u.full_name, u.email || u.phone, `#${u.id}`].filter(Boolean).join(' — ');

  return (
    <div className="user-picker stack" style={{ gap: 4, minWidth: 220 }}>
      <span className="muted" style={{ fontSize: 12 }}>{label}</span>
      {picked ? (
        <div className="row" style={{ gap: 8 }}>
          <span>{labelOf(picked)}</span>
          <button type="button" className="btn sm secondary" onClick={clear}>تغییر</button>
        </div>
      ) : (
        <div style={{ position: 'relative' }}>
          <input
            className="input"
            placeholder="جستجو با نام، ایمیل، موبایل یا شناسه"
            value={q}
            onChange={(e) => { setQ(e.target.value); setOpen(true); }}
            onFocus={() => setOpen(true)}
          />
          {open && rows.length > 0 && (
            <ul className="card" style={{ position: 'absolute', zIndex: 5, insetInline: 0, top: '100%', margin: 0, padding: 4, listStyle: 'none', maxHeight: 220, overflow: 'auto' }}>
              {rows.map((u) => (
                <li key={u.id}>
                  <button type="button" className="btn ghost sm" style={{ width: '100%', justifyContent: 'flex-start' }} onClick={() => choose(u)}>
                    {labelOf(u)}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
