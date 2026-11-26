import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'تکمیل خرید',
  robots: { index: false, follow: true },
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
