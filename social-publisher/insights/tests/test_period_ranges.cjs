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
