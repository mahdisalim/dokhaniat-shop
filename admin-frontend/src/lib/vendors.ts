export const VENDOR_STATUS_FA: Record<string, string> = { pending: 'در انتظار بررسی', approved: 'تأیید شده', suspended: 'تعلیق', rejected: 'رد شده' };
export const MODE_FA: Record<string, string> = { platform_shipping: 'ارسال مرکزی', vendor_shipping: 'ارسال فروشنده', in_person_pickup: 'تحویل حضوری' };
export const SALES_FA: Record<string, string> = { retail_only: 'خرده‌فروشی', wholesale_only: 'عمده‌فروشی', both: 'خرده و عمده' };
export type VendorProfile = {
  id: number; user_id: number; shop_name_fa: string; slug: string; contact_name: string; phone: string; email: string;
  city: string; address: string; description_fa: string; sales_mode: string; delivery_modes: string[]; pickup_address: string;
  status: string; status_fa: string; catalog_vendor_id: number | null; admin_note?: string; created_at: string | null;
  approved_at: string | null; open_suborders?: number;
};
/** The vendor ecosystem is a separate deploy unit; a 502/503 means it is not running or unreachable. */
export function vendorErr(e: unknown): string {
  const err = e as { status?: number; message?: string };
  if (err?.status && err.status >= 502) return 'سرویس فروشندگان در دسترس نیست (استک جداگانهٔ فروشندگان را بررسی کنید).';
  return String(err?.message || e);
}
