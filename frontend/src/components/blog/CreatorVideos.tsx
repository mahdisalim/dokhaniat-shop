'use client';
import Link from 'next/link';
import {useEffect,useState} from 'react';
import {api} from '@/lib/api';
export type VideoCard={id:number;title:string;summary:string;src:string;cover:string;published_at:string;duration_ms:number;width:number;height:number;kind:string;placements:{href:string;title:string;target_type:string;target_id:number}[]};
export function VideoCards({videos}:{videos:VideoCard[]}){
 if(!videos.length)return null;
 return <section className="stack"><h2>ویدیوها</h2><div className="row" style={{overflowX:'auto'}}>{videos.map(v=><Link className="card stack" key={v.id} href={'/videos/'+v.id}>
 <img src={v.cover} width={176} height={99} alt={v.title} loading="lazy"/><strong>{v.title}</strong><span>{Math.ceil(v.duration_ms/1000).toLocaleString('fa-IR')} ثانیه</span></Link>)}</div></section>
}
export function ProductVideos({id}:{id:number}){
 const [rows,setRows]=useState<VideoCard[]>([]);
 useEffect(()=>{let active=true;setRows([]);api<VideoCard[]>('/catalog/products/'+id+'/videos',{auth:false}).then(r=>{if(active)setRows(r)}).catch(()=>{});return ()=>{active=false}},[id]);
 return <VideoCards videos={rows}/>
}
export function VideoPlayer({v}:{v:VideoCard}){
 const [seen,setSeen]=useState(false);
 return <video controls playsInline preload="none" style={{width:'100%'}} src={v.src} poster={v.cover} aria-label={v.title}
 onPlay={()=>{if(!seen){setSeen(true);api('/catalog/videos/'+v.id+'/view',{auth:false,method:'POST'}).catch(()=>{})}}}/>;
}
export function EmbeddedVideo({id}:{id:number}){
 const [v,setV]=useState<VideoCard>();
 useEffect(()=>{let active=true;setV(undefined);api<VideoCard>('/catalog/videos/'+id,{auth:false}).then(r=>{if(active)setV(r)}).catch(()=>{});return ()=>{active=false}},[id]);
 return v?<figure><VideoPlayer v={v}/><figcaption><Link href={'/videos/'+v.id}>{v.title}</Link></figcaption></figure>:null
}
