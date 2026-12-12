import type { Metadata, Viewport } from 'next';
import { ToastProvider } from '@/context/ToastContext';
import { ConfirmProvider } from '@/context/ConfirmContext';
import AdminShell from '@/components/AdminShell';
import '@/styles/globals.css';
import '@/design/tokens.css';
import '@/styles/admin.css';
import { BRAND, bk, THEME_COLOR } from '@/lib/brand';

export const viewport: Viewport = { themeColor: THEME_COLOR, width: 'device-width', initialScale: 1 };

export const metadata: Metadata = {
  title: { default: `داشبورد | ${BRAND.name}`, template: `%s | ${BRAND.name}` },
  description: `پنل مدیریت فروشگاه ${BRAND.name}`,
  icons: { icon: BRAND.logo },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="fa" dir="rtl" data-brand-theme={BRAND.theme} data-brand-key={BRAND.key} suppressHydrationWarning>
      <head>
        {/* dark mode before first paint: saved choice, else the system setting */}
        <script dangerouslySetInnerHTML={{ __html: `try{var t=localStorage.getItem(${JSON.stringify(bk('theme'))});if(t!=='dark'&&t!=='light')t=matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';document.documentElement.setAttribute('data-theme',t)}catch(e){}` }} />
      </head>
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
