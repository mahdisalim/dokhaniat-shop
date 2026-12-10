import type { Metadata, Viewport } from 'next';
import Header from '@/components/Header';
import { normalizeHeaderSite, type HeaderSite } from '@/lib/site';
import { fetchSite } from '@/lib/server-catalog';
import Footer, { type FooterSite } from '@/components/Footer';
import OrganizationJsonLd from '@/components/seo/OrganizationJsonLd';
import BottomNav from '@/components/BottomNav';
import MiniCart from '@/components/shop/MiniCart';
import ConsultFab from '@/components/shop/ConsultFab';
import RouteScroll from '@/components/shop/RouteScroll';
import AppErrorBoundary from '@/components/AppErrorBoundary';
import AuthSessionGuard from '@/components/AuthSessionGuard';
import ReferralCapture from '@/components/club/ReferralCapture';
import { ToastProvider } from '@/context/ToastContext';
import { CartUIProvider } from '@/context/CartUIContext';
import '@/styles/globals.css';
import '@/design/tokens.css';
import '@/styles/sections.css';
import '@/styles/marketplace.css';
import { t } from '@/lib/i18n';
import { BRAND, THEME_COLOR } from '@/lib/brand';
import { FEATURES } from '@/lib/features';

const BASE_URL = process.env.PUBLIC_BASE_URL || BRAND.shopUrl;

// #19: title template, metadataBase, Open Graph / Twitter defaults.
export const viewport: Viewport = { themeColor: THEME_COLOR, width: 'device-width', initialScale: 1 };

export const metadata: Metadata = {
  metadataBase: new URL(BASE_URL),
  title: { default: `${t.brand} | ${t.tagline}`, template: `%s | ${t.brand}` },
  description: t.tagline,
  applicationName: t.brand,
  icons: { icon: BRAND.logo, apple: '/images/logo.png?v=2' },
  alternates: { canonical: '/' },
  openGraph: {
    type: 'website',
    locale: 'fa_IR',
    siteName: t.brand,
    title: t.brand,
    description: t.tagline,
    url: '/',
    images: [{ url: '/images/logo.png?v=2', alt: t.brand }],
  },
  twitter: { card: 'summary', title: t.brand, description: t.tagline, images: ['/images/logo.png?v=2'] },
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const siteData = await fetchSite<{ site?: Partial<HeaderSite> & FooterSite }>();
  const initialSite = siteData?.site ? normalizeHeaderSite(siteData.site) : null;
  return (
    <html lang="fa" dir="rtl" data-brand-theme={BRAND.theme}>
      <head>
        <OrganizationJsonLd site={siteData?.site || null} baseUrl={BASE_URL} />
        <link rel="preload" href="/fonts/Vazirmatn-Regular.woff2" as="font" type="font/woff2" crossOrigin="anonymous" />
        <link rel="preload" href="/fonts/Vazirmatn-Bold.woff2" as="font" type="font/woff2" crossOrigin="anonymous" />
        <link rel="preload" href="/fonts/Vazirmatn-Medium.woff2" as="font" type="font/woff2" crossOrigin="anonymous" />
      </head>
      <body>
        <AppErrorBoundary>
          <AuthSessionGuard />
          <ToastProvider>
            <ReferralCapture />
            <CartUIProvider>
              <RouteScroll />
              <Header initialSite={initialSite} />
              <main className="container main-pad page-enter">{children}</main>
              <Footer initialSite={(siteData?.site as FooterSite | undefined) || null} />
              <BottomNav />
              <MiniCart />
              {FEATURES.consultFab && <ConsultFab />}
            </CartUIProvider>
          </ToastProvider>
        </AppErrorBoundary>
      </body>
    </html>
  );
}
