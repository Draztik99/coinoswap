import test from "node:test";
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {classify,observations,parseGrant,PrivateXStore,xrequest,campaignCatalog,selectCampaigns} from "../private-x/worker.mjs";
const source=await readFile(new URL("../../../functions/api/private-x.js",import.meta.url),"utf8");
const {verifyAccess,onRequest,accessToken,accessResult}=await import("data:text/javascript;base64,"+Buffer.from(source).toString("base64"));
const now=Date.parse("2026-12-07T12:00:00Z"),owner="1534920623335555073";
const post=()=>({id:"123",author_id:owner,created_at:"2026-12-07T11:00:00Z",entities:{urls:[{expanded_url:"https://www.coinoswap.com/"}]},non_public_metrics:{url_link_clicks:0},public_metrics:{impression_count:100}});
test("measured zero and same-observation impressions",()=>{
 const [row]=observations({data:[post()]},now);
 assert.equal(row.all_url_clicks,0);assert.equal(row.website_link_clicks,0);assert.equal(row.impressions,100);
});
test("other or ambiguous URLs never attributed",()=>{
 const p=post();p.entities.urls.push({expanded_url:"https://x.com/CoinoSwap/status/123/photo/1"});
 assert.equal(classify(p),false);assert.equal(observations({data:[p]},now)[0].website_link_clicks,null);
 p.entities.urls=[{expanded_url:"https://coinoswap.com",unwound_url:"https://example.com"}];assert.equal(classify(p),false);
});
test("first-party X redirect is attributable only for exact production routes",()=>{
 const p=post(),origin="https://coinoswap-link-tracker.dave-d61.workers.dev";
 for(const path of ["/r/x/daily-rates/2026-12-07","/r/x/weekly-gainers/2026-12-04","/r/x/why-swap/2026-12-07/gram"]){
  p.entities.urls=[{expanded_url:origin+path}];assert.equal(classify(p),true);
  assert.equal(observations({data:[p]},now)[0].website_link_clicks,0);
  p.entities.urls[0].unwound_url="https://www.coinoswap.com/?utm_source=x";assert.equal(classify(p),true);
 }
 for(const url of [origin+"/r/x/daily-rates/2026-02-30",origin+"/r/x/why-swap/2026-12-07/notreal",origin+"/r/telegram/daily-rates/2026-12-07",origin+"/r/x/daily-rates/2026-12-07?next=https://evil.test",origin+"/health","https://coinoswap-link-tracker.other.workers.dev/r/x/daily-rates/2026-12-07"]){
  p.entities.urls=[{expanded_url:url}];assert.equal(classify(p),false);
 }
 p.entities.urls=[{expanded_url:origin+"/r/x/daily-rates/2026-12-07",unwound_url:"https://evil.test/"}];assert.equal(classify(p),false);
 p.entities.urls=[{expanded_url:origin+"/r/x/daily-rates/2026-12-07"},{expanded_url:"https://coinoswap.com"}];assert.equal(classify(p),false);
});
test("wrong identity, duplicates and expired rows",()=>{
 const p=post();assert.throws(()=>observations({data:[p,p]},now));p.author_id="wrong";assert.throws(()=>observations({data:[p]},now));
 p.author_id=owner;p.created_at="2026-10-01T00:00:00Z";assert.deepEqual(observations({data:[p]},now),[]);
});
test("refresh rotation only exact read scopes",()=>{
 const payload={access_token:"fake-access",refresh_token:"fake-refresh",scope:"tweet.read users.read offline.access",token_type:"bearer",expires_in:7200};
 assert.equal(parseGrant(payload,now).expires_at,now+7200000);
 assert.throws(()=>parseGrant({...payload,scope:payload.scope+" tweet.write"},now));
 assert.throws(()=>parseGrant({...payload,refresh_token:null},now));
});
test("disabled collector has no storage or network dependency",async()=>{
 const obj=new PrivateXStore({storage:null},{});
 const r=await obj.fetch(new Request("https://internal/collect",{method:"POST"}));assert.deepEqual(await r.json(),{state:"disabled"});
});
test("unauthenticated requests never touch binding",async()=>{
 const env={PRIVATE_X_REPORT_ENABLED:"true",PRIVATE_X_STORE:{get(){throw Error("must not be reached");}}};
 assert.equal((await onRequest({request:new Request("https://coinoswap-analytics-team.pages.dev/api/private-x"),env})).status,403);
 assert.equal((await onRequest({request:new Request("https://preview.coinoswap-analytics-team.pages.dev/api/private-x"),env})).status,403);
});
test("Access JWT signature, issuer, audience and lifetime",async()=>{
 const keys=await crypto.subtle.generateKey({name:"RSASSA-PKCS1-v1_5",modulusLength:2048,publicExponent:new Uint8Array([1,0,1]),hash:"SHA-256"},true,["sign","verify"]);
 const jwk=await crypto.subtle.exportKey("jwk",keys.publicKey);jwk.kid="fixture";
 const env={PRIVATE_X_ACCESS_ISSUER:"https://test.cloudflareaccess.com",PRIVATE_X_ACCESS_AUD:"fixture-aud"};
 const opts={now:1000,fetchKeys:async()=>Response.json({keys:[jwk]})};
 const encode=o=>Buffer.from(JSON.stringify(o)).toString("base64url");
 async function token(changes={}){
  const h=encode({alg:"RS256",kid:"fixture"}),p=encode({iss:env.PRIVATE_X_ACCESS_ISSUER,aud:[env.PRIVATE_X_ACCESS_AUD],exp:1100,email:"fixture@example.test",...changes});
  const sig=await crypto.subtle.sign("RSASSA-PKCS1-v1_5",keys.privateKey,new TextEncoder().encode(h+"."+p));return h+"."+p+"."+Buffer.from(sig).toString("base64url");
 }
 const valid=await token();assert.equal(await verifyAccess(valid,env,opts),true);
 // Exercise the actual default production fetch path using the Workers receiver contract.
 const originalFetch=globalThis.fetch;
 try{
  globalThis.fetch=function(url,options){assert.equal(this,globalThis);assert.equal(url,env.PRIVATE_X_ACCESS_ISSUER+"/cdn-cgi/access/certs");assert.equal(options.redirect,"manual");assert.equal(options.headers,undefined);return Promise.resolve(Response.json({keys:[jwk]}));};
  assert.equal(await accessResult(valid,env,{now:1000}),"ok");
  globalThis.fetch=function(){assert.equal(this,globalThis);return Promise.resolve(new Response(null,{status:302,headers:{Location:"https://other.example/"}}));};
  assert.equal(await accessResult(valid,env,{now:1000}),"signing_keys_unavailable");
  globalThis.fetch=function(){throw Error("network unavailable");};
  assert.equal(await accessResult(valid,env,{now:1000}),"signing_keys_unavailable");
 }finally{globalThis.fetch=originalFetch;}
 const request=new Request("https://coinoswap-analytics-team.pages.dev/api/private-x",{headers:{Cookie:"CF_Authorization="+valid}});
 assert.equal(await verifyAccess(accessToken(request),env,opts),true);
 assert.equal(await verifyAccess(accessToken(request),{...env,PRIVATE_X_ACCESS_AUD:"wrong"},opts),false);
 assert.equal(await verifyAccess(valid,{...env,PRIVATE_X_ACCESS_AUD:" fixture-aud "},opts),true);
 assert.equal(await verifyAccess(await token({aud:["other"]}),env,opts),false);
 assert.equal(await verifyAccess(await token({iss:"https://wrong.cloudflareaccess.com"}),env,opts),false);
 assert.equal(await verifyAccess(await token({exp:1000}),env,opts),false);
 assert.equal(await verifyAccess(await token({nbf:1001}),env,opts),false);
 assert.equal(await verifyAccess(valid.split(".").slice(0,2).join(".")+".AAAA",env,opts),false);
});

test("header preferred and browser cookie fallback remains signed",()=>{
 const url="https://coinoswap-analytics-team.pages.dev/api/private-x";
 assert.equal(accessToken(new Request(url,{headers:{Cookie:"other=1; CF_Authorization=fixture.jwt.sig"}})),"fixture.jwt.sig");
 assert.equal(accessToken(new Request(url,{headers:{Cookie:"CF_Authorization=fixture.jwt.sig","Cf-Access-Jwt-Assertion":"header.jwt.sig"}})),"header.jwt.sig");
 assert.equal(accessToken(new Request(url,{headers:{Cookie:"CF_Authorization=a; CF_Authorization=b"}})),null);
});
test("safe failure codes and missing-session rejection",async()=>{
 const env={PRIVATE_X_ACCESS_ISSUER:"https://test.cloudflareaccess.com",PRIVATE_X_ACCESS_AUD:"fixture-aud"};
 assert.equal(await accessResult(null,env),"session_missing");
 assert.equal(await accessResult("bad-token",env),"session_invalid");
 assert.equal(await accessResult(null,{}),"access_configuration");
});

// Browser polling must be authenticated GET-only, never an X collection trigger.
test("private report refreshes while visible without requesting provider collection",async()=>{
 const {runInNewContext}=await import("node:vm");
 const script=await readFile(new URL("../private-x/dashboard.js",import.meta.url),"utf8");
 const ids={"private-x-clicks":{},"si-period":{value:"30",addEventListener(){}}, "si-channel":{value:"all",addEventListener(){}},"px-status":{}};
 const calls=[];let timer;
 const document={hidden:false,getElementById:id=>ids[id]??null,addEventListener(){}};
 runInNewContext(script,{document,Date,Intl,AbortSignal,setInterval(fn,delay){assert.equal(delay,300000);timer=fn;},fetch:async(url,options)=>{calls.push({url,options});return Response.json({schema:1,status:{state:"not_collected"},rows:[]});}});
 await new Promise(resolve=>setImmediate(resolve));
 assert.equal(calls.length,1);assert.equal(ids["px-status"].textContent,"No private sample collected yet");
 await timer();assert.equal(calls.length,2);
 document.hidden=true;await timer();assert.equal(calls.length,2);
 assert.ok(calls.every(({url,options})=>url==="/api/private-x"&&options.credentials==="same-origin"&&!options.method));
});


test("interrupted refresh records current reauthorization requirement without calling X",async()=>{
 const values=new Map([["grant_state",{id:"fixture-bootstrap-123",phase:"refresh_pending"}],["status",{state:"collection_unavailable",attempt_at:"2026-12-09T17:15:17Z"}]]);
 const storage={get:async k=>values.get(k),put:async(k,v)=>values.set(k,v)};
 const env={PRIVATE_X_ENABLED:"true",PRIVATE_X_BUDGET_APPROVED:"true",PRIVATE_X_BOOTSTRAP_ID:"fixture-bootstrap-123",X_CLIENT_ID:"fixture-client",PRIVATE_X_ENCRYPTION_KEY:"00".repeat(32)};
 const obj=new PrivateXStore({storage},env);
 const r=await obj.fetch(new Request("https://internal/collect",{method:"POST"}));
 assert.equal((await r.json()).state,"reauthorization_required");
 assert.equal(values.get("status").state,"reauthorization_required");
 assert.notEqual(values.get("status").attempt_at,"2026-12-09T17:15:17Z");
});
test("configuration failure reports a safe category and no secrets",async()=>{
 const values=new Map();
 const obj=new PrivateXStore({storage:{put:async(k,v)=>values.set(k,v)}},{PRIVATE_X_ENABLED:"true",PRIVATE_X_BUDGET_APPROVED:"true"});
 const r=await obj.fetch(new Request("https://internal/collect",{method:"POST"}));
 assert.equal(r.status,503);
 assert.equal((await r.json()).state,"not_configured");
 assert.equal(values.get("status").state,"not_configured");
});

test("X request uses compatible manual redirect mode and never follows credentials",async()=>{
 const original=globalThis.fetch;let calls=0;
 try{
  globalThis.fetch=async function(url,options){
   assert.equal(this,globalThis);assert.equal(options.redirect,"manual");
   assert.equal(url,"https://api.x.com/2/oauth2/token");
   calls++;return new Response(null,{status:302,headers:{Location:"https://other.example/token"}});
  };
  await assert.rejects(xrequest("oauth2/token",{method:"POST",body:new URLSearchParams({refresh_token:"fixture"})}),/x_http_302/);
  assert.equal(calls,1);
 }finally{globalThis.fetch=original;}
});
test("one authorized compatibility recovery uses existing bootstrap once, then enforces daily limit",async()=>{
 const original=globalThis.fetch, originalNow=Date.now;
 Date.now=()=>Date.parse("2026-12-11T15:00:00Z");
 const values=new Map([["grant_state",{id:"fixture-bootstrap-123",phase:"refresh_pending"}],["attempt_day","2026-12-11"],["status",{state:"token_exchange_failed"}]]);
 const storage={get:async k=>values.get(k),put:async(k,v)=>values.set(k,v),transaction:async fn=>fn(storage),list:async()=>new Map([...values].filter(([k])=>k.startsWith("post:"))),delete:async k=>values.delete(k)};
 const env={PRIVATE_X_ENABLED:"true",PRIVATE_X_BUDGET_APPROVED:"true",PRIVATE_X_BOOTSTRAP_ID:"fixture-bootstrap-123",X_CLIENT_ID:"fixture-client",PRIVATE_X_ENCRYPTION_KEY:"00".repeat(32),PRIVATE_X_BOOTSTRAP_REFRESH:"fixture-refresh",PRIVATE_X_COMPAT_RECOVERY:"true"};
 let reads=0,refreshes=0;
 try{
  globalThis.fetch=async(url,options)=>{
   assert.equal(options.redirect,"manual");
   if(url.endsWith("/oauth2/token")){refreshes++;assert.equal(options.body.get("refresh_token"),"fixture-refresh");return Response.json({access_token:"fixture-access",refresh_token:"rotated-refresh",scope:"tweet.read users.read offline.access",token_type:"bearer",expires_in:7200});}
   reads++;return Response.json({data:[{...post(),created_at:"2026-12-11T12:00:00Z",non_public_metrics:{url_link_clicks:2}}]});
  };
  const obj=new PrivateXStore({storage},env);
  const req=()=>new Request("https://internal/collect",{method:"POST"});
  assert.equal((await (await obj.fetch(req())).json()).state,"ok");
  assert.equal(values.get("post:123").all_url_clicks,2);
  assert.equal((await (await obj.fetch(req())).json()).state,"daily_limit");
  assert.equal(refreshes,1);assert.equal(reads,1);
 }finally{globalThis.fetch=original;Date.now=originalNow;}
});

test("verified catalog chooses actual campaign IDs, not arbitrary timeline posts",()=>{
 const t=Date.parse("2026-12-11T17:00:00Z");
 const p=(id,at,campaign="why_swap")=>({platform:"x",status:"PUBLISHED",campaign_key:campaign,native_post_id:id,public_url:"https://x.com/CoinoSwap/status/"+id,published_at_sast:at});
 const feed={schema:1,generated_at:new Date(t).toISOString(),posts:[p("1","2026-12-11T10:00:00Z"),p("2","2026-12-10T10:00:00Z"),p("3","2026-11-12T10:00:00Z"),p("4","2026-12-11T10:00:00Z","unknown")]};
 const catalog=campaignCatalog(feed,t);
 assert.deepEqual(selectCampaigns(catalog,new Map(),t).map(p=>p.id),["3","1","2"]);
 assert.deepEqual(selectCampaigns(catalog,new Map([["post:1",{all_url_clicks:0,collected_at:new Date(t).toISOString()}]]),t).map(p=>p.id),["3","2"]);
 assert.throws(()=>campaignCatalog({...feed,generated_at:"2026-12-01T00:00:00Z"},t),/stale/);
 assert.throws(()=>campaignCatalog({...feed,posts:[{...feed.posts[0],public_url:"https://example.com/1"}]},t),/invalid/);
 const requested=new Map([["123",{campaign:"why_swap"}]]);
 assert.equal(observations({data:[{...post(),created_at:"2026-12-11T10:00:00Z"}]},t,requested)[0].campaign,"why_swap");
 assert.throws(()=>observations({data:[{...post(),id:"999"}]},t,requested),/identity_mismatch/);
});

test("normal campaign collection refreshes token, queries exact IDs once, stores partial counts privately",async()=>{
 const original=globalThis.fetch, originalNow=Date.now;
 const t=Date.parse("2026-12-12T17:15:00Z");Date.now=()=>t;
 const values=new Map();
 const storage={get:async k=>values.get(k),put:async(k,v)=>values.set(k,v),transaction:async fn=>fn(storage),list:async()=>new Map([...values].filter(([k])=>k.startsWith("post:"))),delete:async k=>values.delete(k)};
 const env={PRIVATE_X_ENABLED:"true",PRIVATE_X_BUDGET_APPROVED:"true",PRIVATE_X_REPORT_ENABLED:"true",PRIVATE_X_BOOTSTRAP_ID:"fixture-bootstrap-123",X_CLIENT_ID:"fixture-client",PRIVATE_X_ENCRYPTION_KEY:"00".repeat(32),PRIVATE_X_BOOTSTRAP_REFRESH:"fixture-refresh"};
 const fixture=(id,campaign)=>({platform:"x",status:"PUBLISHED",campaign_key:campaign,native_post_id:id,public_url:"https://x.com/CoinoSwap/status/"+id,published_at_sast:"2026-12-12T10:00:00Z"});
 let reads=0,refreshes=0,feeds=0;
 try{
  globalThis.fetch=async(url,options)=>{
   assert.equal(options.redirect,"manual");
   if(url.startsWith("https://raw.githubusercontent.com/")){feeds++;assert.equal(options.headers.Authorization,undefined);return Response.json({schema:1,generated_at:new Date(t).toISOString(),posts:[fixture("123","why_swap"),fixture("124","daily_rates")]});}
   if(url.endsWith("/oauth2/token")){refreshes++;return Response.json({access_token:"fixture-access",refresh_token:"rotated-refresh",scope:"tweet.read users.read offline.access",token_type:"bearer",expires_in:7200});}
   reads++;const u=new URL(url);assert.equal(u.pathname,"/2/tweets");assert.equal(u.searchParams.get("ids"),"123,124");
   assert.equal(options.headers.Authorization,"Bearer fixture-access");
   return Response.json({data:[{...post(),created_at:"2026-12-12T10:00:00Z",non_public_metrics:{url_link_clicks:3}}],errors:[{resource_id:"124"}]});
  };
  const obj=new PrivateXStore({storage},env);
  const req=()=>new Request("https://internal/collect",{method:"POST"});
  assert.equal((await (await obj.fetch(req())).json()).state,"partial");
  assert.equal(values.get("post:123").all_url_clicks,3);
  assert.equal(values.get("post:123").campaign,"why_swap");
  assert.equal(values.get("post:124"),undefined);
  assert.equal((await (await obj.fetch(req())).json()).state,"daily_limit");
  const report=await (await obj.fetch(new Request("https://internal/report"))).json();
  assert.equal(report.catalog.posts.length,2);assert.equal(report.rows.length,1);
  assert.equal(reads,1);assert.equal(refreshes,1);assert.equal(feeds,1);
 }finally{globalThis.fetch=original;Date.now=originalNow;}
});
