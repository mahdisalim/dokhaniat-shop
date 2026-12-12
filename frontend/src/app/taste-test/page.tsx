import type { Metadata } from 'next';
import TasteTestRunner from '@/components/taste/TasteTestRunner';

export const metadata: Metadata = {
  title: 'تست طعم‌شناسی',
  description: 'با چند پاسخ کوتاه، سلیقهٔ مصرف خود را ببینید و پیشنهادهای موجود را بررسی کنید.',
};

export default function TasteTestPage() {
  return <TasteTestRunner testKey="general" />;
}
