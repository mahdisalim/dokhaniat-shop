'use client';
import { BRAND } from '@/lib/brand';
import { useEffect, useMemo, useState } from 'react';
import { useRouter } from 'next/navigation';
import { api, ApiError, ensureAccessToken, loadAuth, SESSION_EXPIRED_FA } from '@/lib/api';
import { formatToman } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { useCartUI } from '@/context/CartUIContext';
import { getGuestToken, setGuestToken } from '@/lib/guest';
import { loginRequiredPath } from '@/lib/loginRequired';
import { toAsciiDigits } from '@/lib/display';

type Meta = {
  title_fa: string;
  intro_fa: string;
  rooms: { key: string; label_fa: string; needs: string[] }[];
  needs: { key: string; label_fa: string }[];
  budget_presets_toman: { key: string; label_fa: string; min?: number; max?: number }[];
  budget_slider: { min: number; max: number; step: number };
  home_types: { key: string; label_fa: string }[];
  building_states: { key: string; label_fa: string; preferred_link?: string }[];
  priorities: { key: string; label_fa: string }[];
  package_tiers: { key: string; label_fa: string }[];
  share_path_prefix?: string;
};

type PkgItem = {
  product_id: number; sku: string; name_fa: string; qty: number;
  unit_price_toman: number; line_toman: number; need: string; room: string;
  why_fa: string; is_prereq: boolean; alt_skus: string[];
  price_on_request?: boolean; consult?: boolean; room_label?: string; need_label?: string;
  product_type?: string; slug?: string; image_path?: string; replaced_from?: string;
};

type Pkg = {
  tier: string; name_fa: string; total_toman: number; within_budget: boolean; items: PkgItem[];
  has_price_on_request?: boolean; consult_count?: number;
};

type Result = {
  status: string; message_fa: string; inferred_link: string;
  packages: Pkg[]; missing_needs: string[]; coverage_ratio: number;
};

const STEPS = ['بودجه', 'خانه', 'اتاق‌ها', 'وضعیت', 'اولویت', 'پیشنهاد'];

export default function BuilderClient({ initialMeta = null, embedded = false }: { initialMeta?: Meta | null; embedded?: boolean }) {
  const toast = useToast();
  const router = useRouter();
  const { setOpen } = useCartUI();
  const [meta, setMeta] = useState<Meta | null>(initialMeta);
  const [step, setStep] = useState(0);
  const [budget, setBudget] = useState(150_000_000);
  const [preset, setPreset] = useState('custom');
  const [homeType, setHomeType] = useState('apartment');
  const [area, setArea] = useState(120);
  const [roomCounts, setRoomCounts] = useState<Record<string, number>>({ living: 1, bathroom: 1 });
  const [buildingState, setBuildingState] = useState('ready');
  const [priorities, setPriorities] = useState<string[]>(['comfort']);
  const [existing, setExisting] = useState('none');
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<Result | null>(null);
  const [selectedTier, setSelectedTier] = useState('standard');
  const [editItems, setEditItems] = useState<PkgItem[]>([]);
  const [shareUrl, setShareUrl] = useState('');
  const [consultOpen, setConsultOpen] = useState(false);
  const [consultForm, setConsultForm] = useState({ contact_name: '', phone: '', note_fa: '' });

  useEffect(() => {
    if (!meta) {
      api<Meta>('/catalog/builder/meta', { auth: false })
        .then((m) => {
          setMeta(m);
          const sl = m.budget_slider || { min: 10_000_000, max: 800_000_000, step: 5_000_000 };
          setBudget((b) => Math.min(sl.max, Math.max(sl.min, b)));
        })
        .catch(() => toast.push('بارگذاری قوانین سازنده ناموفق بود', 'danger'));
    } else {
      const sl = meta.budget_slider || { min: 10_000_000, max: 800_000_000, step: 5_000_000 };
      setBudget((b) => Math.min(sl.max, Math.max(sl.min, b)));
    }
    if (!getGuestToken()) {
      api<{ guest_token: string }>('/orders/guest/cart', { method: 'POST', auth: false })
        .then((g) => setGuestToken(g.guest_token))
        .catch(() => {});
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [toast]);

  const selectedPkg = useMemo(() => {
    if (!result) return null;
    return result.packages.find((p) => p.tier === selectedTier) || result.packages[0] || null;
  }, [result, selectedTier]);

  const editTotal = editItems.reduce((s, i) => s + (i.consult || i.price_on_request ? 0 : i.unit_price_toman * i.qty), 0);
  const editUnpriced = editItems.some((i) => i.consult || i.price_on_request || !i.unit_price_toman);
  const purchasable = editItems.filter((i) => !i.consult && !i.price_on_request && i.unit_price_toman > 0 && i.product_id > 0);
  // Results grouped by room (whole-home items such as infrastructure last).
  const roomGroups = useMemo(() => {
    const out: { key: string; label: string; items: PkgItem[] }[] = [];
    for (const it of editItems) {
      const key = it.is_prereq ? '_infra' : (it.room || '_home');
      const label = it.is_prereq ? 'زیرساخت سیستم' : (it.room_label || (it.room ? it.room : 'کل خانه'));
      let g = out.find((x) => x.key === key);
      if (!g) { g = { key, label, items: [] }; out.push(g); }
      g.items.push(it);
    }
    return out.sort((a, b) => (a.key === '_infra' ? 1 : 0) - (b.key === '_infra' ? 1 : 0));
  }, [editItems]);

  async function runRecommend() {
    setLoading(true);
    setResult(null);
    try {
      const body = {
        budget_toman: budget,
        budget_preset: preset,
        home_type: homeType,
        area_sqm: area,
        rooms: Object.fromEntries(Object.entries(roomCounts).filter(([, v]) => v > 0)),
        building_state: buildingState,
        priorities,
        existing_system: existing,
      };
      const r = await api<Result>('/catalog/builder/recommend', {
        method: 'POST', auth: false, body: JSON.stringify(body),
      });
      setResult(r);
      const prefer = r.packages.find((p) => p.within_budget)?.tier
        || r.packages.find((p) => p.tier === 'standard')?.tier
        || r.packages[0]?.tier
        || 'standard';
      setSelectedTier(prefer);
      const pkg = r.packages.find((p) => p.tier === prefer) || r.packages[0];
      setEditItems(pkg ? pkg.items.map((i) => ({ ...i })) : []);
      setStep(5);
    } catch {
      toast.push('پیشنهاد ساخته نشد', 'danger');
    } finally {
      setLoading(false);
    }
  }

  function lineKey(it: PkgItem) {
    return `${it.room || ''}::${it.need || ''}::${it.consult ? 'consult' : it.sku}`;
  }
  const isPriced = (it: PkgItem) => !it.consult && !it.price_on_request && it.unit_price_toman > 0;

  function recalculatePrereqs(items: PkgItem[]): PkgItem[] {
    // Keep prereq lines that are still referenced by remaining non-prereq items' alt/prereq hints;
    // if a prereq sku is no longer needed by any room line, drop it. Engine marks is_prereq.
    const needed = new Set<string>();
    for (const it of items) {
      if (it.is_prereq) continue;
      for (const s of (it.alt_skus || [])) needed.add(s);
      // any remaining non-prereq implies its own prereqs stay if present as is_prereq rows
    }
    const hasNonPrereq = items.some((i) => !i.is_prereq && i.qty > 0);
    return items.filter((i) => {
      if (!i.is_prereq) return i.qty > 0;
      if (!hasNonPrereq) return false;
      // keep prereq if still in package (qty>0); qty 0 already removed
      return i.qty > 0;
    }).map((i) => ({ ...i, line_toman: i.unit_price_toman * i.qty }));
  }

  function setQty(key: string, qty: number) {
    setEditItems((items) => {
      const next = items.map((i) => {
        if (lineKey(i) !== key) return i;
        const q = Math.max(0, qty);
        return { ...i, qty: q, line_toman: i.unit_price_toman * q };
      }).filter((i) => i.qty > 0); // qty 0 removes line (incl. prereq if explicitly zeroed)
      return recalculatePrereqs(next);
    });
  }

  function removeItem(key: string) {
    setEditItems((items) => recalculatePrereqs(items.filter((i) => lineKey(i) !== key)));
  }

  async function ensureGuest(): Promise<string> {
    let t = getGuestToken();
    if (t) return t;
    const g = await api<{ guest_token: string }>('/orders/guest/cart', { method: 'POST', auth: false });
    setGuestToken(g.guest_token);
    return g.guest_token;
  }

  async function addToCart() {
    const token = await ensureGuest();
    const authed = !!(await ensureAccessToken());
    for (const it of purchasable) {
      if (authed) {
        await api('/orders/cart/items', { method: 'POST', body: JSON.stringify({ product_id: it.product_id, qty: it.qty }) });
      } else {
        await api('/orders/guest/cart/items', {
          method: 'POST', auth: false,
          headers: { 'X-Guest-Token': token },
          body: JSON.stringify({ product_id: it.product_id, qty: it.qty }),
        });
      }
    }
    toast.push(authed ? 'بسته به سبد اضافه شد' : 'به سبد مهمان اضافه شد — برای پرداخت وارد شوید', 'ok');
    setOpen(true);
    if (!authed) {
      // guest checkout not allowed — nudge login at cart/checkout
    }
  }

  async function saveShare() {
    const token = await ensureGuest();
    const res = await api<{ share_code: string; share_path: string }>('/orders/packages', {
      method: 'POST', auth: false,
      headers: { 'X-Guest-Token': token, ...((loadAuth() && {}) as object) },
      body: JSON.stringify({
        answers: { budget_toman: budget, rooms: roomCounts, building_state: buildingState, priorities },
        packages: result?.packages || [],
        selected_tier: selectedTier,
        editable_items: editItems,
        total_toman: editUnpriced ? 0 : editTotal,
      }),
    });
    const url = `${window.location.origin}${res.share_path}`;
    setShareUrl(url);
    try { await navigator.clipboard.writeText(url); toast.push('لینک کپی شد', 'ok'); }
    catch { toast.push('بسته ذخیره شد', 'ok'); }
  }

  async function submitConsult(e: React.FormEvent) {
    e.preventDefault();
    try {
      const access = await ensureAccessToken();
      if (!access) {
        toast.push(SESSION_EXPIRED_FA, 'danger');
        router.push(loginRequiredPath('/builder', 'consult'));
        return;
      }
      const guest = await ensureGuest();
      await api('/orders/consultations', {
        method: 'POST',
        headers: guest ? { 'X-Guest-Token': guest } : {},
        body: JSON.stringify({
          ...consultForm,
          phone: toAsciiDigits(consultForm.phone).replace(/[\s\-()]/g, ''),
          project_type: 'smart_home',
          section_slug: 'smart-building/smart-home',
          details: { property_type: homeType, ...(area >= 20 && area <= 5000 ? { area_sqm: area } : {}) },
          package_snapshot: {
            tier: selectedTier,
            items: editItems.map((i) => ({
              product_id: i.product_id, sku: i.sku, name_fa: i.consult ? (i.need_label || i.name_fa) : i.name_fa, qty: i.qty,
              room: i.room, room_label: i.room_label || '', need: i.need, need_label: i.need_label || '',
              unit_price_toman: i.consult ? 0 : i.unit_price_toman, line_toman: i.consult ? 0 : i.unit_price_toman * i.qty,
              price_on_request: !!i.price_on_request, consult: !!i.consult, is_prereq: !!i.is_prereq, why_fa: i.why_fa,
            })),
            total_toman: editUnpriced ? 0 : editTotal,
            consult_count: editItems.filter((i) => i.consult).length,
          },
        }),
      });
      toast.push('درخواست مشاوره ثبت شد', 'ok');
      setConsultOpen(false);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : String((err as Error)?.message || '');
      if (err instanceof ApiError && err.status === 401) {
        toast.push(msg || SESSION_EXPIRED_FA, 'danger');
        router.push(loginRequiredPath('/builder', 'consult'));
        return;
      }
      toast.push(msg || 'ثبت درخواست ممکن نشد', 'danger');
    }
  }

  if (!meta) {
    return (
      <div className="stack builder" style={{ minHeight: 480 }}>
        <div className="skeleton" style={{ height: 36, width: '55%', borderRadius: 8 }} />
        <div className="skeleton" style={{ height: 48, width: '90%', borderRadius: 8 }} />
        <div className="card stack" style={{ minHeight: 280 }}>
          <div className="skeleton" style={{ height: 20, width: '40%', borderRadius: 6 }} />
          <div className="skeleton" style={{ height: 40, width: '100%', borderRadius: 8 }} />
          <div className="skeleton" style={{ height: 12, width: '100%', borderRadius: 6 }} />
          <div className="skeleton" style={{ height: 40, width: 120, borderRadius: 8 }} />
        </div>
      </div>
    );
  }

  const slider = meta.budget_slider || { min: 10_000_000, max: 800_000_000, step: 5_000_000 };

  return (
    <div className="stack builder">
      {embedded
        ? <h2 style={{ margin: 0 }}>{meta.title_fa || 'خانهٔ هوشمند من'}</h2>
        : <h1 style={{ margin: 0 }}>{meta.title_fa || 'خانهٔ هوشمند من'}</h1>}
      <p className="muted" style={{ margin: 0 }}>{meta.intro_fa}</p>
      <ol className="builder-steps" aria-label="مراحل طراحی پکیج">
        {STEPS.map((s, i) => (
          <li key={s} className={step === i ? 'is-active' : step > i ? 'is-done' : ''} aria-current={step === i ? 'step' : undefined}>
            <span className="cs-num" aria-hidden="true">{(i + 1).toLocaleString('fa-IR')}</span>
            <span className="cs-label">{s}</span>
          </li>
        ))}
      </ol>

      {step === 0 && (
        <div className="card stack">
          <strong>بودجه تقریبی (تومان)</strong>
          <div className="row" style={{ flexWrap: 'wrap' }}>
            {(meta.budget_presets_toman || []).map((p) => (
              <button key={p.key} type="button" className={`chip ${preset === p.key ? 'active' : ''}`} aria-pressed={preset === p.key}
                onClick={() => {
                  setPreset(p.key);
                  if (p.max && !p.min) setBudget(Math.min(p.max - 1, slider.max));
                  else if (p.min && p.max) setBudget(Math.round((p.min + p.max) / 2 / slider.step) * slider.step);
                  else if (p.min) setBudget(Math.min(p.min + slider.step * 10, slider.max));
                }}>{p.label_fa}</button>
            ))}
            <button type="button" className={`chip ${preset === 'custom' ? 'active' : ''}`} aria-pressed={preset === 'custom'} onClick={() => setPreset('custom')}>دلخواه</button>
          </div>
          <input type="range" min={slider.min} max={slider.max} step={slider.step} value={budget}
            aria-label="بودجه تقریبی به تومان" aria-valuetext={`${formatToman(budget)} تومان`}
            onChange={(e) => { setPreset('custom'); setBudget(Number(e.target.value)); }} />
          <div><strong>{formatToman(budget)}</strong></div>
          <button type="button" className="btn" onClick={() => setStep(1)}>ادامه</button>
        </div>
      )}

      {step === 1 && (
        <div className="card stack">
          <strong>نوع ملک و متراژ</strong>
          <div className="row" style={{ flexWrap: 'wrap' }}>
            {(meta.home_types || []).map((h) => (
              <button key={h.key} type="button" className={`chip ${homeType === h.key ? 'active' : ''}`} aria-pressed={homeType === h.key} onClick={() => setHomeType(h.key)}>{h.label_fa}</button>
            ))}
          </div>
          <label className="stack" style={{ gap: 4 }}>
            <span className="muted">متراژ (متر مربع)</span>
            <input className="input" type="number" inputMode="numeric" min={20} max={2000} value={area} onChange={(e) => setArea(Number(e.target.value) || 0)} />
          </label>
          <div className="row">
            <button type="button" className="btn ghost" onClick={() => setStep(0)}>بازگشت</button>
            <button type="button" className="btn" onClick={() => setStep(2)}>ادامه</button>
          </div>
        </div>
      )}

      {step === 2 && (
        <div className="card stack">
          <strong>تعداد هر فضا</strong>
          {(meta.rooms || []).map((r) => (
            <div key={r.key} className="row" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
              <span>{r.label_fa}</span>
              <div className="row" style={{ gap: 8 }}>
                <button type="button" className="chip" aria-label={`کم کردن ${r.label_fa}`} onClick={() => setRoomCounts((c) => ({ ...c, [r.key]: Math.max(0, (c[r.key] || 0) - 1) }))}>−</button>
                <strong style={{ minWidth: 24, textAlign: 'center' }} aria-live="polite">{roomCounts[r.key] || 0}</strong>
                <button type="button" className="chip" aria-label={`افزودن ${r.label_fa}`} onClick={() => setRoomCounts((c) => ({ ...c, [r.key]: Math.min(10, (c[r.key] || 0) + 1) }))}>+</button>
              </div>
            </div>
          ))}
          <div className="row">
            <button type="button" className="btn ghost" onClick={() => setStep(1)}>بازگشت</button>
            <button type="button" className="btn" disabled={!Object.values(roomCounts).some((v) => v > 0)} onClick={() => setStep(3)}>ادامه</button>
          </div>
        </div>
      )}

      {step === 3 && (
        <div className="card stack">
          <strong>وضعیت ساختمان</strong>
          <p className="muted" style={{ margin: 0 }}>بر اساس وضعیت، ترجیح سیم‌کشی یا بی‌سیم پیشنهاد می‌شود (قابل تغییر در محصولات).</p>
          <div className="row" style={{ flexWrap: 'wrap' }}>
            {(meta.building_states || []).map((s) => (
              <button key={s.key} type="button" className={`chip ${buildingState === s.key ? 'active' : ''}`} aria-pressed={buildingState === s.key} onClick={() => setBuildingState(s.key)}>
                {s.label_fa}{s.preferred_link ? ` (${s.preferred_link === 'wired' ? 'ترجیح سیمی' : 'ترجیح بی‌سیم'})` : ''}
              </button>
            ))}
          </div>
          <div className="row">
            <button type="button" className="btn ghost" onClick={() => setStep(2)}>بازگشت</button>
            <button type="button" className="btn" onClick={() => setStep(4)}>ادامه</button>
          </div>
        </div>
      )}

      {step === 4 && (
        <div className="card stack">
          <strong>اولویت‌ها و سیستم فعلی</strong>
          <div className="row" style={{ flexWrap: 'wrap' }}>
            {(meta.priorities || []).map((p) => (
              <button key={p.key} type="button" className={`chip ${priorities.includes(p.key) ? 'active' : ''}`} aria-pressed={priorities.includes(p.key)}
                onClick={() => setPriorities((list) => list.includes(p.key) ? list.filter((x) => x !== p.key) : [...list, p.key])}>
                {p.label_fa}
              </button>
            ))}
          </div>
          <label className="stack" style={{ gap: 4 }}>
            <span className="muted">سیستم موجود</span>
            <select className="input" value={existing} onChange={(e) => setExisting(e.target.value)}>
              <option value="none">ندارم</option>
              <option value="knx">KNX</option>
              <option value={BRAND.key}>{BRAND.name}</option>
              <option value="other">سایر</option>
            </select>
          </label>
          <div className="row">
            <button type="button" className="btn ghost" onClick={() => setStep(3)}>بازگشت</button>
            <button type="button" className="btn" disabled={loading} onClick={runRecommend}>
              {loading ? 'در حال ساخت پیشنهاد…' : 'مشاهده بسته‌ها'}
            </button>
          </div>
        </div>
      )}

      {step === 5 && result && (
        <div className="stack">
          <div className="card stack">
            <strong>{result.message_fa}</strong>
            {result.inferred_link && (
              <p className="muted" style={{ margin: 0 }}>
                نوع ارتباط پیشنهادی: {result.inferred_link === 'wired' ? 'سیمی' : result.inferred_link === 'wireless' ? 'بی‌سیم' : result.inferred_link}
              </p>
            )}
          </div>

          {result.packages?.length > 0 && (
            <div className="row" style={{ flexWrap: 'wrap', alignItems: 'stretch' }}>
              {result.packages.map((p) => (
                <button key={p.tier} type="button" className={`card stack ${selectedTier === p.tier ? 'selected' : ''}`}
                  aria-pressed={selectedTier === p.tier}
                  style={{ flex: '1 1 220px', textAlign: 'right', border: selectedTier === p.tier ? '2px solid var(--primary)' : undefined }}
                  onClick={() => { setSelectedTier(p.tier); setEditItems(p.items.map((i) => ({ ...i }))); }}>
                  <strong>{p.name_fa}</strong>
                  <div>{p.total_toman > 0 && !p.has_price_on_request && !p.consult_count
                    ? `${formatToman(p.total_toman)} تومان`
                    : p.total_toman > 0 ? `${formatToman(p.total_toman)} تومان + اقلام با قیمت پس از مشاوره` : 'قیمت پس از مشاوره'}</div>
                  <span className="muted">
                    {p.items.filter((i) => !i.consult).length} قلم
                    {p.consult_count ? ` · ${p.consult_count} بخش نیازمند مشاوره` : ''}
                  </span>
                </button>
              ))}
            </div>
          )}

          {selectedPkg && (
            <div className="card stack">
              <strong>بستهٔ {selectedPkg.name_fa}</strong>
              {roomGroups.map((g) => (
                <section key={g.key} className="stack builder-room" aria-label={g.label}>
                  <h3 className="builder-room-title">{g.label}</h3>
                  {g.items.map((it) => (
                    <div key={lineKey(it)} className="row builder-line" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                      <div style={{ flex: 1, minWidth: 0 }}>
                        {it.consult ? (
                          <div><strong>{it.need_label || 'این بخش'}</strong> — <span className="muted">{it.why_fa || 'برای این بخش مشاوره بگیرید'}</span></div>
                        ) : (
                          <>
                            <div>
                              {it.slug || it.product_id ? <a href={`/product/${it.slug || it.product_id}`}>{it.name_fa}</a> : it.name_fa}
                              {it.need_label && !it.is_prereq ? <span className="muted" style={{ marginInlineStart: 6 }}>· {it.need_label}</span> : null}
                            </div>
                            {it.why_fa && <div className="muted" style={{ fontSize: 13 }}>{it.why_fa}</div>}
                            {it.replaced_from && <div className="muted" style={{ fontSize: 13 }}>جایگزین گزینهٔ ناموجود</div>}
                          </>
                        )}
                      </div>
                      {it.consult ? (
                        <span className="badge accent">مشاوره</span>
                      ) : (
                        <div className="row" style={{ gap: 6, alignItems: 'center' }}>
                          <button type="button" className="chip" aria-label={`کم کردن ${it.name_fa}`} onClick={() => setQty(lineKey(it), it.qty - 1)}>−</button>
                          <span>{it.qty}</span>
                          <button type="button" className="chip" aria-label={`افزودن ${it.name_fa}`} onClick={() => setQty(lineKey(it), it.qty + 1)}>+</button>
                          <span style={{ minWidth: 90 }}>{isPriced(it) ? formatToman(it.unit_price_toman * it.qty) : 'تماس بگیرید'}</span>
                          <button type="button" className="chip" onClick={() => removeItem(lineKey(it))}>حذف</button>
                        </div>
                      )}
                    </div>
                  ))}
                </section>
              ))}
              <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                {editTotal > 0 && !editUnpriced ? (
                  <>
                    <strong>جمع: {formatToman(editTotal)} تومان</strong>
                    <span className={`badge ${editTotal <= budget ? 'ok' : 'danger'}`}>
                      {editTotal <= budget ? 'داخل بودجه' : 'بالای بودجه'} · سقف {formatToman(budget)}
                    </span>
                  </>
                ) : editTotal > 0 ? (
                  <>
                    <strong>جمع اقلام قیمت‌دار: {formatToman(editTotal)} تومان</strong>
                    <span className="badge accent">
                      + {editItems.filter((i) => !isPriced(i)).length} قلم با قیمت پس از مشاوره / پیش‌فاکتور
                    </span>
                  </>
                ) : (
                  <strong>قیمت پس از مشاوره</strong>
                )}
              </div>
              <p className="muted" style={{ margin: 0, fontSize: 13 }}>این فهرست، همراه با بخش‌های نیازمند مشاوره، در درخواست مشاوره برای کارشناس ارسال می‌شود.</p>
              <div className="row" style={{ flexWrap: 'wrap' }}>
                {!editUnpriced && purchasable.length > 0 && <button type="button" className="btn" onClick={addToCart}>افزودن بسته به سبد خرید</button>}
                <button type="button" className={`btn ${!editUnpriced && purchasable.length > 0 ? 'secondary' : ''}`} onClick={async () => {
                  if (!(await ensureAccessToken())) { router.push(loginRequiredPath('/builder', 'consult')); return; }
                  setConsultOpen(true);
                }}>{editUnpriced ? 'درخواست مشاوره و پیش‌فاکتور' : 'درخواست مشاوره با این فهرست'}</button>
                {editUnpriced && purchasable.length > 0 && <button type="button" className="btn secondary" onClick={addToCart}>افزودن موارد قیمت‌دار به سبد</button>}
                <button type="button" className="btn ghost" onClick={saveShare}>ذخیره و اشتراک لینک</button>
                <button type="button" className="btn ghost" onClick={() => setStep(0)}>شروع دوباره</button>
              </div>
              {shareUrl && <p className="muted" style={{ wordBreak: 'break-all' }}>لینک: {shareUrl}</p>}
            </div>
          )}

          {consultOpen && (
            <form className="card stack" onSubmit={submitConsult}>
              <strong>درخواست مشاوره</strong>
              <label className="label" htmlFor="bc-name">نام</label>
              <input id="bc-name" className="input" autoComplete="name" value={consultForm.contact_name} onChange={(e) => setConsultForm({ ...consultForm, contact_name: e.target.value })} />
              <label className="label" htmlFor="bc-phone">موبایل <span aria-hidden="true">*</span></label>
              <input id="bc-phone" className="input" required dir="ltr" inputMode="tel" autoComplete="tel" placeholder="09121234567" value={consultForm.phone} onChange={(e) => setConsultForm({ ...consultForm, phone: e.target.value })} />
              <label className="label" htmlFor="bc-note">توضیح</label>
              <textarea id="bc-note" className="input" value={consultForm.note_fa} onChange={(e) => setConsultForm({ ...consultForm, note_fa: e.target.value })} rows={3} />
              <input type="text" name="website" value="" readOnly tabIndex={-1} autoComplete="off" style={{ display: 'none' }} aria-hidden />
              <div className="row">
                <button type="submit" className="btn">ارسال</button>
                <button type="button" className="btn ghost" onClick={() => setConsultOpen(false)}>انصراف</button>
              </div>
            </form>
          )}
        </div>
      )}
    </div>
  );
}
