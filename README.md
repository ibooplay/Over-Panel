<div align="center">

<img src="media/logo.png" width="120" alt="Over-Panel Logo">

# Over-Panel

**Advanced Xray-Core Management Panel with Gaming Tunnels, Smart Direct, Reseller Portal & Live Subscription Customizer**

[![Release](https://img.shields.io/github/v/release/ibooplay/Over-Panel?style=flat-square&color=e2be5b)](https://github.com/ibooplay/Over-Panel/releases)
[![Downloads](https://img.shields.io/github/downloads/ibooplay/Over-Panel/total?style=flat-square&color=38bdf8)](https://github.com/ibooplay/Over-Panel/releases)
[![Stars](https://img.shields.io/github/stars/ibooplay/Over-Panel?style=flat-square&color=34d399)](https://github.com/ibooplay/Over-Panel/stargazers)
[![License](https://img.shields.io/badge/License-All%20Rights%20Reserved-a78bfa?style=flat-square)](LICENSE)
[![Telegram](https://img.shields.io/badge/Telegram-@it4ebii-26A5E4?style=flat-square&logo=telegram&logoColor=white)](https://t.me/it4ebii)

[English](README.md) · [فارسی](README.fa.md) · [Changelog](CHANGELOG.md) · [API](API.md)

</div>

---

## Quick Install

Install on **Ubuntu 20.04 / 22.04 / 24.04** or **Debian 11 / 12** (`amd64` / `arm64`) as `root`:

```bash
bash <(curl -Ls [https://raw.githubusercontent.com/ibooplay/Over-Panel/main/install.sh](https://raw.githubusercontent.com/ibooplay/Over-Panel/main/install.sh))
```

Update an existing installation while keeping your database and clients intact:

```bash
bash <(curl -Ls [https://raw.githubusercontent.com/ibooplay/Over-Panel/main/update.sh](https://raw.githubusercontent.com/ibooplay/Over-Panel/main/update.sh))
```

---

## Features

- **Multi-Protocol Xray-Core:** VLESS (REALITY / XTLS-Vision / XHTTP / WS / gRPC), VMess, Trojan, Shadowsocks 2022, WireGuard, AmneziaWG, Hysteria2, and TUIC v5.
- **Over-Tun v6.0:** Low-latency multi-server gaming tunnel studio with live latency/throughput checks and spoof controls.
- **Smart Direct:** Gaming/direct WireGuard & AmneziaWG `.conf` export with automated 3-minute watchdog (`overpanel-direct-watch.timer`).
- **Reseller Portal (`/reseller`):** Multi-reseller management, quota & expiry enforcement, 2FA, and custom sub branding.
- **Owner Sub Customizer (`/panel/sub-customizer`):** Live mobile/desktop preview, 6 sub themes, Telegram support & channel links, notice banner, QR toggle, and custom footer.
- **Multi-Domain & SSL:** Dedicated domains and certificates for the main panel, subscription links, reseller portal, sales bot, and payment gateway.
- **6 Themes & 10 Languages:** Gold, Cyan, Emerald, Crimson, Amethyst, and Ivory light theme with instant RTL/LTR and login screen language/theme dock.
- **High Performance:** Go in-memory sub-page & SHA-256 session caching, SQLite WAL + memory pragmas, and O(1) memoized UI updates.

---

## CLI Commands

| Command | Description |
|---|---|
| `over-panel` | Open interactive panel management menu |
| `over-tun` | Open Over-Tun v6.0 CLI menu |
| `systemctl status over-panel` | Check panel service status |
| `cat /etc/over-panel/install-result.env` | Show initial panel credentials & URL |

---

## Support & Crypto Wallets

If Over-Panel helps your workflow, you can support ongoing development via crypto and send your transaction receipt to [@it4ebii](https://t.me/it4ebii).

| Asset | Network | Wallet Address |
|---|---|---|
| **TON** | TON Network | `UQBOw57E94cp05dq5JHrdJAdYEG5I0FxSj6gMRlDGu6jaRwV` |
| **TRX** | TRON (TRC20) | `TFVPGs4Qd3xJ3JysvrPMzPJqokPSefb2D9` |
| **USDT** | TRON (TRC20) | `TFWsZ269NENVV4BHMEaM9gJ8jGgee92voz` |
| **BNB** | BNB Smart Chain (BEP20) | `0x3c1ec67272F12A538E714CaBb74e079A115E1f7f` |

---

## License

Copyright © 2026 **Over-Panel (ibooplay)**. All Rights Reserved.  
See the [LICENSE](LICENSE) file for terms of use and restrictions.
