'use client';
import { faNum, toman } from '@/lib/api';
import { MoneyInput, NumberInput } from '@/components/ui/NumericInput';

export const PACK_UNITS = { piece: 'عدد', pack: 'بسته', carton: 'کارتن', box: 'جعبه' };
export type PackUnit = keyof typeof PACK_UNITS;
export type PackFields = {
  pack_unit: PackUnit;
  units_per_pack: number;
  pack_weight_grams: number | null;
  min_order_qty: number;
  tiers: { min_qty: number; price_toman: number }[];
};

export const emptyPack: PackFields = {
  pack_unit: 'carton',
  units_per_pack: 1,
  pack_weight_grams: null,
  min_order_qty: 1,
  tiers: [{ min_qty: 1, price_toman: 0 }],
};

export default function WholesaleOfferFields({ value, onChange, stock, retailPrice, tierError, packLabels }: {
  value: PackFields;
  stock: number;
  retailPrice?: number;
  packLabels?: Partial<Record<PackUnit, string>>;
  tierError?: { row: number; message: string };
  onChange: (value: PackFields) => void;
}) {
  const labels = { ...PACK_UNITS, ...packLabels };
  const unit = labels[value.pack_unit];
  function updateTier(index: number, patch: Partial<PackFields['tiers'][number]>) {
    const tiers = value.tiers.map((tier, i) => i === index ? { ...tier, ...patch } : tier);
    onChange({ ...value, min_order_qty: tiers[0].min_qty, tiers });
  }
  return (
    <fieldset className="card stack vp-wholesale-card">
      <legend>فروش عمده</legend>
      <div className="vp-form">
        <label className="stack">نوع بسته
          <select className="input" value={value.pack_unit} onChange={(e) => onChange({ ...value, pack_unit: e.target.value as PackUnit })}>
            {(Object.keys(PACK_UNITS) as PackUnit[]).map((key) => <option key={key} value={key}>{labels[key]}</option>)}
          </select>
        </label>
        <label className="stack">تعداد در {unit}
          <NumberInput ariaLabel={`تعداد در ${unit}`} min={1} max={10000} required value={value.units_per_pack || null}
            onChange={(next) => onChange({ ...value, units_per_pack: next ?? 0 })} />
        </label>
        <label className="stack">وزن هر {unit} (گرم، اختیاری)
          <NumberInput ariaLabel={`وزن هر ${unit} به گرم`} min={1} max={1000000} value={value.pack_weight_grams}
            onChange={(next) => onChange({ ...value, pack_weight_grams: next })} />
        </label>
      </div>
      {value.units_per_pack > 0 && <small className="muted">{faNum(stock)} واحد موجودی = {faNum(Math.floor(stock / value.units_per_pack))} {unit} کامل</small>}
      {value.tiers.map((tier, i) => (
        <div className="stack" key={i}>
          {tierError?.row === i && <p className="vp-banner bad" role="alert">{tierError.message}</p>}
          <div className="vp-form">
            <label className="stack">{i === 0 ? `حداقل ${unit}` : `از ${unit}`}
              <NumberInput ariaLabel={`حداقل تعداد پله ${i + 1}`} min={i ? (value.tiers[i - 1].min_qty + 1) : 1}
                required value={tier.min_qty || null} onChange={(next) => updateTier(i, { min_qty: next ?? 0 })} />
            </label>
            <label className="stack">قیمت هر {unit} (تومان)
              <MoneyInput ariaLabel={`قیمت هر ${unit} در پله ${i + 1}`} min={1} max={i ? value.tiers[i - 1].price_toman : undefined}
                required value={tier.price_toman || null} onChange={(next) => updateTier(i, { price_toman: next ?? 0 })} />
            </label>
          </div>
          {tier.price_toman > 0 && value.units_per_pack > 0 && <small className="muted">
            {faNum(tier.min_qty)} {value.tiers[i + 1] ? `تا ${faNum(value.tiers[i + 1].min_qty - 1)}` : 'به بالا'} {unit}، هر {unit} {toman(tier.price_toman)} (حدود {toman(Math.round(tier.price_toman / value.units_per_pack))} برای هر واحد)
          </small>}
          {i > 0 && <div><button className="btn secondary sm" type="button" onClick={() => onChange({ ...value, tiers: value.tiers.filter((_, n) => n !== i) })}>حذف این پله</button></div>}
        </div>
      ))}
      {value.tiers.length < 5 && <div><button className="btn secondary sm" type="button" onClick={() => {
        const last = value.tiers[value.tiers.length - 1];
        onChange({ ...value, tiers: [...value.tiers, { min_qty: last.min_qty + 1, price_toman: last.price_toman }] });
      }}>قیمت پله‌ای برای تعداد بیشتر</button></div>}
      {Boolean(retailPrice && value.tiers[0].price_toman > retailPrice * value.units_per_pack) &&
        <small className="muted">قیمت عمدهٔ هر بسته از قیمت خرده بیشتر است</small>}
    </fieldset>
  );
}
