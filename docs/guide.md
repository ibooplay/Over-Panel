# Guide

[English](guide.md) | [فارسی](guide.fa.md) | [Back to the project](../README.md)

## Certificates and domains

Open **Domains & SSL** in the panel. The panel, the reseller portal, the subscription links and the sales bot can each have a domain.

1. Point the `A` record of the domain to the server. If it is on Cloudflare, switch the proxy off while the certificate is issued.
2. Keep port `80` free or served by nginx.
3. Enter the domain and press the button. If a certificate is not issued, the page says why.

Certificates renew on their own. The installer and the `over-panel` menu can also get one with Let's Encrypt, stored in `/root/cert/<domain>/`.

To make one by hand:

```sh
apt-get install certbot -y
certbot certonly --standalone --agree-tos --register-unsafely-without-email -d example.com
```

## Telegram proxy

1. Open **Telegram proxy** in the menu, press **New proxy** and give it a name. The first time also a port. The firewall of the server is opened on its own; if your server company has a firewall of its own, open the port there too.
2. Send the link, or press **Connect now** on the phone. **Test** says whether Telegram opens through the proxy and whether the port is open from Iran.

**Your own channel:** press **Add a sponsored channel** and follow the five steps. Telegram registers it only through its official bot [@MTProxybot](https://t.me/MTProxybot). The channel has to be public and appears within about an hour. Those who follow it already do not see it.

**Through a tunnel:** all proxies use one port, so forward only that one. Then write the address of the other server under **Port and tunnel**; all links change together. Through a tunnel everybody has the same address, so the limit of people has no effect there. Give each customer a proxy of his own with traffic and days instead.

**For a VPN client:** tick the inbound "Telegram" for the client. The proxy appears in his subscription and shares traffic and time with the VPN.

Changing the cover site or making a new link stops the old link at once.

## A particular version

```sh
bash <(curl -Ls https://raw.githubusercontent.com/ibooplay/Over-Panel/main/install.sh) v1.7.4
```

Put the number you want at the end. Without a number the newest version is installed, which is right for nearly everybody. Clients and settings are kept. Versions are on the [releases page](https://github.com/ibooplay/Over-Panel/releases).

## nginx in front of the panel

```nginx
location / {
    proxy_set_header Host $http_host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header Range $http_range;
    proxy_set_header If-Range $http_if_range;
    proxy_redirect off;
    proxy_pass http://127.0.0.1:12054;
}
```

`12054` is the panel with its interface. The port of the panel itself (`2053`) only has the bare page when it is asked from inside the server, which looks like an old version. If the panel has a certificate, write `https://127.0.0.1:12054`. For subscription links, repeat the block with the path from the panel settings, for example `location /sub`, and port `12096`.

The same goes for a tunnel: forward to port `12054` of the server abroad.

## Services

| Command | What it shows |
| :-- | :-- |
| `systemctl status over-panel` | the panel |
| `systemctl status overpanel-online-api` | online state, reseller portal and API |
| `systemctl status overpanel-direct-watch.timer` | repair of direct tunnels every three minutes |
| `systemctl status overpanel-iplimit.timer` | IP limits |

## Systems

Ubuntu 20.04, 22.04 and 24.04, Debian 11 and 12, on amd64. There is no arm64 package yet.
