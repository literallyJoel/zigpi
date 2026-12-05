#!/usr/bin/env bash
set -euo pipefail

usage() {
    cat <<'EOF'
Usage: deploy/install.sh [options]

Fills in deploy/*.service.in for the current user and installs the units into
/etc/systemd/system (with sudo). Creates the zigpi config from
config.example.toml if it does not exist yet. Run as the user the services
should run as, not as root.

Options:
  --zigpi PATH            zigpi executable (default: zigpi on PATH)
  --node PATH             node executable for zigbee2mqtt (default: node on PATH)
  --zigbee2mqtt-dir DIR   zigbee2mqtt installation (default: ~/zigbee2mqtt)
  --config PATH           zigpi config file (default: ~/.config/zigpi/config.toml)
EOF
}

fail() {
    echo "install.sh: $1" >&2
    exit 1
}

repo="$(cd "$(dirname "$0")/.." && pwd)"
zigpi="$(command -v zigpi || true)"
node="$(command -v node || true)"
z2m_dir="$HOME/zigbee2mqtt"
config="$HOME/.config/zigpi/config.toml"

while [ $# -gt 0 ]; do
    case "$1" in
        --zigpi) zigpi="$2"; shift 2 ;;
        --node) node="$2"; shift 2 ;;
        --zigbee2mqtt-dir) z2m_dir="$2"; shift 2 ;;
        --config) config="$2"; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done

[ "$(id -u)" -ne 0 ] || fail "run as the user the services should run as, not root"
[ -n "$zigpi" ] && [ -x "$zigpi" ] || fail "zigpi not found: install it (pip install $repo) or pass --zigpi"
[ -n "$node" ] && [ -x "$node" ] || fail "node not found: pass --node"
[ -f "$z2m_dir/index.js" ] || fail "no zigbee2mqtt in $z2m_dir: pass --zigbee2mqtt-dir"

# systemd needs absolute paths.
zigpi="$(realpath "$zigpi")"
node="$(realpath "$node")"
z2m_dir="$(realpath "$z2m_dir")"
config="$(realpath -m "$config")"

if [ ! -e "$config" ]; then
    mkdir -p "$(dirname "$config")"
    install -m 600 "$repo/config.example.toml" "$config"
    echo "Created $config from the example: fill it in before starting the services."
fi

render() {
    local text
    text="$(<"$1")"
    text="${text//@USER@/"$(id -un)"}"
    text="${text//@ZIGPI@/"$zigpi"}"
    text="${text//@CONFIG@/"$config"}"
    text="${text//@NODE@/"$node"}"
    text="${text//@NODE_DIR@/"$(dirname "$node")"}"
    text="${text//@ZIGBEE2MQTT_DIR@/"$z2m_dir"}"
    printf '%s\n' "$text"
}

for template in "$repo"/deploy/*.service.in; do
    unit="/etc/systemd/system/$(basename "$template" .in)"
    render "$template" | sudo tee "$unit" >/dev/null
    echo "Installed $unit"
done
sudo systemctl daemon-reload

echo "Start them with: sudo systemctl enable --now zigbee2mqtt zigpi-bridge"
