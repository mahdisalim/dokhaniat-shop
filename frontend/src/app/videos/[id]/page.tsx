import {notFound} from 'next/navigation';
import Link from 'next/link';
import {Metadata} from 'next';
import {BRAND} from '@/lib/brand';
import {fetchJson} from '@/lib/server-catalog';
import {VideoCard} from '@/components/blog/CreatorVideos';
import ArticleOffer from '@/components/blog/ArticleOffer';

export const dynamic='force-dynamic';
const load=(id:string)=>fetchJson<VideoCard>('/videos/'+encodeURIComponent(id));
export async function generateMetadata({params}:{params:{id:string}}):Promise<Metadata>{
 const v=await load(params.id);return v?{title:v.title,description:v.summary,alternates:{canonical:'/videos/'+v.id},openGraph:{images:[v.cover],videos:[v.src]}}:{robots:{index:false}}
}
export default async function Video({params}:{params:{id:string}}){
 const v=await load(params.id);if(!v)notFound();
 const schema={'@context':'https://schema.org','@type':'VideoObject',name:v.title,description:v.summary,thumbnailUrl:new URL(v.cover,BRAND.shopUrl).href,contentUrl:new URL(v.src,BRAND.shopUrl).href,uploadDate:v.published_at,duration:'PT'+Math.ceil(v.duration_ms/1000)+'S'};
 return <article className="card stack"><h1>{v.title}</h1><video controls playsInline preload="metadata" style={{width:'100%',height:'auto'}} width={v.width} height={v.height} poster={v.cover} src={v.src} aria-label={v.title}/>
 <p>{v.summary}</p>{v.placements.map(p=><div key={p.target_type+p.target_id}><Link href={p.href}>{p.title}</Link>{p.target_type==='product'&&<ArticleOffer productId={p.target_id}/>}</div>)}
 <script type="application/ld+json" dangerouslySetInnerHTML={{__html:JSON.stringify(schema).replace(/</g,'\\u003c')}}/></article>
}
