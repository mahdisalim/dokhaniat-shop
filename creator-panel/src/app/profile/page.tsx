'use client';
import {useEffect,useState,FormEvent} from 'react';
import {creatorApi,Profile,stateName} from '@/lib/creator';
export default function CreatorProfile(){
 const [cats,setCats]=useState<{id:number;name_fa:string}[]>([]);
 const [p,setP]=useState<Profile|null>(),[msg,setMsg]=useState(''),[busy,setBusy]=useState(false);
 useEffect(()=>{creatorApi<typeof cats>('/categories').then(setCats).catch(e=>setMsg(e.message));creatorApi<Profile|null>('/me/profile').then(setP).catch(e=>setMsg(e.message))},[]);
 async function submit(e:FormEvent<HTMLFormElement>){e.preventDefault();const f=new FormData(e.currentTarget);const send=(e.nativeEvent as SubmitEvent).submitter?.getAttribute('value')==='submit';setBusy(true);
 try{const data={display_name:f.get('name'),slug:f.get('slug'),bio:f.get('bio'),topics:f.getAll('topics').map(Number),links:String(f.get('links')).split(/\s+/).filter(Boolean),content_kinds:f.getAll('kind'),consent:f.has('consent')};
 let saved=await creatorApi<Profile>('/me/profile','PUT',data);if(send)saved=await creatorApi<Profile>('/me/submit','POST');setP(saved);setMsg(send?'برای بررسی ارسال شد':'ذخیره شد');
 }catch(err){setMsg((err as Error).message)}finally{setBusy(false)}}
 const locked=p&&!['needs_changes','draft','rejected'].includes(p.status);
 return <section className="stack"><h1>پروفایل تولیدکننده</h1>{p&&<p>{stateName[p.status]} {p.review_note}</p>}<p role="status">{msg}</p>
 {p!==undefined&&<form key={p?.id||0} className="card stack" onSubmit={submit}><fieldset disabled={!!locked||busy} className="stack"><legend>مشخصات و نمونه‌کار</legend>
 <label>نام نمایشی<input name="name" defaultValue={p?.display_name} required className="input"/></label><label>نشانی پروفایل<input dir="ltr" name="slug" pattern="[a-z0-9][a-z0-9\-]{0,62}" defaultValue={p?.slug} required className="input"/></label>
 <label>دربارهٔ من<textarea name="bio" defaultValue={p?.bio} required className="input"/></label>
 <fieldset><legend>دسته‌های تخصصی</legend>{cats.map(c=><label key={c.id}><input type="checkbox" name="topics" value={c.id} defaultChecked={p?.topics.includes(c.id)}/> {c.name_fa}</label>)}</fieldset>
 <label>پیوندهای نمونه‌کار (هر خط یک نشانی HTTPS)<textarea dir="ltr" name="links" defaultValue={p?.links.join('\n')} required className="input"/></label>
 {['article','video'].map(k=><label key={k}><input type="checkbox" name="kind" value={k} defaultChecked={p?p.content_kinds.includes(k):k==='article'}/> {k==='video'?'ویدیو':'مقاله'}</label>)}
 <label><input type="checkbox" name="consent" required defaultChecked={!!p}/> حقوق انتشار نمونه‌کار را دارم</label>
 <button className="btn ghost" value="save">ذخیرهٔ پیش‌نویس</button><button className="btn" value="submit">ارسال برای بررسی</button></fieldset></form>}</section>
}
