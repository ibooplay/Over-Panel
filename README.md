<p align="center">
  <img src="media/logo.png" width="126" alt="Over-Panel Logo">
</p>

<h1 align="center">Over-Panel</h1>

<p align="center">
  <strong>Independent, High-Performance Xray-Core Management Panel with Gaming Tunnels, Smart Direct, Reseller Portal & Live Subscription Customizer</strong>
</p>

<p align="center">
  <a href="https://github.com/ibooplay/Over-Panel/releases/latest">
    <img src="https://img.shields.io/github/v/release/ibooplay/Over-Panel?style=for-the-badge&color=e2be5b&label=Release" alt="Latest Release">
  </a>
  <a href="https://github.com/ibooplay/Over-Panel/releases">
    <img src="https://img.shields.io/github/downloads/ibooplay/Over-Panel/total?style=for-the-badge&color=38bdf8&label=Downloads" alt="Total Downloads">
  </a>
  <a href="https://github.com/ibooplay/Over-Panel/stargazers">
    <img src="https://img.shields.io/github/stars/ibooplay/Over-Panel?style=for-the-badge&color=34d399&label=Stars" alt="GitHub Stars">
  </a>
  <a href="https://t.me/it4ebii">
    <img src="https://img.shields.io/badge/Telegram-@it4ebii-26A5E4?style=for-the-badge&logo=telegram&logoColor=white" alt="Telegram">
  </a>
</p>

<p align="center">
  <strong>English</strong> &nbsp;|&nbsp; <a href="README.fa.md">فارسی (Persian)</a>
</p>

---

## Quick Install & Update

Run the following one-line command as `root` on **Ubuntu 20.04 / 22.04 / 24.04** or **Debian 11 / 12** (`amd64` / `arm64`):

```bash
bash <(curl -Ls https://raw.githubusercontent.com/ibooplay/Over-Panel/main/install.sh)
```

To update an existing installation without touching your database or clients:

```bash
bash <(curl -Ls https://raw.githubusercontent.com/ibooplay/Over-Panel/main/update.sh)
```

---

## Key Features

- **Full Multi-Protocol Xray-Core Engine:** VLESS (REALITY / XTLS-Vision / XHTTP / WebSocket / gRPC), VMess, Trojan, Shadowsocks 2022, WireGuard, AmneziaWG, Hysteria2, and TUIC v5.
- **Over-Tun v6.0 Smart Tunnel Studio:** Built-in low-latency multi-server tunneling studio (FRP, WireGuard, udp2raw FakeTCP, WSS) with automated ping/throughput benchmarking and spoof controls.
- **Smart Direct & Gaming WireGuard:** Dedicated direct/gaming protocol detection, instant `.conf` file generation, and automated 3-minute watchdog (`overpanel-direct-watch.timer`).
- **Built-in Reseller Portal (`/reseller`):** Multi-reseller accounts with quota & expiry auto-enforcement, 2FA security, announcements, and per-reseller subscription branding.
- **Owner Live Subscription Customizer (`/panel/sub-customizer`):** Real-time mobile & desktop simulator to customize brand name, logo, 6 subscription themes, Telegram support & channel buttons, notice banners, QR visibility, and custom footer.
- **Multi-Service Domains & Auto SSL:** Separate HTTPS domains & Let's Encrypt certificates for the Main Panel, Subscription Server, Reseller Portal, Sales Bot, and OverPay gateway.
- **Executive UI — 6 Themes & 10 Languages:** Royal Gold, Cyber Cyan, Emerald, Crimson, Amethyst, and Pearl Ivory light theme with instant RTL/LTR switching (including Login screen language & theme dock).
- **High-Speed Architecture:** Go in-memory sub-page & SHA-256 admin session caching, immutable static asset headers, SQLite WAL + memory temp store, and O(1) memoized DOM rendering.
- **Over-Backup & Universal Migrator:** Branded `Over-Backup.db` export plus cross-panel SQLite auto-migration.

---

## CLI Management

| Command | Description |
|---|---|
| `over-panel` | Open interactive Over-Panel management menu (start/stop/restart/reset/logs) |
| `over-tun` | Open Over-Tun v6.0 tunnel CLI studio |
| `systemctl status over-panel` | Check live panel service status |
| `cat /etc/over-panel/install-result.env` | View generated initial login credentials & access URL |

---

## Support Over-Panel Development

Your support directly accelerates new releases, gaming tunnel tuning, and dedicated test infrastructure. After transferring, you can send your transaction receipt directly to [@it4ebii](https://t.me/it4ebii).

| Network | Asset | Wallet Address |
|---|---|---|
| **TON Network** | `TON` | `UQBOw57E94cp05dq5JHrdJAdYEG5I0FxSj6gMRlDGu6jaRwV` |
| **TRON (TRC20)** | `TRX` | `TFVPGs4Qd3xJ3JysvrPMzPJqokPSefb2D9` |
| **TRON (TRC20)** | `USDT` | `TFWsZ269NENVV4BHMEaM9gJ8jGgee92voz` |
| **BNB Smart Chain (BEP20)** | `BNB` | `0x3c1ec67272F12A538E714CaBb74e079A115E1f7f` |

---

<p align="center">
  Built with care for speed, stability, and full independence · <a href="https://t.me/it4ebii">@it4ebii</a>
</p>
