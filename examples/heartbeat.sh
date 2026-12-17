#!/bin/sh
set -eu
curl --fail --silent --show-error --max-time 10 -X POST "${UPTIMEGUARD_HEARTBEAT_URL:?Set the heartbeat URL}"
