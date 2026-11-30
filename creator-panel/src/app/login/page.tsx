'use client';
import {useState,FormEvent} from 'react';
import {api,saveAuth,TokenBundle} from '@/lib/api';
export default function Login(){
 const [step,setStep]=useState<'login'|'signup'|'verify'>('login'),[phone,setPhone]=useState(''),[msg,setMsg]=useState(''),[busy,setBusy]=useState(false);
 async function submit(e:FormEvent<HTMLFormElement>){
  e.preventDefault(); const f=new FormData(e.currentTarget); setBusy(true);setMsg('');
  try{
   if(step==='signup'){const r=await api<{dev_code?:string}>('/auth/creator/register',{method:'POST',auth:false,body:JSON.stringify({phone,password:f.get('password'),full_name:f.get('name')})});setStep('verify');setMsg(r.dev_code?'کد توسعه '+r.dev_code:'کد پیامک شد');return;}
   const t=await api<TokenBundle>(step==='verify'?'/auth/creator/register/verify':'/auth/login',{method:'POST',auth:false,body:JSON.stringify(step==='verify'?{phone,code:f.get('code')}:{identifier:phone,password:f.get('password')})});
   if(t.role!=='content_creator')throw Error('این حساب تولیدکننده نیست');saveAuth(t);location.assign('/');
  }catch(err){setMsg(String((err as Error).message))}finally{setBusy(false)}
 }
 return <form className="card stack" onSubmit={submit}><h1>{step==='verify'?'تأیید شماره موبایل':step==='signup'?'عضویت تولیدکننده':'ورود تولیدکننده'}</h1>
 <label>شماره موبایل<input className="input" type="tel" dir="ltr" autoComplete="tel" required readOnly={step==='verify'} value={phone} onChange={e=>setPhone(e.target.value)}/></label>
 {step==='signup'&&<label>نام نمایشی<input className="input" name="name" required/></label>}
 {step==='verify'?<label>کد پیامکی<input className="input" name="code" autoComplete="one-time-code" inputMode="numeric" required/></label>:<label>رمز عبور<input className="input" name="password" type="password" autoComplete={step==='signup'?'new-password':'current-password'} minLength={step==='signup'?8:1} required/></label>}
 <p role="status">{msg}</p><button className="btn" disabled={busy}>{step==='signup'?'ارسال کد':step==='verify'?'تأیید و ورود':'ورود'}</button>
 <button type="button" className="btn ghost" onClick={()=>{setStep(step==='login'?'signup':'login');setMsg('')}}>{step==='login'?'ساخت حساب':'بازگشت به ورود'}</button></form>
}
