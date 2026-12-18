# CoinoSwap GitHub storage policy

## Retention and scope

- An idle Weekly Top Gainers heartbeat or slot check uploads **nothing**.
- Weekly readiness previews contain only that run's dated image and JSON, retained for **7 days**.
- A selected weekly publication attempt preserves only its dated image, audit and Facebook receipt for **14 days**, including on failure after preparation starts.
- Automatic Facebook recovery preserves only the current dated recovery image, audit, Facebook receipt and the per-run verified result for **14 days**. This includes partial evidence if generation or persistence fails.
- Disposable CI dashboard and locked Cloudflare readiness previews expire after **7 days**.
- Existing approved assets, immutable Git commits, reservations, verified publication receipts and social analytics are never pruned by this policy. No publishing schedules, credentials, API budgets, duplicate guards or channel behavior are changed.
- Do not upload a whole dated campaign history as an artifact. Keep only files produced or needed to reconcile the selected attempt. Use explicit retention for new artifacts. Keep any uncertain send evidence.

## Monitor

The **CoinoSwap GitHub storage audit (NO POST)** workflow runs every Monday at 08:00 SAST and on read-only manual dispatch. It reports GitHub's repository-size estimate, active artifact count and bytes by category, and cache bytes if visible. It emits warnings when total measured storage exceeds 500 MiB or active artifacts exceed 250 MiB. It uses GitHub's REST API only, creates no artifacts, makes no Git changes and sends no social content. Warnings are review signals, not automatic authorisation to delete data.

## Legacy cleanup

The audit workflow has optional manual main-branch modes:

- `plan`: identify a bounded batch of conclusively idle legacy Weekly Top Gainers artifacts, without deleting anything.
- `cleanup`: independently recheck and delete only the proven idle artifacts from that batch (at most 100 candidates considered per invocation). This mode requires explicit dispatch; it is never scheduled.

An eligible artifact must be at least 48 hours old, the exact legacy weekly artifact name, and associated with this repository's main branch. The historical run must be a successful original heartbeat-triggered run of the exact weekly workflow. The complete job-step list must match the known legacy idle signature: both clock/recovery checks succeeded, all readiness/slot/prepare/persist/publish/receipt steps were skipped, and the historical-directory artifact upload succeeded. Thus the archive contains no new publication or recovery evidence; the archived checkout content remains in Git history. Any ambiguity, failed or rerun job, unexpected step, changed artifact identity or API error blocks deletion. A fresh post-cleanup inventory verifies the result; workflow runs/logs and Git history remain intact.

Do not delete artifacts from actual preparation, publication, failures, unknown sends, Facebook recovery, or other workflows under this procedure. Historical artifacts not proven redundant are allowed to expire naturally. Do not rewrite Git history or introduce paid object storage without a separate reviewed migration.

Baseline on 18 December 2026: GitHub estimated repository size 231255 KiB; 669 active artifacts totalling 2,629,744,439 bytes; 0 caches. Weekly historical-folder archives and Facebook recovery archives accounted for approximately 99% of artifact bytes.
