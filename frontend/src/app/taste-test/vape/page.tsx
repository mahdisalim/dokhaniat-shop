import type { Metadata } from 'next';
import TasteTestRunner from '@/components/taste/TasteTestRunner';

export const metadata: Metadata = {
  title: 'راهنمای انتخاب ویپ',
  description: 'پیشنهاد ویپ و پاد بر پایهٔ پاسخ‌های شما و کالاهای واقعاً موجود.',
};

export default function VapeTasteTestPage() {
  return <TasteTestRunner testKey="vape" />;
}
