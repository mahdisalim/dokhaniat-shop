'use client';
import { useConfirm } from '@/context/ConfirmContext';
import { NumberInput } from '@/components/ui/NumericInput';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';

type Rules = {
  title_fa?: string;
  intro_fa?: string;
  rooms: { key: string; label_fa: string; needs?: string[] }[];
  needs: { key: string; label_fa: string }[];
  budget_presets_toman?: { key: string; label_fa: string; min?: number; max?: number }[];
  budget_slider?: { min: number; max: number; step: number };
  home_types?: { key: string; label_fa: string }[];
  building_states?: { key: string; label_fa: string; preferred_link?: string }[];
  priorities?: { key: string; label_fa: string }[];
  package_tiers?: { key: string; label_fa: string }[];
  config?: Record<string, unknown>;
};

export default function BuilderRulesPage() {
  const confirmDlg = useConfirm();
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const [rules, setRules] = useState<Rules | null>(null);
  const [jsonMode, setJsonMode] = useState(false);
  const [raw, setRaw] = useState('');
  const [saving, setSaving] = useState(false);

  async function load() {
    try {
      const r = await api<Rules>('/catalog/admin/builder/rules');
      setRules(r);
      setRaw(JSON.stringify(r, null, 2));
    } catch (e: any) {
      toast.push(String(e.message || e), 'danger');
    }
  }

  useEffect(() => { if (ready) load(); }, [ready]); // eslint-disable-line

  async function save() {
    setSaving(true);
    try {
      const body = jsonMode ? JSON.parse(raw) : {
        title_fa: rules?.title_fa,
        intro_fa: rules?.intro_fa,
        rooms: rules?.rooms,
        needs: rules?.needs,
        budget_presets_toman: rules?.budget_presets_toman,
        budget_slider: rules?.budget_slider,
        home_types: rules?.home_types,
        building_states: rules?.building_states,
        priorities: rules?.priorities,
        package_tiers: rules?.package_tiers,
        config: rules?.config,
        low_stock_threshold: rules?.config?.low_stock_threshold ?? 5,
        ready_allow_wired: rules?.config?.ready_allow_wired ?? true,
      };
      const r = await api<Rules>('/catalog/admin/builder/rules', { method: 'PUT', body: JSON.stringify(body) });
      setRules(r);
      setRaw(JSON.stringify(r, null, 2));
      toast.push('قوانین ذخیره شد', 'ok');
    } catch (e: any) {
      toast.push(String(e.message || e), 'danger');
    } finally {
      setSaving(false);
    }
  }

  async function reseed() {
    if (!(await confirmDlg({ title: 'بازنشانی قوانین سازنده', message: 'قوانین از builder-rules.yaml بازنشانی می‌شوند و تغییرات دستی از بین می‌رود.', danger: true, confirmLabel: 'بازنشانی' }))) return;
    try {
      await api('/catalog/admin/builder/rules/reseed', { method: 'POST', body: JSON.stringify({ from_yaml: true }) });
      toast.push('بازنشانی شد', 'ok');
      await load();
    } catch (e: any) {
      toast.push(String(e.message || e), 'danger');
    }
  }

  if (!ready) return <p className="muted">…</p>;
  if (!rules) return <p className="muted">در حال بارگذاری…</p>;

  const cfg = rules.config || {};

  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>قوانین سازنده خانه هوشمند</h1>
      <p className="muted">اتاق‌ها، نیازها، بودجه، سطوح بسته و آستانه‌ها. همه از پنل قابل ویرایش‌اند.</p>
      <div className="row" style={{ flexWrap: 'wrap' }}>
        <button type="button" className={`chip ${!jsonMode ? 'active' : ''}`} onClick={() => setJsonMode(false)}>فرم</button>
        <button type="button" className={`chip ${jsonMode ? 'active' : ''}`} onClick={() => { setRaw(JSON.stringify(rules, null, 2)); setJsonMode(true); }}>JSON</button>
        <button type="button" className="btn sm" disabled={saving} onClick={save}>{saving ? '…' : 'ذخیره'}</button>
        <button type="button" className="btn secondary sm" onClick={reseed}>بازنشانی از YAML</button>
      </div>

      {jsonMode ? (
        <div className="card stack">
          <textarea className="input" aria-label="قوانین سازنده به صورت JSON" rows={28} dir="ltr" style={{ fontFamily: 'ui-monospace,monospace', fontSize: 12 }}
            value={raw} onChange={(e) => setRaw(e.target.value)} />
        </div>
      ) : (
        <div className="stack">
          <div className="card stack">
            <label className="stack" style={{ gap: 4 }}>
              <span className="muted">عنوان</span>
              <input className="input" value={rules.title_fa || ''} onChange={(e) => setRules({ ...rules, title_fa: e.target.value })} />
            </label>
            <label className="stack" style={{ gap: 4 }}>
              <span className="muted">مقدمه</span>
              <textarea className="input" rows={3} value={rules.intro_fa || ''} onChange={(e) => setRules({ ...rules, intro_fa: e.target.value })} />
            </label>
            <div className="row" style={{ flexWrap: 'wrap', gap: 16 }}>
              <label className="stack" style={{ gap: 4 }}>
                <span className="muted">آستانه کم‌موجودی</span>
                <NumberInput ariaLabel="آستانهٔ کم‌موجودی برای ست‌ساز" min={0} value={Number(cfg.low_stock_threshold ?? 5)}
                  onChange={(value) => setRules({ ...rules, config: { ...cfg, low_stock_threshold: value ?? 0 } })} />
              </label>
              <label className="row" style={{ gap: 8, alignItems: 'center' }}>
                <input type="checkbox" checked={!!(cfg.ready_allow_wired ?? true)}
                  onChange={(e) => setRules({ ...rules, config: { ...cfg, ready_allow_wired: e.target.checked } })} />
                <span>خانه آماده: اجازه محصول سیمی (ترجیح بی‌سیم)</span>
              </label>
            </div>
          </div>

          <div className="card stack">
            <strong>اتاق‌ها ({rules.rooms?.length || 0})</strong>
            {(rules.rooms || []).map((r, idx) => (
              <div key={r.key} className="row" style={{ flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
                <code dir="ltr">{r.key}</code>
                <input className="input" aria-label="نام اتاق در قوانین سازنده" style={{ flex: 1, minWidth: 140 }} value={r.label_fa}
                  onChange={(e) => {
                    const rooms = [...rules.rooms];
                    rooms[idx] = { ...r, label_fa: e.target.value };
                    setRules({ ...rules, rooms });
                  }} />
                <span className="muted" style={{ fontSize: 12 }}>{(r.needs || []).join('، ') || '—'}</span>
              </div>
            ))}
          </div>

          <div className="card stack">
            <strong>نیازها ({rules.needs?.length || 0})</strong>
            {(rules.needs || []).map((n, idx) => (
              <div key={n.key} className="row" style={{ gap: 8, alignItems: 'center' }}>
                <code dir="ltr">{n.key}</code>
                <input className="input" aria-label="نام نیاز در قوانین سازنده" style={{ flex: 1 }} value={n.label_fa}
                  onChange={(e) => {
                    const needs = [...rules.needs];
                    needs[idx] = { ...n, label_fa: e.target.value };
                    setRules({ ...rules, needs });
                  }} />
              </div>
            ))}
          </div>

          <div className="card stack">
            <strong>سطوح بسته</strong>
            <div className="row" style={{ flexWrap: 'wrap' }}>
              {(rules.package_tiers || []).map((t) => (
                <span key={t.key} className="chip">{t.label_fa} <code dir="ltr">{t.key}</code></span>
              ))}
            </div>
            <strong>پیش‌فرض بودجه</strong>
            <ul style={{ margin: 0 }}>
              {(rules.budget_presets_toman || []).map((p) => (
                <li key={p.key}>{p.label_fa} <code dir="ltr">{p.key}</code></li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </div>
  );
}
