"""Offline dashboard regression tests: no fabricated social or swap data."""
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dashboard import build,render,load_posts
from model import FIELDS,SAST,AnalyticsError

NOW=datetime.fromisoformat("2026-11-25T21:00:00+02:00")

class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.receipts=self.root/"fb"
        self.receipts.mkdir()
        self.snapshots=self.root/"snapshots"
        self.snapshots.mkdir()
        self.out=self.root/"index.html"
        self.receipt={"status":"PUBLISHED","platform":"facebook","verification":"META_PAGE_PHOTO_READBACK",
                      "page_id":"108130358772133","date_sast":"2026-11-24",
                      "provider_post_id":"108130358772133_1137307232527711",
                      "public_url":"https://www.facebook.com/photo.php?fbid=1137307215861046",
                      "published_at_sast":"2026-11-24T19:19:05+02:00"}
        (self.receipts/"2026-11-24.json").write_text(json.dumps(self.receipt))

    def test_verified_post_without_metrics_is_pending(self):
        rows=load_posts(facebook_receipts=self.receipts,snapshots=self.snapshots)
        self.assertEqual(len(rows),1)
        self.assertIsNone(rows[0]["metrics"]["reach"])
        html=render(posts=rows,now=NOW)
        self.assertIn("N/A",html)
        self.assertIn("Verified Facebook posts",html)
        self.assertNotIn("US$ 0.00",html)

    def test_metrics_snapshots_upgrade_without_losing_receipt(self):
        directory=self.snapshots/"facebook"/"2026-11-24"
        directory.mkdir(parents=True)
        latest={"platform":"facebook","provider_post_id":self.receipt["provider_post_id"],
                "date_sast":"2026-11-24",
                "published_at_sast":self.receipt["published_at_sast"],
                "public_url":self.receipt["public_url"],
                "collected_at_sast":"2026-11-25T18:30:00+02:00",
                "metrics":{name:None for name in FIELDS}}
        latest["metrics"]["comments"]=0
        (directory/"2026-11-25.json").write_text(json.dumps(latest))
        summary=build(receipts=self.receipts,snapshots=self.snapshots,output=self.out,now=NOW)
        self.assertEqual(summary["facebook_posts"],1)
        self.assertIn("N/A",self.out.read_text())
        self.assertIn(">0</td>",self.out.read_text())

    def test_dashboard_prefers_evening_over_early_without_losing_history(self):
        directory=self.snapshots/"facebook"/"2026-11-24"
        directory.mkdir(parents=True)
        common={"platform":"facebook","provider_post_id":self.receipt["provider_post_id"],
                "date_sast":"2026-11-24",
                "published_at_sast":self.receipt["published_at_sast"],
                "public_url":self.receipt["public_url"]}
        early={**common,"collected_at_sast":"2026-11-25T16:05:00+02:00",
               "metrics":{name:None for name in FIELDS}}
        evening={**common,"collected_at_sast":"2026-11-25T19:05:00+02:00",
                 "metrics":{name:None for name in FIELDS}}
        early["metrics"]["views"]=1
        evening["metrics"]["views"]=12
        (directory/"2026-11-25-early.json").write_text(json.dumps(early))
        (directory/"2026-11-25-evening.json").write_text(json.dumps(evening))
        posts=load_posts(facebook_receipts=self.receipts,snapshots=self.snapshots)
        self.assertEqual(len(posts),1)
        self.assertEqual(posts[0]["metrics"]["views"],12)
        self.assertEqual(posts[0]["collected_at_sast"],"2026-11-25T19:05:00+02:00")

    def test_reject_metric_record_for_wrong_post(self):
        directory=self.snapshots/"facebook"/"2026-11-24"
        directory.mkdir(parents=True)
        latest={"platform":"facebook","provider_post_id":self.receipt["provider_post_id"],
                "date_sast":"2026-11-23","published_at_sast":self.receipt["published_at_sast"],
                "public_url":self.receipt["public_url"],
                "collected_at_sast":"2026-11-25T18:30:00+02:00","metrics":{name:None for name in FIELDS}}
        (directory/"2026-11-25.json").write_text(json.dumps(latest))
        with self.assertRaises(AnalyticsError):
            load_posts(facebook_receipts=self.receipts,snapshots=self.snapshots)

    def test_untrusted_post_link_is_html_escaped(self):
        row={"platform":"instagram","date_sast":"2026-11-22",
             "published_at_sast":"2026-11-22T12:10:00+02:00",
             "public_url":"https://www.instagram.com/p/x/?a=<script>alert(1)</script>",
             "metrics":{name:None for name in FIELDS},"collected_at_sast":None}
        html=render(posts=[row],now=NOW)
        self.assertNotIn("<script>",html)
        self.assertIn("&lt;script&gt;",html)

    def test_table_has_eighteen_cells_and_separate_metric_sync_from_post_link(self):
        from html.parser import HTMLParser

        class Rows(HTMLParser):
            def __init__(self):
                super().__init__()
                self.in_body = False
                self.cells = []
                self.current_row = None
            def handle_starttag(self, tag, attrs):
                if tag == "tbody":
                    self.in_body = True
                elif self.in_body and tag == "tr":
                    self.current_row = []
                elif self.in_body and tag == "td" and self.current_row is not None:
                    self.current_row.append("")
                elif tag == "a" and self.current_row:
                    self.current_row[-1] += "[source]"
            def handle_endtag(self, tag):
                if tag == "tr" and self.current_row is not None:
                    self.cells.append(self.current_row)
                    self.current_row = None
                elif tag == "tbody":
                    self.in_body = False
            def handle_data(self, data):
                if self.in_body and self.current_row and data.strip():
                    self.current_row[-1] += data

        snapshots_dir = self.snapshots/"facebook"/"2026-11-24"
        snapshots_dir.mkdir(parents=True)
        data = {
            "platform": "facebook",
            "provider_post_id": self.receipt["provider_post_id"],
            "date_sast": "2026-11-24",
            "published_at_sast": self.receipt["published_at_sast"],
            "public_url": self.receipt["public_url"],
            "collected_at_sast": "2026-11-25T18:30:00+02:00",
            "metrics": {name: None for name in FIELDS},
        }
        data["metrics"]["views"] = 2
        (snapshots_dir/"2026-11-25.json").write_text(json.dumps(data))
        rendered = render(posts=load_posts(facebook_receipts=self.receipts,
                                          snapshots=self.snapshots), now=NOW)
        self.assertIn("<th>Metrics sync</th><th>Source</th>", rendered)
        rows = Rows()
        # The X Account Insights ranking table is separate from publication receipts.
        performance = rendered.split('<section id="performance">',1)[1].split('</section>',1)[0]
        rows.feed(performance)
        self.assertEqual(len(rows.cells), 1)
        self.assertEqual(len(rows.cells[0]), 18)
        self.assertEqual(rows.cells[0][5], '2 views')
        self.assertEqual(rows.cells[0][6], '2')
        self.assertEqual(rows.cells[0][7], 'Not supported')
        self.assertIn("2026-11-25 18:30", rows.cells[0][16])
        self.assertNotIn("[source]", rows.cells[0][16])
        self.assertIn("[source]", rows.cells[0][17])
        self.assertIn("View post", rows.cells[0][17])

    def test_dashboard_identifies_stale_observations(self):
        directory=self.snapshots/"facebook"/"2026-11-24"
        directory.mkdir(parents=True)
        record={"platform":"facebook","provider_post_id":self.receipt["provider_post_id"],
                "date_sast":"2026-11-24","published_at_sast":self.receipt["published_at_sast"],
                "public_url":self.receipt["public_url"],
                "collected_at_sast":"2026-11-24T19:54:21+02:00",
                "metrics":{name:None for name in FIELDS}}
        (directory/"2026-11-24.json").write_text(json.dumps(record))
        late=datetime.fromisoformat("2026-11-27T21:00:00+02:00")
        posts=load_posts(facebook_receipts=self.receipts,snapshots=self.snapshots)
        result=render(posts=posts,now=late)
        self.assertIn("STALE",result)
        self.assertIn("Facebook latest metrics:",result)
        self.assertIn("Instagram latest metrics: No metrics collected",result)

    def test_platform_and_confidence_panels_are_visible(self):
        posts=load_posts(facebook_receipts=self.receipts,snapshots=self.snapshots)
        markup=render(posts=posts,now=NOW)
        self.assertIn('id="channels"',markup)
        self.assertIn('id="insights"',markup)
        self.assertIn('id="performance"',markup)
        self.assertIn('id="methodology"',markup)
        self.assertIn('Reporting confidence',markup)
        self.assertIn('1 of 1 posts have usable metric values' if posts[0].get('collected_at_sast') else '0 of 1 posts have usable metric values',markup)
        self.assertIn('A views comparison needs at least two Facebook posts',markup)
        self.assertNotIn('<script>',markup)

    def test_views_chart_excludes_instagram_reach_and_unavailable_facebook_views(self):
        def row(platform,reach,day):
            return {'platform':platform,'date_sast':day,
                    'published_at_sast':day+'T12:10:00+02:00',
                    'public_url':'https://www.facebook.com/photo.php?fbid=123',
                    'collected_at_sast':day+'T14:10:00+02:00',
                    'metrics':{name:(reach if name=='views' else None) for name in FIELDS}}
        posts=[row('facebook',10,'2026-11-23'),row('facebook',5,'2026-11-22'),row('instagram',999,'2026-11-21')]
        posts[-1]['metrics']['reach']=999
        posts[-1]['metrics']['views']=None
        page=render(posts=posts,now=NOW)
        self.assertIn('width:100.0%',page)
        self.assertIn('width:50.0%',page)
        self.assertIn('1 have measured audience counts',page)
        self.assertIn('Facebook post views',page)
        self.assertIn('Highest 24h+ Facebook views',page)
        self.assertNotIn('A views comparison needs at least two Facebook posts',page)

    def test_source_health_reports_missing_metrics_without_fabricating_reach(self):
        posts=load_posts(facebook_receipts=self.receipts,snapshots=self.snapshots)
        rendered=render(posts=posts,now=NOW)
        self.assertIn('id="health"',rendered)
        self.assertIn('NO METRICS',rendered)
        self.assertIn('NO TRACKED POSTS',rendered)
        self.assertIn('0/1 tracked posts have unique viewers',rendered)
        self.assertIn('Tracked last 7 days: 1',rendered)
        self.assertIn('Tracked last 30 days: 1',rendered)
        self.assertIn('This does not prove no posts were published.',rendered)

    def test_source_health_reports_stale_snapshot(self):
        directory=self.snapshots/"facebook"/"2026-11-24"
        directory.mkdir(parents=True)
        record={"platform":"facebook","provider_post_id":self.receipt["provider_post_id"],
                "date_sast":"2026-11-24",
                "published_at_sast":self.receipt["published_at_sast"],
                "public_url":self.receipt["public_url"],
                "collected_at_sast":"2026-11-24T19:54:21+02:00",
                "metrics":{name:None for name in FIELDS}}
        (directory/"2026-11-24.json").write_text(json.dumps(record))
        late=datetime.fromisoformat("2026-11-27T21:00:00+02:00")
        rendered=render(posts=load_posts(facebook_receipts=self.receipts,
                                         snapshots=self.snapshots),now=late)
        self.assertIn('STALE SNAPSHOT',rendered)
        self.assertIn('0/1 tracked posts have unique viewers',rendered)

    def test_zero_post_dashboard_is_transparent(self):
        d=build(receipts=self.root/"absent",snapshots=self.snapshots,output=self.out,now=NOW)
        self.assertEqual(d["verified_posts"],0)
        self.assertIn("No verified posts yet",self.out.read_text())

    def test_all_three_series_load_with_names_on_the_same_date(self):
        import csv
        import io
        from cloudflare_build import csv_report
        daily = self.root/'docs/daily-rates/facebook-publications'
        daily.mkdir(parents=True)
        (daily/'2026-11-24.json').write_text(json.dumps(self.receipt))
        for key, folder, filename, suffix in (
            ('why_swap', 'why-swap', '01-SOL', '112'),
            ('weekly_gainers', 'weekly-gainers', '2026-11-24', '113'),
        ):
            directory = self.root/'docs'/folder/'facebook-publications'
            directory.mkdir(parents=True)
            receipt = {**self.receipt, 'provider_post_id':'108130358772133_'+suffix,
                       'public_url':'https://www.facebook.com/photo.php?fbid='+suffix}
            receipt.pop('platform')  # Existing Why Swap and weekly receipt shape.
            if key == 'why_swap':
                receipt['coin_key'] = filename
            (directory/(filename+'.json')).write_text(json.dumps(receipt))
        posts = load_posts(facebook_receipts=daily, snapshots=self.snapshots)
        self.assertEqual(len(posts), 3)
        self.assertEqual({p['post_name'] for p in posts},
                         {'Daily Prices', 'Weekly Top Gainers', 'Why Swap'})
        page = render(posts=posts, now=NOW)
        self.assertIn('<th>Post name</th>', page)
        self.assertIn('<th>Scheduled SAST</th>', page)
        for title in ('Daily Prices', 'Weekly Top Gainers', 'Why Swap'):
            self.assertIn('class="post-name">'+title+'</td>', page)
        rows = list(csv.DictReader(io.StringIO(csv_report(posts))))
        self.assertEqual({r['post_name'] for r in rows}, {p['post_name'] for p in posts})
        self.assertEqual({r['campaign_key'] for r in rows}, {'daily_rates','weekly_gainers','why_swap'})

    def test_facebook_unique_viewers_are_distinct_from_views_and_old_reach(self):
        from cloudflare_build import csv_report
        posts=load_posts(facebook_receipts=self.receipts,snapshots=self.snapshots)
        posts[0]['metrics'].update(unique_viewers=12, views=30, reach=99)
        markup=render(posts=posts,now=NOW)
        self.assertIn('Unique audience',markup)
        self.assertIn('Views</span><strong>30',markup)
        self.assertIn('Avg. views / post</span><strong>30.0',markup)
        self.assertNotIn('Unique viewers</span><strong>12',markup)
        self.assertIn('>12</td><td class="exposure-cell">30 views</td>',markup)
        self.assertNotIn('>99</td>',markup)
        import csv, io
        report=list(csv.DictReader(io.StringIO(csv_report(posts))))[0]
        self.assertEqual(report['unique_viewers'],'12')
        self.assertEqual(report['reach'],'99')

    def test_provider_zero_audience_with_nonzero_views_is_flagged_without_rewriting_data(self):
        from cloudflare_build import csv_report
        posts=load_posts(facebook_receipts=self.receipts,snapshots=self.snapshots)
        posts[0]['metrics'].update(unique_viewers=0, views=4)
        posts[0]['collected_at_sast']='2026-11-25T18:30:00+02:00'
        markup=render(posts=posts,now=NOW)
        self.assertIn('AUDIENCE CHECK',markup)
        self.assertIn('>0*</td><td class="exposure-cell">4 views</td>',markup)
        self.assertIn('do not interpret this as nobody seeing the posts',markup)
        import csv, io
        report=list(csv.DictReader(io.StringIO(csv_report(posts))))[0]
        self.assertEqual(report['unique_viewers'],'0')
        self.assertEqual(report['views'],'4')

    def test_conflicting_post_identity_across_series_is_rejected(self):
        daily = self.root/'docs/daily-rates/facebook-publications'
        daily.mkdir(parents=True)
        (daily/'2026-11-24.json').write_text(json.dumps(self.receipt))
        weekly = self.root/'docs/weekly-gainers/facebook-publications'
        weekly.mkdir(parents=True)
        (weekly/'2026-11-24.json').write_text(json.dumps(self.receipt))
        with self.assertRaises(AnalyticsError):
            load_posts(facebook_receipts=daily, snapshots=self.snapshots)

if __name__=="__main__":
    unittest.main()


class MeasuredSnapshotRetentionTests(unittest.TestCase):
    def test_empty_later_snapshot_does_not_erase_valid_counts(self):
        import tempfile,json
        from pathlib import Path
        from dashboard import select_latest_snapshots
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            base={'platform':'instagram','provider_post_id':'buffer:123','metrics':{'views':9},'collected_at_sast':'2026-12-07T12:00:00+02:00'}
            (root/'1.json').write_text(json.dumps(base))
            (root/'2.json').write_text(json.dumps({**base,'metrics':{'views':None},'collected_at_sast':'2026-12-07T13:00:00+02:00'}))
            self.assertEqual(select_latest_snapshots(root)[('instagram','buffer:123')],base)
            zero={**base,'metrics':{'views':0},'collected_at_sast':'2026-12-07T14:00:00+02:00'}
            (root/'3.json').write_text(json.dumps(zero))
            self.assertEqual(select_latest_snapshots(root)[('instagram','buffer:123')],zero)
