"""Deterministic CoinoSwap Why Swap master-template artwork renderer."""
from __future__ import annotations
import io
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ARTWORK_SIZE=(1536,1024)
FONT_BLACK="/usr/share/fonts/truetype/lato/Lato-Black.ttf"
FONT_SEMI="/usr/share/fonts/truetype/lato/Lato-Semibold.ttf"
ORANGE=(255,139,0)


def _inpaint_mask(img, rect, selector, dilation=3, radius=7):
    arr=np.array(img.convert("RGB")); x1,y1,x2,y2=rect; crop=arr[y1:y2,x1:x2]
    mask=np.zeros(arr.shape[:2],dtype=np.uint8)
    mask[y1:y2,x1:x2]=selector(crop).astype(np.uint8)*255
    if dilation:
        mask=cv2.dilate(mask,np.ones((dilation,dilation),np.uint8),iterations=1)
    out=cv2.inpaint(cv2.cvtColor(arr,cv2.COLOR_RGB2BGR),mask,radius,cv2.INPAINT_TELEA)
    return Image.fromarray(cv2.cvtColor(out,cv2.COLOR_BGR2RGB))


def _clean_coin_mark(img):
    arr=np.array(img.convert("RGB")); gray=cv2.cvtColor(arr,cv2.COLOR_RGB2GRAY)
    yy,xx=np.ogrid[:1024,:1536]
    inside=((xx-1165)**2+(yy-455)**2)<(128**2)
    central=(xx>1080)&(xx<1265)&(yy>355)&(yy<565)
    mask=np.zeros(gray.shape,dtype=np.uint8)
    mask[inside & central & (gray<78)]=255
    mask=cv2.dilate(mask,np.ones((5,5),np.uint8),iterations=1)
    out=cv2.inpaint(cv2.cvtColor(arr,cv2.COLOR_RGB2BGR),mask,8,cv2.INPAINT_TELEA)
    return Image.fromarray(cv2.cvtColor(out,cv2.COLOR_BGR2RGB))


def _draw_icon(img,ticker):
    S=2
    layer=Image.new("RGBA",(1536*S,1024*S),(0,0,0,0)); d=ImageDraw.Draw(layer)
    def p(v): return int(round(v*S))
    cx,cy=p(1165),p(455)
    white=(255,255,255,255); black=(12,15,20,255)
    if ticker=="LYX":
        magenta=(231,0,112,255)
        outer=[(1165,340),(1280,405),(1280,515),(1165,580),(1050,515),(1050,405)]
        inner=[(1165,390),(1235,430),(1235,490),(1165,530),(1095,490),(1095,430)]
        d.polygon([(p(x),p(y)) for x,y in outer],fill=magenta)
        d.polygon([(p(x),p(y)) for x,y in inner],fill=white)
    elif ticker=="ZEC":
        gold=(238,180,35,255); r=p(112)
        d.ellipse((cx-r,cy-r,cx+r,cy+r),fill=gold)
        f=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",p(145))
        bb=d.textbbox((0,0),"Ƶ",font=f); d.text((cx-(bb[2]-bb[0])//2,cy-(bb[3]-bb[1])//2-p(4)),"Ƶ",font=f,fill=black)
        d.line((p(1095),p(405),p(1235),p(405)),fill=black,width=p(10)); d.line((p(1095),p(505),p(1235),p(505)),fill=black,width=p(10))
    elif ticker=="XLM":
        col=(16,18,20,255); r=p(102)
        d.ellipse((cx-r,cy-r,cx+r,cy+r),outline=col,width=p(14))
        d.line([(p(1075),p(500)),(p(1255),p(395))],fill=col,width=p(24))
        d.line([(p(1075),p(455)),(p(1255),p(350))],fill=col,width=p(15))
        d.line([(p(1075),p(545)),(p(1255),p(440))],fill=col,width=p(15))
    elif ticker=="TON":
        blue=(0,145,230,255); r=p(108)
        d.ellipse((cx-r,cy-r,cx+r,cy+r),fill=blue)
        d.polygon([(p(1085),p(385)),(p(1245),p(385)),(p(1165),p(555))],fill=white)
        d.polygon([(p(1130),p(415)),(p(1200),p(415)),(p(1165),p(500))],fill=blue)
    elif ticker=="DGB":
        col=(17,69,147,255); f=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",p(175)); bb=d.textbbox((0,0),"Ð",font=f)
        d.text((cx-(bb[2]-bb[0])//2,cy-(bb[3]-bb[1])//2-p(8)),"Ð",font=f,fill=col)
        d.line((p(1090),p(452),p(1240),p(452)),fill=col,width=p(8))
    elif ticker=="KAS":
        col=(24,45,62,255); w=p(23)
        d.line([(p(1100),p(360)),(p(1100),p(550))],fill=col,width=w)
        d.line([(p(1100),p(455)),(p(1240),p(350))],fill=col,width=w)
        d.line([(p(1100),p(455)),(p(1240),p(560))],fill=col,width=w)
        d.line([(p(1202),p(350)),(p(1240),p(350)),(p(1240),p(388))],fill=col,width=p(17))
        d.line([(p(1202),p(560)),(p(1240),p(560)),(p(1240),p(522))],fill=col,width=p(17))
    elif ticker=="BDX":
        col=(0,143,86,255); w=p(23)
        d.rounded_rectangle((p(1080),p(375),p(1200),p(495)),radius=p(20),outline=col,width=w)
        d.rounded_rectangle((p(1130),p(425),p(1250),p(545)),radius=p(20),outline=col,width=w)
        d.line([(p(1120),p(435)),(p(1165),p(480)),(p(1210),p(435))],fill=col,width=p(18))
    elif ticker=="TRX":
        col=(218,24,43,255); w=p(17)
        top=(p(1165),p(345)); left=(p(1070),p(405)); right=(p(1260),p(405)); bottom=(p(1165),p(565))
        d.line([top,left,bottom,right,top],fill=col,width=w,joint="curve")
        d.line([left,right],fill=col,width=p(13)); d.line([top,bottom],fill=col,width=p(13)); d.line([left,bottom],fill=col,width=p(13))
    elif ticker=="USDC":
        r=p(100); d.ellipse((cx-r,cy-r,cx+r,cy+r),fill=(39,117,220,255))
        d.arc((cx-p(72),cy-p(72),cx+p(72),cy+p(72)),start=35,end=325,fill=white,width=p(12))
        f=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",p(145)); bb=d.textbbox((0,0),"$",font=f)
        d.text((cx-(bb[2]-bb[0])//2,cy-(bb[3]-bb[1])//2-p(8)),"$",font=f,fill=white)
    elif ticker=="USDT":
        r=p(106); d.ellipse((cx-r,cy-r,cx+r,cy+r),fill=(0,153,129,255))
        f=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",p(155)); bb=d.textbbox((0,0),"T",font=f)
        d.text((cx-(bb[2]-bb[0])//2,cy-(bb[3]-bb[1])//2-p(8)),"T",font=f,fill=white)
        d.ellipse((p(1080),p(447),p(1250),p(478)),outline=white,width=p(7))
    elif ticker=="DCR":
        blue=(23,116,214,255); teal=(0,171,151,255)
        d.line([(p(1080),p(385)),(p(1200),p(385)),(p(1250),p(435)),(p(1200),p(485)),(p(1080),p(485))],fill=blue,width=p(25),joint="curve")
        d.line([(p(1250),p(525)),(p(1130),p(525)),(p(1080),p(475)),(p(1130),p(425)),(p(1250),p(425))],fill=teal,width=p(25),joint="curve")
    elif ticker=="LTC":
        r=p(104); d.ellipse((cx-r,cy-r,cx+r,cy+r),fill=(52,93,157,255))
        f=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",p(145)); bb=d.textbbox((0,0),"Ł",font=f)
        d.text((cx-(bb[2]-bb[0])//2,cy-(bb[3]-bb[1])//2-p(5)),"Ł",font=f,fill=white)
    else:
        raise ValueError("Unknown Why Swap icon: "+ticker)
    layer=layer.resize((1536,1024),Image.Resampling.LANCZOS)
    return Image.alpha_composite(img.convert("RGBA"),layer).convert("RGB")


def render_variant(master_path: str|Path, ticker: str, descriptor: str) -> bytes:
    img=Image.open(master_path).convert("RGB")
    if img.size!=ARTWORK_SIZE:
        raise ValueError("Master must be 1536x1024")
    img=_clean_coin_mark(img)
    img=_inpaint_mask(img,(65,350,610,500),lambda c:(c[:,:,0]>175)&(c[:,:,1]>65)&(c[:,:,2]<100),dilation=9,radius=9)
    img=_inpaint_mask(img,(65,155,650,215),lambda c:(c.min(axis=2)>160)&((c.max(axis=2)-c.min(axis=2))<90),dilation=5,radius=7)
    d=ImageDraw.Draw(img); f=ImageFont.truetype(FONT_SEMI,22); x=82; y=173
    for ch in descriptor.upper():
        d.text((x,y),ch,font=f,fill=(238,238,238)); x+=d.textlength(ch,font=f)+4.4
    size=168; font=ImageFont.truetype(FONT_BLACK,size)
    while d.textbbox((0,0),ticker,font=font)[2]>620 and size>120:
        size-=2; font=ImageFont.truetype(FONT_BLACK,size)
    d.text((80,321),ticker,font=font,fill=ORANGE)
    img=_draw_icon(img,ticker)
    buf=io.BytesIO(); img.save(buf,"PNG",optimize=True)
    return buf.getvalue()
