/** Storefront media: pre-encoded webp variants plus saved originals. */

export type MediaImage = {
  path: string;
  original_path?: string | null;
};

const PDP_SIZES = '(max-width: 800px) 100vw, 560px';
const CARD_SIZES = '(max-width: 560px) 70vw, (max-width: 900px) 45vw, 25vw';

export function asMediaImage(input: string | MediaImage | null | undefined): MediaImage | null {
  if (!input) return null;
  if (typeof input === 'string') {
    const path = input.trim();
    return path ? { path } : null;
  }
  const path = (input.path || '').trim();
  if (!path) return null;
  const original = (input.original_path || '').trim();
  return { path, original_path: original || path };
}

/** Largest available file (original if present) plus a 1000w webp candidate for srcset. */
export function galleryAttrs(
  input: string | MediaImage | null | undefined,
  kind: 'pdp' | 'card' = 'pdp',
): { src: string; srcSet?: string; sizes?: string } {
  const img = asMediaImage(input);
  if (!img) return { src: '/images/placeholders/product-demo.png?v=2' };
  const webp = img.path;
  const original = (img.original_path || webp).trim() || webp;
  const sizes = kind === 'pdp' ? PDP_SIZES : CARD_SIZES;
  if (original && original !== webp) {
    return {
      src: original,
      srcSet: `${webp} 1000w, ${original} 2000w`,
      sizes,
    };
  }
  return { src: webp, sizes };
}

export function cardImageSrc(input: string | MediaImage | null | undefined): string {
  const img = asMediaImage(input);
  return (img?.path || '/images/placeholders/product-demo.png?v=2');
}
