'use client';
import { useCallback, useRef, useState } from 'react';

type Props = { images: string[]; alt: string };

export default function Gallery({ images, alt }: Props) {
  const pics = images.length ? images : ['/images/placeholders/product-demo.png?v=2'];
  const [idx, setIdx] = useState(0);
  const [zoom, setZoom] = useState(false);
  const startX = useRef<number | null>(null);

  const go = useCallback((n: number) => {
    setIdx(((n % pics.length) + pics.length) % pics.length);
  }, [pics.length]);

  function onTouchStart(e: React.TouchEvent) {
    startX.current = e.touches[0].clientX;
  }
  function onTouchEnd(e: React.TouchEvent) {
    if (startX.current == null) return;
    const dx = e.changedTouches[0].clientX - startX.current;
    startX.current = null;
    if (Math.abs(dx) < 40) return;
    if (dx > 0) go(idx + 1); else go(idx - 1);
  }

  return (
    <>
      <div
        className="gallery"
        onTouchStart={onTouchStart}
        onTouchEnd={onTouchEnd}
        role="region"
        aria-roledescription="carousel"
        aria-label={alt}
      >
        <div className="gallery-track" style={{ transform: `translateX(${-idx * 100}%)` }}>
          {pics.map((src, i) => (
            <div key={src + i}>
              <img
                src={src}
                alt={`${alt} — ${i + 1}`}
                loading={i === 0 ? 'eager' : 'lazy'}
                width={800}
                height={600}
                onClick={() => setZoom(true)}
                style={{ cursor: 'zoom-in' }}
              />
            </div>
          ))}
        </div>
        {pics.length > 1 && (
          <>
            <button type="button" className="gallery-nav prev" aria-label="قبلی" onClick={() => go(idx - 1)}>‹</button>
            <button type="button" className="gallery-nav next" aria-label="بعدی" onClick={() => go(idx + 1)}>›</button>
            <div className="gallery-dots" role="tablist">
              {pics.map((_, i) => (
                <button key={i} type="button" className={i === idx ? 'active' : ''} aria-label={`تصویر ${i + 1}`} aria-selected={i === idx} onClick={() => go(i)} />
              ))}
            </div>
          </>
        )}
      </div>
      {zoom && (
        <div className="zoom-overlay" onClick={() => setZoom(false)} role="dialog" aria-modal="true">
          <img src={pics[idx]} alt={alt} />
          <button type="button" className="btn" onClick={() => setZoom(false)}>بستن</button>
        </div>
      )}
    </>
  );
}
