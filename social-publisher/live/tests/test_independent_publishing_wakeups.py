"""Offline contract tests for backup wakeups and duplicate-safe publishing gates."""
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
ROUTES=('instagram-buffer-publish','linkedin-buffer-publish','x-buffer-publish','telegram-campaign-independent','telegram-daily-independent')

class IndependentWakeupTests(unittest.TestCase):
    def test_only_trusted_clock_events_wake_main_publishers(self):
        for name in ROUTES:
            with self.subTest(route=name):
                source=(ROOT/'.github/workflows'/(name+'.yml')).read_text()
                self.assertIn('workflow_run:',source)
                self.assertIn("workflows: ['CoinoSwap Why Swap independent clock', 'CoinoSwap Analytics — Lightweight Heartbeat (NO POST)']",source)
                self.assertIn('types: [completed]',source)
                self.assertIn("github.event.workflow_run.head_repository.full_name == github.repository",source)
                self.assertIn("github.event.workflow_run.head_branch == 'main'",source)
                self.assertIn("github.event.workflow_run.event == 'schedule' || github.event.workflow_run.event == 'workflow_dispatch'",source)
                self.assertIn("github.ref == 'refs/heads/main'",source)
                self.assertIn("PAUSED != 'true'",source)
                self.assertIn('cancel-in-progress: false',source)
                self.assertIn("steps.due.outputs.due == 'true'",source)
                self.assertIn('git push origin HEAD:main',source)
                self.assertIn('ref: main',source)
    def test_clock_does_not_enable_manual_preflight_or_bypass_due_guard(self):
        for name in ROUTES[:-1]:
            with self.subTest(route=name):
                source=(ROOT/'.github/workflows'/(name+'.yml')).read_text()
                self.assertIn("github.event_name != 'schedule' && github.event_name != 'workflow_run' && steps.recovery.outputs.active != 'true'",source)
                self.assertIn("(github.event_name == 'schedule' || github.event_name == 'workflow_run' || steps.recovery.outputs.active == 'true') && steps.due.outputs.due == 'true'",source)
                self.assertIn('receipt',source.lower())
    def test_facebook_backup_keeps_prewarm_and_receipt_gate(self):
        source=(ROOT/'.github/workflows/why-swap.yml').read_text()
        self.assertIn('workflow_run:',source)
        self.assertIn("github.event.workflow_run.head_repository.full_name == github.repository",source)
        self.assertIn("github.event.workflow_run.head_branch == 'main'",source)
        self.assertIn('time(10,10)<=now.time()<time(12,30)',source)
        self.assertIn("receipt.get('verification')=='META_PAGE_PHOTO_READBACK'",source)
        self.assertIn("steps.clock_due.outputs.due == 'true'",source)
        self.assertIn("vars.COINOSWAP_FB_WHY_SWAP_PAUSED != 'true'",source)
        self.assertIn('why_swap_reconcile.py',source)
        self.assertIn('why_swap.py publish --commit-sha',source)
        self.assertIn('cancel-in-progress: false',source)
    def test_telegram_daily_retains_strict_existing_slot(self):
        source=(ROOT/'.github/workflows/telegram-daily-independent.yml').read_text()
        self.assertIn('target <= now <= now.replace(hour=17,minute=30',source)
        self.assertIn('not receipt.exists()',source)
        self.assertIn('daily_independent.py',source)

    def test_weekly_facebook_clock_cannot_bypass_window_or_receipts(self):
        source=(ROOT/'.github/workflows/weekly-top-gainers.yml').read_text()
        for text in ("workflow_run:", "github.event.workflow_run.head_repository.full_name == github.repository",
                     "github.event.workflow_run.head_branch == 'main'",
                     "github.event.workflow_run.event == 'schedule' || github.event.workflow_run.event == 'workflow_dispatch'",
                     "time(14,35)<=now.time()<time(17,0)", "not holiday(now)",
                     "docs/weekly-gainers/facebook-publications", "steps.clock_due.outputs.due == 'true'",
                     "COINOSWAP_FB_WEEKLY_GAINERS_PAUSED != 'true'", "weekly_gainers.py gate", "weekly_gainers.py publish"):
            self.assertIn(text,source)
if __name__=='__main__':unittest.main()
