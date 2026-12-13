import { notFound } from 'next/navigation';
import Link from 'next/link';
import { Metadata } from 'next';
import { videoSchema } from '@/lib/videoSchema';
import { BRAND } from '@/lib/brand';
import { fetchJson } from '@/lib/server-catalog';
import { VideoPlayer, type VideoCard } from '@/components/blog/CreatorVideos';
import ArticleOffer from '@/components/blog/ArticleOffer';

export const dynamic = 'force-dynamic';
const load = (id: string) =>
  fetchJson<VideoCard>('/videos/' + encodeURIComponent(id));
export async function generateMetadata(
  props: {
    params: Promise<{ id: string }>;
  }
): Promise<Metadata> {
  const params = await props.params;
  const v = await load(params.id);
  return v
    ? {
        title: v.title,
        description: v.summary,
        alternates: { canonical: '/videos/' + v.id },
        openGraph: { images: [v.cover], videos: [v.src] },
      }
    : { robots: { index: false } };
}
export default async function Video(props: { params: Promise<{ id: string }> }) {
  const params = await props.params;
  const v = await load(params.id);
  if (!v) notFound();
  const schema = videoSchema(v, BRAND.shopUrl);
  return (
    <article className="card stack">
      <h1>{v.title}</h1>
      <VideoPlayer v={v} />
      <p>{v.summary}</p>
      {v.placements.map((p) => (
        <div key={p.target_type + p.target_id}>
          <Link href={p.href}>{p.title}</Link>
          {p.target_type === 'product' && (
            <ArticleOffer productId={p.target_id} />
          )}
        </div>
      ))}
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: JSON.stringify(schema).replace(/</g, '\\u003c'),
        }}
      />
    </article>
  );
}
