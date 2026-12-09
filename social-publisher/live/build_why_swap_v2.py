"""One-time generation of reviewed full-name artwork candidates; never publishes."""
from pathlib import Path
from urllib.parse import urlsplit
import hashlib,io,json,time
import requests
from PIL import Image,ImageDraw,ImageFont,ImageOps
ROOT=Path("docs/why-swap/brand")
OUT=ROOT/"v2"
SIZE=(1920,1080)
FONT="/usr/share/fonts/truetype/lato/Lato-Black.ttf"
SEMI="/usr/share/fonts/truetype/lato/Lato-Semibold.ttf"
LOGO="logos/2025 Color and White CoinoSwap PNG - LOGO_Horizontal - LOGO(2).png"
ASSETS=[
 ("06-TON","Gram","the-open-network","THE OPEN NETWORK"),
 ("07-DGB","DigiByte","digibyte","PROOF-OF-WORK BLOCKCHAIN"),
 ("08-KAS","Kaspa","kaspa","PROOF-OF-WORK BLOCKDAG"),
 ("09-BDX","Beldex","beldex","PRIVACY-FOCUSED NETWORK"),
 ("10-TRX","TRON","tron","DECENTRALIZED NETWORK"),
 ("11-USDC","USD Coin","usd-coin","DIGITAL DOLLAR"),
 ("12-USDT","Tether","tether","STABLECOIN"),
 ("13-DCR","Decred","decred","DECENTRALIZED GOVERNANCE"),
 ("14-LTC","Litecoin","litecoin","PEER-TO-PEER PAYMENTS"),
 ("15-ARRR","Pirate Chain","pirate-chain","PRIVACY-FOCUSED BLOCKCHAIN"),
 ("16-ALGO","Algorand","algorand","PROOF-OF-STAKE NETWORK"),
 ("17-DOGE","Dogecoin","dogecoin","PEER-TO-PEER PAYMENTS"),
 ("18-NEAR","NEAR Protocol","near","SHARDED LAYER 1"),
 ("19-CC","Canton","canton-network","INSTITUTIONAL BLOCKCHAIN"),
]
def digest(raw):return hashlib.sha256(raw).hexdigest()
def png(image):
    b=io.BytesIO();image.save(b,"PNG",optimize=True);return b.getvalue()
def text(draw,xy,label,size,maxwidth,color,font=FONT,minsize=64,stroke_width=0):
    while size>=minsize:
        f=ImageFont.truetype(font,size)
        box=draw.textbbox((0,0),label,font=f,stroke_width=stroke_width)
        if box[2]-box[0]<=maxwidth:
            x,y=xy
            draw.text((x-box[0],y-box[1]),label,font=f,fill=color,stroke_width=stroke_width,stroke_fill=color)
            return size
        size-=2
    raise ValueError("Unfittable headline: "+label)
HEADLINE_BOX=(86,426,1226,605)
HEADLINE_GAP_PX=5
HEADLINE_STROKE_PX=5

def headline_ink_runs(image):
    """Horizontal orange-ink spans: one per separated glyph."""
    crop=image.convert("RGB").crop(HEADLINE_BOX)
    columns=[False]*crop.width
    pixels=crop.get_flattened_data() if hasattr(crop,"get_flattened_data") else crop.getdata()
    for i,(r,g,b) in enumerate(pixels):
        if r>205 and 75<g<190 and b<65:
            columns[i%crop.width]=True
    spans=[]
    start=None
    for x,ink in enumerate(columns+[False]):
        if ink and start is None:start=x
        if not ink and start is not None:
            spans.append((start,x))
            start=None
    return spans

def assert_headline_spacing(image,name):
    spans=headline_ink_runs(image)
    expected=sum(not ch.isspace() for ch in name)
    if len(spans)!=expected or any(b-c<HEADLINE_GAP_PX for (_,c),(b,_) in zip(spans,spans[1:])):
        raise ValueError(f"Fused, missing or clipped headline glyphs for {name}: {spans}")

def orange_headline(draw,name):
    """Keep solid weight, but never let the outlines of adjacent glyphs touch."""
    stroke=HEADLINE_STROKE_PX
    label=name.upper()
    x,y,right,bottom=HEADLINE_BOX
    for size in range(164,83,-2):
        font=ImageFont.truetype(FONT,size)
        glyphs=[]
        cursor=0
        last_right=None
        for ch in label:
            if ch.isspace():
                cursor+=round(font.getlength(ch))
                continue
            left,top,edge,end=draw.textbbox((0,0),ch,font=font,anchor="ls",stroke_width=stroke)
            if last_right is None:
                cursor=-left
            else:
                cursor=max(cursor,last_right+HEADLINE_GAP_PX-left)
            glyphs.append((ch,cursor,top,end))
            last_right=cursor+edge
            cursor+=round(font.getlength(ch))
        top=min(t for _,_,t,_ in glyphs)
        end=max(b for _,_,_,b in glyphs)
        if last_right<=right-x and end-top<=bottom-y:
            for ch,pos,_,_ in glyphs:
                draw.text((x+pos,y-top),ch,font=font,anchor="ls",fill=(255,139,0),
                          stroke_width=stroke,stroke_fill=(255,139,0))
            return
    raise ValueError("Unfittable headline: "+name)

def render(source,logo,icon,name,descriptor):
    if source.size!=(1536,1024):raise ValueError("Unexpected reference dimensions")
    src=source.convert("RGB").resize((1620,1080),Image.Resampling.LANCZOS)
    # Preserve the approved coin rim and floor reflection without stretching.
    # The leftmost text-free strip supplies the restrained dark background.
    canvas=src.crop((0,0,70,1080)).resize(SIZE,Image.Resampling.BICUBIC)
    right=src.crop((940,0,1620,1080))
    blend=Image.new("L",right.size,255)
    bd=ImageDraw.Draw(blend)
    for x in range(55):bd.line((x,0,x,1079),fill=round(255*x/54))
    canvas.paste(right,(1240,0),blend)
    # Use a neutral coin insert; the native supplied logo is never redrawn.
    center=(1530,480);r=149
    draw=ImageDraw.Draw(canvas)
    for j in range(r,0,-1):
        shade=round(190+35*(1-j/r))
        draw.ellipse((center[0]-j,center[1]-j,center[0]+j,center[1]+j),fill=(shade,shade,shade))
    mark=icon.convert("RGBA")
    box=mark.getbbox()
    if not box:raise ValueError("Empty logo")
    mark=mark.crop(box);mark.thumbnail((252,252),Image.Resampling.LANCZOS)
    canvas.paste(mark,(center[0]-mark.width//2,center[1]-mark.height//2),mark)
    draw=ImageDraw.Draw(canvas)
    text(draw,(94,162),descriptor,31,1100,(242,242,242),SEMI,20)
    text(draw,(86,255),"WHY SWAP",154,1140,"white")
    orange_headline(draw,name)
    text(draw,(86,610),"ON COINOSWAP?",104,1140,"white")
    brand=logo.convert("RGBA")
    brand.thumbnail((470,145),Image.Resampling.LANCZOS)
    canvas.paste(brand,(86,805),brand)
    text(draw,(88,979),"coinoswap.com",34,850,"white",SEMI,20)
    assert_headline_spacing(canvas,name)
    return canvas
def get(url,params=None,limit=2_000_000):
    for attempt in range(3):
        with requests.get(url,params=params,timeout=30,allow_redirects=False,stream=True,headers={"User-Agent":"CoinoSwap-Artwork/1.0"}) as res:
            if res.status_code==429 and attempt<2:
                time.sleep(20);continue
            if res.status_code!=200:raise RuntimeError("Source HTTP "+str(res.status_code))
            chunks=[];n=0
            for chunk in res.iter_content(65536):
                n+=len(chunk)
                if n>limit:raise ValueError("Source exceeds bound")
                chunks.append(chunk)
            return b"".join(chunks)
    raise RuntimeError("Source unavailable")
def main():
    OUT.mkdir(exist_ok=True)
    registry=json.loads((ROOT/"approved-artwork.json").read_text())
    source_raw=(ROOT/"06-TON.png").read_bytes()
    if digest(source_raw)!=registry["artwork"]["06-TON"]["sha256"]:raise ValueError("Reference hash mismatch")
    logo_raw=(ROOT/LOGO).read_bytes()
    if digest(logo_raw)!=registry["logo"]["sha256"]:raise ValueError("Logo hash mismatch")
    source=Image.open(io.BytesIO(source_raw));logo=Image.open(io.BytesIO(logo_raw))
    ids=",".join(a[2] for a in ASSETS)
    rows=json.loads(get("https://api.coingecko.com/api/v3/coins/markets",{"vs_currency":"usd","ids":ids,"per_page":100,"page":1}))
    byid={r["id"]:r for r in rows}
    entries={};sheet=Image.new("RGB",(960,270*((len(ASSETS)+1)//2)),(16,16,16))
    for i,(key,name,asset_id,descriptor) in enumerate(ASSETS):
        r=byid[asset_id]
        expected="GRAM" if key=="06-TON" else key.split("-",1)[1]
        if str(r["symbol"]).upper()!=expected:raise ValueError("Coin identity mismatch "+key+" expected "+expected+" received "+str(r["symbol"]))
        url=r["image"];u=urlsplit(url)
        if u.scheme!="https" or u.hostname not in ("assets.coingecko.com","coin-images.coingecko.com") or u.username or u.password or u.port:raise ValueError("Untrusted icon host")
        raw=get(url,limit=500000);icon=Image.open(io.BytesIO(raw))
        if icon.format not in ("PNG","JPEG","WEBP") or min(icon.size)<32 or max(icon.size)>2048:raise ValueError("Invalid icon "+key)
        icon.load()
        icon_raw=png(icon.convert("RGBA"))
        (OUT/(key+"-logo.png")).write_bytes(icon_raw)
        art=render(source,logo,icon,name,descriptor)
        if art.size!=SIZE:raise ValueError("Unexpected output size")
        art_raw=png(art);(OUT/(key+".png")).write_bytes(art_raw)
        entries[key]={"sha256":digest(art_raw),"master_sha256":registry["master"]["sha256"],"logo_sha256":registry["logo"]["sha256"],
            "visual_review":"CANDIDATE","format":"full_name_v2","name":name,"width":1920,"height":1080,
            "asset_logo_sha256":digest(icon_raw),"asset_logo_url":url,"provider_coin_id":asset_id,"descriptor":descriptor,
            "reference_sha256":digest(source_raw)}
        sheet.paste(art.resize((480,270),Image.Resampling.LANCZOS),((i%2)*480,(i//2)*270))
    if len({e["sha256"] for e in entries.values()})!=len(ASSETS) or len({e["asset_logo_sha256"] for e in entries.values()})!=len(ASSETS):raise ValueError("Duplicate asset artwork")
    (OUT/"candidates.json").write_text(json.dumps(entries,indent=2)+"\n")
    (OUT/"contact-sheet.png").write_bytes(png(sheet))
    print("Rendered",len(entries),"identity-checked full-name candidates; no publication.")
if __name__=="__main__":main()
