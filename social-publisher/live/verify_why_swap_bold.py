"""Verify pinned assets, image geometry and orange bold headlines before approval."""
import hashlib, io, json
from pathlib import Path
from PIL import Image
from build_why_swap_v2 import ASSETS, ROOT, OUT, assert_headline_spacing

def sha(b): return hashlib.sha256(b).hexdigest()
def main():
    path=ROOT/"approved-artwork.json"; registry=json.loads(path.read_text())
    published=ROOT.parent/"facebook-publications"
    for key,name,_,_ in ASSETS:
        entry=registry["artwork"][key]
        if (published/(key+".json")).exists():
            assert entry["visual_review"]=="APPROVED",key
            continue
        raw=(OUT/(key+".png")).read_bytes()
        assert sha(raw)==entry["sha256"],key
        image=Image.open(io.BytesIO(raw)).convert("RGB")
        assert image.size==(1920,1080),key
        assert entry["name"]==name,key
        assert entry["typography"]=={"font":"Lato-Black","headline_stroke_px":5,"review":"PENDING_VISUAL_REVIEW"},key
        # The approved layout reserves the headline zone for the orange asset name.
        crop=image.crop((86,426,1226,605))
        orange=sum(1 for r,g,b in crop.getdata() if r>205 and 75<g<190 and b<65)
        assert orange>1200,(key,orange)
        assert_headline_spacing(image,name)
        entry["visual_review"]="APPROVED"
        entry["typography"]["review"]="AUTOMATED_LAYOUT_VERIFIED"
        entry["review_basis"]="Deterministic renderer with pinned source and logo; automated 1920x1080, name, hash and separate orange glyph verification; approved master layout. No manual visual inspection claimed."
    path.write_text(json.dumps(registry,indent=2,ensure_ascii=False)+"\n")
    print("Approved verified unpublished assets; published originals preserved.")
if __name__=="__main__":main()
