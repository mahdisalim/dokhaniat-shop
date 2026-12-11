import assert from 'node:assert/strict';
import { test } from 'node:test';
import { asciiDigits } from '../creator-panel/src/lib/digits.mjs';

test('creator auth converts Persian and Arabic numerals to ASCII before requests', () => {
  assert.equal(asciiDigits('۰۹۱۲٣٤٥٦٧٨٩'), '09123456789');
  assert.equal(asciiDigits('کد ۱۲۳٤٥٦'), 'کد 123456');
  assert.equal(asciiDigits('+۹۸ (۹۱۲) ۱۲۳-۴۵۶۷'), '+98 (912) 123-4567');
  assert.equal(asciiDigits(null), '');
});
