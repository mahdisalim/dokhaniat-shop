'use client';
import { useEffect, useRef, useState, type CSSProperties, type ElementType, type ReactNode } from 'react';

type Props = {
  children: ReactNode;
  className?: string;
  as?: ElementType;
  delay?: number;
  style?: CSSProperties;
  [aria: `aria-${string}`]: string | undefined;
};

/**
 * Progressive scroll hint. Content is ALWAYS visible by default (SSR, no-JS,
 * full-page screenshots, off-screen). Animation only enhances when JS runs
 * and the user has not requested reduced motion.
 */
export default function Reveal({ children, className = '', as = 'div', delay = 0, style, ...aria }: Props) {
  const ref = useRef<HTMLElement | null>(null);
  const [enhance, setEnhance] = useState(false);
  const Tag = as as any;

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduce) return;

    // Force-visible modes (screenshots / print)
    if (document.documentElement.dataset.shot === '1') return;

    const rect = el.getBoundingClientRect();
    const vh = window.innerHeight || 800;
    const alreadyInView = rect.top < vh * 0.95 && rect.bottom > 0;
    if (alreadyInView) {
      // Above-fold: optional one-shot fade, but never leave stuck at opacity 0
      el.style.setProperty('--reveal-delay', `${delay}ms`);
      setEnhance(true);
      return;
    }

    // Below-fold: lightly animate in when scrolled into view; stay visible otherwise
    const io = new IntersectionObserver(
      ([e]) => {
        if (e.isIntersecting) {
          el.style.setProperty('--reveal-delay', `${delay}ms`);
          setEnhance(true);
          io.disconnect();
        }
      },
      { threshold: 0.08, rootMargin: '40px 0px' },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [delay]);

  return (
    <Tag
      ref={ref}
      className={`reveal ${enhance ? 'reveal-enhance' : ''} ${className}`.trim()}
      style={style}
      {...aria}
    >
      {children}
    </Tag>
  );
}
