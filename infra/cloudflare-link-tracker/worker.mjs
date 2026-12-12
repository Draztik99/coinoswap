// Public redirects, with a fixed destination map. No visitor identifiers.
export const PLATFORMS=["facebook","instagram","linkedin","x","telegram"];
export const SERIES=["daily-rates","why-swap","weekly-gainers"];
export const ASSETS=Object.fromEntries("sol tao lyx zec xlm dgb kas bdx trx dcr ltc arrr algo doge near cc xmr".split(" ").map(k=>[k,k]));
Object.assign(ASSETS,{gram:"ton",usdc:"eth",usdt:"eth"});
const DAY=86400000;
export const sastDay=now=>new Date(now+7200000).toISOString().slice(0,10);
export function route(path){
 const m=/^\/r\/(facebook|instagram|linkedin|x|telegram)\/(daily-rates|why-swap|weekly-gainers)\/(\d{4}-\d{2}-\d{2})(?:\/([a-z0-9]{1,12}))?$/.exec(path);
 if(!m)return null;
 const [,platform,series,date,asset]=m, t=Date.parse(date+"T00:00:00Z");
 if(!Number.isFinite(t)||new Date(t).toISOString().slice(0,10)!==date)return null;
 if(series==="why-swap"?(!asset||!Object.hasOwn(ASSETS,asset)):!!asset)return null;
 return {platform,series,date,asset:asset||""};
}
export function destination(p){
 const q=new URLSearchParams();
 if(p.series==="why-swap")for(const [k,v] of Object.entries({to:p.asset,toNetwork:ASSETS[p.asset],from:"usdt",fromNetwork:"trx",sell:"500",amount:"500",direction:"direct"}))q.set(k,v);
 q.set("utm_source",p.platform);q.set("utm_medium","social");q.set("utm_campaign",p.series.replaceAll("-","_"));q.set("utm_content",(p.asset||p.series.replaceAll("-","_"))+"_"+p.date.replaceAll("-",""));
 return "https://www.coinoswap.com/?"+q;
}
export function eligible(request,p,now){
 if(request.method!=="GET")return false;
 const age=Date.parse(sastDay(now))-Date.parse(p.date);
 if(age<0||age>=90*DAY)return false;
 const h=request.headers,ua=h.get("User-Agent")||"",purpose=[h.get("Purpose"),h.get("Sec-Purpose"),h.get("X-Purpose")].join(" ");
 if(!ua||/bot|crawl|spider|slurp|preview|unfurl|facebookexternalhit|facebot|telegrambot|linkedinbot|twitterbot|curl|wget|headless|python|scanner|monitor/i.test(ua)||/prefetch|preview|prerender/i.test(purpose))return false;
 // Conservative: require explicit browser navigation. In-app browsers missing these headers are not counted.
 return h.get("Sec-Fetch-Mode")==="navigate"&&h.get("Sec-Fetch-Dest")==="document"&&/mozilla/i.test(ua);
}
const headers={"Cache-Control":"no-store, max-age=0","Referrer-Policy":"no-referrer","X-Robots-Tag":"noindex, nofollow","X-Content-Type-Options":"nosniff"};
const json=(d,status=200)=>Response.json(d,{status,headers});
export class LinkTrackerStore{
 constructor(ctx){this.storage=ctx.storage;this.sql=ctx.storage.sql;
  this.sql.exec("CREATE TABLE IF NOT EXISTS clicks (day TEXT NOT NULL, platform TEXT NOT NULL, series TEXT NOT NULL, publication TEXT NOT NULL, asset TEXT NOT NULL, n INTEGER NOT NULL, PRIMARY KEY(day,platform,series,publication,asset))");
  this.sql.exec("CREATE TABLE IF NOT EXISTS daily (day TEXT PRIMARY KEY, n INTEGER NOT NULL)");
 }
 async fetch(req){
  const u=new URL(req.url),now=Date.now(),day=sastDay(now);
  if(u.pathname==="/health"&&req.method==="GET"){this.sql.exec("SELECT 1");return json({schema:1,state:"ready"});}
  if(u.pathname==="/record"&&req.method==="POST"){
   const body=await req.json(),p=route(body.path);
   if(!p||Date.parse(day)-Date.parse(p.date)<0||Date.parse(day)-Date.parse(p.date)>=90*DAY)return json({state:"ignored"});
   this.storage.transactionSync(()=>{
    const total=[...this.sql.exec("SELECT n FROM daily WHERE day=?",day)][0]?.n||0;
    if(total>=2000)return;
    if(!total){const cutoff=sastDay(now-90*DAY);this.sql.exec("DELETE FROM clicks WHERE day<?",cutoff);this.sql.exec("DELETE FROM daily WHERE day<?",cutoff);}
    const existing=[...this.sql.exec("SELECT n FROM clicks WHERE day=? AND platform=? AND series=? AND publication=? AND asset=?",day,p.platform,p.series,p.date,p.asset)][0]?.n||0;
    if(existing>=1000)return;
    this.sql.exec("INSERT INTO clicks VALUES (?,?,?,?,?,1) ON CONFLICT(day,platform,series,publication,asset) DO UPDATE SET n=n+1",day,p.platform,p.series,p.date,p.asset);
    this.sql.exec("INSERT INTO daily VALUES (?,1) ON CONFLICT(day) DO UPDATE SET n=n+1",day);
   });
   return json({state:"accepted"});
  }
  if(u.pathname==="/report"&&req.method==="GET"){
   const period=u.searchParams.get("period")||"30";
   if(!["7","30","mtd","custom"].includes(period))return json({error:"bad_period"},400);
   const valid=d=>typeof d==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(d)&&Number.isFinite(Date.parse(d+"T00:00:00Z"))&&new Date(d+"T00:00:00Z").toISOString().slice(0,10)===d;
   const start=period==="custom"?u.searchParams.get("start"):period==="mtd"?day.slice(0,7)+"-01":sastDay(now-(Number(period)-1)*DAY);
   const end=period==="custom"?u.searchParams.get("end"):day;
   if(!valid(start)||!valid(end)||start<"2000-01-01"||start>end||end>day)return json({error:"bad_range"},400);
   const cutoff=sastDay(now-90*DAY),coverage_start=start<cutoff?cutoff:start;
   const available=end>=coverage_start;
   const rows=available?[...this.sql.exec("SELECT platform,series,SUM(n) AS clicks FROM clicks WHERE day BETWEEN ? AND ? GROUP BY platform,series ORDER BY platform,series",coverage_start,end)]:[];
   const capped_days=available?([...this.sql.exec("SELECT COUNT(*) AS n FROM daily WHERE day BETWEEN ? AND ? AND n>=2000",coverage_start,end)][0]?.n||0):0;
   return json({schema:1,period,start,end,coverage_start:available?coverage_start:null,coverage_end:available?end:null,retention_limited:start<cutoff,generated_at:new Date(now).toISOString(),rows,capped_days});
  }
  return json({error:"not_found"},404);
 }
}
export default {
 async fetch(req,env,ctx){
  const u=new URL(req.url);
  if(u.pathname==="/health"&&req.method==="GET"){
   try{const store=env.LINK_TRACKER_STORE.get(env.LINK_TRACKER_STORE.idFromName("coinoswap-link-tracker-v1"));const r=await store.fetch("https://internal/health");return r.ok?json({schema:1,state:"ready"}):json({state:"unavailable"},503);}catch{return json({state:"unavailable"},503);}
  }
  const p=route(u.pathname);
  if(!p||!["GET","HEAD"].includes(req.method))return json({error:"not_found"},404);
  if(eligible(req,p,Date.now())){
   // Delivery is independent of storage health. Never forward request headers or IP.
   ctx.waitUntil((async()=>{try{const store=env.LINK_TRACKER_STORE.get(env.LINK_TRACKER_STORE.idFromName("coinoswap-link-tracker-v1"));await store.fetch("https://internal/record",{method:"POST",body:JSON.stringify({path:u.pathname})});}catch{}})());
  }
  return new Response(null,{status:302,headers:{...headers,Location:destination(p)}});
 }
};
