import {test} from 'node:test';
import assert from 'node:assert/strict';
import {socialArrival} from './arrival-handler.mjs';
const make=(body,origin="https://www.coinoswap.com")=>new Request(origin+"/api/social-arrival",{method:"POST",headers:{origin,"sec-fetch-site":"same-origin","content-type":"application/json"},body:JSON.stringify(body)});
test("only registered campaign atomic query; no visitor information",async()=>{
 const calls=[];const db={query:async(...args)=>calls.push(args)};
 const r=await socialArrival(make({ref:"cs-x-ws-20261208"}),db);
 assert.equal(r.status,204);assert.equal(calls.length,1);
 assert.deepEqual(calls[0][1],["cs-x-ws-20261208"]);
 assert.match(calls[0][0],/WHERE ref=\$1 AND enabled/);
 assert.match(calls[0][0],/ON CONFLICT/);
});
test("reject foreign origin, arbitrary ids and extra personal fields",async()=>{
 let n=0;const db={query:async()=>n++};
 assert.equal((await socialArrival(make({ref:"cs-x-ws-20261208"},"https://example.com"),db)).status,403);
 assert.equal((await socialArrival(make({ref:"visitor-123"}),db)).status,400);
 assert.equal((await socialArrival(make({ref:"cs-x-ws-20261208",wallet:"not allowed"}),db)).status,400);
 assert.equal(n,0);
});
test("database error does not expose details",async()=>{
 const r=await socialArrival(make({ref:"cs-x-ws-20261208"}),{query:async()=>{throw Error("private connection");}});
 assert.equal(r.status,503);assert.equal(await r.text(),"");
});
