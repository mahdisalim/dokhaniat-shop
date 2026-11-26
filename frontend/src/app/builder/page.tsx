import BuilderClient from './BuilderClient';
import Breadcrumb from '@/components/sections/Breadcrumb';
import { fetchBuilderMeta } from '@/lib/server-catalog';
import '@/styles/sections.css';

export default async function BuilderPage() {
  const meta = await fetchBuilderMeta();
  return (
    <div className="stack">
      <Breadcrumb
        items={[
          { label: 'ساختمان هوشمند', href: '/category/smart-building' },
          { label: 'خانه هوشمند', href: '/category/smart-building/smart-home' },
          { label: 'خانهٔ هوشمند من' },
        ]}
      />
      <BuilderClient initialMeta={meta} />
    </div>
  );
}
