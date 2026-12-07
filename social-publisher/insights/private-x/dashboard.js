/* Private metrics are fetched from authenticated same-origin route, not the public heartbeat. */
(()=>{
 const root=document.getElementById("private-x-clicks");if(!root)return;
 const period=document.getElementById("si-period"),channel=document.getElementById("si-channel");
 const count=v=>Number.isSafeInteger(v)&&v>=0&&v<=1e12;
 const fmt=v=>count(v)?v.toLocaleString("en-ZA"):"N/A";
 const stamp=v=>Number.isFinite(Date.parse(v))?new Intl.DateTimeFormat("en-ZA",{dateStyle:"medium",timeStyle:"short",timeZone:"Africa/Johannesburg"}).format(new Date(v))+" SAST":"Not available";
 const day=d=>new Date(d.getTime()+7200000).toISOString().slice(0,10);
 let rows=[],state=null;
 const put=(id,value)=>{const el=document.getElementById(id);if(el)el.textContent=value;};
 function render(){
   root.hidden=channel?.value!=="all"&&channel?.value!=="x";
   const today=day(new Date()),start=new Date(today+"T00:00:00Z");
   if(period?.value==="mtd")start.setUTCDate(1);else start.setUTCDate(start.getUTCDate()-(period?.value==="7"?6:29));
   const filtered=rows.filter(p=>day(new Date(p.created_at))>=start.toISOString().slice(0,10)&&day(new Date(p.created_at))<=today);
   const all=filtered.filter(p=>count(p.all_url_clicks)),site=filtered.filter(p=>count(p.website_link_clicks)&&p.classification==="verified_single_site");
   const ratio=site.filter(p=>count(p.impressions)&&p.impressions>0);
   const sum=(a,k)=>a.reduce((s,p)=>s+p[k],0);
   put("px-all",all.length?fmt(sum(all,"all_url_clicks")):"N/A");
   put("px-site",site.length?fmt(sum(site,"website_link_clicks")):"N/A");
   put("px-ctr",ratio.length?(100*sum(ratio,"website_link_clicks")/sum(ratio,"impressions")).toFixed(2)+"%":"N/A");
   put("px-all-note",all.length+" / "+filtered.length+" sampled posts measured");
   put("px-site-note",site.length+" / "+filtered.length+" sampled posts attributable");
   put("px-ctr-note",ratio.length+" posts with matched impressions");
   put("px-status",state?.state==="ok"?"Last successful sample: "+stamp(state.collected_at):"Private sample unavailable or stale; retained observations shown if available");
 }
 async function load(){
   try{
     const res=await fetch("/api/private-x",{credentials:"same-origin",cache:"no-store",redirect:"error",signal:AbortSignal.timeout(10000)});
     if(!res.ok)throw Error("unavailable");
     const d=await res.json();if(d.schema!==1||!Array.isArray(d.rows)||d.rows.length>2000)throw Error("invalid");
     rows=d.rows.filter(p=>/^\d{1,25}$/.test(p.id)&&Number.isFinite(Date.parse(p.created_at)));
     state=d.status;render();
   }catch{rows=[];state=null;render();}
 }
 period?.addEventListener("change",render);channel?.addEventListener("change",render);
 load();
})();
