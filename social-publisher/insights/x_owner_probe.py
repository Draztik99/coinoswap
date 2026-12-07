"""Local-only X account-owner URL-click capability test. Standard library, no publishing.

Run on the account owner's computer, not in GitHub Actions. Short-lived
access token in memory only. No raw responses, tokens or private metrics
are persisted or uploaded. Existing app-only collection is not changed.
"""
import base64,hashlib,json,re,secrets,sys,time,webbrowser
from datetime import datetime,timedelta,timezone
from http.server import BaseHTTPRequestHandler,HTTPServer
from urllib.parse import urlencode,urlsplit,parse_qs
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.error import HTTPError

CALLBACK="http://127.0.0.1:8765/callback"
OWNER_ID="1534920623335555073"
SCOPE="tweet.read users.read"
MAX_BYTES=256000

class RejectRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise ValueError("Unexpected redirect")

def request_json(url,*,token=None,data=None):
    if urlsplit(url).netloc!="api.x.com" or urlsplit(url).scheme!="https":
        raise ValueError("Unexpected API host")
    headers={"Accept":"application/json","User-Agent":"CoinoSwap-Owner-Analytics/1.0"}
    if token:headers["Authorization"]="Bearer "+token
    if data is not None:headers["Content-Type"]="application/x-www-form-urlencoded"
    req=Request(url,headers=headers,data=urlencode(data).encode() if data is not None else None,method="POST" if data is not None else "GET")
    with build_opener(RejectRedirect()).open(req,timeout=20) as response:
        raw=response.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:raise ValueError("Oversize response")
    return json.loads(raw)

def authorize(client_id):
    verifier=secrets.token_urlsafe(64)
    state=secrets.token_urlsafe(32)
    challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    result={}
    class Callback(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            u=urlsplit(self.path);q=parse_qs(u.query)
            valid=u.path=="/callback" and q.get("state")==[state] and len(q.get("code",[]))==1
            self.send_response(200 if valid else 400)
            self.send_header("Content-Type","text/plain; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.end_headers()
            self.wfile.write(b"Authorization received. Close this tab." if valid else b"Authorization not accepted. Return to terminal.")
            if valid:result["code"]=q["code"][0]
            elif u.path=="/callback" and q.get("state")==[state] and q.get("error"):result["denied"]=True
    params=dict(response_type="code",client_id=client_id,redirect_uri=CALLBACK,scope=SCOPE,state=state,code_challenge=challenge,code_challenge_method="S256")
    with HTTPServer(("127.0.0.1",8765),Callback) as server:
        server.timeout=1
        url="https://x.com/i/oauth2/authorize?"+urlencode(params)
        if not webbrowser.open(url):print("Open this authorization URL in your browser:",url)
        deadline=time.monotonic()+180
        while not result and time.monotonic()<deadline:server.handle_request()
    if "code" not in result:raise ValueError("Authorization expired or declined")
    payload=request_json("https://api.x.com/2/oauth2/token",data=dict(code=result["code"],grant_type="authorization_code",client_id=client_id,redirect_uri=CALLBACK,code_verifier=verifier))
    if not isinstance(payload.get("access_token"),str) or not set(SCOPE.split()).issubset(set(payload.get("scope","").split())):
        raise ValueError("Required read permissions missing")
    if any(s.endswith(".write") for s in payload.get("scope","").split()):
        raise ValueError("Unexpected write permission")
    return payload["access_token"]

def single_site(post):
    """Conservative attribution: no multiple links, quoted-post links, or unknown entity destinations."""
    if any(r.get("type") in ("quoted","retweeted","replied_to") for r in post.get("referenced_tweets",[])):
        return False
    urls=post.get("entities",{}).get("urls",[])
    if not isinstance(urls,list) or len(urls)!=1:return False
    u=urls[0]
    if not isinstance(u,dict):return False
    destinations=[u[k] for k in ("expanded_url","unwound_url") if u.get(k)]
    if not destinations:return False
    try:
        for value in destinations:
            p=urlsplit(value)
            if p.scheme!="https" or p.hostname not in ("coinoswap.com","www.coinoswap.com") or p.username or p.password or p.port is not None:return False
    except (ValueError,TypeError):return False
    return True

def summarize(data,now):
    rows=data.get("data",[])
    if not isinstance(rows,list) or len(rows)>5:raise ValueError("Unexpected result size")
    output=[]
    seen=set()
    for p in rows:
        pid=p.get("id","")
        if not re.fullmatch(r"\d{1,25}",pid) or pid in seen or p.get("author_id")!=OWNER_ID:raise ValueError("Wrong post identity")
        seen.add(pid)
        created=datetime.fromisoformat(p["created_at"].replace("Z","+00:00"))
        if created.tzinfo is None or not timedelta(0)<=now-created<timedelta(days=30):continue
        n=p.get("non_public_metrics",{}).get("url_link_clicks")
        status="multiple_or_unverified_destinations" if not single_site(p) else ("available" if type(n) is int and 0<=n<=10**12 else "not_returned")
        output.append(dict(id=pid,status=status,website_link_clicks=n if status=="available" else None))
    return output

def probe(token,reader=request_json):
    me=reader("https://api.x.com/2/users/me",token=token).get("data",{})
    if me.get("id")!=OWNER_ID or me.get("username","").lower()!="coinoswap":raise ValueError("Please authorize the @CoinoSwap owner account")
    now=datetime.now(timezone.utc)
    q=urlencode({"max_results":5,"exclude":"retweets,replies","tweet.fields":"author_id,created_at,entities,referenced_tweets,public_metrics,non_public_metrics"})
    data=reader("https://api.x.com/2/users/"+OWNER_ID+"/tweets?"+q,token=token)
    return summarize(data,now)

def main():
    print("CoinoSwap X owner read-only probe. No token or result files are saved.")
    print("One user lookup and at most five posts. Existing spending limit applies.")
    client_id=input("OAuth 2.0 Client ID (not secret): ").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,200}",client_id):raise ValueError("Invalid Client ID")
    rows=probe(authorize(client_id))
    for p in rows:
        print("Post",p["id"],":",p["status"],"— website link clicks:",p["website_link_clicks"] if p["website_link_clicks"] is not None else "N/A")
    print("Done. Private counts remain in this local terminal; nothing uploaded.")
if __name__=="__main__":
    try:main()
    except HTTPError as e:
        print("X request failed with HTTP",e.code,". No automatic retry.")
        sys.exit(2)
    except Exception as e:
        print("Connection test stopped:",type(e).__name__,". No tokens or raw responses logged.")
        sys.exit(2)
