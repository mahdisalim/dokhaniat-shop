export type TastePlacementKey =
  | 'home_taste_test'
  | 'home_hookah_builder'
  | 'menu_hookah_builder'
  | 'menu_hookah_guide'
  | 'menu_pipe_guide'
  | 'menu_vape_guide'
  | 'menu_cigarette_guide'
  | 'category_test_hookah'
  | 'category_test_pipe'
  | 'category_test_vape'
  | 'category_test_cigarette'
  | 'product_substitutes'
  | 'product_compatible'
  | 'product_builder_cta'
  | 'hookah_box_contents'
  | 'cart_missing_parts'
  | 'cart_compatibility';

export type TastePlacements = Partial<Record<TastePlacementKey, boolean>>;
export type TasteNavLink = { label: string; href: string };

export function placementOn(config: TastePlacements | undefined, key: TastePlacementKey): boolean {
  return config?.[key] === true;
}

export function tasteTestHref(categorySlug: string): string | null {
  const paths: Record<string, string> = {
    hookah: '/taste-test/hookah',
    'pipe-tobacco': '/taste-test/pipe',
    vape: '/taste-test/vape',
    cigarette: '/taste-test/cigarette',
  };
  return paths[categorySlug] || null;
}

export function tasteCategoryPlacementKey(categorySlug: string): TastePlacementKey | null {
  const keys: Record<string, TastePlacementKey> = {
    hookah: 'category_test_hookah',
    'pipe-tobacco': 'category_test_pipe',
    vape: 'category_test_vape',
    cigarette: 'category_test_cigarette',
  };
  return keys[categorySlug] || null;
}

export function tasteNavLinks(
  categorySlug: string,
  config: TastePlacements | undefined,
  tasteTestEnabled: boolean,
  hookahBuilderEnabled: boolean,
): TasteNavLink[] {
  const links: TasteNavLink[] = [];
  if (categorySlug === 'hookah') {
    if (hookahBuilderEnabled && placementOn(config, 'menu_hookah_builder')) {
      links.push({ label: 'ست‌ساز قلیان', href: '/hookah-builder' });
    }
    if (tasteTestEnabled && placementOn(config, 'menu_hookah_guide')) {
      links.push({ label: 'راهنمای انتخاب قلیان', href: '/guide/hookah' });
    }
  } else {
    const href = tasteTestHref(categorySlug);
    const keys: Record<string, TastePlacementKey> = {
      'pipe-tobacco': 'menu_pipe_guide',
      vape: 'menu_vape_guide',
      cigarette: 'menu_cigarette_guide',
    };
    const placementKey = keys[categorySlug];
    if (href && placementKey && tasteTestEnabled && placementOn(config, placementKey)) {
      const labels: Record<string, string> = {
        'pipe-tobacco': 'راهنمای انتخاب پیپ و توتون',
        vape: 'راهنمای انتخاب ویپ',
        cigarette: 'راهنمای انتخاب سیگار',
      };
      links.push({ label: labels[categorySlug] || 'راهنمای انتخاب', href });
    }
  }
  return links;
}
