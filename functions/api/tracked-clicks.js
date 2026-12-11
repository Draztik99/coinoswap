import {accessToken,accessResult} from "./private-x.js";
const headers={"Cache-Control":"private, no-store, max-age=0","X-Content-Type-Options":"nosniff","Vary":"Cf-Access-Jwt-Assertion, Cookie"};
export async function onRequest({request,env}){
 const u=new URL(request.url),period=u.searchParams.get("period")||"30";
 if(request.method!=="GET"||u.hostname!=="coinoswap-analytics-team.pages.dev")return Response.json({state:"denied"},{status:403,headers});
 if(await accessResult(accessToken(request),env)!=="ok")return Response.json({state:"denied"},{status:403,headers});
 if(!["7","30","mtd"].includes(period))return Response.json({state:"bad_period"},{status:400,headers});
 if(!env.LINK_TRACKER_STORE)return Response.json({state:"not_connected"},{status:503,headers});
 try{const store=env.LINK_TRACKER_STORE.get(env.LINK_TRACKER_STORE.idFromName("coinoswap-link-tracker-v1"));const res=await store.fetch("https://internal/report?period="+period);if(!res.ok)throw Error();return new Response(res.body,{headers:{...headers,"Content-Type":"application/json"}});}
 catch{return Response.json({state:"unavailable"},{status:503,headers});}
}
