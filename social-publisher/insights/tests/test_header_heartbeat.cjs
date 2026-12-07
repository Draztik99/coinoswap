// Offline browser-state smoke tests; never fetch real data.
const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const {test}=require('node:test');
const script=fs.readFileSync(require('node:path').join(__dirname,'..','heartbeat.js'),'utf8');
const names=['facebook','instagram','telegram','linkedin','x'];
async function run({age=0,fail=false,older=false}={}){
 const ids={};
 for(const id of ['hb-status','hb-updated','header-heartbeat','header-heartbeat-label','header-updated','header-today',...names.map(n=>'hb-'+n)]) ids[id]={textContent:'',className:'',dataset:{}};
 ids['hb-status'].dataset.buildAt=new Date(Date.now()-(older?0:120)*60000).toISOString();
 ids['header-updated'].textContent='Build time';
 const data={schema:1,generated_at:new Date(Date.now()-age*60000-1000).toISOString(),kpis:[0,0,0,0,0,0,0,'0 / 0'],platforms:Object.fromEntries(names.map(n=>[n,{posts:0,metrics:[1,2,3].map(()=>({value:null,available:0,total:0}))}]))};
 const document={hidden:false,getElementById:id=>ids[id]||null,querySelectorAll:()=>[],querySelector:()=>null,addEventListener:()=>{}};
 vm.runInNewContext(script,{document,Date,Intl,AbortSignal,setInterval:()=>{},fetch:async()=>{if(fail)throw Error('network');return {ok:true,text:async()=>JSON.stringify(data)};}});
 await new Promise(resolve=>setImmediate(resolve));
 return ids;
}
test('fresh valid feed is green and updates displayed date',async()=>{const ids=await run();assert.match(ids['header-heartbeat'].className,/ active$/);assert.equal(ids['header-heartbeat-label'].textContent,'Heartbeat active');assert.match(ids['header-updated'].textContent,/SAST$/);});
test('stale data is amber',async()=>{const ids=await run({age:41});assert.match(ids['header-heartbeat'].className,/warning$/);assert.equal(ids['header-heartbeat-label'].textContent,'Heartbeat stale');});
test('failed network preserves previous date',async()=>{const ids=await run({fail:true});assert.equal(ids['header-heartbeat-label'].textContent,'Heartbeat unavailable');assert.equal(ids['header-updated'].textContent,'Build time');});
test('older feed cannot overwrite newer build',async()=>{const ids=await run({older:true});assert.equal(ids['header-heartbeat-label'].textContent,'Heartbeat syncing');assert.equal(ids['header-updated'].textContent,'Build time');});
