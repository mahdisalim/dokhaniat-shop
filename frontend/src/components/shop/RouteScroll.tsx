'use client';

import { useLayoutEffect } from 'react';
import { usePathname } from 'next/navigation';

let lastWasPop = false;
const positions = new Map<string, number>();

if (typeof window !== 'undefined') {
  window.addEventListener('popstate', () => { lastWasPop = true; });
}

function scrollToY(y: number) {
  const html = document.documentElement;
  const prev = html.style.scrollBehavior;
  html.style.scrollBehavior = 'auto';
  window.scrollTo({ top: y, left: 0, behavior: 'instant' as ScrollBehavior });
  html.style.scrollBehavior = prev;
}

/**
 * Next.js App Router often keeps window scroll when staying on the same
 * dynamic segment (e.g. /product/1 → /product/2). Scroll to top on push;
 * restore the previous position on Back/Forward.
 */
export default function RouteScroll() {
  const pathname = usePathname();

  useLayoutEffect(() => {
    const pop = lastWasPop;
    lastWasPop = false;
    if (pop) {
      const y = positions.get(pathname);
      if (typeof y === 'number') scrollToY(y);
    } else if (typeof window !== 'undefined' && window.location.hash) {
      const id = decodeURIComponent(window.location.hash.slice(1));
      const el = id ? document.getElementById(id) : null;
      if (el) el.scrollIntoView();
      else scrollToY(0);
    } else {
      scrollToY(0);
    }
    return () => {
      positions.set(pathname, window.scrollY);
    };
  }, [pathname]);

  return null;
}
