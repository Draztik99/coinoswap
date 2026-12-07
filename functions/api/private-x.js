// Production Pages route, read-only. Deny unless both Access JWT and configuration verify.
const headers={"Cache-Control":"private, no-store, max-age=0","X-Content-Type-Options":"nosniff","Vary":"Cf-Access-Jwt-Assertion"};
const deny=()=>Response.json({status:"unavailable"},{status:403,headers});
function bytes(s){
  if(typeof s!=="string"||!s.length||!/^[A-Za-z0-9_-]+$/.test(s))throw Error("bad_encoding");
  return Uint8Array.from(atob(s.replace(/-/g,"+").replace(/_/g,"/").padEnd(Math.ceil(s.length/4)*4,"=")),c=>c.charCodeAt(0));
}
function part(s){return JSON.parse(new TextDecoder().decode(bytes(s)));}
export async function verifyAccess(token,env,{fetchKeys=fetch,now=Math.floor(Date.now()/1000)}={}){
  try{
    const issuer=env.PRIVATE_X_ACCESS_ISSUER,aud=env.PRIVATE_X_ACCESS_AUD;
    if(!/^https:\/\/[a-z0-9-]+\.cloudflareaccess\.com$/.test(issuer||"")||!aud||typeof token!=="string"||token.length>12000)return false;
    const segments=token.split(".");if(segments.length!==3)return false;
    const [h,p,s]=segments,head=part(h),payload=part(p);
    if(head.alg!=="RS256"||typeof head.kid!=="string"||payload.iss!==issuer||
       !Array.isArray(payload.aud)||!payload.aud.includes(aud)||!Number.isFinite(payload.exp)||payload.exp<=now||
       (payload.nbf!==undefined&&(!Number.isFinite(payload.nbf)||payload.nbf>now))||
       typeof payload.email!=="string"||!payload.email.includes("@"))return false;
    const r=await fetchKeys(issuer+"/cdn-cgi/access/certs",{redirect:"error",signal:AbortSignal.timeout(5000)});
    if(!r.ok)return false;
    const data=await r.json(),jwk=data.keys?.find(k=>k.kid===head.kid&&k.kty==="RSA"&&(!k.alg||k.alg==="RS256"));
    if(!jwk)return false;
    const key=await crypto.subtle.importKey("jwk",jwk,{name:"RSASSA-PKCS1-v1_5",hash:"SHA-256"},false,["verify"]);
    return await crypto.subtle.verify("RSASSA-PKCS1-v1_5",key,bytes(s),new TextEncoder().encode(h+"."+p));
  }catch{return false;}
}
export async function onRequest({request,env}){
  if(request.method!=="GET"||new URL(request.url).hostname!=="coinoswap-analytics-team.pages.dev"||
     env.PRIVATE_X_REPORT_ENABLED!=="true"||!env.PRIVATE_X_STORE||
     !await verifyAccess(request.headers.get("Cf-Access-Jwt-Assertion"),env))return deny();
  try{
    const store=env.PRIVATE_X_STORE.get(env.PRIVATE_X_STORE.idFromName("coinoswap-x-owner"));
    const response=await store.fetch("https://internal/report");
    if(!response.ok)return Response.json({status:"unavailable"},{status:503,headers});
    return new Response(response.body,{status:200,headers:{...headers,"Content-Type":"application/json"}});
  }catch{return Response.json({status:"unavailable"},{status:503,headers});}
}
