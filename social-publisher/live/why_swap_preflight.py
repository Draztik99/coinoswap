"""Validate the real upcoming source in temporary storage. No Meta or Git writes."""
import hashlib
import json
import shutil
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import why_swap as why


def main():
    target = datetime.now(why.SAST).replace(hour=10, minute=30, second=0, microsecond=0)
    if datetime.now(why.SAST) >= target:
        target += timedelta(days=1)
    while target.weekday() >= 5:
        target += timedelta(days=1)
    index = why.next_coin(why.ROOT, target.date().isoformat())
    if index is None:
        print("No series publication due for " + target.date().isoformat())
        return
    for remaining in range(index, len(why.QUEUE)):
        image, brand = why.approved_artwork(why.ROOT, remaining)
        assert hashlib.sha256(image).hexdigest() == brand["artwork_sha256"]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "why-swap"
        shutil.copytree(why.ROOT, root)
        data = why.prepare(root, target - timedelta(minutes=15))
        image = (root / "assets" / data["image"]["filename"]).read_bytes()
        why.checked_asset(data, image, index, target.date().isoformat(), root=root)
        assert data["mode"] == "SCHEDULED" and data["target_sast"] == target.isoformat()
        print(json.dumps({"status": "PREFLIGHT_READY", "next_coin": why.coin_key(index),
                          "target_sast": data["target_sast"], "remaining_artwork_verified": len(why.QUEUE) - index}))


if __name__ == "__main__":
    main()
