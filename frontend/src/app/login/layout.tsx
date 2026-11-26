import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'ورود به حساب',
  robots: { index: false, follow: true },
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
