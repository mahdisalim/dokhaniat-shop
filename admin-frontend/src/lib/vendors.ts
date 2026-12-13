import { authFetch } from '@/lib/api';

export const VENDOR_STATUS_FA: Record<string, string> = {
  draft: 'در حال تکمیل', submitted: 'در انتظار بررسی', needs_changes: 'نیاز به اصلاح',
  approved: 'تأیید شده', rejected: 'رد شده', suspended: 'تعلیق',
};
export const VENDOR_STATUS_ORDER = ['submitted', 'needs_changes', 'approved', 'draft', 'suspended', 'rejected'];
export const MODE_FA: Record<string, string> = {
  vendor_direct: 'ارسال فروشنده', in_person_pickup: 'تحویل حضوری', platform_fulfilment: 'ارسال یکجا توسط فروشگاه', platform_warehouse: 'انبار فروشگاه',
  vendor_shipping: 'ارسال فروشنده', platform_shipping: 'ارسال مرکزی',
};
export const SALES_FA: Record<string, string> = { retail_only: 'خرده‌فروشی', wholesale_only: 'عمده‌فروشی', both: 'خرده و عمده' };
export type VendorProfile = {
  id: number; user_id: number; shop_name_fa: string; slug: string; contact_name: string; phone: string; email: string;
  city: string; address: string; description_fa: string; sales_mode: string; delivery_modes: string[]; pickup_address: string;
  status: string; status_fa: string; catalog_vendor_id: number | null; admin_note?: string; created_at: string | null;
  approved_at: string | null; submitted_at?: string | null; review_round?: number; entity_type?: string; landline?: string;
  logo_url?: string | null; selling_blocked_reason?: string; can_sell?: boolean; open_suborders?: number;
};

export type SectionKey = 'identity' | 'store' | 'licenses' | 'finance' | 'operations';
export const SECTION_KEYS: SectionKey[] = ['identity', 'store', 'licenses', 'finance', 'operations'];
export type Decision = 'approved' | 'rejected';
export type SectionState = { label_fa: string; complete: boolean; missing: string[]; review: 'pending' | Decision | null; review_fa: string; reason: string; editable: boolean };
export type VDoc = { id: number; kind: string; title: string; license_id: number | null; status: 'submitted' | Decision; status_fa: string; reject_reason: string;
  mime: string; size_bytes: number; original_name: string; has_file: boolean; file_url: string | null; created_at: string | null; reviewed_at: string | null };
export type VLicense = { id: number; type: string; type_fa: string; required: boolean; number: string; issuer: string; issued_at: string | null; expires_at: string | null;
  days_left: number | null; status: 'submitted' | Decision; status_fa: string; reject_reason: string; documents: VDoc[] };
export type AuditRow = { id: number; action: string; entity: string; entity_id: number | null; actor_user_id: number | null; actor_role: string; diff: Record<string, unknown>; created_at: string | null };
export type VendorOnboarding = {
  profile: VendorProfile;
  identity: { entity_type: string; first_name: string; last_name: string; national_id_set: boolean; national_id_masked: string; company_name: string; company_national_id: string; company_reg_no: string };
  store: { shop_name_fa: string; slug: string; description_fa: string; contact_name: string; phone: string; email: string; landline: string; city: string; address: string; postal_code: string; logo_url: string | null;
    warehouse: { title: string; province: string; city: string; address: string; postal_code: string; phone: string } | null };
  licenses: VLicense[]; license_types: { key: string; label_fa: string; required: boolean }[]; documents: VDoc[];
  finance: { iban_set: boolean; iban_masked: string; holder_name: string; bank_name: string };
  operations: { sales_mode: string; delivery_modes: string[]; pickup_address: string; pickup_postal_code: string; coverage_cities: string[]; shipping_note_fa: string };
  postal_warnings: string[];
  sections: Record<SectionKey, SectionState>; can_submit: boolean; can_sell: boolean; selling_blocked_reason: string; selling_blocked_fa: string;
  audit: AuditRow[];
};

export const AUDIT_FA: Record<string, string> = {
  migrated_to_onboarding: 'انتقال به ثبت‌نام جدید (فاز ۲)', application_started: 'شروع درخواست', identity_saved: 'ذخیرهٔ هویت', store_saved: 'ذخیرهٔ فروشگاه',
  finance_saved: 'ذخیرهٔ اطلاعات مالی', operations_saved: 'ذخیرهٔ شیوهٔ فروش', logo_uploaded: 'بارگذاری لوگو', license_added: 'افزودن مجوز',
  license_edited: 'ویرایش مجوز', license_deleted: 'حذف مجوز', document_uploaded: 'بارگذاری مدرک', document_deleted: 'حذف مدرک', document_viewed: 'مشاهدهٔ مدرک',
  submitted: 'ارسال برای بررسی', section_approved: 'تأیید بخش', section_rejected: 'رد بخش', document_approved: 'تأیید مدرک', document_rejected: 'رد مدرک',
  license_approved: 'تأیید مجوز', license_rejected: 'رد مجوز', license_corrected: 'اصلاح مجوز توسط مدیر', changes_requested: 'درخواست اصلاح',
  approved: 'تأیید فروشنده', rejected: 'رد درخواست', suspended: 'تعلیق', reactivated: 'فعال‌سازی مجدد', selling_blocked: 'توقف خودکار فروش',
  selling_unblocked: 'رفع توقف فروش', license_reminder: 'یادآوری انقضا', revealed_national_id: 'مشاهدهٔ کد ملی', revealed_iban: 'مشاهدهٔ شبا',
  catalog_synced: 'همگام‌سازی کاتالوگ',
};

/** The vendor ecosystem is a separate deploy unit; a 502/503 means it is not running or unreachable. */
export function vendorErr(e: unknown): string {
  const err = e as { status?: number; message?: string };
  if (err?.status && err.status >= 502) return 'سرویس فروشندگان در دسترس نیست (استک جداگانهٔ فروشندگان را بررسی کنید).';
  return String(err?.message || e);
}

/** Private KYC files are only served with the admin's token: fetch as a blob, return an object URL. */
export async function privateFileUrl(path: string): Promise<string> {
  const r = await authFetch(path);
  if (!r.ok) throw new Error('دریافت فایل ناموفق بود');
  return URL.createObjectURL(await r.blob());
}

const G2J = (gy: number, gm: number, gd: number): [number, number, number] => {
  const div = (a: number, b: number) => Math.floor(a / b);
  const gdm = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334];
  const gy2 = gm > 2 ? gy + 1 : gy;
  let days = 355666 + 365 * gy + div(gy2 + 3, 4) - div(gy2 + 99, 100) + div(gy2 + 399, 400) + gd + gdm[gm - 1];
  let jy = -1595 + 33 * div(days, 12053); days %= 12053; jy += 4 * div(days, 1461); days %= 1461;
  if (days > 365) { jy += div(days - 1, 365); days = (days - 1) % 365; }
  const jm = days < 186 ? 1 + div(days, 31) : 7 + div(days - 186, 30);
  return [jy, jm, 1 + (days < 186 ? days % 31 : (days - 186) % 30)];
};
const JM = ['فروردین', 'اردیبهشت', 'خرداد', 'تیر', 'مرداد', 'شهریور', 'مهر', 'آبان', 'آذر', 'دی', 'بهمن', 'اسفند'];
/** ISO date (YYYY-MM-DD) -> Jalali text, no timezone shift. */
export function jalaliDate(iso?: string | null): string {
  if (!iso) return '—';
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number);
  if (!y || !m || !d) return '—';
  const [jy, jm, jd] = G2J(y, m, d);
  return `${jd.toLocaleString('fa-IR')} ${JM[jm - 1]} ${jy.toLocaleString('fa-IR', { useGrouping: false })}`;
}
