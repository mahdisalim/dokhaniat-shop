// 013 plan types shared by storefront components (product sections, specs, kits, blog, builder).
export type SpecRow = { key: string; label: string; value: string; unit?: string; group?: string; comparable?: boolean };
export type ProductContent = {
  overview?: string; features?: string[]; in_box?: string[]; compatibility?: string; installation?: string;
  use_cases?: string[]; faq?: { q: string; a: string }[]; downloads?: { label: string; url: string }[];
};
export type MiniProduct = {
  id: number; sku: string; slug?: string | null; name_fa: string; image_path?: string | null;
  price_toman: number; price_on_request?: boolean; product_type?: string; note_fa?: string; qty?: number | null;
};
/** Public author byline (Phase 4 adds author pages via slug). */
export type ArticleAuthor = { id: number | null; slug: string | null; name_fa: string; kind: string; bio_fa?: string; avatar_url: string };

export type ArticleCard = {
  id?: number; slug: string; title_fa: string; excerpt_fa?: string; cover_path?: string | null; cover_srcset?: string;
  category_fa?: string; tags?: string[]; tag_links?: { name: string; slug: string }[]; author_fa?: string; author?: ArticleAuthor | null; reading_minutes?: number; published_at?: string | null;
};
export type Block =
  | { type: 'heading'; level: 2 | 3; text: string }
  | { type: 'paragraph'; html: string }
  | { type: 'list'; ordered?: boolean; items: string[] }
  | { type: 'quote'; html: string; cite?: string }
  | { type: 'image'; src: string; srcset?: string; alt?: string; caption?: string; width?: number }
  | { type: 'table'; header?: boolean; rows: string[][] }
  | { type: 'callout'; tone?: 'tip' | 'info' | 'warn'; html: string }
  | {type:'video';video_id:number}
  | { type: 'product'; product_id: number; note?: string }
  | { type: 'cta'; title?: string; text?: string; label?: string; href?: string };
export type Article = ArticleCard & {
  blocks: Block[]; toc: { id: string; text: string; level: number }[];
  product_cards: Record<string, MiniProduct>; products: MiniProduct[]; related?: ArticleCard[];
  meta_title_fa?: string; meta_description_fa?: string; updated_at?: string | null;
};

export function groupRows(rows: SpecRow[]): { group: string; rows: SpecRow[] }[] {
  const out: { group: string; rows: SpecRow[] }[] = [];
  for (const r of rows || []) {
    if (!r || !String(r.value || '').trim()) continue;
    const g = r.group || 'سایر مشخصات';
    let bucket = out.find((x) => x.group === g);
    if (!bucket) { bucket = { group: g, rows: [] }; out.push(bucket); }
    bucket.rows.push(r);
  }
  return out;
}

export function specValue(r: SpecRow): string {
  return r.unit ? `${r.value} ${r.unit}` : r.value;
}

export function hasContent(c?: ProductContent | null): boolean {
  if (!c) return false;
  return Object.values(c).some((v) => (Array.isArray(v) ? v.length > 0 : !!String(v || '').trim()));
}

export function faDate(iso?: string | null): string {
  if (!iso) return '';
  try { return new Date(iso).toLocaleDateString('fa-IR', { year: 'numeric', month: 'long', day: 'numeric' }); } catch { return ''; }
}
