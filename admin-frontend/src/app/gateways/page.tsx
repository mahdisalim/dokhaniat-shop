'use client';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { t } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';

type Gateway = { code: string; name_fa: string; is_enabled: boolean };

export default function GatewaysPage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const [gateways, setGateways] = useState<Gateway[]>([]);

  async function refresh() {
    try { setGateways(await api<Gateway[]>('/payments/admin/gateways')); }
    catch (e: any) { toast.push(String(e.message || e), 'danger'); }
  }

  useEffect(() => { if (ready) refresh(); }, [ready]); // eslint-disable-line

  async function toggleGw(code: string, is_enabled: boolean) {
    await api(`/payments/admin/gateways/${code}`, { method: 'PATCH', body: JSON.stringify({ is_enabled }) });
    await refresh();
  }

  if (!ready) return <p className="muted">…</p>;

  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>{t.admin.gateways}</h1>
      <div className="stack">
        {gateways.map((g) => (
          <div key={g.code} className="card row" style={{ justifyContent: 'space-between' }}>
            <div className="row"><strong>{g.name_fa}</strong><span className="badge">{g.code}</span></div>
            <button className="btn secondary" onClick={() => toggleGw(g.code, !g.is_enabled)}>
              {g.is_enabled ? 'غیرفعال کردن' : 'فعال کردن'}
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
