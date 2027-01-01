#!/usr/bin/env bash
set -e

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
CYAN='\033[0;36m'
PLAIN='\033[0m'

if [[ $EUID -ne 0 ]]; then
  echo -e "${RED}[ERROR] Please run as root (sudo bash install.sh)${PLAIN}"
  exit 1
fi

GITHUB_REPO="ibooplay/Over-Panel"
INSTALL_DIR="/usr/local/over-panel"
DB_DIR="/etc/over-panel"

gen_random_string() {
  local length="${1:-10}"
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -base64 64 | tr -dc 'A-Za-z0-9' | cut -c1-"$length"
  else
    python3 -c "import secrets,string; print(''.join(secrets.choice(string.ascii_letters+string.digits) for _ in range(${length})))"
  fi
}

is_port_in_use() {
  local port="$1"
  if command -v ss >/dev/null 2>&1; then
    ss -tln 2>/dev/null | grep -qE "[:.]${port}[[:space:]]"
  elif command -v lsof >/dev/null 2>&1; then
    lsof -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1
  else
    return 1
  fi
}

install_acme() {
  if [[ ! -f /root/.acme.sh/acme.sh ]]; then
    echo -e "${CYAN}Installing acme.sh for SSL certificate management...${PLAIN}"
    curl -fsSL https://get.acme.sh | sh >/dev/null 2>&1 || return 1
    echo -e "${GREEN}acme.sh installed successfully${PLAIN}"
  fi
  if [[ -f /root/.acme.sh/account.conf ]]; then
    sed -i -E "/^ACCOUNT_EMAIL=['\"]?[^'\"@]+@([^'.\"]+|[^'\"]*\.(local|localhost|lan|internal))['\"]?$/d" /root/.acme.sh/account.conf 2>/dev/null || true
  fi
  /root/.acme.sh/acme.sh --set-default-ca --server letsencrypt >/dev/null 2>&1 || true
  return 0
}

apply_panel_cert() {
  local cert_file="$1"
  local key_file="$2"
  echo -e "${CYAN}Setting certificate paths for the panel...${PLAIN}"
  OP_DB_FOLDER="$DB_DIR" OP_BIN_FOLDER="${INSTALL_DIR}/bin" "$INSTALL_DIR/over-panel" cert \
    -webCert "$cert_file" -webCertKey "$key_file" || true
  echo -e "${GREEN}Certificate paths configured successfully${PLAIN}"
}

print_control_menu() {
  echo -e ""
  echo -e "${CYAN}┌───────────────────────────────────────────────────────┐${PLAIN}"
  echo -e "${CYAN}│  over-panel control menu usages (subcommands):        │${PLAIN}"
  echo -e "${CYAN}│                                                       │${PLAIN}"
  echo -e "${CYAN}│  over-panel              - Admin Management Script    │${PLAIN}"
  echo -e "${CYAN}│  over-panel start        - Start                      │${PLAIN}"
  echo -e "${CYAN}│  over-panel stop         - Stop                       │${PLAIN}"
  echo -e "${CYAN}│  over-panel restart      - Restart                    │${PLAIN}"
  echo -e "${CYAN}│  over-panel status       - Current Status             │${PLAIN}"
  echo -e "${CYAN}│  over-panel settings     - Current Settings           │${PLAIN}"
  echo -e "${CYAN}│  over-panel enable       - Enable Autostart on OS     │${PLAIN}"
  echo -e "${CYAN}│  over-panel disable      - Disable Autostart on OS    │${PLAIN}"
  echo -e "${CYAN}│  over-panel log          - Check logs                 │${PLAIN}"
  echo -e "${CYAN}│  over-panel update       - Update                     │${PLAIN}"
  echo -e "${CYAN}│  over-panel install      - Install                    │${PLAIN}"
  echo -e "${CYAN}│  over-panel uninstall    - Uninstall                  │${PLAIN}"
  echo -e "${CYAN}│  over-tun                - Over-Tun tunnel menu       │${PLAIN}"
  echo -e "${CYAN}└───────────────────────────────────────────────────────┘${PLAIN}"
}

ARCH=$(uname -m)
case "$ARCH" in
  x86_64|amd64)  GO_ARCH="amd64" ;;
  aarch64|arm64) GO_ARCH="arm64" ;;
  *) echo -e "${RED}[ERROR] Unsupported CPU architecture: ${ARCH}${PLAIN}"; exit 1 ;;
esac

OS_ID=$(. /etc/os-release 2>/dev/null && echo "${ID:-linux}" || echo "linux")
echo -e "${GREEN}The OS release is: ${OS_ID}${PLAIN}"
echo -e "${GREEN}Arch: ${GO_ARCH}${PLAIN}"
echo -e "${CYAN}Running...${PLAIN}"

export DEBIAN_FRONTEND=noninteractive
# What the panel needs from the system. nginx and iptables carry its interface: without them a visitor gets the bare page of the
# program, which looks like an old version. So they are installed first, and the end of this script looks whether it worked.
APT_LOG=/tmp/op-apt.log
have() { command -v "$1" >/dev/null 2>&1; }
missing_pkgs() {
  local p out=""
  for p in curl:curl tar:tar gzip:gzip unzip:unzip socat:socat openssl:openssl crontab:cron sqlite3:sqlite3 sshpass:sshpass ssh:openssh-client ethtool:ethtool ip:iproute2 iptables:iptables; do
    have "${p%%:*}" || out+=" ${p#*:}"
  done
  python3 -c 'import http.server, shutil, sqlite3, urllib.request' >/dev/null 2>&1 || out+=" python3"
  echo "$out"
}
# apt-get, and again while a new server is still busy with its own updates
apt_do() {
  local n
  for n in $(seq 1 30); do
    apt-get -o DPkg::Lock::Timeout=60 -o Acquire::Retries=3 "$@" </dev/null >"$APT_LOG" 2>&1 && return 0
    if grep -qi 'dpkg was interrupted' "$APT_LOG" && [[ "$n" -lt 3 ]]; then
      dpkg --configure -a </dev/null >/dev/null 2>&1 || true
      continue
    fi
    grep -qiE 'could not get lock|unable to lock|unable to acquire|another process' "$APT_LOG" || return 1
    [[ "$n" -eq 1 ]] && echo -e "${YELLOW}The server is installing its own updates, waiting for it to finish...${PLAIN}"
    sleep 10
  done
  return 1
}
if have apt-get; then
  _miss="$(missing_pkgs)"
  if [[ -n "$_miss" ]] || ! have nginx; then
    echo -e "${CYAN}Installing required packages...${PLAIN}"
    apt_do update || true
    if [[ -n "$_miss" ]] && ! apt_do install -y -qq ca-certificates tzdata $_miss; then
      for _p in ca-certificates tzdata $_miss; do apt_do install -y -qq "$_p" || true; done   # one that is not to be had does not keep the others away
    fi
    if ! have nginx; then
      # not started yet: port 80 stays free for the certificate, and its welcome page (port 80, IPv6) is not needed here
      _pol=0
      [[ -e /usr/sbin/policy-rc.d ]] || { printf '#!/bin/sh\nexit 101\n' >/usr/sbin/policy-rc.d && chmod 755 /usr/sbin/policy-rc.d && _pol=1; }
      [[ "$_pol" -eq 1 ]] && trap 'rm -f /usr/sbin/policy-rc.d' EXIT
      apt_do install -y -qq nginx || true
      [[ "$_pol" -eq 1 ]] && rm -f /usr/sbin/policy-rc.d && trap - EXIT
      have nginx && rm -f /etc/nginx/sites-enabled/default
    fi
  fi
fi

# Which version, and which package it is built on.
#   without an argument: the version in the VERSION file of the repository. Its package comes from the
#   release of the same name; until that release is published, from the newest one that has a package,
#   and every file this repository has newer is put on top of it further down.
#   with an argument (install.sh v1.7.4): exactly that release.
REPO_RAW="https://raw.githubusercontent.com/${GITHUB_REPO}/main"
pkg_url() { echo "https://github.com/${GITHUB_REPO}/releases/download/$1/over-panel-linux-${GO_ARCH}.tar.gz"; }
is_tag() { [[ "$1" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; }
# where the package of a release is: under its usual name, or under the one a browser gave it (over-panel-linux-amd64.1.tar.gz)
pkg_of() {
  local u; u="$(pkg_url "$1")"
  if [[ "$(curl -sSI -m 30 -o /dev/null -w '%{http_code}' "$u" 2>/dev/null)" != "404" ]]; then echo "$u"; return 0; fi
  { curl -fsSL -m 30 "https://github.com/${GITHUB_REPO}/releases/expanded_assets/$1"; curl -fsSL -m 30 "https://api.github.com/repos/${GITHUB_REPO}/releases/tags/$1"; } 2>/dev/null \
    | grep -oE "/${GITHUB_REPO}/releases/download/$1/over-panel-linux-${GO_ARCH}[^\"/]*\.tar\.gz" | head -n 1 | sed 's|^|https://github.com|' || true
}
fetch_pkg() {
  local n
  for n in 1 2 3; do
    if curl -fL --retry 3 --connect-timeout 20 -C - --progress-bar "$1" -o "$2"; then
      tar -tzf "$2" >/dev/null 2>&1 && return 0
      rm -f "$2"
    fi
    [[ "$n" -eq 2 ]] && rm -f "$2"
    sleep 2
  done
  rm -f "$2"
  return 1
}

REQ_TAG="${1:-}"
if [[ -n "$REQ_TAG" ]]; then
  LATEST_TAG="v${REQ_TAG#v}"
  PKG_TAG="$LATEST_TAG"
else
  LATEST_TAG="$(curl -fsSL --retry 3 "${REPO_RAW}/VERSION?t=$(date +%s)" 2>/dev/null | tr -d '[:space:]' || true)"
  REL_TAG="$(curl -fsSLI -o /dev/null -w '%{url_effective}' "https://github.com/${GITHUB_REPO}/releases/latest" 2>/dev/null | awk -F'/tag/' '{print $2}' | tr -d '[:space:]' || true)"
  is_tag "$LATEST_TAG" || LATEST_TAG="$REL_TAG"
  if ! is_tag "$LATEST_TAG"; then
    echo -e "${RED}[ERROR] Could not read the version from GitHub.${PLAIN}"
    exit 1
  fi
  PKG_TAG=""
fi

echo -e "${GREEN}Got Over-Panel version: ${LATEST_TAG}, beginning the installation...${PLAIN}"
rm -rf /tmp/over-panel-pkg && mkdir -p /tmp/over-panel-pkg
# the package of this version; until its release is published, the newest one there is
_older=""
[[ -n "$REQ_TAG" ]] || _older="${REL_TAG:-} $(curl -fsSL -m 30 "https://github.com/${GITHUB_REPO}/releases.atom" 2>/dev/null | grep -oE 'releases/tag/v[0-9.]+' | sed 's|.*/||' | awk '!s[$0]++' | tr '\n' ' ' || true) v1.7.2 v1.6.0"
_seen=" "
for _tag in "$LATEST_TAG" $_older; do
  is_tag "$_tag" && [[ "$_seen" != *" $_tag "* ]] || continue
  _seen+="$_tag "
  _url="$(pkg_of "$_tag")"
  [[ -n "$_url" ]] || continue
  if fetch_pkg "$_url" /tmp/over-panel-pkg/over-panel.tar.gz; then PKG_TAG="$_tag"; PKG_OK=1; break; fi
done
if [[ "${PKG_OK:-0}" != 1 ]]; then
  echo -e "${RED}[ERROR] Failed to download the package of ${LATEST_TAG} from GitHub.${PLAIN}"
  exit 1
fi

tar -xzf /tmp/over-panel-pkg/over-panel.tar.gz -C /tmp/over-panel-pkg

IS_UPGRADE=0
if [[ -s "${DB_DIR}/over-panel.db" ]]; then
  IS_UPGRADE=1
fi

systemctl stop over-panel 2>/dev/null || true
pkill -f "/usr/local/over-panel/bin/xray-linux" 2>/dev/null || true
sleep 1

if [[ "$IS_UPGRADE" -eq 1 ]] && command -v sqlite3 >/dev/null 2>&1; then
  sqlite3 "${DB_DIR}/over-panel.db" "PRAGMA wal_checkpoint(TRUNCATE); PRAGMA optimize;" >/dev/null 2>&1 || true
fi

PKG_SRC="/tmp/over-panel-pkg/over-panel"
if [[ ! -d "$PKG_SRC" ]]; then
  FOUND_BIN=$(find /tmp/over-panel-pkg -maxdepth 3 -type f \( -name "over-panel" -o -name "x-ui" \) | head -n 1 || true)
  if [[ -n "$FOUND_BIN" ]]; then
    PKG_SRC="$(dirname "$FOUND_BIN")"
  else
    echo -e "${RED}[ERROR] Release ${LATEST_TAG} package has unexpected directory structure.${PLAIN}"
    exit 1
  fi
fi

systemctl stop over-panel 2>/dev/null || true; pkill -9 -f "^/usr/local/over-panel/over-panel" 2>/dev/null || true
rm -rf "${INSTALL_DIR}.old"
if [[ -d "$INSTALL_DIR" ]]; then
  mv "$INSTALL_DIR" "${INSTALL_DIR}.old"
fi
mkdir -p "$INSTALL_DIR" "$DB_DIR"
cp -a "${PKG_SRC}/." "$INSTALL_DIR/"

# Preserve geoip/geosite only if an older release omitted them
for gf in geoip.dat geosite.dat; do
  if [[ ! -f "${INSTALL_DIR}/bin/${gf}" && -f "${INSTALL_DIR}.old/bin/${gf}" ]]; then
    mkdir -p "${INSTALL_DIR}/bin"
    cp -a "${INSTALL_DIR}.old/bin/${gf}" "${INSTALL_DIR}/bin/${gf}"
  fi
done
# the program of the Telegram proxies is fetched by the panel itself, so it is in no package: keep it, or they stop until it is here again
for gf in "${INSTALL_DIR}.old/bin/"mtg-*; do
  if [[ -f "$gf" && ! -f "${INSTALL_DIR}/bin/${gf##*/}" ]]; then
    mkdir -p "${INSTALL_DIR}/bin"
    cp -a "$gf" "${INSTALL_DIR}/bin/"
  fi
done
rm -rf "${INSTALL_DIR}.old"
rm -f "${INSTALL_DIR}/x-ui" /usr/bin/x-ui /etc/default/x-ui 2>/dev/null || true

chmod +x "${INSTALL_DIR}/over-panel" 2>/dev/null || true
chmod +x "${INSTALL_DIR}/bin/"xray-linux-* 2>/dev/null || true
for f in over-panel.sh over-tun.sh overtun-orchestrator.py overpanel-reseller.py overpanel-salesbot.py overpanel-iplimit.py overpanel-sessions.py overpanel-tgproxy.py overpanel-domains.py overpanel-direct.py universal-db-migrator.py; do
  if [[ -f "${INSTALL_DIR}/${f}" ]]; then
    chmod +x "${INSTALL_DIR}/${f}"
  fi
done

if [[ -f "${INSTALL_DIR}/over-panel.sh" ]]; then
  cp -f "${INSTALL_DIR}/over-panel.sh" /usr/bin/over-panel
  chmod +x /usr/bin/over-panel
  ln -sf /usr/bin/over-panel /usr/bin/overpanel
fi
if curl -fsSL "https://raw.githubusercontent.com/${GITHUB_REPO}/main/cli/over-panel.sh?t=$(date +%s)" -o /tmp/over-panel-pkg/over-panel.sh.cli 2>/dev/null && bash -n /tmp/over-panel-pkg/over-panel.sh.cli 2>/dev/null; then
  cp -f /tmp/over-panel-pkg/over-panel.sh.cli /usr/bin/over-panel
  chmod +x /usr/bin/over-panel
  ln -sf /usr/bin/over-panel /usr/bin/overpanel
fi

# the tunnel script updates itself as well, so the server may have a newer one than the package: never put an older one over it
_otv() { { grep -m1 -oE 'Over-Tun v[0-9.]+' "$1" 2>/dev/null || echo 0; } | grep -oE '[0-9][0-9.]*$'; }
_ot_was="$(_otv /usr/local/bin/over-tun)"
put_overtun() {
  [[ -s "$1" ]] && bash -n "$1" 2>/dev/null || return 0
  if [[ "$(printf '%s\n' "$(_otv "$1")" "$(_otv /usr/local/bin/over-tun)" | sort -V | tail -n 1)" == "$(_otv "$1")" ]]; then
    install -m 755 "$1" /usr/local/bin/over-tun
  else
    install -m 755 /usr/local/bin/over-tun "$1"
  fi
}
if [[ -f "${INSTALL_DIR}/over-tun.sh" ]]; then
  put_overtun "${INSTALL_DIR}/over-tun.sh"
  ln -sf /usr/local/bin/over-tun /usr/local/bin/overtun
  ln -sf /usr/local/bin/over-tun /usr/local/bin/Over-Tun
fi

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
  CUSTOM_PORT_YN="n"
  PANEL_PORT=""
  if [[ -t 0 ]]; then
    echo ""
    read -rp "Would you like to customize the Panel Port settings? (If not, a random port will be applied) [y/N]: " CUSTOM_PORT_YN || true
  fi

  if [[ "${CUSTOM_PORT_YN,,}" == "y" ]]; then
    read -rp "Please set up the panel port: " PANEL_PORT || true
    if ! [[ "$PANEL_PORT" =~ ^[0-9]+$ ]] || (( PANEL_PORT < 1 || PANEL_PORT > 65535 )); then
      PANEL_PORT=$((RANDOM % 40000 + 10000))
      echo -e "${YELLOW}Invalid port entered, using random port: ${PANEL_PORT}${PLAIN}"
    fi
  else
    PANEL_PORT=$((RANDOM % 40000 + 10000))
  fi

  echo -e "${YELLOW}Your Panel Port is: ${PANEL_PORT}${PLAIN}"

  GEN_USER=$(gen_random_string 10)
  GEN_PASS=$(gen_random_string 10)
  GEN_PATH=$(gen_random_string 18)

  OP_DB_FOLDER="$DB_DIR" OP_BIN_FOLDER="${INSTALL_DIR}/bin" "$INSTALL_DIR/over-panel" setting \
    -username "$GEN_USER" -password "$GEN_PASS" -port "$PANEL_PORT" -webBasePath "$GEN_PATH" >/dev/null 2>&1 || true

  echo -e "${GREEN}Port set successfully: ${PANEL_PORT}${PLAIN}"
  echo -e "${GREEN}Username and password updated successfully${PLAIN}"
  echo -e "${GREEN}Base URI path set successfully${PLAIN}"

  PUB_IP=$(curl -4 -fsSL --max-time 5 https://api.ipify.org 2>/dev/null || curl -4 -fsSL --max-time 5 https://ifconfig.me 2>/dev/null || hostname -I | awk '{print $1}')
  SCHEME="http"
  HOST_DISPLAY="$PUB_IP"
  SSL_STATUS="Not configured (HTTP only — configure later in Domains & SSL Studio)"

  SSL_CHOICE="4"
  if [[ -t 0 ]]; then
    echo ""
    echo -e "${CYAN}═══════════════════════════════════════════${PLAIN}"
    echo -e "${CYAN}     SSL Certificate Setup (RECOMMENDED)   ${PLAIN}"
    echo -e "${CYAN}═══════════════════════════════════════════${PLAIN}"
    echo -e "SSL is strongly recommended. Skip only if a reverse proxy"
    echo -e "or SSH tunnel handles TLS for you."
    echo -e "Let's Encrypt now supports both domains and IP addresses!"
    echo ""
    echo -e "Choose SSL certificate setup method:"
    echo -e "1. Let's Encrypt for Domain (90-day validity, auto-renews)"
    echo -e "2. Let's Encrypt for IP Address (6-day validity, auto-renews)"
    echo -e "3. Custom SSL Certificate (Path to existing files)"
    echo -e "4. Skip SSL (advanced — behind reverse proxy / SSH tunnel only)"
    echo -e "${YELLOW}Note: Options 1 & 2 require port 80 open. Option 3 requires manual paths.${PLAIN}"
    echo -e "${YELLOW}Note: Option 4 serves the panel over plain HTTP — only safe behind nginx/Caddy or an SSH tunnel.${PLAIN}"
    read -rp "Choose an option (default 2 for IP): " SSL_CHOICE || true
    SSL_CHOICE="${SSL_CHOICE:-2}"
  fi

  case "$SSL_CHOICE" in
    1)
      read -rp "Enter your domain pointing to ${PUB_IP}: " CERT_DOMAIN || true
      if [[ -n "${CERT_DOMAIN:-}" ]]; then
        read -rp "Port to use for ACME HTTP-01 listener (default 80): " ACME_PORT || true
        ACME_PORT="${ACME_PORT:-80}"
        if is_port_in_use "$ACME_PORT"; then
          echo -e "${RED}Port ${ACME_PORT} is already in use. Skipping SSL setup for now.${PLAIN}"
        elif install_acme; then
          CERT_DIR="/root/cert/${CERT_DOMAIN}"
          mkdir -p "$CERT_DIR"
          echo -e "${CYAN}Issuing domain certificate for ${CERT_DOMAIN}...${PLAIN}"
          if /root/.acme.sh/acme.sh --issue --server letsencrypt --standalone --httpport "$ACME_PORT" \
               --keylength ec-256 -d "$CERT_DOMAIN" --force && \
             /root/.acme.sh/acme.sh --install-cert -d "$CERT_DOMAIN" --ecc \
               --key-file "$CERT_DIR/privkey.pem" \
               --fullchain-file "$CERT_DIR/fullchain.pem" \
               --reloadcmd "systemctl restart over-panel 2>/dev/null || true"; then
            apply_panel_cert "$CERT_DIR/fullchain.pem" "$CERT_DIR/privkey.pem"
            SCHEME="https"
            HOST_DISPLAY="$CERT_DOMAIN"
            SSL_STATUS="Enabled and configured (Let's Encrypt Domain)"
            echo -e "${GREEN}✓ Let's Encrypt domain certificate configured successfully${PLAIN}"
          else
            echo -e "${YELLOW}⚠ Domain SSL issuance failed; continuing with HTTP.${PLAIN}"
          fi
        fi
      fi
      ;;
    2)
      echo -e "${CYAN}Using Let's Encrypt for IP certificate (shortlived profile)...${PLAIN}"
      read -rp "Is ${PUB_IP} the correct incoming public IPv4 address for this server? [Default y]: " CONFIRM_IP || true
      CONFIRM_IP="${CONFIRM_IP:-y}"
      CERT_IP="$PUB_IP"
      if [[ "${CONFIRM_IP,,}" != "y" ]]; then
        read -rp "Enter the public IPv4 address for this server: " CUSTOM_IP || true
        if [[ -n "${CUSTOM_IP:-}" ]]; then
          CERT_IP="$CUSTOM_IP"
        fi
      fi

      read -rp "Do you have an IPv6 address to include? (leave empty to skip): " CERT_IPV6 || true
      echo -e "${CYAN}Setting up Let's Encrypt IP certificate (shortlived profile)...${PLAIN}"
      echo -e "Note: IP certificates are valid for ~6 days and will auto-renew."
      echo -e "Default listener is port 80. If you choose another port, ensure external port 80 forwards to it."

      if install_acme; then
        read -rp "Port to use for ACME HTTP-01 listener (default 80): " ACME_PORT || true
        ACME_PORT="${ACME_PORT:-80}"
        echo -e "Using port ${ACME_PORT} for standalone validation."
        if is_port_in_use "$ACME_PORT"; then
          echo -e "${RED}Port ${ACME_PORT} is already in use. Skipping SSL setup for now.${PLAIN}"
        else
          echo -e "${GREEN}Port ${ACME_PORT} is free and ready for standalone validation.${PLAIN}"
          CERT_DIR="/root/cert/ip"
          mkdir -p "$CERT_DIR"
          ACME_DOMAINS=(-d "$CERT_IP")
          if [[ -n "${CERT_IPV6:-}" ]]; then
            ACME_DOMAINS+=(-d "$CERT_IPV6")
          fi

          echo -e "${CYAN}Issuing IP certificate for ${CERT_IP}...${PLAIN}"
          if /root/.acme.sh/acme.sh --issue --server letsencrypt --standalone --httpport "$ACME_PORT" \
               --keylength ec-256 --certificate-profile shortlived --days 6 "${ACME_DOMAINS[@]}" --force && \
             /root/.acme.sh/acme.sh --install-cert -d "$CERT_IP" --ecc \
               --key-file "$CERT_DIR/privkey.pem" \
               --fullchain-file "$CERT_DIR/fullchain.pem" \
               --reloadcmd "systemctl restart over-panel 2>/dev/null || true"; then
            apply_panel_cert "$CERT_DIR/fullchain.pem" "$CERT_DIR/privkey.pem"
            SCHEME="https"
            HOST_DISPLAY="$CERT_IP"
            SSL_STATUS="Enabled and configured (Let's Encrypt IP)"
            echo -e "${GREEN}IP certificate installed and configured successfully!${PLAIN}"
            echo -e "Certificate valid for ~6 days, auto-renews via acme.sh cron job."
            echo -e "${GREEN}✓ Let's Encrypt IP certificate configured successfully${PLAIN}"
          else
            echo -e "${YELLOW}⚠ IP SSL issuance failed (verify port ${ACME_PORT} is open); continuing with HTTP.${PLAIN}"
          fi
        fi
      fi
      ;;
    3)
      read -rp "Enter path to fullchain certificate (.pem/.crt): " CUSTOM_CERT || true
      read -rp "Enter path to private key (.pem/.key): " CUSTOM_KEY || true
      if [[ -f "${CUSTOM_CERT:-}" && -f "${CUSTOM_KEY:-}" ]]; then
        apply_panel_cert "$CUSTOM_CERT" "$CUSTOM_KEY"
        SCHEME="https"
        SSL_STATUS="Enabled and configured (Custom Certificate)"
        echo -e "${GREEN}✓ Custom SSL certificate configured successfully${PLAIN}"
      else
        echo -e "${YELLOW}⚠ Certificate or key file not found; continuing with HTTP.${PLAIN}"
      fi
      ;;
    *)
      echo -e "${YELLOW}Skipping SSL setup. You can enable it later in Domains & SSL Studio.${PLAIN}"
      ;;
  esac

  cat >"${DB_DIR}/install-result.env" <<EOF
USERNAME=${GEN_USER}
PASSWORD=${GEN_PASS}
PORT=${PANEL_PORT}
WEB_BASE_PATH=${GEN_PATH}
DATABASE=${DB_DIR}/over-panel.db
ACCESS_URL=${SCHEME}://${HOST_DISPLAY}:${PANEL_PORT}/${GEN_PATH}
EOF
  chmod 600 "${DB_DIR}/install-result.env"

  echo ""
  echo -e "${GREEN}═══════════════════════════════════════════${PLAIN}"
  echo -e "${GREEN}     Panel Installation Complete!          ${PLAIN}"
  echo -e "${GREEN}═══════════════════════════════════════════${PLAIN}"
  echo -e "Username:    ${YELLOW}${GEN_USER}${PLAIN}"
  echo -e "Password:    ${YELLOW}${GEN_PASS}${PLAIN}"
  echo -e "Port:        ${YELLOW}${PANEL_PORT}${PLAIN}"
  echo -e "WebBasePath: ${YELLOW}${GEN_PATH}${PLAIN}"
  echo -e "Database:    ${CYAN}SQLite (${DB_DIR}/over-panel.db)${PLAIN}"
  echo -e "Access URL:  ${CYAN}${SCHEME}://${HOST_DISPLAY}:${PANEL_PORT}/${GEN_PATH}${PLAIN}"
  echo -e "${GREEN}═══════════════════════════════════════════${PLAIN}"
  echo -e "${YELLOW}⚠ IMPORTANT: Save these credentials securely!${PLAIN}"
  echo -e "${YELLOW}⚠ SSL Certificate: ${SSL_STATUS}${PLAIN}"
  echo -e "Install result written to ${DB_DIR}/install-result.env (mode 600)."
  echo -e "Start migrating database..."
  OP_DB_FOLDER="$DB_DIR" OP_BIN_FOLDER="${INSTALL_DIR}/bin" "$INSTALL_DIR/over-panel" migrate >/dev/null 2>&1 || true
  echo -e "Migration done!"
else
  echo -e "${GREEN}Existing database detected — preserving credentials & migrating...${PLAIN}"
  OP_DB_FOLDER="$DB_DIR" OP_BIN_FOLDER="${INSTALL_DIR}/bin" "$INSTALL_DIR/over-panel" migrate >/dev/null 2>&1 || true
fi

echo -e "Setting up systemd unit..."
systemctl daemon-reload
systemctl enable over-panel overpanel-reseller-sync.timer overpanel-iplimit.timer overpanel-direct-watch.timer >/dev/null 2>&1 || true
systemctl restart over-panel
# === OP_V140_FULL_SYNC_START ===
OP_DIR="${INSTALL_DIR:-/usr/local/over-panel}"
OP_RAW="https://raw.githubusercontent.com/ibooplay/Over-Panel/main"
OP_BUST="$(date +%s)"
mkdir -p "${OP_DIR}/dist"
# _op_get <file in the repository> <file on the server> <text only this version has> <smallest size>
# A package of this version already holds every file, so this only fetches what is missing or older.
# On top of an earlier package every file is fetched; a version chosen by hand keeps its own files.
_op_get(){
  local r="$1" d="$2" m="${3:-}" z="${4:-100}"
  [[ -n "${REQ_TAG:-}" ]] && m=""
  if [[ -n "${REQ_TAG:-}" || "$PKG_TAG" == "$LATEST_TAG" ]] && [[ -f "$d" ]] && [[ $(wc -c < "$d" 2>/dev/null || echo 0) -ge "$z" ]] && { [[ -z "$m" ]] || grep -q "$m" "$d" 2>/dev/null; }; then return 0; fi
  if curl -fsSL --retry 5 "${OP_RAW}/${r}?t=${OP_BUST}" -o "${d}.tmp" && [[ $(wc -c < "${d}.tmp") -ge "$z" ]]; then
    mv -f "${d}.tmp" "$d"
  else
    rm -f "${d}.tmp"
    [[ -f "$d" ]] && echo -e "${YELLOW}⚠ ${r} could not be downloaded, the earlier one stays${PLAIN}" || true
  fi
}
_op_get "panel/ov_online_badge.js" "${OP_DIR}/ov_online_badge.js" "op-ot-wy" 100000
_op_get "panel/reseller_portal.html" "${OP_DIR}/reseller_portal.html" "opr_" 100000
_op_get "panel/sub_page.html" "${OP_DIR}/sub_page.html" "op-devices" 100000
_op_get "panel/openapi.json" "${OP_DIR}/dist/openapi.json" '"openapi"' 50000
cp -f "${OP_DIR}/dist/openapi.json" "${OP_DIR}/openapi.json" 2>/dev/null || true
_op_get "services/overpanel-reseller.py" "${OP_DIR}/overpanel-reseller.py" "portal_client_sessions" 50000
_op_get "services/overpanel-domains.py" "${OP_DIR}/overpanel-domains.py" "def bot_site" 10000
_op_get "services/overpanel-iplimit.py" "${OP_DIR}/overpanel-iplimit.py" "UNTIL_ADMIN" 10000
_op_get "services/overpanel-sessions.py" "${OP_DIR}/overpanel-sessions.py" "def report" 10000
_op_get "services/overtun-orchestrator.py" "${OP_DIR}/overtun-orchestrator.py" "def _askpass" 30000
_op_get "services/overpanel-salesbot.py" "${OP_DIR}/overpanel-salesbot.py" "refresh </dev/null" 30000
_op_get "services/overpanel-online-api.py" "${OP_DIR}/overpanel-online-api.py" "ensure_local_proxy" 20000
_op_get "services/overpanel-tgproxy.py" "${OP_DIR}/overpanel-tgproxy.py" "def ports" 10000
_op_get "services/overpanel-online-api.service" "${OP_DIR}/overpanel-online-api.service" "overpanel-online-api.py" 50
_op_get "services/overpanel-direct.py" "${OP_DIR}/overpanel-direct.py" "abroad" 10000
_op_get "services/overpanel-smart-engine.py" "${OP_DIR}/overpanel-smart-engine.py" "" 5000
_op_get "services/universal-db-migrator.py" "${OP_DIR}/universal-db-migrator.py" "" 5000
_op_get "cli/over-panel.sh" "${OP_DIR}/over-panel.sh" "cli/over-panel.sh" 50000
_op_get "cli/over-tun.sh" "${OP_DIR}/over-tun.sh" "overtun-guard" 100000
_op_get "bot/overal-salesbot.zip" "${OP_DIR}/overal-salesbot.zip" "" 1000000
[[ -s "${OP_DIR}/overpanel-online-api.py" ]] && install -m 755 "${OP_DIR}/overpanel-online-api.py" /usr/local/bin/overpanel-online-api.py
[[ -s "${OP_DIR}/overpanel-online-api.service" ]] && cp -f "${OP_DIR}/overpanel-online-api.service" /etc/systemd/system/overpanel-online-api.service
chmod 755 "${OP_DIR}"/*.py "${OP_DIR}"/*.sh 2>/dev/null || true
put_overtun "${OP_DIR}/over-tun.sh"
# tunnels of this server take over what a newer tunnel script brings (their users are cut off for a few seconds)
if [[ "$(_otv /usr/local/bin/over-tun)" != "$_ot_was" ]] && { [[ -f /etc/overtun/tunnel.env ]] || compgen -G '/etc/overtun/tunnels/*/tunnel.env' >/dev/null; }; then
  echo -e "${CYAN}Updating the tunnels of this server to Over-Tun v$(_otv /usr/local/bin/over-tun)...${PLAIN}"
  /usr/local/bin/over-tun migrate </dev/null 2>&1 | grep -E 'OK:|REMOVED|WARNING|ERROR' || true
  [[ -f /etc/overtun/web.conf ]] && /usr/local/bin/over-tun panel-refresh </dev/null >/dev/null 2>&1 || true
fi
# the number `over-panel -v` prints follows the installed version (same length, one place, checked afterwards)
if [[ "$PKG_TAG" != "$LATEST_TAG" ]] && command -v python3 >/dev/null 2>&1; then
  python3 - "${OP_DIR}/over-panel" "${LATEST_TAG#v}" <<'PY' || true
import os, re, shutil, subprocess, sys
path, new = sys.argv[1], sys.argv[2]
ask = lambda f: subprocess.run([f, "-v"], capture_output=True, text=True, timeout=20).stdout.strip()
old = ask(path)
if re.fullmatch(r"\d+\.\d+\.\d+", old) and old != new and len(old) == len(new):
    data = open(path, "rb").read()
    at = [m.start() for m in re.finditer(re.escape(old.encode()), data) if data[m.start() - 1:m.start()] == b"\0" and data[m.end():m.end() + 1].isalpha()]
    if len(at) == 1:
        tmp = path + ".new"
        shutil.copy2(path, tmp)
        with open(tmp, "r+b") as f:
            f.seek(at[0]); f.write(new.encode())
        if ask(tmp) == new:
            os.replace(tmp, path)
        else:
            os.remove(tmp)
PY
fi
systemctl daemon-reload >/dev/null 2>&1 || true
systemctl enable --now nginx >/dev/null 2>&1 || true
if have nginx && ! systemctl is-active --quiet nginx; then
  # the untouched welcome page of nginx keeps it from starting when another program has port 80 or IPv6 is switched off
  _own="$(dpkg-query -W -f='${Conffiles}\n' nginx-common 2>/dev/null | awk '$1 == "/etc/nginx/sites-available/default" {print $2}' || true)"
  if [[ -n "$_own" && -L /etc/nginx/sites-enabled/default && "$_own" == "$(md5sum </etc/nginx/sites-available/default 2>/dev/null | cut -d' ' -f1)" ]]; then
    rm -f /etc/nginx/sites-enabled/default
  fi
  systemctl restart nginx >/dev/null 2>&1 || true
  dpkg --configure -a </dev/null >/dev/null 2>&1 || true   # its package stayed half installed because of that
fi
systemctl enable over-panel overpanel-online-api.service overpanel-reseller-sync.timer overpanel-iplimit.timer overpanel-direct-watch.timer >/dev/null 2>&1 || true
systemctl restart overpanel-online-api.service >/dev/null 2>&1 || true
sleep 2
if [[ -f /etc/nginx/conf.d/overpanel-online-badge.conf ]]; then
  sed -i 's|/__ov_badge\.js?v=[^"]*|/__ov_badge.js?v='"${LATEST_TAG:-v1.7.5}-${OP_BUST}"'|g' /etc/nginx/conf.d/overpanel-online-badge.conf 2>/dev/null || true
  nginx -t >/dev/null 2>&1 && systemctl reload nginx >/dev/null 2>&1 || true
fi
python3 "${OP_DIR}/overpanel-domains.py" refresh </dev/null >/dev/null 2>&1 || true
[[ -f /etc/overal/config.php ]] && python3 "${OP_DIR}/overpanel-salesbot.py" private-panel </dev/null >/dev/null 2>&1 || true
systemctl restart over-panel >/dev/null 2>&1 || true
echo "${LATEST_TAG:-v1.7.5}" > "${OP_DIR}/VERSION" 2>/dev/null || true
# === OP_V140_FULL_SYNC_END ===
CACHE_VER="${LATEST_TAG}-$(date +%s)"
if [[ -f /usr/local/bin/overpanel-online-api.py ]]; then
  sed -i -E "s/__ov_badge\.js\?v=[A-Za-z0-9._-]+/__ov_badge.js?v=${CACHE_VER}/g" /usr/local/bin/overpanel-online-api.py 2>/dev/null || true
  sed -i 's/public, max-age=31536000, immutable/no-cache, must-revalidate/g' /usr/local/bin/overpanel-online-api.py /etc/nginx/conf.d/overpanel-online-badge.conf 2>/dev/null || true
  sed -i -E "s/__ov_badge\.js\?v=[A-Za-z0-9._-]+/__ov_badge.js?v=${CACHE_VER}/g" /etc/nginx/conf.d/overpanel-online-badge.conf 2>/dev/null || true
  systemctl restart overpanel-online-api.service >/dev/null 2>&1 || true
  nginx -t >/dev/null 2>&1 && systemctl reload nginx >/dev/null 2>&1 || true
fi
systemctl start overpanel-reseller-sync.timer overpanel-iplimit.timer overpanel-direct-watch.timer >/dev/null 2>&1 || true
rm -rf /tmp/over-panel-pkg

# Does a visitor really get the new interface? nginx puts it in (port 12054), iptables leads the port of the panel there.
op_set() { sqlite3 "${DB_DIR}/over-panel.db" "SELECT value FROM settings WHERE key='$1' LIMIT 1" 2>/dev/null || true; }
page_ok() { { curl -sk -m 5 --noproxy '*' "http://127.0.0.1:12054$1"; curl -sk -m 5 --noproxy '*' "https://127.0.0.1:12054$1"; } 2>/dev/null | grep -q '__ov_badge'; }
way_ok() { iptables -t nat -S OV_PANEL_PROXY 2>/dev/null | grep -q -- "--dport $1 .*12054"; }
UI_PORT="$(op_set webPort)"; UI_PORT="${UI_PORT:-2053}"
UI_PATH="$(op_set webBasePath)"; UI_PATH="/${UI_PATH#/}"; UI_PATH="${UI_PATH%/}/"
UI_PAGE=0; UI_WAY=0
for _n in $(seq 1 15); do
  page_ok "$UI_PATH" && UI_PAGE=1 || UI_PAGE=0
  way_ok "$UI_PORT" && UI_WAY=1 || UI_WAY=0
  [[ "$UI_PAGE$UI_WAY" == 11 || "$UI_PORT" == 12054 ]] && break
  sleep 3
done

echo -e "${GREEN}Over-Panel ${LATEST_TAG} installation finished, it is running now...${PLAIN}"
print_control_menu
if [[ "$UI_PAGE$UI_WAY" != 11 && "$UI_PORT" != 12054 ]]; then
  echo -e ""
  echo -e "${RED}⚠ The panel runs, but it would show its old look:${PLAIN}"
  if ! have nginx; then
    echo -e "${YELLOW}  nginx could not be installed.${PLAIN}"; grep -E '^(E|W):' "$APT_LOG" 2>/dev/null | tail -n 3 || true
  elif ! systemctl is-active --quiet nginx; then
    echo -e "${YELLOW}  nginx does not start:${PLAIN}"; { nginx -t 2>&1 || true; } | tail -n 3
  elif ! have iptables; then
    echo -e "${YELLOW}  iptables could not be installed.${PLAIN}"; grep -E '^(E|W):' "$APT_LOG" 2>/dev/null | tail -n 3 || true
  elif [[ "$UI_PAGE" == 1 ]]; then
    echo -e "${YELLOW}  this server does not let iptables redirect port ${UI_PORT}. The new interface answers on port 12054 instead: same address, 12054 in place of ${UI_PORT}.${PLAIN}"
  else
    echo -e "${YELLOW}  its interface does not answer: systemctl status overpanel-online-api${PLAIN}"
  fi
  echo -e "${YELLOW}  Once that is solved, run this command again; clients and settings stay:${PLAIN}"
  echo -e "  bash <(curl -Ls https://raw.githubusercontent.com/${GITHUB_REPO}/main/install.sh)"
elif [[ "$IS_UPGRADE" -eq 0 && -s "${DB_DIR}/install-result.env" ]]; then
  echo -e "Access URL:  ${CYAN}$(sed -n 's/^ACCESS_URL=//p' "${DB_DIR}/install-result.env")${PLAIN}"
fi
