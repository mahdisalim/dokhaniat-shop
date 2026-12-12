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

// Catalog data is served by the runtime Docker network. Keep the storefront
// server-rendered at request time instead of trying to fetch that network
// during `next build` on CI or while creating the image.
export const dynamic = 'force-dynamic';

export const metadata: Metadata = {
  metadataBase: new URL(BASE_URL),
  title: { default: `${t.brand} | ${t.tagline}`, template: `%s | ${t.brand}` },
  description: t.tagline,
  applicationName: t.brand,
  icons: { icon: BRAND.logo, apple: BRAND.logo },
  alternates: { canonical: '/' },
  openGraph: {
    type: 'website',
    locale: 'fa_IR',
    siteName: t.brand,
    title: t.brand,
    description: t.tagline,
    url: '/',
    images: [{ url: BRAND.logo, alt: t.brand }],
  },
  twitter: { card: 'summary', title: t.brand, description: t.tagline, images: [BRAND.logo] },
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  let siteData: { site?: Partial<HeaderSite> & FooterSite } | null = null;
  let siteLoadFailed = false;
  try {
    siteData = await fetchSite<{ site?: Partial<HeaderSite> & FooterSite }>();
  } catch {
    // Keep the shared shell available when catalog/site settings are down.
    // The failure is visible to visitors rather than rendered as fake data.
    siteLoadFailed = true;
  }
  const initialSite = siteData?.site ? normalizeHeaderSite(siteData.site) : null;
  return (
    <html lang="fa" dir="rtl" data-brand-theme={BRAND.theme} data-brand-key={BRAND.key}>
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
              <main className="container main-pad page-enter">
                {siteLoadFailed && (
                  <p className="muted" role="alert" style={{ margin: '0 0 1rem' }}>
                    بارگذاری انجام نشد؛ دوباره تلاش کنید.
                  </p>
                )}
                {children}
              </main>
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
