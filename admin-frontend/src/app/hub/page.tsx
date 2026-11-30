'use client';
import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { formatJalali } from '@/lib/i18n';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import { Skeleton } from '@/components/ui/Skeleton';
import { LIABILITY_FA, type AdminReturn, type Board, type Brief } from '@/lib/hub';

const TABS = [
  ['collect', 'جمع‌آوری از فروشنده'], ['receive', 'دریافت در انبار'], ['warehouse', 'انبار فروشگاه'],
  ['ship', 'ارسال یکجا'], ['shipments', 'مرسوله‌ها'], ['returns', 'مرجوعی‌ها'],
] as const;
type Tab = typeof TABS[number][0];
const fa = (n: number) => n.toLocaleString('fa-IR');
const toman = (n: number) => `${fa(n || 0)} تومان`;
const tomorrow = () => new Date(Date.now() + 86400000).toISOString().slice(0, 10);

function SlaChip({ b }: { b: Brief }) {
  if (!b.sla) return null;
  return <span className={`rv-pill ${b.sla.breached ? 'rejected' : 'submitted'}`}>{b.sla.breached ? 'دیرکرد: ' : ''}{b.sla.label_fa} — {formatJalali(b.sla.due_at)}</span>;
}
function Items({ b }: { b: Brief }) {
  return <span className="muted">{(b.items || []).map((i) => `${i.name_fa} × ${fa(i.qty)}`).join('، ')}</span>;
}

/** Phase 2b ops hub: collect from vendors (platform_fulfilment), receive and check at the hub, pack the
 *  store's own stock (platform_warehouse), consolidate per customer order and ship one parcel; returns queue. */
export default function HubPage() {
  const { ready } = useRequireAdmin();
  const [tab, setTab] = useState<Tab>('collect');
  useEffect(() => {
    function syncTab() {
      const match = TABS.find(([key]) => '#' + key === window.location.hash);
      if (match) setTab(match[0]);
    }
    syncTab();
    window.addEventListener('hashchange', syncTab);
    return () => window.removeEventListener('hashchange', syncTab);
  }, []);
  const [b, setB] = useState<Board | null>(null);
  const [rets, setRets] = useState<AdminReturn[] | null>(null);
  const [err, setErr] = useState('');
  const [ok, setOk] = useState('');
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState<Record<string, string>>({});
  const f = (k: string) => form[k] || '';
  const setF = (k: string, v: string) => setForm((x) => ({ ...x, [k]: v }));

  const load = useCallback(() => {
    api<Board>('/orders/admin/hub/board').then(setB).catch((e) => setErr(String(e.message || e)));
    api<{ items: AdminReturn[] }>('/orders/admin/returns?status=open').then((r) => setRets(r.items)).catch(() => setRets([]));
  }, []);
  useEffect(() => { if (ready) load(); }, [ready, load]);

  async function run(path: string, body: unknown, done: string) {
    setBusy(true); setErr(''); setOk('');
    try { await api(path, { method: 'POST', body: JSON.stringify(body) }); setOk(done); load(); }
    catch (e: any) { setErr(String(e.message || e)); } finally { setBusy(false); }
  }

  if (!ready) return null;
  const c = b?.counts;
  const badge: Record<Tab, number> = { collect: c?.awaiting || 0, receive: c?.receiving || 0, warehouse: c?.warehouse || 0, ship: c?.ready_to_ship || 0, shipments: 0, returns: rets?.length || 0 };
  return (
    <div className="stack rv">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1 style={{ margin: 0 }}>مرکز ارسال و مرجوعی</h1>
        <button type="button" className="btn secondary sm" onClick={load}>به‌روزرسانی</button>
      </div>
      {c?.sla_breached ? <div className="card rv-alert" role="status">{fa(c.sla_breached)} زیرسفارش از مهلت گذشته است.</div> : null}
      <div className="row rv-filters admin-tabs" role="tablist" aria-label="بخش‌ها">
        {TABS.map(([k, l]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} className={`chip ${tab === k ? 'active' : ''}`} onClick={() => setTab(k)}>
            {l}{badge[k] ? ` (${fa(badge[k])})` : ''}
          </button>
        ))}
      </div>
      {err && <div className="card" role="alert" style={{ color: 'var(--color-danger)' }}>{err}</div>}
      {ok && <div className="card" role="status">{ok}</div>}
      {!b ? <Skeleton style={{ height: 220 }} /> : (
        <>
          {tab === 'collect' && (
            <div className="stack">
              <p className="muted" style={{ margin: 0 }}>زیرسفارش‌های «ارسال یکجا توسط فروشگاه»: تا تحویل به مأمور، مسئولیت با فروشنده است.</p>
              {!b.awaiting_collection.length && <div className="card muted">موردی در انتظار جمع‌آوری نیست.</div>}
              {b.awaiting_collection.map((g) => {
                const readyIds = g.suborders.filter((s) => ['awaiting_collection', 'handover_failed'].includes(s.status) && !s.in_collection).map((s) => s.id);
                return (
                  <section key={g.vendor_id} className="card rv-sec">
                    <div className="rv-sec-head"><h2>{g.vendor_name_fa || `فروشنده ${fa(g.vendor_id)}`}</h2></div>
                    <ul className="rv-list">
                      {g.suborders.map((s) => (
                        <li key={s.id} className="rv-lic">
                          <div className="row" style={{ justifyContent: 'space-between' }}>
                            <span>#{fa(s.id)} — سفارش <Link href={`/orders/${s.order_id}`}>#{fa(s.order_id)}</Link></span>
                            <span className={`rv-pill ${s.status === 'handover_failed' ? 'rejected' : s.status === 'awaiting_collection' ? 'needs_changes' : ''}`}>{s.status_fa}</span>
                          </div>
                          <Items b={s} />
                          <div className="row"><SlaChip b={s} />{s.in_collection ? <span className="rv-pill approved">در برنامهٔ جمع‌آوری</span> : null}</div>
                        </li>
                      ))}
                    </ul>
                    {readyIds.length ? (
                      <div className="rv-grid">
                        <div><label className="label" htmlFor={`d-${g.vendor_id}`}>تاریخ جمع‌آوری</label>
                          <input id={`d-${g.vendor_id}`} className="input" type="date" dir="ltr" value={f(`d${g.vendor_id}`) || tomorrow()} onChange={(e) => setF(`d${g.vendor_id}`, e.target.value)} /></div>
                        <div><label className="label" htmlFor={`c-${g.vendor_id}`}>مأمور / پیک</label>
                          <input id={`c-${g.vendor_id}`} className="input" value={f(`c${g.vendor_id}`)} onChange={(e) => setF(`c${g.vendor_id}`, e.target.value)} /></div>
                        <div style={{ alignSelf: 'end' }}>
                          <button type="button" className="btn" disabled={busy} onClick={() => run('/orders/admin/hub/collections',
                            { vendor_id: g.vendor_id, vendor_order_ids: readyIds, scheduled_for: f(`d${g.vendor_id}`) || tomorrow(), courier: f(`c${g.vendor_id}`) },
                            'برنامهٔ جمع‌آوری ثبت شد و به فروشنده اعلام می‌شود')}>برنامه‌ریزی جمع‌آوری ({fa(readyIds.length)})</button>
                        </div>
                      </div>
                    ) : <p className="muted" style={{ margin: 0 }}>منتظر آماده‌شدن کالا توسط فروشنده.</p>}
                  </section>
                );
              })}
              <h2 style={{ margin: 0, fontSize: '1.1rem' }}>برنامه‌های جمع‌آوری</h2>
              {b.collections.filter((x) => x.status === 'planned').map((col) => (
                <section key={col.id} className="card rv-sec">
                  <div className="rv-sec-head"><h2>جمع‌آوری #{fa(col.id)} — {col.vendor_name_fa}</h2><span className="rv-pill submitted">{col.scheduled_for ? formatJalali(col.scheduled_for) : ''}</span></div>
                  {col.courier ? <div className="muted">مأمور: {col.courier}</div> : null}
                  <ul className="rv-list">{col.items.map((i) => (
                    <li key={i.vendor_order_id} className="row" style={{ justifyContent: 'space-between' }}>
                      <span>زیرسفارش #{fa(i.vendor_order_id)}</span>
                      <label className="row" style={{ gap: 6, minHeight: 44 }}>
                        <input type="checkbox" checked={f(`fail${col.id}-${i.vendor_order_id}`) === '1'} onChange={(e) => setF(`fail${col.id}-${i.vendor_order_id}`, e.target.checked ? '1' : '')} /> تحویل نشد
                      </label>
                    </li>))}</ul>
                  {col.items.some((i) => f(`fail${col.id}-${i.vendor_order_id}`) === '1') ? (
                    <div><label className="label" htmlFor={`fn-${col.id}`}>دلیل عدم تحویل (الزامی)</label>
                      <input id={`fn-${col.id}`} className="input" value={f(`fn${col.id}`)} onChange={(e) => setF(`fn${col.id}`, e.target.value)} /></div>
                  ) : null}
                  <div className="rv-decide">
                    <button type="button" className="btn" disabled={busy} onClick={() => run(`/orders/admin/hub/collections/${col.id}/picked-up`, {
                      failed: col.items.filter((i) => f(`fail${col.id}-${i.vendor_order_id}`) === '1').map((i) => ({ vendor_order_id: i.vendor_order_id, note: f(`fn${col.id}`) })),
                    }, 'نتیجهٔ جمع‌آوری ثبت شد')}>ثبت تحویل گرفتن</button>
                    <button type="button" className="btn secondary" disabled={busy} onClick={() => run(`/orders/admin/hub/collections/${col.id}/cancel`, {}, 'برنامه لغو شد')}>لغو برنامه</button>
                  </div>
                </section>
              ))}
            </div>
          )}
          {tab === 'receive' && (
            <div className="stack">
              <p className="muted" style={{ margin: 0 }}>کالای جمع‌آوری‌شده را در انبار بررسی کنید (اصالت، سلامت، تعداد). از این مرحله مسئولیت با فروشگاه است.</p>
              {!b.receiving.length && <div className="card muted">کالایی در انتظار دریافت نیست.</div>}
              {b.receiving.map((s) => (
                <section key={s.id} className="card rv-sec">
                  <div className="rv-sec-head"><h2>#{fa(s.id)} — {s.vendor_name_fa}</h2><span className="rv-pill">{s.status_fa}</span></div>
                  <Items b={s} />
                  <div><label className="label" htmlFor={`rn-${s.id}`}>یادداشت بررسی (برای رد الزامی)</label>
                    <input id={`rn-${s.id}`} className="input" value={f(`rn${s.id}`)} onChange={(e) => setF(`rn${s.id}`, e.target.value)} /></div>
                  <div className="rv-decide">
                    <button type="button" className="btn" disabled={busy} onClick={() => run(`/orders/admin/hub/receive/${s.id}`, { result: 'at_hub', note: f(`rn${s.id}`) }, 'در انبار ثبت شد')}>سالم — ورود به انبار</button>
                    <button type="button" className="btn danger" disabled={busy} onClick={() => run(`/orders/admin/hub/receive/${s.id}`, { result: 'hub_rejected', note: f(`rn${s.id}`) }, 'رد شد؛ به فروشنده اعلام می‌شود')}>رد (ایراد / مغایرت)</button>
                  </div>
                </section>
              ))}
            </div>
          )}
          {tab === 'warehouse' && (
            <div className="stack">
              <p className="muted" style={{ margin: 0 }}>سفارش‌های کالای خود فروشگاه (ارسال از انبار فروشگاه).</p>
              {!b.warehouse.length && <div className="card muted">موردی برای آماده‌سازی نیست.</div>}
              {b.warehouse.map((s) => {
                const next = s.status === 'new' || s.status === 'pending' ? [['accepted', 'پذیرش']] : s.status === 'accepted' ? [['preparing', 'آماده‌سازی'], ['packed', 'بسته‌بندی شد']] : [['packed', 'بسته‌بندی شد']];
                return (
                  <section key={s.id} className="card rv-sec">
                    <div className="rv-sec-head"><h2>#{fa(s.id)} — سفارش <Link href={`/orders/${s.order_id}`}>#{fa(s.order_id)}</Link></h2><span className="rv-pill">{s.status_fa}</span></div>
                    <Items b={s} /><SlaChip b={s} />
                    <div className="rv-decide">{next.map(([st, l]) => (
                      <button key={st} type="button" className="btn" disabled={busy} onClick={() => run(`/orders/admin/hub/suborders/${s.id}/status`, { status: st }, `«${l}» ثبت شد`)}>{l}</button>
                    ))}</div>
                  </section>
                );
              })}
            </div>
          )}
          {tab === 'ship' && (
            <div className="stack">
              <p className="muted" style={{ margin: 0 }}>اقلام فروشگاهی هر سفارش در یک بسته ارسال می‌شوند. ارسال ناقص فقط پس از {fa(b.consolidation[0]?.max_wait_hours || 0)} ساعت انتظار ممکن است.</p>
              {!b.consolidation.length && <div className="card muted">سفارشی در انتظار ارسال نیست.</div>}
              {b.consolidation.map((o) => (
                <section key={o.order_id} className="card rv-sec">
                  <div className="rv-sec-head"><h2>سفارش <Link href={`/orders/${o.order_id}`}>#{fa(o.order_id)}</Link></h2>
                    <span className={`rv-pill ${o.ready ? 'approved' : 'needs_changes'}`}>{o.ready ? 'همه آماده' : `در انتظار بقیه (${fa(o.hours_waited)} ساعت)`}</span></div>
                  {o.address ? <div className="muted">{o.address}</div> : null}
                  <ul className="rv-list">{o.suborders.map((s) => <li key={s.id}>#{fa(s.id)} {s.vendor_name_fa} — <span className="rv-pill">{s.status_fa}</span> <Items b={s} /></li>)}</ul>
                  <div className="rv-decide">
                    <button type="button" className="btn" disabled={busy || !(o.ready || o.partial_allowed)} onClick={() => run('/orders/admin/hub/shipments', { order_id: o.order_id, partial: !o.ready }, 'مرسوله ساخته شد')}>{o.ready ? 'ساخت مرسوله' : 'ارسال ناقص'}</button>
                  </div>
                </section>
              ))}
            </div>
          )}
          {tab === 'shipments' && (
            <div className="stack">
              {!b.shipments.length && <div className="card muted">هنوز مرسوله‌ای ساخته نشده است.</div>}
              {b.shipments.map((s) => (
                <section key={s.id} className="card rv-sec">
                  <div className="rv-sec-head"><h2>مرسوله #{fa(s.id)} — سفارش <Link href={`/orders/${s.order_id}`}>#{fa(s.order_id)}</Link></h2>
                    <span className={`rv-pill ${s.status === 'delivered' ? 'approved' : s.status === 'failed' ? 'rejected' : 'submitted'}`}>{s.status_fa}</span>{s.partial ? <span className="rv-pill needs_changes">ناقص</span> : null}</div>
                  {s.tracking_code ? <div>کد رهگیری{s.carrier_fa ? ` (${s.carrier_fa})` : ''}: <span dir="ltr">{s.tracking_code}</span></div> : null}
                  {s.shipping_toman ? <div className="muted">هزینهٔ ارسال: {toman(s.shipping_toman)}</div> : null}
                  {s.status === 'packed' && (
                    <div className="rv-grid">
                      <div><label className="label" htmlFor={`car-${s.id}`}>شرکت حمل</label>
                        {b.carriers.length ? (
                          <select id={`car-${s.id}`} className="input" value={f(`car${s.id}`)} onChange={(e) => setF(`car${s.id}`, e.target.value)}>
                            <option value="">انتخاب کنید</option>{b.carriers.map((x) => <option key={x.code} value={x.code}>{x.label_fa}</option>)}
                          </select>
                        ) : <input id={`car-${s.id}`} className="input" value={f(`car${s.id}`)} onChange={(e) => setF(`car${s.id}`, e.target.value)} />}</div>
                      <div><label className="label" htmlFor={`tc-${s.id}`}>کد رهگیری</label>
                        <input id={`tc-${s.id}`} className="input" dir="ltr" value={f(`tc${s.id}`)} onChange={(e) => setF(`tc${s.id}`, e.target.value)} /></div>
                      <div style={{ alignSelf: 'end' }}><button type="button" className="btn" disabled={busy || f(`tc${s.id}`).trim().length < 3}
                        onClick={() => run(`/orders/admin/hub/shipments/${s.id}/ship`, { carrier: f(`car${s.id}`), tracking_code: f(`tc${s.id}`).trim() }, 'ارسال ثبت شد')}>ثبت ارسال</button></div>
                    </div>
                  )}
                  {s.status === 'shipped' && (
                    <div className="rv-decide">
                      <button type="button" className="btn" disabled={busy} onClick={() => run(`/orders/admin/hub/shipments/${s.id}/deliver`, {}, 'تحویل ثبت شد')}>تحویل شد</button>
                      <input aria-label="دلیل ناموفق" className="input" style={{ flex: '1 1 180px' }} placeholder="دلیل ناموفق" value={f(`fl${s.id}`)} onChange={(e) => setF(`fl${s.id}`, e.target.value)} />
                      <button type="button" className="btn danger" disabled={busy || f(`fl${s.id}`).trim().length < 2} onClick={() => run(`/orders/admin/hub/shipments/${s.id}/fail`, { note: f(`fl${s.id}`) }, 'ناموفق ثبت شد')}>ناموفق</button>
                    </div>
                  )}
                </section>
              ))}
            </div>
          )}
          {tab === 'returns' && (
            <div className="stack">
              <p className="muted" style={{ margin: 0 }}>تصمیم اولیهٔ مرجوعی‌های «ارسال توسط فروشنده» و «تحویل حضوری» با فروشنده است؛ پس از ارجاع مشتری، تصمیم نهایی اینجاست. ثبت بازپرداخت دستی است (شمارهٔ پیگیری الزامی). (⚖ در انتظار بررسی حقوقی)</p>
              {rets === null ? <Skeleton style={{ height: 120 }} /> : !rets.length ? <div className="card muted">مرجوعی بازی نیست.</div> : rets.map((r) => (
                <section key={r.id} className="card rv-sec">
                  <div className="rv-sec-head"><h2>مرجوعی #{fa(r.id)} — سفارش <Link href={`/orders/${r.order_id}`}>#{fa(r.order_id)}</Link> — {r.vendor_name_fa}</h2>
                    <span className={`rv-pill ${r.status === 'escalated' ? 'rejected' : r.status === 'requested' ? 'needs_changes' : 'submitted'}`}>{r.status_fa}</span></div>
                  <div>{r.reason_fa}{r.reason_text ? ` — ${r.reason_text}` : ''}</div>
                  <div className="muted">{r.items.map((i) => `${i.name_fa} × ${fa(i.qty)}`).join('، ')}</div>
                  <div className="muted">تصمیم‌گیرنده: {r.decider === 'vendor' ? 'فروشنده' : 'فروشگاه'}{r.cost_bearer_fa ? ` — هزینه با: ${r.cost_bearer_fa}` : ''}{r.return_tracking ? ` — رهگیری برگشت: ${r.return_tracking}` : ''}</div>
                  {r.decision_note ? <div className="muted">یادداشت: {r.decision_note}</div> : null}
                  <div className="rv-grid">
                    {r.platform_can_decide && ['requested', 'escalated'].includes(r.status) ? (
                      <>
                        <div><label className="label" htmlFor={`rs-${r.id}`}>نتیجه</label>
                          <select id={`rs-${r.id}`} className="input" value={f(`rs${r.id}`) || 'refund'} onChange={(e) => setF(`rs${r.id}`, e.target.value)}><option value="refund">بازپرداخت</option><option value="replace">تعویض</option></select></div>
                        <div><label className="label" htmlFor={`af-${r.id}`}>مقصر</label>
                          <select id={`af-${r.id}`} className="input" value={f(`af${r.id}`)} onChange={(e) => setF(`af${r.id}`, e.target.value)}>
                            <option value="">پیش‌فرض (بر اساس مرحلهٔ ارسال)</option>{Object.entries(LIABILITY_FA).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                          </select></div>
                      </>
                    ) : null}
                    {r.status === 'refund_pending' ? (
                      <div><label className="label" htmlFor={`ref-${r.id}`}>شمارهٔ پیگیری بازپرداخت</label>
                        <input id={`ref-${r.id}`} className="input" dir="ltr" value={f(`ref${r.id}`)} onChange={(e) => setF(`ref${r.id}`, e.target.value)} /></div>
                    ) : null}
                    <div><label className="label" htmlFor={`rn2-${r.id}`}>یادداشت</label>
                      <input id={`rn2-${r.id}`} className="input" value={f(`rn2${r.id}`)} onChange={(e) => setF(`rn2${r.id}`, e.target.value)} /></div>
                  </div>
                  <div className="rv-decide">
                    {(() => {
                      const acts: [string, string, boolean?][] = [];
                      if (r.platform_can_decide && ['requested', 'escalated'].includes(r.status)) acts.push(['approve', 'تأیید'], ['reject', 'رد', true]);
                      if (r.decider === 'platform' && ['approved', 'return_in_transit'].includes(r.status)) acts.push(['received', 'کالا رسید']);
                      if (r.decider === 'platform' && r.status === 'received') acts.push(['complete', 'پایان (بازپرداخت / تعویض)']);
                      if (r.status === 'refund_pending') acts.push(['refunded', 'ثبت بازپرداخت']);
                      return acts.map(([a, l, danger]) => (
                        <button key={a} type="button" className={`btn ${danger ? 'danger' : ''}`} disabled={busy} onClick={() => run(`/orders/admin/returns/${r.id}/decision`, {
                          action: a, note: f(`rn2${r.id}`), resolution: a === 'approve' ? (f(`rs${r.id}`) || 'refund') : undefined,
                          at_fault: a === 'approve' && f(`af${r.id}`) ? f(`af${r.id}`) : undefined, refund_reference: f(`ref${r.id}`),
                        }, `مرجوعی #${fa(r.id)} به‌روز شد`)}>{l}</button>
                      ));
                    })()}
                  </div>
                </section>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
