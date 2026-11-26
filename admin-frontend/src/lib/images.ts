export const IMG_EXT = ['.png', '.jpg', '.jpeg', '.webp', '.gif', '.avif'] as const;
export const IMG_ACCEPT = 'image/png,image/jpeg,image/webp,image/gif,image/avif';
export const MAX_IMG_BYTES = 8 * 1024 * 1024;

export function validateImageFile(file: File): string | null {
  const name = (file.name || '').toLowerCase();
  const ext = name.includes('.') ? name.slice(name.lastIndexOf('.')) : '';
  if (!IMG_EXT.includes(ext as (typeof IMG_EXT)[number])) {
    return 'فرمت تصویر مجاز نیست. فرمت‌های مجاز: PNG، JPG، WEBP، GIF، AVIF';
  }
  if (file.size > MAX_IMG_BYTES) return 'حجم تصویر بیش از ۸ مگابایت است';
  if (file.size <= 0) return 'فایل تصویر خالی است';
  return null;
}

export type PrepareOpts = { maxDim?: number; quality?: number; square?: boolean };

/** Compress (and optionally center-crop square) in the browser before upload. GIF/AVIF are left as-is. */
export async function prepareImageFile(file: File, opts: PrepareOpts = {}): Promise<File> {
  const err = validateImageFile(file);
  if (err) throw new Error(err);
  const name = (file.name || '').toLowerCase();
  if (name.endsWith('.gif') || name.endsWith('.avif')) return file;
  const maxDim = opts.maxDim ?? 1600;
  const quality = opts.quality ?? 0.82;
  const square = !!opts.square;
  const bitmap = await createImageBitmap(file);
  let sx = 0, sy = 0, sw = bitmap.width, sh = bitmap.height;
  if (square) {
    const side = Math.min(sw, sh);
    sx = Math.floor((sw - side) / 2);
    sy = Math.floor((sh - side) / 2);
    sw = side; sh = side;
  }
  const scale = Math.min(1, maxDim / Math.max(sw, sh));
  const w = Math.max(1, Math.round(sw * scale));
  const h = Math.max(1, Math.round(sh * scale));
  const canvas = document.createElement('canvas');
  canvas.width = w; canvas.height = h;
  const ctx = canvas.getContext('2d');
  if (!ctx) return file;
  ctx.drawImage(bitmap, sx, sy, sw, sh, 0, 0, w, h);
  const preferJpeg = !name.endsWith('.png') || file.size > 400 * 1024;
  const mime = preferJpeg ? 'image/jpeg' : 'image/png';
  const blob: Blob | null = await new Promise((resolve) => canvas.toBlob(resolve, mime, quality));
  if (!blob) return file;
  if (blob.size >= file.size && !square) return file;
  const outName = file.name.replace(/\.[^.]+$/, preferJpeg ? '.jpg' : '.png');
  return new File([blob], outName, { type: mime, lastModified: Date.now() });
}
