/** Inline stroke icons for sections/subsections (no icon font, no emoji). */
const P: Record<string, string[]> = {
  building: ['M4 21V5a1 1 0 0 1 1-1h8a1 1 0 0 1 1 1v16', 'M14 9h5a1 1 0 0 1 1 1v11', 'M3 21h18', 'M8 8h2M8 12h2M8 16h2M17 13h0M17 17h0'],
  dashboard: ['M4 5h16v11H4z', 'M8 20h8', 'M12 16v4', 'M7 12l3-3 2 2 4-4'],
  home: ['M4 10.5 12 4l8 6.5V20a1 1 0 0 1-1 1h-5v-6h-4v6H5a1 1 0 0 1-1-1z'],
  hotel: ['M3 20V8', 'M3 14h18v6', 'M21 14v-2a3 3 0 0 0-3-3h-7v5', 'M7 11.5a1.5 1.5 0 1 0 0-.01'],
  switch: ['M7 3h10a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z', 'M12 7v5', 'M9 15h6'],
  module: ['M6 6h12v12H6z', 'M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4', 'M10 10h4v4h-4z'],
  energy: ['M13 2 5 13h6l-1 9 8-11h-6z'],
  shield: ['M12 3 5 6v5c0 4.5 3 8.3 7 10 4-1.7 7-5.5 7-10V6z', 'M9 12l2 2 4-4'],
  sparkle: ['M12 3l1.8 4.7L18.5 9.5l-4.7 1.8L12 16l-1.8-4.7L5.5 9.5l4.7-1.8z', 'M18 15l.9 2.1L21 18l-2.1.9L18 21l-.9-2.1L15 18l2.1-.9z'],
  lock: ['M6 11h12v10H6z', 'M8.5 11V8a3.5 3.5 0 0 1 7 0v3', 'M12 15v2'],
  factory: ['M3 21V10l6 4V10l6 4V6h4l2 3v12z', 'M3 21h18', 'M7 18h2M12 18h2M17 18h1'],
  sensor: ['M12 13a1 1 0 1 0 0-.01', 'M8.5 9.5a5 5 0 0 0 0 7', 'M15.5 9.5a5 5 0 0 1 0 7', 'M5.6 6.6a9 9 0 0 0 0 12.8', 'M18.4 6.6a9 9 0 0 1 0 12.8'],
  people: ['M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6z', 'M3 20c.8-3.2 3.1-5 6-5s5.2 1.8 6 5', 'M16 4.5a3 3 0 0 1 0 6', 'M18 15c1.5.6 2.6 2.2 3 5'],
  asset: ['M3 7l9-4 9 4-9 4z', 'M3 7v10l9 4 9-4V7', 'M12 11v10'],
  folder: ['M3 6a1 1 0 0 1 1-1h5l2 2h9a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z', 'M8 13l2.5 2.5L16 11'],
  sun: ['M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8z', 'M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4'],
  battery: ['M3 8h15a1 1 0 0 1 1 1v6a1 1 0 0 1-1 1H3z', 'M21 10.5v3', 'M10 9.5 8 12h3l-2 2.5'],
  panel: ['M4 15 7 5h10l3 10z', 'M5.5 10h13', 'M10 5l-1 10M14 5l1 10', 'M12 15v4M8 21h8'],
  sunhome: ['M3 12 10 6l7 6v8H3z', 'M8 20v-4h4v4', 'M19 3v1.5M22 6h-1.5M21.1 3.9l-1 1', 'M19 9a3 3 0 0 0-2.6-3'],
  // Generic product-family icons used by vertical content packs (names are config values)
  cigarette: ['M2 14h15v4H2z', 'M17 14h2v4h-2z', 'M21 14v4', 'M15 10c0-2 2-2 2-4', 'M18.5 10c0-2 2-2 2-4'],
  cigar: ['M3 15.5 17 9.5a2.5 2.5 0 0 1 2 4.6L5 20a1.6 1.6 0 0 1-2-.9z', 'M8 13.4l1.6 3.8', 'M10 12.5l1.6 3.8', 'M19 6c0-1.5 1.5-1.5 1.5-3'],
  hookah: ['M12 2v3', 'M9 5h6l-1 3h-4z', 'M12 8v5', 'M10 11h4', 'M8.5 16a3.5 3.5 0 0 0 7 0c0-1.7-1.6-3-3.5-3s-3.5 1.3-3.5 3z', 'M8 21h8', 'M14 12c3 0 5 1 5 4v3'],
  vape: ['M9 3h6v4H9z', 'M8 7h8v13a1 1 0 0 1-1 1H9a1 1 0 0 1-1-1z', 'M12 11v4', 'M12 18h0'],
  pipe: ['M3 9h7c1 0 1.5.5 2 1.2l1 1.3', 'M12.5 11h7v4a4 4 0 0 1-4 4h0a4 4 0 0 1-3.5-2.1z', 'M16 8c0-1.5 1.5-1.5 1.5-3'],
  lighter: ['M7 9h10v12H7z', 'M9 9V6h4v3', 'M15 6c0-1.6 1.5-2.4 1.5-4 1 .8 1.5 2 1.5 3a1.5 1.5 0 0 1-3 1z', 'M10 13h4'],
  leaf: ['M5 19C5 10 11 4 20 4c0 9-6 15-15 15z', 'M5 19 14 10', 'M9 15h4M11 13v-3'],
  ashtray: ['M3 13h18l-2 6H5z', 'M8 13v-1M16 13v-1', 'M12 10c0-2 2-2 2-4'],
  bottle: ['M10 2h4v4l2 3v12a1 1 0 0 1-1 1H9a1 1 0 0 1-1-1V9l2-3z', 'M8 13h8'],
  coal: ['M5 15l3-5h8l3 5-3 5H8z', 'M10 13h4'],
  paper: ['M5 4h14v16H5z', 'M8 8h8M8 12h8M8 16h5'],
  truck: ['M2 6h12v10H2z', 'M14 10h4l3 3v3h-7', 'M6 19a2 2 0 1 0 0-.01M17 19a2 2 0 1 0 0-.01'],
  store: ['M3 9l2-5h14l2 5', 'M4 9v11h16V9', 'M3 9h18', 'M9 20v-6h6v6'],
  badge: ['M12 2l2.4 2.1 3.1-.4.7 3.1 2.7 1.6-1.3 2.9 1.3 2.9-2.7 1.6-.7 3.1-3.1-.4L12 22l-2.4-2.1-3.1.4-.7-3.1-2.7-1.6 1.3-2.9-1.3-2.9 2.7-1.6.7-3.1 3.1.4z', 'M9 12l2 2 4-4'],
  gift: ['M3 9h18v4H3z', 'M5 13v8h14v-8', 'M12 9v12', 'M12 9C10 9 8 8 8 6.5S10 4 12 9c2-5 4-4 4-2.5S14 9 12 9'],
  box: ['M3 7l9-4 9 4v10l-9 4-9-4z', 'M3 7l9 4 9-4', 'M12 11v10'],
  default: ['M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z'],
};

export default function SectionIcon({ name, size = 24, className = '' }: { name?: string | null; size?: number; className?: string }) {
  const paths = P[(name || '').trim()] || P.default;
  return (
    <svg
      className={`section-icon ${className}`}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {paths.map((d, i) => <path key={i} d={d} />)}
    </svg>
  );
}
