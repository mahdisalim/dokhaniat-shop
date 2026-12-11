import { notFound } from 'next/navigation';
import WalletOffersClient from './WalletOffersClient';

const enabled = (value: string | undefined) => ['1', 'true', 'yes', 'on'].includes((value || '').toLowerCase());

export default function WalletOffersPage() {
  if (!enabled(process.env.NEXT_PUBLIC_FEATURE_WALLET) || !enabled(process.env.NEXT_PUBLIC_FEATURE_WALLET_OFFERS)) {
    notFound();
  }
  return <WalletOffersClient />;
}
