import type { Metadata } from 'next';
import { Suspense } from 'react';
import ConsultClient from './ConsultClient';
import Breadcrumb from '@/components/sections/Breadcrumb';
import '@/styles/sections.css';

export const metadata: Metadata = {
  title: 'درخواست مشاوره و استعلام',
  description: 'فرم کوتاه مشاوره و استعلام قیمت برای خانه و ساختمان هوشمند، BMS، هتل، دستگیره هوشمند، پروژه‌های صنعتی و نیروگاه خورشیدی.',
};

export default function ConsultPage() {
  return (
    <div className="stack sec-page consult-page">
      <Breadcrumb items={[{ label: 'درخواست مشاوره' }]} />
      <Suspense fallback={<div className="card skeleton" style={{ height: 420 }} />}>
        <ConsultClient />
      </Suspense>
    </div>
  );
}
