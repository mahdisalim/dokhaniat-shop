export function safeJsonLd(value: unknown): string;
export function productOffer(priceToman: number | null | undefined, availability: string): {
  '@type': 'Offer';
  price?: number;
  priceCurrency: 'IRR';
  availability: string;
};
