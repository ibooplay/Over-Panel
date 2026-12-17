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
    res = {"webPort": "2053", "webBasePath": "/", "subPort": "2096", "subPath": "/sub/", "subDomain": "", "webCertFile": "", "subCertFile": ""}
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
    cache_file = "/tmp/op_pub_ip.cache"
    ips = set()
    try:
        out = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=3).stdout
        for tok in out.split():
            if re.match(r"^\d+\.\d+\.\d+\.\d+$", tok) and not tok.startswith("127."):
                ips.add(tok)
    except Exception:
        pass
    try:
        if os.path.isfile(cache_file) and (time.time() - os.path.getmtime(cache_file)) < 300:
            cached_pub = open(cache_file, "r", encoding="utf-8").read().strip()
            if re.match(r"^\d+\.\d+\.\d+\.\d+$", cached_pub):
                ips.add(cached_pub)
                return sorted(ips)
    except Exception:
        pass
    try:
        r = subprocess.run(["curl", "-4fsS", "--max-time", "2", "https://api.ipify.org"], capture_output=True, text=True, timeout=3)
        pub = (r.stdout or "").strip()
        if re.match(r"^\d+\.\d+\.\d+\.\d+$", pub):
            ips.add(pub)
            try:
                open(cache_file, "w", encoding="utf-8").write(pub)
            except Exception:
                pass
    except Exception:
        pass
    return sorted(ips)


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
    days_left = 0
    try:
        out = subprocess.run(["openssl", "x509", "-enddate", "-noout", "-in", cfile], capture_output=True, text=True, timeout=5).stdout
        m = re.search(r"notAfter=(.+)", out)
        if m:
            dt = datetime.datetime.strptime(m.group(1).strip(), "%b %d %H:%M:%S %Y %Z")
            days_left = max(0, int((dt - datetime.datetime.utcnow()).total_seconds() // 86400))
    except Exception:
        pass
    return {"hasSsl": True, "daysLeft": days_left, "certFile": cfile, "keyFile": kfile}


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


def build_vhost_conf(svc, domain, ssl_ready, ps):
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
        body = (
            f"    location = / {{\n"
            f"        proxy_pass {wproto}://127.0.0.1:{wport}{bp}/reseller;\n"
            f"        proxy_ssl_verify off;\n"
            f"        proxy_set_header Host $host;\n"
            f"        proxy_set_header X-Real-IP $remote_addr;\n"
            f"        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;\n"
            f"        proxy_set_header X-Forwarded-Proto $scheme;\n"
            f"    }}\n"
            f"    location /reseller {{\n"
            f"        proxy_pass {wproto}://127.0.0.1:{wport}{bp}/reseller;\n"
            f"        proxy_ssl_verify off;\n"
            f"        proxy_set_header Host $host;\n"
            f"        proxy_set_header X-Real-IP $remote_addr;\n"
            f"        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;\n"
            f"        proxy_set_header X-Forwarded-Proto $scheme;\n"
            f"    }}\n"
            f"    location /reseller-api/ {{\n"
            f"        proxy_pass {wproto}://127.0.0.1:{wport}{bp}/reseller-api/;\n"
            f"        proxy_ssl_verify off;\n"
            f"        proxy_set_header Host $host;\n"
            f"        proxy_set_header X-Real-IP $remote_addr;\n"
            f"        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;\n"
            f"        proxy_set_header X-Forwarded-Proto $scheme;\n"
            f"    }}\n"
            f"    location / {{\n"
            f"        proxy_pass {wproto}://127.0.0.1:{wport}{bp}/reseller;\n"
            f"        proxy_ssl_verify off;\n"
            f"        proxy_set_header Host $host;\n"
            f"        proxy_set_header X-Forwarded-Proto $scheme;\n"
            f"    }}\n"
        )
    elif svc == "sub":
        body = (
            f"    location / {{\n"
            f"        proxy_pass {sproto}://127.0.0.1:{sport};\n"
            f"        proxy_ssl_verify off;\n"
            f"        proxy_set_header Host $host;\n"
            f"        proxy_set_header X-Real-IP $remote_addr;\n"
            f"        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;\n"
            f"        proxy_set_header X-Forwarded-Proto $scheme;\n"
            f"    }}\n"
        )
    elif svc == "salesbot":
        body = (
            f"    root {BOT_ROOT};\n"
            f"    index index.php index.html;\n"
            f"    client_max_body_size 64M;\n"
            f"    location / {{\n"
            f"        try_files $uri $uri/ /index.php?$query_string;\n"
            f"    }}\n"
            f"    location ~ \\.php$ {{\n"
            f"        include snippets/fastcgi-php.conf;\n"
            f"        fastcgi_pass unix:{php_sock};\n"
            f"        fastcgi_param SCRIPT_FILENAME $document_root$fastcgi_script_name;\n"
            f"    }}\n"
            f"    location ~ /\\.ht {{ deny all; }}\n"
        )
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
        body = (
            f"    client_max_body_size 256M;\n"
            f"    location / {{\n"
            f"        proxy_pass {wproto}://127.0.0.1:{wport};\n"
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
            f"server {{\n"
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
        f"server {{\n"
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
            "dnsIps": dns_ips,
            "dnsOk": dns_ok,
            "url": (f"https://{dom}" if ci["hasSsl"] else (f"http://{dom}" if dom else "")),
            "updatedAt": rec.get("updatedAt", 0),
        }
    return {
        "ok": True,
        "serverIps": srv_ips,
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
        cb = subprocess.run(
            [
                "certbot", "certonly", "--webroot", "-w", ACME_WEBROOT,
                "-d", domain, "--non-interactive", "--agree-tos",
                "--register-unsafely-without-email", "--keep-until-expiring",
            ],
            capture_output=True, text=True, timeout=90,
        )
        if cb.returncode == 0:
            ssl_ok = cert_info(domain)["hasSsl"]
            logs.append(f"[OK] Let's Encrypt SSL issued for {domain}!")
        else:
            logs.append("[WARN] Certbot failed (ensure DNS A-record points to this server & port 80 is open):")
            logs.append((cb.stderr or cb.stdout or "").strip()[-350:])

    # 3. Write final HTTPS vhost if SSL exists
    if ssl_ok:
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
    st["domains"].pop(svc, None)
    save_state(st)
    return {"ok": True, "service": svc, "state": cmd_status()}


def cmd_renew_all():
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
