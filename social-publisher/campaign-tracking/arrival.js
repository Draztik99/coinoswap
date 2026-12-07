/* First-party anonymous campaign arrivals. Install on the real exchange website only.
 * No identifiers, cookies, referrer, wallet or analytics SDK. One attempt per document.
 */
(() => {
  "use strict";
  const key=Symbol.for("coinoswap.campaign-arrival.v1");
  if(window[key])return;
  window[key]=true;
  const refs=new URLSearchParams(location.search).getAll("ref");
  if(refs.length!==1||!/^cs-(fb|tg|li|x)-(dr|ws|wg)-20\d{6}$/.test(refs[0]))return;
  const ref=refs[0];
  let sent=false;
  function record(){
    if(sent||document.prerendering||document.visibilityState!=="visible")return;
    sent=true;
    document.removeEventListener("visibilitychange",record);
    document.removeEventListener("prerenderingchange",record);
    fetch("/api/social-arrival",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({ref}),
      credentials:"omit",referrerPolicy:"no-referrer",cache:"no-store",keepalive:true,redirect:"error"}).catch(()=>{});
  }
  document.addEventListener("visibilitychange",record);
  document.addEventListener("prerenderingchange",record);
  record();
})();
