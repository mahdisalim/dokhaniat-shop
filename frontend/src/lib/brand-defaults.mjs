const fallback = (value, defaultValue) =>
  typeof value === 'string' && value.trim() ? value.trim() : defaultValue;

export function resolveBrandDefaults({ name, tagline, theme } = {}) {
  return {
    name: fallback(name, 'فروشگاه'),
    tagline: fallback(tagline, ''),
    theme: fallback(theme, 'default'),
  };
}
