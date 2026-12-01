"""Facebook-only Popular Coin series. Imports and prepare mode never post."""
from __future__ import annotations
import argparse, hashlib, io, json, os, re, ssl, sys, time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener, urlopen
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from asset_reader import SAST
from contracts import facebook_page_photo
from facebook_once import _get_json, PAGE_POST_ENDPOINT, published_posts_date_scoped_url, MAX_BYTES
from facebook_health import GRAPH_ME_URL, _RejectRedirects, _safe_token
from facebook_page_auth import COINOSWAP_PAGE_ID, confirm_page_token_identity
from receipts import facebook_verify_spec, verify_facebook_photo
from tag_ledger import TagReservation, ReservationBlocked

ROOT = Path("docs/why-swap")
APPROVAL = "I_APPROVE_COINOSWAP_WHY_SWAP_FB"
QUEUE = (
 ("SOL","Solana","Looking to move into or out of SOL? Explore multiple exchange offers together and choose an option that suits your next swap."),
 ("TAO","Bittensor","Exploring TAO? Compare available swap offers without checking exchanges one by one."),
 ("LYX","LUKSO","Planning your next LYX swap? Discover available routes side by side before choosing."),
 ("ZEC","Zcash","Moving into or out of ZEC? Find your available swap options together in one place."),
 ("XLM","Stellar Lumens","Make your next XLM swap simpler by exploring multiple offers before choosing a route."),
 ("TON","Toncoin","Thinking about swapping TON? See what participating exchanges offer in one place."),
 ("DGB","DigiByte","Looking for a DGB swap? Spend less time searching and compare available exchange routes."),
 ("KAS","Kaspa","Ready for your next KAS swap? Put available offers side by side before making your choice."),
 ("BDX","Beldex","Explore BDX swap options from participating exchanges without hopping between platforms."),
 ("TRX","TRON","Swapping TRX? Check multiple available offers in a single place before deciding."),
 ("USDC","USD Coin","Moving into or out of USDC? Compare available routes and choose the offer that works for you."),
 ("USDT","Tether","For your next USDT swap, explore exchange offers together instead of searching separately."),
)
class Block(RuntimeError): pass

def coin_key(index):
    return f"{index+1:02}-{QUEUE[index][0]}"

def caption(index):
    ticker, name, hook = QUEUE[index]
    return (f"Why swap {name} (${ticker}) on CoinoSwap? ⚡\n\n{hook}\n\n"
            "✅ We provide No-KYC options, depending on the provider and route.\n"
            "✅ Compare available exchange offers in one place.\n"
            "✅ No CoinoSwap account needed.\n\n"
            f"🔄 Ready to swap {ticker}? Visit https://www.coinoswap.com\n\n"
            f"#{ticker} #CoinoSwap #CryptoSwap")

def next_coin(root, day):
    seen_days=set()
    missing=False
    selected=None
    for i in range(len(QUEUE)):
        p=root/"facebook-publications"/(coin_key(i)+".json")
        if not p.exists():
            if selected is None: selected=i
            missing=True
            continue
        if missing: raise Block("non-contiguous series history")
        receipt=json.loads(p.read_text(encoding="utf-8"))
        published=receipt.get("date_sast")
        if (receipt.get("status")!="PUBLISHED" or receipt.get("verification")!="META_PAGE_PHOTO_READBACK"
            or receipt.get("coin_key")!=coin_key(i) or receipt.get("page_id")!=COINOSWAP_PAGE_ID
            or not re.fullmatch(COINOSWAP_PAGE_ID+r"_[0-9]+",str(receipt.get("provider_post_id")))
            or not re.fullmatch(r"[0-9a-f]{64}",str(receipt.get("source_image_sha256")))
            or not isinstance(published,str) or published in seen_days or published>day):
            raise Block("invalid or duplicate series receipt")
        if datetime.strptime(published,"%Y-%m-%d").date().isoformat()!=published: raise Block("bad receipt date")
        seen_days.add(published)
    return None if day in seen_days else selected

def draw(index, output):
    from PIL import Image, ImageDraw, ImageFont
    ticker,name,_=QUEUE[index]
    im=Image.new("RGB",(1920,1080),(13,15,19))
    d=ImageDraw.Draw(im)
    for x in range(1920):
        glow=int(25*max(0,1-abs(x-1430)/800))
        d.line((x,0,x,1080),fill=(13+glow,15+glow//2,19+glow//4))
    def font(size,bold=True):
        return ImageFont.truetype("/usr/share/fonts/truetype/lato/Lato-"+("Black" if bold else "Bold")+".ttf",size)
    orange="#ff8b24"
    d.rounded_rectangle((88,92,650,166),radius=25,fill="#252324",outline=orange,width=3)
    d.text((116,109),f"POPULAR COIN SERIES #{index+1}",font=font(39),fill=orange)
    d.text((100,253),"WHY SWAP",font=font(105),fill="white")
    size=112
    while d.textlength(name.upper(),font=font(size))>1030: size-=4
    d.text((100,382),name.upper(),font=font(size),fill=orange)
    d.text((100,530),"ON COINOSWAP?",font=font(75),fill="white")
    d.line((100,718,840,718),fill=orange,width=6)
    d.text((100,808),"CoinoSwap",font=font(66),fill="white")
    d.text((103,902),"coinoswap.com",font=font(36,False),fill="#b5b9c4")
    d.ellipse((1180,185,1810,815),fill="#26262e",outline=orange,width=13)
    d.ellipse((1210,215,1780,785),fill="#181b24",outline="#6c5240",width=4)
    if ticker=="SOL":
        for y,color in ((365,"#60f8bd"),(475,"#8c76ff"),(585,"#37dbc2")):
            d.polygon([(1320,y),(1660,y),(1605,y+65),(1265,y+65)],fill=color)
    else:
        d.text((1495,500),ticker,font=font(135),fill=orange,anchor="mm")
    d.text((1495,872),"$"+ticker,font=font(52),fill="white",anchor="mm")
    output.parent.mkdir(parents=True,exist_ok=True)
    im.save(output,"PNG",optimize=True)

def prepare(root, now):
    day=now.date().isoformat()
    index=next_coin(root,day)
    if index is None: return None
    key=coin_key(index)
    folder=root/"assets"
    png=folder/(day+"-"+key+".png")
    manifest=png.with_suffix(".json")
    if png.exists() or manifest.exists(): raise Block("existing asset: do not overwrite")
    draw(index,png)
    digest=hashlib.sha256(png.read_bytes()).hexdigest()
    data={"status":"VALIDATED","date_sast":day,"coin_key":key,"caption":caption(index),
          "image":{"filename":png.name,"sha256":digest,"width":1920,"height":1080}}
    manifest.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return data

def checked_asset(data, png, index, day):
    from PIL import Image
    expected=day+"-"+coin_key(index)+".png"
    meta=data.get("image",{})
    if (data.get("status")!="VALIDATED" or data.get("date_sast")!=day or data.get("coin_key")!=coin_key(index)
        or data.get("caption")!=caption(index) or meta.get("filename")!=expected
        or meta.get("sha256")!=hashlib.sha256(png).hexdigest() or len(png)>10_000_000):
        raise Block("invalid pinned series source")
    with Image.open(io.BytesIO(png)) as im:
        if im.format!="PNG" or im.size!=(1920,1080): raise Block("invalid image dimensions")
        im.verify()
    return meta["sha256"]

def check_feed(feed, day):
    if not isinstance(feed,dict) or not isinstance(feed.get("data"),list) or (feed.get("paging") or {}).get("next"):
        raise Block("incomplete Facebook feed readback")
    for item in feed["data"]:
        if not isinstance(item,dict) or not str(item.get("id","")).startswith(COINOSWAP_PAGE_ID+"_"):
            raise Block("invalid Page post")
        stamp=datetime.fromisoformat(str(item.get("created_time")).replace("Z","+00:00"))
        if stamp.tzinfo is None: raise Block("missing Page post timezone")
        if stamp.astimezone(SAST).date().isoformat()!=day: continue
        message=item.get("message")
        if not isinstance(message,str): raise Block("ambiguous Page post")
        if re.search(r"why\s+swap|popular\s+coin\s+series",message,re.I): raise Block("possible same-day series duplicate")

def publish(root, now, sha, manual, *, env=None, opener=None, reservation=None, fetch=None, clock=None):
    env=os.environ if env is None else env
    if (env.get("GITHUB_REF")!="refs/heads/main" or env.get("GITHUB_REPOSITORY")!="Draztik99/coinoswap"
        or env.get("WHY_SWAP_APPROVAL")!=APPROVAL or env.get("COINOSWAP_METRICOOL_FB_DISABLED")!="confirmed"):
        raise Block("protected Facebook approval missing")
    token=env.get("COINOSWAP_FB_PAGE_ACCESS_TOKEN")
    if not _safe_token(token) or not re.fullmatch(r"[0-9a-f]{40}",sha): raise Block("token or pinned SHA missing")
    day=now.date().isoformat()
    index=next_coin(root,day)
    if index is None: raise Block("already published today or queue complete")
    key=coin_key(index)
    base=f"https://raw.githubusercontent.com/Draztik99/coinoswap/{sha}/docs/why-swap/assets/{day}-{key}"
    if fetch is None:
        def fetch(url, limit):
            with urlopen(Request(url,headers={"User-Agent":"CoinoSwap-WhySwap/1.0"}),timeout=10) as response:
                return response.read(limit+1)
    raw=fetch(base+".json",256_000)
    if len(raw)>256_000: raise Block("oversized source manifest")
    data=json.loads(raw)
    digest=checked_asset(data,fetch(base+".png",10_000_000),index,day)
    clock=clock or (lambda:datetime.now(SAST))
    target=now.replace(hour=10,minute=30,second=0,microsecond=0)
    def in_window():
        current=clock()
        return current.date().isoformat()==day and (manual or (current.weekday()<5 and 0<=(current-target).total_seconds()<=60))
    if not in_window(): raise Block("outside authorized publication window")
    opener=opener or build_opener(ProxyHandler({}),HTTPSHandler(context=ssl.create_default_context()),_RejectRedirects())
    confirm_page_token_identity(_get_json(opener,GRAPH_ME_URL,token,allowed={GRAPH_ME_URL}))
    url=published_posts_date_scoped_url(day)
    check_feed(_get_json(opener,url,token,allowed={url}),day)
    if not in_window(): raise Block("publication window expired before reservation")
    reservation=reservation or TagReservation(Path.cwd())
    day_tag="coinoswap-facebook-why-swap-day-"+day
    coin_tag="coinoswap-facebook-why-swap-coin-"+key
    if reservation._reserve_tag(day_tag,request_id=None)!=day_tag: raise Block("day reservation failed")
    if reservation._reserve_tag(coin_tag,request_id=None)!=coin_tag: raise Block("coin reservation failed")
    if not in_window(): raise Block("reservation held but slot expired; reconcile manually")
    spec=facebook_page_photo(COINOSWAP_PAGE_ID,data["caption"],base+".png")
    req=Request(PAGE_POST_ENDPOINT,method="POST",data=urlencode({"url":spec.body["url"],"caption":spec.body["caption"],"published":"true"}).encode(),headers={"Authorization":"Bearer "+token,"Content-Type":"application/x-www-form-urlencoded","Accept":"application/json"})
    try:
        with opener.open(req,timeout=15) as response:
            if getattr(response,"status",200)!=200: raise Block("POST status")
            raw=response.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES: raise Block("oversized POST response")
        posted=json.loads(raw)
        photo=posted.get("id")
        if not isinstance(photo,str) or not re.fullmatch(r"[0-9]{1,25}",photo): raise Block("unknown photo ID")
        verify=facebook_verify_spec(photo)
        read_url=verify.url+"?"+urlencode(verify.body)
        confirmed=verify_facebook_photo(photo,_get_json(opener,read_url,token,allowed={read_url}))
    except Exception as exc:
        raise Block("UNKNOWN delivery; reservations retained; NEVER retry the POST") from None
    receipt={"status":"PUBLISHED","verification":"META_PAGE_PHOTO_READBACK","page_id":COINOSWAP_PAGE_ID,
             "coin_key":key,"date_sast":day,"published_at_sast":clock().isoformat(timespec="seconds"),
             "mode":"MANUAL" if manual else "SCHEDULED","target_sast":None if manual else target.isoformat(),
             "provider_post_id":confirmed.provider_post_id,"public_url":confirmed.public_url,
             "source_commit":sha,"source_image_sha256":digest,"day_reservation":day_tag,"coin_reservation":coin_tag,
             "github_run_id":env.get("GITHUB_RUN_ID")}
    path=root/"facebook-publications"/(key+".json")
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("x",encoding="utf-8") as f: json.dump(receipt,f,indent=2)
    return receipt

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=["prepare","publish"])
    parser.add_argument("--manual",action="store_true")
    parser.add_argument("--commit-sha",default="")
    args=parser.parse_args()
    now=datetime.now(SAST)
    if args.mode=="prepare":
        target=now.replace(hour=10,minute=30,second=0,microsecond=0)
        if not args.manual and (now.weekday()>=5 or not target-timedelta(minutes=20)<=now<target):
            print("Nonselected trigger; no assets or posts")
            return 0
        result=prepare(ROOT,now)
        if result:
            print(json.dumps(result,ensure_ascii=False))
            if os.environ.get("GITHUB_OUTPUT"):
                with open(os.environ["GITHUB_OUTPUT"],"a") as f:
                    f.write("asset="+result["image"]["filename"]+"\n")
        return 0
    if not args.manual:
        target=now.replace(hour=10,minute=30,second=0,microsecond=0)
        delay=(target-now).total_seconds()
        if delay>1200: raise Block("outside prewarm window")
        if delay>0: time.sleep(delay)
    result=publish(ROOT,datetime.now(SAST),args.commit_sha,args.manual)
    print(json.dumps(result,ensure_ascii=False))
    return 0

if __name__=="__main__":
    try: sys.exit(main())
    except Exception as exc:
        print("WHY_SWAP_BLOCKED: "+(str(exc) if isinstance(exc,Block) else type(exc).__name__),file=sys.stderr)
        sys.exit(2)
