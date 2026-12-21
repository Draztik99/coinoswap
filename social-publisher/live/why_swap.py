"""Facebook-only Popular Coin series. Imports and prepare mode never post."""
from __future__ import annotations
import argparse, hashlib, io, json, os, re, ssl, sys, time
from datetime import date, datetime, timedelta
from itertools import combinations
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener, urlopen
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from asset_reader import SAST
from contracts import facebook_page_photo
from cta import select_cta
from facebook_once import _get_json, PAGE_POST_ENDPOINT, published_posts_date_scoped_url, MAX_BYTES
from facebook_health import GRAPH_ME_URL, _RejectRedirects, _safe_token
from facebook_page_auth import COINOSWAP_PAGE_ID, confirm_page_token_identity
LEGACY_PAGE_IDS = {"108130358772133"}
PAGE_IDS = {COINOSWAP_PAGE_ID} | LEGACY_PAGE_IDS
from receipts import facebook_verify_spec, verify_facebook_photo
from tag_ledger import TagReservation, ReservationBlocked
from why_swap_artwork import render_variant
from schedule_policy import holiday, repeat_allowed, due_campaigns, recovery_cutoff

ROOT = Path("docs/why-swap")
APPROVAL = "I_APPROVE_COINOSWAP_WHY_SWAP_FB"
ARTWORK_SIZE = (1536, 1024)  # historical master and immutable historical images
FULL_NAME_SIZE = (1920, 1080)
LOGO_SIZE = (2048, 558)
LOGO_FILENAME = "logos/2025 Color and White CoinoSwap PNG - LOGO_Horizontal - LOGO(2).png"
QUEUE = (
 ("SOL","Solana","Looking to move into or out of SOL? Explore multiple exchange offers together and choose an option that suits your next swap."),
 ("TAO","Bittensor","Exploring TAO? Compare available swap offers without checking exchanges one by one."),
 ("LYX","LUKSO","Planning your next LYX swap? Discover available routes side by side before choosing."),
 ("ZEC","Zcash","Moving into or out of ZEC? Find your available swap options together in one place."),
 ("XLM","Stellar Lumens","Make your next XLM swap simpler by exploring multiple offers before choosing a route."),
 ("GRAM","Gram","Formerly Toncoin (TON), Gram is the native asset of The Open Network. Compare available exchange offers."),
 ("DGB","DigiByte","Looking for a DGB swap? Spend less time searching and compare available exchange routes."),
 ("KAS","Kaspa","Ready for your next KAS swap? Put available offers side by side before making your choice."),
 ("BDX","Beldex","Explore BDX swap options from participating exchanges without hopping between platforms."),
 ("TRX","TRON","Swapping TRX? Check multiple available offers in a single place before deciding."),
 ("USDC","USD Coin","Moving into or out of USDC? Compare available routes and choose the offer that works for you."),
 ("USDT","Tether","For your next USDT swap, explore exchange offers together instead of searching separately."),
 ("DCR","Decred","Exploring DCR? Compare available exchange offers for your next swap without searching across multiple platforms."),
 ("LTC","Litecoin","Ready to swap LTC? Explore available offers together and choose a route that suits you."),
 ("ARRR","Pirate Chain","Explore available Pirate Chain swap routes side by side."),
 ("ALGO","Algorand","Compare available Algorand swap offers before choosing a route."),
 ("DOGE","Dogecoin","Explore available Dogecoin exchange offers in one place."),
 ("NEAR","NEAR Protocol","Compare available NEAR Protocol swap routes without switching platforms."),
 ("CC","Canton","Explore available Canton swap options before choosing an offer."),
)
class Block(RuntimeError): pass

def coin_key(index):
    return f"{index+1:02}-{'TON' if index==5 else QUEUE[index][0]}"  # Preserve the existing campaign identity across the rebrand

def _historical_caption(index, day=None, platform="facebook"):
    ticker, name, hook = QUEUE[index]
    action = (f"🔄 Ready to swap {ticker}? Visit https://www.coinoswap.com" if day is None
              else select_cta(day, platform, "why-swap") + "\n\n👉 https://www.coinoswap.com/")
    return (f"Why swap {name} (${ticker}) on CoinoSwap? ⚡\n\n{hook}\n\n"
            "✅ We provide No-KYC options, depending on the provider and route.\n"
            "✅ Compare available exchange offers in one place.\n"
            "✅ No CoinoSwap account needed.\n\n"
            f"{action}\n\n"
            f"#{ticker} #CoinoSwap #CryptoSwap")

CAPTION_FORMAT_VERSION = 8
# Short, deterministic asset-specific hooks; preserve the original QUEUE copy for historical manifests.
ASSET_INTROS = {
    "SOL": ("Built for fast on-chain apps.", "Smart contracts at scale."),
    "TAO": ("Decentralized AI networks.", "AI powered by open networks."),
    "LYX": ("Digital identity on-chain.", "Built for digital ownership."),
    "ZEC": ("Privacy through cryptography.", "Shielded payment options."),
    "XLM": ("Low-cost cross-border payments.", "Built for global transfers."),
    "GRAM": ("Formerly Toncoin (TON), native to TON.", "Formerly Toncoin (TON), powers TON apps."),
    "DGB": ("Multi-algorithm proof-of-work.", "Built for digital payments."),
    "KAS": ("Proof-of-work meets blockDAG.", "A blockDAG-based network."),
    "BDX": ("Privacy-first digital tools.", "Privacy-focused blockchain."),
    "TRX": ("Built for on-chain transfers.", "Powering smart contracts."),
    "USDC": ("A US dollar stablecoin.", "Dollar-linked digital money."),
    "USDT": ("Tether for dollar-linked transfers.", "Dollar-linked digital transfers."),
    "DCR": ("Hybrid PoW and PoS consensus.", "On-chain community governance."),
    "LTC": ("Built for everyday payments.", "Proof-of-work digital money."),
    "ARRR": ("Shielded digital payments.", "Privacy-focused digital cash."),
    "ALGO": ("Pure proof-of-stake consensus.", "Proof-of-stake smart contracts."),
    "DOGE": ("Community-driven digital money.", "Proof-of-work digital cash."),
    "NEAR": ("A sharded smart contract chain.", "Built for decentralized apps."),
    "CC": ("Built for on-chain finance.", "Privacy-aware financial apps."),
}

def asset_intro(ticker, day=None):
    if day is None: day = date(2026, 12, 8)
    if isinstance(day, str): day = date.fromisoformat(day)
    if isinstance(day, datetime): day = day.date()
    variants = ASSET_INTROS[ticker]
    return variants[day.toordinal() % len(variants)]

from campaign_urls import campaign_url

def _v3_features(ticker, compact=False):
    """Approved feature copy for new Why Swap publications."""
    if compact:
        return (
            "Compare best rates across exchanges",
            "No-KYC swap options",
            "Fixed & floating rates",
            f"Wide range of ${ticker} pairs",
            "Privacy routes where available",
            "3,000+ cryptos",
        )
    return (
        "Compare the best rates from multiple exchanges",
        "No-KYC swap options",
        "Fixed and floating rate options",
        f"A wide range of pairs to swap into or out of ${ticker}",
        "Privacy swap routes where available",
        "3,000+ cryptocurrencies to choose from and swap into",
    )

def _v3_caption(index, day=None, platform="facebook"):
    ticker, name, hook = QUEUE[index]
    action = (f"🔄 Ready to swap {ticker}? Visit https://www.coinoswap.com" if day is None
              else select_cta(day, platform, "why-swap") + "\n\n👉 https://www.coinoswap.com/")
    return (f"Why swap {name} (${ticker}) on CoinoSwap? ⚡\n\n{hook}\n\n"
            + "\n".join("✅ " + line for line in _v3_features(ticker))
            + f"\n\n{action}\n\n#{ticker} #CoinoSwap #CryptoSwap")

# Each four-feature set is distinct across channels on a given date, and
# retries on the same SAST date reproduce exactly the same copy.
FEATURE_PLATFORMS = ("facebook", "instagram", "telegram", "linkedin", "x")
FEATURE_SETS = tuple(sorted(
    (group for group in combinations(range(8),4) if not (1 in group and 3 in group)),
    key=lambda group: hashlib.sha256(("CoinoSwap|WhySwap|v4|"+str(group)).encode()).digest()
))

def features(ticker, day=None, platform="facebook", compact=False):
    if day is None:
        day = date(2026,12,8)  # Stable offline preview; live callers pass the SAST date.
    if isinstance(day,str): day=date.fromisoformat(day)
    if isinstance(day,datetime): day=day.date()
    platform={"twitter":"x"}.get(platform,platform)
    group=FEATURE_SETS[(day.toordinal()*len(FEATURE_PLATFORMS)+FEATURE_PLATFORMS.index(platform))%len(FEATURE_SETS)]
    if compact:
        pool=(
            "We provide No-KYC options",
            "Compare exchange offers in one place",
            "No CoinoSwap account needed",
            "Compare best rates across exchanges",
            "Fixed & floating rate options",
            f"Wide range of ${ticker} pairs",
            "Privacy swap routes available",
            "3,000+ cryptos to swap into",
        )
    else:
        pool=(
            "We provide No-KYC options",
            "Compare available exchange offers in one place",
            "No CoinoSwap account needed",
            "Compare the best rates from multiple exchanges",
            "Fixed and floating rate options",
            f"A wide range of pairs to swap into or out of ${ticker}",
            "Privacy swap routes available",
            "3,000+ cryptocurrencies to choose from and swap into",
        )
    return tuple(pool[i] for i in group)

def caption(index, day=None, platform="facebook", *, format_version=CAPTION_FORMAT_VERSION):
    ticker,name,hook=QUEUE[index]
    if format_version >= 8 and day is not None and platform in ('facebook','instagram'):
        from buffer_linkedin.why_swap_caption import educational_why_swap
        from campaign_hashtags import apply_hashtags
        when = date.fromisoformat(day) if isinstance(day,str) else day.date() if isinstance(day,datetime) else day
        text = educational_why_swap(ticker,name,when,platform)
        return apply_hashtags(text,'why-swap',ticker=ticker,platform=platform,day=when)
    if format_version >= 6: hook = asset_intro(ticker, day)
    cta_platform="facebook" if platform=="linkedin" else platform
    action=(f"🔄 Ready to swap {ticker}? Visit https://www.coinoswap.com" if day is None
            else select_cta(day,cta_platform,"why-swap")+"\n\n👉 "+(campaign_url(platform,"why-swap",day,ticker) if format_version>=5 else "https://www.coinoswap.com/"))
    if format_version >= 7 and day is not None and platform in ('facebook','linkedin','instagram'):
        action=action.replace('👉 ',f'Swap for {ticker}: ',1)
    text = (f"Why swap {name} (${ticker}) on CoinoSwap? ⚡\n\n{hook}\n\n"
            +"\n".join("✅ "+line for line in features(ticker,day,platform))
            +f"\n\n{action}\n\n#{ticker} #CoinoSwap #CryptoSwap")
    if format_version >= 6 and platform in ('facebook','instagram','telegram','linkedin'):
        from campaign_hashtags import apply_hashtags
        return apply_hashtags(text, 'why-swap', ticker=ticker, platform=platform, day=day)
    return text

def pinned_caption(data, index, day):
    # Historical immutable manifests must remain valid for receipt reconciliation.
    version = data.get("caption_format_version", 1)
    if version == 1:
        return _historical_caption(index)
    if version == 2:
        return _historical_caption(index, day)
    if version == 3:
        return _v3_caption(index, day)
    if version in (4,5,6,7,CAPTION_FORMAT_VERSION):
        return caption(index, day, format_version=version)
    raise Block("unknown Why Swap caption format")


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
            or receipt.get("coin_key")!=coin_key(i) or receipt.get("page_id") not in PAGE_IDS
            or not re.fullmatch(re.escape(str(receipt.get("page_id")))+r"_[0-9]+",str(receipt.get("provider_post_id")))
            or not re.fullmatch(r"[0-9a-f]{64}",str(receipt.get("source_image_sha256")))
            or not isinstance(published,str) or published in seen_days or published>day):
            raise Block("invalid or duplicate series receipt")
        if datetime.strptime(published,"%Y-%m-%d").date().isoformat()!=published: raise Block("bad receipt date")
        seen_days.add(published)
    if day in seen_days or selected is None or holiday(day): return None
    return selected if repeat_allowed(root,coin_key(selected),day) else None


def next_independent_coin(root, day, channel, fallback=0):
    """Share campaign position without waiting for any one provider.

    A published prior-day receipt advances the series, not a failed attempt.
    On the due day, any already recorded asset pins that day's
    selection for the other channels. Their own send guards still apply.
    """
    from schedule_policy import CHANNELS

    if holiday(day):
        return None
    indices = {coin_key(i): i for i in range(len(QUEUE))}
    past, today, own = set(), set(), set()
    for provider in CHANNELS:
        for path in (root / (provider + "-publications")).glob("*.json"):
            row = json.loads(path.read_text(encoding="utf-8"))
            key, published, status = row.get("coin_key"), row.get("date_sast"), row.get("status")
            if provider == channel:
                # A receipt (including uncertain state) is never permission to resend.
                if path.stem == day or published == day:
                    return None
                if key in indices:
                    own.add(key)
            if key not in indices or status not in ("PUBLISHED", "ACCEPTED", "FAILED"):
                continue
            if not isinstance(published, str) or date.fromisoformat(published).isoformat() != published:
                raise Block("Invalid Why Swap receipt date")
            if published == day:
                today.add(key)
            elif published < day and status == "PUBLISHED":
                past.add(indices[key])

    if len(today) > 1:
        raise Block("Conflicting same-day Why Swap receipts")
    if today:
        key = next(iter(today))
        return indices[key] if key not in own and repeat_allowed(root, key, day) else None

    start = max(past) + 1 if past else fallback
    for i in range(start, len(QUEUE)):
        key = coin_key(i)
        if key not in own and repeat_allowed(root, key, day):
            return i
    return None

# No runtime image generator or substitute design is permitted.
# The exact visually reviewed PNG bytes are copied unchanged.
def _brand_png(path, expected_sha, expected_size, label):
    from PIL import Image
    if not isinstance(expected_sha,str) or re.fullmatch(r"[0-9a-f]{64}",expected_sha) is None:
        raise Block(label+" SHA-256 missing or invalid")
    if not path.is_file() or path.is_symlink() or path.stat().st_size>10_000_000:
        raise Block(label+" missing or invalid")
    png=path.read_bytes()
    if hashlib.sha256(png).hexdigest()!=expected_sha:
        raise Block(label+" checksum mismatch")
    with Image.open(io.BytesIO(png)) as im:
        if im.format!="PNG" or im.size!=expected_size:
            raise Block(f"{label} must be a {expected_size[0]}x{expected_size[1]} PNG")
        im.verify()
    return png

def approved_artwork(root,index):
    brand=Path(root)/"brand"
    registry=brand/"approved-artwork.json"
    if not registry.is_file() or registry.is_symlink() or registry.stat().st_size>64_000:
        raise Block("Why Swap brand registry unavailable")
    data=json.loads(registry.read_text(encoding="utf-8"))
    if not isinstance(data,dict) or data.get("schema")!=1 or data.get("status")!="APPROVED":
        raise Block("Why Swap brand hold: approved master not installed")
    master=data.get("master")
    if not isinstance(master,dict) or master.get("visual_review")!="APPROVED":
        raise Block("original master visual approval missing")
    master_sha=master.get("sha256")
    _brand_png(brand/"master.png",master_sha,ARTWORK_SIZE,"approved master artwork")
    logo=data.get("logo")
    if (not isinstance(logo,dict) or logo.get("filename")!=LOGO_FILENAME
        or logo.get("variant")!="horizontal_white" or logo.get("background")!="dark"):
        raise Block("dark Why Swap template requires the official horizontal white CoinoSwap logo")
    logo_sha=logo.get("sha256")
    _brand_png(brand/LOGO_FILENAME,logo_sha,LOGO_SIZE,"official horizontal white logo")
    key=coin_key(index)
    entries=data.get("artwork")
    if not isinstance(entries,dict):
        raise Block("approved artwork inventory missing")
    entry=entries.get(key)
    if (not isinstance(entry,dict) or entry.get("visual_review")!="APPROVED"
        or entry.get("master_sha256")!=master_sha or entry.get("logo_sha256")!=logo_sha):
        raise Block("no visually approved artwork bound to the master and official logo for "+key)
    digest=entry.get("sha256")
    for other,record in entries.items():
        if other!=key and isinstance(record,dict) and record.get("sha256")==digest:
            raise Block("same artwork assigned to different coins")
    if index>=5:
        # New campaigns must use the pinned full-name batch, never ticker fallback.
        if (entry.get("format")!="full_name_v2" or entry.get("name")!=QUEUE[index][1]
            or (entry.get("width"),entry.get("height"))!=FULL_NAME_SIZE):
            raise Block("full-name artwork required for "+key)
        reference=brand/"06-TON.png"
        _brand_png(reference,entry.get("reference_sha256"),ARTWORK_SIZE,"full-name visual reference")
        icon=brand/"v2"/(key+"-logo.png")
        if not icon.is_file() or icon.is_symlink() or icon.stat().st_size>1_000_000 or hashlib.sha256(icon.read_bytes()).hexdigest()!=entry.get("asset_logo_sha256"):
            raise Block("asset logo missing or changed for "+key)
        png=_brand_png(brand/"v2"/(key+".png"),digest,FULL_NAME_SIZE,"approved "+key+" full-name artwork")
        return png,{"master_sha256":master_sha,"artwork_sha256":digest,"logo_sha256":logo_sha,"logo_variant":"horizontal_white","coin_key":key}
    png_path=brand/(key+".png")
    if png_path.is_file():
        png=_brand_png(png_path,digest,ARTWORK_SIZE,"approved "+key+" artwork")
    else:
        spec=entry.get("render")
        if (not isinstance(spec,dict) or spec.get("type")!="master_template_v1"
            or spec.get("ticker")!=QUEUE[index][0]
            or not isinstance(spec.get("descriptor"),str)
            or not spec.get("descriptor") or len(spec.get("descriptor"))>40):
            raise Block("approved artwork file or valid master-template render spec missing for "+key)
        try:
            png=render_variant(brand/"master.png",spec["ticker"],spec["descriptor"])
        except Exception:
            raise Block("could not render approved master-template artwork for "+key) from None
        if len(png)>10_000_000:
            raise Block("rendered artwork exceeds size limit for "+key)
        if hashlib.sha256(png).hexdigest()!=digest:
            raise Block("rendered artwork checksum mismatch for "+key)
        from PIL import Image
        with Image.open(io.BytesIO(png)) as im:
            if im.format!="PNG" or im.size!=ARTWORK_SIZE:
                raise Block("rendered artwork must be a 1536x1024 PNG for "+key)
            im.verify()
    return png,{"master_sha256":master_sha,"artwork_sha256":digest,
                "logo_sha256":logo_sha,"logo_variant":"horizontal_white","coin_key":key}

def prepare(root, now, manual=False):
    day=now.date().isoformat()
    index=next_coin(root,day)
    if index is None: return None
    key=coin_key(index)
    folder=root/"assets"
    png=folder/(day+"-"+key+".png")
    manifest=png.with_suffix(".json")
    if png.exists() or manifest.exists():
        existing = json.loads(manifest.read_text())
        checked_asset(existing, png.read_bytes(), index, day, root=root)
        if existing.get("mode") != ("MANUAL" if manual else "SCHEDULED"):
            raise Block("existing source belongs to a different publishing mode")
        return existing
    approved,brand=approved_artwork(root,index)
    size=FULL_NAME_SIZE if index>=5 else ARTWORK_SIZE
    png.parent.mkdir(parents=True,exist_ok=True)
    with png.open('xb') as out: out.write(approved)
    digest=hashlib.sha256(approved).hexdigest()
    from buffer_linkedin.why_swap_caption import educational_cta
    ticker,name,_=QUEUE[index]
    data={"status":"VALIDATED","date_sast":day,"coin_key":key,"caption":caption(index, day),"caption_format_version":CAPTION_FORMAT_VERSION,"cta_text":educational_cta(ticker,name,now.date(),"facebook"),"brand":brand,
          "image":{"filename":png.name,"sha256":digest,"width":size[0],"height":size[1]}}
    data["mode"] = "MANUAL" if manual else "SCHEDULED"
    data["target_sast"] = None if manual else now.replace(hour=10,minute=30,second=0,microsecond=0).isoformat()
    manifest.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return data

def checked_asset(data, png, index, day, *, root):
    from PIL import Image
    approved,brand=approved_artwork(root,index)
    if png!=approved or data.get('brand')!=brand:
        raise Block('publication image does not match approved brand artwork')
    size=FULL_NAME_SIZE if index>=5 else ARTWORK_SIZE
    expected=day+"-"+coin_key(index)+".png"
    meta=data.get("image",{})
    if (data.get("status")!="VALIDATED" or data.get("date_sast")!=day or data.get("coin_key")!=coin_key(index)
        or data.get("caption")!=pinned_caption(data, index, day) or meta.get("filename")!=expected
        or meta.get("sha256")!=hashlib.sha256(png).hexdigest()
        or meta.get("width")!=size[0] or meta.get("height")!=size[1]
        or len(png)>10_000_000):
        raise Block("invalid pinned series source")
    with Image.open(io.BytesIO(png)) as im:
        if im.format!="PNG" or im.size!=size: raise Block("invalid image dimensions")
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
        from insights.post_catalog import campaign_key
        if campaign_key({"caption":message})=="why_swap" or re.search(r"popular\s+coin\s+series",message,re.I):
            raise Block("possible same-day series duplicate")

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
    # Block before any external read, reservation, or provider interaction.
    approved_artwork(root,index)
    if fetch is None:
        def fetch(url, limit):
            with urlopen(Request(url,headers={"User-Agent":"CoinoSwap-WhySwap/1.0"}),timeout=10) as response:
                return response.read(limit+1)
    raw=fetch(base+".json",256_000)
    if len(raw)>256_000: raise Block("oversized source manifest")
    data=json.loads(raw)
    digest=checked_asset(data,fetch(base+".png",10_000_000),index,day,root=root)
    if data.get("caption_format_version") != CAPTION_FORMAT_VERSION:
        raise Block("legacy caption is for reconciliation only; new publications require current approved copy")
    clock=clock or (lambda:datetime.now(SAST))
    target=now.replace(hour=10,minute=30,second=0,microsecond=0)
    def in_window():
        current=clock()
        return not holiday(current) and current.date().isoformat()==day and (manual or ('why-swap' in due_campaigns(current)))
    if not in_window(): raise Block("outside authorized publication window")
    opener=opener or build_opener(ProxyHandler({}),HTTPSHandler(context=ssl.create_default_context()),_RejectRedirects())
    confirm_page_token_identity(_get_json(opener,GRAPH_ME_URL,token,allowed={GRAPH_ME_URL}))
    url=published_posts_date_scoped_url(day)
    check_feed(_get_json(opener,url,token,allowed={url}),day)
    if not in_window(): raise Block("publication window expired before reservation")
    reservation=reservation or TagReservation(Path.cwd())
    day_tag="coinoswap-facebook-why-swap-day-"+day
    coin_tag="coinoswap-facebook-why-swap-coin-"+key+"-"+day
    if reservation._reserve_tag(day_tag,request_id=None)!=day_tag: raise Block("day reservation failed")
    if reservation._reserve_tag(coin_tag,request_id=None)!=coin_tag: raise Block("coin reservation failed")
    if not in_window():
        reservation._reserve_tag("coinoswap-why-swap-unsent-"+coin_tag,request_id=None)
        raise Block("slot expired before send; confirmed unsent reservation recorded")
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
             "source_commit":sha,"source_image_sha256":digest,"brand":data["brand"],"day_reservation":day_tag,"coin_reservation":coin_tag,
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
    if holiday(now):
        print("Holiday blackout; no Why Swap publication")
        return 0
    if args.mode=="prepare":
        target=now.replace(hour=10,minute=30,second=0,microsecond=0)
        if not args.manual and now.weekday()<5 and now > recovery_cutoff(now) and next_coin(ROOT,now.date().isoformat()) is not None:
            raise Block("scheduled recovery window expired; check the scheduled receipt")
        if not args.manual and (now.weekday()>=5 or now < target-timedelta(minutes=20)):
            print("Nonselected trigger; no assets or posts")
            return 0
        result=prepare(ROOT,now,args.manual)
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
        print("WHY_SWAP_BLOCKED: "+(str(exc) if isinstance(exc,(Block,ReservationBlocked)) else type(exc).__name__),file=sys.stderr)
        sys.exit(2)
