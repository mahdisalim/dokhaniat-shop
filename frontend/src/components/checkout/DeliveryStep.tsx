'use client';
import { formatToman } from '@/lib/i18n';
import { etaText, feeText, gramsText, optKey, type DeliveryOptions } from '@/lib/delivery';

/** Phase 2b checkout step 2: one card per seller, a delivery mode per seller (price, ETA, seller terms,
 *  pickup point) and — when any seller ships through the store — one store parcel with its method. */
export default function DeliveryStep({ data, modes, onMode, shipping, onShipping, itemsTotal }: {
  data: DeliveryOptions | null; modes: Record<string, string>; onMode: (vendorId: number, mode: string) => void;
  shipping: string; onShipping: (code: string) => void; itemsTotal: number;
}) {
  if (!data) return <div className="card skeleton" style={{ height: 160 }} aria-busy="true" />;
  const pp = data.platform_parcel;
  const many = data.groups.length > 1;
  return (
    <div className="stack dlv">
      {data.club?.unavailable ? <div className="card muted" role="status">مزایای باشگاه موقتاً در دسترس نیست؛ مبلغ سفارش بدون این مزایا محاسبه شده است.</div> : null}
      {((data.club?.member_discount_toman || 0) > 0 || (data.club?.platform_shipping_discount_toman || 0) > 0) ? (
        <div className="card stack" role="status">
          <strong>مزایای اشتراک</strong>
          {(data.club?.member_discount_toman || 0) > 0 ? <div>تخفیف عضو: {formatToman(data.club!.member_discount_toman!)} تومان</div> : null}
          {(data.club?.platform_shipping_discount_toman || 0) > 0 ? <div>تخفیف ارسال: {formatToman(data.club!.platform_shipping_discount_toman!)} تومان</div> : null}
          {data.club?.discount_selection_reason === 'member_discount_selected' ? <div className="muted">تخفیف عضو به‌جای کد تخفیف اعمال شده است.</div> : null}
          {data.club?.discount_selection_reason === 'discount_code_selected' ? <div className="muted">کد تخفیف از تخفیف عضو بیشتر بوده و اعمال شده است.</div> : null}
        </div>
      ) : null}
      {many ? <p className="muted" style={{ margin: 0 }}>سبد شما از {data.groups.length.toLocaleString('fa-IR')} فروشنده است؛ روش ارسال هر بخش را جداگانه انتخاب کنید (هر فروشنده یک هزینهٔ ارسال).</p> : null}
      {data.groups.map((g) => {
        const chosen = modes[String(g.vendor_id)] || g.chosen || '';
        return (
          <fieldset key={g.vendor_id} className="dlv-group">
            <legend className="dlv-seller">
              <span>{g.vendor_name_fa || 'فروشنده'}</span>
              <span className="muted dlv-items">{g.items.map((i) => `${i.name_fa} × ${i.qty.toLocaleString('fa-IR')}`).join('، ')}</span>
            </legend>
            {g.chosen == null ? (
              <div className="dlv-unavailable" role="alert">برای این فروشنده روش تحویلی به نشانی انتخاب‌شده در دسترس نیست. نشانی دیگری انتخاب کنید یا این کالاها را از سبد حذف کنید.</div>
            ) : null}
            {g.options.map((o) => {
              const k = optKey(o);
              const id = `dlv-${g.vendor_id}-${k.replace(/[^a-z0-9_-]/gi, '-')}`;
              const on = g.options.some((x) => optKey(x) === chosen) ? chosen === k : g.chosen === k;
              const eta = etaText(o.eta_days_min, o.eta_days_max);
              const hasMore = !!(o.description_fa || o.terms_fa || o.pickup);
              return (
                <div key={k} className={`dlv-opt ${on ? 'active' : ''} ${o.available ? '' : 'off'}`}>
                  <label htmlFor={id} className="dlv-head">
                    <input id={id} type="radio" name={`dlv-${g.vendor_id}`} value={k} checked={on} disabled={!o.available}
                      onChange={() => onMode(g.vendor_id, k)} />
                    <span className="dlv-label">
                      <strong>{o.label_fa}</strong>
                      {o.available ? (eta ? <span className="muted">{eta}</span> : null) : <span className="dlv-reason">{o.reason_fa}</span>}
                      {o.available && o.pricing === 'weight' && o.weight_grams ? <span className="muted">بر اساس وزن بسته: {gramsText(o.weight_grams)}</span> : null}
                      {o.available && o.coverage === 'vendor_city' && o.origin_city ? <span className="muted">فقط داخل {o.origin_city}</span> : null}
                    </span>
                    {o.available ? <span className="dlv-fee">{feeText(o)}</span> : null}
                  </label>
                  {o.available && o.mode === 'vendor_direct' && o.free_over_toman != null && (o.fee_toman || 0) > 0 ? (
                    <div className="muted dlv-note">ارسال رایگان برای خرید بالای {formatToman(o.free_over_toman)} تومان از این فروشنده</div>
                  ) : null}
                  {o.available && hasMore ? (
                    <details className="dlv-more">
                      <summary>{o.mode === 'in_person_pickup' ? 'نشانی و شرایط تحویل' : 'توضیحات و شرایط فروشنده'}</summary>
                      <div className="stack" style={{ gap: 6 }}>
                        {o.pickup ? (
                          <div>
                            <div><span className="muted">نشانی:</span> {o.pickup.address}</div>
                            {o.pickup.hours_fa ? <div><span className="muted">ساعت تحویل:</span> {o.pickup.hours_fa}</div> : null}
                            {o.pickup.map_url ? <a href={o.pickup.map_url} target="_blank" rel="noopener noreferrer" className="dlv-link">مشاهده روی نقشه</a> : null}
                            <div className="muted dlv-note">هنگام تحویل کالا را بررسی کنید؛ ایرادهای ظاهری باید همان لحظه ثبت شوند.</div>
                          </div>
                        ) : null}
                        {o.description_fa ? <p className="dlv-text">{o.description_fa}</p> : null}
                        {o.terms_fa ? <p className="dlv-text"><span className="muted">شرایط: </span>{o.terms_fa}</p> : null}
                      </div>
                    </details>
                  ) : null}
                  {o.available && o.platform && o.mode === 'platform_fulfilment' ? (
                    <div className="muted dlv-note">فروشنده کالا را به فروشگاه تحویل می‌دهد و همراه بقیهٔ سفارش شما یکجا ارسال می‌شود.</div>
                  ) : null}
                </div>
              );
            })}
          </fieldset>
        );
      })}
      {pp.needed ? (
        <fieldset className="dlv-group dlv-parcel">
          <legend className="dlv-seller"><span>بستهٔ ارسالی فروشگاه</span></legend>
          <p className="muted" style={{ margin: 0 }}>
            {(pp.vendors || []).length > 1 ? `اقلام ${(pp.vendors || []).join('، ')} در یک بسته ارسال می‌شوند؛ هزینهٔ ارسال فقط یک بار حساب می‌شود.` : 'هزینهٔ ارسال بستهٔ فروشگاه یک بار برای کل سفارش حساب می‌شود.'}
          </p>
          {(pp.methods || []).length > 1 ? (pp.methods || []).map((m) => {
            const free = m.free_over_toman != null && itemsTotal >= m.free_over_toman;
            return (
              <label key={m.code} className={`addr-card ${shipping === m.code ? 'active' : ''}`}>
                <input type="radio" name="ship" checked={shipping === m.code} onChange={() => onShipping(m.code)} />
                <div className="stack" style={{ flex: 1, gap: 2 }}>
                  <div className="row" style={{ justifyContent: 'space-between' }}>
                    <span>{m.label_fa}</span>
                    <span>{free || !m.fee_toman ? 'رایگان' : formatToman(m.fee_toman)}</span>
                  </div>
                  {m.note_fa ? <span className="muted" style={{ fontSize: 13 }}>{m.note_fa}</span> : null}
                </div>
              </label>
            );
          }) : (
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <span>{(pp.methods || [])[0]?.label_fa || 'ارسال توسط فروشگاه'}</span>
              <span>{pp.fee_toman ? `${formatToman(pp.fee_toman)} تومان` : pp.fee_toman === 0 ? 'رایگان' : 'پس از ثبت سفارش هماهنگ می‌شود'}</span>
            </div>
          )}
        </fieldset>
      ) : null}
      {data.breakdown ? (
        <dl className="order-sum dlv-sum">
          {data.breakdown.vendor_shipping_toman > 0 ? <><dt>ارسال توسط فروشنده‌ها</dt><dd>{formatToman(data.breakdown.vendor_shipping_toman)} تومان</dd></> : null}
          {pp.needed ? <><dt>ارسال بستهٔ فروشگاه</dt><dd>{data.breakdown.platform_shipping_toman ? `${formatToman(data.breakdown.platform_shipping_toman)} تومان` : 'رایگان'}</dd></> : null}
        </dl>
      ) : null}
    </div>
  );
}
