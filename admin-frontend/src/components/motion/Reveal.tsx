'use client';
import { useEffect, useRef, useState, type CSSProperties, type JSX, type ReactNode } from 'react';

type Props = {
  children: ReactNode;
  className?: string;
  as?: keyof JSX.IntrinsicElements;
  delay?: number;
  style?: CSSProperties;
};

/** Lightweight scroll-reveal via IntersectionObserver. Honors prefers-reduced-motion. */
export default function Reveal({ children, className = '', as = 'div', delay = 0, style }: Props) {
  const ref = useRef<HTMLElement | null>(null);
  const [on, setOn] = useState(false);
  const Tag = as as any;

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduce) {
      setOn(true);
      return;
    }
    const io = new IntersectionObserver(
      ([e]) => {
        if (e.isIntersecting) {
          setOn(true);
          io.disconnect();
        }
      },
      { threshold: 0.12, rootMargin: '0px 0px -8% 0px' },
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);

  return (
    <Tag
      ref={ref}
      className={`reveal ${on ? 'reveal-on' : ''} ${className}`.trim()}
      style={{ ...(style || {}), transitionDelay: on ? `${delay}ms` : undefined }}
    >
      {children}
    </Tag>
  );
}
