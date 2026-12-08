"""Mock-only integration tests for Meta read-only analytics collection."""
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from facebook_collector import collect, CollectorUnavailable, PAGE_ID, GRAPH_ME_URL, snapshot_filename, website_only_message, link_click_count, read_link_clicks

NOW=datetime.fromisoformat("2026-11-25T18:30:00+02:00")
PID=PAGE_ID+"_1137307232527711"
SECRET="EAAG_FAKE_ONLY"
RECEIPT={"platform":"facebook","status":"PUBLISHED","verification":"META_PAGE_PHOTO_READBACK",
         "date_sast":"2026-11-24","page_id":PAGE_ID,"provider_post_id":PID,
         "published_at_sast":"2026-11-24T19:19:05+02:00",
         "public_url":"https://www.facebook.com/photo.php?fbid=1137307215861046"}


class Response:
    status=200
    def __init__(self, x):self.bytes=json.dumps(x).encode()
    def __enter__(self):return self
    def __exit__(self,*_):return False
    def read(self,n):return self.bytes[:n]


class FakeGraph:
    def __init__(self, *, deny_insights=False, wrong_owner=False, reject_post=False):
        self.requests=[]
        self.deny_insights=deny_insights
        self.wrong_owner=wrong_owner
        self.reject_post=reject_post
    def open(self, req, timeout):
        self.requests.append(req)
        if req.get_method()!="GET":raise AssertionError("No POST permitted")
        if req.full_url==GRAPH_ME_URL:return Response({"id":PAGE_ID,"name":"Coinoswap"})
        if "/insights?" in req.full_url:
            if self.deny_insights:raise HTTPError(req.full_url,403,"no permission",{},None)
            from urllib.parse import parse_qs, urlsplit
            metric=parse_qs(urlsplit(req.full_url).query)["metric"][0]
            return Response({"data":[{"name":metric,"values":[{"value":15 if metric == "post_total_media_view_unique" else 37}]}]})
        if self.reject_post:raise HTTPError(req.full_url,403,"invalid",{},None)
        return Response({"id":PID,"from":{"id":"999" if self.wrong_owner else PAGE_ID},
                         "reactions":{"summary":{"total_count":6}},
                         "comments":{"summary":{"total_count":0}},
                         "shares":{"count":2}})


class FacebookCollectorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/"receipts"
        self.out=Path(self.tmp.name)/"snapshots"
        self.root.mkdir()
        (self.root/"2026-11-24.json").write_text(json.dumps(RECEIPT))

    def test_website_only_destination_and_breakdown(self):
        self.assertTrue(website_only_message("Swap now https://www.coinoswap.com/"))
        self.assertTrue(website_only_message("Compare offers 👉 coinoswap.com"))
        for value in ("https://coinoswap.com.evil.com/", "https://coinoswap.com/ https://x.com/CoinoSwap/status/123", "No link", "http://coinoswap.com/"):
            self.assertFalse(website_only_message(value))
        def data(v):
            return {"data":[{"name":"post_clicks_by_type","period":"lifetime","values":[{"value":v}]}]}
        self.assertEqual(link_click_count(data({"link clicks":0,"photo view":90})),0)
        self.assertEqual(link_click_count(data({"link clicks":7,"other clicks":99})),7)
        self.assertIsNone(link_click_count(data({"other clicks":10})))
        self.assertIsNone(link_click_count(data({"link clicks":True})))
    def test_empty_breakdown_requires_independent_explicit_zero_total(self):
        class ClickGraph(FakeGraph):
            def __init__(self,breakdown,total,period="lifetime"):
                super().__init__()
                self.breakdown=breakdown
                self.total=total
                self.period=period
            def open(self,req,timeout):
                self.requests.append(req)
                if "/insights/post_clicks?" in req.full_url:
                    return Response({"data":[{"name":"post_clicks","period":self.period,"values":[{"value":self.total}]}]})
                return Response({"data":[{"name":"post_clicks_by_type","period":"lifetime","values":[{"value":self.breakdown}]}]})
        post={"id":PID,"from":{"id":PAGE_ID},"message":"https://www.coinoswap.com/"}
        graph=ClickGraph({},0)
        self.assertEqual(read_link_clicks(graph,post,RECEIPT,SECRET),(0,"verified_zero_total_post_clicks"))
        self.assertEqual(len(graph.requests),2)
        self.assertTrue(all(req.get_method()=="GET" for req in graph.requests))
        for total in (1,12,None,False,"0"):
            self.assertIsNone(read_link_clicks(ClickGraph({},total),post,RECEIPT,SECRET)[0])
        self.assertIsNone(read_link_clicks(ClickGraph({},0,"day"),post,RECEIPT,SECRET)[0])
        for breakdown in (None,[],{"other clicks":2},{"link clicks":False}):
            graph=ClickGraph(breakdown,0)
            self.assertIsNone(read_link_clicks(graph,post,RECEIPT,SECRET)[0])
            self.assertEqual(len(graph.requests),1)
        graph=ClickGraph({},0)
        self.assertIsNone(read_link_clicks(graph,{**post,"message":"https://coinOSwap.com/ https://example.com"},RECEIPT,SECRET)[0])
        self.assertEqual(graph.requests,[])
        graph=ClickGraph({"link clicks":4},0)
        self.assertEqual(read_link_clicks(graph,post,RECEIPT,SECRET),(4,"available"))
        self.assertEqual(len(graph.requests),1)
    def test_real_collection_uses_explicit_link_breakdown(self):
        class LinkGraph(FakeGraph):
            def open(self,req,timeout):
                if 'metric=post_clicks_by_type' in req.full_url:
                    self.requests.append(req)
                    return Response({"data":[{"name":"post_clicks_by_type","period":"lifetime","values":[{"value":{"link clicks":3,"other clicks":50}}]}]})
                if 'message' in req.full_url and '/'+PID+'?' in req.full_url:
                    self.requests.append(req)
                    return Response({"id":PID,"from":{"id":PAGE_ID},"message":"Swap now at coinoswap.com"})
                return super().open(req,timeout)
        result=collect(token=SECRET,now=NOW,root=self.root,output=self.out,opener=LinkGraph())
        snap=json.loads(next(self.out.glob("**/*.json")).read_text())
        self.assertEqual(result["snapshots_created"],1)
        self.assertEqual(snap["metrics"]["link_clicks"],3)
        self.assertEqual(snap["metric_availability"]["link_clicks"],"available")
    def test_first_snapshot_uses_real_graph_gets_and_is_immutable(self):
        mock=FakeGraph()
        r=collect(token=SECRET,now=NOW,root=self.root,output=self.out,opener=mock)
        self.assertEqual(r["snapshots_created"],1)
        saved=json.loads((self.out/"2026-11-24"/"2026-11-25-evening-audience.json").read_text())
        self.assertEqual(saved["metrics"]["views"],37)
        self.assertEqual(saved["metrics"]["unique_viewers"],15)
        self.assertEqual(saved["metrics"]["comments"],0)
        self.assertEqual(saved["metrics"]["interactions"],8)
        self.assertIsNone(saved["metrics"]["reach"])
        self.assertTrue(all(x.get_method()=="GET" for x in mock.requests))
        self.assertNotIn(SECRET,json.dumps(saved))
        r2=collect(token=SECRET,now=NOW,root=self.root,output=self.out,opener=mock)
        self.assertEqual(r2["snapshots_created"],0)

    def test_early_and_evening_are_separate_immutable_observations(self):
        earlier=datetime.fromisoformat("2026-11-25T16:05:00+02:00")
        later=datetime.fromisoformat("2026-11-25T19:05:00+02:00")
        self.assertEqual(snapshot_filename(earlier),"2026-11-25-early-audience.json")
        self.assertEqual(snapshot_filename(later),"2026-11-25-evening-audience.json")
        meta=FakeGraph()
        first=collect(token=SECRET,now=earlier,root=self.root,output=self.out,opener=meta)
        self.assertEqual(first["snapshots_created"],1)
        early=self.out/"2026-11-24"/"2026-11-25-early-audience.json"
        self.assertTrue(early.is_file())
        calls=len(meta.requests)
        again=collect(token=SECRET,now=datetime.fromisoformat(
            "2026-11-25T16:15:00+02:00"),root=self.root,output=self.out,opener=meta)
        self.assertEqual(again["snapshots_created"],0)
        self.assertEqual(again["snapshots_already_present"],1)
        self.assertEqual(len(meta.requests),calls+1)
        evening=collect(token=SECRET,now=later,root=self.root,output=self.out,opener=meta)
        self.assertEqual(evening["snapshots_created"],1)
        late=self.out/"2026-11-24"/"2026-11-25-evening-audience.json"
        self.assertTrue(late.is_file())
        self.assertNotEqual(json.loads(early.read_text())["collected_at_sast"],
                            json.loads(late.read_text())["collected_at_sast"])
        self.assertEqual(len(list((self.out/"2026-11-24").glob("*.json"))),2)

    def test_coverage_counts_distinguish_eligible_and_already_collected(self):
        graph=FakeGraph()
        first=collect(token=SECRET,now=NOW,root=self.root,output=self.out,opener=graph)
        self.assertEqual(first["posts_eligible"],1)
        self.assertEqual(first["snapshots_created"],1)
        self.assertEqual(first["snapshots_already_present"],0)
        self.assertEqual(first["receipts_outside_collection_window"],0)
        self.assertEqual(first["collection_window_days"],32)
        calls=len(graph.requests)
        second=collect(token=SECRET,now=NOW,root=self.root,output=self.out,opener=graph)
        self.assertEqual(second["posts_eligible"],1)
        self.assertEqual(second["snapshots_created"],0)
        self.assertEqual(second["snapshots_already_present"],1)
        # Repeated runs only check token identity; do not re-fetch same-day post metrics.
        self.assertEqual(len(graph.requests),calls+1)

    def test_old_receipts_are_excluded_and_counted_without_api_requests(self):
        dated="2026-10-01"
        old={**RECEIPT,"date_sast":dated,"published_at_sast":dated+"T19:19:05+02:00"}
        (self.root/"2026-11-24.json").unlink()
        (self.root/(dated+".json")).write_text(json.dumps(old))
        graph=FakeGraph()
        result=collect(token=SECRET,now=NOW,root=self.root,output=self.out,opener=graph)
        self.assertEqual(result["posts_eligible"],0)
        self.assertEqual(result["snapshots_created"],0)
        self.assertEqual(result["receipts_outside_collection_window"],1)
        self.assertEqual(len(graph.requests),1)

    def test_explicit_engagement_edges_recover_counts(self):
        class EdgeGraph(FakeGraph):
            def open(self, req, timeout):
                from urllib.parse import urlsplit, parse_qs
                path=urlsplit(req.full_url).path
                if path.endswith("/reactions") or path.endswith("/comments"):
                    self.requests.append(req)
                    self.assert_get(req)
                    self_query=parse_qs(urlsplit(req.full_url).query)
                    if self_query.get("limit") != ["0"]:
                        raise AssertionError("aggregate counts only")
                    return Response({"data":[],"summary":{"total_count":5 if path.endswith("/reactions") else 0}})
                if req.full_url != GRAPH_ME_URL and "/insights?" not in req.full_url:
                    self.requests.append(req)
                    return Response({"id":PID,"from":{"id":PAGE_ID},"shares":{"count":1}})
                return super().open(req,timeout)
            def assert_get(self,req):
                if req.get_method() != "GET":
                    raise AssertionError("no post")
        result=collect(token=SECRET,now=NOW,root=self.root,output=self.out,opener=EdgeGraph())
        self.assertEqual(result["snapshots_created"],1)
        snap=json.loads(next(self.out.glob("**/*.json")).read_text())
        self.assertEqual(snap["metrics"]["reactions"],5)
        self.assertEqual(snap["metrics"]["comments"],0)
        self.assertEqual(snap["metrics"]["interactions"],6)
        self.assertEqual(snap["metric_availability"]["reactions"],"available")

    def test_reaction_breakdown_is_explicit_and_bounded(self):
        from facebook_collector import reaction_breakdown
        def data(value):
            return {"data":[{"name":"post_reactions_by_type_total","period":"lifetime","values":[{"value":value}]}]}
        self.assertEqual(reaction_breakdown(data({"like":2,"love":3})),5)
        self.assertEqual(reaction_breakdown(data({"like":0})),0)
        for invalid in ({},{"like":True},{"like":-1},{"unrelated":8},12):
            self.assertIsNone(reaction_breakdown(data(invalid)))
        class BreakdownGraph(FakeGraph):
            def open(self,req,timeout):
                if "metric=post_reactions_by_type_total" in req.full_url:
                    self.requests.append(req)
                    return Response(data({"like":2,"love":3}))
                if req.full_url!=GRAPH_ME_URL and "/insights?" not in req.full_url:
                    self.requests.append(req)
                    return Response({"id":PID,"from":{"id":PAGE_ID}})
                return super().open(req,timeout)
        collect(token=SECRET,now=NOW,root=self.root,output=self.out,opener=BreakdownGraph())
        snap=json.loads(next(self.out.glob("**/*.json")).read_text())
        self.assertEqual(snap["metrics"]["reactions"],5)
        self.assertIsNone(snap["metrics"]["comments"])
    def test_denied_optional_insights_is_na_not_zero(self):
        x=collect(token=SECRET,now=NOW,root=self.root,output=self.out,
                  opener=FakeGraph(deny_insights=True))
        saved=json.loads((self.out/"2026-11-24"/"2026-11-25-evening-audience.json").read_text())
        self.assertIsNone(saved["metrics"]["views"])
        self.assertEqual(x["snapshots_created"],1)

    def test_unsupported_unique_metric_preserves_views_and_history(self):
        class ViewsOnly(FakeGraph):
            def open(self, req, timeout):
                if "post_total_media_view_unique" in req.full_url:
                    self.requests.append(req)
                    raise HTTPError(req.full_url,400,"unsupported",{},None)
                return super().open(req,timeout)
        old=self.out/"2026-11-24/2026-11-25-evening.json"
        old.parent.mkdir(parents=True)
        old.write_text('{"historical":"unchanged"}')
        collect(token=SECRET,now=NOW,root=self.root,output=self.out,opener=ViewsOnly())
        snap=json.loads((old.parent/"2026-11-25-evening-audience.json").read_text())
        self.assertEqual(snap["metrics"]["views"],37)
        self.assertIsNone(snap["metrics"]["unique_viewers"])
        self.assertEqual(snap["metric_availability"]["unique_viewers"],"http_400")
        self.assertEqual(old.read_text(),'{"historical":"unchanged"}')

    def test_wrong_page_or_unavailable_post_fails_without_snapshot(self):
        for kwargs in ({"wrong_owner":True},{"reject_post":True}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(CollectorUnavailable):
                    collect(token=SECRET,now=NOW,root=self.root,output=self.out,
                            opener=FakeGraph(**kwargs))
                self.assertFalse(list(self.out.glob("**/*.json")))


    def test_photo_readback_fallback_preserves_unavailable_metrics(self):
        from urllib.parse import parse_qs, urlsplit
        PHOTO = "1137307215861046"
        class PhotoOnlyGraph(FakeGraph):
            def open(self, req, timeout):
                if req.full_url == GRAPH_ME_URL:
                    return super().open(req, timeout)
                self.requests.append(req)
                if req.get_method() != "GET":
                    raise AssertionError("No POST in analytics")
                if "/"+PID+"?" in req.full_url:
                    raise HTTPError(req.full_url, 400, "post not accessible", {}, None)
                if any("/"+target+"/"+edge+"?" in req.full_url for target in (PHOTO,PID) for edge in ("reactions","comments")):
                    raise HTTPError(req.full_url, 403, "engagement count unavailable", {}, None)
                if "/"+PHOTO+"/insights?" in req.full_url or ("/"+PID+"/insights?" in req.full_url and "metric=post_reactions_by_type_total" in req.full_url):
                    raise HTTPError(req.full_url, 403, "metric unsupported", {}, None)
                if "/"+PHOTO+"?" in req.full_url:
                    fields = parse_qs(urlsplit(req.full_url).query).get("fields", [""])[0]
                    if "page_story_id" in fields:
                        return Response({"id":PHOTO,"page_story_id":PID,
                            "from":{"id":PAGE_ID},
                            "link":"https://www.facebook.com/photo.php?fbid="+PHOTO})
                    raise HTTPError(req.full_url, 403, "counts unavailable", {}, None)
                raise AssertionError("unapproved GET")
        graph=PhotoOnlyGraph()
        result=collect(token=SECRET,now=NOW,root=self.root,output=self.out,opener=graph)
        self.assertEqual(result["snapshots_created"],1)
        snapshot=json.loads((self.out/"2026-11-24"/"2026-11-25-evening-audience.json").read_text())
        self.assertEqual(snapshot["source"],"Meta Graph API v27.0 verified photo readback")
        self.assertIsNone(snapshot["metrics"]["comments"])
        self.assertIsNone(snapshot["metrics"]["views"])
        self.assertIsNone(snapshot["metrics"]["interactions"])
        self.assertTrue(all(r.get_method()=="GET" for r in graph.requests))

    def test_verified_photo_alternate_counts_and_viewer_discrepancy(self):
        PHOTO="1137307215861046"
        class AlternateGraph(FakeGraph):
            def open(self,req,timeout):
                from urllib.parse import parse_qs,urlsplit
                if req.full_url==GRAPH_ME_URL:return super().open(req,timeout)
                self.requests.append(req)
                self.assert_get(req)
                path=urlsplit(req.full_url).path
                if path.endswith("/"+PHOTO):
                    return Response({"id":PHOTO,"page_story_id":PID,"from":{"id":PAGE_ID},"link":"https://www.facebook.com/photo.php?fbid="+PHOTO})
                if path.endswith("/"+PHOTO+"/reactions"):return Response({"summary":{"total_count":3}})
                if path.endswith("/"+PHOTO+"/comments"):return Response({"summary":{"total_count":0}})
                if path.endswith("/insights"):
                    metric=parse_qs(urlsplit(req.full_url).query)["metric"][0]
                    return Response({"data":[{"name":metric,"values":[{"value":0 if metric=="post_total_media_view_unique" else 12}]}]})
                if path.endswith("/"+PID):return Response({"id":PID,"from":{"id":PAGE_ID}})
                raise HTTPError(req.full_url,403,"unavailable",{},None)
            def assert_get(self,req):
                if req.get_method()!="GET":raise AssertionError("No POST")
        collect(token=SECRET,now=NOW,root=self.root,output=self.out,opener=AlternateGraph())
        snap=json.loads(next(self.out.glob("**/*.json")).read_text())
        self.assertEqual(snap["metrics"]["reactions"],3)
        self.assertEqual(snap["metrics"]["comments"],0)
        self.assertEqual(snap["metrics"]["views"],12)
        self.assertEqual(snap["metric_availability"]["unique_viewers"],"provider_zero_with_nonzero_views")

    def test_page_story_recovers_inconsistent_photo_unique_count(self):
        PHOTO="1137307215861046"
        class Recovery(FakeGraph):
            def open(self,req,timeout):
                from urllib.parse import parse_qs,urlsplit
                path=urlsplit(req.full_url).path
                if path.endswith("/"+PHOTO):
                    return Response({"id":PHOTO,"page_story_id":PID,"from":{"id":PAGE_ID},"link":"https://www.facebook.com/photo.php?fbid="+PHOTO})
                if path.endswith("/"+PHOTO+"/reactions") or path.endswith("/"+PHOTO+"/comments"):
                    return Response({"summary":{"total_count":0}})
                if path.endswith("/insights"):
                    metric=parse_qs(urlsplit(req.full_url).query)["metric"][0]
                    value=(7 if "/"+PID+"/insights" in path else 0) if metric=="post_total_media_view_unique" else 12
                    return Response({"data":[{"name":metric,"values":[{"value":value}]}]})
                if path.endswith("/"+PID):raise HTTPError(req.full_url,400,"post inaccessible",{},None)
                return super().open(req,timeout)
        collect(token=SECRET,now=NOW,root=self.root,output=self.out,opener=Recovery())
        snap=json.loads(next(self.out.glob("**/*.json")).read_text())
        self.assertEqual(snap["metrics"]["unique_viewers"],7)
        self.assertEqual(snap["metric_availability"]["unique_viewers"],"verified_page_story_alternate")
    def test_photo_caption_fallback_permits_verified_website_click_count(self):
        PHOTO="1137307215861046"
        class Recovery(FakeGraph):
            def open(self,req,timeout):
                from urllib.parse import parse_qs,urlsplit
                path=urlsplit(req.full_url).path
                if path.endswith("/"+PHOTO):
                    return Response({"id":PHOTO,"page_story_id":PID,"from":{"id":PAGE_ID},"link":"https://www.facebook.com/photo.php?fbid="+PHOTO,"name":"Compare offers https://www.coinoswap.com/"})
                if path.endswith("/"+PHOTO+"/reactions") or path.endswith("/"+PHOTO+"/comments"):
                    return Response({"summary":{"total_count":0}})
                if path.endswith("/insights"):
                    metric=parse_qs(urlsplit(req.full_url).query)["metric"][0]
                    if metric=="post_clicks_by_type":
                        return Response({"data":[{"name":metric,"period":"lifetime","values":[{"value":{"link clicks":3,"other clicks":9}}]}]})
                    return Response({"data":[{"name":metric,"values":[{"value":5}]}]})
                if path.endswith("/"+PID):raise HTTPError(req.full_url,400,"post inaccessible",{},None)
                return super().open(req,timeout)
        collect(token=SECRET,now=NOW,root=self.root,output=self.out,opener=Recovery())
        snap=json.loads(next(self.out.glob("**/*.json")).read_text())
        self.assertEqual(snap["metrics"]["link_clicks"],3)
        self.assertEqual(snap["metric_availability"]["link_clicks"],"available")
    def test_photo_readback_fallback_rejects_wrong_page_story(self):
        PHOTO="1137307215861046"
        class WrongStory(FakeGraph):
            def open(self,req,timeout):
                if req.full_url==GRAPH_ME_URL:
                    return super().open(req,timeout)
                if "/"+PID+"?" in req.full_url:
                    raise HTTPError(req.full_url,400,"post inaccessible",{},None)
                return Response({"id":PHOTO,"page_story_id":"999_11",
                                 "from":{"id":PAGE_ID},
                                 "link":"https://www.facebook.com/photo.php?fbid="+PHOTO})
        with self.assertRaises(CollectorUnavailable):
            collect(token=SECRET,now=NOW,root=self.root,output=self.out,opener=WrongStory())
        self.assertEqual(list(self.out.glob("**/*.json")),[])

    def test_bad_receipt_fails_closed(self):
        p=self.root/"2026-11-24.json"
        p.write_text(json.dumps({**RECEIPT,"page_id":"999"}))
        with self.assertRaises(CollectorUnavailable):
            collect(token=SECRET,now=NOW,root=self.root,output=self.out,opener=FakeGraph())

    def test_no_token_means_no_network(self):
        meta=FakeGraph()
        with self.assertRaises(CollectorUnavailable):
            collect(token="",now=NOW,root=self.root,output=self.out,opener=meta)
        self.assertEqual(meta.requests,[])

    def test_zero_receipts_is_reported_not_fabricated(self):
        (self.root/"2026-11-24.json").unlink()
        r=collect(token=SECRET,now=NOW,root=self.root,output=self.out,opener=FakeGraph())
        self.assertEqual(r["status"],"COLLECTED")
        self.assertEqual(r["snapshots_created"],0)

    def test_three_same_day_series_keep_separate_snapshots(self):
        from urllib.parse import urlsplit
        daily = Path(self.tmp.name)/'docs/daily-rates/facebook-publications'
        daily.mkdir(parents=True)
        (daily/'2026-11-24.json').write_text(json.dumps(RECEIPT))
        for folder, filename, suffix in (
            ('why-swap','01-SOL','112'), ('weekly-gainers','2026-11-24','113'),
        ):
            directory = daily.parent.parent/folder/'facebook-publications'
            directory.mkdir(parents=True)
            receipt = {**RECEIPT, 'provider_post_id':PAGE_ID+'_'+suffix,
                       'public_url':'https://www.facebook.com/photo.php?fbid='+suffix}
            receipt.pop('platform')
            if folder == 'why-swap':
                receipt['coin_key'] = filename
            (directory/(filename+'.json')).write_text(json.dumps(receipt))
        class MultiPostGraph(FakeGraph):
            def open(self, req, timeout):
                if getattr(self, 'unavailable', False) and (PAGE_ID+'_112' in req.full_url or '/112?' in req.full_url):
                    raise HTTPError(req.full_url, 403, 'unavailable fixture', {}, None)
                if req.full_url == GRAPH_ME_URL or '/insights?' in req.full_url:
                    return super().open(req, timeout)
                self.requests.append(req)
                if req.get_method() != 'GET':
                    raise AssertionError('read-only collector')
                pid = urlsplit(req.full_url).path.rsplit('/',1)[-1]
                return Response({'id':pid, 'from':{'id':PAGE_ID}})
        graph = MultiPostGraph()
        graph.unavailable = True
        partial = collect(token=SECRET, now=NOW, root=daily, output=self.out, opener=graph)
        self.assertEqual(partial['status'], 'PARTIAL_COLLECTION')
        self.assertEqual(partial['snapshots_created'], 2)
        self.assertEqual(partial['unavailable_posts'][0]['provider_post_id'], PAGE_ID+'_112')
        graph.unavailable = False
        result = collect(token=SECRET, now=NOW, root=daily, output=self.out, opener=graph)
        self.assertEqual(result['snapshots_created'], 1)
        files = list(self.out.glob('**/*.json'))
        self.assertEqual(len(files), 3)
        snapshots = [json.loads(p.read_text()) for p in files]
        self.assertEqual({p['campaign_key'] for p in snapshots}, {'daily_rates','why_swap','weekly_gainers'})
        self.assertTrue(all(p['source_receipt'].startswith('docs/') for p in snapshots))
        repeated = collect(token=SECRET, now=NOW, root=daily, output=self.out, opener=graph)
        self.assertEqual(repeated['snapshots_created'], 0)
        self.assertEqual(repeated['snapshots_already_present'], 3)


if __name__=="__main__":
    unittest.main()
