"""Offline contract tests for backup wakeups and duplicate-safe publishing gates."""
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'social-publisher'))
from schedule_policy import due_campaigns, weekly_prewarm_delay

ROUTES=('instagram-buffer-publish','linkedin-buffer-publish','x-buffer-publish','telegram-campaign-independent','telegram-daily-independent')

class IndependentWakeupTests(unittest.TestCase):
    def test_early_friday_wakeup_survives_until_weekly_delivery_is_due(self):
        wakeup=datetime.fromisoformat("2026-12-11T12:40:28+00:00")
        delay=weekly_prewarm_delay(wakeup)
        self.assertEqual(delay, 19 * 60 + 32)
        self.assertNotIn("weekly-gainers", due_campaigns(wakeup))
        target=wakeup + timedelta(seconds=delay)
        self.assertIn("weekly-gainers", due_campaigns(target))
        self.assertEqual(weekly_prewarm_delay(target), 0)
        for stamp in ("2026-12-11T14:34:59+02:00", "2026-12-10T14:40:00+02:00",
                      "2026-12-25T14:40:00+02:00", "2027-01-01T14:40:00+02:00"):
            self.assertEqual(weekly_prewarm_delay(datetime.fromisoformat(stamp)), 0)

    def test_independent_channels_wait_before_their_normal_due_guard(self):
        for name, channel in zip(ROUTES[:-1], ("instagram", "linkedin", "x", "telegram")):
            with self.subTest(channel=channel):
                source=(ROOT/'.github/workflows'/(name+'.yml')).read_text()
                self.assertLess(source.index("wait_for_weekly_slot.py " + channel), source.index("id: due"))
                self.assertNotIn("github.event.workflow_run.conclusion", source)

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
        self.assertIn('time(10,10)<=now.time() and now<=recovery_cutoff(now)',source)
        self.assertIn("receipt.get('verification')=='META_PAGE_PHOTO_READBACK'",source)
        self.assertIn("steps.clock_due.outputs.due == 'true'",source)
        self.assertIn("vars.COINOSWAP_FB_WHY_SWAP_PAUSED != 'true'",source)
        self.assertIn('why_swap_reconcile.py',source)
        self.assertIn('why_swap.py publish --commit-sha',source)
        self.assertIn('cancel-in-progress: false',source)
    def test_telegram_daily_retains_strict_existing_slot(self):
        source=(ROOT/'.github/workflows/telegram-daily-independent.yml').read_text()
        self.assertIn("'daily-rates' in due_campaigns(now)",source)
        self.assertIn('not receipt.exists()',source)
        self.assertIn('daily_independent.py',source)

    def test_weekly_facebook_clock_cannot_bypass_window_or_receipts(self):
        source=(ROOT/'.github/workflows/weekly-top-gainers.yml').read_text()
        for text in ("workflow_run:", "github.event.workflow_run.head_repository.full_name == github.repository",
                     "github.event.workflow_run.head_branch == 'main'",
                     "github.event.workflow_run.event == 'schedule' || github.event.workflow_run.event == 'workflow_dispatch'",
                     "time(14,35)<=now.time() and now<=recovery_cutoff(now)", "not holiday(now)",
                     "docs/weekly-gainers/facebook-publications", "steps.clock_due.outputs.due == 'true'",
                     "COINOSWAP_FB_WEEKLY_GAINERS_PAUSED != 'true'", "weekly_gainers.py gate", "weekly_gainers.py publish"):
            self.assertIn(text,source)
    def test_telegram_daily_and_campaign_pending_runs_cannot_replace_each_other(self):
        import re
        daily=(ROOT/'.github/workflows/telegram-daily-independent.yml').read_text()
        campaigns=(ROOT/'.github/workflows/telegram-campaign-independent.yml').read_text()
        group=lambda s:re.search(r'(?m)^  group: (\S+)$',s).group(1)
        self.assertNotEqual(group(daily),group(campaigns))
        self.assertIn('due_campaigns(now)',daily)
        for path in ('daily_independent.py','campaign_independent.py'):
            code=(ROOT/'social-publisher/telegram'/path).read_text()
            self.assertIn('refs/tags/',code)
            self.assertIn('ls-remote',code)

    def test_daily_facebook_failed_clock_can_wake_but_not_bypass_fresh_slot(self):
        s=(ROOT/'.github/workflows/daily-rates.yml').read_text()
        for marker in ("workflow_run:", "types: [completed]", "github.event.workflow_run.head_repository.full_name == github.repository",
                       "github.event.workflow_run.head_branch == 'main'", "github.event.workflow_run.event == 'schedule' || github.event.workflow_run.event == 'workflow_dispatch'",
                       "python daily-rates/should_prepare.py", "python daily-rates/wait_until_prepare.py",
                       "vars.COINOSWAP_FB_DAILY_PAUSED != 'true'", "steps.slot.outputs.resume == 'true'",
                       "wait_for_rates_target.py", "publish_cli.py --publish", "facebook-daily-verified-result-"):
            self.assertIn(marker,s)
        self.assertNotIn("github.event.workflow_run.conclusion == 'success'",s)
        self.assertEqual(s.count('publish_cli.py --publish'),1)

    def test_weekly_clock_failure_does_not_disable_backup(self):
        s=(ROOT/'.github/workflows/weekly-top-gainers.yml').read_text()
        self.assertNotIn("github.event.workflow_run.conclusion == 'success'",s)
        self.assertIn("steps.clock_due.outputs.due == 'true'",s)

    def test_recovery_git_retry_is_before_send_and_requires_manual_approval(self):
        s=(ROOT/'.github/workflows/facebook-same-day-recovery.yml').read_text()
        self.assertNotIn('\n  schedule:',s)
        self.assertIn("inputs.approval == 'I_APPROVE_FRESH_COINOSWAP_DAILY_RATES_POST'",s)
        self.assertLess(s.index('for attempt in 1 2 3'),s.index('publish_cli.py --publish'))
        self.assertEqual(s.count('publish_cli.py --publish'),1)
        self.assertNotIn('git push --force',s)

if __name__=='__main__':unittest.main()
