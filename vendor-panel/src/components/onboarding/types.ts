import type { Profile } from '@/lib/api';

export type SectionKey = 'identity' | 'store' | 'licenses' | 'finance' | 'operations';
export const SECTION_KEYS: SectionKey[] = ['identity', 'store', 'licenses', 'finance', 'operations'];
export type Review = 'pending' | 'approved' | 'rejected' | null;
export type SectionState = { label_fa: string; complete: boolean; missing: string[]; review: Review; review_fa: string; reason: string; editable: boolean };
export type Doc = {
  id: number; kind: string; title: string; license_id: number | null; status: 'submitted' | 'approved' | 'rejected'; status_fa: string;
  reject_reason: string; mime: string; size_bytes: number; original_name: string; has_file: boolean; file_url: string | null; created_at: string;
};
export type License = {
  id: number; type: string; type_fa: string; required: boolean; number: string; issuer: string; issued_at: string | null;
  expires_at: string | null; days_left: number | null; status: 'submitted' | 'approved' | 'rejected'; status_fa: string; reject_reason: string; documents: Doc[];
};
export type LicenseType = { key: string; label_fa: string; required: boolean };
export type Warehouse = { title: string; province: string; city: string; address: string; postal_code: string; phone: string };
export type Onboarding = {
  profile: Profile;
  identity: { entity_type: 'person' | 'company'; first_name: string; last_name: string; national_id_set: boolean; national_id_masked: string;
    company_name: string; company_national_id: string; company_reg_no: string };
  store: { shop_name_fa: string; slug: string; description_fa: string; contact_name: string; phone: string; email: string; landline: string;
    city: string; address: string; postal_code: string; logo_url: string | null; warehouse: Warehouse | null };
  licenses: License[];
  license_types: LicenseType[];
  documents: Doc[];
  finance: { iban_set: boolean; iban_masked: string; holder_name: string; bank_name: string };
  operations: { sales_mode: string; delivery_modes: string[]; pickup_address: string; pickup_postal_code: string; coverage_cities: string[]; shipping_note_fa: string };
  postal_warnings: string[];
  sections: Record<SectionKey, SectionState>;
  can_submit: boolean; can_sell: boolean; selling_blocked_reason: string; selling_blocked_fa: string;
  limits: { doc_max_mb: number; logo_max_mb: number };
};

export const IR_CITIES = [
  'تهران', 'مشهد', 'اصفهان', 'کرج', 'شیراز', 'تبریز', 'قم', 'اهواز', 'کرمانشاه', 'ارومیه', 'رشت', 'زاهدان', 'همدان', 'کرمان', 'یزد',
  'اردبیل', 'بندرعباس', 'اراک', 'زنجان', 'سنندج', 'قزوین', 'خرم‌آباد', 'گرگان', 'ساری', 'بجنورد', 'بوشهر', 'بیرجند', 'ایلام',
  'شهرکرد', 'سمنان', 'یاسوج',
];
