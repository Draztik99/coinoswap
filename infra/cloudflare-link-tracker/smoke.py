import json, os, re, time
from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit, parse_qs
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
origin=os.environ["TRACKER_ORIGIN"]
assert re.fullmatch(r"https://coinoswap-link-tracker\.[a-z0-9-]+\.workers\.dev",origin)
opener=build_opener(NoRedirect())
def read(path,method="GET"):
    try: return opener.open(Request(origin+path,method=method,headers={"User-Agent":"CoinoSwap deployment monitor"}),timeout=15)
    except HTTPError as e:return e
for i in range(6):
    try:
        with read("/health") as r:
            assert r.status==200 and json.load(r)=={"schema":1,"state":"ready"}
        break
    except Exception:
        if i==5:raise
        time.sleep(5)
day=datetime.now(timezone(timedelta(hours=2))).date().isoformat()
with read("/r/telegram/why-swap/"+day+"/gram","HEAD") as r:
    assert r.status==302
    u=urlsplit(r.headers["Location"])
    q=parse_qs(u.query)
    assert u.scheme=="https" and u.netloc=="www.coinoswap.com"
    assert q["to"]==["gram"] and q["toNetwork"]==["ton"] and q["utm_source"]==["telegram"] and q["amount"]==["500"]
with read("/report") as r:assert r.status==404
print("Public tracker, storage and private report boundary verified; no click recorded")
