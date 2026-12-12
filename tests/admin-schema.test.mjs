import assert from 'node:assert/strict';
import { test } from 'node:test';
import { fieldsForType } from '../admin-frontend/src/lib/schema.ts';

const field = (id, type_key, key, sort_order = id) => ({ id, type_key, key, sort_order });
const schema = (fields) => ({ fields, common_key: '_common' });

test('fieldsForType keeps supporting the array-shaped schema response', () => {
  const result = fieldsForType(schema([
    field(3, 'cigarette', 'brand'),
    field(1, '_common', 'name'),
    field(2, 'vape', 'coil'),
  ]), 'cigarette');

  assert.deepEqual(result.map(({ key }) => key), ['name', 'brand']);
});

test('fieldsForType flattens type-keyed schema fields and assigns each type key', () => {
  const result = fieldsForType(schema({
    _common: [field(1, 'ignored', 'name')],
    cigarette: [field(2, 'ignored', 'brand')],
    vape: [field(3, 'ignored', 'coil')],
  }), 'cigarette');

  assert.deepEqual(result.map(({ key, type_key }) => [key, type_key]), [
    ['name', '_common'],
    ['brand', 'cigarette'],
  ]);
});
