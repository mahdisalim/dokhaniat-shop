/** Server-only catalog fetches (Docker network or public gateway). */
const CATALOG_BASE =
  process.env.CATALOG_INTERNAL_URL ||
  process.env.INTERNAL_API_BASE ||
  'http://catalog:8000';

async function getJson<T>(path: string, revalidate?: number): Promise<T | null> {
  const init: RequestInit & { next?: { revalidate: number } } = revalidate
    ? { next: { revalidate }, headers: { Accept: 'application/json' } }
    : { cache: 'no-store', headers: { Accept: 'application/json' } };
  try {
    const res = await fetch(`${CATALOG_BASE}${path}`, init);
    if (res.status === 404) return null;
    if (!res.ok) throw new Error('بارگذاری انجام نشد؛ دوباره تلاش کنید.');
    return (await res.json()) as T;
  } catch (error) {
    if (error instanceof Error && error.message === 'بارگذاری انجام نشد؛ دوباره تلاش کنید.') throw error;
    throw new Error('بارگذاری انجام نشد؛ دوباره تلاش کنید.');
  }
}

export async function fetchSite<T = unknown>() {
  return getJson<T>('/site');
}

export async function fetchCategories<T = unknown>() {
  return getJson<T>('/categories');
}

export async function fetchProducts<T = unknown>() {
  return getJson<T>('/products');
}

export async function fetchBuilderMeta<T = any>() {
  return getJson<T>('/builder/meta');
}

export async function fetchProduct<T = unknown>(id: string | number) {
  return getJson<T>(`/products/${id}`);
}

export async function fetchSections<T = unknown>() {
  return getJson<T>('/sections');
}

export async function fetchSection<T = unknown>(slug: string, mode = "retail") {
  return getJson<T>(`/sections/${encodeURIComponent(slug)}?mode=${mode}`);
}

export async function fetchSubsection<T = unknown>(slug: string, sub: string, mode = "retail") {
  return getJson<T>(`/sections/${encodeURIComponent(slug)}/${encodeURIComponent(sub)}?mode=${mode}`);
}

export async function fetchProjects<T = unknown>(query = '') {
  return getJson<T>(`/projects${query}`);
}

/** Generic catalog GET; pass revalidate (seconds) to allow a short server cache (#32). */
export async function fetchJson<T = unknown>(path: string, revalidate?: number) {
  return getJson<T>(path, revalidate);
}
