# Changelog

All notable changes to **Over-Panel** are documented in this file.

## [v1.7.7] - 2027-01-02
- **WireGuard on the subscription page:** when an inbound shows the address of a tunnel, the .conf file, the copied text and the QR code still carried the address of the server itself, although the page showed the tunnel. All of them carry the tunnel address now. Users who fetched a file before have to fetch it once more.
- With several tunnel addresses on one WireGuard inbound, every address gets its own file, and its name says which tunnel it is.
- A WireGuard inbound on port 443 no longer loses its port in the file.
- The reseller portal uses the same address as the panel.

## [v1.7.6] - 2027-01-02
- **Backup ways for the direct connection**, on the page Direct connection: one press gives every user up to three TCP configs beside the others, each with its own port, site name and look. When one is closed, the next connects.
- **A real test from Iran:** servers in Iran open the port and then start TLS with it. An open port alone says little, because many lines cut the connection at the first TLS packet.
- **Changes by itself:** a way that is closed or cut in two checks, while another one passes, gets a new port and site name, not more than once in six hours. The card says what was changed. Users refresh their subscription once.
- **Through a tunnel:** one switch shows the address of the server in Iran in these configs, for ports that the tunnel carries.
- **Over Cloudflare:** enter your domain, and the panel creates the way, tests it and says what is missing at Cloudflare. The phone sees only addresses of Cloudflare.
- **Direct connection repairs itself with the same keys**, so configs that users already have go on working.

## [v1.7.5] - 2027-01-01
- **Over-Tun 7.1, tunnels that stay connected:** when the way of a tunnel is cut or becomes very slow, the server abroad tests the other ways with real data and moves the tunnel to the fastest open one, in about a minute. It also notices a cut that nobody reports, when the connection still looks open but nothing passes.
- **Four ways for a TLS or WSS tunnel, with the same connection code:** TLS, TLS on a second port with another site name, WSS and QUIC. Tunnels over QUIC, KCP and FakeTCP have TLS as a reserve. The address lock covers the second port as well.
- **Tunnel page:** "Ways and automatic switching" in the menu of a tunnel shows ping and speed of every way, takes one by hand and switches the automatic change on or off. The card of a tunnel shows the way in use.
- **Setup of a tunnel over SSH** failed with "Wrong SSH username or password" although the password was right, on servers that let no program run from /run, as Ubuntu and Debian do. Fixed.
- **TLS is the recommended method now.** The first line that WSS sends is readable on the way and easier to recognise.
- **Updates of the panel** never put an older tunnel script over a newer one, and the tunnels of the server take over the new version at once. Their users are cut off for a few seconds.

## [v1.7.4] - 2026-12-31
- **Telegram proxy:** a new page in the menu. A proxy needs a name and is ready in a few seconds, with a link, a QR code, a button that connects at once and one that shares it in Telegram. Like a client, every proxy has its own link, traffic, end date and number of people at the same time, and shows who is online: people and connections.
- **One port for all proxies:** the port is asked for once and every further proxy goes to the same one, so a tunnel needs one port only. The address in the links is set in one place, "Port and tunnel", and changes for all of them together.
- **Sponsored channel:** your own channel at the top of the chats of everyone on the proxy. A window leads through the official bot of Telegram step by step, and the panel then counts how the channel grows: members now, today and since it is shown.
- **Proxy for a VPN client:** tick the inbound "Telegram" for a client and he gets a proxy too, in his subscription, with traffic and time shared.
- **Test of a proxy:** checks Telegram through the proxy, whether the port is open from several cities in Iran, and the way of the sponsored channel. It tells a port that is closed on the server from one that is filtered in Iran.
- **Firewall:** the port of a proxy is opened in ufw, firewalld or iptables on its own and closed again when the proxy is deleted. Rules made by the owner are left alone.
- **Clock of phones:** a phone whose clock was more than 3 seconds off, or on a slow line, was turned away by the proxy. 2 minutes are allowed now, as in the official proxy of Telegram.
- **Sales bot, TonPays:** a new gateway for card payments. When TonPays has approved the shop for it, card number and amount are shown in the chat of the bot, otherwise the customer gets their payment page. An order is delivered only after TonPays itself confirms the payment, also when the customer has closed everything.
- **Sales bot, payment buttons:** a shop that uses only some of the online gateways (TonPays, Vandar, Paystar, TON or OverPay) showed its customers no button to pay with.
- **The old look with some VPNs:** a visitor whose VPN ends on the panel's own server came in from inside and got the bare page below the interface, which looks like an old version. He gets the new interface now, as everybody else.
- **Updates:** the program of the Telegram proxies is kept during an update and need not be downloaded again.
- **New servers showed the old look:** on a bare server iptables was missing, or nginx did not start (IPv6 switched off, port 80 in use, the system busy with its own updates), and the installer said nothing. It installs both now, waits for a busy system, and looks at the end whether the new interface really answers; if not, it says why. Running the update command repairs a server that has this fault.
- **Sales bot silent, "404 Not Found" from Telegram:** when the domain of the bot was also set on the page "Domains", a second site for the same domain pointed to a wrong folder, and the bot got no message. Both have the same layout now, and an update repairs a server that has this fault. The domain of the bot can no longer be given to another part of the panel by accident.
- **Installer takes the right package** also when its file name was changed while it was uploaded to the release. It went back to the package of 1.6.0 before.

## [v1.7.2] - 2026-12-29
- **Clients page:** all clients in one list, without opening an inbound first. A small label on every client says which inbounds it uses; a click on the label shows only the clients of that inbound, and so does the button "All inbounds". A client on several inbounds appears once. Active and online clients come first, then the newest.
- **Inbounds by ticks:** when a client is created the inbounds are ticked in a list with protocol and port, with a search field on servers with many inbounds. The button "Inbounds" in the details of a client changes them later with the same list.
- **Edit window of a client:** rebuilt and much shorter. Traffic and time are one number each, with buttons that add to it, and the window shows at once what will be left and until which date. Users at the same time, note and inbounds follow; everything seldom needed (multiplier, start with the first connection, automatic reset, device limit, Telegram ID, flow, keys) lies in a drawer. A reason is shown when the server refuses a change, and a click beside the window no longer throws changes away.
- **Client without an inbound:** a client whose inbound was deleted is marked, and one click on the mark gives it a new one.
- **Video lessons:** a new item in the menu with the lessons of the panel and the YouTube channel.
- **Long lists:** cards out of sight are not drawn, so servers with hundreds of clients scroll smoothly.
- **Direct download has its own button:** it is shown on XHTTP inbounds only, where it works, and is green while it is on. The window "Tunnel address" is about the address alone now, on every protocol.
- **XHTTP inbound beside another one:** "New XHTTP inbound" in the menu of the inbound makes it, with the same clients and direct download.
- **Turning it off:** direct download can be switched off without losing the tunnel address.
- **Groups, attach and detach:** the traffic multiplier appeared in these windows, where it does not belong, and could store a value under a wrong name. It is only in the window of a client and of an inbound now.
- **Persian:** texts of groups, automatic renewal and bulk creation that were still in English are translated.

## [v1.7.1] - 2026-12-29
- **Direct download:** customers send through the tunnel of the Iran server and receive straight from the foreign server, so downloads use no traffic on the Iran server. One choice in the window "Tunnel address" fills in everything (address, port, path, REALITY or TLS) and keeps it right when the inbound is changed later. The panel checks from several cities in Iran whether the address is open, and after saving it walks the whole way once as a user would and names what is wrong.
- **Ready XHTTP inbound:** for any other inbound, WireGuard, Hysteria and Shadowsocks included, one button makes a VLESS + XHTTP inbound beside it with the same clients and the Iran addresses entered in the window. Nobody is disconnected.
- **Tunnel address window:** rebuilt around a live map of the way (user, Iran server, server abroad) that changes with the choice "All through Iran" or "Direct download", and turns red where a test finds the problem. A drawer "Explanations" describes both choices, what they use on the Iran server, how to switch them on and what to do when users cannot connect.
- **Real address behind a tunnel:** with direct download the server sees the customer's own address, so the list of connections and the user limit work per person.
- **Links:** the reseller portal and the link list of the panel left out XHTTP settings such as padding, session keys and separate download. All links carry them now.

## [v1.7.0] - 2026-12-29
- **Connections of a client:** a "!" button next to every client, in the panel and in the reseller portal, opens who was connected: device and app, IP, from when to when, the time of each day, week and month, live. The data comes from Xray's own list of online users, needs no access log and is kept for 30 days. The kind of the device (Apple, Android, Windows, Linux) is read from the first packet of its VPN connection, so a phone and a computer behind one address are told apart; app and model come from the app that updates the subscription. A reseller sees only his own clients.
- **Limited devices:** a device that is over the user limit shows since when it is limited and a clock that runs down to the moment it is let in again: in that window, next to the name in the list, and on the subscription page.
- **Subscription page:** rebuilt in the look of the panel, with a dial for the traffic, apps for the visitor's own device first, a drawer "connected devices" and a clear page for a link that no longer works. The addresses are shortened for customers.
- **The old look came back until a refresh:** on a weak line the interface script arrived cut off and the bare page below it stayed. The page now waits for the script, fetches it again if it is not whole, and says so. A panel domain and connections that were opened before the redirect stood no longer get the bare page.
- **Servers with IPv6 switched off:** nginx refused the interface file there, so the panel stayed in the bare look.
- **Clients page:** a client on two inbounds was counted twice, online and in total. Every client counts once.
- **Sales bot, WireGuard plans:** a plan that was saved without an inbound ended every purchase with "Invalid inbound stream settings" or "wireguard client requires a key". Such plans are put on the WireGuard inbound of their server on their own, and a new one cannot be saved without it any more. Test plans deliver the `.conf` file too.
- **Sales bot, dedicated plans:** Trojan, and the networks httpupgrade, splithttp and kcp, could not be bought. All of them are created and connect now.
- **Sales bot, change of protocol:** the button told owners "nothing found" since v1.6.0, and on grpc the service was lost. Both work.
- **Login page:** a name or password filled in by the browser was white on white in the light theme.
- **QR window:** the row with the tunnel addresses could not be read in the light theme.
- **Xray stays up:** an outgoing connection of the server could take the port of an inbound while Xray restarted, and Xray did not start. The ports of the inbounds are reserved now.

## [v1.6.0] - 2026-12-28
- **Look:** a calm glass design in all six themes, a floating side menu with its own search, languages and pages, new login pages for the panel, the reseller portal and the sales bot.
- **Overview:** live state of Xray with a beating mark, rebuilt charts and tiles.
- **Inbounds and clients:** separate, tidy lists; online clients beat; one window for tunnel addresses, with a mark on the row and all addresses on hover.
- **Domains and SSL:** rebuilt page with the state of each address, precise reasons when a certificate is not issued, and a DNS guide. Certificates renewed by the system are now loaded by nginx, a removed subscription domain is really removed, and the page works on Python 3.12.
- **WARP:** a page of its own with one switch: all traffic or only chosen sites, a new exit address by hand or on a schedule, WARP+ key, live state and response time. If WARP drops, users stay connected directly. Devices no longer in use are signed off at Cloudflare, so a WARP+ key does not run out of its five places.
- **Traffic multiplier:** is applied to clients now (its tables were never created before).
- **Over-Tun:** new creation page with steps and exact errors, survives a lost connection, picks a free port, checks what it downloads.
- **Direct and gaming:** one page to add a server and to follow it.
- **Sales bot:** gone through button by button as owner, sub-admin, agent and customer, with test purchases of every protocol. All channels of a forced join are shown in one message. Links come from the panel itself, so WebSocket, REALITY, Shadowsocks, Hysteria and WireGuard services connect, and WireGuard services sold earlier are repaired on their own. Moving a service to another server, unlimited plans, gifts for everybody, tickets, the backup of a panel and the look-up of a service by its link work. A panel that does not answer no longer costs a customer money or a service, and nobody can press the buttons of somebody else's service. A paid invoice is delivered even if the page was closed. The web panel of the bot has a private address.
- **Reseller API:** a reseller can connect his own sales bot. The bot adds a server of the 3x-ui kind with the address and the key from the new page in the portal; a simple JSON API is there as well. A reseller sees only his own clients, his limits stay in force, and the owner can close the API for each reseller. Work of a reseller no longer restarts Xray.
- **Languages:** panel, reseller portal and sales bot in more languages, right-to-left where needed.
- **Security:** the address that tells who is online answered without a login and gave away client names and subscription links; the traffic multiplier accepted forged headers. Both now ask the panel whether the visitor is signed in, also below a secret base path.
- **Xray stays up:** one inbound with a missing certificate or a wrong key kept Xray from starting and took every user offline. The inbound at fault is now found and switched off, the rest stay connected, and a card in the panel says why.
- **Shadowsocks 2022:** a client that is also on Trojan or TUIC, or was made by a reseller, could get a key of the wrong length that stopped Xray. Every client now has one valid key for all its inbounds. Over mKCP the port is no longer shared with its own UDP listener.
- **MTProto:** the helper program was missing from the package, so these inbounds never answered. It is fetched once, checked and started when it is needed.
- **Speed:** an open panel moved one menu button six times a second for ever and went through the whole page each time. That is gone, parts of a page share one answer from the server, and browsers keep the big script.
- **Phones:** the page no longer jumps to the top, keeps its place when a window opens, and long windows scroll with the finger.
- **Settings:** the language box works again, and saving no longer switches the automatic address change of WARP off.
- **Overview:** a server without swap says so; the buttons no longer run over the version mark on laptops.
- **Tunnel addresses** follow an inbound that gets another port, but only those that showed the old one.
- **Reseller portal on phones:** the menu no longer stays half open in English, Turkish, Russian and Chinese.
- **Repository:** files are sorted into folders. Installing and updating work with the same commands as before, and `install.sh v1.5.0` now installs exactly that release.

## [v1.5.0] - 2026-12-17
- **Traffic multiplier:** background worker and dynamic base path handling fixed.
- **Subscription page:** a crash with some brandings and themes is fixed, so figures, timers and configs load.
- **Reseller portal:** table and card views, the QR section and bulk selection work again.
- **Gaming tunnels:** `--fix-gro` is switched on by itself, offloading stays off after a restart and the kernel WireGuard is kept in step.

## [v1.4.0] - 2026-12-15
- Faster interface, a cleaner resellers page and the API pages.

## [v1.3.0] - 2026-12-13
- **Core Version & Update Fix:** Patched core Go binary version string (`over-panel -v` & API) to `1.3.0` so panel upgrades accurately report `v1.3.0` across all ports, domains, and sidebar menus.
- **Subscription Duplication Fix (4 -> 8 Configs):** Scoped `sub_extras_lookup` in `overpanel-reseller.py` to WireGuard/AmneziaWG/SOCKS5 only and hardened `sub_page.html` deduplication to eliminate duplicate/broken `127.0.0.1` entries.
- **Domains & SSL Studio Fix:** Captured `apt-get` output in `overpanel-domains.py` to prevent JSON corruption, added IPv6 host-capability checks, detached the final Nginx reload so HTTP responses never drop mid-flight, and added top-level JSON error handling.
- **Performance & Cache:** Retained SQLite WAL/cache tuning, Nginx Keep-Alive/Gzip optimizations, and bumped badge asset cache-buster to `v=28`.

## [v1.2.0] - 2026-12-12
- **Database and proxy:** SQLite WAL and cache tuning, connection reuse, compression and caching in nginx.
- **Interface:** pages no longer stack while moving around, and the menu keeps its state.

## [v1.0.0] - 2026-12-06
- **Core Xray-Core Suite:** Support for VLESS (REALITY / XTLS-Vision / XHTTP / WS / gRPC), VMess, Trojan, Shadowsocks 2022, WireGuard, AmneziaWG, Hysteria2, and TUIC v5.
- **Over-Tun v6.0 Studio:** Built-in low-latency multi-server gaming tunnel studio with live latency/throughput testing and spoof controls.
- **Smart Direct & Gaming:** Instant WireGuard/AmneziaWG `.conf` generation and 3-minute auto-heal watchdog (`overpanel-direct-watch.timer`).
- **Reseller Portal (`/reseller`):** Multi-reseller management with quota & expiry enforcement, 2FA, and per-reseller subscription branding.
- **Owner Sub Customizer (`/panel/sub-customizer`):** Live mobile/desktop preview, 6 subscription themes, Telegram support & channel links, notice banner, QR visibility, and custom footer.
- **Support & Wallets (`/panel/support`):** Dedicated support & crypto wallet page (`TON`, `TRX`, `USDT TRC20`, `BNB BEP20`) with QR codes and receipt delivery to `@it4ebii`.
- **Performance & UI:** Go in-memory sub-page & SHA-256 session caching, SQLite WAL + memory pragmas, 6 themes (including Ivory light theme), and 10 languages.
