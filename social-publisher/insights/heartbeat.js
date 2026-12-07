/* Read public aggregate feed only. No credentials, no social posting. */
(() => {
"use strict";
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
let busy=false,last=Date.parse(status.dataset.buildAt)||0;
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
async function refresh(){
 updateToday();if(busy||document.hidden)return;busy=true;
 try{
  const res=await fetch(url,{cache:"no-cache",credentials:"omit",referrerPolicy:"no-referrer",signal:AbortSignal.timeout(10000)});
  if(!res.ok)throw Error("feed unavailable");
  const raw=await res.text();if(raw.length>2000000)throw Error("oversize");
  const d=JSON.parse(raw),observed=Date.parse(d.generated_at);
  if(d.schema!==1||!Number.isFinite(observed)||observed>Date.now()+60000||!Array.isArray(d.kpis)||d.kpis.length!==8||!d.kpis.slice(0,7).every(integer)||!/^\d+ \/ \d+$/.test(d.kpis[7]))throw Error("invalid feed");
  if(!d.platforms||!platforms.every(p=>integer(d.platforms[p]?.posts)&&Array.isArray(d.platforms[p]?.metrics)&&d.platforms[p].metrics.length===3&&d.platforms[p].metrics.every(m=>(m.value===null||integer(m.value))&&integer(m.available)&&integer(m.total))))throw Error("invalid platform data");
  stamp.textContent=date(d.generated_at);
  if(observed<last){status.textContent="Feed older than displayed snapshot · latest build retained";status.className="hb-warn";updateHeader("warning","Heartbeat syncing");return;}
  last=observed;
  document.querySelectorAll(".kpi .card-value").forEach((el,i)=>{el.textContent=i===7?d.kpis[i]:fmt(d.kpis[i]);});
  document.querySelectorAll(".platform-card").forEach((card,i)=>{
   const p=d.platforms[platforms[i]];if(!p)return;
   card.querySelector(".tiny-pill").textContent=p.posts+" posts";
   card.querySelectorAll(".platform-grid>div").forEach((tile,j)=>{const m=p.metrics[j];if(m){tile.querySelector("strong").textContent=fmt(m.value);tile.querySelector("small").textContent=m.available+" / "+m.total+" available";}});
   const foot=card.querySelector(".platform-foot");if(foot){const tail=foot.lastChild;const fresh=fmt(p.measured)+" measured records · latest usable metrics "+date(p.last_metrics);if(tail&&tail.nodeType===3)tail.textContent=fresh;else foot.append(document.createTextNode(fresh));}
  });
  const charts=document.querySelectorAll(".chart-grid .chart-card");
  if(charts.length>=3){donut(charts[0],platforms.map(p=>d.platforms[p].posts),colors[0]);donut(charts[1],d.content,colors[1]);donut(charts[2],d.coverage,colors[2]);}
  if(Array.isArray(d.delivery)&&d.delivery.length===3&&d.delivery.every(integer))document.querySelectorAll(".delivery-stats b").forEach((e,i)=>e.textContent=fmt(d.delivery[i]));
  const link=document.querySelector("#traffic .traffic-grid .card-value");if(link&&d.link_clicks){link.textContent=fmt(d.link_clicks.value);const note=link.parentElement.querySelector(".note");if(note)note.textContent=fmt(d.link_clicks.available)+" / "+fmt(d.link_clicks.total)+" posts available · provider link-click fields only";}
  platforms.forEach(p=>{const row=document.getElementById("hb-"+p);if(row){const check=d.checks?.[p];row.textContent="Metrics: "+date(d.platforms[p].last_metrics)+(check?" · check "+date(check.at)+" ("+(["ok","partial","error"].includes(check.status)?check.status:"unknown")+")":"");}});
  stamp.textContent=date(d.generated_at);
  const age=(Date.now()-observed)/60000;
  status.textContent=age>40?"Data feed stale · last values retained":"Connected · checking every 60 seconds";
  status.className=age>40?"hb-warn":"hb-good";
  updateHeader(age>40?"warning":"active",age>40?"Heartbeat stale":"Heartbeat active",observed);
 }catch(_){status.textContent="Refresh unavailable · last values retained";status.className="hb-warn";updateHeader("warning","Heartbeat unavailable");}
 finally{busy=false;}
}
refresh();setInterval(refresh,60000);document.addEventListener("visibilitychange",()=>{if(!document.hidden)refresh();});
})();
