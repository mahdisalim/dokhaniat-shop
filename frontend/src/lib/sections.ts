import { BRAND } from '@/lib/brand';
/** Round 6 section / subsection types shared by storefront pages. */
import type { ProductCardData } from '@/components/ui/ProductCard';

export type SubSummary = {
  id: number; category_id: number; slug: string; name_fa: string; tagline_fa: string;
  description_fa?: string; image_path?: string | null; icon: string;
  applications?: string[]; benefits?: string[]; consult_type: string; page_kind: string;
  show_builder: boolean; is_default: boolean; sort_order: number; product_count?: number;
};

export type ProjectSummary = {
  id: number; slug: string; title_fa: string; summary_fa: string; city_fa: string; cover_path?: string | null;
};

export type Section = {
  id: number; slug: string; name_fa: string; tagline_fa: string; description_fa: string;
  image_path?: string | null; icon: string; applications: string[]; benefits: string[];
  consult_type: string; has_subsections: boolean; product_count?: number;
  subcategories: SubSummary[];
  products?: ProductCardData[]; projects?: ProjectSummary[];
};

export type Subsection = SubSummary & {
  applications: string[]; benefits: string[]; description_fa: string;
  consult_type_effective: string;
  section: { id: number; slug: string; name_fa: string; tagline_fa: string; icon: string; consult_type: string };
  siblings: { slug: string; name_fa: string; icon: string; tagline_fa: string }[];
  products: ProductCardData[]; projects: ProjectSummary[];
};

/** Section images come from the content pack (category.image); this is only the neutral fallback. */
export const SECTION_FALLBACK_IMAGE = '/images/placeholders/section.svg';

export function sectionImage(_slug: string, path?: string | null) {
  return (path && path.trim()) || SECTION_FALLBACK_IMAGE;
}

export function consultHref(type: string, from?: string) {
  const q = new URLSearchParams();
  if (type) q.set('type', type);
  if (from) q.set('from', from);
  return `/consult?${q.toString()}`;
}

/** Visible subsections (hide the hidden container used by sections without subsections). */
export function visibleSubs<T extends { is_default?: boolean }>(subs: T[] | undefined): T[] {
  return (subs || []).filter((s) => !s.is_default);
}

export const BUILDER_HREF = '/category/smart-building/smart-home#builder';

/** Consultation CTA copy per project type (auto package only for smart_home via the builder). */
export const CONSULT_COPY: Record<string, { title: string; body: string; label: string }> = {
  smart_home: {
    title: 'ترجیح می‌دهید با کارشناس صحبت کنید؟',
    body: `اگر نقشه یا شرایط خاصی دارید، درخواست مشاوره ثبت کنید تا کارشناسان ${BRAND.name} پکیج را با شما نهایی کنند.`,
    label: 'درخواست مشاورهٔ خانه هوشمند',
  },
  bms: {
    title: 'مشاوره و استعلام BMS',
    body: 'BMS برای هر ساختمان جداگانه طراحی می‌شود. مشخصات ساختمان را در یک فرم کوتاه وارد کنید تا برای بررسی فنی با شما تماس بگیریم.',
    label: 'ثبت درخواست BMS',
  },
  hotel: {
    title: 'مشاوره و استعلام هوشمندسازی هتل',
    body: 'تعداد اتاق‌ها و قابلیت‌های مورد نیاز را بگویید تا پیشنهاد فنی و قیمت GRMS برای هتل شما آماده شود.',
    label: 'ثبت درخواست هتل',
  },
  building: {
    title: 'استعلام قیمت و مشاورهٔ تجهیزات',
    body: 'برای انتخاب تجهیزات مناسب پروژه یا خرید تعداد بالا، درخواست استعلام ثبت کنید.',
    label: 'استعلام قیمت',
  },
  smart_lock: {
    title: 'استعلام قیمت دستگیرهٔ هوشمند',
    body: 'نوع درب، محل استفاده و تعداد را بگویید تا مدل مناسب و قیمت به شما اعلام شود.',
    label: 'استعلام دستگیره',
  },
  industrial: {
    title: 'مشاورهٔ پروژهٔ صنعتی',
    body: 'راهکارهای صنعتی پس از بررسی نیاز و در صورت لزوم بازدید از سایت پیشنهاد می‌شوند. اطلاعات کلی سایت را ثبت کنید.',
    label: 'ثبت درخواست صنعتی',
  },
  solar: {
    title: 'امکان‌سنجی نیروگاه خورشیدی',
    body: 'نوع سامانه، محل نصب و میزان مصرف را وارد کنید تا امکان‌سنجی و پیشنهاد اولیه برای شما آماده شود.',
    label: 'درخواست امکان‌سنجی',
  },
  product_inquiry: {
    title: 'دنبال کالای خاصی هستید؟',
    body: 'نام کالا یا برند را بنویسید تا موجودی و قیمت را از فروشنده‌ها استعلام کنیم.',
    label: 'استعلام کالا',
  },
  wholesale: {
    title: 'خرید عمده برای فروشگاه یا کافه',
    body: 'محصول و تعداد تقریبی را بفرستید تا استعلام عمده از فروشنده‌ها برایتان ارسال شود.',
    label: 'استعلام خرید عمده',
  },
  vendor_lead: {
    title: 'فروشنده شوید',
    body: `فروشگاه یا عمده‌فروشی دارید؟ محصولاتتان را در ${BRAND.name} عرضه کنید.`,
    label: 'ثبت درخواست همکاری',
  },
  general: {
    title: 'سؤالی دارید؟',
    body: `درخواست خود را ثبت کنید تا همکاران ${BRAND.name} با شما تماس بگیرند.`,
    label: 'ثبت درخواست',
  },
};

export function consultCopy(type: string) {
  return CONSULT_COPY[type] || CONSULT_COPY.general;
}
