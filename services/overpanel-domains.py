#!/usr/bin/env python3
"""
Over-Panel v21.53 — Multi-Service Domain, SSL (Let's Encrypt) & Shop Branding Engine
Manages independent domains + SSL certificates for:
  - reseller : Reseller Portal (/reseller + /reseller-api/)
  - sub      : Subscription Server (auto-syncs over-panel.db subDomain/Cert/Key + Nginx HTTPS)
  - salesbot : Telegram Sales Bot Web Panel & Webhook (/var/www/html/overal-bot)
  - overpay  : OverPay Payment Gateway for Sales Bot (/var/www/html/overal-bot/pay & root)
  - panel    : Main Over-Panel Web UI (with WebSocket support)
Also stores Global Shop Branding (Shop Logo, Name, Theme, Support, Notice) applied across
both the Subscription Page (default) and the Reseller Portal (login + sidebar).
"""
import datetime
import glob
import importlib.util
import ipaddress
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import time

DB_DIR = os.environ.get("OP_DB_FOLDER", "/etc/over-panel")
PANEL_DB = os.path.join(DB_DIR, "over-panel.db")
STATE_FILE = os.path.join(DB_DIR, "domains_branding.json")
NGINX_CONF_DIR = "/etc/nginx/conf.d"
BOT_ROOT = "/var/www/html/overal-bot"
BOT_CONF = "/etc/overal/config.php"
ACME_WEBROOT = "/var/www/overpanel-acme"

DOMAIN_RE = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$")
VALID_SERVICES = ("reseller", "sub", "salesbot", "overpay", "panel")

DEFAULT_BRANDING = {
    "brandName": "",
    "badgeText": "",
    "kickerText": "",
    "logoData": "",
    "supportUrl": "",
    "supportLabel": "",
    "channelUrl": "",
    "channelLabel": "",
    "noticeText": "",
    "footerText": "",
    "theme": "gold",
    "showQuickApps": True,
    "showConfigs": True,
    "showQrBox": True,
    "showFooter": True,
    "allowThemeSwitch": True,
    "applyToResellerPortal": True,
    "applyToSubDefault": True,
}


def load_state():
    os.makedirs(DB_DIR, exist_ok=True)
    data = {"domains": {}, "branding": dict(DEFAULT_BRANDING)}
    if os.path.isfile(STATE_FILE):
        try:
            loaded = json.load(open(STATE_FILE, "r", encoding="utf-8"))
            if isinstance(loaded, dict):
                if isinstance(loaded.get("domains"), dict):
                    data["domains"] = loaded["domains"]
                if isinstance(loaded.get("branding"), dict):
                    b = dict(DEFAULT_BRANDING)
                    b.update(loaded["branding"])
                    data["branding"] = b
        except Exception:
            pass
    return data


def save_state(data):
    os.makedirs(DB_DIR, exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, STATE_FILE)


def get_panel_settings():
    res = {"webPort": "2053", "webBasePath": "/", "subPort": "2096", "subPath": "/sub/", "subDomain": "", "webCertFile": "", "webKeyFile": "", "subCertFile": ""}
    if not os.path.isfile(PANEL_DB):
        return res
    try:
        conn = sqlite3.connect(PANEL_DB, timeout=10)
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA temp_store=MEMORY")
        for k, v in conn.execute("SELECT key, value FROM settings").fetchall():
            if k in res and v is not None:
                res[k] = str(v).strip()
        conn.close()
    except Exception:
        pass
    if not res["webPort"].isdigit():
        res["webPort"] = "2053"
    if not res["subPort"].isdigit():
        res["subPort"] = "2096"
    if not res["webBasePath"].startswith("/"):
        res["webBasePath"] = "/" + res["webBasePath"]
    if not res["subPath"].startswith("/"):
        res["subPath"] = "/" + res["subPath"]
    if not res["subPath"].endswith("/"):
        res["subPath"] += "/"
    return res


def get_server_ipv4():
    """Public addresses of this server, the one of the default route first. Private ones (10.x of a VPN interface) only when there is nothing else."""
    cache_file = "/tmp/op_pub_ip.cache"
    ips = []

    def add(ip):
        ip = str(ip or "").strip()
        if re.match(r"^\d+\.\d+\.\d+\.\d+$", ip) and not ip.startswith("127.") and ip not in ips:
            ips.append(ip)

    def ordered():
        pub = [ip for ip in ips if is_public_ip(ip)]
        return pub or ips

    try:
        out = subprocess.run(["ip", "-4", "route", "get", "1.1.1.1"], capture_output=True, text=True, timeout=3).stdout
        add((re.search(r"\bsrc ([0-9.]+)", out) or [None, ""])[1])
    except Exception:
        pass
    try:
        out = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=3).stdout
        for tok in sorted(out.split()):
            add(tok)
    except Exception:
        pass
    try:
        if os.path.isfile(cache_file) and (time.time() - os.path.getmtime(cache_file)) < 300:
            cached_pub = open(cache_file, "r", encoding="utf-8").read().strip()
            if re.match(r"^\d+\.\d+\.\d+\.\d+$", cached_pub):
                add(cached_pub)
                return ordered()
    except Exception:
        pass
    try:
        r = subprocess.run(["curl", "-4fsS", "--max-time", "2", "https://api.ipify.org"], capture_output=True, text=True, timeout=3)
        pub = (r.stdout or "").strip()
        if re.match(r"^\d+\.\d+\.\d+\.\d+$", pub):
            add(pub)
            try:
                open(cache_file, "w", encoding="utf-8").write(pub)
            except Exception:
                pass
    except Exception:
        pass
    return ordered()


def is_public_ip(ip):
    try:
        return ipaddress.ip_address(ip).is_global
    except ValueError:
        return False


def resolve_domain_ips(domain):
    try:
        infos = socket.getaddrinfo(domain, None, socket.AF_INET)
        return sorted({x[4][0] for x in infos})
    except Exception:
        return []


def cert_info(domain):
    if not domain:
        return {"hasSsl": False, "daysLeft": 0, "certFile": "", "keyFile": ""}
    cfile = f"/etc/letsencrypt/live/{domain}/fullchain.pem"
    kfile = f"/etc/letsencrypt/live/{domain}/privkey.pem"
    if not (os.path.isfile(cfile) and os.path.isfile(kfile)):
        return {"hasSsl": False, "daysLeft": 0, "certFile": "", "keyFile": ""}
    days_left, days_total = 0, 90
    try:
        out = subprocess.run(["openssl", "x509", "-startdate", "-enddate", "-noout", "-in", cfile], capture_output=True, text=True, timeout=5).stdout
        m, b = re.search(r"notAfter=(.+)", out), re.search(r"notBefore=(.+)", out)
        if m:
            dt = datetime.datetime.strptime(m.group(1).strip(), "%b %d %H:%M:%S %Y %Z")
            days_left = max(0, int((dt - datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)).total_seconds() // 86400))
            if b:
                days_total = max(1, round((dt - datetime.datetime.strptime(b.group(1).strip(), "%b %d %H:%M:%S %Y %Z")).total_seconds() / 86400))
    except Exception:
        pass
    return {"hasSsl": True, "daysLeft": days_left, "daysTotal": days_total, "certFile": cfile, "keyFile": kfile}


def find_php_fpm_sock():
    socks = sorted(glob.glob("/run/php/php*-fpm.sock"), reverse=True)
    return socks[0] if socks else "/run/php/php-fpm.sock"


def ensure_nginx_certbot():
    need = []
    if subprocess.run(["which", "nginx"], capture_output=True).returncode != 0:
        need.append("nginx")
    if subprocess.run(["which", "certbot"], capture_output=True).returncode != 0:
        need.append("certbot")
    if need:
        env = dict(os.environ, DEBIAN_FRONTEND="noninteractive")
        subprocess.run(["apt-get", "update", "-qq"], env=env, capture_output=True, text=True, timeout=60, check=False)
        subprocess.run(["apt-get", "install", "-y", "-qq"] + need, env=env, capture_output=True, text=True, timeout=150, check=False)
    os.makedirs(NGINX_CONF_DIR, exist_ok=True)
    os.makedirs(ACME_WEBROOT, exist_ok=True)
    if os.path.isfile("/etc/nginx/nginx.conf"):
        txt = open("/etc/nginx/nginx.conf", "r", encoding="utf-8", errors="ignore").read()
        if "conf.d/*.conf" not in txt:
            txt = txt.replace("http {", "http {\n    include /etc/nginx/conf.d/*.conf;", 1)
            open("/etc/nginx/nginx.conf", "w", encoding="utf-8").write(txt)


def bot_domain():
    """The address the sales bot was installed with: its webhook, payment and subscription links are there."""
    try:
        with open(BOT_CONF, encoding="utf-8") as f:
            m = re.search(r"'base_url'\s*=>\s*'https?://([^/':]+)", f.read())
        return m.group(1).lower() if m else ""
    except OSError:
        return ""


def bot_site(domain, php_sock):
    """The inside of the bot's own nginx site, from the code that installs the bot. Both files name the same domain and nginx takes
    this one, so with a layout of its own Telegram got 404 for every message."""
    spec = importlib.util.spec_from_file_location("overpanel_salesbot", os.path.join(os.path.dirname(os.path.abspath(__file__)), "overpanel-salesbot.py"))
    bot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bot)
    text = bot.build_nginx_vhost(domain, php_sock)
    if bot.web_panel_ready() or not os.path.isfile(BOT_CONF):
        text = bot.private_vhost(text) or text
    return text.split(f"    server_name {domain};\n", 1)[1].rsplit("}", 1)[0]


def build_vhost_conf(svc, domain, ssl_ready, ps):
    head = ""
    bp = ps["webBasePath"].rstrip("/")
    wport = ps["webPort"]
    sport = ps["subPort"]
    wproto = "https" if ps.get("webCertFile") else "http"
    sproto = "https" if ps.get("subCertFile") else "http"
    php_sock = find_php_fpm_sock()
    has_v6 = os.path.exists("/proc/net/if_inet6")
    ipv6_80 = "    listen [::]:80;\n" if has_v6 else ""
    ipv6_443 = "    listen [::]:443 ssl http2;\n" if has_v6 else ""

    acme_loc = (
        f"    location ^~ /.well-known/acme-challenge/ {{\n"
        f"        root {ACME_WEBROOT};\n"
        f"        default_type \"text/plain\";\n"
        f"    }}\n"
    )

    if svc == "reseller":
        fwd = (
            "        proxy_set_header Host $host;\n"
            "        proxy_set_header X-Real-IP $remote_addr;\n"
            "        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;\n"
            "        proxy_set_header X-Forwarded-Proto $scheme;\n"
        )
        # every reseller has an own secret address: https://<domain>/reseller/<code>; everything else is 404
        body = (
            f"    gzip on;\n    gzip_proxied any;\n    gzip_types application/json;\n"
            f"    location ~* \"^/reseller/(?:sub-preview|manifest)\" {{\n"
            f"        rewrite ^ {bp}$uri break;\n"
            f"        proxy_pass {wproto}://127.0.0.1:{wport};\n"
            f"        proxy_ssl_verify off;\n{fwd}"
            f"    }}\n"
            f"    location ~* \"^/reseller/[a-z0-9_-]+(?:/|/api(?:/.*)?)?$\" {{\n"
            f"        proxy_pass http://127.0.0.1:2055;\n"
            f"        proxy_set_header X-OV-Reseller 1;\n{fwd}"
            f"    }}\n"
            f"    location = /reseller-api/portal/client/sessions {{\n"
            f"        proxy_pass http://127.0.0.1:2055/__ov_rsessions;\n{fwd}"
            f"    }}\n"
            f"    location /reseller-api/ {{\n"
            f"        proxy_pass {wproto}://127.0.0.1:{wport}{bp}/reseller-api/;\n"
            f"        proxy_ssl_verify off;\n{fwd}"
            f"    }}\n"
            f"    location / {{ return 404; }}\n"
        )
    elif svc == "sub":
        spath = str(ps.get("subPath") or "/sub/")
        page = ""
        if re.match(r"^/[A-Za-z0-9._~/-]+/$", spath):
            # browsers get the current subscription page, VPN apps talk to the panel directly
            hdr = (
                "        proxy_set_header Host $host;\n"
                "        proxy_set_header X-Real-IP $remote_addr;\n"
                "        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;\n"
                "        proxy_set_header X-Forwarded-Proto $scheme;\n"
            )
            direct = f"        proxy_pass {sproto}://127.0.0.1:{sport};\n        proxy_ssl_verify off;\n{hdr}"
            # one line for every app that fetches its subscription (read by overpanel-sessions.py)
            head = ("log_format ov_sub_dom escape=json '{\"t\":\"$msec\",\"ip\":\"$remote_addr\",\"u\":\"$uri\",\"s\":\"$status\",\"a\":\"$http_user_agent\",'\n"
                    "    '\"h\":\"$http_x_hwid\",\"o\":\"$http_x_device_os\",\"v\":\"$http_x_ver_os\",\"m\":\"$http_x_device_model\"}';\n\n")
            page = (
                f"    gzip on;\n    gzip_proxied any;\n"
                f"    location ^~ {spath} {{\n"
                f"        set $ov_html 0;\n"
                f"        if ($http_accept ~* \"text/html\") {{ set $ov_html 1; }}\n"
                f"        if ($arg_raw != \"\") {{ set $ov_html 0; }}\n"
                f"        if ($request_method != GET) {{ set $ov_html 0; }}\n"
                f"        error_page 418 = @ov_sub_page;\n"
                f"        recursive_error_pages on;\n"
                f"        if ($ov_html = 1) {{ return 418; }}\n"
                f"        access_log /var/log/nginx/ov_sub.log ov_sub_dom;\n{direct}    }}\n"
                f"    location @ov_sub_page {{\n"
                f"        proxy_pass http://127.0.0.1:2055;\n{hdr}"
                f"        proxy_set_header X-OV-Sub-Page 1;\n"
                f"        proxy_connect_timeout 2s;\n"
                f"        proxy_intercept_errors on;\n"
                f"        recursive_error_pages on;\n"
                f"        error_page 502 503 504 = @ov_sub_direct;\n    }}\n"
                f"    location @ov_sub_direct {{\n{direct}    }}\n"
            )
        body = page + (
            f"    location / {{\n"
            f"        proxy_pass {sproto}://127.0.0.1:{sport};\n"
            f"        proxy_ssl_verify off;\n"
            f"        proxy_set_header Host $host;\n"
            f"        proxy_set_header X-Real-IP $remote_addr;\n"
            f"        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;\n"
            f"        proxy_set_header X-Forwarded-Proto $scheme;\n"
            f"    }}\n"
        )
    elif svc == "salesbot" or (svc == "overpay" and domain == bot_domain()):
        body = bot_site(domain, php_sock)
    elif svc == "overpay":
        body = (
            f"    root {BOT_ROOT};\n"
            f"    index pay/index.php index.php index.html;\n"
            f"    client_max_body_size 32M;\n"
            f"    location = / {{\n"
            f"        try_files /pay/index.php /pay/overal.php =404;\n"
            f"    }}\n"
            f"    location / {{\n"
            f"        try_files $uri $uri/ /pay$uri /pay$uri/ /pay/index.php?$query_string;\n"
            f"    }}\n"
            f"    location ~ \\.php$ {{\n"
            f"        include snippets/fastcgi-php.conf;\n"
            f"        fastcgi_pass unix:{php_sock};\n"
            f"        fastcgi_param SCRIPT_FILENAME $document_root$fastcgi_script_name;\n"
            f"    }}\n"
            f"    location ~ /\\.ht {{ deny all; }}\n"
        )
    else:  # panel
        # through the server that adds the interface (port 12054 of this nginx); the panel's own port only has the bare page
        front = f"{'https' if ps.get('webCertFile') and ps.get('webKeyFile') else 'http'}://127.0.0.1:12054" if os.path.isfile(os.path.join(NGINX_CONF_DIR, "overpanel-online-badge.conf")) else f"{wproto}://127.0.0.1:{wport}"
        body = (
            f"    client_max_body_size 256M;\n"
            f"    location / {{\n"
            f"        proxy_pass {front};\n"
            f"        proxy_ssl_verify off;\n"
            f"        proxy_http_version 1.1;\n"
            f"        proxy_set_header Upgrade $http_upgrade;\n"
            f"        proxy_set_header Connection \"upgrade\";\n"
            f"        proxy_set_header Host $host;\n"
            f"        proxy_set_header X-Real-IP $remote_addr;\n"
            f"        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;\n"
            f"        proxy_set_header X-Forwarded-Proto $scheme;\n"
            f"    }}\n"
        )

    if not ssl_ready:
        return (
            f"{head}server {{\n"
            f"    listen 80;\n"
            f"{ipv6_80}"
            f"    server_name {domain};\n"
            f"{acme_loc}"
            f"{body}"
            f"}}\n"
        )

    cfile = f"/etc/letsencrypt/live/{domain}/fullchain.pem"
    kfile = f"/etc/letsencrypt/live/{domain}/privkey.pem"
    return (
        f"{head}server {{\n"
        f"    listen 80;\n"
        f"{ipv6_80}"
        f"    server_name {domain};\n"
        f"{acme_loc}"
        f"    location / {{ return 301 https://$host$request_uri; }}\n"
        f"}}\n\n"
        f"server {{\n"
        f"    listen 443 ssl http2;\n"
        f"{ipv6_443}"
        f"    server_name {domain};\n"
        f"    ssl_certificate {cfile};\n"
        f"    ssl_certificate_key {kfile};\n"
        f"    ssl_protocols TLSv1.2 TLSv1.3;\n"
        f"    ssl_prefer_server_ciphers off;\n"
        f"    add_header Strict-Transport-Security \"max-age=31536000\" always;\n"
        f"{acme_loc}"
        f"{body}"
        f"}}\n"
    )


def update_panel_sub_domain_db(domain, cert_file="", key_file=""):
    if not os.path.isfile(PANEL_DB):
        return
    try:
        conn = sqlite3.connect(PANEL_DB, timeout=15)
        updates = [("subDomain", domain)]
        if cert_file and key_file:
            updates.append(("subCertFile", cert_file))
            updates.append(("subKeyFile", key_file))
        for k, v in updates:
            row = conn.execute("SELECT id FROM settings WHERE key = ?", (k,)).fetchone()
            if row:
                conn.execute("UPDATE settings SET value = ? WHERE key = ?", (v, k))
            else:
                conn.execute("INSERT INTO settings(key, value) VALUES(?, ?)", (k, v))
        conn.commit()
        conn.close()
    except Exception:
        pass


RENEW_HOOK = "/etc/letsencrypt/renewal-hooks/deploy/over-panel-reload.sh"


def auto_renew():
    """True when this server renews certificates by itself (certbot's timer or its cron file)."""
    try:
        if subprocess.run(["systemctl", "is-active", "--quiet", "certbot.timer"], timeout=5).returncode == 0:
            return True
        if subprocess.run(["systemctl", "is-active", "--quiet", "snap.certbot.renew.timer"], timeout=5).returncode == 0:
            return True
    except Exception:
        pass
    return os.path.isfile("/etc/cron.d/certbot") and not os.path.isdir("/run/systemd/system")


def ensure_renew_hook():
    """certbot replaces the file by itself, but nginx keeps the old certificate until it is told to read it again."""
    text = "#!/bin/sh\nnginx -t >/dev/null 2>&1 && systemctl reload nginx\n"
    try:
        if os.path.isfile(RENEW_HOOK) and open(RENEW_HOOK, encoding="utf-8").read() == text:
            return
        os.makedirs(os.path.dirname(RENEW_HOOK), exist_ok=True)
        with open(RENEW_HOOK, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.chmod(RENEW_HOOK, 0o755)
    except OSError:
        pass


def cmd_status():
    st = load_state()
    ps = get_panel_settings()
    srv_ips = get_server_ipv4()
    services = {}
    for svc in VALID_SERVICES:
        rec = st["domains"].get(svc) or {}
        dom = str(rec.get("domain") or "").strip().lower()
        if svc == "sub" and not dom and ps.get("subDomain"):
            dom = ps["subDomain"].strip().lower()
        ci = cert_info(dom)
        dns_ips = resolve_domain_ips(dom) if dom else []
        dns_ok = bool(dom and srv_ips and any(ip in srv_ips for ip in dns_ips))
        conf_path = os.path.join(NGINX_CONF_DIR, f"overpanel-dom-{svc}.conf")
        services[svc] = {
            "service": svc,
            "domain": dom,
            "hasVhost": os.path.isfile(conf_path),
            "hasSsl": ci["hasSsl"],
            "daysLeft": ci["daysLeft"],
            "daysTotal": ci.get("daysTotal", 90),
            "dnsIps": dns_ips,
            "dnsOk": dns_ok,
            "url": (f"https://{dom}" if ci["hasSsl"] else (f"http://{dom}" if dom else "")),
            "updatedAt": rec.get("updatedAt", 0),
        }
    return {
        "ok": True,
        "serverIps": srv_ips,
        "autoRenew": auto_renew(),
        "panelSettings": {"webPort": ps["webPort"], "subPort": ps["subPort"], "subPath": ps["subPath"]},
        "services": services,
        "branding": st["branding"],
    }


def cmd_save_domain(payload):
    svc = str(payload.get("service") or "").strip().lower()
    domain = re.sub(r"^https?://", "", str(payload.get("domain") or "").strip().lower()).split("/")[0].split(":")[0]
    issue_ssl = bool(payload.get("issueSsl", True))
    if svc not in VALID_SERVICES:
        return {"ok": False, "error": "Invalid service name"}
    if not DOMAIN_RE.match(domain):
        return {"ok": False, "error": f"دامنه نامعتبر است: {domain}"}
    if svc not in ("salesbot", "overpay") and domain == bot_domain():
        return {"ok": False, "error": f"{domain} دامنه‌ی ربات فروش است و ربات با آن کار می‌کند؛ برای این بخش یک زیردامنه‌ی دیگر بسازید."}

    logs = []
    ensure_nginx_certbot()
    ps = get_panel_settings()
    conf_path = os.path.join(NGINX_CONF_DIR, f"overpanel-dom-{svc}.conf")

    # 1. Write HTTP vhost first (so ACME webroot challenge succeeds cleanly)
    ci = cert_info(domain)
    open(conf_path, "w", encoding="utf-8", newline="\n").write(build_vhost_conf(svc, domain, False, ps))
    t = subprocess.run(["nginx", "-t"], capture_output=True, text=True, timeout=15)
    if t.returncode != 0:
        if os.path.isfile(conf_path):
            os.remove(conf_path)
        return {"ok": False, "error": "Nginx config test failed: " + (t.stderr or t.stdout)}
    subprocess.run(["systemctl", "enable", "--now", "nginx"], capture_output=True, timeout=15)
    subprocess.run(["systemctl", "reload", "nginx"], capture_output=True, timeout=15)
    logs.append(f"[OK] HTTP Nginx vhost active for {svc} -> {domain}")

    # 2. Issue Let's Encrypt SSL certificate if requested
    ssl_ok = ci["hasSsl"]
    if issue_ssl and not ssl_ok:
        srv_ips = get_server_ipv4()
        dns_ips = resolve_domain_ips(domain)
        if srv_ips and dns_ips and not any(ip in srv_ips for ip in dns_ips):
            logs.append(f"[WARN] DNS A-record ({', '.join(dns_ips)}) does not match server IP ({', '.join(srv_ips)}). Trying Certbot anyway...")
        try:
            cb = subprocess.run(
                [
                    "certbot", "certonly", "--webroot", "-w", ACME_WEBROOT,
                    "-d", domain, "--non-interactive", "--agree-tos",
                    "--register-unsafely-without-email", "--keep-until-expiring",
                ],
                capture_output=True, text=True, timeout=150,
            )
        except subprocess.TimeoutExpired:   # the domain is saved all the same; the certificate can be asked for again
            cb = subprocess.CompletedProcess([], 1, "", "Let's Encrypt did not answer in time (timed out).")
        ensure_renew_hook()
        if cb.returncode == 0:
            ssl_ok = cert_info(domain)["hasSsl"]
            logs.append(f"[OK] Let's Encrypt SSL issued for {domain}!")
        else:
            logs.append("[WARN] Certbot failed (ensure DNS A-record points to this server & port 80 is open):")
            logs.append((cb.stderr or cb.stdout or "").strip()[-350:])

    # 3. Write final HTTPS vhost if SSL exists
    if ssl_ok:
        ensure_renew_hook()
        open(conf_path, "w", encoding="utf-8", newline="\n").write(build_vhost_conf(svc, domain, True, ps))
        t2 = subprocess.run(["nginx", "-t"], capture_output=True, text=True, timeout=15)
        if t2.returncode == 0:
            subprocess.Popen(
                ["bash", "-c", "sleep 1 && systemctl reload nginx"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            logs.append(f"[OK] HTTPS (TLS 1.3) enabled for {svc} -> https://{domain}")
        else:
            logs.append("[WARN] HTTPS vhost test failed: " + (t2.stderr or t2.stdout))

    # 4. If service is `sub`, sync subDomain + certs into over-panel.db
    ci_final = cert_info(domain)
    if svc == "sub":
        update_panel_sub_domain_db(domain, ci_final["certFile"], ci_final["keyFile"])
        logs.append("[OK] Updated subDomain & SSL paths in over-panel.db")

    st = load_state()
    st["domains"][svc] = {"domain": domain, "updatedAt": int(time.time()), "hasSsl": ssl_ok}
    save_state(st)

    return {
        "ok": True,
        "service": svc,
        "domain": domain,
        "hasSsl": ssl_ok,
        "log": "\n".join(logs),
        "state": cmd_status(),
    }


def cmd_remove_domain(payload):
    svc = str(payload.get("service") or "").strip().lower()
    if svc not in VALID_SERVICES:
        return {"ok": False, "error": "Invalid service"}
    conf_path = os.path.join(NGINX_CONF_DIR, f"overpanel-dom-{svc}.conf")
    if os.path.isfile(conf_path):
        os.remove(conf_path)
    subprocess.run(["nginx", "-t"], capture_output=True, timeout=10)
    subprocess.run(["systemctl", "reload", "nginx"], capture_output=True, timeout=10)
    st = load_state()
    gone = str((st["domains"].pop(svc, None) or {}).get("domain") or "").strip().lower()
    save_state(st)
    if svc == "sub":
        clear_panel_sub_domain(gone)
    return {"ok": True, "service": svc, "state": cmd_status()}


def clear_panel_sub_domain(domain):
    """The panel keeps its own copy of the subscription domain. Without this the removed domain stayed in the links and on the page."""
    if not os.path.isfile(PANEL_DB):
        return
    try:
        conn = sqlite3.connect(PANEL_DB, timeout=15)
        cur = dict(conn.execute("SELECT key, value FROM settings WHERE key IN ('subDomain', 'subCertFile', 'subKeyFile')").fetchall())
        now = str(cur.get("subDomain") or "").strip().lower()
        if now and (not domain or now == domain):
            conn.execute("UPDATE settings SET value = '' WHERE key = 'subDomain'")
            for k in ("subCertFile", "subKeyFile"):   # only the files this page has put there
                if str(cur.get(k) or "").startswith(f"/etc/letsencrypt/live/{now}/"):
                    conn.execute("UPDATE settings SET value = '' WHERE key = ?", (k,))
            conn.commit()
        conn.close()
    except Exception:
        pass


def cmd_refresh():
    """Write the nginx files of the saved domains again with the current layout (after an update). A file nginx refuses is put back."""
    st, ps, done, failed = load_state(), get_panel_settings(), [], []
    if any(cert_info(str((d or {}).get("domain") or ""))["hasSsl"] for d in st["domains"].values()):
        ensure_renew_hook()
    for svc in ("reseller", "sub", "salesbot", "overpay", "panel"):
        domain = str((st["domains"].get(svc) or {}).get("domain") or "").strip().lower()
        conf_path = os.path.join(NGINX_CONF_DIR, f"overpanel-dom-{svc}.conf")
        if not os.path.isfile(conf_path) or not DOMAIN_RE.match(domain):
            continue
        with open(conf_path, encoding="utf-8") as f:
            old = f.read()
        new = build_vhost_conf(svc, domain, cert_info(domain)["hasSsl"], ps)
        if new == old:
            continue
        with open(conf_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(new)
        if subprocess.run(["nginx", "-t"], capture_output=True, timeout=15).returncode == 0:
            done.append(domain)
        else:
            with open(conf_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(old)
            failed.append(domain)
    if done:
        subprocess.run(["systemctl", "reload", "nginx"], capture_output=True, timeout=15)
    return {"ok": not failed, "refreshed": done, "failed": failed}


def cmd_renew_all():
    ensure_renew_hook()
    r = subprocess.run(["certbot", "renew", "--quiet"], capture_output=True, text=True, timeout=120)
    subprocess.run(["systemctl", "reload", "nginx"], capture_output=True, timeout=15)
    return {"ok": r.returncode == 0, "log": (r.stdout + "\n" + r.stderr).strip() or "All SSL certificates checked & renewed.", "state": cmd_status()}


def _norm_tg_or_url(val):
    u = str(val or "").strip()[:180]
    if not u:
        return ""
    if u.startswith("@"):
        return "https://t.me/" + u.lstrip("@")
    if not re.match(r"^(https?://|tg://)", u, re.I):
        return "https://" + u
    return u


def sanitize_branding(raw):
    b = dict(DEFAULT_BRANDING)
    if not isinstance(raw, dict):
        return b
    b["brandName"] = str(raw.get("brandName") or "").strip()[:60]
    b["badgeText"] = str(raw.get("badgeText") or "").strip()[:24]
    b["kickerText"] = str(raw.get("kickerText") or "").strip()[:80]
    logo = str(raw.get("logoData") or "").strip()
    if logo and (logo.startswith("data:image/") or logo.startswith("https://") or logo.startswith("http://")):
        if len(logo) <= 450000:
            b["logoData"] = logo
    b["supportUrl"] = _norm_tg_or_url(raw.get("supportUrl"))
    b["supportLabel"] = str(raw.get("supportLabel") or "").strip()[:56]
    b["channelUrl"] = _norm_tg_or_url(raw.get("channelUrl"))
    b["channelLabel"] = str(raw.get("channelLabel") or "").strip()[:56]
    b["noticeText"] = str(raw.get("noticeText") or "").strip()[:260]
    b["footerText"] = str(raw.get("footerText") or "").strip()[:120]
    theme_map = {"amethyst": "violet", "ivory": "light", "purple": "violet"}
    th = str(raw.get("theme") or "gold").strip().lower()
    th = theme_map.get(th, th)
    b["theme"] = th if th in ("gold", "violet", "cyan", "emerald", "crimson", "light") else "gold"
    for k in ("showQuickApps", "showConfigs", "showQrBox", "showFooter", "allowThemeSwitch", "applyToResellerPortal", "applyToSubDefault"):
        if k in raw:
            b[k] = bool(raw[k])
    return b


def cmd_save_branding(payload):
    st = load_state()
    st["branding"] = sanitize_branding(payload)
    save_state(st)
    return {"ok": True, "branding": st["branding"]}


def cmd_get_branding():
    st = load_state()
    return {"ok": True, "branding": st["branding"]}


def main():
    action = (sys.argv[1] if len(sys.argv) > 1 else "status").strip().lower()
    raw_in = sys.stdin.read().strip() if not sys.stdin.isatty() else ""
    payload = {}
    if raw_in:
        try:
            payload = json.loads(raw_in)
        except Exception:
            payload = {}

    try:
        if action == "status":
            out = cmd_status()
        elif action == "save-domain":
            out = cmd_save_domain(payload)
        elif action == "remove-domain":
            out = cmd_remove_domain(payload)
        elif action == "refresh":
            out = cmd_refresh()
        elif action == "renew-all":
            out = cmd_renew_all()
        elif action == "save-branding":
            out = cmd_save_branding(payload)
        elif action == "get-branding":
            out = cmd_get_branding()
        else:
            out = {"ok": False, "error": f"Unknown action: {action}"}
    except Exception as exc:
        out = {"ok": False, "error": str(exc)}

    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
