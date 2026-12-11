// Private X analytics. No public worker URL; all state remains in one Durable Object.
const OWNER="1534920623335555073", SCOPES=["offline.access","tweet.read","users.read"];
const BASE="https://api.x.com/2/", DAY=86400000, MAX=5;
const safeCount=v=>Number.isSafeInteger(v)&&v>=0&&v<=1e12?v:null;
const validToken=v=>typeof v==="string"&&v.length>0&&v.length<=8192&&!/\s/.test(v);
const encoder=new TextEncoder(), decoder=new TextDecoder();
const FEED="https://raw.githubusercontent.com/Draztik99/coinoswap/dashboard-heartbeat/heartbeat.json";
const CAMPAIGNS=new Set(["why_swap","daily_rates","weekly_gainers"]);
export function campaignCatalog(feed,now){
  if(feed?.schema!==1&&feed?.schema!==2&&feed?.schema!==3)throw Error("campaign_catalog_invalid");
  const stamp=Date.parse(feed.generated_at);
  if(!Number.isFinite(stamp)||stamp>now+60000||now-stamp>48*3600000||!Array.isArray(feed.posts)||feed.posts.length>3000)throw Error("campaign_catalog_stale");
  const seen=new Set(),out=[];
  for(const p of feed.posts){
    if(p.platform!=="x"||p.status!=="PUBLISHED"||!CAMPAIGNS.has(p.campaign_key))continue;
    const id=p.native_post_id,at=Date.parse(p.published_at_sast);
    if(typeof id!=="string"||!/^\d{1,25}$/.test(id)||!Number.isFinite(at)||seen.has(id))throw Error("campaign_catalog_invalid");
    const url=new URL(p.public_url);
    if(url.protocol!=="https:"||!["x.com","www.x.com","twitter.com","www.twitter.com"].includes(url.hostname)||url.username||url.password||url.port||url.pathname.toLowerCase().replace(/\/$/,"")!=="/coinoswap/status/"+id)throw Error("campaign_catalog_invalid");
    seen.add(id);
    if(at<=now&&now-at<30*DAY)out.push({id,campaign:p.campaign_key,published_at:new Date(at).toISOString()});
  }
  return out;
}
export function selectCampaigns(catalog,stored,now){
  const localDay=t=>new Date(t+7200000).toISOString().slice(0,10);
  const due=catalog.filter(p=>{const old=stored.get("post:"+p.id);return !old||!Number.isFinite(Date.parse(old.collected_at))||now-Date.parse(old.collected_at)>=DAY;});
  const missing=p=>!safeCount(stored.get("post:"+p.id)?.all_url_clicks)&&safeCount(stored.get("post:"+p.id)?.all_url_clicks)!==0;
  // Protect the last opportunity to read private metrics before the 30-day limit.
  const expiring=due.filter(p=>now-Date.parse(p.published_at)>=28*DAY).sort((a,b)=>Date.parse(a.published_at)-Date.parse(b.published_at));
  const today=due.filter(p=>missing(p)&&localDay(Date.parse(p.published_at))===localDay(now));
  const backlog=due.filter(missing).sort((a,b)=>Date.parse(a.published_at)-Date.parse(b.published_at));
  const refresh=due.filter(p=>!missing(p)).sort((a,b)=>Date.parse(stored.get("post:"+a.id).collected_at)-Date.parse(stored.get("post:"+b.id).collected_at));
  return [...new Map([...expiring,...today,...backlog,...refresh].map(p=>[p.id,p])).values()].slice(0,MAX);
}
async function readCatalog(now){
  const r=await globalThis.fetch(FEED,{redirect:"manual",signal:AbortSignal.timeout(10000),headers:{Accept:"application/json"}});
  if(!r.ok)throw Error("campaign_catalog_unavailable");
  const raw=await r.text();if(raw.length>2000000)throw Error("campaign_catalog_invalid");
  return campaignCatalog(JSON.parse(raw),now);
}
export function classify(post){
  const links=post?.entities?.urls;
  if(!Array.isArray(links)||links.length!==1||post?.referenced_tweets?.length)return false;
  const u=links[0], targets=[u?.expanded_url,u?.unwound_url].filter(Boolean);
  return targets.length>0&&targets.every(v=>{
    try{
      const p=new URL(v);
      if(p.protocol!=="https:"||p.username||p.password||p.port)return false;
      if(["coinoswap.com","www.coinoswap.com"].includes(p.hostname))return true;
      // The production first-party redirect has fixed CoinoSwap destinations.
      // Do not accept lookalike Worker hosts, arbitrary paths or query redirects.
      if(p.origin!=="https://coinoswap-link-tracker.dave-d61.workers.dev"||p.search||p.hash)return false;
      const m=/^\/r\/x\/(daily-rates|weekly-gainers|why-swap)\/(\d{4}-\d{2}-\d{2})(?:\/([a-z0-9]{1,12}))?$/.exec(p.pathname);
      if(!m)return false;
      const t=Date.parse(m[2]+"T00:00:00Z");
      if(!Number.isFinite(t)||new Date(t).toISOString().slice(0,10)!==m[2])return false;
      return m[1]==="why-swap"?["sol","tao","lyx","zec","xlm","dgb","kas","bdx","trx","dcr","ltc","arrr","algo","doge","near","cc","xmr","gram","usdc","usdt"].includes(m[3]):!m[3];
    }catch{return false;}
  });
}
export function observations(payload,now,requested=null){
  if(!Array.isArray(payload?.data)||payload.data.length>MAX)throw Error("invalid_data");
  const seen=new Set(),out=[];
  for(const p of payload.data){
    if(!/^\d{1,25}$/.test(p.id)||seen.has(p.id)||p.author_id!==OWNER)throw Error("identity_mismatch");
    if(requested&&!requested.has(p.id))throw Error("identity_mismatch");
    seen.add(p.id);
    const created=Date.parse(p.created_at);
    if(!Number.isFinite(created)||created>now||now-created>=30*DAY)continue;
    const all=safeCount(p.non_public_metrics?.url_link_clicks);
    const site=classify(p);
    out.push({id:p.id,created_at:new Date(created).toISOString(),collected_at:new Date(now).toISOString(),
      all_url_clicks:all,website_link_clicks:site?all:null,classification:site?"verified_single_site":"unverified_or_multiple",
      impressions:safeCount(p.public_metrics?.impression_count),...(requested?{campaign:requested.get(p.id).campaign}:{})});
  }
  return out;
}
export function parseGrant(p,now,priorScope){
  const s=p?.scope??priorScope;
  if(typeof s!=="string"||s.split(/\s+/).sort().join(" ")!==SCOPES.join(" ")||
     !validToken(p?.access_token)||!validToken(p?.refresh_token)||p?.token_type?.toLowerCase()!=="bearer"||
     !Number.isSafeInteger(p.expires_in)||p.expires_in<1||p.expires_in>86400)throw Error("invalid_grant");
  return {access_token:p.access_token,refresh_token:p.refresh_token,scope:SCOPES.join(" "),expires_at:now+p.expires_in*1000};
}
async function key(env){
  const h=env.PRIVATE_X_ENCRYPTION_KEY;
  if(typeof h!=="string"||!/^[a-f0-9]{64}$/i.test(h))throw Error("missing_key");
  return crypto.subtle.importKey("raw",Uint8Array.from(h.match(/../g),x=>parseInt(x,16)),"AES-GCM",false,["encrypt","decrypt"]);
}
async function seal(grant,env){
  const iv=crypto.getRandomValues(new Uint8Array(12));
  const data=await crypto.subtle.encrypt({name:"AES-GCM",iv},await key(env),encoder.encode(JSON.stringify(grant)));
  return {iv:[...iv],data:[...new Uint8Array(data)]};
}
async function unseal(value,env){
  const data=await crypto.subtle.decrypt({name:"AES-GCM",iv:Uint8Array.from(value.iv)},await key(env),Uint8Array.from(value.data));
  return JSON.parse(decoder.decode(data));
}
export async function xrequest(path,options={}){
  // Compatibility dates before 2026-12-22 reject redirect:error unless opted in.
  // Manual mode never forwards OAuth credentials to a redirect destination.
  const r=await globalThis.fetch(BASE+path,{...options,redirect:"manual",signal:AbortSignal.timeout(10000)});
  if(!r.ok)throw Error("x_http_"+r.status);
  const raw=await r.text();if(raw.length>256000)throw Error("oversize");
  return JSON.parse(raw);
}
function reply(data,status=200){return Response.json(data,{status,headers:{"Cache-Control":"private, no-store, max-age=0","X-Content-Type-Options":"nosniff"}});}
export class PrivateXStore {
  constructor(ctx,env){this.storage=ctx.storage;this.env=env;this.busy=false;}
  async fetch(req){
    const path=new URL(req.url).pathname;
    if(path==="/report"&&req.method==="GET"){
      if(this.env.PRIVATE_X_REPORT_ENABLED!=="true")return reply({status:"disabled",rows:[]},503);
      const status=await this.storage.get("status")??{state:"not_collected"};
      const catalog=await this.storage.get("campaign_catalog")??null;
      const rows=await this.storage.list({prefix:"post:",limit:2000});
      return reply({schema:1,status,catalog,rows:[...rows.values()].sort((a,b)=>b.created_at.localeCompare(a.created_at))});
    }
    if(path!=="/collect"||req.method!=="POST")return reply({error:"not_found"},404);
    if(this.env.PRIVATE_X_ENABLED!=="true"||this.env.PRIVATE_X_BUDGET_APPROVED!=="true")return reply({state:"disabled"});
    if(this.busy)return reply({state:"busy"});
    this.busy=true;
    try{return reply(await this.collect());}
    catch(e){
      // Never log provider responses, tokens, or raw errors. A reserved day is never retried.
      const safeReasons=new Set(["not_configured","missing_key","missing_bootstrap","invalid_grant","invalid_data","identity_mismatch","oversize","grant_decryption_failed","token_exchange_failed","timeline_read_failed","campaign_catalog_invalid","campaign_catalog_stale","campaign_catalog_unavailable"]);
      const state=/^x_http_[1-5][0-9]{2}$/.test(e?.message)||safeReasons.has(e?.message)?e.message:"collection_unavailable";
      await this.storage.put("status",{state,attempt_at:new Date().toISOString()});
      return reply({state},503);
    }finally{this.busy=false;}
  }
  async collect(){
    const now=Date.now(),day=new Date(now).toISOString().slice(0,10);
    const id=this.env.PRIVATE_X_BOOTSTRAP_ID;
    if(typeof id!=="string"||!/^[A-Za-z0-9_-]{16,100}$/.test(id)||!validToken(this.env.X_CLIENT_ID))throw Error("not_configured");
    await key(this.env);
    // Bootstrap is one-use per ID. A new authorization requires a fresh operator ID.
    let state=await this.storage.get("grant_state");
    if(state?.id!==id){
      if(!validToken(this.env.PRIVATE_X_BOOTSTRAP_REFRESH))throw Error("missing_bootstrap");
      state={id,phase:"ready",encrypted:await seal({refresh_token:this.env.PRIVATE_X_BOOTSTRAP_REFRESH,scope:SCOPES.join(" "),expires_at:0},this.env)};
      await this.storage.put("grant_state",state);
    }
    let recovery=false;
    // Incident recovery is limited to Dec 11, the freshly renewed bootstrap,
    // and the confirmed pre-timeline failure. Never replay after this one try.
    // The operator must first confirm fetch_redirect_error was not enabled.
    if(state.phase==="refresh_pending"&&day==="2026-12-11"&&this.env.PRIVATE_X_COMPAT_RECOVERY==="true"){
      const last=await this.storage.get("status");
      const reservedDay=await this.storage.get("attempt_day");
      const marker=await this.storage.get("compat_recovery_20261211");
      if(!marker&&reservedDay===day&&["token_exchange_failed","reauthorization_required"].includes(last?.state)&&validToken(this.env.PRIVATE_X_BOOTSTRAP_REFRESH)){
        await this.storage.put("compat_recovery_20261211",true);
        state={id,phase:"ready",encrypted:await seal({refresh_token:this.env.PRIVATE_X_BOOTSTRAP_REFRESH,scope:SCOPES.join(" "),expires_at:0},this.env)};
        await this.storage.put("grant_state",state);
        recovery=true;
      }
    }
    if(state.phase!=="ready"){
      const status={state:"reauthorization_required",attempt_at:new Date(now).toISOString()};
      await this.storage.put("status",status);
      return status;
    }
    // Read public verified campaign IDs before reserving the paid X request.
    // Legacy dated incident recovery is retained only for its original test path.
    if(!recovery&&await this.storage.get("attempt_day")===day)return {state:"daily_limit"};
    let selected=null;
    if(!recovery){
      let catalog;
      try{catalog=await readCatalog(now);}catch(e){if(/^campaign_catalog_/.test(e?.message))throw e;throw Error("campaign_catalog_unavailable");}
      await this.storage.put("campaign_catalog",{at:new Date(now).toISOString(),posts:catalog});
      selected=selectCampaigns(catalog,await this.storage.list({prefix:"post:",limit:2000}),now);
      if(!selected.length){const status={state:"no_campaigns_due",attempt_at:new Date(now).toISOString()};await this.storage.put("status",status);return status;}
    }
    // Reserve before paid I/O; at most five distinct IDs in one batch per UTC day.
    const reserved=await this.storage.transaction(async tx=>{
      if(await tx.get("attempt_day")===day)return false;
      await tx.put("attempt_day",day);return true;
    });
    if(!reserved&&!recovery)return {state:"daily_limit"};
    let grant;
    try{grant=await unseal(state.encrypted,this.env);}catch{throw Error("grant_decryption_failed");}
    if(!grant.access_token||grant.expires_at<=now+300000){
      // A crash or uncertain response must not replay a potentially rotated token.
      await this.storage.put("grant_state",{id,phase:"refresh_pending"});
      let payload;
      try{payload=await xrequest("oauth2/token",{method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded"},
        body:new URLSearchParams({grant_type:"refresh_token",client_id:this.env.X_CLIENT_ID,refresh_token:grant.refresh_token})});}
      catch(e){if(/^x_http_[1-5][0-9]{2}$/.test(e?.message))throw e;throw Error("token_exchange_failed");}
      grant=parseGrant(payload,Date.now(),grant.scope);
      await this.storage.put("grant_state",{id,phase:"ready",encrypted:await seal(grant,this.env)});
    }
    const fields="author_id,created_at,entities,attachments,referenced_tweets,public_metrics,non_public_metrics";
    const q=new URLSearchParams(selected?{ids:selected.map(p=>p.id).join(","),"tweet.fields":fields}:{max_results:String(MAX),exclude:"retweets,replies","tweet.fields":fields});
    let payload;
    try{payload=await xrequest((selected?"tweets?":"users/"+OWNER+"/tweets?")+q,{headers:{Authorization:"Bearer "+grant.access_token}});}
    catch(e){if(/^x_http_[1-5][0-9]{2}$/.test(e?.message))throw e;throw Error("timeline_read_failed");}
    const fresh=observations(payload,Date.now(),selected?new Map(selected.map(p=>[p.id,p])):null);
    // One record per native post ID. Never sum repeated lifetime observations.
    for(const row of fresh){
      const k="post:"+row.id,old=await this.storage.get(k);
      if(row.all_url_clicks!==null||!old||old.all_url_clicks===null)await this.storage.put(k,row);
      else if(row.campaign&&!old.campaign)await this.storage.put(k,{...old,campaign:row.campaign});
    }
    // At most 5 new rows/day; a 365-day retention window fits the bounded list.
    const rows=await this.storage.list({prefix:"post:",limit:2000});
    for(const [k,v] of rows)if(Date.parse(v.created_at)<now-365*DAY)await this.storage.delete(k);
    const status={state:selected&&fresh.length<selected.length?"partial":"ok",collected_at:new Date().toISOString(),sample_size:fresh.length,requested_size:selected?.length??MAX,measured_size:fresh.filter(p=>p.all_url_clicks!==null).length};
    await this.storage.put("status",status);
    return status;
  }
}
export default {
  fetch(){return new Response("Not found",{status:404});},
  async scheduled(_controller,env,ctx){
    if(env.PRIVATE_X_ENABLED!=="true"||env.PRIVATE_X_BUDGET_APPROVED!=="true")return;
    ctx.waitUntil(env.PRIVATE_X_STORE.get(env.PRIVATE_X_STORE.idFromName("coinoswap-x-owner")).fetch("https://internal/collect",{method:"POST"}));
  }
};
