/* Read public aggregate feed only. No credentials, no social posting. */
(() => {
"use strict";

const menuButton=document.getElementById("mobile-menu-toggle"),menuNav=document.getElementById("dashboard-navigation"),menuLabel=document.getElementById("mobile-menu-label");
if(menuButton&&menuNav&&menuLabel){
 const sidebar=menuButton.closest(".sidebar");
 if(sidebar){
  const setMenu=open=>{sidebar.classList.toggle("menu-open",open);menuButton.setAttribute("aria-expanded",String(open));menuLabel.textContent=open?"Close":"Menu";};
  sidebar.classList.add("menu-enhanced");setMenu(false);
  menuButton.addEventListener("click",()=>setMenu(menuButton.getAttribute("aria-expanded")!=="true"));
  const links=[...menuNav.querySelectorAll("a[href^='#']")];
  const markActive=()=>{const hash=window.location.hash||"#overview";for(const link of links){if(link.getAttribute("href")===hash)link.setAttribute("aria-current","location");else link.removeAttribute("aria-current");}};
  for(const link of links)link.addEventListener("click",()=>{if(window.matchMedia("(max-width: 900px)").matches)setMenu(false);});
  document.addEventListener("keydown",event=>{if(event.key==="Escape"&&menuButton.getAttribute("aria-expanded")==="true"){setMenu(false);menuButton.focus();}});
  window.addEventListener("hashchange",markActive);markActive();
 }
}
// Presentation preferences are local only and never affect data collection.
function initDashboardView(){
 const settings=document.getElementById("dashboard-view-settings");
 if(!settings)return;
 const key="coinoswap.dashboard.view.v1";
 const switches=[...settings.querySelectorAll("[data-view-toggle]")];
 const unavailable=document.getElementById("view-hide-unavailable");
 const reset=document.getElementById("view-reset");
 let saved={};
 try{const raw=JSON.parse(localStorage.getItem(key)||"{}");if(raw&&typeof raw==="object"&&!Array.isArray(raw))saved=raw;}catch{}
 const groups=new Map();
 for(const control of switches){
  const id=control.dataset.viewToggle;
  const targets=[...document.querySelectorAll('[data-view-group="'+id+'"]')];
  const wrapper=control.closest("[data-view-control]");
  if(!targets.length){if(wrapper)wrapper.hidden=true;continue;}
  const defaultOn=id!=="diagnostics"&&(id!=="tracked-clicks"||targets.some(el=>!!el.dataset.enabled));
  groups.set(id,{control,targets,defaultOn});
 }
 function apply(){
  const hide=typeof saved.hideUnavailable==="boolean"?saved.hideUnavailable:true;
  if(unavailable)unavailable.checked=hide;
  document.body.dataset.hideUnavailable=String(hide);
  for(const [id,{control,targets,defaultOn}] of groups){
   const visible=typeof saved[id]==="boolean"?saved[id]:defaultOn;
   control.checked=visible;
   for(const target of targets)target.dataset.viewHidden=String(!visible);
   for(const link of document.querySelectorAll('#dashboard-navigation a[href="#'+id+'"]'))link.hidden=!visible;
  }
 }
 function persistView(){try{localStorage.setItem(key,JSON.stringify(saved));}catch{}}
 for(const [id,{control}] of groups)control.addEventListener("change",()=>{saved[id]=control.checked;persistView();apply();});
 unavailable?.addEventListener("change",()=>{saved.hideUnavailable=unavailable.checked;persistView();apply();});
 reset?.addEventListener("click",()=>{saved={};persistView();apply();});
 apply();
}
initDashboardView();

const url="https://raw.githubusercontent.com/Draztik99/coinoswap/dashboard-heartbeat/heartbeat.json";
const platforms=["facebook","instagram","telegram","linkedin","x"];
const colors=[["#367cf5","#e9498d","#22b5dd","#7aa6e8","#979ba2"],["#f5b942","#d99128","#7960d8","#737d88"],["#e9ae43","#545a65"]];
const status=document.getElementById("hb-status"), stamp=document.getElementById("hb-updated");
if(!status||!stamp)return;
const integer=v=>Number.isSafeInteger(v)&&v>=0;
const fmt=v=>integer(v)?v.toLocaleString("en-ZA"):"N/A";
const date=v=>typeof v==="string"&&Number.isFinite(Date.parse(v))?new Intl.DateTimeFormat("en-ZA",{timeZone:"Africa/Johannesburg",dateStyle:"short",timeStyle:"short"}).format(new Date(v))+" SAST":"Not available";
const header=document.getElementById("header-heartbeat"),headerLabel=document.getElementById("header-heartbeat-label"),headerUpdated=document.getElementById("header-updated"),headerToday=document.getElementById("header-today");
const sastDate=new Intl.DateTimeFormat("en-GB",{timeZone:"Africa/Johannesburg",day:"numeric",month:"short",year:"numeric"});
const sastTime=new Intl.DateTimeFormat("en-GB",{timeZone:"Africa/Johannesburg",hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
const sastISO=new Intl.DateTimeFormat("en-CA",{timeZone:"Africa/Johannesburg",year:"numeric",month:"2-digit",day:"2-digit"});
function updateToday(){if(headerToday){const now=new Date();headerToday.textContent=sastDate.format(now);const parts=Object.fromEntries(sastISO.formatToParts(now).map(p=>[p.type,p.value]));headerToday.dateTime=parts.year+"-"+parts.month+"-"+parts.day;}}
function updateHeader(state,label,observed){
 if(header){header.className="header-chip header-heartbeat "+state;}
 if(headerLabel)headerLabel.textContent=label;
 if(headerUpdated&&Number.isFinite(observed)){const at=new Date(observed);headerUpdated.dateTime=at.toISOString();headerUpdated.textContent=sastDate.format(at)+" · "+sastTime.format(at)+" SAST";}
}
let busy=false,last=Date.parse(status.dataset.buildAt)||0,lastFeed=0;
function donut(card,values,palette){
 if(!Array.isArray(values)||values.length!==palette.length||!values.every(integer))return;
 const total=values.reduce((a,b)=>a+b,0);let start=0;const stops=[];
 values.forEach((v,i)=>{const end=start+(total?100*v/total:0);if(v)stops.push(palette[i]+" "+start+"% "+end+"%");start=end;});
 const ring=card.querySelector(".donut");if(!ring)return;
 ring.style.background=stops.length?"conic-gradient("+stops.join(",")+")":"#303239";
 ring.querySelector("b").textContent=fmt(total);
 card.querySelectorAll(".legend li strong").forEach((el,i)=>{el.textContent=fmt(values[i])+" ";const small=document.createElement("small");small.textContent=(total?100*values[i]/total:0).toFixed(1)+"%";el.append(small);});
 ring.setAttribute("aria-label",card.querySelector("h3").textContent+": "+values.join(", "));
}

let insightRows=null;
const period=document.getElementById("si-period"),channel=document.getElementById("si-channel");
function siText(id,text){const el=document.getElementById(id);if(el)el.textContent=text;}
function siDate(d){const parts=Object.fromEntries(sastISO.formatToParts(d).map(p=>[p.type,p.value]));return parts.year+"-"+parts.month+"-"+parts.day;}
// Calendar arithmetic uses UTC date-only values, with today's date derived in SAST.
const siFrom=document.getElementById("si-from"),siTo=document.getElementById("si-to"),siCustom=document.getElementById("si-custom"),siApply=document.getElementById("si-apply"),siError=document.getElementById("si-range-error");
let customRange=null;
const dateISO=d=>d.toISOString().slice(0,10);
const dayShift=(day,n)=>dateISO(new Date(Date.parse(day+"T00:00:00Z")+n*86400000));
function validDate(day){return /^\d{4}-\d{2}-\d{2}$/.test(day||"")&&Number.isFinite(Date.parse(day+"T00:00:00Z"))&&dateISO(new Date(day+"T00:00:00Z"))===day;}
function resolvePeriod(value,today,custom,earliest){
 const d=new Date(today+"T00:00:00Z"),y=d.getUTCFullYear(),m=d.getUTCMonth(),q=m-m%3;
 const first=(year,month)=>dateISO(new Date(Date.UTC(year,month,1)));
 if(["1","7","14","30","60","90","180","365"].includes(value))return [dayShift(today,1-Number(value)),today];
 switch(value){
 case "yesterday":return [dayShift(today,-1),dayShift(today,-1)];
 case "wtd":return [dayShift(today,-((d.getUTCDay()+6)%7)),today];
 case "mtd":return [first(y,m),today];
 case "last-month":return [first(y,m-1),dayShift(first(y,m),-1)];
 case "qtd":return [first(y,q),today];
 case "last-quarter":return [first(y,q-3),dayShift(first(y,q),-1)];
 case "ytd":return [first(y,0),today];
 case "last-year":return [first(y-1,0),dayShift(first(y,0),-1)];
 case "all":return [validDate(earliest)&&earliest<=today?earliest:today,today];
 case "custom":if(custom&&validDate(custom[0])&&validDate(custom[1])&&custom[0]>= "2000-01-01"&&custom[0]<=custom[1]&&custom[1]<=today)return custom.slice();break;
 }
 return [dayShift(today,-29),today];
}
function siWindow(){
 const today=siDate(new Date());
 const history=(insightRows||[]).map(p=>p.date_sast).filter(validDate);
 const [start,end]=resolvePeriod(period?.value||"30",today,customRange,history.sort()[0]);
 if(period?.dataset){period.dataset.start=start;period.dataset.end=end;}
 return [start,end];
}
function updatePeriodControls(){
 const today=siDate(new Date());
 if(siFrom)siFrom.max=today;if(siTo)siTo.max=today;
 if(siCustom)siCustom.hidden=period?.value!=="custom";
 if(period?.value==="custom"&&!customRange){
  customRange=resolvePeriod("30",today);
  if(siFrom)siFrom.value=customRange[0];if(siTo)siTo.value=customRange[1];
 }
 if(siError)siError.hidden=true;
}
function refreshPeriod(){
 siWindow();renderInsights();renderXAccount();
 if(typeof CustomEvent==="function")document.dispatchEvent(new CustomEvent("coinoswap-period-change"));
}

const exposureFields={facebook:"views",instagram:"views",telegram:"views",linkedin:"impressions",x:"impressions"};
function exposureValue(p){const field=exposureFields[p.platform];return field==="impressions"?p.impressions:p.metrics?.views;}
function exposureLabel(p){const v=exposureValue(p),unit=exposureFields[p.platform],observed=Date.parse(p.metric_observed_at?.impressions||p.collected_at_sast);if(integer(v)){const stale=p.platform==="x"&&Number.isFinite(observed)&&Date.now()-observed>=48*3600000;return fmt(v)+" "+(v===1?unit.slice(0,-1):unit)+(stale?" · Old sample":"");}return Date.now()-Date.parse(p.published_at_sast)<(p.platform==="linkedin"?48:24)*3600000?"Pending":"Unavailable";}
function exposureSummary(rows,selected){
 const groups=["views","impressions"].filter(k=>selected==="all"||exposureFields[selected]===k).map(k=>[k,siSum(rows.filter(p=>exposureFields[p.platform]===k),k)]);
 const measured=groups.filter(([k,m])=>m.available);
 return {label:selected==="all"?"Views / impressions":exposureFields[selected]==="views"?"Post views":"Post impressions",
 value:measured.length?measured.map(([k,m])=>fmt(m.value)+(selected==="all"?" "+k:"")).join(" · "):"N/A",
 note:groups.map(([k,m])=>k+": "+siNote(m)).join(" · ")};
}
function siMetric(p,key){const n=key==="impressions"?p.impressions:key==="reactions"?(p.metrics?.reactions??p.metrics?.likes):p.metrics?.[key];return integer(n)?n:null;}
function siSum(rows,key){const nums=rows.map(p=>siMetric(p,key)).filter(integer);return {value:nums.length?nums.reduce((a,b)=>a+b,0):null,available:nums.length,total:rows.length};}
function siNote(m){return m.available+" / "+m.total+" posts measured";}
function siRatio(rows,numerator){
 const eligible=rows.filter(p=>integer(siMetric(p,"impressions"))&&siMetric(p,"impressions")>0&&numerator(p)!==null);
 const denom=eligible.reduce((s,p)=>s+siMetric(p,"impressions"),0);
 return {value:denom?100*eligible.reduce((s,p)=>s+numerator(p),0)/denom:null,available:eligible.length,total:rows.length};
}
function siBreakdown(id,groups,showCoverage=false){
 const el=document.getElementById(id);if(!el)return;
 const max=Math.max(1,...groups.map(g=>g[1].value??0));
 el.replaceChildren();
 for(const [name,m] of groups){const row=document.createElement("div"),label=document.createElement("span"),bar=document.createElement("div"),fill=document.createElement("div"),num=document.createElement("strong");
 label.textContent=name;bar.className="track";fill.className="fill";fill.style.width=100*(m.value??0)/max+"%";bar.append(fill);num.textContent=fmt(m.value)+(showCoverage?" · "+m.available+"/"+m.total+" measured":"");num.title=siNote(m);row.append(label,bar,num);el.append(row);}
}
// The private X script owns its own tile. Never copy owner data into post rows,
// sums, the public heartbeat or the CSV.
function nativeLinkRows(rows){return rows.filter(p=>p.platform!=="x");}
function renderLinkCoverage(rows,start,end){
 const descriptions={
  facebook:["Meta · single CoinoSwap link","No verified link breakdown"],
  instagram:["Instagram · post link clicks","No post link count supplied by Instagram via Buffer"],
  linkedin:["LinkedIn · post link clicks","Native company analytics / XLS: generic clicks only; no verified outbound count"],
  telegram:["Telegram · post link clicks","Telegram reports views and reactions here, without link counts"]
 };
 siText("link-period",start+" – "+end+" · Change filters");
 for(const platform of platforms){
  const tile=document.getElementById("link-"+platform);
  if(!tile)continue;
  tile.hidden=channel.value!=="all"&&channel.value!==platform;
  if(tile.hidden||platform==="x")continue;
  const platformRows=rows.filter(p=>p.platform===platform);
  const counts=siSum(platformRows,"link_clicks");
  const value=document.getElementById("link-"+platform+"-value");
  if(value){value.textContent=fmt(counts.value);value.dataset.missing=String(counts.value===null);}
  siText("link-"+platform+"-note",counts.total?siNote(counts):"No posts in this period");
  const observed=platformRows.filter(p=>siMetric(p,"link_clicks")!==null).map(p=>p.metric_observed_at?.link_clicks||p.collected_at_sast).filter(t=>typeof t==="string"&&Number.isFinite(Date.parse(t))).sort((a,b)=>Date.parse(b)-Date.parse(a))[0];
  const freshness=observed?" · Last measured "+date(observed)+(Date.now()-Date.parse(observed)>=48*3600000?" · Refresh overdue":""):"";
  siText("link-"+platform+"-source",counts.total?descriptions[platform][counts.available?0:1]+freshness:"");
 }
}
function renderInsights(){
 if(!insightRows||!period||!channel)return;
 const [start,end]=siWindow(),rows=insightRows.filter(p=>p.date_sast>=start&&p.date_sast<=end&&(channel.value==="all"||p.platform===channel.value));
 const priorEnd=new Date(start+"T00:00:00Z");priorEnd.setUTCDate(priorEnd.getUTCDate()-1);
 const priorStart=new Date(priorEnd);priorStart.setUTCDate(priorStart.getUTCDate()-Math.round((Date.parse(end)-Date.parse(start))/86400000));
 const previous=insightRows.filter(p=>p.date_sast>=priorStart.toISOString().slice(0,10)&&p.date_sast<=priorEnd.toISOString().slice(0,10)&&(channel.value==="all"||p.platform===channel.value));
 
 siText("si-period-label",start+" – "+end+" · SAST");siText("si-posts",fmt(rows.length));siText("si-posts-note",period.value==="all"?"All verified history · no preceding cohort":previous.length?"Previous cohort: "+fmt(previous.length)+" verified posts":"Previous cohort: no verified records");
 const nativeRows=nativeLinkRows(rows);
 for(const k of ["reactions","comments","link_clicks"]){const m=siSum(k==="link_clicks"?nativeRows:rows,k),id="si-"+k.replace("_","-");siText(id,fmt(m.value));siText(id+"-note",siNote(m));}
 const exposure=exposureSummary(rows,channel.value);siText("si-exposure-label",exposure.label);siText("si-impressions",exposure.value);siText("si-impressions-note",exposure.note);
 const engagement=siRatio(rows,p=>{const r=siMetric(p,"reactions"),c=siMetric(p,"comments");return r===null||c===null?null:r+c;});
 siText("si-engagement",engagement.value===null?"N/A":engagement.value.toFixed(2)+"%");siText("si-engagement-note","(Reactions + comments) / impressions · "+siNote(engagement)+(engagement.available?"":" · Comparable impressions unavailable"));
 const breakdowns=document.getElementById("link-breakdowns");
 if(breakdowns)breakdowns.hidden=channel.value==="x";
 for(const id of ["native-link-metrics","native-link-details"]){const tile=document.getElementById(id);if(tile)tile.dataset.viewEmpty=String(channel.value==="x");}
 const ctr=siRatio(nativeRows,p=>siMetric(p,"link_clicks"));
 siText("si-ctr",ctr.value===null?"N/A":ctr.value.toFixed(2)+"%");siText("si-ctr-note","Matching link clicks and impressions · "+siNote(ctr)+(ctr.available?"":" · comparable impressions unavailable"));
 renderLinkCoverage(rows,start,end);
 siBreakdown("si-link-series",[["Daily Rates","daily_rates"],["Why Swap","why_swap"],["Weekly Top Gainers","weekly_gainers"]].map(([label,k])=>[label,siSum(nativeRows.filter(r=>r.campaign_key===k),"link_clicks")]),true);
}
if(period&&channel){
 updatePeriodControls();siWindow();
 period.addEventListener("change",()=>{updatePeriodControls();refreshPeriod();});
 channel.addEventListener("change",refreshPeriod);
 siApply?.addEventListener("click",()=>{
  const start=siFrom?.value,end=siTo?.value,today=siDate(new Date());
  if(!validDate(start)||!validDate(end)||start<"2000-01-01"||start>end||end>today){
   if(siError){siError.textContent="Choose valid dates, with From on or before To and no future dates.";siError.hidden=false;}
   return;
  }
  customRange=[start,end];if(siError)siError.hidden=true;refreshPeriod();
 });
 try{const initial=JSON.parse(document.getElementById("social-insights").dataset.posts);if(Array.isArray(initial)){insightRows=initial;renderInsights();}}catch(_){/* Wait for the verified live feed. */}
}


let xAccountState=null;
function renderXAccount(){
 const a=xAccountState;if(!a)return;
 const profile=a.profile,metrics=profile?.metrics||{};
 siText("xa-status",profile?"Official X API · "+date(profile.at)+" · "+(a.status==="ok"?"connected":"last known counts retained"):"Account metrics unavailable");
 siText("xa-followers",fmt(metrics.followers_count));siText("xa-followers-note",date(profile?.at));
 siText("xa-following",fmt(metrics.following_count));siText("xa-post-count",fmt(metrics.tweet_count));
 const daily=Object.entries(a.daily||{}).filter(([k,v])=>/^\d{4}-\d{2}-\d{2}$/.test(k)&&integer(v.followers)).sort((a,b)=>a[0].localeCompare(b[0]));
 const last=daily[daily.length-1],prior=daily[daily.length-2];
 const growth=last&&prior?last[1].followers-prior[1].followers:null;
 siText("xa-growth",growth===null?"N/A":(growth>0?"+":"")+growth.toLocaleString("en-ZA"));
 siText("xa-growth-note",last&&prior?prior[0]+" → "+last[0]:"Requires two daily observations");
 const trend=document.getElementById("xa-follower-trend");
 if(trend&&daily.length)siBreakdown("xa-follower-trend",daily.slice(-7).map(([day,v])=>[day,{value:v.followers,available:1,total:1}]));
 const combined=new Map();
 for(const p of Object.values(a.history||{})){
  if(!/^\d{1,25}$/.test(p.id)||!/^\d{4}-\d{2}-\d{2}$/.test(p.date_sast)||!p.values)continue;
  combined.set(p.id,{id:p.id,day:p.date_sast,key:p.campaign_key,v:p.values,at:p.at});
 }
 for(const p of insightRows||[]){
  if(p.platform!=="x"||!/^\d{1,25}$/.test(p.native_post_id||""))continue;
  const old=combined.get(p.native_post_id),v={impressions:p.impressions,likes:p.metrics?.likes,reposts:p.reposts,comments:p.metrics?.comments,quotes:p.quotes,saves:p.metrics?.saves};
  if(!old||Date.parse(p.collected_at_sast)>=Date.parse(old.at)){
   const merged={...old?.v};for(const [k,n] of Object.entries(v))if(integer(n))merged[k]=n;
   combined.set(p.native_post_id,{id:p.native_post_id,day:p.date_sast,key:p.campaign_key,v:merged,at:p.collected_at_sast});
  }
 }
 const posts=[...combined.values()],measured=posts.filter(p=>integer(p.v.impressions));
 siText("xa-sample",fmt(measured.length));siText("xa-sample-note",posts.length+" distinct posts in sample · "+Object.keys(a.history||{}).length+" imported");
 const fields=["likes","reposts","comments","quotes","saves"],eligible=measured.filter(p=>p.v.impressions>0&&fields.every(k=>integer(p.v[k])));
 const total=eligible.reduce((n,p)=>n+p.v.impressions,0),actions=eligible.reduce((n,p)=>n+fields.reduce((s,k)=>s+p.v[k],0),0);
 siText("xa-engagement",total?(100*actions/total).toFixed(2)+"%":"N/A");
 siText("xa-engagement-note","Public interactions / impressions · "+eligible.length+" comparable posts");
 const totals=rows=>{const n=rows.filter(p=>integer(p.v.impressions));return {value:n.length?n.reduce((s,p)=>s+p.v.impressions,0):null,available:n.length,total:rows.length};};
 const today=siDate(new Date()),day0=new Date(today+"T00:00:00Z");
 const from=n=>new Date(day0.getTime()-(n-1)*86400000).toISOString().slice(0,10);
 siBreakdown("xa-periods",[["Today",1],["Last 7 days",7],["Last 30 days",30]].map(([name,n])=>[name,totals(posts.filter(p=>p.day>=from(n)&&p.day<=today))]));
 const labels={daily_rates:"Daily Rates",why_swap:"Why Swap",weekly_gainers:"Weekly Top Gainers",other:"Other posts"};
 const [start,end]=siWindow();
 siBreakdown("xa-campaigns",Object.entries(labels).map(([k,label])=>[label,totals(posts.filter(p=>p.key===k&&p.day>=start&&p.day<=end))]));
 const body=document.getElementById("xa-top");
 if(body){
  body.replaceChildren();
  for(const p of measured.sort((a,b)=>b.v.impressions-a.v.impressions).slice(0,10)){
   const tr=document.createElement("tr");
   for(const val of [p.day,labels[p.key]||"Other",fmt(p.v.impressions),fmt(p.v.likes),fmt(p.v.reposts),fmt(p.v.comments)]){const td=document.createElement("td");td.textContent=val;tr.append(td);}
   const td=document.createElement("td"),link=document.createElement("a");link.href="https://x.com/CoinoSwap/status/"+p.id;link.target="_blank";link.rel="noopener noreferrer";link.textContent="View";td.append(link);tr.append(td);body.append(tr);
  }
  if(!measured.length){const tr=document.createElement("tr"),td=document.createElement("td");td.colSpan=7;td.textContent="No measured impressions available";tr.append(td);body.append(tr);}
 }
 siText("xa-history-note","History: "+Object.keys(a.history||{}).length+" imported posts · "+date(a.history_at)+". Cohorts show measured lifetime totals on posts published in each range, not all impressions earned during that period. Sample is incomplete; profile visits and website-specific clicks are not inferred.");
 if(channel?.value==="x"){siText("si-followers",fmt(metrics.followers_count));siText("si-followers-note","Current account count · "+date(profile?.at));}
 else{siText("si-followers","N/A");siText("si-followers-note","Account-level source not connected for all channels");}
}


// A deployment timestamp is not a metric observation timestamp.
// An older export can contain newer per-post observations than the static build.
// Merge only known publication identities; never replace the newer build's post inventory.
function mergeOlderMetrics(rows,incoming){
 const byKey=new Map(incoming.filter(p=>p&&platforms.includes(p.platform)&&typeof p.provider_post_id==="string").map(p=>[p.platform+":"+p.provider_post_id,p]));
 return rows.map(p=>{
  const fresh=byKey.get(p.platform+":"+p.provider_post_id);
  if(!fresh||fresh.date_sast!==p.date_sast||Date.parse(fresh.published_at_sast)!==Date.parse(p.published_at_sast))return p;
  const at=Date.parse(fresh.collected_at_sast),old=Date.parse(p.collected_at_sast);
  if(!Number.isFinite(at))return p;
  const newer=!Number.isFinite(old)||at>=old;
  const out={...p,metrics:{...p.metrics},metric_observed_at:{...p.metric_observed_at}};
  let changed=false;
  // Merge individual observations by their actual measurement times, not
  // the row timestamp. Keep unsupported fields unknown and valid zeroes.
  const take=(k,value,current,assign)=>{
   if(!integer(value))return;
   const stamp=fresh.metric_observed_at?.[k]||fresh.collected_at_sast;
   const prior=p.metric_observed_at?.[k]||p.collected_at_sast;
   const t=Date.parse(stamp),prev=Date.parse(prior);
   if(!Number.isFinite(t)||t>at) return;
   if(!integer(current)||!Number.isFinite(prev)||t>=prev){
    assign(value);out.metric_observed_at[k]=stamp;changed=true;
   }
  };
  for(const k of new Set([...Object.keys(out.metrics),...Object.keys(fresh.metrics||{})]))take(k,fresh.metrics?.[k],out.metrics[k],v=>out.metrics[k]=v);
  for(const k of ["impressions","reposts","clicks","quotes"])take(k,fresh[k],out[k],v=>out[k]=v);
  if(typeof fresh.native_post_id==="string"&&/^\d{1,25}$/.test(fresh.native_post_id))out.native_post_id=fresh.native_post_id;
  if(Number.isFinite(Date.parse(fresh.fetched_at_sast))&&(!Number.isFinite(Date.parse(out.fetched_at_sast))||Date.parse(fresh.fetched_at_sast)>Date.parse(out.fetched_at_sast)))out.fetched_at_sast=fresh.fetched_at_sast;
  if(changed&&newer){out.collected_at_sast=fresh.collected_at_sast;out.metrics_source=fresh.metrics_source??out.metrics_source;out.metric_status=fresh.metric_status??out.metric_status;}
  if(typeof fresh.provider==="string"&&!out.provider)out.provider=fresh.provider;
  return out;
 });
}
function refreshMeasuredCoverage(rows){
 if(!Array.isArray(rows))return;
 const measured=rows.filter(p=>[...Object.values(p.metrics||{}),p.impressions,p.reposts,p.clicks].some(integer)).length;
 const card=document.querySelector('.kpi[data-kpi="7"]'),value=card?.querySelector(".card-value");
 if(value)value.textContent=fmt(measured)+" / "+fmt(rows.length);
}
// Native company Clicks are generic post interactions, never outbound clicks.
function linkedinPostClickSummary(rows,observations){
 const group=rows.filter(p=>p.platform==="linkedin");
 const known=new Map(observations.map(o=>[o.receipt_url,o]));
 const measured=[];
 for(const p of group){
  const o=known.get(p.public_url);
  const clickAt=p.metric_observed_at?.clicks||p.collected_at_sast;
  const impressionAt=p.metric_observed_at?.impressions||p.collected_at_sast;
  const sameSample=Number.isFinite(Date.parse(clickAt))&&Date.parse(clickAt)===Date.parse(impressionAt);
  const bufferDay=Number.isFinite(Date.parse(clickAt))?siDate(new Date(clickAt)):null;
  if(integer(p.clicks)&&bufferDay&&(!o||bufferDay>o.observed_day)){
   measured.push({p,clicks:p.clicks,impressions:sameSample&&integer(p.impressions)?p.impressions:null,day:bufferDay,source:"Buffer"});
  }else if(o&&integer(o.clicks)&&integer(o.impressions)){
   measured.push({p,clicks:o.clicks,impressions:o.impressions,day:o.observed_day,source:"Native panel / export"});
  }
 }
 const paired=measured.filter(o=>integer(o.impressions)&&o.impressions>0);
 const sum=(items,k)=>items.reduce((n,o)=>n+o[k],0);
 return {total:group.length,measured,paired:paired.length,clicks:measured.length?sum(measured,"clicks"):null,
   ctr:paired.length?100*sum(paired,"clicks")/sum(paired,"impressions"):null,
   latest:measured.map(o=>o.day).sort().at(-1)};
}
function renderLinkedinPostClicks(rows){
 const root=document.getElementById("linkedin-post-clicks");if(!root)return;
 let observations=[];try{observations=JSON.parse(root.dataset.observations||"[]");}catch{}
 if(!Array.isArray(observations))return;
 const m=linkedinPostClickSummary(rows,observations);
 siText("li-post-clicks",fmt(m.clicks));siText("li-post-clicks-note",m.measured.length+" / "+m.total+" verified posts measured");
 siText("li-post-ctr",m.ctr===null?"N/A":m.ctr.toFixed(2)+"%");siText("li-post-ctr-note",m.paired+" / "+m.total+" posts with matched impressions");
 const manual=m.measured.filter(o=>o.source==="Native panel / export").length;
 siText("li-click-source","All available publication history · "+manual+" native observations · "+(m.measured.length-manual)+" Buffer observations"+(m.latest?" · Latest measurement "+m.latest:"")+" · Native export refresh is manual; Buffer currently omits clicks. Not outbound URL clicks.");
 const list=document.getElementById("li-click-rows");if(!list)return;
 list.replaceChildren();
 for(const o of m.measured.sort((a,b)=>b.p.date_sast.localeCompare(a.p.date_sast))){
  const row=document.createElement("p");row.className="note";row.textContent=o.p.date_sast+" · "+(o.p.post_name||o.p.campaign_key)+" · "+fmt(o.clicks)+" clicks · "+fmt(o.impressions)+" impressions · "+o.source+" · measured "+o.day;list.append(row);
 }
}
function refreshMergedPlatformCards(rows){
 refreshMeasuredCoverage(rows);
 renderLinkedinPostClicks(rows);
 const fields={facebook:["unique_viewers","views","interactions"],instagram:["reach","views","likes"],telegram:["reach","views","interactions"],linkedin:["reach","impressions","reactions"],x:["impressions","likes","reposts"]};
 document.querySelectorAll(".platform-card").forEach((card,i)=>{
  const platform=platforms[i];if(!platform)return;
  const group=rows.filter(p=>p.platform===platform);
  const metric=(p,k)=>k==="unique_viewers"&&p.platform==="facebook"&&p.metrics?.unique_viewers===0&&p.metrics?.views>0?null:["impressions","reposts","clicks","quotes"].includes(k)?p[k]:p.metrics?.[k];
  card.querySelectorAll(".platform-grid>div").forEach((tile,j)=>{
   if(tile.dataset?.metric==="average-views"){
    const vals=group.map(p=>p.metrics?.views).filter(integer),sum=vals.reduce((a,b)=>a+b,0);
    const average=true;
    tile.querySelector("strong").textContent=vals.length?(average?(sum/vals.length).toLocaleString("en-ZA",{minimumFractionDigits:1,maximumFractionDigits:1}):fmt(sum)):"N/A";
    tile.querySelector("small").textContent=average?"Measured posts only":vals.length+" / "+group.length+" available";return;
   }
   const vals=group.map(p=>metric(p,tile.dataset?.metric||fields[platform][j])).filter(integer);
   if(tile.dataset?.optionalMetric==="true")tile.hidden=!vals.length;
   tile.querySelector("strong").textContent=fmt(vals.length?vals.reduce((a,b)=>a+b,0):null);
   tile.querySelector("small").textContent=vals.length+" / "+group.length+" available";
  });
  const measured=group.filter(p=>[...Object.values(p.metrics||{}),p.impressions,p.reposts,p.clicks].some(integer));
  const timestamps=measured.map(p=>Date.parse(p.collected_at_sast)).filter(Number.isFinite);
  const foot=card.querySelector(".platform-foot");if(foot){const tail=foot.querySelector("small")||foot.lastChild,fresh=fmt(measured.length)+" / "+fmt(group.length)+" posts measured";if(tail&&(tail.nodeType===3||tail.tagName==="SMALL")){tail.textContent=fresh;if(tail.tagName==="SMALL"){for(const node of [...foot.childNodes])if(node.nodeType===3)node.remove();}}else foot.append(document.createTextNode(fresh));}
 });
}


function publicationValues(p){
 const metrics=p.metrics||{},labels={facebook:"Facebook",instagram:"Instagram",telegram:"Telegram",linkedin:"LinkedIn",x:"X"},series={daily_rates:"Daily Rates",why_swap:"Why Swap",weekly_gainers:"Weekly Top Gainers"};
 const published=Date.parse(p.published_at_sast),audience=metrics[p.platform==="facebook"?"unique_viewers":"reach"];
 return [labels[p.platform],p.post_name||series[p.campaign_key]||"Other",date(p.published_at_sast),p.slot_label||"N/A",((p.platform==="telegram"||p.platform==="x")&&!integer(audience)?"Not supported":fmt(audience))+(p.platform==="facebook"&&audience===0&&metrics.views>0?"*":""),exposureLabel(p),integer(metrics.views)||["facebook","telegram","instagram"].includes(p.platform)?fmt(metrics.views):"Not supported",integer(p.impressions)||["linkedin","x"].includes(p.platform)?(fmt(p.impressions)+(p.platform==="x"&&integer(p.impressions)&&Number.isFinite(Date.parse(p.metric_observed_at?.impressions||p.collected_at_sast))&&Date.now()-Date.parse(p.metric_observed_at?.impressions||p.collected_at_sast)>=48*3600000?" (old sample)":"")):"Not supported",fmt(metrics.interactions),fmt(metrics.reactions??metrics.likes),fmt(metrics.comments),fmt(metrics.shares),fmt(metrics.saves),fmt(p.reposts),fmt(metrics.link_clicks),Number.isFinite(published)?(Date.now()-published>=86400000?"24h+":"New (<24h)"):"N/A",([...Object.values(metrics),p.impressions,p.reposts,p.clicks].some(integer)?date(p.collected_at_sast):"No usable metrics")];
}
function publicPostUrl(p){
 try{const u=new URL(p.public_url),hosts={facebook:["facebook.com","www.facebook.com","m.facebook.com"],instagram:["instagram.com","www.instagram.com"],telegram:["t.me"],linkedin:["linkedin.com","www.linkedin.com"],x:["x.com","www.x.com","twitter.com","www.twitter.com"]};if(u.protocol==="https:"&&!u.username&&!u.password&&!u.port&&hosts[p.platform]?.includes(u.hostname)&&!/(?:access_token|api_key|secret|token)=/i.test(u.search))return u.href;}catch(_){}return null;
}
function renderPublicationRows(){
 const body=document.getElementById("live-publication-rows");if(!body||!insightRows?.length)return;
 // Older deployed feeds omit source URLs. Preserve the static table until every row can be identified.
 if(insightRows.some(p=>!publicPostUrl(p)))return;
 const fragment=document.createDocumentFragment();
 for(const p of [...insightRows].sort((a,b)=>Date.parse(b.published_at_sast)-Date.parse(a.published_at_sast)).slice(0,10)){
  const tr=document.createElement("tr");publicationValues(p).forEach((v,i)=>{const td=document.createElement("td");if(i===1)td.className="post-name";td.textContent=v;tr.append(td);});
  const td=document.createElement("td"),a=document.createElement("a");a.href=publicPostUrl(p);a.target="_blank";a.rel="noopener noreferrer";a.textContent="View post";td.append(a);tr.append(td);fragment.append(tr);
 }
 body.replaceChildren(fragment);
}
const download=document.querySelector(".download");
if(download)download.addEventListener("click",event=>{
 if(!insightRows?.length||insightRows.some(p=>!publicPostUrl(p)))return;
 event.preventDefault();
 const escape=v=>'"'+String(v??"N/A").replace(/^\s*[=+@-]/,"'$&").replace(/"/g,'""')+'"';
 const columns=["platform","post_name","campaign_key","post_date_sast","published_time_sast","provider_post_id","publication_status","reach","unique_viewers","views","reactions","likes","comments","shares","saves","interactions","link_clicks","impressions","reposts","clicks","public_post_url","provider","publication_mode","scheduled_slot_sast","metrics_collected_sast","metrics_fetched_sast","metric_status","metrics_source","native_post_id","quotes"];
 const exportRow=p=>{const m=p.metrics||{},time=Number.isFinite(Date.parse(p.published_at_sast))?new Intl.DateTimeFormat("en-GB",{timeZone:"Africa/Johannesburg",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"}).format(new Date(p.published_at_sast)):null;
 return [p.platform,p.post_name,p.campaign_key,p.date_sast,time,p.provider_post_id,"PUBLISHED",...["reach","unique_viewers","views","reactions","likes","comments","shares","saves","interactions","link_clicks"].map(k=>m[k]),p.impressions,p.reposts,p.clicks,publicPostUrl(p),p.provider,p.mode,p.slot_label,p.collected_at_sast,p.fetched_at_sast,p.metric_status,p.metrics_source,p.native_post_id,p.quotes];};
 const csv=[columns,...insightRows.map(exportRow)].map(row=>row.map(escape).join(",")).join("\r\n");
 const url=URL.createObjectURL(new Blob([csv],{type:"text/csv;charset=utf-8"})),a=document.createElement("a");a.href=url;a.download="post-performance.csv";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
});

const audienceSeen={};
function renderAudience(d){
 for(const p of platforms){
  const el=document.getElementById("audience-count-"+p);if(!el)continue;
  const a=d.audience?.[p];
  // Compatibility with a heartbeat published before the audience collector.
  const fallback=p==="x"?{count:d.x_account?.profile?.metrics?.followers_count,at:d.x_account?.profile?.at}:p==="telegram"?{count:d.telegram_account?.subscribers,at:d.telegram_account?.at}:null;
  const v=a?.latest||fallback,at=Date.parse(v?.at),valid=integer(v?.count)&&Number.isFinite(at)&&at<=Date.now()+60000;
  if(valid&&at>=(audienceSeen[p]||0)){
   const tile=document.getElementById("audience-"+p);if(tile)tile.dataset.viewEmpty="false";
   audienceSeen[p]=at;el.textContent=fmt(v.count);
   const g=a?.growth_30,known=Number.isSafeInteger(g);
   siText("audience-growth-"+p,known?"30-day growth: "+(g>0?"+":"")+g.toLocaleString("en-ZA"):"30-day growth: awaiting history");
   siText("audience-status-"+p,v.source==="LinkedIn company page owner-supplied observation"?"Manual · LinkedIn page · "+v.at.slice(0,10):v.source==="Buffer Insights owner-supplied observation"?"Manual · Buffer Insights · "+v.at.slice(0,10):(a&&a.status!=="ok"||Date.now()-at>36*3600000?"Retained · ":"Observed · ")+date(v.at));
  }else if(!audienceSeen[p]){
   el.textContent="N/A";siText("audience-growth-"+p,"30-day growth: unavailable");
   siText("audience-status-"+p,a?.reason==="account_link_unavailable"?"Instagram account link unavailable":a?.reason==="identity_mismatch"?"Instagram identity not verified":a?.status==="not_configured"?"Native account authorization required":a?.status==="not_supported"?"Provider does not expose count":a?.status?.startsWith("http_")?"Provider access unavailable":a?.status==="unavailable"?"Count not returned":"Awaiting daily observation");
  }
 }
}
function renderTelegramAccount(d){
 const a=d.telegram_account,tile=document.getElementById("tg-subscriber-tile");if(!tile)return;
 const at=Date.parse(a?.at),valid=integer(a?.subscribers)&&Number.isFinite(at)&&at<=Date.now()+60000&&a?.source==="Telegram public channel preview";
 tile.hidden=!valid;if(!valid)return;
 siText("tg-subscribers",fmt(a.subscribers));const stale=a.status!=="ok"||Date.now()-at>75*60000;siText("tg-subscriber-status",(stale?"Retained · ":"Observed · ")+date(a.at));
}
// Buffer aggregates are a distinct provider window, never added to post totals.
const bufferSeen={};
function renderBufferSummaries(d){
 for(const p of ["instagram","linkedin"]){
  const s=d.buffer_summaries?.[p],at=Date.parse(s?.collected_at),start=Date.parse(s?.start+"T00:00:00Z"),end=Date.parse(s?.end+"T00:00:00Z");
  if(s?.platform!==p||!Number.isFinite(at)||at>Date.now()+60000||!Number.isFinite(start)||end-start!==29*86400000||!integer(s.metrics?.postCount))continue;
  const row=document.getElementById("buffer-row-"+p);
  const renderedAt=Date.parse(row?.dataset?.observedAt||"");
  if(at<(bufferSeen[p]||0)||(Number.isFinite(renderedAt)&&at<renderedAt))continue;
  bufferSeen[p]=at;
  const m=s.metrics,period=s.start+" – "+s.end,observed=date(s.collected_at);
  const format=k=>k==="engagementRate"?(typeof m[k]==="number"&&Number.isFinite(m[k])&&m[k]>=0&&m[k]<=1e12?m[k].toFixed(2)+"%":"N/A"):fmt(m[k]);
  if(row){if(row.dataset)row.dataset.observedAt=s.collected_at;const vals=[p==="instagram"?"Instagram":"LinkedIn",period,...["postCount","reactions","comments","engagementRate","impressions","reach","views"].map(format),observed];row.querySelectorAll("td").forEach((el,i)=>{if(i<vals.length)el.textContent=vals[i];});}
 }
}

function renderBufferUsage(d){
 const u=d.buffer_usage,w=u?.windows?.['2592000'];
 const at=Date.parse(u?.observed_at),valid=integer(w?.quota)&&integer(w?.remaining)&&w.remaining<=w.quota&&Number.isFinite(at)&&at<=Date.now()+60000;
 const status={ok:'Collection completed',partial:'Partial collection',publishing_reserve:'Analytics paused — publishing reserve',quota_headers_unavailable:'Live quota unavailable',rate_limited:'Rate limited',attempted:'Attempt recorded'}[u?.status]||'Awaiting quota observation';
 const bits=[status];
 if(valid){bits.push(fmt(w.quota-w.remaining)+' / '+fmt(w.quota)+' used in provider 30-day window',fmt(w.remaining)+' remaining', 'Observed: '+date(u.observed_at)+(Date.now()-at>5*3600000?' (retained / stale)':''));}
 else bits.push('Provider usage N/A');
 if(integer(u?.requests)&&u.requests<=6)bits.push('Last collection: '+fmt(u.requests)+' / 6 requests');
 bits.push('Four-hour target: up to 1,080 analytics requests / 30 days');
 siText('health-buffer-usage',bits.join(' · '));
}
function renderSystemHealth(d){
 renderBufferUsage(d);
 renderBufferSummaries(d);
 renderTelegramAccount(d);
 renderAudience(d);
 const now=Date.now(),validAt=v=>typeof v==="string"&&Number.isFinite(Date.parse(v))&&Date.parse(v)<=now+60000;
 let attention=0;
 const collectionTimes=[];
 const rows=Array.isArray(insightRows)?insightRows:null;
 for(const p of platforms){
  const check=d.checks?.[p],summary=d.platforms?.[p],group=rows?.filter(r=>r.platform===p);
  const measured=group?group.filter(r=>[...Object.values(r.metrics||{}),r.impressions,r.reposts,r.clicks].some(integer)):null;
  const count=measured?measured.length:summary?.measured,total=group?group.length:summary?.posts;
  const latest=[...(measured?.map(r=>r.collected_at_sast)||[]),summary?.last_metrics].filter(validAt).sort((a,b)=>Date.parse(b)-Date.parse(a))[0];
  const platformName={facebook:'Facebook',instagram:'Instagram',telegram:'Telegram',linkedin:'LinkedIn',x:'X'}[p]||p;
  collectionTimes.push(platformName+': last measurement '+(validAt(latest)?date(latest):'N/A')+'; last check '+(validAt(check?.at)?date(check.at):'N/A'));
  const bufferPlatform=p==="instagram"||p==="linkedin";
  const limit=bufferPlatform?(d.buffer_usage?.four_hour_enabled?5*60:15*60):75;
  const freshness=summary?.freshness;
  const missing=integer(freshness?.missing)?freshness.missing:0,stale=integer(freshness?.stale)?freshness.stale:0;
  const providerLag=bufferPlatform&&((validAt(latest)&&validAt(check?.at)&&Date.parse(check.at)-Date.parse(latest)>4*3600000)||missing>0||stale>0);
  const age=validAt(check?.at)?(now-Date.parse(check.at))/60000:Infinity;
  const raw=String(check?.status||"unknown");
  const xBudget=p==="x"&&d.x_direct?.utc_day===new Date(now).toISOString().slice(0,10)&&integer(d.x_direct?.daily_limit)&&Array.isArray(d.x_direct?.attempted_ids)&&d.x_direct.attempted_ids.length>=d.x_direct.daily_limit&&(count<total||raw==="budget_limited")&&["ok","partial","budget_limited","already_sampled"].includes(raw);
  const budgetAt=d.x_direct?.budget_evaluated_at, budgetCurrent=xBudget&&validAt(budgetAt)&&(now-Date.parse(budgetAt))/60000<=75;
  const label=p==="facebook"&&check?.reason==="auth_http_401"?"Reauthorization required":budgetCurrent?"Budget-limited sample":!validAt(check?.at)?"Check not recorded":age>limit?"Collection overdue":raw==="disabled"?"Disabled":raw==="blocked"||raw.startsWith("http_")?"Provider blocked":raw==="error"||raw==="unavailable"||raw==="not_configured"?"Collection error":(p==="x"&&raw==="budget_limited")||xBudget?"Budget-limited sample":raw==="ok"?(providerLag?"Provider measurements delayed":count<total?"Partial coverage":"Checked successfully"):raw==="waiting_for_sample_age"?"Waiting for mature post sample":raw==="waiting_for_refresh_window"?"Waiting for scheduled refresh":raw==="waiting_for_new_posts"?"Waiting for new posts":raw==="already_sampled"||raw==="no_recent_posts"?"No new eligible sample":raw==="partial"?"Partial collection":"Check: "+raw.slice(0,32);
  const good=label==="Checked successfully"&&missing===0&&stale===0;if(missing||stale||(!good&&label!=="Budget-limited sample"&&label!=="No new eligible sample"&&label!=="Waiting for new posts"&&label!=="Waiting for mature post sample"&&label!=="Waiting for scheduled refresh"))attention++;
  const el=document.getElementById("health-"+p);if(el){el.textContent=(missing||stale)&&label==="Checked successfully"?"Measurements need refresh":label;el.className="health-label "+(good?"collection-good":"collection-warn");}
  siText("hb-"+p,fmt(count)+"/"+fmt(total)+" measured · "+(budgetCurrent?"Budget checked: "+date(budgetAt)+" · Last collector check: ":"Check: ")+date(check?.at)+" · Latest usable: "+date(latest)+(freshness?" · "+fmt(missing)+" missing / "+fmt(stale)+" aging "+freshness.primary+" (24h–30d posts; "+freshness.threshold_hours+"h age threshold)":"")+(p==="x"&&d.x_direct?.historical_sampling_enabled===false?" · Historical paid sampling paused":""));
 }
 siText("live-collection-times",collectionTimes.join(" | "));
 const label=attention?"Analytics: "+attention+" sources need attention":"Analytics: checks current";
 for(const id of ["header-collection","health-collection"]){const el=document.getElementById(id);if(el){el.textContent=label;el.className=(id==="header-collection"?"header-chip ":"")+(attention?"collection-warn":"collection-good");}}
 if(Array.isArray(d.elapsed_unverified)){const missing=d.elapsed_unverified.filter(p=>platforms.includes(p?.platform)&&["daily_rates","why_swap","weekly_gainers"].includes(p?.campaign));siText("elapsed-unverified",fmt(missing.length)+" elapsed planned deliveries without a verified receipt today (may include pauses or exhausted queues)."+(missing.length?" "+missing.map(p=>p.platform+" / "+p.campaign.replaceAll("_"," ")).join("; "):""));}
 if(Array.isArray(d.delivery))siText("health-publishing","Publishing receipts: "+fmt(d.delivery[0])+" verified today · "+fmt(d.delivery[1])+" recorded failures · "+fmt(d.delivery[2])+" pending (failure coverage limited)");
}
function healthUnavailable(){const timestamps=document.getElementById("live-collection-times");if(timestamps&&!timestamps.textContent.startsWith("Live feed unavailable"))timestamps.textContent="Live feed unavailable — "+timestamps.textContent;const tg=document.getElementById("tg-subscriber-status");if(tg)tg.textContent="Feed unavailable · last observation retained";siText("header-collection","Collection status unverified");siText("health-collection","Feed unavailable; last collection status retained");}

async function refresh(){
 updateToday();if(busy||document.hidden)return;busy=true;
 try{
  const res=await fetch(url+"?refresh="+Date.now(),{cache:"no-store",credentials:"omit",referrerPolicy:"no-referrer",signal:AbortSignal.timeout(10000)});
  if(!res.ok)throw Error("feed unavailable");
  const raw=await res.text();if(raw.length>2000000)throw Error("oversize");
  const d=JSON.parse(raw),observed=Date.parse(d.generated_at);
  if(d.schema!==1||!Number.isFinite(observed)||observed>Date.now()+60000||!Array.isArray(d.kpis)||d.kpis.length!==8||!d.kpis.slice(0,7).every(integer)||!/^\d+ \/ \d+$/.test(d.kpis[7]))throw Error("invalid feed");
  if(!d.platforms||!platforms.every(p=>integer(d.platforms[p]?.posts)&&Array.isArray(d.platforms[p]?.metrics)&&d.platforms[p].metrics.length===3&&d.platforms[p].metrics.every(m=>(m.value===null||integer(m.value))&&integer(m.available)&&integer(m.total))))throw Error("invalid platform data");
  if(observed<lastFeed)return; // An older CDN response must never roll back the live feed.
  stamp.textContent=date(d.generated_at);
  if(observed<last){
   if(observed>=lastFeed){
    lastFeed=observed;
    if(Array.isArray(d.posts)&&Array.isArray(insightRows)){
     const existing=new Set(insightRows.map(p=>p.platform+":"+p.provider_post_id));
     const additions=d.posts.filter(p=>p&&platforms.includes(p.platform)&&typeof p.provider_post_id==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(p.date_sast)&&p.metrics&&typeof p.metrics==="object"&&!existing.has(p.platform+":"+p.provider_post_id));
     insightRows=[...mergeOlderMetrics(insightRows,d.posts),...additions];renderInsights();refreshMergedPlatformCards(insightRows);
    }
    if(d.x_account&&(!xAccountState||Date.parse(d.x_account.profile?.at)>=Date.parse(xAccountState.profile?.at)||!xAccountState.profile)){xAccountState=d.x_account;renderXAccount();}
   }
   refreshMeasuredCoverage(insightRows);renderPublicationRows();renderSystemHealth(d);
   const stale=(Date.now()-observed)/60000>40;
   status.textContent=stale?"Data feed stale · latest measurements retained":"Feed connected · newer publishing snapshot retained";
   status.className=stale?"hb-warn":"hb-good";
   updateHeader(stale?"warning":"active",stale?"Heartbeat stale":"Heartbeat active",observed);return;
  }
  last=observed;lastFeed=observed;
  if(Array.isArray(d.posts)){
   const old=new Map((insightRows||[]).map(p=>[p.platform+":"+p.provider_post_id,p]));
   const incoming=d.posts.filter(p=>p&&platforms.includes(p.platform)&&typeof p.date_sast==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(p.date_sast)&&p.metrics&&typeof p.metrics==="object");
   const merged=mergeOlderMetrics(insightRows||[],incoming),byKey=new Map(merged.map(p=>[p.platform+":"+p.provider_post_id,p]));
   insightRows=incoming.map(p=>{const prior=byKey.get(p.platform+":"+p.provider_post_id);return prior?{...p,...prior,public_url:p.public_url||prior.public_url,provider:p.provider??prior.provider,status:p.status??prior.status,metric_status:prior.metric_status??p.metric_status,fetched_at_sast:prior.fetched_at_sast??p.fetched_at_sast,metrics_source:prior.metrics_source??p.metrics_source}:p;});renderInsights();}

  xAccountState=d.x_account||null;renderXAccount();
  document.querySelectorAll(".kpi[data-kpi]").forEach(card=>{const i=Number(card.dataset.kpi),el=card.querySelector(".card-value");if(el)el.textContent=i===7?d.kpis[i]:fmt(d.kpis[i]);if(i===4){const note=card.querySelector(".note");if(note)note.textContent=fmt(d.kpis[1])+" scheduled · "+fmt(Math.max(0,d.kpis[4]-d.kpis[1]))+" other verified";}});
  renderPublicationRows();
  document.querySelectorAll(".platform-card").forEach((card,i)=>{
   const p=d.platforms[platforms[i]];if(!p)return;
   card.querySelector(".tiny-pill").textContent=p.posts+" posts";
   if(!card.querySelector("[data-metric]"))card.querySelectorAll(".platform-grid>div").forEach((tile,j)=>{const m=p.metrics[j];if(m){tile.querySelector("strong").textContent=fmt(m.value);tile.querySelector("small").textContent=m.available+" / "+m.total+" available";}});
   const foot=card.querySelector(".platform-foot");if(foot){const tail=foot.querySelector("small")||foot.lastChild;const fresh=fmt(p.measured)+" / "+fmt(p.posts)+" posts measured";if(tail&&(tail.nodeType===3||tail.tagName==="SMALL")){tail.textContent=fresh;if(tail.tagName==="SMALL"){for(const node of [...foot.childNodes])if(node.nodeType===3)node.remove();}}else foot.append(document.createTextNode(fresh));}
  });
  if(Array.isArray(d.posts)&&Array.isArray(insightRows))refreshMergedPlatformCards(insightRows);
  const charts=document.querySelectorAll(".chart-grid .chart-card");
  if(charts.length>=2){donut(charts[0],platforms.map(p=>d.platforms[p].posts),colors[0]);donut(charts[1],d.content,colors[1]);if(charts.length>=3)donut(charts[2],d.coverage,colors[2]);}
  if(Array.isArray(d.delivery)&&d.delivery.length===3&&d.delivery.every(integer))document.querySelectorAll(".delivery-stats b").forEach((e,i,all)=>e.textContent=fmt(d.delivery[i+(all.length===2?1:0)]));
  stamp.textContent=date(d.generated_at);
  renderSystemHealth(d);
  const age=(Date.now()-observed)/60000;
  status.textContent=age>40?"Data feed stale · last values retained":"Connected · checking every 60 seconds";
  status.className=age>40?"hb-warn":"hb-good";
  updateHeader(age>40?"warning":"active",age>40?"Heartbeat stale":"Heartbeat active",observed);
 }catch(_){healthUnavailable();status.textContent="Refresh unavailable · last values retained";status.className="hb-warn";updateHeader("warning","Heartbeat unavailable");}
 finally{busy=false;}
}
if(Array.isArray(insightRows))renderLinkedinPostClicks(insightRows);
refresh();setInterval(refresh,60000);document.addEventListener("visibilitychange",()=>{if(!document.hidden)refresh();});
if(typeof window!=="undefined"){window.addEventListener("pageshow",refresh);window.addEventListener("online",refresh);}
})();
