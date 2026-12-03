#!/usr/bin/env bash
set -euo pipefail
systemctl --user start orbit-network.service orbit-companion.service
printf 'Orbit services started. Check the companion for sharing status.\n'
