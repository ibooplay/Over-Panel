- **All-Games WireGuard & FakeTCP:** Auto-enable --fix-gro, persistent ethtool offload disable, and kernel WireGuard sync.

# Changelog

All notable changes to **Over-Panel** are documented in this file.

## [v1.0.0] - 2026-12-06
- **Core Xray-Core Suite:** Support for VLESS (REALITY / XTLS-Vision / XHTTP / WS / gRPC), VMess, Trojan, Shadowsocks 2022, WireGuard, AmneziaWG, Hysteria2, and TUIC v5.
- **Over-Tun v6.0 Studio:** Built-in low-latency multi-server gaming tunnel studio with live latency/throughput testing and spoof controls.
- **Smart Direct & Gaming:** Instant WireGuard/AmneziaWG `.conf` generation and 3-minute auto-heal watchdog (`overpanel-direct-watch.timer`).
- **Reseller Portal (`/reseller`):** Multi-reseller management with quota & expiry enforcement, 2FA, and per-reseller subscription branding.
- **Owner Sub Customizer (`/panel/sub-customizer`):** Live mobile/desktop preview, 6 subscription themes, Telegram support & channel links, notice banner, QR visibility, and custom footer.
- **Support & Wallets (`/panel/support`):** Dedicated support & crypto wallet page (`TON`, `TRX`, `USDT TRC20`, `BNB BEP20`) with QR codes and receipt delivery to `@it4ebii`.
- **Performance & UI:** Go in-memory sub-page & SHA-256 session caching, SQLite WAL + memory pragmas, 6 themes (including Ivory light theme), and 10 languages.
