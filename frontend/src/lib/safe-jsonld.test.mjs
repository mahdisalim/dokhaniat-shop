import assert from 'node:assert/strict';
import test from 'node:test';
import { productOffer, safeJsonLd } from './safe-jsonld.mjs';

test('safeJsonLd escapes less-than signs and remains parseable JSON', () => {
  const output = safeJsonLd({ name: '</script><script>alert(1)</script>' });
  assert.equal(output.includes('</script>'), false);
  assert.deepEqual(JSON.parse(output), { name: '</script><script>alert(1)</script>' });
});

test('productOffer converts toman to rial for Schema.org', () => {
  assert.deepEqual(productOffer(125000, 'https://schema.org/InStock'), {
    '@type': 'Offer', price: 1250000, priceCurrency: 'IRR', availability: 'https://schema.org/InStock',
  });
});

test('productOffer omits price for a price-on-request product', () => {
  assert.deepEqual(productOffer(null, 'https://schema.org/OutOfStock'), {
    '@type': 'Offer', priceCurrency: 'IRR', availability: 'https://schema.org/OutOfStock',
  });
});
