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
                with Image.open(root/(DAY+".png")) as im: self.assertEqual(im.size,(1536,1024)); im.verify()
            finally: os.chdir(prev)
    def test_series_real_image_all_coins_and_captions(self):
        with tempfile.TemporaryDirectory() as tmp:
            for i in range(12):
                p=Path(tmp)/(DAY+"-"+why.coin_key(i)+".png")
                why.draw(i,p)
                png=p.read_bytes()
                meta={"status":"VALIDATED","date_sast":DAY,"coin_key":why.coin_key(i),"caption":why.caption(i),"image":{"filename":p.name,"sha256":hashlib.sha256(png).hexdigest()}}
                why.checked_asset(meta,png,i,DAY)
                self.assertIn("We provide No-KYC options",why.caption(i))
            self.assertEqual(len(set(why.caption(i).split("\n\n")[1] for i in range(12))),12)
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
            why.check_feed({"data":[{"id":"108130358772133_1","created_time":NOW.isoformat(),"message":"Why swap Solana?"}]},DAY)
        with self.assertRaises(why.Block):
            why.publish(Path("unused"),NOW,COMMIT,True,env={})

if __name__=="__main__": unittest.main()
