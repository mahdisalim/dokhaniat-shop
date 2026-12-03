import type { VideoCard } from '@/components/blog/CreatorVideos';
export function videoSchema(v: VideoCard, base: string) {
  return {
    '@context': 'https://schema.org',
    '@type': 'VideoObject',
    name: v.title,
    description: v.summary,
    thumbnailUrl: new URL(v.cover, base).href,
    contentUrl: new URL(v.src, base).href,
    uploadDate: v.published_at,
    duration: 'PT' + Math.ceil(v.duration_ms / 1000) + 'S',
  };
}
