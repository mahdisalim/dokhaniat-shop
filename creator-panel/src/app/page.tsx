'use client';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { getAuth } from '@/lib/api';
import { creatorApi, Profile, stateName } from '@/lib/creator';
export default function Home() {
  const [p, setP] = useState<Profile | null>(null),
    [msg, setMsg] = useState('');
  useEffect(() => {
    if (!getAuth()) {
      location.replace('/login');
      return;
    }
    creatorApi<Profile | null>('/me/profile')
      .then(setP)
      .catch((e) => setMsg(e.message));
  }, []);
  return (
    <section className="card stack">
      <h1>پنل تولیدکننده</h1>
      <p role="status">
        {msg || (p ? stateName[p.status] : 'پروفایل خود را تکمیل کنید')}
      </p>
      {p?.review_note && <p>{p.review_note}</p>}
      <Link className="btn secondary" href="/profile">
        تکمیل حساب و پروفایل
      </Link>
      {p?.status === 'approved' ? (
        <div className="row">
          <Link className="btn" href="/articles">
            نوشتن مقاله
          </Link>
          <Link className="btn secondary" href="/videos">
            ویدیوی جدید
          </Link>
        </div>
      ) : (
        <p>امکان افزودن محتوا بعد از تأیید پروفایل فعال می‌شود.</p>
      )}
    </section>
  );
}
