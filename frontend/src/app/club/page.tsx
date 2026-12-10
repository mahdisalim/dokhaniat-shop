'use client';

import { useEffect } from 'react';

export default function ClubPaymentReturnPage() {
  useEffect(() => {
    const query = window.location.search;
    window.location.replace(`/account/club${query}`);
  }, []);
  return <main className="container" style={{ paddingBlock: 48 }}><div className="card" role="status">در حال بازگشت به باشگاه شما…</div></main>;
}
