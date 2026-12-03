import assert from 'node:assert/strict';
import { test } from 'node:test';
import { formatJalali as storefront } from '../frontend/src/lib/jalali-display.ts';
import { formatJalali as admin } from '../admin-frontend/src/lib/jalali-display.ts';
import { formatJalali as vendor } from '../vendor-panel/src/lib/jalali-display.ts';

const dates = [
  ['2025-03-20', '۱۴۰۳/۱۲/۳۰'],
  ['2025-03-21', '۱۴۰۴/۰۱/۰۱'],
  ['2026-03-20', '۱۴۰۴/۱۲/۲۹'],
  ['2026-03-21', '۱۴۰۵/۰۱/۰۱'],
  ['2026-11-27', '۱۴۰۵/۰۹/۰۶'],
  ['2026-11-26T22:00:00Z', '۱۴۰۵/۰۹/۰۶'],
  ['invalid', '—'],
];

for (const [app, format] of Object.entries({ storefront, admin, vendor })) {
  test(`${app} displays Jalali dates at Nowruz and in the Tehran timezone`, () => {
    for (const [input, expected] of dates) assert.equal(format(input), expected, input);
  });
}
