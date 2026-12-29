#!/usr/bin/env bash
set -euo pipefail
TMP_SCRIPT="$(mktemp /tmp/overpanel-install.XXXXXX.sh)"
trap 'rm -f "$TMP_SCRIPT"' EXIT
curl -fsSL "https://raw.githubusercontent.com/heimdall3128/SOPR-PANEL/so-panel/install.sh?t=$(date +%s)" -o "$TMP_SCRIPT"
bash "$TMP_SCRIPT" "$@"
