const test=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const path=require("node:path");
const src=fs.readFileSync(path.join(__dirname,"..","heartbeat.js"),"utf8");
const start=src.indexOf("const dateISO="),end=src.indexOf("function siWindow()",start);
const ctx={Date};vm.createContext(ctx);vm.runInContext(src.slice(start,end)+";this.resolve=resolvePeriod;this.valid=validDate;",ctx);
const range=(p,t,c,e)=>Array.from(ctx.resolve(p,t,c,e));
test("rolling periods inclusive and SAST date-only boundaries",()=>{
 assert.deepEqual(range("1","2026-12-12"),["2026-12-12","2026-12-12"]);
 assert.deepEqual(range("yesterday","2027-01-01"),["2026-12-31","2026-12-31"]);
 assert.deepEqual(range("7","2026-12-12"),["2026-12-06","2026-12-12"]);
 assert.deepEqual(range("90","2026-12-12"),["2026-09-14","2026-12-12"]);
 assert.deepEqual(range("365","2026-12-12"),["2025-12-13","2026-12-12"]);
});
test("calendar presets cross month, quarter, year and leap day",()=>{
 assert.deepEqual(range("wtd","2026-12-12"),["2026-12-07","2026-12-12"]);
 assert.deepEqual(range("mtd","2026-12-12"),["2026-12-01","2026-12-12"]);
 assert.deepEqual(range("last-month","2024-03-01"),["2024-02-01","2024-02-29"]);
 assert.deepEqual(range("qtd","2026-12-12"),["2026-10-01","2026-12-12"]);
 assert.deepEqual(range("last-quarter","2027-01-01"),["2026-10-01","2026-12-31"]);
 assert.deepEqual(range("ytd","2026-12-12"),["2026-01-01","2026-12-12"]);
 assert.deepEqual(range("last-year","2026-12-12"),["2025-01-01","2025-12-31"]);
});
test("all available and validated custom ranges",()=>{
 assert.deepEqual(range("all","2026-12-12",null,"2024-10-15"),["2024-10-15","2026-12-12"]);
 assert.deepEqual(range("custom","2026-12-12",["2026-10-01","2026-11-30"]),["2026-10-01","2026-11-30"]);
 assert.equal(ctx.valid("2026-02-30"),false);
 assert.deepEqual(range("custom","2026-12-12",["2026-12-15","2026-12-16"]),range("30","2026-12-12"));
 assert.deepEqual(range("custom","2026-12-12",["2026-12-10","2026-12-01"]),range("30","2026-12-12"));
});

test("outbound link aggregates exclude X and preserve missing versus measured zero",()=>{
 const ctx={integer:v=>Number.isSafeInteger(v)&&v>=0};
 vm.createContext(ctx);
 const a=src.indexOf("function siMetric("),b=src.indexOf("function siBreakdown(",a);
 const f=src.indexOf("function nativeLinkRows("),g=src.indexOf("function renderLinkCoverage(",f);
 vm.runInContext(src.slice(a,b)+src.slice(f,g)+";this.nativeRows=nativeLinkRows;this.sum=siSum;this.ratio=siRatio;this.metric=siMetric;",ctx);
 const rows=[{platform:"facebook",metrics:{link_clicks:0,views:12}},
 {platform:"linkedin",metrics:{link_clicks:null},impressions:9},
 {platform:"telegram",metrics:{views:40}},
 {platform:"x",metrics:{link_clicks:99},impressions:100}];
 const native=ctx.nativeRows(rows);
 const total=ctx.sum(native,"link_clicks");
 assert.equal(total.total,3);assert.equal(total.available,1);assert.equal(total.value,0);
 assert.equal(ctx.sum(native.filter(p=>p.platform==="linkedin"),"link_clicks").value,null);
 const ctr=ctx.ratio(native,p=>ctx.metric(p,"link_clicks"));
 assert.equal(ctr.total,3);assert.equal(ctr.available,0);assert.equal(ctr.value,null);
 assert.match(src,/siSum\(nativeRows\.filter/);
 assert.match(src,/siRatio\(nativeRows,/);
});

test("LinkedIn native generic clicks use paired impressions, retain true zero and avoid double counting",()=>{
 const ctx={integer:v=>Number.isSafeInteger(v)&&v>=0,siDate:d=>d.toISOString().slice(0,10),Date};
 vm.createContext(ctx);
 const a=src.indexOf("function linkedinPostClickSummary("),b=src.indexOf("function renderLinkedinPostClicks(",a);
 vm.runInContext(src.slice(a,b)+";this.summary=linkedinPostClickSummary;",ctx);
 const rows=[{platform:"linkedin",public_url:"a",clicks:null},{platform:"linkedin",public_url:"b",clicks:null},{platform:"linkedin",public_url:"c",clicks:null},{platform:"x",public_url:"d",clicks:50}];
 const obs=[{receipt_url:"a",observed_day:"2026-12-12",clicks:1,impressions:12},{receipt_url:"b",observed_day:"2026-12-12",clicks:0,impressions:8}];
 let m=ctx.summary(rows,obs);assert.equal(m.clicks,1);assert.equal(m.total,3);assert.equal(m.paired,2);assert.equal(m.ctr,5);
 rows[0].clicks=3;rows[0].impressions=30;rows[0].collected_at_sast="2026-12-13T12:00:00Z";
 m=ctx.summary(rows,obs);assert.equal(m.clicks,3);assert.equal(m.paired,2);assert.equal(m.ctr,300/38);
 rows[0].metric_observed_at={clicks:"2026-12-13T12:00:00Z",impressions:"2026-12-12T12:00:00Z"};
 m=ctx.summary(rows,obs);assert.equal(m.clicks,3);assert.equal(m.paired,1);assert.equal(m.ctr,0);
});
