import json,sys,tempfile,unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from cloudflare_build import buffer_summary_html
from buffer_channel_summary import collect,save,CHANNELS
NOW=datetime.fromisoformat("2026-12-07T16:00:00+02:00")
class BufferSummaryTests(unittest.TestCase):
    def test_aggregate_source_counts_and_rates(self):
        api=Mock()
        api.graphql.return_value={"aggregatedPostMetrics":{"metricsUpdatedAt":NOW.isoformat(),"metrics":[
            {"type":"postCount","value":6,"unit":"count"},{"type":"reactions","value":2,"unit":"count"},
            {"type":"comments","value":0,"unit":"count"},{"type":"engagementRate","value":10,"unit":"percentage"},
            {"type":"clicks","value":5,"unit":"count"},{"type":"unknown","value":99,"unit":"count"}]}}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);r=save(api,"instagram",NOW,root/"docs")
            self.assertEqual(r["metrics"],{"postCount":6,"reactions":2,"comments":0,"engagementRate":10.0})
            self.assertEqual(r["start"],"2026-11-08")
            self.assertEqual(api.graphql.call_args.args[1]["input"]["channelIds"],[CHANNELS["instagram"]])
            self.assertIn("10.00%",buffer_summary_html(root))
            self.assertIn("N/A",buffer_summary_html(root))
    def test_failed_refresh_keeps_previous(self):
        api=Mock()
        api.graphql.side_effect=RuntimeError("unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            docs=Path(tmp)/"docs";p=docs/"social-analytics"/"buffer-summary-linkedin.json";p.parent.mkdir(parents=True);p.write_text("old")
            with self.assertRaises(RuntimeError):save(api,"linkedin",NOW,docs)
            self.assertEqual(p.read_text(),"old")
if __name__=="__main__":unittest.main()
