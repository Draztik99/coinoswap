import {accessToken,accessResult} from "./private-x.js";
const headers={"Cache-Control":"private, no-store, max-age=0","X-Content-Type-Options":"nosniff","Vary":"Cf-Access-Jwt-Assertion, Cookie"};
export async function onRequest({request,env}){
 const u=new URL(request.url),period=u.searchParams.get("period")||"30";
 if(request.method!=="GET"||u.hostname!=="coinoswap-analytics-team.pages.dev")return Response.json({state:"denied"},{status:403,headers});
 if(await accessResult(accessToken(request),env)!=="ok")return Response.json({state:"denied"},{status:403,headers});
 if(!["7","30","mtd","custom"].includes(period))return Response.json({state:"bad_period"},{status:400,headers});
 const query=new URLSearchParams({period});
 if(period==="custom"){
  const start=u.searchParams.get("start"),end=u.searchParams.get("end");
  const valid=d=>typeof d==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(d)&&Number.isFinite(Date.parse(d+"T00:00:00Z"))&&new Date(d+"T00:00:00Z").toISOString().slice(0,10)===d;
  if(!valid(start)||!valid(end)||start<"2000-01-01"||start>end||end>new Date(Date.now()+7200000).toISOString().slice(0,10))return Response.json({state:"bad_range"},{status:400,headers});
  query.set("start",start);query.set("end",end);
 }
 if(!env.LINK_TRACKER_STORE)return Response.json({state:"not_connected"},{status:503,headers});
 try{const store=env.LINK_TRACKER_STORE.get(env.LINK_TRACKER_STORE.idFromName("coinoswap-link-tracker-v1"));const res=await store.fetch("https://internal/report?"+query.toString());if(!res.ok)throw Error();return new Response(res.body,{headers:{...headers,"Content-Type":"application/json"}});}
 catch{return Response.json({state:"unavailable"},{status:503,headers});}
}
