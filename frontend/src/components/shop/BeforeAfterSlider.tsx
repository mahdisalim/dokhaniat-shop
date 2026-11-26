'use client';
import { useState } from 'react';

export default function BeforeAfterSlider({ before, after, caption }: { before: string; after: string; caption?: string }) {
  const [pos, setPos] = useState(50);
  return (
    <div className="stack" style={{ gap: 8 }}>
      <div style={{ position: 'relative', width: '100%', aspectRatio: '16/10', overflow: 'hidden', borderRadius: 12, userSelect: 'none' }}>
        <img src={after} alt="بعد" style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover' }} />
        <div style={{ position: 'absolute', inset: 0, width: `${pos}%`, overflow: 'hidden' }}>
          <img src={before} alt="قبل" style={{ width: `${10000 / Math.max(pos, 1)}%`, maxWidth: 'none', height: '100%', objectFit: 'cover', display: 'block' }} />
        </div>
        <input type="range" min={5} max={95} value={pos} onChange={(e) => setPos(Number(e.target.value))}
          style={{ position: 'absolute', left: 0, right: 0, bottom: 12, width: '90%', margin: '0 auto', display: 'block' }}
          aria-label="قبل و بعد" />
      </div>
      {caption && <p className="muted" style={{ margin: 0, fontSize: 13 }}>{caption}</p>}
    </div>
  );
}
