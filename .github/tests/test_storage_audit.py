import copy
from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".github/scripts"))
import storage_audit as audit

NOW = datetime(2026, 12, 18, 13, tzinfo=timezone.utc)
ITEM = {
    "id": 80, "name": audit.WEEKLY, "expired": False,
    "created_at": "2026-12-12T00:00:00Z", "size_in_bytes": 7_684_119,
    "workflow_run": {"id": 10, "repository_id": 20, "head_repository_id": 20,
                     "head_branch": "main", "head_sha": "abc"},
}
RUN = {"path": audit.WORKFLOW, "event": "workflow_run", "head_branch": "main",
       "head_sha": "abc", "run_attempt": 1, "status": "completed", "conclusion": "success"}
JOB = {"name": "weekly-gainers", "status": "completed", "conclusion": "success",
       "steps": [{"name": name, "conclusion": "success"} for name in audit.SUCCESS_STEPS]
              + [{"name": name, "conclusion": "skipped"} for name in audit.SKIPPED_STEPS]}
JOBS = {"total_count": 1, "jobs": [JOB]}


def api_fixture(run=RUN, jobs=JOBS, fresh=ITEM):
    def api(path, *, method="GET"):
        if method == "DELETE":
            return None
        if path == "/actions/runs/10":
            return run
        if path == "/actions/runs/10/jobs?filter=all&per_page=100":
            return jobs
        if path == "/actions/artifacts/80":
            return fresh
        raise AssertionError(path)
    return Mock(side_effect=api)


class CleanupTests(unittest.TestCase):
    def test_exact_idle_is_eligible(self):
        self.assertTrue(audit.proven_idle(ITEM, 20, NOW, api_fixture()))

    def test_prepared_published_failed_and_unknown_steps_are_never_eligible(self):
        for name in audit.SKIPPED_STEPS:
            with self.subTest(name=name):
                jobs = copy.deepcopy(JOBS)
                next(step for step in jobs["jobs"][0]["steps"] if step["name"] == name)["conclusion"] = "success"
                self.assertFalse(audit.proven_idle(ITEM, 20, NOW, api_fixture(jobs=jobs)))
        for bad in ("failure", "cancelled", None):
            jobs = copy.deepcopy(JOBS)
            jobs["jobs"][0]["conclusion"] = bad
            self.assertFalse(audit.proven_idle(ITEM, 20, NOW, api_fixture(jobs=jobs)))
        jobs = copy.deepcopy(JOBS)
        jobs["jobs"][0]["steps"].append({"name":"Unrecognised step", "conclusion":"success"})
        self.assertFalse(audit.proven_idle(ITEM, 20, NOW, api_fixture(jobs=jobs)))

    def test_rerun_other_workflow_and_head_mismatch_retained(self):
        for key, value in (("run_attempt", 2), ("path", "other.yml"),
                           ("event", "push"), ("head_sha", "another"),
                           ("conclusion", "failure"), ("head_branch", "feature")):
            with self.subTest(key=key):
                self.assertFalse(audit.proven_idle(ITEM, 20, NOW, api_fixture(run={**RUN, key: value})))

    def test_other_job_or_missing_step_retained(self):
        self.assertFalse(audit.proven_idle(ITEM, 20, NOW, api_fixture(jobs={"total_count":2, "jobs":[JOB,JOB]})))
        jobs = copy.deepcopy(JOBS)
        jobs["jobs"][0]["steps"].pop()
        self.assertFalse(audit.proven_idle(ITEM, 20, NOW, api_fixture(jobs=jobs)))

    def test_fresh_actual_recovery_other_repo_and_expired_never_candidates(self):
        for update in ({"created_at": "2026-12-18T11:00:00Z"}, {"name": "facebook-fresh-recovery-80-1"},
                       {"expired": True}, {"workflow_run": {**ITEM["workflow_run"], "head_repository_id": 30}},
                       {"workflow_run": {}}):
            self.assertFalse(audit.candidate({**ITEM, **update}, 20, NOW))

    def test_plan_no_delete_cleanup_rechecks_identity(self):
        for delete in (False, True):
            api = api_fixture()
            verified, deleted, errors, count = audit.verified_cleanup([ITEM], 20, NOW, api, delete=delete, sleep=Mock())
            self.assertEqual((len(verified), len(deleted), errors, count), (1, int(delete), [], 1))
            calls = [call for call in api.call_args_list if call.kwargs.get("method") == "DELETE"]
            self.assertEqual(len(calls), int(delete))
        api = api_fixture(fresh={**ITEM, "size_in_bytes": 1})
        _, deleted, errors, _ = audit.verified_cleanup([ITEM], 20, NOW, api, delete=True, sleep=Mock())
        self.assertEqual(deleted, [])
        self.assertTrue(errors)
        self.assertFalse(any(call.kwargs.get("method") == "DELETE" for call in api.call_args_list))

    def test_error_stops_without_retry(self):
        from urllib.error import HTTPError
        api = api_fixture()
        previous = api.side_effect
        def error(path, *, method="GET"):
            if method == "DELETE":
                raise HTTPError(path, 403, "denied", {}, None)
            return previous(path, method=method)
        api.side_effect = error
        _, deleted, errors, _ = audit.verified_cleanup([ITEM], 20, NOW, api, delete=True, sleep=Mock())
        self.assertEqual(deleted, [])
        self.assertEqual(len(errors), 1)
        self.assertEqual(sum(c.kwargs.get("method") == "DELETE" for c in api.call_args_list), 1)

    def test_storage_totals_and_expired_exclusion(self):
        report, total, artifact = audit.render_report({"size": 1024}, [ITEM, {**ITEM, "id": 82, "expired": True}], 1024)
        self.assertEqual(artifact, ITEM["size_in_bytes"])
        self.assertEqual(total, 1024*1024 + artifact + 1024)
        self.assertIn("Expired artifacts still listed: 1", report)

    def test_paginated_inventory_deduplicates(self):
        page = [{**ITEM, "id": i} for i in range(100)]
        api = Mock(side_effect=[{"artifacts": page}, {"artifacts":[page[-1], {**ITEM, "id": 99_999}]}])
        self.assertEqual(len(audit.inventory(api)), 101)


class WorkflowTests(unittest.TestCase):
    def read(self, name):
        return (ROOT / ".github/workflows" / name).read_text()

    def test_idle_weekly_never_uploads_and_only_current_files(self):
        s = self.read("weekly-top-gainers.yml")
        self.assertIn("if: always() && steps.prepare.outputs.date_sast != ''", s)
        self.assertIn("if: always() && steps.readiness.outputs.date_sast != ''", s)
        self.assertIn("retention-days: 7", s)
        self.assertIn("retention-days: 14", s)
        self.assertNotIn("path: docs/weekly-gainers/\n", s)
        self.assertIn("docs/weekly-gainers/facebook-publications/${{ steps.prepare.outputs.date_sast }}.json", s)
        self.assertEqual(s.count("python weekly-gainers/weekly_gainers.py publish"), 2)

    def test_recovery_candidate_and_receipt_preserved_without_historical_folders(self):
        s = self.read("facebook-auto-fresh-recovery.yml")
        self.assertIn("if: always() && steps.candidate.outputs.date_sast != ''", s)
        self.assertIn("coinoswap_fb_verified_result.json", s)
        for ext in ("png", "json"):
            self.assertIn("docs/daily-rates/recovery/${{ steps.candidate.outputs.date_sast }}." + ext, s)
        self.assertIn("docs/daily-rates/facebook-publications/${{ steps.candidate.outputs.date_sast }}.json", s)
        self.assertNotIn("            docs/daily-rates/recovery/\n", s)
        self.assertEqual(s.count("publish_cli.py --publish --recovery"), 1)
        self.assertEqual(s.count("python social-publisher/live/daily_recovery.py"), 2)

    def test_audit_scheduled_read_only_cleanup_manual_only_no_artifacts(self):
        s = self.read("coinoswap-storage-audit.yml")
        self.assertIn("permissions:\n  contents: read\n  actions: read", s)
        self.assertIn("github.event_name == 'workflow_dispatch' && inputs.mode == 'cleanup'", s)
        self.assertEqual(s.count("actions: write"), 1)
        self.assertNotIn("upload-artifact", s)
        self.assertNotIn("secrets.", s)
        self.assertNotIn("contents: write", s)

    def test_temporary_ci_preview_retention(self):
        for name in ("coinoswap-cloudflare-readiness.yml", "coinoswap-social-analytics-tests.yml"):
            self.assertIn("retention-days: 7", self.read(name))


if __name__ == "__main__":
    unittest.main()
