// Independent clock. No social API credentials or publishing routes.
const FEED="https://raw.githubusercontent.com/Draztik99/coinoswap/dashboard-heartbeat/heartbeat.json";
const WORKFLOW="https://api.github.com/repos/Draztik99/coinoswap/actions/workflows/coinoswap-analytics-heartbeat.yml";
const DUE_MS=30*60*1000;
const ACTIVE=new Set(["queued","in_progress","waiting","requested","pending"]);
const opts={redirect:"error",cache:"no-store"};
const githubHeaders=token=>({Authorization:"Bearer "+token,Accept:"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28","User-Agent":"CoinoSwap-Analytics-Clock/1.0"});

export async function tick(env,request=fetch,now=Date.now()){
  // Check the actual persisted feed, never a Pages build or a fabricated timestamp.
  const response=await request(FEED+"?clock="+now,{...opts,signal:AbortSignal.timeout(10000)});
  if(!response.ok)throw Error("Heartbeat feed read failed (HTTP "+response.status+")");
  const body=await response.text();
  if(body.length>2000000)throw Error("Heartbeat feed oversized");
  const feed=JSON.parse(body),stamp=Date.parse(feed.generated_at);
  if(feed.schema!==1||!Number.isFinite(stamp)||stamp>now+60000)throw Error("Invalid heartbeat feed");
  const age=now-stamp;
  if(age<DUE_MS)return {status:"fresh",age_minutes:Math.floor(age/60000)};
  const token=env?.GITHUB_ACTIONS_TOKEN;
  if(typeof token!=="string"||!token||/\s/.test(token))throw Error("GitHub dispatch secret missing or invalid");
  const headers=githubHeaders(token);
  const runs=await request(WORKFLOW+"/runs?branch=main&per_page=20",{...opts,headers,signal:AbortSignal.timeout(10000)});
  if(!runs.ok)throw Error("Workflow state read failed (HTTP "+runs.status+")");
  const list=(await runs.json()).workflow_runs;
  if(!Array.isArray(list))throw Error("Invalid workflow state");
  if(list.some(r=>ACTIVE.has(r.status)))return {status:"run_already_active",age_minutes:Math.floor(age/60000)};
  // Allow the newest dispatch to settle before trying again. Existing GitHub
  // concurrency and collector cadence / X daily limits remain authoritative.
  if(list.some(r=>Number.isFinite(Date.parse(r.created_at))&&now-Date.parse(r.created_at)<5*60*1000))
    return {status:"recent_run_settling",age_minutes:Math.floor(age/60000)};
  const dispatch=await request(WORKFLOW+"/dispatches",{...opts,method:"POST",headers:{...headers,"Content-Type":"application/json"},body:JSON.stringify({ref:"main"}),signal:AbortSignal.timeout(10000)});
  if(![200,204].includes(dispatch.status))throw Error("Heartbeat dispatch rejected (HTTP "+dispatch.status+")");
  return {status:"dispatch_accepted_not_verified",age_minutes:Math.floor(age/60000)};
}

export default {
  async scheduled(controller,env){try{const result=await tick(env);console.log(JSON.stringify(result));}catch(e){console.error("Heartbeat clock failed");throw Error("Heartbeat clock failed; inspect workflow and feed status");}},
  async fetch(){return new Response("Not found",{status:404});}
};
