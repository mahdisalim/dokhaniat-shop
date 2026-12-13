/** @param {Array<{recommendations?: {by_dimension?: Array<{items?: Array<{id:number}>}>, by_type?: Array<{by_dimension?: Array<{items?: Array<{id:number}>}>}>}}>} tests */
export function recommendedProductIds(tests) {
  const ids = new Set();
  for (const test of tests) {
    const recommendations = test.recommendations;
    const groups = [
      ...(recommendations?.by_dimension || []),
      ...(recommendations?.by_type || []).flatMap((type) => type.by_dimension || []),
    ];
    for (const group of groups) {
      for (const item of group.items || []) {
        if (Number.isInteger(item.id) && item.id > 0) ids.add(item.id);
      }
    }
  }
  return [...ids];
}

/** @template {{id:number}} T @param {T[]} products @param {number[]} tasteOrder @returns {T[]} */
export function sortByTasteOrder(products, tasteOrder) {
  const positions = new Map(tasteOrder.map((id, index) => [id, index]));
  return [...products].sort((a, b) => {
    const positionA = positions.get(a.id) ?? Number.MAX_SAFE_INTEGER;
    const positionB = positions.get(b.id) ?? Number.MAX_SAFE_INTEGER;
    return positionA - positionB;
  });
}
