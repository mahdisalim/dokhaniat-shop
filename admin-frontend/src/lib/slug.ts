/** Build a URL-safe slug from a Persian or Latin name, falling back to SKU. */
const FA: Record<string, string> = {
  ا: 'a', آ: 'a', ب: 'b', پ: 'p', ت: 't', ث: 's', ج: 'j', چ: 'ch', ح: 'h', خ: 'kh',
  د: 'd', ذ: 'z', ر: 'r', ز: 'z', ژ: 'zh', س: 's', ش: 'sh', ص: 's', ض: 'z', ط: 't',
  ظ: 'z', ع: 'a', غ: 'gh', ف: 'f', ق: 'gh', ک: 'k', ك: 'k', گ: 'g', ل: 'l', م: 'm',
  ن: 'n', و: 'v', ه: 'h', ی: 'y', ي: 'y', ء: '', ئ: 'y', ؤ: 'v', ة: 'h',
  '۰': '0', '۱': '1', '۲': '2', '۳': '3', '۴': '4', '۵': '5', '۶': '6', '۷': '7', '۸': '8', '۹': '9',
};

export function slugify(name: string, fallback = ''): string {
  const mapped = Array.from(name || '').map((ch) => {
    if (FA[ch] != null) return FA[ch];
    return ch;
  }).join('');
  let s = mapped.normalize('NFKD').replace(/[^\w\s-]/g, ' ').trim().toLowerCase();
  s = s.replace(/[\s_]+/g, '-').replace(/-+/g, '-').replace(/^-|-$/g, '').slice(0, 80);
  if (s) return s;
  const fb = (fallback || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 80);
  return fb;
}
