import { NextResponse, type NextRequest } from 'next/server';
import { GATED_ROUTES } from '@/lib/features';

/** Disabled features: their routes redirect to the shop instead of showing a dead page. */
export function middleware(req: NextRequest) {
  const p = req.nextUrl.pathname;
  for (const [prefix, on] of GATED_ROUTES) {
    if (!on && (p === prefix || p.startsWith(prefix + '/'))) {
      const url = req.nextUrl.clone();
      url.pathname = '/shop';
      url.search = '';
      return NextResponse.redirect(url);
    }
  }
  return NextResponse.next();
}

export const config = { matcher: [
  '/builder/:path*', '/demo/:path*', '/projects/:path*', '/solutions/:path*',
  '/downloads/:path*', '/consult/:path*', '/club/:path*', '/account/club/:path*',
  '/hookah-builder/:path*',
  '/taste-test/:path*',
  '/guide/hookah/:path*',
  '/account/wallet/:path*',
  '/account/taste/:path*',
  '/account/wholesale/:path*', '/account/business/:path*',
] };
