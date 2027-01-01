<p align="center">
  <img src="docs/images/banner-en.webp" alt="Over-Panel: your Xray server, customers, resellers and Telegram sales bot in one panel" width="100%">
</p>

<p align="center">
  <a href="docs/releases/v1.7.7.md"><img src="https://img.shields.io/badge/version-1.7.7-d6a63a?style=flat-square&labelColor=1b1d22" alt="Latest release"></a>
  <a href="https://github.com/ibooplay/Over-Panel/releases"><img src="https://img.shields.io/github/downloads/ibooplay/Over-Panel/total?style=flat-square&label=downloads&labelColor=1b1d22&color=d6a63a" alt="Downloads"></a>
  <a href="https://github.com/ibooplay/Over-Panel/stargazers"><img src="https://img.shields.io/github/stars/ibooplay/Over-Panel?style=flat-square&label=stars&labelColor=1b1d22&color=d6a63a" alt="Stars"></a>
  <a href="https://t.me/OveralTeam"><img src="https://img.shields.io/badge/telegram-OveralTeam-d6a63a?style=flat-square&labelColor=1b1d22&logo=telegram&logoColor=white" alt="Telegram channel"></a>
</p>

<p align="center">
  <b>English</b> &nbsp;|&nbsp;
  <a href="README.fa.md">فارسی</a> &nbsp;|&nbsp;
  <a href="docs/guide.md">Guide</a> &nbsp;|&nbsp;
  <a href="docs/API.md">API</a> &nbsp;|&nbsp;
  <a href="CHANGELOG.md">Changelog</a>
</p>

## Install

Run this as `root` on a fresh Ubuntu 20.04+ or Debian 11+ server (amd64):

```sh
bash <(curl -Ls https://raw.githubusercontent.com/ibooplay/Over-Panel/main/install.sh)
```

The installer prints the address, user name and password at the end. To update later, with every client and setting kept:

```sh
bash <(curl -Ls https://raw.githubusercontent.com/ibooplay/Over-Panel/main/update.sh)
```

## A look inside

<details>
<summary><b>Overview</b>: load, speed and connections of the server, live</summary>
<br>
<img src="docs/images/overview-en.webp" alt="Overview" width="100%">
</details>

<details>
<summary><b>Clients</b>: who is online, who is about to run out, one window to charge them</summary>
<br>
<img src="docs/images/clients-en.webp" alt="Clients" width="100%">
</details>

<details>
<summary><b>Inbounds</b>: every port and protocol, with the tunnel addresses users connect through</summary>
<br>
<img src="docs/images/inbounds-en.webp" alt="Inbounds" width="100%">
</details>

<details>
<summary><b>WARP</b>: one switch sends all traffic, or only chosen sites, out through Cloudflare</summary>
<br>
<img src="docs/images/warp-en.webp" alt="WARP" width="100%">
</details>

<details>
<summary><b>Telegram proxy</b>: your own channel on top, and who is online</summary>
<br>
<img src="docs/images/telegram-en.webp" alt="Telegram proxy" width="100%">
</details>

<details>
<summary><b>Resellers</b>: each one gets a quota, a deadline and a private portal</summary>
<br>
<img src="docs/images/resellers-en.webp" alt="Resellers" width="100%">
</details>

<details>
<summary><b>Reseller API</b>: resellers connect their own sales bot with an address and a key</summary>
<br>
<img src="docs/images/api-en.webp" alt="Reseller API" width="100%">
</details>

<details>
<summary><b>On the phone</b>: the panel, next to the mini app customers get inside Telegram</summary>
<br>
<img src="docs/images/phones-en.webp" alt="On the phone" width="100%">
</details>

<details>
<summary><b>Six themes</b>: one of them light, in eleven languages with right-to-left support</summary>
<br>
<img src="docs/images/themes.webp" alt="Six themes" width="100%">
</details>

## What it does

| | |
| :-- | :-- |
| **Protocols** | VLESS (Reality, Vision, XHTTP, WebSocket, gRPC), VMess, Trojan, Shadowsocks 2022, Hysteria2, TUIC v5, WireGuard, AmneziaWG, MTProto |
| **Telegram proxy** | Ready in seconds, with your own sponsored channel, a limit of people, traffic and days, all on one port, and live numbers of people and connections |
| **Clients** | Volume, days and device limits, start on first use, groups, bulk actions, connection history with device and IP, a branded subscription page with QR codes |
| **Resellers** | Own portal and address, quota and deadline, two-factor login, own look for the subscription page, API for their bot |
| **Sales bot** | Sells and renews in Telegram by card, wallet or online gateway, with a mini app, agents, discounts, tickets and backups. Also works with 3x-ui, Marzban and PasarGuard servers |
| **Tunnels** | Over-Tun for gaming and Iran to abroad routes, which changes its way by itself when it is cut, direct WireGuard and AmneziaWG files, addresses per inbound |
| **Domains and SSL** | A separate domain for the panel, portal, subscriptions and bot, with free certificates that renew on their own |
| **Safety** | A broken inbound is switched off instead of stopping Xray, IP limits that understand tunnels, private addresses for every portal |

## New in 1.7

- **Backup ways (1.7.6):** up to three more direct TCP configs for every user, tested with real TLS from servers in Iran. A way that is cut changes its port by itself. They can also go through the tunnel, and one more goes over Cloudflare.
- **Tunnels that stay connected (1.7.5):** when the way to the server in Iran is cut, the tunnel moves to another one by itself in about a minute: TLS, TLS on a second port, WSS or QUIC.
- **Telegram proxy (1.7.4):** made in seconds, with your own channel at the top of the users' chats, limits for each proxy, one port for all of them and a test from Iran. How it works is in the [guide](docs/guide.md#telegram-proxy).
- **TonPays (1.7.4):** a new gateway of the sales bot, with the card number in the chat for approved shops.
- **Clients in one list (1.7.2):** no inbound to open first, a small label shows which inbounds a client uses, and inbounds are ticked when a client is created.
- **New edit window (1.7.2):** traffic, time and users at a glance, the rest in a drawer.
- **Video lessons (1.7.2):** in the menu of the panel and on [YouTube](https://www.youtube.com/@OveralTeam).
- **Direct download for tunnels (1.7.1):** upload through the Iran server, download straight from the foreign server. Its own button on XHTTP inbounds (1.7.2), checked from Iran and tested on the spot.
- **Connections of every client:** the "!" button shows device, app, IP, from when to when, and the total time, live. Resellers see it for their own clients.
- **Limited devices** show since when they wait and a clock that runs down to the end.
- **New subscription page** in the look of the panel, with a drawer for the connected devices.
- **Sales bot:** WireGuard plans, dedicated plans and changing the protocol work again.
- **No more old look** on weak connections, and no more doubled client numbers.

The full list is in the release notes of [1.7.7](docs/releases/v1.7.7.md), [1.7.6](docs/releases/v1.7.6.md), [1.7.5](docs/releases/v1.7.5.md), [1.7.4](docs/releases/v1.7.4.md), [1.7.2](docs/releases/v1.7.2.md), [1.7.1](docs/releases/v1.7.1.md) and [1.7.0](docs/releases/v1.7.0.md).

## Connect a reseller's bot

1. The reseller opens **Panel settings**, then **Connect a bot (API)**, and creates a key.
2. In the bot, add a server of the **3x-ui (Sanaei)** kind with the address and user name from that page. The key is the password.
3. Make plans on a **shared port** and take the inbound number from the list on the same page.

Developers can use the [JSON API](docs/API.md) directly.

## Commands

| Command | |
| :-- | :-- |
| `over-panel` | Panel menu: restart, logs, certificate, new password, update |
| `over-tun` | Tunnel menu |
| `cat /etc/over-panel/install-result.env` | First user name, password and address |

Certificates, nginx in front of the panel and installing a particular version are in the [guide](docs/guide.md).

## What is where

```text
install.sh  update.sh   install or update a server
panel/                  pages the browser loads: panel, reseller portal, subscription page
services/               what runs behind them: resellers, domains, limits, tunnels, sales bot
cli/                    the over-panel and over-tun menus
bot/                    the Telegram sales bot
docs/                   guide, API, release notes, pictures
tools/                  builds a release package
```

## Support the project

A star helps others find it. To help with the costs, send any amount and the receipt to [@it4ebii](https://t.me/it4ebii):

| Coin | Network | Address |
| :-- | :-- | :-- |
| USDT | TRON (TRC20) | `TFWsZ269NENVV4BHMEaM9gJ8jGgee92voz` |
| TRX | TRON (TRC20) | `TFVPGs4Qd3xJ3JysvrPMzPJqokPSefb2D9` |
| TON | TON | `UQBOw57E94cp05dq5JHrdJAdYEG5I0FxSj6gMRlDGu6jaRwV` |
| BNB | BNB Smart Chain (BEP20) | `0x3c1ec67272F12A538E714CaBb74e079A115E1f7f` |

<p align="center">
  <a href="https://www.star-history.com/#ibooplay/Over-Panel&Date">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=ibooplay/Over-Panel&type=Date&theme=dark">
      <img src="https://api.star-history.com/svg?repos=ibooplay/Over-Panel&type=Date" alt="Star history" width="640">
    </picture>
  </a>
</p>

---

Made for network administration, learning and personal use. You are responsible for following the law where you use it. Copyright © 2026 Over-Panel (ibooplay), all rights reserved, see the [license](LICENSE).
