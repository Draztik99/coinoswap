import test from "node:test";
import assert from "node:assert/strict";
import {DatabaseSync} from "node:sqlite";
import worker,{route,destination,eligible,LinkTrackerStore,PLATFORMS,ASSETS} from "./worker.mjs";
const now=Date.parse("2026-12-11T15:00:00Z");
const nav={"User-Agent":"Mozilla/5.0 Chrome/140","Sec-Fetch-Mode":"navigate","Sec-Fetch-Dest":"document"};
const path="/r/x/why-swap/2026-12-11/gram";
test("every mapped asset preserves swap parameters and UTM; no arbitrary targets",()=>{
 for(const platform of PLATFORMS)for(const [asset,network] of Object.entries(ASSETS)){
  const p=route("/r/"+platform+"/why-swap/2026-12-11/"+asset),u=new URL(destination(p));
  assert.equal(u.origin,"https://www.coinoswap.com");assert.equal(u.searchParams.get("to"),asset);assert.equal(u.searchParams.get("toNetwork"),network);assert.equal(u.searchParams.get("fromNetwork"),"trx");assert.equal(u.searchParams.get("amount"),"500");assert.equal(u.searchParams.get("utm_source"),platform);
 }
 for(const p of ["/report","/r/x/why-swap/2026-02-30/gram","/r/x/why-swap/2026-12-11/evil","/r/x/daily-rates/2026-12-11/gram","/r/x/why-swap/2026-12-11/constructor"])assert.equal(route(p),null);
});
test("preview, head, unknown browser and invalid age excluded",()=>{
 const req=(h,method="GET")=>new Request("https://tracker.test"+path,{headers:h,method});
 assert.equal(eligible(req(nav),route(path),now),true);
 for(const h of [{...nav,"User-Agent":"TelegramBot"},{...nav,"Sec-Purpose":"prefetch"},{"User-Agent":"Mozilla/5.0"}])assert.equal(eligible(req(h),route(path),now),false);
 assert.equal(eligible(req(nav,"HEAD"),route(path),now),false);
 assert.equal(eligible(req(nav),route(path),now-86400000),false);
});
test("public report forbidden; direct redirect survives unavailable storage",async()=>{
 const p="/r/telegram/daily-rates/"+new Date().toISOString().slice(0,10),pending=[];
 const ctx={waitUntil:p=>pending.push(p)},env={};
 const response=await worker.fetch(new Request("https://tracker.test"+p+"?url=https://evil.test",{headers:nav}),env,ctx);
 assert.equal(response.status,302);assert.equal(new URL(response.headers.get("Location")).origin,"https://www.coinoswap.com");
 assert.equal((await worker.fetch(new Request("https://tracker.test/report"),env,ctx)).status,404);
 await Promise.all(pending);
});
test("SQLite aggregation is atomic, capped, private and uses click date",async()=>{
 const db=new DatabaseSync(":memory:");
 const sql={exec:(q,...args)=>{const s=db.prepare(q);return /^SELECT/i.test(q)?s.all(...args):(s.run(...args),[]);}};
 const storage={sql,transactionSync:f=>{db.exec("BEGIN");try{f();db.exec("COMMIT");}catch(e){db.exec("ROLLBACK");throw e;}}};
 const store=new LinkTrackerStore({storage}),d=new Date(Date.now()+7200000).toISOString().slice(0,10);
 const record=()=>store.fetch(new Request("https://internal/record",{method:"POST",body:JSON.stringify({path:"/r/telegram/daily-rates/"+d})}));
 await record();await record();
 const report=async()=>await (await store.fetch(new Request("https://internal/report?period=7"))).json();
 assert.equal((await report()).rows[0].clicks,2);assert.equal((await report()).rows[0].platform,"telegram");
 db.prepare("UPDATE clicks SET n=1000").run();await record();assert.equal((await report()).rows[0].clicks,1000);
 const custom=await (await store.fetch(new Request("https://internal/report?period=custom&start="+d+"&end="+d))).json();
 assert.equal(custom.rows[0].clicks,1000);assert.equal(custom.start,d);assert.equal(custom.end,d);
 const older=new Date(Date.parse(d)-180*86400000).toISOString().slice(0,10);
 const wide=await (await store.fetch(new Request("https://internal/report?period=custom&start="+older+"&end="+d))).json();
 assert.equal(wide.retention_limited,true);assert.equal(wide.rows[0].clicks,1000);assert.notEqual(wide.coverage_start,older);
 const outside=await (await store.fetch(new Request("https://internal/report?period=custom&start="+older+"&end="+older))).json();
 assert.equal(outside.coverage_start,null);assert.deepEqual(outside.rows,[]);
 assert.equal((await store.fetch(new Request("https://internal/report?period=custom&start=2026-02-30&end="+d))).status,400);
 assert.equal((await store.fetch(new Request("https://internal/report?period=99"))).status,400);
 db.close();
});
