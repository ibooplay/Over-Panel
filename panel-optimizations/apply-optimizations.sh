#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

mkdir -p /usr/local/over-panel /usr/local/bin
install -m 644 "$SCRIPT_DIR/ov_online_badge.js" /usr/local/over-panel/ov_online_badge.js
install -m 755 "$SCRIPT_DIR/overpanel-online-api.py" /usr/local/bin/overpanel-online-api.py
install -m 755 "$SCRIPT_DIR/overpanel-online-api.py" /usr/local/over-panel/overpanel-online-api.py
printf "v1.5.0\n" > /usr/local/over-panel/VERSION

if [ -f "$SCRIPT_DIR/overpanel-online-api.service" ]; then
  install -m 644 "$SCRIPT_DIR/overpanel-online-api.service" /etc/systemd/system/overpanel-online-api.service
  systemctl daemon-reload
  systemctl enable overpanel-online-api.service >/dev/null 2>&1 || true
fi

if [ -f /etc/over-panel/over-panel.db ]; then
  python3 - <<'PY'
import sqlite3
con = sqlite3.connect("/etc/over-panel/over-panel.db", timeout=15)
for pragma in (
    "PRAGMA journal_mode=WAL;",
    "PRAGMA synchronous=NORMAL;",
    "PRAGMA busy_timeout=10000;",
    "PRAGMA temp_store=MEMORY;",
    "PRAGMA cache_size=-32000;",
    "PRAGMA wal_checkpoint(TRUNCATE);",
    "PRAGMA optimize;",
):
    con.execute(pragma)
con.close()
print("SQLITE_WAL_OPTIMIZED_OK")
PY
fi

systemctl restart overpanel-online-api.service
sleep 2
if command -v nginx >/dev/null 2>&1 && nginx -t >/dev/null 2>&1; then systemctl reload nginx || true; fi
echo "OVER_PANEL_V150_APPLIED_OK"
