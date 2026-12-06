[English](README.md) | [فارسی](README.fa.md) | [Changelog](CHANGELOG.md) | [API](API.md)

<p align="center">
  <picture>
    <img alt="Over-Panel" src="./media/logo.png" width="220">
  </picture>
</p>

<div align="center">

# Over-Panel

**Advanced High-Speed Web Panel • Built on Xray-Core**  
**Powered by Over-Tun v6.0 Gaming Tunnels, Smart Direct, Reseller Portal & Live Subscription Customizer**

[![Release](https://img.shields.io/github/v/release/ibooplay/Over-Panel.svg?style=flat-square&color=e2be5b)](https://github.com/ibooplay/Over-Panel/releases)
[![Downloads](https://img.shields.io/github/downloads/ibooplay/Over-Panel/total.svg?style=flat-square&color=38bdf8)](https://github.com/ibooplay/Over-Panel/releases)
[![Stars](https://img.shields.io/github/stars/ibooplay/Over-Panel.svg?style=flat-square&color=34d399)](https://github.com/ibooplay/Over-Panel/stargazers)
[![License](https://img.shields.io/badge/License-All%20Rights%20Reserved-a78bfa.svg?style=flat-square)](LICENSE)
[![Telegram](https://img.shields.io/badge/Telegram-@it4ebii-26A5E4.svg?style=flat-square&logo=telegram&logoColor=white)](https://t.me/it4ebii)

</div>

> **Disclaimer:** This project is developed strictly for network administration, learning, and personal communication. Please do not use it for illegal purposes. Users are solely responsible for compliance with applicable laws.

**If you find this project useful, please consider giving it a star** :star2:

**USDT (TRC20):** `TFWsZ269NENVV4BHMEaM9gJ8jGgee92voz`

---

## Quick Install & Upgrade

Run the following command as `root` on your server:

```sh
bash <(curl -Ls [https://raw.githubusercontent.com/ibooplay/Over-Panel/main/install.sh](https://raw.githubusercontent.com/ibooplay/Over-Panel/main/install.sh))
```

To update an existing installation while preserving your database, clients, and settings:

```sh
bash <(curl -Ls [https://raw.githubusercontent.com/ibooplay/Over-Panel/main/update.sh](https://raw.githubusercontent.com/ibooplay/Over-Panel/main/update.sh))
```

---

## SSL Certificates & Multi-Domain

<details>
  <summary>Click for SSL certificate & multi-domain setup details</summary>

### 1. Domains & SSL Studio (Built-in)

**Over-Panel** allows assigning dedicated domains and SSL certificates per service:

- Dedicated **Main Panel** domain
- Separate **Subscription** links domain
- Dedicated **Reseller Portal (`/reseller`)** domain
- **Sales Bot** and **Payment Gateway** domains

### 2. Automatic SSL with ACME (During Install or CLI)

1. Make sure your domain's `A` record points to your server IP and port `80` is free.
2. Select **Let's Encrypt** during `install.sh` or run `over-panel` in your terminal.
3. Certificates are stored under `/root/cert/<your-domain>/` and applied to the panel automatically.

### 3. Manual Certificate via Certbot

```sh
apt-get install certbot -y
certbot certonly --standalone --agree-tos --register-unsafely-without-email -d yourdomain.com
certbot renew --dry-run
```

</details>

---

## Manual Install & Upgrade

<details>
  <summary>Click for manual release installation details</summary>

#### Steps

1. Download the latest release archive directly from GitHub:

```sh
ARCH=$(uname -m)
case "${ARCH}" in
  x86_64|amd64) OP_ARCH="amd64" ;;
  aarch64|arm64) OP_ARCH="arm64" ;;
  *) echo "Unsupported arch: ${ARCH}"; exit 1 ;;
esac

wget -O over-panel-linux-${OP_ARCH}.tar.gz \
  [https://github.com/ibooplay/Over-Panel/releases/latest/download/over-panel-linux-$](https://github.com/ibooplay/Over-Panel/releases/latest/download/over-panel-linux-$){OP_ARCH}.tar.gz
```

2. Extract the package, set executable permissions, and start the `systemd` service:

```sh
systemctl stop over-panel 2>/dev/null || true
rm -rf /tmp/op-manual && mkdir -p /tmp/op-manual /usr/local/over-panel /etc/over-panel
tar -xzf over-panel-linux-${OP_ARCH}.tar.gz -C /tmp/op-manual
cp -rf /tmp/op-manual/over-panel/* /usr/local/over-panel/
chmod +x /usr/local/over-panel/over-panel /usr/local/over-panel/bin/xray-linux-* 2>/dev/null || true
cp -f /usr/local/over-panel/over-panel.sh /usr/bin/over-panel && chmod +x /usr/bin/over-panel
cp -f /usr/local/over-panel/over-tun.sh /usr/local/bin/over-tun && chmod +x /usr/local/bin/over-tun
systemctl daemon-reload
systemctl enable --now over-panel
```

</details>

---

## Nginx Reverse Proxy

<details>
  <summary>Click for Nginx reverse proxy & subscription subpath configuration</summary>

#### Main Panel Reverse Proxy

```nginx
location / {
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header Host $http_host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header Range $http_range;
    proxy_set_header If-Range $http_if_range;
    proxy_redirect off;
    proxy_pass [http://127.0.0.1:2053](http://127.0.0.1:2053);
}
```

#### Subscription Subpath (`/sub`)

- Ensure the subscription URI path in panel settings matches the Nginx location block.

```nginx
location /sub {
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header Host $http_host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header Range $http_range;
    proxy_set_header If-Range $http_if_range;
    proxy_redirect off;
    proxy_pass [http://127.0.0.1:2053](http://127.0.0.1:2053);
}
```

</details>

---

## CLI Commands & Services

<details>
  <summary>Click to view CLI management commands and systemd timers</summary>

| Command | Description |
|---|---|
| `over-panel` | Open interactive panel management menu |
| `over-tun` | Open Over-Tun v6.0 gaming tunnel CLI menu |
| `systemctl status over-panel` | Check main panel service status |
| `systemctl status overpanel-direct-watch.timer` | Check Smart Direct 3-minute auto-heal watchdog |
| `cat /etc/over-panel/install-result.env` | Display initial username, password, and access URL |

</details>

---

## Recommended Operating Systems

- Ubuntu 20.04 / 22.04 / 24.04 LTS
- Debian 11 / 12

## Supported Architectures

<details>
  <summary>Click for supported CPU architecture details</summary>

- **amd64 (`x86_64`)**: Fully supported and available in the official GitHub Release for Linux VPS and dedicated servers.
- **arm64 (`aarch64`)**: Installer architecture detection ready (ARM64 release builds planned for upcoming versions).

</details>

## Languages

Over-Panel supports **10 languages** with instant RTL/LTR switching and a built-in language & theme dock on the login screen:

- English
- Persian (فارسی)
- Arabic
- Turkish
- Russian
- Chinese
- Spanish
- French
- German
- Ukrainian

---

## Features

- **Full Xray-Core Protocol Suite:** Complete support for VLESS (REALITY / XTLS-Vision / XHTTP / WS / gRPC), VMess, Trojan, Shadowsocks 2022, WireGuard, AmneziaWG, Hysteria2, and TUIC v5.
- **Over-Tun v6.0 Studio:** Low-latency multi-server gaming tunnel studio with live latency/throughput diagnostics and spoof controls.
- **Smart Direct & Gaming:** Instant WireGuard and AmneziaWG `.conf` generation backed by a 3-minute auto-heal watchdog (`overpanel-direct-watch.timer`).
- **Reseller Portal (`/reseller`):** Multi-reseller management with automated quota and expiry enforcement (`overpanel-reseller-sync.timer`), 2FA, and per-reseller subscription branding.
- **Live Owner Sub Customizer (`/panel/sub-customizer`):** Real-time mobile and desktop preview, 6 subscription themes, Telegram support & channel links, notice banner, QR visibility toggle, and custom footer text.
- **Tunnel-Aware IP & HWID Limits:** Accurate concurrent connection enforcement compatible with tunneled setups via `overpanel-iplimit.timer`.
- **6 Luxury Themes:** Gold, Cyan, Emerald, Crimson, Amethyst, and Ivory light theme.
- **High-Performance Architecture:** Go in-memory subscription page & SHA-256 session caching, SQLite WAL + memory pragmas, and optimized UI rendering.

---

## Support & Crypto Wallets

If you'd like to support ongoing development of **Over-Panel**, you can contribute via the wallets below and send your transaction receipt to [@it4ebii](https://t.me/it4ebii):

| Asset | Network | Wallet Address |
|---|---|---|
| **TON** | TON Network | `UQBOw57E94cp05dq5JHrdJAdYEG5I0FxSj6gMRlDGu6jaRwV` |
| **TRX** | TRON (TRC20) | `TFVPGs4Qd3xJ3JysvrPMzPJqokPSefb2D9` |
| **USDT** | TRON (TRC20) | `TFWsZ269NENVV4BHMEaM9gJ8jGgee92voz` |
| **BNB** | BNB Smart Chain (BEP20) | `0x3c1ec67272F12A538E714CaBb74e079A115E1f7f` |

---

## Star History

<div align="center">
<a href="https://www.star-history.com/#ibooplay/Over-Panel&Date">
 <picture>
   <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=ibooplay/Over-Panel&type=Date&theme=dark" />
   <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=ibooplay/Over-Panel&type=Date" />
   <img alt="Star History Chart" src="https://api.star-history.com/svg?repos=ibooplay/Over-Panel&type=Date" />
 </picture>
</a>
</div>

---

## License

Copyright © 2026 **Over-Panel (ibooplay)**. All Rights Reserved.  
See the [LICENSE](LICENSE) file for terms of use and restrictions.
