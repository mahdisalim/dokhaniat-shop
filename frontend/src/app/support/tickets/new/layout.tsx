import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'ثبت تیکت',
  alternates: { canonical: '/support/tickets/new' },
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
