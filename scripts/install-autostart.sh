#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
orbit_root="$PWD"
python3 -c 'from control_pc.server import load_config; load_config(".runtime/config.json")'
unit_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$unit_dir"
cat > "$unit_dir/orbit-network.service" <<EOF
[Unit]
Description=Orbit private Tailscale network
[Service]
WorkingDirectory=$orbit_root
Environment=TS_LOGS_DIR=$orbit_root/.runtime/tailscale-state
ExecStart=$orbit_root/.runtime/tailscale/tailscaled --tun=userspace-networking --statedir=$orbit_root/.runtime/tailscale-state --socket=$orbit_root/.runtime/tailscale.sock --port=0 --no-logs-no-support
Restart=always
RestartSec=5
[Install]
WantedBy=default.target
EOF
cat > "$unit_dir/orbit-companion.service" <<EOF
[Unit]
Description=Orbit desktop and phone access
After=graphical-session.target orbit-network.service
Requires=orbit-network.service
PartOf=graphical-session.target
StartLimitIntervalSec=0
[Service]
WorkingDirectory=$orbit_root
Environment=XDG_SESSION_TYPE=wayland
ExecStart=/usr/bin/python3 -m control_pc --config .runtime/config.json
Restart=always
RestartSec=5
[Install]
WantedBy=graphical-session.target
EOF
systemctl --user stop orbit-companion.service orbit-network.service
systemctl --user daemon-reload
systemctl --user enable orbit-network.service orbit-companion.service
systemctl --user start orbit-network.service orbit-companion.service
