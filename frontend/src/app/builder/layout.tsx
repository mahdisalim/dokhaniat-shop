import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'طراحی خانهٔ هوشمند من',
  alternates: { canonical: '/builder' },
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
