"""Executable integration tests with real rendering and mocked providers. NO POST."""
import hashlib, json, os, sys, tempfile, unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch, Mock
from zoneinfo import ZoneInfo
from PIL import Image

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/"social-publisher"),str(ROOT/"social-publisher/live"),str(ROOT/"daily-rates"),str(ROOT/"social-publisher/live/tests")]
import why_swap as why
import prepare_rates as rates
from asset_reader import validate_asset_pair
from test_facebook_once import FakeMeta, SECRET, COMMIT
from facebook_once import published_posts_date_scoped_url

SAST=ZoneInfo("Africa/Johannesburg")
NOW=datetime(2026,12,1,13,26,tzinfo=SAST)
DAY="2026-12-01"

class Pipeline(unittest.TestCase):
    def test_real_rates_image_and_manifest_pass_publisher_validation(self):
        class Frozen(datetime):
            @classmethod
            def now(cls,tz=None):
                return NOW if tz else NOW.replace(tzinfo=None)
        quotes={s:{"usd":p,"updated_sast":NOW.isoformat(),"age_seconds":0} for s,p in [("BTC",59579.68),("ETH",1660.46),("XMR",388.99)]}
        with tempfile.TemporaryDirectory() as tmp:
            prev=os.getcwd()
            try:
                os.chdir(tmp)
                with patch.object(rates,"datetime",Frozen),patch.object(rates,"cmc",return_value=quotes),patch.object(rates,"kraken",return_value=quotes),patch.dict(os.environ,{"CMC_API_KEY":"offline","EMERGENCY_RATES":"false","COINOSWAP_RATES_RECOVERY":"false"}):
                    rates.main()
                root=Path("docs/daily-rates")
                raw=(root/(DAY+".json")).read_bytes()
                png=(root/(DAY+".png")).read_bytes()
                obj=json.loads(raw)
                self.assertEqual(obj["target_sast"],"2026-12-01T13:30:00+02:00")
                self.assertTrue(obj["experiment"]["eligible"])
                asset=validate_asset_pair(raw,png,now=NOW+timedelta(minutes=4))
                self.assertEqual(asset.image_sha256,hashlib.sha256(png).hexdigest())
                with Image.open(root/(DAY+".png")) as im: self.assertEqual(im.size,(1920,1080)); im.verify()
            finally: os.chdir(prev)
    def fixture_brand(self,root):
        # Synthetic fixtures ONLY. Never install these in the production registry.
        brand=root/"brand"
        brand.mkdir()
        def make(name,color):
            p=brand/name
            Image.new("RGB",why.ARTWORK_SIZE,color).save(p,"PNG")
            return hashlib.sha256(p.read_bytes()).hexdigest()
        master=make("master.png",(1,2,3))
        logo_path=brand/why.LOGO_FILENAME
        logo_path.parent.mkdir(parents=True,exist_ok=True)
        Image.new("RGBA",why.LOGO_SIZE,(0,0,0,0)).save(logo_path,"PNG")
        logo_sha=hashlib.sha256(logo_path.read_bytes()).hexdigest()
        entries={}
        for i in range(len(why.QUEUE)):
            key=why.coin_key(i)
            entries[key]={"sha256":make(key+".png",(10+i,20,30)),
                          "master_sha256":master,"logo_sha256":logo_sha,
                          "visual_review":"APPROVED"}
        reference=brand/"06-TON.png"
        reference_sha=hashlib.sha256(reference.read_bytes()).hexdigest()
        (brand/"v2").mkdir()
        for i in range(5,len(why.QUEUE)):
            key=why.coin_key(i)
            target=brand/"v2"/(key+".png")
            Image.new("RGB",why.FULL_NAME_SIZE,(30+i,30,40)).save(target,"PNG")
            icon=brand/"v2"/(key+"-logo.png")
            Image.new("RGBA",(64,64),(i,12,30,255)).save(icon,"PNG")
            entries[key].update(sha256=hashlib.sha256(target.read_bytes()).hexdigest(),format="full_name_v2",name=why.QUEUE[i][1],width=1920,height=1080,asset_logo_sha256=hashlib.sha256(icon.read_bytes()).hexdigest(),reference_sha256=reference_sha)
        (brand/"approved-artwork.json").write_text(json.dumps({
            "schema":1,"status":"APPROVED",
            "logo":{"filename":why.LOGO_FILENAME,"variant":"horizontal_white",
                    "background":"dark","sha256":logo_sha},
            "master":{"sha256":master,"visual_review":"APPROVED"},"artwork":entries
        }))
    def test_series_exact_approved_image_and_captions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.fixture_brand(root)
            for i in range(len(why.QUEUE)):
                png,brand=why.approved_artwork(root,i)
                meta={"status":"VALIDATED","date_sast":DAY,"coin_key":why.coin_key(i),
                      "caption":why.caption(i,DAY),"caption_format_version":why.CAPTION_FORMAT_VERSION,"brand":brand,
                      "image":{"filename":DAY+"-"+why.coin_key(i)+".png","sha256":hashlib.sha256(png).hexdigest(),
                               "width":(why.FULL_NAME_SIZE if i>=5 else why.ARTWORK_SIZE)[0],"height":(why.FULL_NAME_SIZE if i>=5 else why.ARTWORK_SIZE)[1]}}
                why.checked_asset(meta,png,i,DAY,root=root)
                with self.assertRaises(why.Block):
                    why.checked_asset(meta,png+b"x",i,DAY,root=root)
                self.assertEqual(why.caption(i).count("✅ "),4)
                self.assertNotIn("depending on",why.caption(i))
                for version in (1,2,3):
                    historical=dict(meta,caption_format_version=version,caption=why._v3_caption(i,DAY) if version==3 else why._historical_caption(i,DAY if version==2 else None))
                    why.checked_asset(historical,png,i,DAY,root=root)
            self.assertEqual(len(set(why.caption(i).split("\n\n")[1] for i in range(len(why.QUEUE)))),len(why.QUEUE))
    def test_extended_series_preserves_existing_order_and_unique_keys(self):
        self.assertEqual([row[0] for row in why.QUEUE],
                         ["SOL","TAO","LYX","ZEC","XLM","GRAM","DGB","KAS","BDX","TRX","USDC","USDT","DCR","LTC","ARRR","ALGO","DOGE","NEAR","CC"])
        self.assertEqual(why.coin_key(5),"06-TON")
        self.assertIn("Gram ($GRAM)",why.caption(5))
        self.assertIn("Formerly Toncoin (TON)",why.caption(5))
        self.assertEqual(why.coin_key(12),"13-DCR")
        self.assertEqual(why.coin_key(13),"14-LTC")
        self.assertEqual(len(set(why.coin_key(i) for i in range(len(why.QUEUE)))),len(why.QUEUE))
    def test_missing_master_holds_before_asset_or_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with self.assertRaises(why.Block): why.prepare(root,NOW)
            self.assertFalse((root/"assets").exists())
            meta=Mock()
            ledger=Mock()
            fetch=Mock()
            env={"GITHUB_REF":"refs/heads/main","GITHUB_REPOSITORY":"Draztik99/coinoswap","WHY_SWAP_APPROVAL":why.APPROVAL,"COINOSWAP_METRICOOL_FB_DISABLED":"confirmed","COINOSWAP_FB_PAGE_ACCESS_TOKEN":SECRET}
            with self.assertRaises(why.Block):
                why.publish(root,NOW,COMMIT,True,env=env,opener=meta,reservation=ledger,fetch=fetch)
            meta.open.assert_not_called()
            ledger._reserve_tag.assert_not_called()
            fetch.assert_not_called()
    def test_wrong_coin_and_tampered_master_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.fixture_brand(root)
            brand=root/"brand"
            (brand/"02-TAO.png").write_bytes((brand/"01-SOL.png").read_bytes())
            with self.assertRaises(why.Block): why.approved_artwork(root,1)
            (brand/"master.png").write_bytes(b"invalid")
            with self.assertRaises(why.Block): why.approved_artwork(root,0)
    def test_wrong_logo_variant_or_tampered_logo_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.fixture_brand(root)
            registry=root/"brand"/"approved-artwork.json"
            data=json.loads(registry.read_text())
            data["logo"]["variant"]="horizontal_black"
            registry.write_text(json.dumps(data))
            with self.assertRaises(why.Block): why.approved_artwork(root,1)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.fixture_brand(root)
            logo=root/"brand"/why.LOGO_FILENAME
            logo.write_bytes(b"tampered")
            with self.assertRaises(why.Block): why.approved_artwork(root,1)
    def test_production_registry_is_fail_closed_until_real_artwork_is_installed(self):
        root=ROOT/"docs"/"why-swap"
        registry=json.loads((root/"brand"/"approved-artwork.json").read_text())
        if registry.get("status")=="HOLD":
            self.assertIsNone(registry.get("master"))
            self.assertEqual(registry.get("artwork"),{})
            with self.assertRaises(why.Block): why.approved_artwork(root,1)
        else:
            self.assertEqual(registry.get("status"),"APPROVED")
            expected=[why.coin_key(i) for i in range(1,len(why.QUEUE))]
            pending=registry.get("pending_artwork",{})
            self.assertFalse(set(pending)&set(registry.get("artwork",{})))
            self.assertEqual(set(expected),set(registry.get("artwork",{}))|set(pending))
            self.assertFalse(pending,"Production must have every queued artwork")
            self.assertTrue(all(registry["artwork"][why.coin_key(i)].get("format")=="full_name_v2" for i in range(5,len(why.QUEUE))))
            rendered_hashes=set()
            for index,key in enumerate(expected,start=1):
                if key in pending:
                    self.assertEqual(pending[key],why.QUEUE[index][1])
                    with self.assertRaises(why.Block): why.approved_artwork(root,index)
                    continue
                png,brand=why.approved_artwork(root,index)
                self.assertEqual(hashlib.sha256(png).hexdigest(),registry["artwork"][key]["sha256"])
                self.assertNotIn(registry["artwork"][key]["sha256"],rendered_hashes)
                rendered_hashes.add(registry["artwork"][key]["sha256"])
                with Image.open(__import__("io").BytesIO(png)) as im:
                    self.assertEqual(im.size,why.FULL_NAME_SIZE if index>=5 else why.ARTWORK_SIZE)
                    self.assertEqual(im.format,"PNG")
                    # Clear space after the official wordmark must stay dark.
                    # This catches the pale duplicate p edge in the old master.
                    clear_space = Image.open(__import__("io").BytesIO(png)).convert("RGB").crop((454, 785, 465, 825))
                    if index<5:self.assertLess(max(clear_space.tobytes()), 64)
                    im.verify()
    def test_series_mocked_transport_and_persistent_queue(self):
        class Meta(FakeMeta):
            def open(self,req,timeout):
                if req.full_url==published_posts_date_scoped_url(DAY):
                    self.requests.append((req,timeout))
                    from test_facebook_once import Reply
                    return Reply({"data":[]})
                return super().open(req,timeout)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.fixture_brand(root)
            data=why.prepare(root,NOW)
            png=(root/"assets"/data["image"]["filename"]).read_bytes()
            meta=Meta()
            ledger=Mock()
            ledger._reserve_tag.side_effect=lambda tag,**kwargs:tag
            env={"GITHUB_REF":"refs/heads/main","GITHUB_REPOSITORY":"Draztik99/coinoswap","WHY_SWAP_APPROVAL":why.APPROVAL,"COINOSWAP_METRICOOL_FB_DISABLED":"confirmed","COINOSWAP_FB_PAGE_ACCESS_TOKEN":SECRET,"GITHUB_RUN_ID":"123456"}
            fetch=lambda url,limit:json.dumps(data).encode() if url.endswith(".json") else png
            receipt=why.publish(root,NOW,COMMIT,True,env=env,opener=meta,reservation=ledger,fetch=fetch,clock=lambda:NOW)
            self.assertEqual(receipt["status"],"PUBLISHED")
            self.assertEqual(why.next_coin(root,DAY),None)
            self.assertEqual(why.next_coin(root,"2026-12-02"),1)
            self.assertEqual(sum(r.get_method()=="POST" for r,_ in meta.requests),1)
            with self.assertRaises(why.Block):
                why.publish(root,NOW,COMMIT,True,env=env,opener=meta,reservation=ledger,fetch=fetch,clock=lambda:NOW)
            self.assertEqual(sum(r.get_method()=="POST" for r,_ in meta.requests),1)
    def test_same_day_feed_duplicate_and_unapproved_send_block(self):
        with self.assertRaises(why.Block):
            why.check_feed({"data":[{"id":"1585634904622925_1","created_time":NOW.isoformat(),"message":"Why swap Solana?"}]},DAY)
        with self.assertRaises(why.Block):
            why.publish(Path("unused"),NOW,COMMIT,True,env={})

if __name__=="__main__": unittest.main()
