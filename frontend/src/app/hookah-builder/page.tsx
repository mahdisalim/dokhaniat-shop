import type { Metadata } from 'next';
import HookahBuilderClient from '@/components/shop/HookahBuilderClient';

export const metadata: Metadata = {
  title: 'ست‌ساز قلیان',
  description: 'ساخت و ذخیرهٔ ست قلیان با قطعات و پیشنهادهای واقعی فروشگاه.',
};

export default function HookahBuilderPage() {
  return <HookahBuilderClient />;
}
