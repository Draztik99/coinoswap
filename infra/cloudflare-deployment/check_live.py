"""Fail closed when the existing Worker deployment differs from its known boundaries."""

import json
import os
import sys
import urllib.request
from pathlib import Path


EXPECTED = {
    "coinoswap-analytics-heartbeat": {
        "crons": {"*/5 * * * *"},
        "secrets": {"GITHUB_ACTIONS_TOKEN"},
        "variables": {},
        "durable_objects": {},
    },
    "coinoswap-private-x-analytics": {
        "crons": {"15 17 * * *"},
        "secrets": {
            "PRIVATE_X_BOOTSTRAP_ID",
            "PRIVATE_X_BOOTSTRAP_REFRESH",
            "PRIVATE_X_ENCRYPTION_KEY",
            "X_CLIENT_ID",
        },
        "variables": {
            "PRIVATE_X_ENABLED": "true",
            "PRIVATE_X_BUDGET_APPROVED": "true",
            "PRIVATE_X_REPORT_ENABLED": "true",
        },
        "durable_objects": {"PRIVATE_X_STORE": "PrivateXStore"},
    },
}


def fetch(path):
    account = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    token = os.environ["CLOUDFLARE_API_TOKEN"]
    request = urllib.request.Request(
        f"https://api.cloudflare.com/client/v4/accounts/{account}/workers/scripts/{path}",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        payload = json.load(response)
    if payload.get("success") is not True:
        raise RuntimeError("Cloudflare inspection failed")
    return payload["result"]


def snapshot(worker):
    settings = fetch(f"{worker}/settings")
    schedules = fetch(f"{worker}/schedules")
    bindings = settings["bindings"]
    return {
        "crons": sorted(item["cron"] for item in schedules["schedules"]),
        "secrets": sorted(item["name"] for item in bindings if item["type"] == "secret_text"),
        "variables": {
            item["name"]: item["text"] for item in bindings if item["type"] == "plain_text"
        },
        "durable_objects": {
            item["name"]: item["class_name"]
            for item in bindings if item["type"] == "durable_object_namespace"
        },
        "other_bindings": sorted(
            (item["type"], item["name"])
            for item in bindings
            if item["type"] not in {"secret_text", "plain_text", "durable_object_namespace"}
        ),
        "compatibility_date": settings["compatibility_date"],
        "compatibility_flags": sorted(settings.get("compatibility_flags") or []),
    }


def main():
    phase, worker, baseline_path = sys.argv[1:]
    expected = EXPECTED[worker]
    current = snapshot(worker)
    for key in ("crons", "secrets", "variables", "durable_objects"):
        wanted = expected[key]
        if key in ("crons", "secrets"):
            wanted = sorted(wanted)
        if current[key] != wanted:
            raise RuntimeError(f"{worker} {key} differs from verified production settings")
    expected_date = "2026-12-01" if worker == "coinoswap-private-x-analytics" else "2026-12-07"
    if current["compatibility_date"] != expected_date or current["compatibility_flags"]:
        raise RuntimeError(f"{worker} runtime compatibility differs from deployment configuration")
    if current["other_bindings"]:
        raise RuntimeError(f"{worker} has unreviewed binding types")
    if phase == "before":
        Path(baseline_path).write_text(json.dumps(current))
    elif phase == "after":
        baseline = json.loads(Path(baseline_path).read_text())
        if current != baseline:
            raise RuntimeError(f"{worker} configuration changed during deployment")
    else:
        raise ValueError("Expected before or after")
    print(f"{worker} {phase}: protected settings verified")


if __name__ == "__main__":
    main()
