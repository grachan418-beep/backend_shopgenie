import React, { useEffect, useState } from 'react';
import { adminApi } from '../../services/adminApi';

export default function StorefrontModeration() {
  const [queue, setQueue] = useState(null);
  const [error,setError] = useState('');
  const [busy,setBusy] = useState(false);
  const [reason,setReason] = useState({});
  async function load() {
    try {setError('');setQueue((await adminApi.storefrontQueue()).data);}
    catch {setError('Could not load the moderation queue.');}
  }
  useEffect(()=>{load();},[]);
  async function decide(kind,id,action) {
    const key=kind+id;
    if(!reason[key]?.trim())return;
    setBusy(true);
    try {await adminApi.decideStorefront(kind,id,action,reason[key].trim());setReason({...reason,[key]:''});await load();}
    catch {setError('The decision could not be saved. Refresh the queue and retry.');}
    finally {setBusy(false);}
  }
  return <section className="space-y-6">
    <header className="flex justify-between items-center"><h2 className="text-xl font-semibold">Storefront moderation</h2><button onClick={load}>Refresh</button></header>
    {error&&<p role="alert">{error}</p>}
    {!queue&&!error&&<p>Loading requests?</p>}
    {queue&&Object.entries({changes:'Shop change requests',reports:'Reported content'}).map(([kind,title])=>
      <section key={kind} className="rounded-xl border border-slate-700 p-5">
        <h3 className="text-lg font-semibold mb-3">{title}</h3>
        {queue[kind].length===0&&<p>No {kind==='changes'?'change requests':'reports'}.</p>}
        {queue[kind].map(row=>{
          const key=kind+row.id;
          const actions=kind==='changes'?(row.status==='PENDING'?['approve','reject']:[]):[row.hidden?'restore':'hide',...(!row.resolved?['resolve']:[])];
          return <article key={key} className="border-t border-slate-700 py-4 space-y-2">
            <h4 className="font-semibold">{row.shop_name}</h4>
            {kind==='changes'?<><p>{row.status}</p><dl>{Object.entries(row.changes).map(([k,v])=><div key={k}><dt className="inline font-semibold">{k.replaceAll('_',' ')} </dt><dd className="inline">{String(v)}</dd></div>)}</dl></>:<><p>{row.type} ? {row.hidden?'Hidden':'Visible'} ? {row.resolved?'Resolved':'Open'}</p><blockquote>{row.content}</blockquote></>}
            {row.reason&&<p>{row.reason}</p>}
            {actions.length>0&&<><input aria-label="Decision reason" placeholder="Decision reason" maxLength={500} value={reason[key]||''} onChange={e=>setReason({...reason,[key]:e.target.value})} className="w-full rounded border border-slate-600 bg-transparent p-2"/><div className="flex gap-3">{actions.map(a=><button key={a} disabled={busy||!reason[key]?.trim()} onClick={()=>decide(kind,row.id,a)} className="capitalize rounded border border-slate-600 px-3 py-1 disabled:opacity-50">{a}</button>)}</div></>}
          </article>;
        })}
      </section>)}
  </section>;
}
