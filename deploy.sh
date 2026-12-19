#!/usr/bin/env bash
# Git-based deploy for the po host (speedrun.progolymp.se).
#
# From your laptop:
#   ssh -A po 'cd ~/dev/kattis-speedrun && ./deploy.sh'
#
# Pulls the latest committed code from origin/master, installs any new
# dependencies into the venv and compiler images (compilers/), upgrades the DB schema if it is outdated (after
# backing it up next to itself), and restarts the systemd service. The live DB
# (instance/) and Kattis token (.kattisrc) are gitignored, so they are never
# touched by the pull.
set -euo pipefail
cd "$(dirname "$0")"

echo "[deploy] fetching + fast-forwarding origin/master..."
git pull --ff-only origin master

echo "[deploy] syncing dependencies..."
./venv/bin/pip install -q -r requirements.txt

echo "[deploy] getting the compilers that are missing..."
./compilers/setup.sh || echo "[deploy] some are missing; submissions in those languages go to Kattis untested"

echo "[deploy] stopping service, upgrading the DB schema, starting again..."
sudo systemctl stop kattis-speedrun
# Start the service again even if the upgrade fails (it rolls back on error).
trap 'sudo systemctl start kattis-speedrun' EXIT
(source environ.sh && ./venv/bin/flask upgrade_db)
trap - EXIT
sudo systemctl start kattis-speedrun

sleep 2
echo "[deploy] service is now: $(systemctl is-active kattis-speedrun)"
