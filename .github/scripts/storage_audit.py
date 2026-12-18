"""Read-only storage inventory; opt-in cleanup of conclusively idle legacy artifacts.

Never touches Git objects, workflow runs/logs, caches, publishing files or artifacts
from a run that prepared anything, sent anything, failed, or was retried.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

REPOSITORY = "Draztik99/coinoswap"
WEEKLY = "weekly-gainers-source-and-receipts"
WORKFLOW = ".github/workflows/weekly-top-gainers.yml"
MIB = 1024 * 1024
MIN_AGE = timedelta(hours=48)
MAX_DELETE = 100

# Strict legacy no-op signature. Unknown step names or statuses are not eligible.
SUCCESS_STEPS = {
    "Set up job",
    "Run actions/checkout@v6",
    "Run actions/setup-python@v6",
    "Check dated weekly recovery signal (NO POST)",
    "Independent clock due-window and receipt check (NO POST)",
    "Retain source and receipts even if persistence fails",
    "Post Run actions/setup-python@v6",
    "Post Run actions/checkout@v6",
    "Complete job",
}
SKIPPED_STEPS = {
    "Install existing rendering dependencies",
    "Validate selection and rendering offline",
    "Read-only deployment readiness (push and unapproved manual runs)",
    "Retain readiness preview",
    "Check slot and durable reservation",
    "Prepare fresh ranked data and artwork",
    "Persist immutable weekly image and audit",
    "Publish at Friday 15:00 SAST and verify Facebook (one send)",
    "Persist verified Facebook receipt",
    "Record failure for operator",
}


def github_api(path, *, method="GET"):
    token = os.environ["GH_TOKEN"]
    request = Request("https://api.github.com/repos/" + REPOSITORY + path,
                      method=method,
                      headers={"Authorization": "Bearer " + token,
                               "Accept": "application/vnd.github+json",
                               "X-GitHub-Api-Version": "2022-11-28",
                               "User-Agent": "coinoswap-storage-audit"})
    with urlopen(request, timeout=30) as response:
        if response.status == 204:
            return None
        return json.load(response)


def inventory(api):
    results = {}
    page = 1
    while True:
        response = api(f"/actions/artifacts?per_page=100&page={page}")
        items = response["artifacts"]
        for item in items:
            results[item["id"]] = item
        if len(items) < 100:
            break
        page += 1
        if page > 100:
            raise RuntimeError("Artifact pagination exceeded audit safety limit")
    return list(results.values())


def artifact_group(name):
    if name.startswith("facebook-fresh-recovery-"):
        return "facebook-fresh-recovery"
    if name.startswith("facebook-daily-verified-result-"):
        return "facebook-daily-verified-result"
    return name


def active_artifacts(items):
    return [item for item in items if item["expired"] is False]


def candidate(item, repo_id, now):
    """Only old, exact-name artifacts from this repository's main branch."""
    run = item.get("workflow_run") or {}
    try:
        created = datetime.fromisoformat(item["created_at"].replace("Z", "+00:00"))
        return (
            item["name"] == WEEKLY and item["expired"] is False
            and created <= now - MIN_AGE
            and run["repository_id"] == run["head_repository_id"] == repo_id
            and run["head_branch"] == "main"
            and isinstance(run["id"], int) and run["id"] > 0
            and bool(run["head_sha"])
        )
    except (KeyError, TypeError, ValueError):
        return False


def proven_idle(item, repo_id, now, api):
    if not candidate(item, repo_id, now):
        return False
    source = item["workflow_run"]
    run = api(f"/actions/runs/{source['id']}")
    if not (
        run.get("path") == WORKFLOW and run.get("event") == "workflow_run"
        and run.get("head_branch") == "main"
        and run.get("head_sha") == source["head_sha"]
        and run.get("run_attempt") == 1 and run.get("status") == "completed"
        and run.get("conclusion") == "success"
    ):
        return False
    payload = api(f"/actions/runs/{source['id']}/jobs?filter=all&per_page=100")
    jobs = payload.get("jobs", [])
    if payload.get("total_count") != 1 or len(jobs) != 1:
        return False
    job = jobs[0]
    if (job.get("name") != "weekly-gainers" or job.get("status") != "completed"
            or job.get("conclusion") != "success"):
        return False
    try:
        entries = job["steps"]
        steps = {step["name"]: step["conclusion"] for step in entries}
    except (KeyError, TypeError):
        return False
    if len(steps) != len(entries):
        return False
    expected = {name: "success" for name in SUCCESS_STEPS}
    expected.update({name: "skipped" for name in SKIPPED_STEPS})
    return steps == expected


def verified_cleanup(items, repo_id, now, api, *, delete=False, limit=MAX_DELETE,
                     sleep=time.sleep):
    """Bound API usage, recheck the artifact before deletion, never retry DELETE."""
    if not 1 <= limit <= MAX_DELETE:
        raise ValueError("Cleanup limit outside the allowed range")
    verified, deleted, errors = [], [], []
    candidates = sorted(
        (item for item in items if candidate(item, repo_id, now)),
        key=lambda item: item["created_at"],
    )
    # Keep each invocation bounded even if thousands of historical objects exist.
    for item in candidates[:MAX_DELETE]:
        if len(verified) >= limit:
            break
        try:
            if not proven_idle(item, repo_id, now, api):
                continue
            verified.append(item)
            if not delete:
                continue
            # Confirm identity and that the stored artifact is still present.
            fresh = api(f"/actions/artifacts/{item['id']}")
            if (fresh.get("id") != item["id"]
                    or fresh.get("size_in_bytes") != item["size_in_bytes"]
                    or fresh.get("workflow_run") != item["workflow_run"]
                    or not candidate(fresh, repo_id, now)):
                errors.append(f"Artifact {item['id']}: changed; retained")
                continue
            api(f"/actions/artifacts/{item['id']}", method="DELETE")
            deleted.append(item)
            sleep(1.1)  # Space writes to reduce secondary rate-limit risk.
        except (HTTPError, OSError, KeyError, ValueError) as exc:
            # Do not guess on missing/ambiguous run evidence or retry deletion.
            errors.append(f"Artifact {item['id']}: {type(exc).__name__}; stopped safely")
            break
    return verified, deleted, errors, len(candidates)


def size(items):
    return sum(item["size_in_bytes"] for item in items)


def render_report(repo, items, cache_bytes=None):
    active = active_artifacts(items)
    groups = defaultdict(list)
    for item in active:
        groups[artifact_group(item["name"])].append(item)
    git_bytes = repo["size"] * 1024
    total = git_bytes + size(active) + (cache_bytes or 0)
    lines = [
        "# CoinoSwap GitHub storage audit",
        "",
        f"- Git repository (GitHub estimate): {git_bytes / MIB:.1f} MiB",
        f"- Active workflow artifacts: {len(active)} / {size(active) / MIB:.1f} MiB",
        f"- Expired artifacts still listed: {len(items) - len(active)}",
        (f"- Actions caches: {cache_bytes / MIB:.1f} MiB" if cache_bytes is not None
         else "- Actions caches: unavailable (not counted)"),
        f"- Measured total: {total / MIB:.1f} MiB",
        "",
        "| Artifact category | Count | MiB |",
        "| --- | ---: | ---: |",
    ]
    for name, group in sorted(groups.items(), key=lambda entry: -size(entry[1])):
        # Metadata is external; prevent malformed Markdown and command injection.
        safe_name = name.replace("|", " ").replace("\n", " ").replace("\r", " ")
        lines.append(f"| {safe_name} | {len(group)} | {size(group) / MIB:.1f} |")
    lines.extend([
        "",
        "Target: measured total <= 500 MiB; Actions artifacts <= 250 MiB.",
        "Warning thresholds indicate operator review, not deletion permission.",
    ])
    return "\n".join(lines), total, size(active)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("audit", "plan", "cleanup"), default="audit")
    args = parser.parse_args()
    if os.environ.get("GITHUB_REPOSITORY") != REPOSITORY:
        raise SystemExit("Refusing to audit or mutate a different repository")
    if args.mode != "audit" and (
        os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
        or os.environ.get("GITHUB_REF") != "refs/heads/main"
    ):
        raise SystemExit("Cleanup planning or execution requires a manual main-branch dispatch")
    repo = github_api("")
    items = inventory(github_api)
    try:
        cache = github_api("/actions/cache/usage")["active_caches_size_in_bytes"]
    except (HTTPError, OSError, KeyError):
        cache = None
    report, total, artifact_bytes = render_report(repo, items, cache)
    if args.mode != "audit":
        verified, deleted, errors, candidates = verified_cleanup(
            items, repo["id"], datetime.now(timezone.utc), github_api,
            delete=args.mode == "cleanup",
        )
        report += (
            f"\n\n## Legacy idle-artifact {args.mode}\n"
            f"- Old exact-name candidates: {candidates}\n"
            f"- Proven idle in this bounded batch: {len(verified)} / {size(verified)/MIB:.1f} MiB\n"
            f"- Deleted: {len(deleted)} / {size(deleted)/MIB:.1f} MiB\n"
            f"- Retained on uncertainty/errors: {len(errors)}\n"
        )
        report += "\n".join(f"- {error}" for error in errors)
        if deleted:
            # Read the live inventory again to verify the resulting usage.
            after = inventory(github_api)
            remaining = {item["id"] for item in after}
            lingering = [item["id"] for item in deleted if item["id"] in remaining]
            report += "\n\n## Live inventory after cleanup\n" + render_report(repo, after, cache)[0]
            if lingering:
                report += f"\nWarning: {len(lingering)} deleted IDs are still listed; no automatic retry."
        if errors:
            print("::warning::Cleanup stopped on uncertain evidence or a GitHub API error.")
    if total > 500 * MIB or artifact_bytes > 250 * MIB:
        print("::warning::CoinoSwap storage above target; review the audit summary.")
    print(report)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as handle:
            handle.write(report + "\n")


if __name__ == "__main__":
    main()
