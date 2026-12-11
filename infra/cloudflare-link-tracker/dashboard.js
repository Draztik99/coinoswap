(()=>{const root=document.getElementById("tracked-clicks");if(!root)return;
 const enabled=new Set((root.dataset.enabled||"").split(",").filter(Boolean));
 const period=document.getElementById("si-period"),channel=document.getElementById("si-channel");
 const put=(id,v)=>{const e=document.getElementById(id);if(e)e.textContent=v;};
 let running=false;
 async function load(){if(running||document.hidden)return;running=true;const p=["7","30","mtd"].includes(period?.value)?period.value:"30",ch=channel?.value||"all";
 try{const r=await fetch("/api/tracked-clicks?period="+p,{credentials:"same-origin",cache:"no-store",redirect:"error",signal:AbortSignal.timeout(10000)});
 if(!r.ok)throw Error();const d=await r.json();if(d.schema!==1||d.period!==p||!/^\d{4}-\d{2}-\d{2}$/.test(d.start)||!/^\d{4}-\d{2}-\d{2}$/.test(d.end)||d.start>d.end||!Array.isArray(d.rows)||d.rows.length>15)throw Error();
 if(p!==(period?.value||"30")||ch!==(channel?.value||"all"))return;
 const rows=d.rows.filter(x=>Number.isSafeInteger(x.clicks)&&x.clicks>=0&&["facebook","instagram","linkedin","x","telegram"].includes(x.platform)&&["daily-rates","why-swap","weekly-gainers"].includes(x.series));
 const sum=a=>a.reduce((s,x)=>s+x.clicks,0).toLocaleString("en-ZA");
 for(const k of ["facebook","instagram","linkedin","x","telegram"]){const group=rows.filter(x=>x.platform===k);put("tc-"+k,group.length||enabled.has(k)?sum(group):"N/A");}
 const selected=rows.filter(x=>ch==="all"||x.platform===ch),active=selected.length>0||(ch==="all"?enabled.size>0:enabled.has(ch));put("tc-total",active?sum(selected):"N/A");
 for(const k of ["daily-rates","why-swap","weekly-gainers"])put("tc-"+k,active?sum(selected.filter(x=>x.series===k)):"N/A");
 put("tc-status",(enabled.size?"Recorded eligible redirects on tracked links only (earlier direct links excluded) · ":"Tracker connected; publishing links not enabled · ")+d.start+" to "+d.end+(d.capped_days?" · daily cap reached on "+d.capped_days+" day(s)":""));
 }catch{for(const k of ["total","facebook","instagram","linkedin","x","telegram","daily-rates","why-swap","weekly-gainers"])put("tc-"+k,"N/A");put("tc-status","Tracker report not connected or unavailable");}
 finally{running=false;if(p!==(period?.value||"30")||ch!==(channel?.value||"all")){if(["7","30","mtd"].includes(period?.value))load();}}
 }
 const changed=()=>{for(const k of ["total","facebook","instagram","linkedin","x","telegram","daily-rates","why-swap","weekly-gainers"])put("tc-"+k,"N/A");put("tc-status","Loading selected period and channel");load();};
 period?.addEventListener("change",changed);channel?.addEventListener("change",changed);document.addEventListener("visibilitychange",load);load();setInterval(load,300000);
})();
