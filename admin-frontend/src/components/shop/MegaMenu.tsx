'use client';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { formatToman } from '@/lib/i18n';

type Sub = { id: number; slug: string; name_fa: string };
type Feat = { id: number; name_fa: string; price_toman: number; image_path?: string | null };
type Cat = { id: number; slug: string; name_fa: string; image_path?: string | null; subcategories: Sub[]; featured?: Feat | null };

export default function MegaMenu() {
  const [cats, setCats] = useState<Cat[]>([]);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    api<Cat[]>('/catalog/mega-menu', { auth: false }).then(setCats).catch(() => {});
  }, []);

  return (
    <div className="mega-wrap" onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
      <button type="button" className={`nav-link mega-btn ${open ? 'active' : ''}`} onClick={() => setOpen((v) => !v)} aria-expanded={open}>
        دسته‌بندی‌ها ▾
      </button>
      {open && (
        <div className="mega-panel card">
          <div className="mega-grid">
            {cats.map((c) => (
              <div key={c.id} className="mega-col stack">
                <Link href={`/shop?category=${c.slug}`} className="mega-cat" onClick={() => setOpen(false)}>
                  {c.image_path && <img src={c.image_path} alt="" width={40} height={40} />}
                  <strong>{c.name_fa}</strong>
                </Link>
                <ul className="mega-subs">
                  {c.subcategories.map((s) => (
                    <li key={s.id}><Link href={`/shop?sub=${s.slug}`} onClick={() => setOpen(false)}>{s.name_fa}</Link></li>
                  ))}
                </ul>
                {c.featured && (
                  <Link href={`/product/${c.featured.id}`} className="mega-feat" onClick={() => setOpen(false)}>
                    <img src={c.featured.image_path || '/images/logo.png?v=2'} alt="" width={64} height={64} />
                    <div>
                      <div style={{ fontSize: 13 }}>{c.featured.name_fa}</div>
                      <strong style={{ fontSize: 13 }}>{formatToman(c.featured.price_toman)}</strong>
                    </div>
                  </Link>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
