/** Blog / guide author profiles (catalog /admin/authors). Phase 4 adds the content_creator role on top. */
export type Author = {
  id: number; slug: string; name_fa: string; kind: 'team' | 'person'; bio_fa: string;
  avatar_preset: string; avatar_path: string | null; avatar_url: string; user_id: number | null; is_active: boolean;
};
export type AuthorsResp = { presets: string[]; kinds: string[]; items: Author[] };

export const PRESET_FA: Record<string, string> = {
  default: 'نشان فروشگاه', hookah: 'قلیان', cigar: 'سیگار برگ', pipe: 'پیپ', leaf: 'برگ توتون', ember: 'اخگر',
};
export const KIND_FA: Record<string, string> = { team: 'تیم / تحریریه', person: 'شخص' };
export const presetUrl = (key: string) => `/images/avatars/${key || 'default'}.svg`;
export const DEFAULT_AVATAR = presetUrl('default');
