import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const dataPath = fileURLToPath(new URL('../data/iran-locations.json', import.meta.url));
const vendorDataPath = fileURLToPath(new URL('../../../vendor-panel/src/data/iran-locations.json', import.meta.url));
const sourceDataPath = fileURLToPath(new URL('../../../shared/data/iran-locations.json', import.meta.url));
const locations = JSON.parse(readFileSync(dataPath, 'utf8'));

test('Iran location data contains 31 unique provinces', () => {
  assert.equal(locations.provinces.length, 31);
  assert.equal(new Set(locations.provinces.map((province) => province.id)).size, 31);
  assert.equal(new Set(locations.provinces.map((province) => province.name)).size, 31);
});

test('city suggestions have names and point to a known province', () => {
  const provinceIds = new Set(locations.provinces.map((province) => province.id));
  assert.ok(locations.cities.length > 1000);
  assert.equal(new Set(locations.cities.map((city) => city.id)).size, locations.cities.length);
  for (const city of locations.cities) {
    assert.ok(city.name.trim());
    assert.ok(provinceIds.has(city.provinceId), `${city.name} refers to an unknown province`);
  }
});

test('storefront and vendor panels ship the same offline location snapshot', () => {
  const storefront = readFileSync(dataPath, 'utf8');
  const vendorPanel = readFileSync(vendorDataPath, 'utf8');
  const source = readFileSync(sourceDataPath, 'utf8');
  assert.equal(storefront, source);
  assert.equal(vendorPanel, source);
});
