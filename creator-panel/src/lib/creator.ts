import { api } from './api';
export type Profile = {
  id: number;
  display_name: string;
  slug: string;
  bio: string;
  background: string;
  avatar_key: string | null;
  topics: number[];
  content_kinds: string[];
  links: string[];
  status: string;
  review_note: string;
};
export const stateName: Record<string, string> = {
  draft: 'پیش‌نویس',
  submitted: 'در انتظار بررسی',
  approved: 'تأییدشده',
  needs_changes: 'نیاز به اصلاح',
  rejected: 'ردشده',
  suspended: 'معلق',
  published: 'منتشرشده',
  pending_review: 'در انتظار بررسی',
  processing: 'در حال پردازش',
  uploading: 'در حال بارگذاری',
};
export const creatorApi = <T>(path: string, method = 'GET', data?: unknown, headers?: HeadersInit) =>
  api<T>('/creator' + path, {
    method,
    body: data === undefined ? undefined : JSON.stringify(data),
    headers,
  });
