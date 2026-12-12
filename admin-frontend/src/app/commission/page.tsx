'use client';
/**
 * Phase 3a: commission % on the category tree (item price only, never shipping) + restricted-sale caps.
 * Subcategory rate → category rate → global default. Empty = inherited (shown as such).
 */
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import { NumberInput } from '@/components/ui/NumericInput';
import { normalizeDigits } from '@/lib/digits';

type Sub = { id: number; name_fa: string; rate_bp: number | null; effective_bp: number; source: string; is_active?: boolean };
type Cat = Sub & { subcategories: Sub[]; restricted?: boolean; max_qty_per_order?: number | null; max_qty_per_order_wholesale?: number | null };
type Tree = { channel: string; wholesale_enabled: boolean; default_bp: number; has_default: boolean; categories: Cat[]; note_fa: string; max_rate_bp: number };

const fa = (n: number) => n.toLocaleString('fa-IR', { maximumFractionDigits: 2 });
const pct = (bp: number) => `${fa(bp / 100)}٪`;
const normNum = (x: string) => normalizeDigits(x).replace(/[٫/]/g, '.');
const SRC_FA: Record<string, string> = { category: 'از دسته', default: 'از پیش‌فرض کلی', none: 'بدون نرخ', subcategory: 'نرخ خودش' };

function RateCell({ label, own, eff, src, onSave }: {
  label: string; own: number | null; eff: number; src: string; onSave: (bp: number | null) => Promise<void>;
}) {
  const [v, setV] = useState(own === null ? '' : String(own / 100));
  const [busy, setBusy] = useState(false);
  useEffect(() => { setV(own === null ? '' : String(own / 100)); }, [own]);
  const parsed = v.trim() === '' ? null : Number(normNum(v.trim()));
  const bad = parsed !== null && (!Number.isFinite(parsed) || parsed < 0 || parsed > 100);
  const nextBp = parsed === null || bad ? null : Math.round(parsed * 100);
  const dirty = !bad && nextBp !== own;
  async function save(bp: number | null) {
    setBusy(true);
    try { await onSave(bp); } finally { setBusy(false); }
  }
  return (
    <div className="cm-rate">
      <div className="cm-input">
        <input className="input" inputMode="decimal" dir="ltr" aria-label={`درصد کمیسیون ${label}`} aria-invalid={bad || undefined}
          placeholder={fa(eff / 100)} value={v} onChange={(e) => setV(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && dirty) { e.preventDefault(); save(nextBp); } }} />
        <span aria-hidden="true">٪</span>
      </div>
      {own === null
        ? <span className="badge cm-inherit" title="مقدار ارث‌بری‌شده">ارث‌بری: {pct(eff)} {SRC_FA[src] ? `(${SRC_FA[src]})` : ''}</span>
        : <span className="badge ok">نرخ اختصاصی</span>}
      {bad && <span className="cm-err" role="alert">بین ۰ تا ۱۰۰</span>}
      <div className="row cm-actions">
        {dirty && <button type="button" className="btn sm" disabled={busy} onClick={() => save(nextBp)}>{busy ? '…' : 'ذخیره'}</button>}
        {own !== null && <button type="button" className="btn sm secondary" disabled={busy} onClick={() => save(null)}>ارث‌بری</button>}
      </div>
    </div>
  );
}

function SaleRules({ c, wholesale, onSaved }: { c: Cat; wholesale: boolean; onSaved: () => Promise<void> }) {
  const toast = useToast();
  const [restricted, setR] = useState(!!c.restricted);
  const savedCap = wholesale ? c.max_qty_per_order_wholesale : c.max_qty_per_order;
  const [cap, setCap] = useState(savedCap ? String(savedCap) : '');
  const [busy, setBusy] = useState(false);
  const dirty = restricted !== !!c.restricted || (cap || '') !== (savedCap ? String(savedCap) : '');
  async function save() {
    const n = cap.trim() === '' ? null : Number(cap);
    if (n !== null && (!Number.isInteger(n) || n < 1 || n > 10000)) { toast.push('سقف تعداد باید عدد صحیح ۱ تا ۱۰۰۰۰ باشد', 'danger'); return; }
    setBusy(true);
    try {
      await api(`/catalog/admin/categories/${c.id}/sale-rules`, { method: 'PATCH', body: JSON.stringify(wholesale ? { max_qty_per_order_wholesale: n } : { restricted, max_qty_per_order: n }) });
      toast.push('قواعد فروش ذخیره شد', 'ok');
      await onSaved();
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
    finally { setBusy(false); }
  }
  return (
    <div className="cm-rules">
      {!wholesale && <label className="row" style={{ gap: 6, alignItems: 'center' }}>
        <input type="checkbox" checked={restricted} onChange={(e) => setR(e.target.checked)} /> کالای محدود
      </label>}
      <label className="row" style={{ gap: 6, alignItems: 'center' }}>
        <span className="muted">سقف تعداد در هر سفارش</span>
        <NumberInput ariaLabel={`سقف تعداد ${c.name_fa} در هر سفارش`} min={1} max={10000} dir="ltr" style={{ width: 90 }} value={cap ? Number(cap) : null} placeholder="بدون سقف"
          onChange={(value) => setCap(value === null ? '' : String(value))} />
      </label>
      {dirty && <button type="button" className="btn sm secondary" disabled={busy} onClick={save}>{busy ? '…' : 'ذخیرهٔ قواعد'}</button>}
    </div>
  );
}

export default function CommissionPage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const [t, setT] = useState<Tree | null>(null);
  const [channel, setChannel] = useState('retail');
  const [open, setOpen] = useState<Record<number, boolean>>({});

  async function load() { setT(await api<Tree>(`/catalog/admin/commission-tree?channel=${channel}`)); }
  useEffect(() => { if (ready) load().catch((e) => toast.push(String(e.message || e), 'danger')); }, [ready, channel]); // eslint-disable-line

  async function setRate(node: { category_id?: number; subcategory_id?: number }, bp: number | null) {
    try {
      const r = await api<Tree>('/catalog/admin/commission-rates', { method: 'PUT', body: JSON.stringify({ channel, ...node, rate_bp: bp, note_fa: '' }) });
      setT(r);
      toast.push(bp === null ? 'به مقدار ارث‌بری برگشت' : 'درصد کمیسیون ذخیره شد', 'ok');
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
  }

  if (!ready || !t) return <p className="muted">…</p>;
  return (
    <div className="stack fade-up">
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <h1 style={{ margin: 0 }}>کمیسیون و قواعد فروش</h1>
        <Link className="muted" href="/settings#platform-fees">کارمزد ثابت خدمات پلتفرم ←</Link>
      </div>
      {t.wholesale_enabled && <div className="row" role="group" aria-label="کانال کمیسیون">
        <button type="button" className={`chip ${channel === 'retail' ? 'active' : ''}`} aria-pressed={channel === 'retail'} onClick={() => setChannel('retail')}>خرده</button>
        <button type="button" className={`chip ${channel === 'wholesale' ? 'active' : ''}`} aria-pressed={channel === 'wholesale'} onClick={() => setChannel('wholesale')}>عمده</button>
      </div>}
      {t.channel !== channel ? <p role="status">در حال بارگذاری…</p> : <div className="stack" key={channel}>
      <section className="card stack">
        <p style={{ margin: 0 }}><strong>{t.note_fa}</strong></p>
        <p className="muted" style={{ margin: 0 }}>
          ترتیب: نرخ زیردسته ← اگر خالی بود نرخ دسته ← اگر خالی بود پیش‌فرض کلی. خانهٔ خالی یعنی «ارث‌بری» و عدد کم‌رنگ داخل آن مقدار مؤثر است.
          درصد هر سفارش هنگام ثبت روی همان سفارش ذخیره می‌شود و تغییرات بعدی سفارش‌های قبلی را عوض نمی‌کند.
        </p>
        <div className="cm-row cm-default">
          <div className="cm-name"><strong>پیش‌فرض کلی</strong><span className="muted">برای همهٔ دسته‌های بدون نرخ</span></div>
          <RateCell label="پیش‌فرض کلی" own={t.has_default ? t.default_bp : null} eff={t.default_bp} src="none" onSave={(bp) => setRate({}, bp)} />
        </div>
      </section>
      <section className="card stack" aria-label="درخت دسته‌ها">
        {t.categories.map((c) => (
          <div key={c.id} className="cm-cat">
            <div className="cm-row">
              <div className="cm-name">
                <button type="button" className="cm-toggle" aria-expanded={!!open[c.id]} aria-controls={`cm-subs-${c.id}`}
                  onClick={() => setOpen((o) => ({ ...o, [c.id]: !o[c.id] }))}>
                  <span aria-hidden="true">{open[c.id] ? '▾' : '◂'}</span> {c.name_fa}
                </button>
                <span className="muted">{fa(c.subcategories.length)} زیردسته</span>
                {c.is_active === false && <span className="badge danger">پنهان</span>}
                {c.restricted && <span className="badge">محدود{c.max_qty_per_order ? ` · حداکثر ${fa(c.max_qty_per_order)}` : ''}</span>}
              </div>
              <RateCell label={c.name_fa} own={c.rate_bp} eff={c.effective_bp} src={c.source} onSave={(bp) => setRate({ category_id: c.id }, bp)} />
            </div>
            {open[c.id] && (
              <div id={`cm-subs-${c.id}`} className="cm-subs">
                <SaleRules c={c} wholesale={channel === 'wholesale'} onSaved={load} />
                {c.subcategories.map((s) => (
                  <div key={s.id} className="cm-row cm-sub">
                    <div className="cm-name"><span>{s.name_fa}</span>{s.is_active === false && <span className="badge danger">پنهان</span>}</div>
                    <RateCell label={`${c.name_fa} › ${s.name_fa}`} own={s.rate_bp} eff={s.effective_bp} src={s.source}
                      onSave={(bp) => setRate({ subcategory_id: s.id }, bp)} />
                  </div>
                ))}
                {!c.subcategories.length && <p className="muted" style={{ margin: 0 }}>زیردسته‌ای ندارد.</p>}
              </div>
            )}
          </div>
        ))}
        {!t.categories.length && <p className="muted">دسته‌ای تعریف نشده است.</p>}
      </section>
      </div>}
    </div>
  );
}
