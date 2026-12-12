import type { Metadata } from 'next';
import TasteProfileClient from '@/components/account/TasteProfileClient';

export const metadata: Metadata = {
  title: 'سلیقهٔ من',
  robots: { index: false, follow: false },
};

export default function TasteProfilePage() {
  return <TasteProfileClient />;
}
