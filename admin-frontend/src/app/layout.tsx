import type { Metadata } from 'next';
import { ToastProvider } from '@/context/ToastContext';
import { ConfirmProvider } from '@/context/ConfirmContext';
import AdminShell from '@/components/AdminShell';
import '@/styles/globals.css';
import '@/styles/admin.css';

export const metadata: Metadata = {
  title: 'I-sense Admin',
  description: 'پنل مدیریت فروشگاه آی‌سنس',
  icons: { icon: '/images/logo.png' },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="fa" dir="rtl">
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
