import { VideoCards, type VideoCard } from '@/components/blog/CreatorVideos';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import { fetchJson } from '@/lib/server-catalog';

export const dynamic = 'force-dynamic';
export default async function CreatorPage(
  props: {
    params: Promise<{ slug: string }>;
  }
) {
  const params = await props.params;
  const author = await fetchJson<{
    name: string;
    bio: string;
    videos: VideoCard[];
    avatar?: string;
    articles: { title: string; slug: string }[];
  }>(`/creators/${encodeURIComponent(params.slug)}`);
  if (!author) notFound();
  return (
    <section className="card stack">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: JSON.stringify({
            '@context': 'https://schema.org',
            '@type': 'Person',
            name: author.name,
            description: author.bio,
          }).replace(/</g, '\\u003c'),
        }}
      />
      {author.avatar && (
        <img src={author.avatar} width={96} height={96} alt="" />
      )}
      <h1>{author.name}</h1>
      <p>{author.bio}</p>
      <VideoCards videos={author.videos || []} />
      {author.articles.map((article) => (
        <Link key={article.slug} href={`/guides/${article.slug}`}>
          {article.title}
        </Link>
      ))}
    </section>
  );
}
