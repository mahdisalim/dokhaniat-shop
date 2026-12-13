import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

const locationFiles = [
  '../shared/data/iran-locations.json',
  '../frontend/src/data/iran-locations.json',
  '../vendor-panel/src/data/iran-locations.json',
];

test('Iran location data copies stay byte-for-byte identical', async () => {
  const [shared, frontend, vendorPanel] = await Promise.all(
    locationFiles.map((path) => readFile(new URL(path, import.meta.url))),
  );

  assert.deepEqual(frontend, shared, 'frontend location data differs from shared data');
  assert.deepEqual(vendorPanel, shared, 'vendor panel location data differs from shared data');
});
