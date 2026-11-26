/** @type {import('next').NextConfig} */
const nextConfig = {
  output: 'standalone',
  poweredByHeader: false,
  // Product photos are pre-encoded (webp q90 + originals) and served with native
  // <img srcSet>. next/image is not used, so the default quality=75 optimizer
  // cannot over-compress the gallery or cards.
  async redirects() {
    return [
      { source: '/guide', destination: '/faq', permanent: true },
      { source: '/downloads', destination: '/faq', permanent: true },
      { source: '/download', destination: '/faq', permanent: true },
      { source: '/help', destination: '/faq', permanent: true },
      { source: '/support/guides', destination: '/faq', permanent: true },
      { source: '/support/downloads', destination: '/faq', permanent: true },
    ];
  },
};
export default nextConfig;
