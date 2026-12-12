'use client';
import RichText from './RichText';
import ProductPicker from '../ProductPicker';
import { NumberInput } from '@/components/ui/NumericInput';

export type Block =
  | { type: 'heading'; level: 2 | 3; text: string }
  | { type: 'paragraph'; html: string }
  | { type: 'list'; ordered?: boolean; items: string[] }
  | { type: 'quote'; html: string; cite?: string }
  | {
      type: 'image';
      src: string;
      srcset?: string;
      alt?: string;
      caption?: string;
    }
  | { type: 'table'; header?: boolean; rows: string[][] }
  | { type: 'callout'; tone?: 'tip' | 'info' | 'warn'; html: string }
  | { type: 'video'; video_id: number }
  | { type: 'product'; product_id: number; name_fa?: string }
  | { type: 'cta'; title?: string; text?: string; label?: string };

export const BLOCK_MENU: {
  type: Block['type'];
  label: string;
  make: () => Block;
}[] = [
  {
    type: 'heading',
    label: 'تیتر',
    make: () => ({ type: 'heading', level: 2, text: '' }),
  },
  {
    type: 'paragraph',
    label: 'پاراگراف',
    make: () => ({ type: 'paragraph', html: '' }),
  },
  {
    type: 'list',
    label: 'فهرست',
    make: () => ({ type: 'list', ordered: false, items: [''] }),
  },
  {
    type: 'quote',
    label: 'نقل‌قول',
    make: () => ({ type: 'quote', html: '', cite: '' }),
  },
  {
    type: 'callout',
    label: 'نکته / هشدار',
    make: () => ({ type: 'callout', tone: 'tip', html: '' }),
  },
  {
    type: 'image',
    label: 'تصویر',
    make: () => ({ type: 'image', src: '', alt: '', caption: '' }),
  },
  {
    type: 'table',
    label: 'جدول',
    make: () => ({
      type: 'table',
      header: true,
      rows: [
        ['', ''],
        ['', ''],
      ],
    }),
  },
  {
    type: 'video',
    label: 'ویدیو',
    make: () => ({ type: 'video', video_id: 0 }),
  },
  {
    type: 'product',
    label: 'کارت محصول',
    make: () => ({ type: 'product', product_id: 0 }),
  },
  {
    type: 'cta',
    label: 'دکمهٔ مشاوره',
    make: () => ({
      type: 'cta',
      title: 'برای انتخاب تجهیزات مشاوره بگیرید',
      text: '',
      label: 'درخواست مشاوره',
    }),
  },
];
const LABEL = Object.fromEntries(
  BLOCK_MENU.map((b) => [b.type, b.label]),
) as Record<Block['type'], string>;

export default function BlockEditor({
  blocks,
  onChange,
}: {
  blocks: Block[];
  onChange: (b: Block[]) => void;
}) {
  const set = (i: number, b: Block) =>
    onChange(blocks.map((x, j) => (j === i ? b : x)));
  const move = (i: number, d: number) => {
    const j = i + d;
    if (j < 0 || j >= blocks.length) return;
    const n = [...blocks];
    [n[i], n[j]] = [n[j], n[i]];
    onChange(n);
  };
  const insert = (i: number, b: Block) => {
    const n = [...blocks];
    n.splice(i, 0, b);
    onChange(n);
  };

  return (
    <div className="stack">
      {blocks.length === 0 && (
        <p className="muted" style={{ margin: 0 }}>
          هنوز بلوکی اضافه نشده است. از دکمه‌های زیر شروع کنید.
        </p>
      )}
      {blocks.map((b, i) => (
        <div key={i} className="cms-sub blog-block">
          <div
            className="row"
            style={{ justifyContent: 'space-between', gap: 6 }}
          >
            <span className="badge">{LABEL[b.type]}</span>
            <div className="row" style={{ gap: 4 }}>
              <button
                type="button"
                className="btn sm ghost"
                aria-label="بالا"
                disabled={i === 0}
                onClick={() => move(i, -1)}
              >
                ▲
              </button>
              <button
                type="button"
                className="btn sm ghost"
                aria-label="پایین"
                disabled={i === blocks.length - 1}
                onClick={() => move(i, 1)}
              >
                ▼
              </button>
              <button
                type="button"
                className="btn sm ghost"
                onClick={() => insert(i + 1, JSON.parse(JSON.stringify(b)))}
              >
                تکثیر
              </button>
              <button
                type="button"
                className="btn sm ghost"
                onClick={() => onChange(blocks.filter((_, j) => j !== i))}
              >
                حذف
              </button>
            </div>
          </div>
          <BlockFields b={b} set={(nb) => set(i, nb)} />
        </div>
      ))}
      <div
        className="row"
        style={{ flexWrap: 'wrap', gap: 6 }}
        aria-label="افزودن بلوک"
      >
        {BLOCK_MENU.map((m) => (
          <button
            key={m.type}
            type="button"
            className="chip"
            onClick={() => onChange([...blocks, m.make()])}
          >
            + {m.label}
          </button>
        ))}
      </div>
    </div>
  );
}

function BlockFields({ b, set }: { b: Block; set: (b: Block) => void }) {
  switch (b.type) {
    case 'heading':
      return (
        <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
          <select
            className="input"
            style={{ flex: '0 0 120px' }}
            value={b.level}
            onChange={(e) =>
              set({ ...b, level: Number(e.target.value) === 3 ? 3 : 2 })
            }
          >
            <option value={2}>تیتر اصلی</option>
            <option value={3}>زیرتیتر</option>
          </select>
          <input
            className="input"
            style={{ flex: '1 1 240px', fontWeight: 700 }}
            placeholder="متن تیتر"
            value={b.text}
            onChange={(e) => set({ ...b, text: e.target.value })}
          />
        </div>
      );
    case 'paragraph':
      return (
        <RichText
          value={b.html}
          onChange={(html) => set({ ...b, html })}
          placeholder="متن پاراگراف…"
        />
      );
    case 'quote':
      return (
        <div className="stack" style={{ gap: 6 }}>
          <RichText
            value={b.html}
            onChange={(html) => set({ ...b, html })}
            rows={2}
          />
          <input
            className="input"
            placeholder="منبع (اختیاری)"
            value={b.cite || ''}
            onChange={(e) => set({ ...b, cite: e.target.value })}
          />
        </div>
      );
    case 'callout':
      return (
        <div className="stack" style={{ gap: 6 }}>
          <select
            className="input"
            value={b.tone || 'tip'}
            onChange={(e) =>
              set({ ...b, tone: e.target.value as 'tip' | 'info' | 'warn' })
            }
          >
            <option value="tip">نکته</option>
            <option value="info">اطلاعات</option>
            <option value="warn">هشدار</option>
          </select>
          <RichText
            value={b.html}
            onChange={(html) => set({ ...b, html })}
            rows={2}
          />
        </div>
      );
    case 'list':
      return (
        <div className="stack" style={{ gap: 6 }}>
          <label className="cms-check">
            <input
              type="checkbox"
              checked={!!b.ordered}
              onChange={(e) => set({ ...b, ordered: e.target.checked })}
            />{' '}
            فهرست شماره‌دار
          </label>
          {b.items.map((it, j) => (
            <div
              key={j}
              className="row"
              style={{ gap: 6, alignItems: 'flex-start' }}
            >
              <div style={{ flex: 1 }}>
                <RichText
                  value={it}
                  rows={1}
                  onChange={(html) =>
                    set({
                      ...b,
                      items: b.items.map((x, k) => (k === j ? html : x)),
                    })
                  }
                />
              </div>
              <button
                type="button"
                className="btn sm ghost"
                onClick={() =>
                  set({ ...b, items: b.items.filter((_, k) => k !== j) })
                }
              >
                ✕
              </button>
            </div>
          ))}
          <button
            type="button"
            className="btn sm secondary"
            style={{ alignSelf: 'flex-start' }}
            onClick={() => set({ ...b, items: [...b.items, ''] })}
          >
            + مورد
          </button>
        </div>
      );
    case 'image':
      return (
        <div className="stack" style={{ gap: 6 }}>
          {b.src ? (
            <img
              src={b.src}
              alt=""
              style={{
                maxWidth: '100%',
                maxHeight: 220,
                objectFit: 'contain',
                borderRadius: 8,
              }}
            />
          ) : null}
          <label>
            نشانی تصویر
            <input
              className="input"
              type="url"
              value={b.src}
              onChange={(e) => set({ ...b, src: e.target.value })}
            />
          </label>
          <input
            className="input"
            placeholder="متن جایگزین (توضیح تصویر برای موتور جستجو)"
            value={b.alt || ''}
            onChange={(e) => set({ ...b, alt: e.target.value })}
          />
          <input
            className="input"
            placeholder="زیرنویس (اختیاری)"
            value={b.caption || ''}
            onChange={(e) => set({ ...b, caption: e.target.value })}
          />
        </div>
      );
    case 'table': {
      const cols = Math.max(1, ...b.rows.map((r) => r.length));
      const setCell = (r: number, c: number, v: string) =>
        set({
          ...b,
          rows: b.rows.map((row, ri) =>
            ri === r ? row.map((x, ci) => (ci === c ? v : x)) : row,
          ),
        });
      return (
        <div className="stack" style={{ gap: 6 }}>
          <label className="cms-check">
            <input
              type="checkbox"
              checked={b.header !== false}
              onChange={(e) => set({ ...b, header: e.target.checked })}
            />{' '}
            ردیف اول عنوان ستون‌هاست
          </label>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ borderCollapse: 'collapse', width: '100%' }}>
              <tbody>
                {b.rows.map((row, r) => (
                  <tr key={r}>
                    {Array.from({ length: cols }).map((_, c) => (
                      <td key={c} style={{ padding: 2 }}>
                        <input
                          className="input"
                          style={{
                            minWidth: 100,
                            fontWeight:
                              r === 0 && b.header !== false ? 700 : 400,
                          }}
                          value={row[c] || ''}
                          onChange={(e) => setCell(r, c, e.target.value)}
                        />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
            <button
              type="button"
              className="btn sm secondary"
              onClick={() =>
                set({ ...b, rows: [...b.rows, Array(cols).fill('')] })
              }
            >
              + ردیف
            </button>
            <button
              type="button"
              className="btn sm secondary"
              onClick={() => set({ ...b, rows: b.rows.map((r) => [...r, '']) })}
            >
              + ستون
            </button>
            <button
              type="button"
              className="btn sm ghost"
              disabled={b.rows.length < 2}
              onClick={() => set({ ...b, rows: b.rows.slice(0, -1) })}
            >
              − ردیف
            </button>
            <button
              type="button"
              className="btn sm ghost"
              disabled={cols < 2}
              onClick={() =>
                set({ ...b, rows: b.rows.map((r) => r.slice(0, cols - 1)) })
              }
            >
              − ستون
            </button>
          </div>
        </div>
      );
    }
    case 'video':
      return (
        <label>
          شناسهٔ ویدیوی منتشرشده
          <NumberInput ariaLabel="شناسهٔ ویدیوی منتشرشده" min={1} value={b.video_id || null}
            onChange={(value) => set({ ...b, video_id: value ?? 0 })} />
        </label>
      );
    case 'product':
      return (
        <div className="stack" style={{ gap: 6 }}>
          {b.product_id ? (
            <strong>{b.name_fa || `محصول #${b.product_id}`}</strong>
          ) : (
            <span className="muted">محصولی انتخاب نشده است.</span>
          )}
          <ProductPicker
            onPick={(p) => set({ ...b, product_id: p.id, name_fa: p.name_fa })}
          />
          <span className="muted" style={{ fontSize: 12 }}>
            اگر محصول ناموجود یا غیرفعال شود، کارت در سایت نمایش داده نمی‌شود.
          </span>
        </div>
      );
    case 'cta':
      return (
        <div className="stack" style={{ gap: 6 }}>
          <input
            className="input"
            placeholder="عنوان"
            value={b.title || ''}
            onChange={(e) => set({ ...b, title: e.target.value })}
          />
          <textarea
            className="input"
            rows={2}
            placeholder="متن کوتاه"
            value={b.text || ''}
            onChange={(e) => set({ ...b, text: e.target.value })}
          />
          <input
            className="input"
            placeholder="متن دکمه"
            value={b.label || ''}
            onChange={(e) => set({ ...b, label: e.target.value })}
          />
          <span className="muted" style={{ fontSize: 12 }}>
            دکمه به صفحهٔ درخواست مشاوره می‌رود.
          </span>
        </div>
      );
  }
}
