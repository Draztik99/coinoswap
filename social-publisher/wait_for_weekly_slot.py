"""Keep an early Friday publishing run alive until its own due check can run."""
import argparse
from datetime import datetime
from pathlib import Path
from time import sleep

from schedule_policy import CHANNELS, SAST, weekly_prewarm_delay


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("channel", choices=CHANNELS)
    channel = parser.parse_args().channel
    now = datetime.now(SAST)
    delay = weekly_prewarm_delay(now)
    receipt = Path("docs/weekly-gainers") / (channel + "-publications") / (now.date().isoformat() + ".json")
    if delay and not receipt.exists():
        print(f"Waiting {delay:.0f}s for the Weekly Top Gainers slot for {channel}.", flush=True)
        while delay:
            sleep(min(delay, 30))
            delay = weekly_prewarm_delay(datetime.now(SAST))


if __name__ == "__main__":
    main()
