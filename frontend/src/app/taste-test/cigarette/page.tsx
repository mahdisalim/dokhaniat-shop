import type { Metadata } from 'next';
import TasteTestRunner from '@/components/taste/TasteTestRunner';

export const metadata: Metadata = {
  title: 'راهنمای انتخاب سیگار',
  description: 'پیشنهاد محصولات دستهٔ سیگار بر پایهٔ پاسخ‌های شما و کالاهای واقعاً موجود.',
};

export default function CigaretteTasteTestPage() {
  return <TasteTestRunner testKey="cigarette" />;
}
