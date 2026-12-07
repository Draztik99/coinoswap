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
test("fresh feed skips GitHub authenticated reads and dispatch",async()=>{const m=mock({age:29});assert.equal((await tick({},m.request,now)).status,"fresh");assert.equal(m.calls.length,1);assert.equal(m.calls[0].options.headers,undefined);});
test("stale feed dispatches only fixed analytics workflow on main",async()=>{const m=mock();assert.equal((await tick(env,m.request,now)).status,"dispatch_accepted_not_verified");assert.equal(m.calls.length,3);assert.match(m.calls[2].url,/coinoswap-analytics-heartbeat\.yml\/dispatches$/);assert.deepEqual(JSON.parse(m.calls[2].options.body),{ref:"main"});});
test("active run prevents dispatch",async()=>{const m=mock({runs:[{status:"queued"}]});assert.equal((await tick(env,m.request,now)).status,"run_already_active");assert.equal(m.calls.length,2);});
test("recent run settles before another dispatch",async()=>{const m=mock({runs:[{status:"completed",created_at:new Date(now-60000).toISOString()}]});assert.equal((await tick(env,m.request,now)).status,"recent_run_settling");});
test("missing secret or API failure fails closed",async()=>{let m=mock();await assert.rejects(tick({},m.request,now));m=mock({runStatus:403});await assert.rejects(tick(env,m.request,now));assert.equal(m.calls.length,2);m=mock({dispatch:403});await assert.rejects(tick(env,m.request,now));});
test("no public HTTP execution",async()=>{assert.equal((await worker.fetch()).status,404);});
