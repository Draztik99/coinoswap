"""Rebuild unpublished Why Swap PNGs from pinned local assets, never the network.
Published assets and receipts are immutable. Run only on a review branch.
"""
from pathlib import Path
import hashlib, io, json
from PIL import Image
from build_why_swap_v2 import ASSETS, ROOT, OUT, LOGO, render, png

def sha(b): return hashlib.sha256(b).hexdigest()
def main():
    reg_path=ROOT/"approved-artwork.json"
    registry=json.loads(reg_path.read_text(encoding="utf-8"))
    logo_bytes=(ROOT/LOGO).read_bytes()
    assert sha(logo_bytes)==registry["logo"]["sha256"]
    source_bytes=(ROOT/"06-TON.png").read_bytes()
    assert sha(source_bytes)==registry["artwork"]["06-TON"]["reference_sha256"]
    source=Image.open(io.BytesIO(source_bytes));logo=Image.open(io.BytesIO(logo_bytes))
    published=ROOT.parent/"facebook-publications"
    corrections=ROOT/"typography-corrections"
    corrections.mkdir(exist_ok=True)
    count=0
    for key,name,_,descriptor in ASSETS:
        entry=registry["artwork"][key]
        icon_bytes=(OUT/(key+"-logo.png")).read_bytes()
        assert sha(icon_bytes)==entry["asset_logo_sha256"], key
        icon=Image.open(io.BytesIO(icon_bytes));icon.load()
        corrected=png(render(source,logo,icon,name,descriptor))
        assert Image.open(io.BytesIO(corrected)).size==(1920,1080)
        if (published/(key+".json")).exists():
            # Never rewrite historical published artwork or approval hashes.
            (corrections/(key+"-bold.png")).write_bytes(corrected)
            continue
        (OUT/(key+".png")).write_bytes(corrected)
        entry["sha256"]=sha(corrected)
        entry["typography"]={"font":"Lato-Black","headline_stroke_px":5,"review":"PENDING_VISUAL_REVIEW"}
        entry["visual_review"]="CANDIDATE"
        count+=1
    reg_path.write_text(json.dumps(registry,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print("Updated",count,"unpublished candidate artworks; publication blocked until visual review. Published artwork untouched.")
if __name__=="__main__":main()
