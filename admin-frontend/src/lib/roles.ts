/** Marketplace roles (Phase 0). Mirrors app/roles.py in each backend service. "admin" is a legacy alias. */
export const ROLES = ['super_admin', 'vendor', 'content_creator', 'customer'] as const;
export type Role = (typeof ROLES)[number];

export const ROLE_FA: Record<string, string> = {
  super_admin: 'مدیر کل',
  admin: 'مدیر کل',
  vendor: 'فروشنده',
  content_creator: 'تولیدکنندهٔ محتوا',
  customer: 'مشتری',
};

export function isSuperAdmin(role: string | null | undefined): boolean {
  return role === 'super_admin' || role === 'admin';
}
