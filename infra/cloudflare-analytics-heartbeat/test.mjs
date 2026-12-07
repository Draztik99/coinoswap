import test from "node:test";
import assert from "node:assert/strict";
import worker,{tick} from "./src/index.mjs";
const now=Date.parse("2026-12-07T18:12:00Z");
const env={GITHUB_ACTIONS_TOKEN:"mock-only"};
function mock({age=40,runs=[],dispatch=204,runStatus=200}={}){
 const calls=[];
 const request=async(url,options)=>{calls.push({url,options});
 if(url.includes("raw.githubusercontent.com"))return Response.json({schema:1,generated_at:new Date(now-age*60000).toISOString()});
 if(url.includes("/runs?"))return Response.json({workflow_runs:runs},{status:runStatus});
 return new Response(dispatch===204?null:"{}",{status:dispatch});
 };return {calls,request};
}
test("fresh feed skips GitHub authenticated reads and dispatch",async()=>{const m=mock({age:29});assert.equal((await tick({},m.request,now)).status,"fresh");assert.equal(m.calls.length,1);assert.equal(m.calls[0].options.headers.Authorization,undefined);});
test("stale feed dispatches only fixed analytics workflow on main",async()=>{const m=mock();assert.equal((await tick(env,m.request,now)).status,"dispatch_accepted_not_verified");assert.equal(m.calls.length,3);assert.match(m.calls[2].url,/coinoswap-analytics-heartbeat\.yml\/dispatches$/);assert.deepEqual(JSON.parse(m.calls[2].options.body),{ref:"main"});});
test("active run prevents dispatch",async()=>{const m=mock({runs:[{status:"queued"}]});assert.equal((await tick(env,m.request,now)).status,"run_already_active");assert.equal(m.calls.length,2);});
test("recent run settles before another dispatch",async()=>{const m=mock({runs:[{status:"completed",created_at:new Date(now-60000).toISOString()}]});assert.equal((await tick(env,m.request,now)).status,"recent_run_settling");});
test("missing secret or API failure fails closed",async()=>{let m=mock();await assert.rejects(tick({},m.request,now));m=mock({runStatus:403});await assert.rejects(tick(env,m.request,now));assert.equal(m.calls.length,2);m=mock({dispatch:403});await assert.rejects(tick(env,m.request,now));});
test("no public HTTP execution",async()=>{assert.equal((await worker.fetch()).status,404);});

test("default runtime fetch keeps global receiver",async()=>{const original=globalThis.fetch;const m=mock({age:29});try{globalThis.fetch=function(url,opts){assert.equal(this,globalThis);return m.request(url,opts);};assert.equal((await tick({},undefined,now)).status,"fresh");}finally{globalThis.fetch=original;}});
test("raw network failure falls back to public Contents endpoint without credentials",async()=>{const calls=[];const request=async(url,options)=>{calls.push({url,options});if(url.includes("raw.githubusercontent.com"))throw new TypeError("Illegal invocation");return Response.json({schema:1,generated_at:new Date(now-60000).toISOString()});};assert.equal((await tick(env,request,now)).status,"fresh");assert.equal(calls.length,2);assert.match(calls[1].url,/contents\/heartbeat\.json\?ref=dashboard-heartbeat/);assert.equal(calls[1].options.headers.Authorization,undefined);});
test("both feed routes failing never dispatch",async()=>{let calls=0;await assert.rejects(tick(env,async()=>{calls++;throw new TypeError("network");},now),/feed_fallback_network_error/);assert.equal(calls,2);});

test("all outbound requests use manual redirects on older Workers compatibility dates",async()=>{const m=mock();const request=async(url,options)=>{assert.equal(options.redirect,"manual");return m.request(url,options);};assert.equal((await tick(env,request,now)).status,"dispatch_accepted_not_verified");});
test("redirect from authenticated workflow endpoint fails closed without sending credentials onward",async()=>{const m=mock({runStatus:302});await assert.rejects(tick(env,m.request,now),/github_runs_http_302/);assert.equal(m.calls.length,2);});
