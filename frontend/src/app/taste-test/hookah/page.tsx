import type { Metadata } from 'next';
import TasteTestRunner from '@/components/taste/TasteTestRunner';

export const metadata: Metadata = {
  title: 'راهنمای انتخاب قلیان',
  description: 'پیشنهاد قلیان و طعم تنباکو بر پایهٔ پاسخ‌های شما و کالاهای واقعاً موجود.',
};

export default function HookahTasteTestPage() {
  return <TasteTestRunner testKey="hookah" />;
}
