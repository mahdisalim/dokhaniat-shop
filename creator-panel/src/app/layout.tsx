import type { Metadata, Viewport } from 'next';
import '@/styles/globals.css';
import '@/design/tokens.css';
import '@/styles/panel.css';
import { BRAND, bk, THEME_COLOR } from '@/lib/brand';
import Header from '@/components/Header';

export const viewport: Viewport = {
  themeColor: THEME_COLOR,
  width: 'device-width',
  initialScale: 1,
};

export const metadata: Metadata = {
  title: `پنل تولیدکنندگان | ${BRAND.name}`,
  robots: { index: false, follow: false },
  icons: { icon: BRAND.logo },
  description: 'پنل تولیدکنندگان: مدیریت پروفایل و محتوا',
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html
      lang="fa"
      dir="rtl"
      data-brand-theme={BRAND.theme}
      data-brand-key={BRAND.key}
      suppressHydrationWarning
    >
      <head>
        {/* dark mode before first paint: saved choice, else the system setting */}
        <script
          dangerouslySetInnerHTML={{
            __html: `try{var t=localStorage.getItem(${JSON.stringify(bk('theme'))});if(t!=='dark'&&t!=='light')t=matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';document.documentElement.setAttribute('data-theme',t)}catch(e){}`,
          }}
        />
      </head>
      <body>
        <Header />
        <main className="container vp-main">{children}</main>
      </body>
    </html>
  );
}
