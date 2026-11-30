import InlineLoginGate from '@/components/auth/InlineLoginGate';
import type { Metadata } from 'next';
import AccountShell from '@/components/account/AccountShell';

export const metadata: Metadata = {
  title: 'حساب کاربری',
  robots: { index: false, follow: false },
};

export default function AccountLayout({ children }: { children: React.ReactNode }) {
  return <InlineLoginGate reason="account"><AccountShell>{children}</AccountShell></InlineLoginGate>;
}
