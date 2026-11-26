import { FEATURES } from '@/lib/features';
import LegacyHome from '@/components/home/LegacyHome';
import MarketplaceHome from '@/components/home/MarketplaceHome';

export const dynamic = 'force-dynamic';
export const revalidate = 0;

/** Home: the config-driven marketplace home; the legacy solutions home only behind FEATURE_SMART_PLANNER. */
export default async function HomePage() {
  return FEATURES.smartPlanner ? <LegacyHome /> : <MarketplaceHome />;
}
