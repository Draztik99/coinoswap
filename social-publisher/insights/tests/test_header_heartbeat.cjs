// Offline browser-state smoke tests; never fetch real data.
const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const {test}=require('node:test');
const script=fs.readFileSync(require('node:path').join(__dirname,'..','heartbeat.js'),'utf8');
const names=['facebook','instagram','telegram','linkedin','x'];
async function run({age=0,fail=false,older=false,account=false,telegram=false,buffer=false,newerBuffer=false,audience=false,budget=false,fullBudget=false,facebookAuth=false}={}){
 const ids={},requests=[];
 for(const id of ['hb-status','hb-updated','header-collection','health-collection','health-publishing','live-collection-times',...names.map(n=>'health-'+n),'header-heartbeat','header-heartbeat-label','header-updated','header-today',...names.map(n=>'hb-'+n)]) ids[id]={textContent:'',className:'',dataset:{}};
 ids['hb-status'].dataset.buildAt=new Date(Date.now()-(older?0:120)*60000).toISOString();
 ids['header-updated'].textContent='Build time';
 const data={schema:1,generated_at:new Date(Date.now()-age*60000-1000).toISOString(),kpis:[0,0,0,0,0,0,0,'0 / 0'],platforms:Object.fromEntries(names.map(n=>[n,{posts:0,metrics:[1,2,3].map(()=>({value:null,available:0,total:0}))}]))};
 if(facebookAuth)data.checks={facebook:{at:data.generated_at,status:"error",reason:"auth_http_401"}};
 if(budget||fullBudget){
  data.platforms.x.last_metrics=new Date(Date.now()-8*3600000).toISOString();
  data.platforms.x.posts=3;data.platforms.x.measured=fullBudget?3:2;
  data.checks={x:{at:new Date(Date.now()-6*3600000).toISOString(),status:fullBudget?"budget_limited":"ok"}};
  data.x_direct={utc_day:new Date().toISOString().slice(0,10),daily_limit:2,attempted_ids:["1","2"],historical_sampling_enabled:false,budget_evaluated_at:data.generated_at};
 }
 if(audience){
  for(const n of names)for(const field of ["count","growth","status"])ids["audience-"+field+"-"+n]={textContent:""};
  data.audience={facebook:{latest:{count:12,at:data.generated_at},growth_30:-3,status:"ok"},instagram:{latest:null,status:"http_403"},telegram:{latest:{count:344,at:data.generated_at},growth_30:0,status:"ok"},linkedin:{latest:null,status:"not_supported"},x:{latest:{count:2901,at:data.generated_at},growth_30:null,status:"ok"}};
 }
 if(buffer){
  const parts=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:'Africa/Johannesburg',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()).map(p=>[p.type,p.value]));
  const end=parts.year+'-'+parts.month+'-'+parts.day,start=new Date(Date.parse(end+'T00:00:00Z')-29*86400000).toISOString().slice(0,10);
  ids['buffer-row-instagram']={dataset:{observedAt:new Date(Date.parse(data.generated_at)+(newerBuffer?500: -500)).toISOString()},cells:Array.from({length:10},()=>({textContent:'Build value'})),querySelectorAll(){return this.cells;}};
  data.buffer_summaries={instagram:{platform:'instagram',start,end,collected_at:data.generated_at,metrics:{postCount:5,engagementRate:11.11,reactions:2,comments:0}}};
 }
 if(telegram){for(const id of ['tg-subscriber-tile','tg-subscribers','tg-subscriber-status'])ids[id]={textContent:'',hidden:true};data.telegram_account={subscribers:344,at:data.generated_at,status:'ok',source:'Telegram public channel preview'};}
 if(account){
  for(const id of ['xa-followers','xa-following','xa-post-count','xa-sample','xa-engagement','xa-status','si-posts','si-impressions'])ids[id]={textContent:''};
  ids['si-period']={value:'30',addEventListener:()=>{}};
  ids['si-channel']={value:'x',addEventListener:()=>{}};
  const parts=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:'Africa/Johannesburg',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()).map(p=>[p.type,p.value]));const day=parts.year+'-'+parts.month+'-'+parts.day;
  const published=new Date(Date.now()-3600000).toISOString();
  const row={platform:'x',provider_post_id:'buffer:123456',date_sast:day,published_at_sast:published,campaign_key:'why_swap',metrics:{likes:null,comments:null},impressions:null,collected_at_sast:null};
  const newRow={...row,provider_post_id:'buffer:987654',metrics:{likes:0,comments:0},impressions:12,collected_at_sast:published};
  ids['social-insights']={dataset:{posts:JSON.stringify([row,newRow])}};
  data.posts=[{...row,native_post_id:'123456789',metrics:{likes:1,comments:0,saves:0},impressions:57,reposts:0,quotes:0,collected_at_sast:data.generated_at}];
  data.x_account={status:'ok',profile:{at:data.generated_at,metrics:{followers_count:2901,following_count:134,tweet_count:551}},daily:{},history:{}};
 }
 const value={textContent:"0 / 2"},kpi={dataset:{kpi:"7"},querySelector:s=>s===".card-value"?value:null};
 ids.coverage=value;
 const document={hidden:false,getElementById:id=>ids[id]||null,querySelectorAll:s=>s===".kpi[data-kpi]"?[kpi]:[],querySelector:s=>s==='.kpi[data-kpi="7"]'?kpi:null,addEventListener:()=>{}};
 vm.runInNewContext(script,{document,Date,Intl,AbortSignal,setInterval:()=>{},fetch:async(url,opts)=>{requests.push({url,opts});if(fail)throw Error('network');return {ok:true,text:async()=>JSON.stringify(data)};}});
 await new Promise(resolve=>setImmediate(resolve));
 ids.requests=requests;return ids;
}
test('fresh valid feed is green and updates displayed date',async()=>{const ids=await run();assert.match(ids['header-heartbeat'].className,/ active$/);assert.equal(ids['header-heartbeat-label'].textContent,'Heartbeat active');assert.match(ids['header-updated'].textContent,/SAST$/);});
test('stale data is amber',async()=>{const ids=await run({age:41});assert.match(ids['header-heartbeat'].className,/warning$/);assert.equal(ids['header-heartbeat-label'].textContent,'Heartbeat stale');});
test('failed network preserves previous date',async()=>{const ids=await run({fail:true});assert.equal(ids['header-heartbeat-label'].textContent,'Heartbeat unavailable');assert.equal(ids['header-updated'].textContent,'Build time');});
test('older feed cannot overwrite newer build',async()=>{const ids=await run({older:true});assert.equal(ids['header-heartbeat-label'].textContent,'Heartbeat active');assert.match(ids['header-updated'].textContent,/SAST$/);});

test('older export supplies X account and measured posts without removing newer build receipts',async()=>{
 const ids=await run({older:true,account:true});
 assert.equal(ids['header-heartbeat-label'].textContent,'Heartbeat active');
 assert.equal(ids['xa-followers'].textContent,(2901).toLocaleString('en-ZA'));
 assert.equal(ids['xa-post-count'].textContent,'551');
 assert.equal(ids['si-posts'].textContent,'2');
 assert.equal(ids['si-impressions'].textContent,'69');
 assert.equal(ids.coverage.textContent,'2 / 2');
 assert.match(ids['header-updated'].textContent,/SAST$/);
});

test('old feed stays stale even after a new build',async()=>{const ids=await run({older:true,age:41});assert.equal(ids['header-heartbeat-label'].textContent,'Heartbeat stale');});

test('mobile menu opens, closes on navigation and marks the active section',async()=>{
 const classes=new Set(),handlers={},attributes={},linkHandlers={},linkAttrs={href:"#channels"};
 const link={getAttribute:k=>linkAttrs[k],setAttribute:(k,v)=>linkAttrs[k]=v,removeAttribute:k=>delete linkAttrs[k],addEventListener:(k,v)=>linkHandlers[k]=v};
 const sidebar={classList:{add:k=>classes.add(k),toggle:(k,v)=>v?classes.add(k):classes.delete(k)}};
 const button={closest:()=>sidebar,setAttribute:(k,v)=>attributes[k]=v,getAttribute:k=>attributes[k],addEventListener:(k,v)=>handlers[k]=v,focus:()=>{}};
 const label={textContent:""},nav={querySelectorAll:()=>[link]};
 const ids={"mobile-menu-toggle":button,"mobile-menu-label":label,"dashboard-navigation":nav};
 const document={getElementById:k=>ids[k]||null,addEventListener:(k,v)=>handlers[k]=v};
 const window={location:{hash:"#channels"},matchMedia:()=>({matches:true}),addEventListener:(k,v)=>handlers[k]=v};
 vm.runInNewContext(script,{document,window});
 assert.equal(attributes["aria-expanded"],"false");assert.equal(label.textContent,"Menu");
 assert.equal(linkAttrs["aria-current"],"location");
 handlers.click();assert.equal(attributes["aria-expanded"],"true");assert.ok(classes.has("menu-open"));
 linkHandlers.click();assert.equal(attributes["aria-expanded"],"false");
 handlers.click();handlers.keydown({key:"Escape"});assert.equal(attributes["aria-expanded"],"false");
});

test('fresh export without collector checks never reports analytics healthy',async()=>{const ids=await run();assert.equal(ids['header-heartbeat-label'].textContent,'Heartbeat active');assert.equal(ids['header-collection'].textContent,'Analytics: 5 sources need attention');assert.equal(ids['health-facebook'].textContent,'Check not recorded');});
test('feed unavailable marks collection status unverified',async()=>{const ids=await run({fail:true});assert.equal(ids['header-collection'].textContent,'Collection status unverified');});

test('Telegram subscriber count is a distinct live channel metric',async()=>{const ids=await run({telegram:true});assert.equal(ids['tg-subscriber-tile'].hidden,false);assert.equal(ids['tg-subscribers'].textContent,'344');assert.match(ids['tg-subscriber-status'].textContent,/Observed/);});

test('Buffer channel aggregates refresh without a dashboard rebuild',async()=>{const ids=await run({buffer:true});assert.equal(ids['buffer-row-instagram'].cells[5].textContent,'11.11%');assert.equal(ids['buffer-row-instagram'].cells[4].textContent,'0');assert.equal(ids['buffer-row-instagram'].cells[6].textContent,'N/A');});
test('Older Buffer observation cannot replace a newer build value',async()=>{const ids=await run({buffer:true,newerBuffer:true});assert.equal(ids['buffer-row-instagram'].cells[5].textContent,'Build value');});

test('newer feed coverage uses reconciled post inventory',async()=>{const ids=await run({account:true});assert.equal(ids.coverage.textContent,'1 / 1');});

test('platform audience cards show verified counts, actual growth and explicit unavailable data',async()=>{const ids=await run({audience:true});assert.equal(ids["audience-count-facebook"].textContent,"12");assert.equal(ids["audience-growth-facebook"].textContent,"30-day growth: -3");assert.equal(ids["audience-count-telegram"].textContent,"344");assert.equal(ids["audience-growth-telegram"].textContent,"30-day growth: 0");assert.equal(ids["audience-count-x"].textContent,(2901).toLocaleString("en-ZA"));assert.equal(ids["audience-count-instagram"].textContent,"N/A");assert.equal(ids["audience-status-linkedin"].textContent,"Provider does not expose count");});

test('current local budget check does not pretend provider data was refreshed',async()=>{const ids=await run({budget:true});assert.equal(ids["health-x"].textContent,"Budget-limited sample");assert.match(ids["hb-x"].textContent,/Budget checked:.*Last collector check:/);assert.match(ids["hb-x"].textContent,/Historical paid sampling paused/);});
test('stale local budget evaluation does not hide overdue collection',async()=>{const ids=await run({budget:true,age:90});assert.equal(ids["health-x"].textContent,"Collection overdue");});

test('heartbeat uses a unique request URL and no-store cache mode',async()=>{const ids=await run();assert.match(ids.requests[0].url,/heartbeat\.json\?refresh=\d+$/);assert.equal(ids.requests[0].opts.cache,'no-store');});

test('collection timestamps use live X measurement separately from collector check',async()=>{const ids=await run({budget:true});assert.match(ids['live-collection-times'].textContent,/X: last measurement .*SAST; last check .*SAST/);assert.doesNotMatch(ids['live-collection-times'].textContent,/X: last measurement N\/A/);});
test('unavailable feed identifies retained timestamp information',async()=>{const ids=await run({fail:true});assert.match(ids['live-collection-times'].textContent,/^Live feed unavailable/);});

test('exposure display keeps views and impressions separate and supports real zero',()=>{
 const doc={getElementById:()=>null,querySelector:()=>null,querySelectorAll:()=>[],addEventListener:()=>{}};
 // Extract the pure presentation functions from the actual production script.
 const start=script.indexOf('const exposureFields=');const end=script.indexOf('function siRatio(',start);
 const ctx={integer:n=>Number.isInteger(n)&&n>=0,fmt:n=>n===null?'N/A':String(n),Date};
 vm.createContext(ctx);vm.runInContext(script.slice(start,end)+';this.exposureSummary=exposureSummary;this.exposureLabel=exposureLabel;',ctx);
 const rows=[{platform:'facebook',metrics:{views:5},impressions:999},{platform:'telegram',metrics:{views:4}},{platform:'x',metrics:{views:1000},impressions:270},{platform:'linkedin',metrics:{},impressions:9},{platform:'instagram',metrics:{views:0}}];
 assert.equal(ctx.exposureSummary(rows,'all').value,'9 views · 279 impressions');
 assert.equal(ctx.exposureSummary(rows.filter(r=>r.platform==='facebook'),'facebook').value,'5');
 assert.equal(ctx.exposureLabel(rows[4]),'0 views');
 assert.equal(ctx.exposureLabel({...rows[3],impressions:1}),'1 impression');
 assert.equal(ctx.exposureLabel({...rows[3],impressions:null,published_at_sast:new Date(Date.now()-30*3600000).toISOString()}),'Pending');
 assert.equal(ctx.exposureLabel({...rows[2],impressions:null,published_at_sast:new Date().toISOString()}),'Pending');
 assert.equal(ctx.exposureLabel({...rows[2],impressions:null,published_at_sast:'2026-01-01T10:00:00+02:00'}),'Unavailable');
});

test('provider measurement delay is distinct from a recent successful fetch',()=>{
 const start=script.indexOf('function renderSystemHealth(d)');const end=script.indexOf('function healthUnavailable',start);
 const nodes={};const ctx={Date,platforms:['instagram'],insightRows:null,integer:Number.isInteger,fmt:String,date:String,renderBufferUsage:()=>{},renderBufferSummaries:()=>{},renderTelegramAccount:()=>{},renderAudience:()=>{},siText:()=>{},document:{getElementById:k=>nodes[k]??(nodes[k]={})}};
 vm.createContext(ctx);vm.runInContext(script.slice(start,end)+';this.renderSystemHealth=renderSystemHealth;',ctx);
 ctx.renderSystemHealth({checks:{instagram:{at:new Date().toISOString(),status:'ok'}},platforms:{instagram:{posts:1,measured:1,last_metrics:new Date(Date.now()-5*3600000).toISOString()}}});
 assert.equal(nodes['health-instagram'].textContent,'Provider measurements delayed');
});


test('newer X observations replace stale per-field stamps, preserve valid zero and add previously absent fields',()=>{
 const start=script.indexOf('function mergeOlderMetrics('),end=script.indexOf('function refreshMeasuredCoverage(',start);
 const ctx={platforms:names,integer:n=>Number.isSafeInteger(n)&&n>=0,Date};vm.createContext(ctx);
 vm.runInContext(script.slice(start,end)+';this.merge=mergeOlderMetrics;',ctx);
 const row={platform:'x',provider_post_id:'buffer:123456',date_sast:'2026-12-10',published_at_sast:'2026-12-10T10:30:00+02:00',collected_at_sast:'2026-12-10T16:25:18+02:00',metrics:{likes:2,comments:1},impressions:94,metric_observed_at:{impressions:'2026-12-10T16:25:18+02:00',likes:'2026-12-10T16:25:18+02:00',comments:'2026-12-10T16:25:18+02:00'}};
 const fresh={...row,collected_at_sast:'2026-12-10T16:59:37+02:00',impressions:119,metrics:{likes:0,comments:9,saves:0},metric_observed_at:{impressions:'2026-12-10T16:59:37+02:00',likes:'2026-12-10T16:59:37+02:00',comments:'2026-12-10T15:00:00+02:00',saves:'2026-12-10T16:59:37+02:00'}};
 const out=ctx.merge([row],[fresh])[0];assert.equal(out.impressions,119);assert.equal(out.metrics.likes,0);assert.equal(out.metrics.comments,1);assert.equal(out.metrics.saves,0);assert.equal(out.metric_observed_at.impressions,fresh.collected_at_sast);
});

test('fully measured X budget exhaustion is not a collector outage',async()=>{const ids=await run({fullBudget:true});assert.equal(ids["health-x"].textContent,"Budget-limited sample");assert.match(ids["hb-x"].textContent,/Budget checked:/);});
test('Facebook token failure has an actionable label',async()=>{const ids=await run({facebookAuth:true});assert.equal(ids["health-facebook"].textContent,"Reauthorization required");});

test('layout switches persist, reset, hide disabled tracker and leave core health intact',()=>{
 const events={},storage={},el=(id)=>({dataset:{viewToggle:id},checked:true,addEventListener(k,v){events[id+':'+k]=v;},closest(){return {hidden:false};}});
 const controls=['publishing','tracked-clicks','diagnostics'].map(el);
 const targets=Object.fromEntries(controls.map(c=>[c.dataset.viewToggle,{dataset:{}}]));
 const links=Object.fromEntries(controls.map(c=>[c.dataset.viewToggle,{hidden:false}]));
 const unavailable=el('unavailable'),reset=el('reset');
 const ids={'dashboard-view-settings':{querySelectorAll:()=>controls},'view-hide-unavailable':unavailable,'view-reset':reset};
 const document={body:{dataset:{}},getElementById:k=>ids[k]||null,querySelectorAll:s=>{const k=s.match(/(?:data-view-group="|href="#)([^"]+)"/)?.[1];return k?(s.startsWith('#')?[links[k]]:[targets[k]]):[];}};
 const localStorage={getItem:k=>storage[k],setItem:(k,v)=>storage[k]=v};
 vm.runInNewContext(script,{document,localStorage});
 assert.equal(targets['tracked-clicks'].dataset.viewHidden,'true');
 assert.equal(targets.diagnostics.dataset.viewHidden,'true');
 assert.equal(targets.publishing.dataset.viewHidden,'false');
 assert.equal(document.body.dataset.hideUnavailable,'true');
 controls[0].checked=false;events['publishing:change']();
 assert.equal(targets.publishing.dataset.viewHidden,'true');assert.equal(links.publishing.hidden,true);
 unavailable.checked=false;events['unavailable:change']();
 vm.runInNewContext(script,{document,localStorage});
 assert.equal(controls[0].checked,false);assert.equal(document.body.dataset.hideUnavailable,'false');
 events['reset:click']();assert.equal(controls[0].checked,true);assert.equal(document.body.dataset.hideUnavailable,'true');
});
