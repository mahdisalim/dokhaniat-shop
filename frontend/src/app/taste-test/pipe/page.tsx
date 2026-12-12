import type { Metadata } from 'next';
import TasteTestRunner from '@/components/taste/TasteTestRunner';

export const metadata: Metadata = {
  title: 'راهنمای انتخاب پیپ',
  description: 'پیشنهاد پیپ و توتون بر پایهٔ پاسخ‌های شما و کالاهای واقعاً موجود.',
};

export default function PipeTasteTestPage() {
  return <TasteTestRunner testKey="pipe" />;
}
