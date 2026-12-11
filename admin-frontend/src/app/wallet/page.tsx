import { notFound } from 'next/navigation';
import WalletAdminClient from './WalletAdminClient';

const enabled = (value: string | undefined) => ['1', 'true', 'yes', 'on'].includes((value || '').toLowerCase());

export default function WalletAdminPage() {
  if (!enabled(process.env.NEXT_PUBLIC_FEATURE_WALLET) ||
      !(enabled(process.env.NEXT_PUBLIC_FEATURE_WALLET_VENDOR) || enabled(process.env.NEXT_PUBLIC_FEATURE_WALLET_CREATOR))) {
    notFound();
  }
  return <WalletAdminClient />;
}
