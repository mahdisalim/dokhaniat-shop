import assert from 'node:assert/strict';
import test from 'node:test';
import { resolveBrandDefaults } from './brand-defaults.mjs';

test('empty brand environment resolves to a neutral storefront identity', () => {
  const brand = resolveBrandDefaults({ name: '', tagline: '', theme: '' });
  assert.equal(brand.name, 'فروشگاه');
  assert.equal(brand.tagline, '');
  assert.equal(brand.theme, 'default');
  assert.deepEqual(Object.keys(brand).sort(), ['name', 'tagline', 'theme']);
});
