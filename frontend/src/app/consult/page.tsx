import InlineLoginGate from '@/components/auth/InlineLoginGate';
import type { Metadata } from 'next';
import { Suspense } from 'react';
import ConsultClient from './ConsultClient';
import Breadcrumb from '@/components/sections/Breadcrumb';
import '@/styles/sections.css';

export const metadata: Metadata = {
  title: 'استعلام، خرید عمده و همکاری',
  description: 'فرم کوتاه استعلام کالا، خرید عمده و درخواست همکاری فروشندگان.',
};

export default function ConsultPage() {
  return (
    <div className="stack sec-page consult-page">
      <Breadcrumb items={[{ label: 'استعلام و درخواست' }]} />
      <Suspense fallback={<div className="card skeleton" style={{ height: 420 }} />}>
        <InlineLoginGate reason="consult"><ConsultClient /></InlineLoginGate>
      </Suspense>
    </div>
  );
}
