// Private production report. Access tokens from either transport must pass the same cryptographic checks.
const headers={"Cache-Control":"private, no-store, max-age=0","X-Content-Type-Options":"nosniff","Vary":"Cf-Access-Jwt-Assertion, Cookie"};
const deny=(reason="access_denied")=>Response.json({status:"unavailable",reason},{status:403,headers});
function bytes(s){
  if(typeof s!=="string"||!s.length||!/^[A-Za-z0-9_-]+$/.test(s))throw Error("bad_encoding");
  return Uint8Array.from(atob(s.replace(/-/g,"+").replace(/_/g,"/").padEnd(Math.ceil(s.length/4)*4,"=")),c=>c.charCodeAt(0));
}
function part(s){return JSON.parse(new TextDecoder().decode(bytes(s)));}
export function accessToken(request){
  const assertion=request.headers.get("Cf-Access-Jwt-Assertion")?.trim();
  if(assertion)return assertion;
  // Pages may deliver the signed application JWT in its browser cookie.
  const cookies=(request.headers.get("Cookie")||"").split(";").map(s=>s.trim()).filter(s=>s.startsWith("CF_Authorization="));
  return cookies.length===1?cookies[0].slice("CF_Authorization=".length):null;
}
// Workers native fetch requires its runtime receiver. Never forward a session token to the signing-key endpoint.
const runtimeFetch=(url,options)=>globalThis.fetch(url,options);
export async function accessResult(token,env,{fetchKeys=runtimeFetch,now=Math.floor(Date.now()/1000)}={}){
  const issuer=typeof env.PRIVATE_X_ACCESS_ISSUER==="string"?env.PRIVATE_X_ACCESS_ISSUER.trim():"";
  const aud=typeof env.PRIVATE_X_ACCESS_AUD==="string"?env.PRIVATE_X_ACCESS_AUD.trim():"";
  if(!/^https:\/\/[a-z0-9-]+\.cloudflareaccess\.com$/.test(issuer)||!aud)return "access_configuration";
  if(!token)return "session_missing";
  if(typeof token!=="string"||token.length>12000)return "session_invalid";
  try{
    const segments=token.split(".");if(segments.length!==3)return "session_invalid";
    const [h,p,s]=segments,head=part(h),payload=part(p);
    if(head.alg!=="RS256"||typeof head.kid!=="string")return "session_invalid";
    if(payload.iss!==issuer||!Array.isArray(payload.aud)||!payload.aud.includes(aud))return "session_application_mismatch";
    if(!Number.isFinite(payload.exp)||payload.exp<=now||(payload.nbf!==undefined&&(!Number.isFinite(payload.nbf)||payload.nbf>now))||
       typeof payload.email!=="string"||!payload.email.includes("@"))return "session_invalid";
    let r,data;
    try{
      r=await fetchKeys(issuer+"/cdn-cgi/access/certs",{redirect:"manual",signal:AbortSignal.timeout(5000)});
      if(!r.ok)return "signing_keys_unavailable";
      data=await r.json();
    }catch{return "signing_keys_unavailable";}
    const jwk=data.keys?.find(k=>k.kid===head.kid&&k.kty==="RSA"&&(!k.alg||k.alg==="RS256"));
    if(!jwk)return "signing_key_unavailable";
    const key=await crypto.subtle.importKey("jwk",jwk,{name:"RSASSA-PKCS1-v1_5",hash:"SHA-256"},false,["verify"]);
    return await crypto.subtle.verify("RSASSA-PKCS1-v1_5",key,bytes(s),new TextEncoder().encode(h+"."+p))?"ok":"session_invalid";
  }catch{return "session_invalid";}
}
export async function verifyAccess(token,env,options){return await accessResult(token,env,options)==="ok";}
export async function onRequest({request,env}){
  if(request.method!=="GET"||new URL(request.url).hostname!=="coinoswap-analytics-team.pages.dev")return deny();
  if(env.PRIVATE_X_REPORT_ENABLED!=="true"||!env.PRIVATE_X_STORE)return deny("report_configuration");
  const result=await accessResult(accessToken(request),env);
  if(result!=="ok")return deny(result);
  try{
    const store=env.PRIVATE_X_STORE.get(env.PRIVATE_X_STORE.idFromName("coinoswap-x-owner"));
    const response=await store.fetch("https://internal/report");
    if(!response.ok){const info=await response.json().catch(()=>null);const reason=info?.status==="disabled"?"store_report_disabled":"store_not_ready";return Response.json({status:"unavailable",reason},{status:503,headers});}
    return new Response(response.body,{status:200,headers:{...headers,"Content-Type":"application/json"}});
  }catch{return Response.json({status:"unavailable",reason:"store_unavailable"},{status:503,headers});}
}
