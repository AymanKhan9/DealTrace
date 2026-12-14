#!/usr/bin/env bash
# Local unattended handoff. Keep the application up, avoid two HydraDB nodes.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .cache/v4
exec 7>.cache/v4/launch.lock
flock -n 7 || exit 75
exec >>.cache/v4/job.log 2>&1
echo "$(date -Is) preparing V4"
while systemctl --user --quiet is-active dealtrace-v4-warm.service; do sleep 15; done
if [[ -f results/v4-test/summary.json ]]; then exit 0; fi
demo="dealtrace-$(pwd | sha256sum | cut -c1-10)"
marker=.cache/v4/demo-paused
restore_demo(){
    if [[ -f "$marker" ]]; then
        make db && rm -f "$marker"
    fi
}
trap restore_demo EXIT
if [[ $(docker inspect --format '{{.State.Running}}' "$demo" 2>/dev/null || true) == true ]]; then
    touch "$marker"
    if [[ -n $(ss -Hnt state established '( sport = :17687 or dport = :17687 )') ]]; then
        echo "Active graph client. Leaving demo intact."
        rm -f "$marker"
        exit 75
    fi
    make stop
fi
make eval VERSION=v4
