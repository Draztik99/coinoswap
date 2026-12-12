(()=>{const root=document.getElementById("tracked-clicks");if(!root)return;
 const enabled=new Set((root.dataset.enabled||"").split(",").filter(Boolean));
 const period=document.getElementById("si-period"),channel=document.getElementById("si-channel");
 const put=(id,v)=>{const e=document.getElementById(id);if(e)e.textContent=v;};
 const keys=["total","facebook","instagram","linkedin","x","telegram","daily-rates","why-swap","weekly-gainers"];
 const clear=()=>{for(const k of keys)put("tc-"+k,"N/A");};
 function selection(){
  const p=period?.value||"30",ch=channel?.value||"all",start=period?.dataset?.start,end=period?.dataset?.end;
  if(["7","30","mtd"].includes(p))return {query:new URLSearchParams({period:p}),p,ch,start,end};
  if(!start||!end)return null;
  return {query:new URLSearchParams({period:"custom",start,end}),p,ch,start,end};
 }
 const identity=s=>s?JSON.stringify([s.p,s.ch,s.start,s.end]):"";
 let running=false,queued=false;
 async function load(){if(document.hidden)return;if(running){queued=true;return;}
 const s=selection();if(!s){clear();put("tc-status","Choose a valid reporting range");return;}
 running=true;const key=identity(s);
 try{const r=await fetch("/api/tracked-clicks?"+s.query.toString(),{credentials:"same-origin",cache:"no-store",redirect:"error",signal:AbortSignal.timeout(10000)});
 if(!r.ok)throw Error();const d=await r.json();if(d.schema!==1||d.period!==s.query.get("period")||!/^\d{4}-\d{2}-\d{2}$/.test(d.start)||!/^\d{4}-\d{2}-\d{2}$/.test(d.end)||d.start>d.end||!Array.isArray(d.rows)||d.rows.length>15)throw Error();
 if(identity(selection())!==key)return;
 if(s.query.get("period")==="custom"&&(d.start!==s.start||d.end!==s.end))throw Error();
 if(d.retention_limited&&(!d.coverage_start||!d.coverage_end)){clear();put("tc-status","Selected dates fall outside the tracker’s retained history (90 days).");return;}
 const rows=d.rows.filter(x=>Number.isSafeInteger(x.clicks)&&x.clicks>=0&&["facebook","instagram","linkedin","x","telegram"].includes(x.platform)&&["daily-rates","why-swap","weekly-gainers"].includes(x.series));
 const sum=a=>a.reduce((s,x)=>s+x.clicks,0).toLocaleString("en-ZA");
 for(const k of ["facebook","instagram","linkedin","x","telegram"]){const group=rows.filter(x=>x.platform===k);put("tc-"+k,group.length||enabled.has(k)?sum(group):"N/A");}
 const selected=rows.filter(x=>s.ch==="all"||x.platform===s.ch),active=selected.length>0||(s.ch==="all"?enabled.size>0:enabled.has(s.ch));put("tc-total",active?sum(selected):"N/A");
 for(const k of ["daily-rates","why-swap","weekly-gainers"])put("tc-"+k,active?sum(selected.filter(x=>x.series===k)):"N/A");
 put("tc-status",(enabled.size?"Recorded eligible redirects on tracked links only (earlier direct links excluded) · ":"Tracker connected; publishing links not enabled · ")+(d.coverage_start||d.start)+" to "+(d.coverage_end||d.end)+(d.retention_limited?" · Partial range: 90-day retention limit":"")+(d.capped_days?" · daily cap reached on "+d.capped_days+" day(s)":""));
 }catch{if(identity(selection())===key){clear();put("tc-status","Tracker report not connected or unavailable for selected dates");}}
 finally{running=false;if(queued||identity(selection())!==key){queued=false;load();}}
 }
 const changed=()=>{clear();put("tc-status","Loading selected period and channel");load();};
 document.addEventListener("coinoswap-period-change",changed);document.addEventListener("visibilitychange",load);load();setInterval(load,300000);
})();
