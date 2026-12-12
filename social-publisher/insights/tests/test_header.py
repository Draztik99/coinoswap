import sys,unittest
from pathlib import Path
from datetime import datetime
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dashboard import render
class HeaderTests(unittest.TestCase):
    def test_clean_header_uses_sast_and_pending_heartbeat(self):
        html=render(posts=[],now=datetime.fromisoformat("2026-12-07T22:05:00+00:00"))
        self.assertIn("Version 2.4",html)
        self.assertIn('id="mobile-menu-toggle"',html)
        self.assertIn('id="header-collection"',html)
        self.assertIn('id="health-collection"',html)
        self.assertIn('id="report-full"',html)
        self.assertIn('id="dashboard-view-settings"',html)
        self.assertIn('role="switch" id="view-hide-unavailable" checked',html)
        self.assertIn('aria-controls="dashboard-navigation" aria-expanded="false"',html)
        self.assertIn('id="header-heartbeat-label">Checking heartbeat',html)
        self.assertIn('id="header-today" datetime="2026-12-08">8 Dec 2026',html)
        self.assertIn("8 Dec 2026 · 00:05 SAST",html)
        self.assertNotIn("READ-ONLY REPORTING",html)
        self.assertNotIn("Calendar periods · SAST · as of last build",html)
        self.assertNotIn("__DISPLAY_UPDATED__",html)
        self.assertNotIn("__TODAY__",html)
if __name__=="__main__":unittest.main()
