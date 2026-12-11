/* Private metrics are fetched from authenticated same-origin route, not the public heartbeat. */
(()=>{
 const root=document.getElementById("private-x-clicks");if(!root)return;
 const period=document.getElementById("si-period"),channel=document.getElementById("si-channel");
 const count=v=>Number.isSafeInteger(v)&&v>=0&&v<=1e12;
 const fmt=v=>count(v)?v.toLocaleString("en-ZA"):"N/A";
 const stamp=v=>Number.isFinite(Date.parse(v))?new Intl.DateTimeFormat("en-ZA",{dateStyle:"medium",timeStyle:"short",timeZone:"Africa/Johannesburg"}).format(new Date(v))+" SAST":"Not available";
 const day=d=>new Date(d.getTime()+7200000).toISOString().slice(0,10);
 let rows=[],catalog=null,state=null,problem=null,busy=false;
 const put=(id,value)=>{const el=document.getElementById(id);if(el)el.textContent=value;};
 function render(){
   root.hidden=channel?.value!=="all"&&channel?.value!=="x";
   const today=day(new Date()),start=new Date(today+"T00:00:00Z");
   if(period?.value==="mtd")start.setUTCDate(1);else start.setUTCDate(start.getUTCDate()-(period?.value==="7"?6:29));
   const inPeriod=t=>day(new Date(t))>=start.toISOString().slice(0,10)&&day(new Date(t))<=today;
   const targets=catalog?.posts?.filter(p=>inPeriod(p.published_at))??null;
   const byId=new Map((targets??[]).map(p=>[p.id,p]));
   const filtered=rows.filter(p=>inPeriod(p.created_at)&&(targets===null||byId.has(p.id)));
   const all=filtered.filter(p=>count(p.all_url_clicks)),site=filtered.filter(p=>count(p.website_link_clicks)&&p.classification==="verified_single_site");
   const ratio=site.filter(p=>count(p.impressions)&&p.impressions>0);
   const sum=(a,k)=>a.reduce((s,p)=>s+p[k],0);
   put("px-all",all.length?fmt(sum(all,"all_url_clicks")):"N/A");
   put("px-site",site.length?fmt(sum(site,"website_link_clicks")):"N/A");
   put("px-ctr",ratio.length?(100*sum(ratio,"website_link_clicks")/sum(ratio,"impressions")).toFixed(2)+"%":"N/A");
   put("px-all-note",targets!==null?all.length+" / "+targets.length+" eligible campaign posts measured":filtered.length?all.length+" / "+filtered.length+" sampled posts measured":"No verified sample in this period");
   put("px-site-note",filtered.length?site.length+" / "+filtered.length+" sampled posts attributable":"No verified sample in this period");
   put("px-ctr-note",filtered.length?ratio.length+" posts with matched impressions":"No verified sample in this period");
   for(const [key,label] of [["why_swap","why"],["daily_rates","daily"],["weekly_gainers","weekly"]]){
     const group=filtered.filter(p=>(byId.get(p.id)?.campaign??p.campaign)===key);
     const measured=group.filter(p=>count(p.all_url_clicks));
     const eligible=targets?.filter(p=>p.campaign===key).length;
     put("px-"+label,measured.length?fmt(sum(measured,"all_url_clicks")):"N/A");
     put("px-"+label+"-note",measured.length+" / "+(eligible??group.length)+" "+(targets?"eligible":"sampled")+" posts measured");
   }
   const states={partial:"Some requested campaign posts not returned",no_campaigns_due:"No eligible campaign posts due",campaign_catalog_invalid:"Campaign catalog invalid",campaign_catalog_stale:"Campaign catalog stale",campaign_catalog_unavailable:"Campaign catalog unavailable",not_collected:"No private sample collected yet",disabled:"Private collection disabled",reauthorization_required:"Owner authorization requires renewal",daily_limit:"Daily sampling limit reached",x_http_401:"Owner authorization rejected",x_http_402:"API credit limit",x_http_403:"Provider access denied",x_http_429:"Provider rate limit",collection_unavailable:"Private collection unavailable",x_http_400:"X rejected the request (HTTP 400)",not_configured:"Private X configuration incomplete",missing_key:"Private encryption configuration unavailable",missing_bootstrap:"Owner authorization bootstrap missing",invalid_grant:"Owner grant response invalid",grant_decryption_failed:"Stored owner grant cannot be decrypted",token_exchange_failed:"Owner token exchange unavailable",timeline_read_failed:"Owner timeline read unavailable",invalid_data:"Unexpected X timeline response",identity_mismatch:"X owner identity mismatch",oversize:"Provider response exceeded limit"};
   const age=Date.now()-Date.parse(state?.collected_at);const health=state?.state==="ok"?"Last successful sample: "+stamp(state.collected_at)+(age>30*3600000?" · refresh overdue":""):(states[state?.state]||"Private sample unavailable or stale");
   put("px-status",problem||health);
 }
 async function load(){
   if(busy||document.hidden)return;busy=true;
   try{
     const res=await fetch("/api/private-x",{credentials:"same-origin",cache:"no-store",redirect:"error",signal:AbortSignal.timeout(10000)});
     if(!res.ok){if(res.status===401||res.status===403){rows=[];catalog=null;state=null;}const error=await res.json().catch(()=>({}));const labels={report_configuration:"Private report configuration unavailable",session_missing:"Access session missing",session_invalid:"Access session invalid",session_application_mismatch:"Access application mismatch",signing_keys_unavailable:"Access verification unavailable",signing_key_unavailable:"Access signing key not available",store_report_disabled:"Private Worker report is disabled",store_not_ready:"Private store not ready",store_unavailable:"Private store unavailable"};problem=labels[error.reason]||"Private report unavailable";render();return;}
     const d=await res.json();if(d.schema!==1||!Array.isArray(d.rows)||d.rows.length>2000)throw Error("invalid");
     rows=d.rows.filter(p=>/^\d{1,25}$/.test(p.id)&&Number.isFinite(Date.parse(p.created_at)));
     catalog=d.catalog&&Array.isArray(d.catalog.posts)&&d.catalog.posts.length<=3000?d.catalog:null;
     state=d.status;problem=null;render();
   }catch{problem="Private report unavailable · last authorized observations retained";render();}finally{busy=false;}
 }
 period?.addEventListener("change",render);channel?.addEventListener("change",render);
 // Read only the authenticated stored report; this endpoint cannot invoke collection.
 load();setInterval(load,300000);document.addEventListener("visibilitychange",()=>{if(!document.hidden)load();});
})();
