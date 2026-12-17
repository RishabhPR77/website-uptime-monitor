"""Run this after the monitored job succeeds."""

import os
from urllib.request import Request, urlopen

with urlopen(Request(os.environ["UPTIMEGUARD_HEARTBEAT_URL"], method="POST"), timeout=10) as response:
    if response.status != 204:
        raise SystemExit("Heartbeat rejected")
