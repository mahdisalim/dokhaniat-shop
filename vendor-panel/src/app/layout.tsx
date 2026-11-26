import type { Metadata } from 'next';
import '@/styles/globals.css';
import '@/styles/panel.css';
import { BRAND } from '@/lib/brand';
import Header from '@/components/Header';

export const metadata: Metadata = {
  title: `پنل فروشندگان | ${BRAND.name}`,
  robots: { index: false, follow: false },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="fa" dir="rtl" data-brand-theme={BRAND.theme}>
      <body>
        <Header />
        <main className="container vp-main">{children}</main>
      </body>
    </html>
  );
}
