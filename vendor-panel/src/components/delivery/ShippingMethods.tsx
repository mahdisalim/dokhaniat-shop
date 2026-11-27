'use client';
/** Phase 2b.1: the vendor's own shipping methods (پیک، پست، تیپاکس…), 1–4 per store. Each method has ONE pricing
 * rule: a flat fee per order, or weight bands on the whole package. The last band is always "and above". */
export type Band = { max_grams: number | null; fee_toman: number | null };
export type Method = { id: string; name_fa: string; pricing: 'flat' | 'weight'; flat_toman: number | null; bands: Band[];
  free_over_toman: number | null; eta_days_min: number | null; eta_days_max: number | null; coverage: 'vendor_city' | 'nationwide' };

const FA = '۰۱۲۳۴۵۶۷۸۹';
export const num = (v: string) => {
  const t = v.replace(/[۰-۹]/g, (d) => String(FA.indexOf(d))).replace(/[,٬\s]/g, '');
  return t === '' ? null : Math.max(0, Math.floor(Number(t) || 0));
};
export const str = (v: number | null | undefined) => (v == null ? '' : String(v));
const fa = (n: number) => n.toLocaleString('fa-IR');
const SUGGEST = ['پیک', 'پست پیشتاز', 'پست سفارشی', 'تیپاکس', 'چاپار'];

export const newMethod = (i: number): Method => ({
  id: '', name_fa: i === 0 ? 'پیک' : i === 1 ? 'پست پیشتاز' : '', pricing: i === 1 ? 'weight' : 'flat', flat_toman: null,
  bands: i === 1 ? [{ max_grams: 1000, fee_toman: null }, { max_grams: null, fee_toman: null }] : [],
  free_over_toman: null, eta_days_min: null, eta_days_max: null, coverage: i === 0 ? 'vendor_city' : 'nationwide',
});

export default function ShippingMethods({ value, onChange, city, max = 4 }:
  { value: Method[]; onChange: (m: Method[]) => void; city: string; max?: number }) {
  const set = (i: number, patch: Partial<Method>) => onChange(value.map((m, j) => (j === i ? { ...m, ...patch } : m)));
  const setBand = (i: number, b: number, patch: Partial<Band>) =>
    set(i, { bands: value[i].bands.map((x, j) => (j === b ? { ...x, ...patch } : x)) });
  const addBand = (i: number) => {
    const bs = value[i].bands.length ? value[i].bands : [{ max_grams: null, fee_toman: null }];
    const prev = bs.length > 1 ? bs[bs.length - 2].max_grams || 0 : 0;
    set(i, { bands: [...bs.slice(0, -1), { max_grams: prev + 1000, fee_toman: null }, bs[bs.length - 1]] });
  };
  const delBand = (i: number, b: number) => set(i, { bands: value[i].bands.filter((_, j) => j !== b) });
  const setPricing = (i: number, p: Method['pricing']) =>
    set(i, { pricing: p, bands: p === 'weight' && !value[i].bands.length ? [{ max_grams: 1000, fee_toman: null }, { max_grams: null, fee_toman: null }] : value[i].bands });

  return (
    <div className="vp-methods">
      <datalist id="sm-suggest">{SUGGEST.map((s) => <option key={s} value={s} />)}</datalist>
      {value.map((m, i) => {
        const p = `sm${i}`;
        const lastMax = m.bands.length > 1 ? m.bands[m.bands.length - 2].max_grams || 0 : 0;
        return (
          <fieldset key={i} className="vp-method" aria-labelledby={`${p}-t`}>
            <legend id={`${p}-t`} className="vp-method-title">
              <span>روش ارسال {fa(i + 1)}{m.name_fa ? `: ${m.name_fa}` : ''}</span>
              {value.length > 1 && (
                <button type="button" className="btn ghost sm" onClick={() => onChange(value.filter((_, j) => j !== i))} aria-label={`حذف روش ارسال ${fa(i + 1)}`}>حذف</button>
              )}
            </legend>
            <div className="vp-form">
              <div><label className="label" htmlFor={`${p}-n`}>نام روش *</label>
                <input id={`${p}-n`} className="input" list="sm-suggest" maxLength={40} value={m.name_fa} onChange={(e) => set(i, { name_fa: e.target.value })} placeholder="مثلاً پیک یا پست پیشتاز" /></div>
              <div role="radiogroup" aria-labelledby={`${p}-cov`}>
                <span id={`${p}-cov`} className="label">محدودهٔ ارسال *</span>
                <div className="vp-seg">
                  <label><input type="radio" name={`${p}-cov`} checked={m.coverage === 'vendor_city'} onChange={() => set(i, { coverage: 'vendor_city' })} />
                    <span>فقط شهر خودم{city ? ` (${city})` : ''}</span></label>
                  <label><input type="radio" name={`${p}-cov`} checked={m.coverage === 'nationwide'} onChange={() => set(i, { coverage: 'nationwide' })} />
                    <span>سراسر کشور</span></label>
                </div>
              </div>
              <div className="full" role="radiogroup" aria-labelledby={`${p}-pr`}>
                <span id={`${p}-pr`} className="label">نحوهٔ محاسبهٔ هزینه *</span>
                <div className="vp-seg">
                  <label><input type="radio" name={`${p}-pr`} checked={m.pricing === 'flat'} onChange={() => setPricing(i, 'flat')} /><span>مبلغ ثابت برای هر سفارش</span></label>
                  <label><input type="radio" name={`${p}-pr`} checked={m.pricing === 'weight'} onChange={() => setPricing(i, 'weight')} /><span>بر اساس وزن کل بسته</span></label>
                </div>
              </div>
              {m.pricing === 'flat' ? (
                <div><label className="label" htmlFor={`${p}-f`}>هزینهٔ ارسال (تومان) *</label>
                  <input id={`${p}-f`} className="input" inputMode="numeric" dir="ltr" value={str(m.flat_toman)} onChange={(e) => set(i, { flat_toman: num(e.target.value) })} aria-describedby={`${p}-fh`} />
                  <small id={`${p}-fh`} className="muted">برای ارسال رایگان صفر بنویسید.</small></div>
              ) : (
                <div className="full">
                  <span className="label" id={`${p}-bt`}>جدول هزینه بر اساس وزن کل بسته *</span>
                  <ol className="vp-bands" aria-labelledby={`${p}-bt`}>
                    {m.bands.map((b, j) => {
                      const last = j === m.bands.length - 1;
                      const from = j === 0 ? 0 : m.bands[j - 1].max_grams || 0;
                      return (
                        <li key={j} className="vp-band">
                          {last ? (
                            <span className="vp-band-range">{j === 0 ? 'هر وزنی' : `بیشتر از ${fa(lastMax)} گرم`}</span>
                          ) : (
                            <label className="vp-band-max"><span className="muted">از {fa(from)} تا</span>
                              <input className="input" inputMode="numeric" dir="ltr" value={str(b.max_grams)} onChange={(e) => setBand(i, j, { max_grams: num(e.target.value) })} aria-label={`سقف وزن ردیف ${fa(j + 1)} (گرم)`} />
                              <span className="muted">گرم</span></label>
                          )}
                          <label className="vp-band-fee"><span className="muted">هزینه</span>
                            <input className="input" inputMode="numeric" dir="ltr" value={str(b.fee_toman)} onChange={(e) => setBand(i, j, { fee_toman: num(e.target.value) })} aria-label={`هزینهٔ ردیف ${fa(j + 1)} (تومان)`} />
                            <span className="muted">تومان</span></label>
                          {!last && m.bands.length > 2 && (
                            <button type="button" className="btn ghost sm" onClick={() => delBand(i, j)} aria-label={`حذف ردیف ${fa(j + 1)}`}>×</button>
                          )}
                        </li>
                      );
                    })}
                  </ol>
                  {m.bands.length < 10 && <button type="button" className="btn ghost sm" onClick={() => addBand(i)}>+ افزودن ردیف وزن</button>}
                  <small className="muted vp-band-hint">وزن کل = جمع وزن هر کالا × تعداد. اگر وزن یکی از کالاهای سبد ثبت نشده باشد، این روش به مشتری نشان داده نمی‌شود؛ وزن کالاها را در «پیشنهادهای من» وارد کنید.</small>
                </div>
              )}
              <div><label className="label" htmlFor={`${p}-fo`}>رایگان برای خرید بالای (تومان) <span className="muted">(اختیاری)</span></label>
                <input id={`${p}-fo`} className="input" inputMode="numeric" dir="ltr" value={str(m.free_over_toman)} onChange={(e) => set(i, { free_over_toman: num(e.target.value) })} /></div>
              <div className="vp-eta">
                <div><label className="label" htmlFor={`${p}-mn`}>تحویل — حداقل (روز) *</label>
                  <input id={`${p}-mn`} className="input" inputMode="numeric" dir="ltr" value={str(m.eta_days_min)} onChange={(e) => set(i, { eta_days_min: num(e.target.value) })} /></div>
                <div><label className="label" htmlFor={`${p}-mx`}>حداکثر (روز) *</label>
                  <input id={`${p}-mx`} className="input" inputMode="numeric" dir="ltr" value={str(m.eta_days_max)} onChange={(e) => set(i, { eta_days_max: num(e.target.value) })} /></div>
              </div>
            </div>
          </fieldset>
        );
      })}
      {value.length < max && (
        <button type="button" className="btn ghost" onClick={() => onChange([...value, newMethod(value.length)])}>+ افزودن روش ارسال</button>
      )}
    </div>
  );
}
