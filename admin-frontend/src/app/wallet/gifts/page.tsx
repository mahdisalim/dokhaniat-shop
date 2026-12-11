import { notFound } from 'next/navigation';
import WalletGiftsClient from './WalletGiftsClient';

const enabled = (value: string | undefined) => ['1', 'true', 'yes', 'on'].includes((value || '').toLowerCase());

export default function WalletGiftsPage() {
  if (!enabled(process.env.NEXT_PUBLIC_FEATURE_WALLET) || !enabled(process.env.NEXT_PUBLIC_FEATURE_WALLET_GIFTS)) {
    notFound();
  }
  return <WalletGiftsClient />;
}
