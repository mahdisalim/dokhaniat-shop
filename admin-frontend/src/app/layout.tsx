import type { Metadata, Viewport } from 'next';
import { ToastProvider } from '@/context/ToastContext';
import { ConfirmProvider } from '@/context/ConfirmContext';
import AdminShell from '@/components/AdminShell';
import '@/styles/globals.css';
import '@/design/tokens.css';
import '@/styles/admin.css';
import { BRAND, THEME_COLOR } from '@/lib/brand';

export const viewport: Viewport = { themeColor: THEME_COLOR, width: 'device-width', initialScale: 1 };

export const metadata: Metadata = {
  title: `${BRAND.name} | پنل مدیریت`,
  description: `پنل مدیریت فروشگاه ${BRAND.name}`,
  icons: { icon: '/images/logo.png?v=2' },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="fa" dir="rtl" data-brand-theme={BRAND.theme}>
      <body>
        <ToastProvider>
          <ConfirmProvider>
            <AdminShell>{children}</AdminShell>
          </ConfirmProvider>
        </ToastProvider>
      </body>
    </html>
  );
}
