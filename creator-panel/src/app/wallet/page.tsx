import { notFound } from 'next/navigation';
import WalletClient from './WalletClient';

const walletEnabled = process.env.NEXT_PUBLIC_FEATURE_WALLET === 'true'
  && process.env.NEXT_PUBLIC_FEATURE_WALLET_CREATOR === 'true';

export default function WalletPage() {
  if (!walletEnabled) notFound();
  return <WalletClient />;
}
