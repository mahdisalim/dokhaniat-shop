'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useMemo, useRef, useState } from 'react';
import NotifyMe from '@/components/shop/NotifyMe';
import { api, ensureAccessToken } from '@/lib/api';
import { formatToman, t } from '@/lib/i18n';
import { getGuestToken, guestHeaders, setGuestToken } from '@/lib/guest';
import { productHref } from '@/lib/productHref';
import { trackTasteBuilderEvent } from '@/lib/tasteBuilderEvents';

type Stage = { key: string; label_fa: string; kind: 'product' | 'flavor_suggest'; product_type_key: string | null; is_optional: boolean; sort_order: number };
type Offer = { id: number; vendor_id: number; vendor_name_fa: string; price_toman: number | null; available: number; in_stock: boolean };
type Candidate = {
  id: number; name_fa: string; slug?: string | null; product_type?: string; image_path?: string | null;
  specs?: Record<string, unknown>; offers: Offer[];
  compatibility?: { status: 'compatible' | 'needs_adapter' | 'unknown' | 'incompatible' | 'not_applicable'; pairs: { status?: string; reason_fa?: string }[] };
  saved_price_toman?: number | null; saved_in_stock?: boolean;
};
type BuildItem = { slot: string; product_id?: number | null; offer_id?: number | null; qty?: number; owned?: boolean };
type BuildSlotOut = {
  slot: string; slot_label_fa: string; product_id: number | null; offer_id: number | null; qty: number;
  is_owned?: boolean; product?: { id: number; name_fa: string; slug?: string | null; image_path?: string | null } | null;
  price_toman?: number | null; in_stock?: boolean;
};
type UserBuild = {
  id: number; share_code: string; title_fa: string; slots: BuildSlotOut[]; is_public: boolean; status: string;
  can_edit: boolean; share_path: string; guest_token?: string;
};
type ReadySet = { id: number; share_code: string; title_fa: string; price_snapshot_toman: number; slots: BuildSlotOut[] };
type CartResult = { added_count: number; failed_count: number; results: { slot: string; ok: boolean; detail?: unknown }[] };

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : 'در دریافت اطلاعات مشکلی پیش آمد.';
}

function candidateReason(candidate: Candidate): string {
  const pair = candidate.compatibility?.pairs?.find((row) => row.status && !['compatible', 'not_applicable'].includes(row.status));
  if (pair?.reason_fa) return pair.reason_fa;
  const labels: Record<string, string> = {
    needs_adapter: 'برای اتصال به رابط تبدیل نیاز است.',
    unknown: 'اطلاعات سازگاری این قطعه هنوز مشخص نشده است.',
    incompatible: 'این قطعه با یکی از انتخاب‌ها سازگار نیست.',
  };
  return labels[candidate.compatibility?.status || ''] || '';
}

function sortedOffers(candidate: Candidate): Offer[] {
  return [...(candidate.offers || [])].sort((a, b) => {
    if (a.in_stock !== b.in_stock) return a.in_stock ? -1 : 1;
    return (a.price_toman ?? Number.MAX_SAFE_INTEGER) - (b.price_toman ?? Number.MAX_SAFE_INTEGER);
  });
}

export default function HookahBuilderClient({ code, suggestedFlavor, suggestedFlavorLabel, suggestedProductId }: { code?: string; suggestedFlavor?: string; suggestedFlavorLabel?: string; suggestedProductId?: string }) {
  const router = useRouter();
  const [phase, setPhase] = useState<'start' | 'ready' | 'editing'>(code ? 'editing' : 'start');
  const [stages, setStages] = useState<Stage[]>([]);
  const [build, setBuild] = useState<UserBuild | null>(null);
  const [selected, setSelected] = useState<Record<string, BuildItem>>({});
  const [details, setDetails] = useState<Record<string, Candidate>>({});
  const [step, setStep] = useState(0);
  const [title, setTitle] = useState('ست قلیان من');
  const [loading, setLoading] = useState(Boolean(code));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [candidateError, setCandidateError] = useState('');
  const [candidates, setCandidates] = useState<Candidate[]>([]);
  const [loadingCandidates, setLoadingCandidates] = useState(false);
  const [compatibleOnly, setCompatibleOnly] = useState(true);
  const [search, setSearch] = useState('');
  const [readySets, setReadySets] = useState<ReadySet[]>([]);
  const [loadingSets, setLoadingSets] = useState(false);
  const [saving, setSaving] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle');
  const [shareMessage, setShareMessage] = useState('');
  const [cartResult, setCartResult] = useState<CartResult | null>(null);
  const [shipments, setShipments] = useState<number | null>(null);
  const lastSavedRef = useRef('');
  const hydratedRef = useRef(false);
  const flavorPrefillAppliedRef = useRef(false);
  const startedEventRef = useRef(false);
  const viewedSlotRef = useRef('');
  const savedPayloadEventRef = useRef('');

  const productStages = useMemo(() => stages.filter((stage) => stage.kind === 'product'), [stages]);
  const tobaccoStage = useMemo(() => stages.find((stage) => stage.kind === 'flavor_suggest'), [stages]);
  const flow = useMemo(() => tobaccoStage ? [...productStages, tobaccoStage] : productStages, [productStages, tobaccoStage]);
  const currentStage = flow[step];
  const selectedItems = useMemo(() => Object.values(selected), [selected]);
  const selectionJson = useMemo(() => JSON.stringify(selected), [selected]);
  const stageMap = useMemo(() => Object.fromEntries(stages.map((stage) => [stage.key, stage])), [stages]);
  const stageItems = useMemo(() => selectedItems.filter((item) => {
    return !item.owned && Boolean(item.product_id) && stageMap[item.slot]?.kind === 'product';
  }), [selectedItems, stageMap]);
  const payloadJson = useMemo(() => JSON.stringify({ title, slots: selectedItems }), [title, selectedItems]);

  useEffect(() => {
    if (currentStage?.kind === 'flavor_suggest' && suggestedFlavor && !flavorPrefillAppliedRef.current) {
      setSearch(suggestedFlavor);
      flavorPrefillAppliedRef.current = true;
      return;
    }
    setSearch('');
  }, [currentStage?.key, suggestedFlavor]);

  async function ensureGuestCart(): Promise<string | null> {
    if (await ensureAccessToken()) return getGuestToken();
    const existing = getGuestToken();
    if (existing) return existing;
    const cart = await api<{ guest_token: string }>('/orders/guest/cart', { method: 'POST', auth: false });
    setGuestToken(cart.guest_token);
    return cart.guest_token;
  }

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const [stageRows, saved] = await Promise.all([
          api<Stage[]>('/catalog/hookah-builder/slots', { auth: false }),
          code ? api<UserBuild>('/catalog/hookah-builder/builds/' + encodeURIComponent(code), { headers: guestHeaders() }) : Promise.resolve(null),
        ]);
        if (cancelled) return;
        const stageList = Array.isArray(stageRows) ? stageRows : [];
        setStages(stageList);
        if (!startedEventRef.current) {
          startedEventRef.current = true;
          trackTasteBuilderEvent({ event: 'builder_start' });
        }
        if (saved) {
          if (saved.guest_token) setGuestToken(saved.guest_token);
          setBuild(saved);
          setTitle(saved.title_fa || 'ست قلیان من');
          const next: Record<string, BuildItem> = {};
          const nextDetails: Record<string, Candidate> = {};
          for (const item of saved.slots || []) {
            if (item.is_owned) {
              next[item.slot] = { slot: item.slot, owned: true };
            } else if (item.product_id) {
              next[item.slot] = { slot: item.slot, product_id: item.product_id, offer_id: item.offer_id, qty: item.qty || 1 };
              nextDetails[item.slot] = {
                id: item.product_id, name_fa: item.product?.name_fa || 'کالای انتخاب‌شده', slug: item.product?.slug,
                image_path: item.product?.image_path, offers: [], specs: {},
                saved_price_toman: item.price_toman, saved_in_stock: item.in_stock,
              };
            }
          }
          setSelected(next);
          setDetails(nextDetails);
          if (suggestedFlavor) setStep(stageList.filter((stage) => stage.kind === 'product').length);
          lastSavedRef.current = JSON.stringify({ title: saved.title_fa || 'ست قلیان من', slots: Object.values(next) });
          hydratedRef.current = true;
          setPhase('editing');
        }
      } catch (loadError) {
        if (!cancelled) setError(messageOf(loadError));
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();
    return () => { cancelled = true; };
  }, [code, suggestedFlavor]);

  useEffect(() => {
    if (phase !== 'editing' || !currentStage || viewedSlotRef.current === currentStage.key) return;
    viewedSlotRef.current = currentStage.key;
    trackTasteBuilderEvent({ event: 'slot_view', slot_key: currentStage.key });
  }, [phase, currentStage?.key]);

  async function startBuild(mode: 'scratch' | 'complete' | 'parts', flavor?: string, flavorLabel?: string) {
    setBusy(true);
    setError('');
    try {
      const guestToken = await ensureGuestCart();
      const startStages = mode === 'scratch' || stages.length
        ? stages
        : await api<Stage[]>('/catalog/hookah-builder/slots', { auth: false });
      if (mode !== 'scratch' && !stages.length) setStages(startStages);
      const buildTitle = mode === 'complete' ? 'قلیان کامل من' : mode === 'parts' ? 'تکمیل قلیان من' : 'ست قلیان من';
      const slots = mode === 'scratch' ? [] : startStages
        .filter((stage) => stage.kind === 'product')
        .map((stage) => ({ slot: stage.key, owned: true }));
      const created = await api<UserBuild>('/catalog/hookah-builder/builds', {
        method: 'POST',
        headers: guestToken ? { 'X-Guest-Token': guestToken } : {},
        body: JSON.stringify({ title_fa: buildTitle, slots }),
      });
      trackTasteBuilderEvent({ event: 'save' });
      if (created.guest_token) setGuestToken(created.guest_token);
      const query = new URLSearchParams();
      if (flavor) query.set('flavor', flavor);
      if (flavorLabel) query.set('flavor_label', flavorLabel);
      const suffix = query.toString();
      router.push('/hookah-builder/b/' + encodeURIComponent(created.share_code) + (suffix ? `?${suffix}` : ''));
    } catch (startError) {
      setError(messageOf(startError));
    } finally {
      setBusy(false);
    }
  }

  async function startWithProduct() {
    const productId = Number(suggestedProductId);
    if (!Number.isInteger(productId) || productId <= 0) {
      setError('شناسهٔ این کالا معتبر نیست.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const product = await api<{ id: number; product_type?: string }>('/catalog/products/' + productId, { auth: false });
      const slot = stages.find((stage) => stage.kind === 'product' && stage.product_type_key && stage.product_type_key === product.product_type);
      if (!slot) throw new Error('این کالا در جایگاه فعالی از ست‌ساز قرار نمی‌گیرد.');
      const result = await api<{ candidates?: Candidate[] }>('/catalog/hookah-builder/candidates', {
        method: 'POST', auth: false,
        body: JSON.stringify({ slot: slot.key, current_build: [], only_compatible: true, limit: 100 }),
      });
      const candidate = (result.candidates || []).find((item) => item.id === productId);
      const offer = candidate && sortedOffers(candidate).find((row) => row.in_stock && row.id > 0);
      if (!candidate || !offer) throw new Error('برای این کالا پیشنهاد خرده‌فروشیِ موجود پیدا نشد.');
      const guestToken = await ensureGuestCart();
      const created = await api<UserBuild>('/catalog/hookah-builder/builds', {
        method: 'POST', headers: guestToken ? { 'X-Guest-Token': guestToken } : {},
        body: JSON.stringify({
          title_fa: 'ست قلیان من',
          slots: [{ slot: slot.key, product_id: productId, offer_id: offer.id, qty: 1 }],
        }),
      });
      trackTasteBuilderEvent({ event: 'save' });
      if (created.guest_token) setGuestToken(created.guest_token);
      router.push('/hookah-builder/b/' + encodeURIComponent(created.share_code));
    } catch (startError) {
      setError(messageOf(startError));
    } finally {
      setBusy(false);
    }
  }

  async function openReadySets() {
    setPhase('ready');
    setLoadingSets(true);
    setError('');
    try {
      const result = await api<ReadySet[]>('/catalog/hookah-builder/ready-sets', { auth: false });
      setReadySets(Array.isArray(result) ? result : []);
    } catch (loadError) {
      setError(messageOf(loadError));
      setReadySets([]);
    } finally {
      setLoadingSets(false);
    }
  }

  async function forkBuild(shareCode: string) {
    setBusy(true);
    setError('');
    try {
      const guestToken = await ensureGuestCart();
      const forked = await api<UserBuild>('/catalog/hookah-builder/builds/' + encodeURIComponent(shareCode) + '/fork', {
        method: 'POST',
        headers: guestToken ? { 'X-Guest-Token': guestToken } : {},
        body: '{}',
      });
      trackTasteBuilderEvent({ event: 'save' });
      if (forked.guest_token) setGuestToken(forked.guest_token);
      router.push('/hookah-builder/b/' + encodeURIComponent(forked.share_code));
    } catch (forkError) {
      setError(messageOf(forkError));
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    if (!currentStage || phase !== 'editing' || !build?.can_edit) return;
    let cancelled = false;
    async function loadCandidates() {
      setLoadingCandidates(true);
      setCandidateError('');
      setCandidates([]);
      try {
        const endpoint = currentStage.kind === 'flavor_suggest'
          ? '/catalog/hookah-builder/flavor-candidates'
          : '/catalog/hookah-builder/candidates';
        const result = await api<{ candidates?: Candidate[] }>(endpoint, {
          method: 'POST', auth: false,
          body: JSON.stringify({
            slot: currentStage.key, current_build: stageItems.filter((item) => item.slot !== currentStage.key),
            only_compatible: currentStage.kind === 'product' ? compatibleOnly : false, limit: 100,
          }),
        });
        if (!cancelled) {
          const rows = Array.isArray(result.candidates) ? result.candidates : [];
          setCandidates(rows);
          const savedChoice = selected[currentStage.key];
          if (savedChoice?.product_id) {
            const refreshed = rows.find((candidate) => candidate.id === savedChoice.product_id);
            if (refreshed) setDetails((previous) => ({ ...previous, [currentStage.key]: refreshed }));
          }
        }
      } catch (loadError) {
        if (!cancelled) setCandidateError(messageOf(loadError));
      } finally {
        if (!cancelled) setLoadingCandidates(false);
      }
    }
    loadCandidates();
    return () => { cancelled = true; };
  }, [currentStage?.key, currentStage?.kind, phase, build?.can_edit, selectionJson, compatibleOnly]);

  useEffect(() => {
    if (!code || !build?.can_edit || !hydratedRef.current || payloadJson === lastSavedRef.current) return;
    const timer = window.setTimeout(async () => {
      setSaving('saving');
      try {
        const saved = await api<UserBuild>('/catalog/hookah-builder/builds/' + encodeURIComponent(code), {
          method: 'PATCH', headers: guestHeaders(), body: payloadJson,
        });
        lastSavedRef.current = payloadJson;
        setBuild(saved);
        setSaving('saved');
        if (savedPayloadEventRef.current !== payloadJson) {
          savedPayloadEventRef.current = payloadJson;
          trackTasteBuilderEvent({ event: 'save' });
        }
      } catch {
        setSaving('error');
      }
    }, 500);
    return () => window.clearTimeout(timer);
  }, [code, build?.can_edit, payloadJson]);

  useEffect(() => {
    if (phase !== 'editing' || !build?.can_edit) return;
    const normalItems = stageItems.map((item) => ({
      slot: item.slot, product_id: item.product_id, offer_id: item.offer_id ?? null, qty: item.qty || 1,
    }));
    if (!normalItems.length) {
      setShipments(0);
      return;
    }
    let cancelled = false;
    api<{ shipment_count?: number; vendors?: { vendor_id?: number }[] }>('/catalog/hookah-builder/vendor-plan', {
      method: 'POST', auth: false, body: JSON.stringify({ items: normalItems, mode: 'fewest_shipments' }),
    }).then((result) => {
      if (cancelled) return;
      const vendors = new Set((result.vendors || []).map((vendor) => vendor.vendor_id).filter((value): value is number => typeof value === 'number'));
      const tobacco = tobaccoStage ? selected[tobaccoStage.key] : undefined;
      if (tobacco?.offer_id && tobaccoStage) {
        const offer = details[tobaccoStage.key]?.offers.find((item) => item.id === tobacco.offer_id);
        if (offer) vendors.add(offer.vendor_id);
      }
      setShipments(vendors.size || result.shipment_count || 0);
    }).catch(() => { if (!cancelled) setShipments(null); });
    return () => { cancelled = true; };
  }, [phase, build?.can_edit, selectionJson, stageItems.length, tobaccoStage?.key]);

  const visibleCandidates = useMemo(() => {
    const query = search.trim().toLocaleLowerCase();
    if (!query) return candidates;
    return candidates.filter((candidate) => {
      const specs = currentStage?.kind === 'flavor_suggest'
        ? String(JSON.stringify(candidate.specs?.flavor ?? '') + ' ' + JSON.stringify(candidate.specs?.strength ?? ''))
        : '';
      return (candidate.name_fa + ' ' + specs).toLocaleLowerCase().includes(query);
    });
  }, [candidates, search, currentStage?.kind]);

  const emptyCandidatesMessage = search.trim()
    ? 'موردی با این جست‌وجو پیدا نشد.'
    : compatibleOnly && currentStage?.kind === 'product'
      ? 'با فیلتر سازگاری فعلی قطعه‌ای نیست. فیلتر را خاموش کنید تا همهٔ کالاها را ببینید.'
      : 'برای این مرحله کالای فعالی در فهرست ثبت نشده است.';

  const summary = useMemo(() => {
    let total = 0;
    let priced = 0;
    let count = 0;
    for (const item of selectedItems) {
      if (item.owned) continue;
      const detail = details[item.slot];
      if (!detail) continue;
      count += item.qty || 1;
      const offer = detail.offers?.find((row) => row.id === item.offer_id);
      const price = offer?.price_toman ?? detail.saved_price_toman;
      if (price != null) {
        total += price * (item.qty || 1);
        priced += item.qty || 1;
      }
    }
    return { total, priced, count };
  }, [selectionJson, details]);

  function choose(candidate: Candidate, offer: Offer) {
    if (!currentStage) return;
    const previousProductId = selected[currentStage.key]?.product_id;
    trackTasteBuilderEvent({
      event: previousProductId && previousProductId !== candidate.id ? 'substitute' : 'pick',
      slot_key: currentStage.key,
    });
    setSelected((previous) => ({
      ...previous,
      [currentStage.key]: { slot: currentStage.key, product_id: candidate.id, offer_id: offer.id, qty: 1 },
    }));
    setDetails((previous) => ({ ...previous, [currentStage.key]: candidate }));
    setCartResult(null);
  }

  function toggleOwned(stage: Stage) {
    setSelected((previous) => {
      const next = { ...previous };
      if (next[stage.key]?.owned) delete next[stage.key];
      else next[stage.key] = { slot: stage.key, owned: true };
      return next;
    });
    setCartResult(null);
  }

  function removeSelection(stageKey: string) {
    setSelected((previous) => {
      const next = { ...previous };
      delete next[stageKey];
      return next;
    });
    setCartResult(null);
  }

  async function shareBuild() {
    if (!code || !build) return;
    setBusy(true);
    setError('');
    try {
      const saved = await api<UserBuild>('/catalog/hookah-builder/builds/' + encodeURIComponent(code), {
        method: 'PATCH', headers: guestHeaders(), body: payloadJson,
      });
      lastSavedRef.current = payloadJson;
      setBuild(saved);
      const updated = await api<UserBuild>('/catalog/hookah-builder/builds/' + encodeURIComponent(code) + '/share', {
        method: 'PATCH', headers: guestHeaders(), body: JSON.stringify({ is_public: !saved.is_public }),
      });
      setBuild(updated);
      if (updated.is_public) {
        trackTasteBuilderEvent({ event: 'share_open' });
        const url = window.location.origin + updated.share_path;
        try {
          await navigator.clipboard.writeText(url);
          setShareMessage('پیوند عمومی کپی شد.');
        } catch {
          setShareMessage(url);
        }
      } else {
        setShareMessage('پیوند عمومی غیرفعال شد.');
      }
    } catch (shareError) {
      setError(messageOf(shareError));
    } finally {
      setBusy(false);
    }
  }

  async function addAll() {
    trackTasteBuilderEvent({ event: 'add_all' });
    setBusy(true);
    setError('');
    setCartResult(null);
    try {
      const authToken = await ensureAccessToken();
      if (!authToken && !getGuestToken()) await ensureGuestCart();
      const items = selectedItems.filter((item) => !item.owned && item.product_id);
      const results: CartResult['results'] = [];
      for (const item of items) {
        try {
          const body = JSON.stringify({ product_id: item.product_id, offer_id: item.offer_id ?? null, qty: item.qty || 1 });
          if (authToken) {
            await api('/orders/cart/items', { method: 'POST', body });
          } else {
            await api('/orders/guest/cart/items', { method: 'POST', auth: false, headers: guestHeaders(), body });
          }
          results.push({ slot: item.slot, ok: true });
        } catch (addError) {
          results.push({ slot: item.slot, ok: false, detail: messageOf(addError) });
        }
      }
      setCartResult({
        added_count: results.filter((item) => item.ok).length,
        failed_count: results.filter((item) => !item.ok).length,
        results,
      });
    } finally {
      setBusy(false);
    }
  }

  const stageSummary = flow.flatMap((stage) => {
    const item = selected[stage.key];
    if (!item) return [];
    const detail = details[stage.key];
    const offer = detail?.offers.find((row) => row.id === item.offer_id);
    const product = item.product_id ? {
      id: item.product_id,
      name_fa: detail?.name_fa || 'کالای انتخاب‌شده',
      slug: detail?.slug,
    } : null;
    return [{
      slot: stage.key,
      slot_label_fa: stage.label_fa,
      product_id: item.product_id ?? null,
      offer_id: item.offer_id ?? null,
      qty: item.qty || 1,
      is_owned: item.owned === true,
      product,
      price_toman: offer?.price_toman ?? detail?.saved_price_toman ?? null,
      in_stock: offer?.in_stock ?? detail?.saved_in_stock,
    } as BuildSlotOut];
  });

  if (loading) return <main className="hb-page"><p role="status">در حال بارگذاری ست‌ساز…</p></main>;
  if (error && !build && phase === 'editing') return <main className="hb-page"><h1>ست‌ساز قلیان</h1><p className="hb-error" role="alert">{error}</p><Link className="btn sm" href="/hookah-builder">بازگشت به ست‌ساز</Link></main>;

  if (phase === 'start') {
    return (
      <main className="hb-page">
        <header className="hb-heading">
          <p className="hb-eyebrow">ست‌ساز قلیان</p><h1>ست قلیان مناسب خودتان را بسازید</h1>
          <p>قطعات از پیشنهادهای واقعی فروشگاه انتخاب می‌شوند؛ قیمت و موجودی بر پایهٔ فروش خرده‌فروشی است.</p>
        </header>
        {suggestedFlavor && <section className="hb-flavor-prefill card" aria-label="طعم پیشنهادی آزمون">
          <strong>طعم پیشنهادی آزمون: {suggestedFlavorLabel || suggestedFlavor}</strong>
          <p>در مرحلهٔ تنباکو، گزینه‌های نزدیک به این طعم در اولویت نمایش قرار می‌گیرند.</p>
          <button type="button" className="btn" disabled={busy} onClick={() => startBuild('scratch', suggestedFlavor, suggestedFlavorLabel)}>شروع ست‌ساز با این طعم</button>
        </section>}
        {suggestedProductId && <section className="hb-flavor-prefill card" aria-label="تکمیل ست با این کالا">
          <strong>این کالا را در ست قلیان به کار ببرید</strong>
          <p>کالا و پیشنهاد فروش موجود دوباره از کاتالوگ بررسی می‌شوند؛ هیچ ستّی تا انتخاب شما ساخته نمی‌شود.</p>
          <button type="button" className="btn" disabled={busy || !stages.length} onClick={() => void startWithProduct()}>شروع ست با این کالا</button>
        </section>}
        <section className="hb-start-grid" aria-label="روش شروع">
          <button type="button" className="hb-start-card" disabled={busy} onClick={() => startBuild('scratch')}><strong>از صفر شروع می‌کنم</strong><span>قطعات را مرحله‌به‌مرحله انتخاب کنید.</span></button>
          <button type="button" className="hb-start-card" disabled={busy} onClick={() => startBuild('complete')}><strong>قلیان کامل دارم</strong><span>قطعاتی را که دارید علامت بزنید و بقیه را پیدا کنید.</span></button>
          <button type="button" className="hb-start-card" disabled={busy} onClick={openReadySets}><strong>از یک ست آماده شروع می‌کنم</strong><span>ست واقعی را فورک کنید و مطابق نیازتان تغییر دهید.</span></button>
          <button type="button" className="hb-start-card" disabled={busy} onClick={() => startBuild('parts')}><strong>قلیان دارم و یک قطعه می‌خواهم</strong><span>قطعهٔ موردنیاز را انتخاب کنید؛ بقیه را می‌توانید «دارم» بزنید.</span></button>
        </section>
        {busy && <p role="status">در حال آماده‌سازی…</p>}
        {error && <p className="hb-error" role="alert">{error}</p>}
      </main>
    );
  }

  if (phase === 'ready') {
    return (
      <main className="hb-page">
        <div className="hb-topline"><button type="button" className="btn sm" onClick={() => setPhase('start')}>بازگشت</button></div>
        <header className="hb-heading"><h1>شروع از ست آماده</h1><p>ست موردنظر را انتخاب کنید تا یک نسخهٔ جداگانه برایتان ساخته شود.</p></header>
        {loadingSets && <p role="status">در حال دریافت ست‌های آماده…</p>}
        {error && <p className="hb-error" role="alert">{error}</p>}
        {!loadingSets && !readySets.length && !error && <p className="hb-empty">فعلاً ست آماده‌ای برای انتخاب وجود ندارد.</p>}
        <div className="hb-start-grid">{readySets.map((readySet) => (
          <article key={readySet.id} className="hb-ready-card">
            <h2>{readySet.title_fa}</h2>
            <p>{readySet.slots.length.toLocaleString('fa-IR')} قطعه · {formatToman(readySet.price_snapshot_toman)} {t.shop.toman}</p>
            <ul>{readySet.slots.map((item, index) => <li key={item.slot + '-' + index}>{item.slot_label_fa}: {item.product?.name_fa || 'محصول'}</li>)}</ul>
            <button type="button" className="btn sm" disabled={busy} onClick={() => forkBuild(readySet.share_code).catch((e) => setError(messageOf(e)))}>فورک و ویرایش</button>
          </article>
        ))}</div>
      </main>
    );
  }

  if (!build) return <main className="hb-page"><p className="hb-error" role="alert">ست پیدا نشد.</p></main>;
  if (!build.can_edit) {
    return (
      <main className="hb-page">
        <header className="hb-heading"><p className="hb-eyebrow">ست قلیان</p><h1>{build.title_fa}</h1><p>این پیوند برای مشاهده است. برای تغییر، نسخهٔ خودتان را بسازید.</p></header>
        <BuildSummary slots={build.slots} stages={stages} readOnly />
        <button type="button" className="btn" disabled={busy} onClick={() => forkBuild(build.share_code)}>ساخت نسخهٔ خودم</button>
        {error && <p className="hb-error" role="alert">{error}</p>}
      </main>
    );
  }

  const currentSelection = currentStage ? selected[currentStage.key] : undefined;
  const owned = currentSelection?.owned === true;
  const selectedProduct = currentStage ? details[currentStage.key] : undefined;
  const selectedOffers = selectedProduct ? sortedOffers(selectedProduct) : [];
  const outOfStock = Boolean(currentSelection && !currentSelection.owned && (
    selectedProduct?.saved_in_stock === false || (selectedProduct?.saved_in_stock !== true && !selectedOffers.some((offer) => offer.in_stock))
  ));
  const alternatives = outOfStock ? candidates.filter((candidate) => candidate.id !== currentSelection?.product_id && candidate.offers?.some((offer) => offer.in_stock)).slice(0, 3) : [];

  return (
    <main className="hb-page hb-editor">
      <header className="hb-heading hb-editor-heading">
        <p className="hb-eyebrow">ست‌ساز قلیان</p><h1>ست قلیان شما</h1>
        <label className="hb-title-field">نام ست<input className="input" value={title} maxLength={255} onChange={(event) => setTitle(event.target.value)} /></label>
        <div className="hb-status" aria-live="polite">
          {saving === 'saving' ? 'در حال ذخیره…' : saving === 'error' ? 'ذخیره انجام نشد؛ با تغییر بعدی دوباره تلاش می‌کنیم.' : saving === 'saved' ? 'ذخیره شد' : 'ذخیرهٔ خودکار فعال است'}
          {build.is_public && <span> · پیوند عمومی فعال{build.status === 'pending' ? '؛ این ست ممکن است ناقص باشد' : ''}</span>}
        </div>
      </header>

      <div className="hb-layout">
        <section className="hb-stage-panel" aria-label="انتخاب قطعات">
          {flow.length === 0 && <p className="hb-empty">برای این ست‌ساز هنوز مرحله‌ای از تنظیمات فروشگاه فعال نشده است.</p>}
          {currentStage && <>
            <div className="hb-progress"><span>مرحلهٔ {(step + 1).toLocaleString('fa-IR')} از {flow.length.toLocaleString('fa-IR')}</span><strong>{currentStage.label_fa}</strong></div>
            <h2>{currentStage.kind === 'flavor_suggest' ? 'تنباکو (اختیاری)' : currentStage.label_fa}</h2>
            <p className="muted">{currentStage.kind === 'flavor_suggest' ? 'پیشنهاد تنباکو مستقل از سازگاری قطعات است؛ می‌توانید این مرحله را رد کنید.' : 'فهرست از کالاهای فعال و اطلاعات واقعی فروشگاه می‌آید.'}</p>
            <label className="hb-search">جست‌وجو در {currentStage.label_fa}<input className="input" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="نام یا طعم/قدرت درج‌شده" /></label>
            {currentStage.kind === 'product' && <label className="hb-compatible-toggle"><input type="checkbox" checked={compatibleOnly} onChange={(event) => setCompatibleOnly(event.target.checked)} /> فقط قطعات سازگار را نشان بده</label>}
            {currentStage.kind === 'product' && <button type="button" className="btn sm hb-owned-toggle" aria-pressed={owned} onClick={() => toggleOwned(currentStage)}>{owned ? 'این قطعه را ندارم؛ کالاها را نشان بده' : 'من این قطعه را دارم'}</button>}
            {owned && <p className="hb-owned-note">این قطعه به سبد خرید افزوده نمی‌شود و در پیوند ذخیره‌شده به‌عنوان قطعهٔ موجود نشان داده می‌شود.</p>}
            {candidateError && <p className="hb-error" role="alert">{candidateError}</p>}
            {loadingCandidates && !owned && <p role="status">در حال دریافت پیشنهادها…</p>}
            {!owned && !loadingCandidates && !candidateError && !visibleCandidates.length && <p className="hb-empty">{emptyCandidatesMessage}</p>}
            {!owned && <div className="hb-candidates">{visibleCandidates.map((candidate) => {
              const offers = sortedOffers(candidate);
              const stockOffers = offers.filter((offer) => offer.in_stock);
              const selectedThis = currentSelection?.product_id === candidate.id;
              return (
                <article key={candidate.id} className={'hb-candidate' + (selectedThis ? ' is-selected' : '')}>
                  <div className="hb-candidate-head">
                    <div><h3>{candidate.name_fa}</h3>
                      {currentStage.kind === 'flavor_suggest' && <p className="hb-specs">
                        {candidate.specs?.flavor != null && <span>طعم: {Array.isArray(candidate.specs.flavor) ? candidate.specs.flavor.join('، ') : String(candidate.specs.flavor)}</span>}
                        {candidate.specs?.strength != null && <span>قدرت: {String(candidate.specs.strength)}</span>}
                      </p>}
                      {currentStage.kind === 'product' && !compatibleOnly && candidateReason(candidate) && <p className="hb-warning">{candidateReason(candidate)}</p>}
                    </div>
                    {candidate.slug && <Link href={productHref(candidate)} className="hb-product-link">جزئیات</Link>}
                  </div>
                  {stockOffers.length > 0 ? <div className="hb-offers">{stockOffers.map((offer) => (
                    <button type="button" key={offer.id} className="btn sm hb-offer" onClick={() => choose(candidate, offer)}>
                      {(offer.vendor_name_fa || 'فروشنده') + ' · ' + (offer.price_toman == null ? 'قیمت درج نشده' : formatToman(offer.price_toman) + ' ' + t.shop.toman)}
                      {selectedThis && currentSelection?.offer_id === offer.id ? ' · انتخاب‌شده' : ''}
                    </button>
                  ))}</div> : <div className="hb-unavailable"><span>فعلاً پیشنهاد قابل خرید ندارد.</span><NotifyMe productId={candidate.id} compact /></div>}
                </article>
              );
            })}</div>}
            {outOfStock && <section className="hb-alternatives" aria-label="جایگزین‌های موجود">
              <h3>جایگزین‌های موجود</h3>{selectedProduct && <NotifyMe productId={selectedProduct.id} compact />}
              {alternatives.map((candidate) => {
                const offer = sortedOffers(candidate).find((row) => row.in_stock);
                return offer ? <button type="button" key={candidate.id} className="btn sm" onClick={() => choose(candidate, offer)}>{candidate.name_fa + ' · ' + formatToman(offer.price_toman || 0) + ' ' + t.shop.toman}</button> : null;
              })}
            </section>}
            <div className="hb-step-actions">
              <button type="button" className="btn sm" disabled={step === 0} onClick={() => setStep((value) => Math.max(0, value - 1))}>مرحلهٔ قبل</button>
              {currentStage.is_optional && <button type="button" className="btn sm hb-skip" onClick={() => setStep((value) => Math.min(flow.length - 1, value + 1))}>رد کردن</button>}
              <button type="button" className="btn" disabled={step >= flow.length - 1} onClick={() => setStep((value) => Math.min(flow.length - 1, value + 1))}>
                {step < flow.length - 1 ? 'بعدی: ' + flow[step + 1]?.label_fa : 'پایان مرحله‌ها'}
              </button>
            </div>
          </>}
        </section>

        <aside className="hb-summary-panel" aria-label="ست شما">
          <h2>ست شما</h2>
          <BuildSummary slots={stageSummary} stages={stages} details={details} onRemove={removeSelection} />
          <div className="hb-summary-total">
            <span>{summary.count.toLocaleString('fa-IR')} قلم</span>
            <strong>{summary.priced === summary.count && summary.count > 0 ? formatToman(summary.total) + ' ' + t.shop.toman : 'جمع قیمت کامل نیست'}</strong>
            <span>{shipments == null ? 'تعداد مرسوله نامشخص' : shipments.toLocaleString('fa-IR') + ' مرسوله'}</span>
          </div>
          <div className="hb-share-actions">
            <button type="button" className="btn sm" disabled={busy} onClick={() => shareBuild().catch((e) => setError(messageOf(e)))}>{build.is_public ? 'غیرفعال‌کردن پیوند عمومی' : 'ساخت پیوند اشتراک'}</button>
            {shareMessage && <p className="hb-share-message" role="status">{shareMessage}</p>}
          </div>
          {cartResult && <CartResults result={cartResult} stages={stages} />}
          {error && <p className="hb-error" role="alert">{error}</p>}
        </aside>
      </div>

      <div className="hb-mobile-summary" aria-label="خلاصهٔ خرید">
        <span>{summary.count.toLocaleString('fa-IR')} قلم</span>
        <strong>{summary.priced === summary.count && summary.count > 0 ? formatToman(summary.total) + ' ' + t.shop.toman : 'جمع ناقص'}</strong>
        <span>{shipments == null ? '—' : shipments.toLocaleString('fa-IR') + ' مرسوله'}</span>
        <button type="button" className="btn sm" disabled={busy || summary.count === 0} onClick={() => addAll().catch((e) => setError(messageOf(e)))}>{busy ? 'در حال افزودن…' : 'افزودن همه'}</button>
      </div>
      <button type="button" className="btn hb-desktop-add" disabled={busy || summary.count === 0} onClick={() => addAll().catch((e) => setError(messageOf(e)))}>{busy ? 'در حال افزودن…' : 'افزودن همه به سبد'}</button>
    </main>
  );
}

function BuildSummary({ slots, stages, details, readOnly = false, onRemove }: {
  slots: BuildSlotOut[]; stages: Stage[]; details?: Record<string, Candidate>;
  readOnly?: boolean; onRemove?: (key: string) => void;
}) {
  const displaySlots = slots.filter((item) => item.is_owned || item.product_id);
  if (!displaySlots.length) return <p className="hb-empty">هنوز قطعه‌ای انتخاب نشده است.</p>;
  return <ul className="hb-summary-list">{displaySlots.map((item, index) => {
    const name = item.is_owned ? 'این قطعه را دارم' : item.product?.name_fa || details?.[item.slot]?.name_fa || 'کالای انتخاب‌شده';
    const price = item.price_toman ?? details?.[item.slot]?.offers.find((offer) => offer.id === item.offer_id)?.price_toman ?? details?.[item.slot]?.saved_price_toman;
    return <li key={item.slot + '-' + index}>
      <div><strong>{item.slot_label_fa || stages.find((stage) => stage.key === item.slot)?.label_fa || item.slot}</strong><span>{name}{!item.is_owned && item.qty > 1 ? ' × ' + item.qty.toLocaleString('fa-IR') : ''}</span></div>
      <div className="hb-summary-line">
        {item.is_owned ? <span className="muted">موجود</span> : <span>{price == null ? 'قیمت درج نشده' : formatToman(price * (item.qty || 1)) + ' ' + t.shop.toman}</span>}
        {!readOnly && onRemove && <button type="button" className="hb-remove" onClick={() => onRemove(item.slot)}>حذف</button>}
      </div>
    </li>;
  })}</ul>;
}

function CartResults({ result, stages }: { result: CartResult; stages: Stage[] }) {
  return <section className="hb-cart-results" aria-live="polite">
    <h3>نتیجهٔ افزودن به سبد</h3>
    <p>{result.added_count.toLocaleString('fa-IR')} قلم افزوده شد؛ {result.failed_count.toLocaleString('fa-IR')} قلم ناموفق بود.</p>
    <ul>{result.results.map((item, index) => <li key={item.slot + '-' + index}>
      <span>{stages.find((stage) => stage.key === item.slot)?.label_fa || item.slot}</span>
      <strong className={item.ok ? 'hb-success' : 'hb-error'}>{item.ok ? 'افزوده شد' : String(item.detail || 'افزوده نشد')}</strong>
    </li>)}</ul>
  </section>;
}
