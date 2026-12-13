import assert from 'node:assert/strict';
import test from 'node:test';
import { recommendedProductIds, sortByTasteOrder } from './tasteSort.mjs';

test('taste order collects active recommendations once in ranked group order', () => {
  const tests = [{ recommendations: {
    by_dimension: [{ items: [{ id: 8 }, { id: 3 }, { id: 8 }, { id: 0 }] }],
    by_type: [{ by_dimension: [{ items: [{ id: 5 }] }] }],
  } }];
  assert.deepEqual(recommendedProductIds(tests), [8, 3, 5]);
});

test('taste sort prioritizes recommended products and keeps all other products stable', () => {
  const products = [{ id: 10 }, { id: 3 }, { id: 8 }, { id: 12 }];
  assert.deepEqual(sortByTasteOrder(products, [8, 3]), [{ id: 8 }, { id: 3 }, { id: 10 }, { id: 12 }]);
  assert.deepEqual(products, [{ id: 10 }, { id: 3 }, { id: 8 }, { id: 12 }]);
});
