#!/usr/bin/env bash
set -euo pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
CYAN='\033[0;36m'
PLAIN='\033[0m'

[[ $EUID -ne 0 ]] && echo -e "${RED}[ERROR] Please run as root (sudo bash install.sh)${PLAIN}" && exit 1

GITHUB_REPO="ibooplay/Over-Panel"
INSTALL_DIR="/usr/local/over-panel"
DB_DIR="/etc/over-panel"

ARCH=$(uname -m)
case "$ARCH" in
  x86_64|amd64)  GO_ARCH="amd64" ;;
  aarch64|arm64) GO_ARCH="arm64" ;;
  *) echo -e "${RED}[ERROR] Unsupported CPU architecture: ${ARCH}${PLAIN}"; exit 1 ;;
esac

OS_ID=$(. /etc/os-release 2>/dev/null && echo "${ID:-linux}" || echo "linux")
echo -e "${CYAN}==========================================================${PLAIN}"
echo -e "${CYAN}        Over-Panel v1.0.0 — Official Installer            ${PLAIN}"
echo -e "${CYAN}==========================================================${PLAIN}"
echo -e "${CYAN}OS: ${OS_ID} | Arch: ${GO_ARCH} | Repo: ${GITHUB_REPO}${PLAIN}"

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq curl tar gzip unzip socat ca-certificates openssl cron tzdata python3 sqlite3 sshpass openssh-client >/dev/null 2>&1 || true

REQ_TAG="${1:-}"
if [[ -n "$REQ_TAG" ]]; then
  LATEST_TAG="$REQ_TAG"
else
  LATEST_TAG=$(curl -fsSL "https://api.github.com/repos/${GITHUB_REPO}/releases/latest" | grep -Po '"tag_name": *"\K[^"]+' || echo "v1.0.0")
fi
PKG_URL="https://github.com/${GITHUB_REPO}/releases/download/${LATEST_TAG}/over-panel-linux-${GO_ARCH}.tar.gz"

echo -e "${GREEN}[1/4] Downloading Over-Panel ${LATEST_TAG} (${GO_ARCH})...${PLAIN}"
rm -rf /tmp/over-panel-pkg && mkdir -p /tmp/over-panel-pkg
if ! curl -fL --progress-bar "$PKG_URL" -o /tmp/over-panel-pkg/over-panel.tar.gz; then
  echo -e "${RED}[ERROR] Failed to download ${PKG_URL}${PLAIN}"
  echo -e "${YELLOW}Make sure Release ${LATEST_TAG} with over-panel-linux-${GO_ARCH}.tar.gz is published on GitHub.${PLAIN}"
  exit 1
fi
tar -xzf /tmp/over-panel-pkg/over-panel.tar.gz -C /tmp/over-panel-pkg

echo -e "${GREEN}[2/4] Installing binaries, Over-Tun v6.0 & modules...${PLAIN}"
IS_UPGRADE=0
[[ -f "${DB_DIR}/over-panel.db" ]] && IS_UPGRADE=1

systemctl stop over-panel 2>/dev/null || true
pkill -f "/usr/local/over-panel/bin/xray-linux" 2>/dev/null || true
sleep 1

if [[ "$IS_UPGRADE" -eq 1 ]] && command -v sqlite3 >/dev/null 2>&1; then
  sqlite3 "${DB_DIR}/over-panel.db" "PRAGMA wal_checkpoint(TRUNCATE); PRAGMA optimize;" >/dev/null 2>&1 || true
fi

mkdir -p "$INSTALL_DIR" "$DB_DIR"
cp -rf /tmp/over-panel-pkg/over-panel/* "$INSTALL_DIR/"
rm -f "${INSTALL_DIR}/x-ui" /usr/bin/x-ui /etc/default/x-ui 2>/dev/null || true

chmod +x "${INSTALL_DIR}/over-panel" 2>/dev/null || true
chmod +x "${INSTALL_DIR}/bin/"xray-linux-* 2>/dev/null || true
for f in over-panel.sh over-tun.sh overtun-orchestrator.py overpanel-reseller.py overpanel-salesbot.py overpanel-iplimit.py overpanel-domains.py overpanel-direct.py universal-db-migrator.py; do
  [[ -f "${INSTALL_DIR}/${f}" ]] && chmod +x "${INSTALL_DIR}/${f}"
done

if [[ -f "${INSTALL_DIR}/over-panel.sh" ]]; then
  cp -f "${INSTALL_DIR}/over-panel.sh" /usr/bin/over-panel
  chmod +x /usr/bin/over-panel
  ln -sf /usr/bin/over-panel /usr/bin/overpanel
fi

if [[ -f "${INSTALL_DIR}/over-tun.sh" ]]; then
  cp -f "${INSTALL_DIR}/over-tun.sh" /usr/local/bin/over-tun
  chmod +x /usr/local/bin/over-tun
  ln -sf /usr/local/bin/over-tun /usr/local/bin/overtun
  ln -sf /usr/local/bin/over-tun /usr/local/bin/Over-Tun
fi

echo -e "${GREEN}[3/4] Configuring systemd services & watchdogs...${PLAIN}"
cat >/etc/systemd/system/over-panel.service <<'EOF'
[Unit]
Description=Over-Panel Service
After=network.target nss-lookup.target
Wants=network.target

[Service]
Type=simple
WorkingDirectory=/usr/local/over-panel/
Environment="OP_DB_FOLDER=/etc/over-panel"
Environment="OP_BIN_FOLDER=/usr/local/over-panel/bin"
Environment="OP_DB_CACHE_MB=16"
ExecStart=/usr/local/over-panel/over-panel
Restart=always
RestartSec=3s
KillMode=control-group
TimeoutStopSec=15
LimitNOFILE=1048576
TasksMax=infinity

[Install]
WantedBy=multi-user.target
EOF

cat >/etc/systemd/system/overpanel-reseller-sync.service <<'EOF'
[Unit]
Description=Over-Panel Reseller Quota & Expiry Auto-Enforcer
After=over-panel.service

[Service]
Type=oneshot
ExecStart=/usr/bin/env python3 /usr/local/over-panel/overpanel-reseller.py enforce
EOF

cat >/etc/systemd/system/overpanel-reseller-sync.timer <<'EOF'
[Unit]
Description=Run Over-Panel Reseller Auto-Enforcer every 2 minutes

[Timer]
OnBootSec=1min
OnUnitActiveSec=2min
AccuracySec=10s

[Install]
WantedBy=timers.target
EOF

cat >/etc/systemd/system/overpanel-iplimit.service <<'EOF'
[Unit]
Description=Over-Panel Tunnel-Aware IP & HWID Limit Enforcer
After=over-panel.service

[Service]
Type=oneshot
ExecStart=/usr/bin/env python3 /usr/local/over-panel/overpanel-iplimit.py enforce
EOF

cat >/etc/systemd/system/overpanel-iplimit.timer <<'EOF'
[Unit]
Description=Run Over-Panel Tunnel-Aware IP Limit Enforcer every 30s

[Timer]
OnBootSec=45s
OnUnitActiveSec=30s
AccuracySec=5s

[Install]
WantedBy=timers.target
EOF

cat >/etc/systemd/system/overpanel-direct-watch.service <<'EOF'
[Unit]
Description=Over-Panel Smart Direct Same-Tier Auto-Heal Watchdog
After=network-online.target over-panel.service

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /usr/local/over-panel/overpanel-direct.py check-all
EOF

cat >/etc/systemd/system/overpanel-direct-watch.timer <<'EOF'
[Unit]
Description=Run Over-Panel Smart Direct Auto-Heal every 3 minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=3min
AccuracySec=15s

[Install]
WantedBy=timers.target
EOF

cat >/etc/logrotate.d/overpanel-xray <<'EOF'
/var/log/xray/access.log /usr/local/over-panel/bin/access.log {
    daily
    rotate 3
    size 50M
    missingok
    notifempty
    copytruncate
    compress
}
EOF

if [[ "$IS_UPGRADE" -eq 0 ]]; then
  echo -e "${GREEN}[4/4] Initial panel setup (Fresh Install)...${PLAIN}"
  CUSTOM_PORT_YN="n"
  if [[ -t 0 ]]; then
    read -rp "Customize panel port? (default: random) [y/N]: " CUSTOM_PORT_YN || true
  fi
  if [[ "${CUSTOM_PORT_YN,,}" == "y" ]]; then
    read -rp "Enter panel port (e.g. 2053): " PANEL_PORT
  else
    PANEL_PORT=$((RANDOM % 40000 + 10000))
  fi

  GEN_USER=$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 10)
  GEN_PASS=$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 10)
  GEN_PATH=$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 16)

  OP_DB_FOLDER="$DB_DIR" OP_BIN_FOLDER="${INSTALL_DIR}/bin" "$INSTALL_DIR/over-panel" setting \
    -username "$GEN_USER" -password "$GEN_PASS" -port "$PANEL_PORT" -webBasePath "$GEN_PATH" >/dev/null 2>&1 || true

  PUB_IP=$(curl -4 -fsSL --max-time 5 https://api.ipify.org 2>/dev/null || hostname -I | awk '{print $1}')
  SCHEME="http"
  HOST_DISPLAY="$PUB_IP"

  SSL_OPT="4"
  if [[ -t 0 ]]; then
    echo ""
    echo "SSL Certificate Setup:"
    echo "  1) Let's Encrypt for Domain (port 80 must be free)"
    echo "  2) Skip SSL for now (configure later inside Domains & SSL Studio)"
    read -rp "Choose [2]: " SSL_CHOICE || true
    [[ "${SSL_CHOICE:-2}" == "1" ]] && SSL_OPT="1"
  fi

  if [[ "$SSL_OPT" == "1" ]]; then
    read -rp "Enter your domain pointing to ${PUB_IP}: " CERT_TARGET
    if [[ -n "${CERT_TARGET:-}" ]]; then
      [[ ! -f /root/.acme.sh/acme.sh ]] && curl -fsSL https://get.acme.sh | sh -s email=admin@over-panel.local >/dev/null 2>&1 || true
      CERT_DIR="/root/cert/${CERT_TARGET}"
      mkdir -p "$CERT_DIR"
      if /root/.acme.sh/acme.sh --issue -d "$CERT_TARGET" --standalone --httpport 80 --force && \
         /root/.acme.sh/acme.sh --install-cert -d "$CERT_TARGET" --key-file "$CERT_DIR/privkey.pem" --fullchain-file "$CERT_DIR/fullchain.pem"; then
        OP_DB_FOLDER="$DB_DIR" OP_BIN_FOLDER="${INSTALL_DIR}/bin" "$INSTALL_DIR/over-panel" cert \
          -webCert "$CERT_DIR/fullchain.pem" -webCertKey "$CERT_DIR/privkey.pem" >/dev/null 2>&1 || true
        SCHEME="https"
        HOST_DISPLAY="$CERT_TARGET"
      fi
    fi
  fi

  systemctl daemon-reload
  systemctl enable --now over-panel overpanel-reseller-sync.timer overpanel-iplimit.timer overpanel-direct-watch.timer >/dev/null 2>&1 || true
  rm -rf /tmp/over-panel-pkg

  cat >"${DB_DIR}/install-result.env" <<EOF
USERNAME=${GEN_USER}
PASSWORD=${GEN_PASS}
PORT=${PANEL_PORT}
WEB_BASE_PATH=${GEN_PATH}
ACCESS_URL=${SCHEME}://${HOST_DISPLAY}:${PANEL_PORT}/${GEN_PATH}
EOF
  chmod 600 "${DB_DIR}/install-result.env"

  echo ""
  echo -e "${GREEN}==========================================================${PLAIN}"
  echo -e "${GREEN}     Over-Panel ${LATEST_TAG} Installed Successfully!     ${PLAIN}"
  echo -e "${GREEN}==========================================================${PLAIN}"
  echo -e "  Username    : ${YELLOW}${GEN_USER}${PLAIN}"
  echo -e "  Password    : ${YELLOW}${GEN_PASS}${PLAIN}"
  echo -e "  Port        : ${YELLOW}${PANEL_PORT}${PLAIN}"
  echo -e "  WebBasePath : ${YELLOW}/${GEN_PATH}${PLAIN}"
  echo -e "  Access URL  : ${CYAN}${SCHEME}://${HOST_DISPLAY}:${PANEL_PORT}/${GEN_PATH}${PLAIN}"
  echo -e "${GREEN}==========================================================${PLAIN}"
  echo -e "  CLI Menu: ${CYAN}over-panel${PLAIN}   |   Tunnel CLI: ${CYAN}over-tun${PLAIN}"
else
  echo -e "${GREEN}[4/4] Existing database detected — preserving credentials & restarting...${PLAIN}"
  systemctl daemon-reload
  systemctl enable over-panel overpanel-reseller-sync.timer overpanel-iplimit.timer overpanel-direct-watch.timer >/dev/null 2>&1 || true
  systemctl restart over-panel
  rm -rf /tmp/over-panel-pkg
  echo -e "${GREEN}==========================================================${PLAIN}"
  echo -e "${GREEN}     Over-Panel Updated to ${LATEST_TAG} Successfully!    ${PLAIN}"
  echo -e "${GREEN}==========================================================${PLAIN}"
  echo -e "  Panel status : $(systemctl is-active over-panel || true)"
fi
