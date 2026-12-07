/* Reference Fetch API handler, to be adapted to the existing site runtime.
 * db.query(sql, params): existing private SQL connection. No raw visitor records.
 */
export async function socialArrival(request,db,{origin="https://www.coinoswap.com"}={}){
 const response=(status)=>new Response(null,{status,headers:{"Cache-Control":"no-store"}});
 if(request.method!=="POST")return response(405);
 if(request.headers.get("origin")!==origin||request.headers.get("sec-fetch-site")!=="same-origin")return response(403);
 if((request.headers.get("content-type")||"").split(";")[0].trim().toLowerCase()!=="application/json")return response(415);
 // Fetch adapter must also enforce a 256-byte request-body limit before buffering.
 if(Number(request.headers.get("content-length")||0)>256)return response(413);
 let body;
 try{const raw=await request.text();if(new TextEncoder().encode(raw).length>256)return response(413);body=JSON.parse(raw);}catch{return response(400);}
 if(!body||Object.keys(body).length!==1||typeof body.ref!=="string"||!/^cs-(fb|tg|li|x)-(dr|ws|wg)-20\d{6}$/.test(body.ref))return response(400);
 // Atomic upsert only for a registered and enabled campaign. Day comes from server time in SAST.
 // A known ID cannot create unlimited arbitrary dimensions. No IP/UA/referrer is persisted.
 try{
   await db.query("INSERT INTO social_arrival_counts (ref, arrival_day, arrivals) SELECT ref, (CURRENT_TIMESTAMP AT TIME ZONE 'Africa/Johannesburg')::date, 1 FROM social_campaigns WHERE ref=$1 AND enabled AND publish_day <= (CURRENT_TIMESTAMP AT TIME ZONE 'Africa/Johannesburg')::date ON CONFLICT (ref, arrival_day) DO UPDATE SET arrivals=social_arrival_counts.arrivals+1",[body.ref]);
 }catch{return response(503);}
 return response(204);
}
