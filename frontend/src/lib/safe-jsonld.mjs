/** Serialize JSON-LD without allowing a literal less-than sign to close its script tag. */
export function safeJsonLd(value) {
  return JSON.stringify(value).replace(/</g, '\\u003c');
}

/** Build a Schema.org Offer from the storefront's toman price. */
export function productOffer(priceToman, availability) {
  const price = typeof priceToman === 'number' && Number.isFinite(priceToman)
    ? Math.round(priceToman * 10)
    : undefined;
  return {
    '@type': 'Offer',
    ...(price === undefined ? {} : { price }),
    priceCurrency: 'IRR',
    availability,
  };
}
