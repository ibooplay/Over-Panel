#!/usr/bin/env python3
# Over-Panel v21.1 — Integrated VPN Sales Bot (Overal Bot + Web Panel) Manager
# Standalone deployment of Overal Sales Bot & Bot Web Panel (SaaS Owner Panel completely removed)
# Includes One-Click Quick Connect to the local Over-Panel server!
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.request

APP_DIR = "/var/www/html/overal-bot"
CONF_DIR = "/etc/overal"
CONF_FILE = "/etc/overal/config.php"
DATA_DIR = "/var/lib/overal"
STATE_FILE = os.path.join(DATA_DIR, "install.state.json")
LOG_FILE = os.path.join(DATA_DIR, "install.log")
JOB_CFG_FILE = os.path.join(DATA_DIR, "install.job.json")
PANEL_DB_CANDIDATES = [
    os.environ.get("OP_PANEL_DB", ""),
    "/etc/over-panel/over-panel.db",
    "/etc/x-ui/x-ui.db",
]
ZIP_CANDIDATES = [
    "/usr/local/over-panel/overal-salesbot.zip",
    "/root/Over-Panel/overal-salesbot.zip",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "overal-salesbot.zip"),
]


def find_zip():
    for p in ZIP_CANDIDATES:
        if os.path.isfile(p) and os.path.getsize(p) > 100000:
            return p
    return ""


def find_panel_db():
    for p in PANEL_DB_CANDIDATES:
        if p and os.path.isfile(p):
            return p
    return ""


def sh(cmd, timeout=60, env=None):
    try:
        p = subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True, text=True, timeout=timeout, env=env)
        return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()
    except subprocess.TimeoutExpired:
        return 124, "", "command timed out"
    except Exception as exc:
        return 1, "", str(exc)


def tail_file(path, lines=80):
    if not os.path.isfile(path):
        return ""
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            arr = f.readlines()
        return "".join(arr[-lines:]).strip()
    except Exception:
        return ""


def write_state(status, pct, step, msg="", extra=None):
    os.makedirs(DATA_DIR, exist_ok=True)
    obj = {
        "status": status,
        "pct": int(pct),
        "step": str(step),
        "message": str(msg),
        "updatedAt": int(time.time()),
    }
    if isinstance(extra, dict):
        obj.update(extra)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, STATE_FILE)


def log_line(msg):
    os.makedirs(DATA_DIR, exist_ok=True)
    ts = time.strftime("%H:%M:%S")
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{ts}] {msg}\n")
    except Exception:
        pass


def read_state():
    if not os.path.isfile(STATE_FILE):
        return None
    try:
        st = json.load(open(STATE_FILE, "r", encoding="utf-8"))
        if st.get("status") == "running" and (time.time() - int(st.get("updatedAt") or 0)) > 1200:
            st["status"] = "error"
            st["message"] = "Install worker timed out"
        return st
    except Exception:
        return None


def run_php(code, extra_env=None, timeout=25):
    if not shutil.which("php"):
        return False, {"error": "php cli not installed"}
    env = os.environ.copy()
    if extra_env:
        for k, v in extra_env.items():
            env[k] = "" if v is None else str(v)
    p = subprocess.run(["php", "-r", code], capture_output=True, text=True, timeout=timeout, env=env)
    raw = (p.stdout or "").strip()
    if raw:
        idx = raw.find("{")
        if idx >= 0:
            try:
                return (p.returncode == 0), json.loads(raw[idx:])
            except Exception:
                pass
    return False, {"error": (p.stderr or p.stdout or f"php exit {p.returncode}").strip()[:400]}


def detect_webserver():
    if sh("systemctl is-active --quiet nginx")[0] == 0 or shutil.which("nginx"):
        return "nginx"
    if sh("systemctl is-active --quiet apache2")[0] == 0 or shutil.which("apache2"):
        return "apache"
    return "nginx"


def detect_db_service():
    for svc in ("mariadb", "mysql"):
        if sh(f"systemctl is-active --quiet {svc}")[0] == 0:
            return svc, True
    for svc in ("mariadb", "mysql"):
        if sh(f"systemctl list-unit-files {svc}.service | grep -q {svc}")[0] == 0:
            return svc, False
    return "mysql", False


def detect_php_fpm():
    _, out, _ = sh("ls /lib/systemd/system/php*-fpm.service 2>/dev/null | sort -V | tail -1")
    svc = os.path.basename(out).replace(".service", "") if out else ""
    active = (sh(f"systemctl is-active --quiet {svc}")[0] == 0) if svc else False
    _, sock, _ = sh("ls /run/php/php*-fpm.sock 2>/dev/null | sort -V | tail -1")
    return svc, active, sock


def get_server_ip():
    try:
        req = urllib.request.Request("https://api.ipify.org", headers={"User-Agent": "Over-Panel/21"})
        with urllib.request.urlopen(req, timeout=3) as r:
            ip = r.read().decode("utf-8", "ignore").strip()
            if re.match(r"^\d{1,3}(\.\d{1,3}){3}$", ip):
                return ip
    except Exception:
        pass
    # without internet access: the public address of this server before a private one (10.x of a VPN interface)
    _, out, _ = sh("hostname -I")
    ips = [i for i in (_norm_ip(x) for x in out.split()) if i and ":" not in i]
    return next((i for i in ips if ipaddress.ip_address(i).is_global), ips[0] if ips else "")


# ---- domain / port 80 / SSL: find the real reason instead of always blaming the A record ----
CLOUDFLARE_NETS = ("173.245.48.0/20", "103.21.244.0/22", "103.22.200.0/22", "103.31.4.0/22", "141.101.64.0/18", "108.162.192.0/18",
                   "190.93.240.0/20", "188.114.96.0/20", "197.234.240.0/22", "198.41.128.0/17", "162.158.0.0/15", "104.16.0.0/13",
                   "104.24.0.0/14", "172.64.0.0/13", "131.0.72.0/22", "2400:cb00::/32", "2606:4700::/32", "2803:f800::/32",
                   "2405:b500::/32", "2405:8100::/32", "2a06:98c0::/29", "2c0f:f248::/32")


def _norm_ip(ip):
    try:
        return str(ipaddress.ip_address(str(ip).split("%")[0]))
    except ValueError:
        return ""


def server_ips():
    _, out, _ = sh("hostname -I")
    return {x for x in (_norm_ip(i) for i in out.split() + [get_server_ip()]) if x}


def dns_lookup(domain, rtype):
    """Ask public resolvers, so an old answer in this server's own DNS cache does not matter. Returns None when nobody answers."""
    want = {"A": 1, "AAAA": 28}[rtype]
    answered = False
    for url in ("https://cloudflare-dns.com/dns-query", "https://dns.google/resolve"):
        try:
            req = urllib.request.Request(f"{url}?name={domain}&type={rtype}", headers={"Accept": "application/dns-json"})
            with urllib.request.urlopen(req, timeout=3) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
            answered = True
            ips = [_norm_ip(a.get("data")) for a in (data.get("Answer") or []) if a.get("type") == want]
            if any(ips):
                return sorted({i for i in ips if i})
        except Exception:
            continue
    try:
        fam = socket.AF_INET if rtype == "A" else socket.AF_INET6
        ips = sorted({_norm_ip(x[4][0]) for x in socket.getaddrinfo(domain, None, fam)} - {""})
        if ips:
            return ips
        answered = True
    except socket.gaierror:
        answered = True
    except Exception:
        pass
    return [] if answered else None


def is_cloudflare(ip):
    a = ipaddress.ip_address(ip)
    return any(a.version == n.version and a in n for n in (ipaddress.ip_network(x) for x in CLOUDFLARE_NETS))


def port80_owner():
    _, out, _ = sh("ss -Hltnp 'sport = :80'")
    m = re.search(r'\(\("([^"]+)"', out)
    return m.group(1) if m else ""


def has_valid_cert(domain):
    pem = f"/etc/letsencrypt/live/{domain}/fullchain.pem"
    return os.path.isfile(pem) and sh(f"openssl x509 -checkend 86400 -noout -in '{pem}'")[0] == 0


def check_domain(domain):
    """Returns an error text for the admin, or an empty string when the domain is ready."""
    if has_valid_cert(domain):
        return ""
    owner = port80_owner()
    if owner and not re.search(r"nginx|apache|httpd", owner):
        return f"پورت 80 این سرور دست برنامه‌ی «{owner}» است و برای گرفتن SSL باید آزاد باشد. آن برنامه را متوقف کنید یا پورتش را عوض کنید."
    mine = server_ips()
    main_ip = next((i for i in [get_server_ip()] if i), "") or "IP سرور"
    v4 = dns_lookup(domain, "A")
    if v4 is None:
        return ""  # no resolver reachable from here: let the certificate step decide
    v6 = dns_lookup(domain, "AAAA") or []
    if any(is_cloudflare(i) for i in v4 + v6):
        return f"پروکسی کلودفلر برای {domain} روشن است (ابر نارنجی). در کلودفلر آن را روی DNS only (ابر خاکستری) بگذارید، دو دقیقه صبر کنید و دوباره نصب را بزنید."
    if not v4 and not v6:
        return f"برای {domain} هیچ رکورد DNS پیدا نشد. یک رکورد A بسازید که به {main_ip} اشاره کند و چند دقیقه بعد دوباره امتحان کنید."
    knows_public_ip = any(ipaddress.ip_address(i).version == 4 and ipaddress.ip_address(i).is_global for i in mine)
    if v4 and knows_public_ip and not (set(v4) & mine):
        return f"{domain} به {'، '.join(v4)} اشاره می‌کند، ولی IP این سرور {main_ip} است. مقدار رکورد A را اصلاح کنید."
    wrong6 = [i for i in v6 if i not in mine]
    if wrong6:
        return f"رکورد A درست است، ولی رکورد AAAA به {wrong6[0]} اشاره می‌کند که مال این سرور نیست و جلوی گرفتن SSL را می‌گیرد. رکورد AAAA را حذف کنید."
    return ""


def open_web_ports():
    """Let's Encrypt has to reach port 80 before it gives a certificate, so this runs before asking for one."""
    sh("command -v ufw >/dev/null && ufw status | grep -q 'Status: active' && { ufw allow 80/tcp; ufw allow 443/tcp; }")
    sh("systemctl is-active --quiet firewalld && { firewall-cmd --permanent --add-service=http --add-service=https; firewall-cmd --reload; }")
    rc, rules, _ = sh("iptables -S INPUT")
    if rc == 0 and re.search(r"-j (REJECT|DROP)\b|-P INPUT DROP", rules):
        for port in ("80", "443"):
            if sh(f"iptables -C INPUT -p tcp --dport {port} -j ACCEPT")[0] != 0:
                sh(f"iptables -I INPUT -p tcp --dport {port} -j ACCEPT")


def explain_ssl_error(domain, text):
    t = str(text or "")
    low = t.lower()
    m = re.search(r"retry after ([0-9T:\- ]+\s*UTC|[0-9T:\-]+Z)", t)
    if "ratelimited" in low or "too many certificates" in low or "too many failed" in low:
        return f"Let's Encrypt برای {domain} موقتاً محدودیت گذاشته (تعداد درخواست زیاد){' تا ' + m.group(1) if m else ''}. بعداً دوباره بزنید یا یک ساب‌دامنه‌ی جدید بسازید."
    if "timeout during connect" in low or "connection refused" in low:
        return "Let's Encrypt نتوانست به پورت 80 این سرور وصل شود. پورت 80 را در فایروال پنل شرکت سرور باز کنید."
    if "nxdomain" in low or "no valid a records" in low or "dns problem" in low:
        return f"رکورد DNS برای {domain} هنوز در اینترنت پخش نشده است. چند دقیقه صبر کنید و دوباره بزنید."
    if "caa" in low:
        return f"رکورد CAA دامنه اجازه‌ی صدور گواهی به Let's Encrypt را نمی‌دهد. آن را حذف کنید یا letsencrypt.org را اضافه کنید."
    if "invalid response from" in low or "unauthorized" in low:
        return f"درخواست تایید {domain} به سایت دیگری رسید. مطمئن شوید دامنه فقط به همین سرور وصل است و پروکسی کلودفلر خاموش است."
    if "another instance of certbot" in low:
        return "یک درخواست SSL دیگر روی سرور در حال اجراست. یک دقیقه بعد دوباره بزنید."
    if "acme-v02.api.letsencrypt.org" in low and ("max retries" in low or "timed out" in low or "network is unreachable" in low):
        return "سرور به Let's Encrypt دسترسی ندارد. اینترنت خروجی یا DNS سرور را بررسی کنید."
    detail = re.search(r"Detail:\s*(.+)", t)
    return "دریافت SSL ناموفق بود: " + (detail.group(1) if detail else t[-260:]).strip()


def get_certificate(domain, email, web):
    """Returns an empty string on success, otherwise a readable reason."""
    plugin = "nginx" if web == "nginx" else "apache"
    if not re.search(rf"^\* {plugin}\b", sh("certbot plugins 2>/dev/null", timeout=40)[1], re.M):
        env = os.environ.copy()
        env["DEBIAN_FRONTEND"] = "noninteractive"
        sh(f"apt-get install -y -qq --no-install-recommends python3-certbot-{plugin}", timeout=240, env=env)
    open_web_ports()
    base = f"--non-interactive --agree-tos --keep-until-expiring -m '{email}' -d '{domain}'"
    last = ""
    for attempt in range(3):
        rc, out, err = sh(f"certbot --{plugin} {base} --redirect", timeout=150)
        last = f"{out}\n{err}"
        if rc == 0:
            return ""
        if "another instance of certbot" not in last.lower():
            break
        time.sleep(20)
    log_line("certbot: " + last[-600:])
    # the certificate exists but could not be installed, or the plugin is broken: take the plain web folder way
    low = last.lower()
    if has_valid_cert(domain) or not re.search(r"ratelimited|too many|nxdomain|timeout during connect|connection refused|caa", low):
        if not has_valid_cert(domain):
            sh("mkdir -p /var/www/html/.well-known/acme-challenge")
            rc, out, err = sh(f"certbot certonly --webroot -w /var/www/html {base}", timeout=150)
            last = f"{out}\n{err}" if rc != 0 else last
        if has_valid_cert(domain) and sh(f"certbot install --{plugin} --cert-name '{domain}' --redirect --non-interactive", timeout=60)[0] == 0:
            return ""
    return explain_ssl_error(domain, last)


def read_local_overpanel_info():
    """Read local Over-Panel URL, port, basePath, admin username & default inbound hints from SQLite."""
    info = {
        "port": "2053",
        "basePath": "/",
        "scheme": "http",
        "localUrl": "http://127.0.0.1:2053",
        "username": "admin",
        "publicHost": "",
        "security": "none",
        "sni": "",
        "reality": "false",
        "inboundsCount": 0,
    }
    dbp = find_panel_db()
    if not dbp:
        return info
    try:
        conn = sqlite3.connect(f"file:{dbp}?mode=ro", uri=True, timeout=5)
        st = dict(conn.execute("SELECT key, value FROM settings").fetchall())
        port = str(st.get("webPort") or "2053").strip()
        bp = str(st.get("webBasePath") or "/").strip()
        if not bp.startswith("/"):
            bp = "/" + bp
        bp_clean = bp.rstrip("/")
        has_tls = bool(str(st.get("webCertFile") or "").strip() and str(st.get("webKeyFile") or "").strip())
        scheme = "https" if has_tls else "http"
        info["port"] = port
        info["basePath"] = bp
        info["scheme"] = scheme
        info["localUrl"] = f"{scheme}://127.0.0.1:{port}{bp_clean}"
        info["publicHost"] = str(st.get("subDomain") or st.get("webDomain") or "").strip()

        u_row = conn.execute("SELECT username FROM users ORDER BY id ASC LIMIT 1").fetchone()
        if u_row and u_row[0]:
            info["username"] = str(u_row[0])

        inbs = conn.execute("SELECT stream_settings FROM inbounds WHERE enable = 1 ORDER BY id ASC").fetchall()
        info["inboundsCount"] = len(inbs)
        for (raw_st,) in inbs:
            try:
                so = json.loads(raw_st or "{}")
                sec = str(so.get("security") or "none").lower()
                if sec == "reality":
                    info["security"] = "reality"
                    info["reality"] = "true"
                    rs = so.get("realitySettings") or {}
                    snis = rs.get("serverNames") or []
                    if isinstance(snis, list) and snis:
                        info["sni"] = str(snis[0])
                    break
                elif sec in ("tls", "xtls"):
                    info["security"] = sec
                    ts = so.get("tlsSettings") or {}
                    info["sni"] = str(ts.get("serverName") or "")
                    break
            except Exception:
                pass
        conn.close()
    except Exception:
        pass
    return info


def action_status(payload):
    installed = os.path.isfile(os.path.join(APP_DIR, "bot.php")) and os.path.isfile(CONF_FILE)
    web = detect_webserver()
    web_active = (sh(f"systemctl is-active --quiet {web}")[0] == 0)
    db_svc, db_active = detect_db_service()
    php_svc, php_active, _ = detect_php_fpm()
    cron_active = os.path.isfile("/etc/cron.d/overal")
    srv_ip = get_server_ip()
    local_op = read_local_overpanel_info()
    if not local_op["publicHost"]:
        local_op["publicHost"] = srv_ip

    res = {
        "ok": True,
        "installed": installed,
        "packageReady": bool(find_zip()),
        "serverIp": srv_ip,
        "localPanel": local_op,
        "services": {
            "web": web,
            "webActive": web_active,
            "db": db_svc,
            "dbActive": db_active,
            "phpFpm": php_svc or "php-fpm",
            "phpActive": php_active,
            "cronActive": cron_active,
        },
        "job": read_state(),
        "installLog": tail_file(LOG_FILE, 60),
        "bot": None,
        "stats": {"users": 0, "orders": 0, "activeOrders": 0, "servers": 0, "tickets": 0},
        "connectedServers": [],
        "localConnected": False,
        "webhook": None,
    }

    if not installed:
        return res

    php_code = """
    require_once '/var/www/html/overal-bot/core/master.php';
    $c = overal_conf();
    $t = tenant_get(1);
    if (!$t) {
        $rows = overal_q("SELECT * FROM tenants WHERE `status`<>'deleted' ORDER BY id ASC LIMIT 1");
        $t = $rows[0] ?? null;
    }
    $out = [
        'ok' => true,
        'baseUrl' => $c['base_url'] ?? '',
        'domain' => parse_url($c['base_url'] ?? '', PHP_URL_HOST) ?: '',
        'support' => $c['support'] ?? '',
        'bot' => null,
        'stats' => ['users' => 0, 'orders' => 0, 'activeOrders' => 0, 'servers' => 0, 'tickets' => 0],
        'connectedServers' => [],
        'webhook' => null,
    ];
    if ($t) {
        $tid = (int)$t['id'];
        $pass = overal_decrypt($t['panel_pass_enc'] ?? '');
        $tok = (string)$t['bot_token'];
        $masked = strlen($tok) > 14 ? (substr($tok, 0, 10) . '...' . substr($tok, -6)) : '***';
        $out['bot'] = [
            'id' => $tid,
            'title' => (string)($t['title'] ?? ''),
            'username' => (string)($t['bot_username'] ?? ''),
            'name' => (string)($t['bot_name'] ?? ''),
            'adminId' => (string)($t['admin_id'] ?? ''),
            'status' => (string)($t['status'] ?? 'inactive'),
            'active' => tenant_is_active($t),
            'tokenMasked' => $masked,
            'panelUrl' => function_exists('overal_panel_page') ? overal_panel_url($tid) : overal_panel_url(),
            'panelPrivate' => function_exists('overal_panel_private') && overal_panel_private(),
            'panelUser' => (string)($t['panel_user'] ?? ''),
            'panelPass' => $pass,
            'webhookUrl' => tenant_bot_url($tid) . 'bot.php',
            'expiresAt' => (string)($t['expires_at'] ?? ''),
        ];
        $dbn = tenant_db_name($tid);
        $tc = @new mysqli(overal_conf('db_host') ?: 'localhost', overal_conf('db_user'), overal_conf('db_pass'), $dbn);
        if ($tc && !$tc->connect_error) {
            $tc->set_charset('utf8mb4');
            $cnt = function($q) use ($tc) { $r = @$tc->query($q); return $r ? (int)($r->fetch_row()[0] ?? 0) : 0; };
            $out['stats'] = [
                'users' => $cnt("SELECT COUNT(*) FROM users"),
                'orders' => $cnt("SELECT COUNT(*) FROM orders_list"),
                'activeOrders' => $cnt("SELECT COUNT(*) FROM orders_list WHERE status=1 AND expire_date > " . time()),
                'servers' => $cnt("SELECT COUNT(*) FROM server_config"),
                'tickets' => $cnt("SELECT COUNT(*) FROM chats WHERE state != 2"),
            ];
            $sr = @$tc->query("SELECT i.id, i.title, i.flag, i.remark, i.active, c.panel_url, c.type, c.ip, c.username FROM server_info i LEFT JOIN server_config c ON c.id=i.id ORDER BY i.id ASC");
            if ($sr) {
                while ($row = $sr->fetch_assoc()) {
                    $out['connectedServers'][] = [
                        'id' => (int)$row['id'],
                        'title' => (string)($row['title'] ?? ''),
                        'flag' => (string)($row['flag'] ?? ''),
                        'remark' => (string)($row['remark'] ?? ''),
                        'active' => (int)($row['active'] ?? 0) === 1,
                        'panelUrl' => (string)($row['panel_url'] ?? ''),
                        'type' => (string)($row['type'] ?? ''),
                        'ip' => (string)($row['ip'] ?? ''),
                        'username' => (string)($row['username'] ?? ''),
                    ];
                }
            }
            $tc->close();
        }
        if ($tok !== '' && getenv('SKIP_TG') !== '1') {
            $wi = tg($tok, 'getWebhookInfo', [], 4);
            if (!empty($wi['ok']) && is_array($wi['result'] ?? null)) {
                $r = $wi['result'];
                $out['webhook'] = [
                    'url' => (string)($r['url'] ?? ''),
                    'pending' => (int)($r['pending_update_count'] ?? 0),
                    'lastError' => (string)($r['last_error_message'] ?? ''),
                ];
            }
        }
    }
    echo json_encode($out, JSON_UNESCAPED_UNICODE);
    """
    ok_p, data = run_php(php_code, extra_env={"SKIP_TG": "1" if payload.get("fast") else "0"}, timeout=12)
    if ok_p and data.get("ok"):
        res["domain"] = data.get("domain", "")
        res["baseUrl"] = data.get("baseUrl", "")
        res["support"] = data.get("support", "")
        res["bot"] = data.get("bot")
        res["stats"] = data.get("stats") or res["stats"]
        res["connectedServers"] = data.get("connectedServers") or []
        res["webhook"] = data.get("webhook")
        local_url_norm = local_op["localUrl"].rstrip("/").lower()
        for s in res["connectedServers"]:
            pu = str(s.get("panelUrl") or "").rstrip("/").lower()
            if pu == local_url_norm or f"127.0.0.1:{local_op['port']}" in pu or (srv_ip and f"{srv_ip}:{local_op['port']}" in pu):
                res["localConnected"] = True
                break
    else:
        res["phpError"] = data.get("error", "")
    return res


def action_connect_local(payload):
    """One-Click Quick Connect: test live login to this local Over-Panel server and register it inside the sales bot."""
    if not os.path.isfile(CONF_FILE) or not os.path.isfile(os.path.join(APP_DIR, "core", "master.php")):
        return {"ok": False, "error": "ابتدا ربات فروش VPN را نصب و فعال کنید."}

    local_op = read_local_overpanel_info()
    panel_url = str(payload.get("panelUrl") or local_op["localUrl"]).strip().rstrip("/")
    username = str(payload.get("username") or local_op["username"]).strip()
    password = str(payload.get("password") or "").strip()
    title = str(payload.get("title") or "سرور اصلی Over-Panel").strip()[:180] or "Over-Panel Server"
    flag = str(payload.get("flag") or "🇩🇪").strip()[:16] or "🇩🇪"
    remark = str(payload.get("remark") or "Over").strip()[:60] or "Over"
    ucount = str(max(1, int(payload.get("ucount") or 500)))
    public_ip = str(payload.get("publicIp") or local_op["publicHost"] or get_server_ip()).strip()
    sni = str(payload.get("sni") or local_op["sni"]).strip()
    security = str(payload.get("security") or local_op["security"]).strip().lower()
    if security not in ("tls", "xtls", "none", "reality"):
        security = "none"
    reality_flag = "true" if security == "reality" else "false"

    if not panel_url.startswith(("http://", "https://")):
        return {"ok": False, "error": "آدرس پنل معتبر نیست (باید با http:// یا https:// شروع شود)."}
    if not username or not password:
        return {"ok": False, "error": "نام کاربری و رمز عبور ورود به پنل اصلی Over-Panel را وارد کنید."}

    php_code = """
    require_once '/var/www/html/overal-bot/core/master.php';
    require_once '/var/www/html/overal-bot/core/xui_login.php';
    $t = tenant_get(1);
    if (!$t) { echo '{"ok":false,"error":"ربات ثبت نشده است."}'; exit; }

    $panelUrl = rtrim(getenv('OV_PURL'), '/');
    $user = getenv('OV_USER');
    $pass = getenv('OV_PASS');
    $title = getenv('OV_TITLE');
    $flag = getenv('OV_FLAG');
    $remark = getenv('OV_REMARK');
    $ucount = getenv('OV_UCOUNT');
    $pubIp = getenv('OV_PUBIP');
    $sni = getenv('OV_SNI');
    $sec = getenv('OV_SEC');
    $real = getenv('OV_REAL');

    // 1. Live login verification against local Over-Panel (supports 3x-ui v3 CSRF automatically!)
    $test = xui_test_login($panelUrl, $user, $pass, 'sanaei');
    if (!empty($test['jar'])) @unlink($test['jar']);
    if (empty($test['ok'])) {
        echo json_encode(['ok' => false, 'error' => 'اتصال به پنل اصلی ناموفق بود: ' . ($test['msg'] ?? 'اطلاعات ورود اشتباه است')], JSON_UNESCAPED_UNICODE);
        exit;
    }

    // 2. Ensure tenant DB has reality enum support & upsert local Over-Panel server
    tenant_db_upgrade((int)$t['id']);
    $dbn = tenant_db_name((int)$t['id']);
    $conn = new mysqli(overal_conf('db_host') ?: 'localhost', overal_conf('db_user'), overal_conf('db_pass'), $dbn);
    if ($conn->connect_error) {
        echo json_encode(['ok' => false, 'error' => 'خطا در اتصال به دیتابیس ربات'], JSON_UNESCAPED_UNICODE);
        exit;
    }
    $conn->set_charset('utf8mb4');

    $exId = 0;
    $st = $conn->prepare("SELECT id FROM server_config WHERE panel_url = ? LIMIT 1");
    $st->bind_param('s', $panelUrl);
    $st->execute();
    $row = $st->get_result()->fetch_assoc();
    $st->close();
    if ($row) $exId = (int)$row['id'];

    if ($exId > 0) {
        $u1 = $conn->prepare("UPDATE server_info SET title=?, flag=?, remark=?, ucount=?, active=1, state=1 WHERE id=?");
        $u1->bind_param('ssssi', $title, $flag, $remark, $ucount, $exId);
        $u1->execute(); $u1->close();

        $u2 = $conn->prepare("UPDATE server_config SET panel_url=?, ip=?, sni=?, security=?, username=?, password=?, type='sanaei', reality=? WHERE id=?");
        $u2->bind_param('sssssssi', $panelUrl, $pubIp, $sni, $sec, $user, $pass, $real, $exId);
        $u2->execute(); $u2->close();
        $sid = $exId;
        $verb = 'بروزرسانی و متصل شد';
    } else {
        $i1 = $conn->prepare("INSERT INTO server_info (title, ucount, remark, flag, active, state) VALUES (?,?,?,?,1,1)");
        $i1->bind_param('ssss', $title, $ucount, $remark, $flag);
        $i1->execute();
        $sid = (int)$conn->insert_id;
        $i1->close();

        $emptyStr = '';
        $hdr = 'none';
        $ptype = 'sanaei';
        $i2 = $conn->prepare("INSERT INTO server_config (id, panel_url, ip, sni, header_type, request_header, response_header, security, tlsSettings, username, password, type, reality) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)");
        $i2->bind_param('issssssssssss', $sid, $panelUrl, $pubIp, $sni, $hdr, $emptyStr, $emptyStr, $sec, $emptyStr, $user, $pass, $ptype, $real);
        $i2->execute(); $i2->close();
        $verb = 'با موفقیت به ربات فروش متصل شد';
    }
    $conn->close();

    echo json_encode([
        'ok' => true,
        'serverId' => $sid,
        'panelUrl' => $panelUrl,
        'v3' => !empty($test['v3']),
        'message' => "سرور «{$title}» (ID #{$sid}) {$verb} ✓",
    ], JSON_UNESCAPED_UNICODE);
    """
    ok_p, res = run_php(php_code, extra_env={
        "OV_PURL": panel_url,
        "OV_USER": username,
        "OV_PASS": password,
        "OV_TITLE": title,
        "OV_FLAG": flag,
        "OV_REMARK": remark,
        "OV_UCOUNT": ucount,
        "OV_PUBIP": public_ip,
        "OV_SNI": sni,
        "OV_SEC": security,
        "OV_REAL": reality_flag,
    }, timeout=25)
    return res if ok_p else {"ok": False, "error": res.get("error", "connect-local failed")}


def action_install(payload):
    zip_path = find_zip()
    if not zip_path:
        return {"ok": False, "error": "بسته overal-salesbot.zip روی سرور یافت نشد. ابتدا patch-backup-fast.sh را اجرا کنید."}

    cur = read_state()
    if cur and cur.get("status") == "running":
        return {"ok": False, "error": "عملیات نصب در حال اجرا است؛ لطفاً چند لحظه صبر کنید."}

    domain = re.sub(r"^https?://", "", str(payload.get("domain") or "").strip()).split("/")[0].strip().lower()
    bot_token = str(payload.get("botToken") or "").strip()
    admin_id = re.sub(r"\D", "", str(payload.get("adminId") or "").strip())
    panel_user = re.sub(r"[^a-zA-Z0-9_]", "", str(payload.get("panelUser") or "admin").strip()).lower() or "admin"
    panel_pass = str(payload.get("panelPass") or "").strip()
    support = str(payload.get("support") or "").strip()
    bot_title = str(payload.get("botTitle") or "Over-Panel VPN Bot").strip()[:80]
    email = str(payload.get("email") or "").strip()

    if not domain or not re.match(r"^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$", domain):
        return {"ok": False, "error": "دامنه معتبر وارد کنید (مثلاً bot.yourdomain.com — وبهوک تلگرام نیاز به دامنه HTTPS دارد)."}
    if not re.match(r"^\d+:[A-Za-z0-9_-]{20,}$", bot_token):
        return {"ok": False, "error": "فرمت توکن ربات تلگرام معتبر نیست (از BotFather دریافت کنید)."}
    if not admin_id or len(admin_id) < 5:
        return {"ok": False, "error": "آیدی عددی ادمین تلگرام معتبر نیست."}
    if support and not support.startswith("@") and not support.startswith("http"):
        support = "@" + support
    dom_err = check_domain(domain)
    if dom_err:
        return {"ok": False, "error": dom_err}
    if not email or "@" not in email:
        email = f"admin@{domain}"
    if not panel_pass:
        panel_pass = secrets.token_urlsafe(10).replace("-", "").replace("_", "")[:12]
    elif not re.match(r"^[\x21-\x7e]{8,64}$", panel_pass):
        return {"ok": False, "error": "رمز پنل وب ربات باید ۸ تا ۶۴ حرف انگلیسی، عدد یا علامت و بدون فاصله باشد."}

    os.makedirs(DATA_DIR, exist_ok=True)
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        f.write(f"[{time.strftime('%H:%M:%S')}] Starting Over-Panel VPN Sales Bot setup for {domain}...\n")

    job_cfg = {
        "domain": domain,
        "botToken": bot_token,
        "adminId": int(admin_id),
        "panelUser": panel_user,
        "panelPass": panel_pass,
        "support": support,
        "botTitle": bot_title,
        "email": email,
        "zipPath": zip_path,
    }
    with open(JOB_CFG_FILE, "w", encoding="utf-8") as f:
        json.dump(job_cfg, f, ensure_ascii=False)
    os.chmod(JOB_CFG_FILE, 0o600)

    write_state("running", 5, "شروع فرآیند نصب...", "در حال بررسی پیش‌نیازهای سرور")

    subprocess.Popen(
        [sys.executable, os.path.abspath(__file__), "_worker"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    return {"ok": True, "started": True, "message": "فرآیند نصب و فعال‌سازی ربات فروش شروع شد."}


DOMAINS_WORKER_TPL = '#!/bin/bash\n# Overal: owners\' own (sub)domains for the app download page. Runs every minute as root.\nDATA="__DATA__"; WEB="__WEB__"; CONF="__CONF__"; EMAIL="__EMAIL__"\nD="$DATA/domains"; [ -d "$D" ] || exit 0\nexec 9>/run/overal-domains.lock; flock -n 9 || exit 0\nBASE=$(php -r \'$c=require $argv[1]; echo rtrim($c["base_url"],"/")."/";\' "$CONF")\nMAIN=$(php -r \'echo parse_url($argv[1], PHP_URL_HOST);\' "$BASE")\nBPATH=$(php -r \'echo parse_url($argv[1], PHP_URL_PATH) ?: "/";\' "$BASE")\nstate() { php -r \'file_put_contents($argv[1], json_encode(["domain"=>$argv[2],"state"=>$argv[3],"msg"=>$argv[4],"at"=>time(),"try"=>(int)$argv[5]], JSON_UNESCAPED_UNICODE));\' "$1" "$2" "$3" "$4" "${5:-0}"; chmod 644 "$1"; chown www-data:www-data "$1"; }\nfield() { php -r \'$j=json_decode((string)@file_get_contents($argv[1]),true)?:[]; echo $j[$argv[2]] ?? "";\' "$1" "$2"; }\nsite() { if [ "$WEB" = "nginx" ]; then echo "/etc/nginx/sites-available/overal-dom-$1.conf"; else echo "/etc/apache2/sites-available/overal-dom-$1.conf"; fi; }\ndrop() {  # remove the site of one bot\n  local f old; f=$(site "$1"); [ -f "$f" ] || return 0\n  old=$(grep -m1 -oE \'server_name [^;]+|ServerName .+\' "$f" | awk \'{print $2}\')\n  if [ "$WEB" = "nginx" ]; then rm -f "$f" "/etc/nginx/sites-enabled/overal-dom-$1.conf"; nginx -t >/dev/null 2>&1 && systemctl reload nginx\n  else a2dissite "overal-dom-$1" >/dev/null 2>&1; a2dissite "overal-dom-$1-le-ssl" >/dev/null 2>&1; rm -f "$f" "/etc/apache2/sites-available/overal-dom-$1-le-ssl.conf"; systemctl reload apache2; fi\n  [ -n "$old" ] && certbot delete --cert-name "$old" --non-interactive >/dev/null 2>&1\n}\nMYIPS=" $(hostname -I 2>/dev/null) $(curl -s4 --max-time 6 https://api.ipify.org 2>/dev/null) $(getent ahosts "$MAIN" | awk \'{print $1}\' | sort -u | tr \'\\n\' \' \') "\nfor J in "$D"/t*.json; do\n  [ -f "$J" ] || continue\n  TID=$(basename "$J" .json); TID=${TID#t}; [[ "$TID" =~ ^[0-9]+$ ]] || continue\n  S="$D/t$TID.state"; DOM=$(field "$J" domain)\n  if [ -z "$DOM" ]; then drop "$TID"; rm -f "$S"; continue; fi\n  if ! [[ "$DOM" =~ ^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z]{2,}$ ]]; then state "$S" "$DOM" err "آدرس دامنه درست نیست."; continue; fi\n  OLDDOM=$(field "$S" domain); OLDST=$(field "$S" state); TRY=$(field "$S" try); TRY=${TRY:-0}\n  F=$(site "$TID")\n  if [ "$OLDDOM" = "$DOM" ] && [ "$OLDST" = "ok" ] && [ -f "$F" ]; then continue; fi\n  if [ "$OLDDOM" != "$DOM" ]; then drop "$TID"; TRY=0; fi\n  # 1) DNS must point at this server\n  IPS=$(getent ahosts "$DOM" | awk \'{print $1}\' | sort -u | tr \'\\n\' \' \')\n  if [ -z "$IPS" ]; then state "$S" "$DOM" dns "رکورد DNS هنوز پیدا نشد. رکورد را بسازید و چند دقیقه صبر کنید."; continue; fi\n  HIT=0; for ip in $IPS; do [[ "$MYIPS" == *" $ip "* ]] && HIT=1; done\n  if [ "$HIT" = "0" ]; then state "$S" "$DOM" dns "دامنه به IP دیگری اشاره می\u200cکند: $IPS — مقدار رکورد را IP همین سرور بگذارید و پروکسی کلودفلر را خاموش کنید."; continue; fi\n  # 2) the site: every address on that host opens this bot\'s download page\n  if [ ! -f "$F" ]; then\n    if [ "$WEB" = "nginx" ]; then\n      cat > "$F" <<NGX\nserver {\n    listen 80; listen [::]:80;\n    server_name $DOM;\n    location /.well-known/acme-challenge/ { root /var/www/html; }\n    location / {\n        rewrite ^ ${BPATH}t/$TID/settings/app_dl.php break;\n        proxy_pass https://127.0.0.1;\n        proxy_ssl_server_name on; proxy_ssl_name $MAIN; proxy_set_header Host $MAIN;\n        proxy_set_header X-Forwarded-Host \\$host; proxy_set_header X-Real-IP \\$remote_addr;\n        proxy_buffering off; proxy_read_timeout 300s;\n    }\n}\nNGX\n      ln -sf "$F" "/etc/nginx/sites-enabled/overal-dom-$TID.conf"\n      if ! nginx -t >/dev/null 2>&1; then rm -f "$F" "/etc/nginx/sites-enabled/overal-dom-$TID.conf"; state "$S" "$DOM" err "تنظیم وب\u200cسرور رد شد؛ به پشتیبانی اورال خبر دهید."; continue; fi\n      systemctl reload nginx\n    else\n      cat > "$F" <<APC\n<VirtualHost *:80>\n    ServerName $DOM\n    DocumentRoot /var/www/html\n    SSLProxyEngine on\n    SSLProxyVerify none\n    SSLProxyCheckPeerName off\n    SSLProxyCheckPeerCN off\n    RewriteEngine On\n    RewriteRule ^/\\.well-known/acme-challenge/ - [L]\n    RewriteRule ^/.*\\$ https://$MAIN${BPATH}t/$TID/settings/app_dl.php [P,QSA,L]\n</VirtualHost>\nAPC\n      a2ensite "overal-dom-$TID" >/dev/null 2>&1\n      if ! apache2ctl configtest >/dev/null 2>&1; then a2dissite "overal-dom-$TID" >/dev/null 2>&1; rm -f "$F"; state "$S" "$DOM" err "تنظیم وب\u200cسرور رد شد؛ به پشتیبانی اورال خبر دهید."; continue; fi\n      systemctl reload apache2\n    fi\n  fi\n  # 3) certificate (after a failed try it waits 30 minutes, so Let\'s Encrypt limits are never hit)\n  NOW=$(date +%s); if [ "$OLDST" = "err" ] && [ $((NOW - TRY)) -lt 1800 ]; then continue; fi\n  state "$S" "$DOM" ssl "در حال گرفتن گواهی SSL…" "$NOW"\n  if [ "$WEB" = "nginx" ]; then OUT=$(certbot --nginx --non-interactive --agree-tos --keep-until-expiring -m "$EMAIL" -d "$DOM" --redirect 2>&1); RC=$?\n  else OUT=$(certbot --apache --non-interactive --agree-tos --keep-until-expiring -m "$EMAIL" -d "$DOM" --redirect 2>&1); RC=$?; fi\n  if [ "$RC" -eq 0 ]; then state "$S" "$DOM" ok "فعال است: https://$DOM" "$NOW"\n  else state "$S" "$DOM" err "گرفتن SSL نشد؛ ۳۰ دقیقه دیگر خودکار دوباره امتحان می\u200cشود. $(echo "$OUT" | grep -iE \'detail|error\' | tail -1 | cut -c1-200)" "$NOW"; fi\ndone\n'


def build_nginx_vhost(domain, php_sock):
    lines = [
        "server {",
        "    listen 80;",
        "    listen [::]:80;",
        f"    server_name {domain};",
        "    root /var/www/html;",
        "    index index.php index.html;",
        "    client_max_body_size 100m;",
        "",
        "    gzip on;",
        "    gzip_vary on;",
        "    gzip_comp_level 5;",
        "    gzip_min_length 1024;",
        "    gzip_proxied any;",
        "    gzip_types text/plain text/css text/xml application/json application/javascript application/xml image/svg+xml;",
        "",
        "    rewrite ^/overal-bot/t/(\\d+)/(.*)$ /overal-bot/$2?_t=$1 last;",
        "",
        "    location ~ ^/overal-bot/(core|install|phpqrcode|panel/includ|panel/langs)/ { deny all; }",
        "    location ~ (baseInfo\\.php|/\\.git|/\\.ht|\\.sh$|\\.sql$) { deny all; }",
        "    location ~* ^/overal-bot/.+\\.(css|js|woff2?|ttf)$ { expires 1d; access_log off; try_files $uri =404; }",
        "    location ~* ^/overal-bot/.+\\.(png|jpe?g|webp|gif|svg|ico)$ { expires 1h; access_log off; try_files $uri =404; }",
        "",
        "    location ~ ^/overal-bot/.+\\.php$ {",
        "        include snippets/fastcgi-php.conf;",
        f"        fastcgi_pass unix:{php_sock};",
        "        fastcgi_read_timeout 300;",
        "    }",
        "    location = /overal-bot/admin { return 404; }",
        "    location = /overal-bot/admin/ { return 404; }",
        "    location ~ ^/overal-bot/admin/.*\\.php$ { return 404; }",
        "    location = / { return 302 /overal-bot/panel/; }",
        "    location = /overal-bot/panel { return 301 /overal-bot/panel/; }",
        "    location /overal-bot/ { try_files $uri $uri/ =404; }",
        "}",
    ]
    return "\n".join(lines) + "\n"


def build_apache_vhost(domain):
    lines = [
        "<VirtualHost *:80>",
        f"    ServerName {domain}",
        "    DocumentRoot /var/www/html",
        "    <Directory /var/www/html/overal-bot>",
        "        AllowOverride All",
        "    </Directory>",
        "</VirtualHost>",
    ]
    return "\n".join(lines) + "\n"


def run_install_worker():
    try:
        cfg = json.load(open(JOB_CFG_FILE, "r", encoding="utf-8"))
    except Exception as exc:
        write_state("error", 0, "خطای فایل پیکربندی", str(exc))
        return

    domain = cfg["domain"]
    bot_token = cfg["botToken"]
    admin_id = cfg["adminId"]
    panel_user = cfg["panelUser"]
    panel_pass = cfg["panelPass"]
    support = cfg["support"]
    bot_title = cfg["botTitle"]
    email = cfg["email"]
    zip_path = cfg["zipPath"]

    try:
        write_state("running", 12, "نصب پیش‌نیازها (PHP, MySQL, Nginx, Certbot)...")
        web = detect_webserver()
        log_line(f"Detected web server: {web}")

        env = os.environ.copy()
        env["DEBIAN_FRONTEND"] = "noninteractive"
        need_pkgs = []
        if not shutil.which("php"):
            need_pkgs += ["php-fpm", "php-cli", "php-mysql", "php-mbstring", "php-zip", "php-gd", "php-curl", "php-xml", "php-soap"]
        else:
            _, ext_out, _ = sh("php -m")
            mods = {m.strip().lower() for m in ext_out.splitlines()}
            for m_name, pkg in [("mysqli", "php-mysql"), ("mbstring", "php-mbstring"), ("curl", "php-curl"), ("gd", "php-gd"), ("zip", "php-zip"), ("xml", "php-xml"), ("soap", "php-soap")]:
                if m_name not in mods:
                    need_pkgs.append(pkg)
            if not detect_php_fpm()[0]:
                need_pkgs.append("php-fpm")

        if not shutil.which("mysql") and not shutil.which("mariadb"):
            need_pkgs.append("mariadb-server")
        if web == "nginx" and not shutil.which("nginx"):
            need_pkgs += ["nginx", "python3-certbot-nginx"]
        elif web == "nginx" and not shutil.which("certbot"):
            need_pkgs += ["certbot", "python3-certbot-nginx"]
        elif web == "apache" and not shutil.which("certbot"):
            need_pkgs += ["certbot", "python3-certbot-apache"]
        if not shutil.which("unzip"):
            need_pkgs.append("unzip")
        if not shutil.which("cron"):
            need_pkgs.append("cron")
        if not shutil.which("sudo"):
            need_pkgs.append("sudo")
        if not shutil.which("curl"):
            need_pkgs.append("curl")

        if need_pkgs:
            uniq_pkgs = sorted(set(need_pkgs))
            log_line("Installing packages: " + " ".join(uniq_pkgs))
            sh("apt-get update -qq", timeout=120, env=env)
            rc, out, err = sh("apt-get install -y -qq --no-install-recommends " + " ".join(uniq_pkgs), timeout=420, env=env)
            if rc != 0:
                if "mariadb-server" in uniq_pkgs:
                    uniq_pkgs = [p if p != "mariadb-server" else "mysql-server" for p in uniq_pkgs]
                    rc, out, err = sh("apt-get install -y -qq --no-install-recommends " + " ".join(uniq_pkgs), timeout=420, env=env)
                if rc != 0:
                    raise RuntimeError(f"خطا در نصب پکیج‌ها: {err[-300:] or out[-300:]}")
            log_line("Packages installed successfully.")
        else:
            log_line("All system packages already present.")

        # php-ssh2 is used by the bot for node backups / system info; optional, never fatal
        _, ext_all, _ = sh("php -m")
        if "ssh2" not in {m_.strip().lower() for m_ in ext_all.splitlines()}:
            rc_s, _, _ = sh("apt-get install -y -qq --no-install-recommends php-ssh2", timeout=180, env=env)
            log_line("php-ssh2 " + ("installed" if rc_s == 0 else "not available (optional, skipped)"))

        db_svc, _ = detect_db_service()
        sh(f"systemctl enable --now {db_svc} cron", timeout=30)
        php_svc, _, php_sock = detect_php_fpm()
        if php_svc:
            sh(f"systemctl enable --now {php_svc}", timeout=30)
            _, _, php_sock = detect_php_fpm()
        sh(f"systemctl enable --now {web}", timeout=30)

        write_state("running", 35, "استخراج سورس پاک‌سازی‌شده ربات و پنل وب...")
        tmp_dir = "/tmp/overal_deploy_tmp"
        if os.path.exists(tmp_dir):
            shutil.rmtree(tmp_dir)
        os.makedirs(tmp_dir, exist_ok=True)
        rc, _, err = sh(f"unzip -oq '{zip_path}' -d '{tmp_dir}'", timeout=60)
        if rc != 0:
            raise RuntimeError(f"Unzip failed: {err}")
        src_root = os.path.join(tmp_dir, "overal")
        if not os.path.isfile(os.path.join(src_root, "bot.php")):
            raise RuntimeError("Invalid overal-salesbot.zip structure")

        os.makedirs("/var/www/html", exist_ok=True)
        if os.path.isdir(APP_DIR):
            shutil.rmtree(APP_DIR)
        shutil.move(src_root, APP_DIR)
        shutil.rmtree(tmp_dir, ignore_errors=True)
        sh(f"chown -R www-data:www-data '{APP_DIR}' && find '{APP_DIR}' -type d -exec chmod 755 {{}} + && find '{APP_DIR}' -type f -exec chmod 644 {{}} +", timeout=60)

        ctl_src = os.path.join(APP_DIR, "core", "overal-ctl.sh")
        if os.path.isfile(ctl_src):
            sh(f"install -o root -g root -m 755 '{ctl_src}' /usr/local/sbin/overal-ctl")
            with open("/etc/sudoers.d/overal", "w", encoding="utf-8") as sf:
                sf.write("www-data ALL=(root) NOPASSWD: /usr/local/sbin/overal-ctl\n")
            os.chmod("/etc/sudoers.d/overal", 0o440)
            if sh("visudo -cf /etc/sudoers.d/overal")[0] != 0:
                try:
                    os.remove("/etc/sudoers.d/overal")
                except Exception:
                    pass
                log_line("WARN: sudoers check failed; server-control helper disabled")
        log_line(f"Deployed cleaned bot + web panel to {APP_DIR} (Owner SaaS panel removed).")

        write_state("running", 48, "پیکربندی PHP و بهینه‌سازی کارایی...")
        for ini_d in ("/etc/php/*/fpm/conf.d", "/etc/php/*/apache2/conf.d"):
            sh(f'for d in {ini_d}; do [ -d "$d" ] && printf "upload_max_filesize = 100M\\npost_max_size = 100M\\nmax_execution_time = 300\\nmemory_limit = 512M\\n" > "$d/99-overal.ini"; done')
        # php-fpm workers sized to server memory + opcache (same tuning as the original installer)
        try:
            mem_mb = 1024
            for ln in open("/proc/meminfo", encoding="utf-8"):
                if ln.startswith("MemTotal"):
                    mem_mb = int(ln.split()[1]) // 1024
                    break
            maxc = max(10, min(80, mem_mb // 60))
            sh(
                'for f in /etc/php/*/fpm/pool.d/www.conf; do [ -f "$f" ] || continue; '
                'CUR=$(awk -F"= *" \'/^pm.max_children/ {print $2}\' "$f"); CUR=${CUR:-0}; '
                f'if [ "$CUR" -lt {maxc} ]; then sed -i -E "s/^pm.max_children = .*/pm.max_children = {maxc}/; '
                's/^pm.start_servers = .*/pm.start_servers = 6/; s/^pm.min_spare_servers = .*/pm.min_spare_servers = 4/; '
                's/^pm.max_spare_servers = .*/pm.max_spare_servers = 12/" "$f"; fi; '
                'grep -q "^pm.max_requests" "$f" || echo "pm.max_requests = 500" >> "$f"; done'
            )
            sh(
                'for d in /etc/php/*/fpm/conf.d; do [ -d "$d" ] && printf "opcache.enable=1\\nopcache.memory_consumption=128\\n'
                'opcache.max_accelerated_files=20000\\nopcache.validate_timestamps=1\\nopcache.revalidate_freq=2\\n'
                'opcache.interned_strings_buffer=16\\nrealpath_cache_size=4096K\\nrealpath_cache_ttl=600\\n" > "$d/98-overal-opcache.ini"; done'
            )
            log_line(f"php-fpm tuned: up to {maxc} workers + opcache")
        except Exception as exc_t:
            log_line(f"WARN: php tuning skipped: {exc_t}")
        if php_svc:
            sh(f"systemctl restart {php_svc}", timeout=30)

        write_state("running", 58, "راه‌اندازی دیتابیس MySQL و فایل تنظیمات...")
        os.makedirs(CONF_DIR, exist_ok=True)
        os.makedirs(DATA_DIR, exist_ok=True)
        sh(f"chown -R www-data:www-data '{DATA_DIR}' && chmod 750 '{DATA_DIR}'")

        if not os.path.isfile(CONF_FILE):
            db_pass = secrets.token_hex(16)
            cron_key = secrets.token_hex(20)
            sql_init = (
                "CREATE DATABASE IF NOT EXISTS overal_master CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;\n"
                "DROP USER IF EXISTS 'overal_app'@'localhost';\n"
                f"CREATE USER 'overal_app'@'localhost' IDENTIFIED BY '{db_pass}';\n"
                "GRANT ALL PRIVILEGES ON `overal_master`.* TO 'overal_app'@'localhost';\n"
                "GRANT ALL PRIVILEGES ON `ovt\\_%`.* TO 'overal_app'@'localhost';\n"
                "FLUSH PRIVILEGES;\n"
            )
            p_sql = subprocess.run(["mysql"], input=sql_init, capture_output=True, text=True, timeout=30)
            if p_sql.returncode != 0:
                raise RuntimeError(f"MySQL setup failed: {p_sql.stderr.strip()[:280]}")

            schema_sql = open(os.path.join(APP_DIR, "core", "master_schema.sql"), "r", encoding="utf-8").read()
            p_sc = subprocess.run(["mysql", "overal_master"], input=schema_sql, capture_output=True, text=True, timeout=30)
            if p_sc.returncode != 0:
                raise RuntimeError(f"Master schema failed: {p_sc.stderr.strip()[:280]}")

            conf_php = (
                "<?php\nreturn [\n"
                "    'db_host'          => 'localhost',\n"
                "    'db_user'          => 'overal_app',\n"
                f"    'db_pass'          => '{db_pass}',\n"
                "    'master_db'        => 'overal_master',\n"
                "    'tenant_db_prefix' => 'ovt_',\n"
                f"    'base_url'         => 'https://{domain}/overal-bot/',\n"
                f"    'data_dir'         => '{DATA_DIR}',\n"
                f"    'cron_key'         => '{cron_key}',\n"
                f"    'support'          => {json.dumps(support)},\n"
                "    'timezone'         => 'Asia/Tehran',\n"
                "    'telegram_api'     => 'https://api.telegram.org',\n"
                "    'owner_bot_token'  => '',\n"
                "    'owner_chat_id'    => '',\n"
                "    'node_key'         => '',\n"
                "    'master_url'       => '',\n"
                "];\n"
            )
            with open(CONF_FILE, "w", encoding="utf-8") as cf:
                cf.write(conf_php)
            sh(f"chown -R root:www-data '{CONF_DIR}' && chmod 750 '{CONF_DIR}' && chmod 640 '{CONF_FILE}'")
            log_line("Created overal_master database & /etc/overal/config.php")
        else:
            upd_cfg_php = """
            $f = '/etc/overal/config.php';
            $c = require $f;
            $c['base_url'] = 'https://' . getenv('OV_DOMAIN') . '/overal-bot/';
            $c['support']  = getenv('OV_SUPPORT');
            file_put_contents($f, "<?php\\nreturn " . var_export($c, true) . ";\\n");
            echo '{"ok":true}';
            """
            run_php(upd_cfg_php, extra_env={"OV_DOMAIN": domain, "OV_SUPPORT": support})
            sh(f"chown root:www-data '{CONF_FILE}' && chmod 640 '{CONF_FILE}'")
            log_line("Updated existing /etc/overal/config.php with new domain/support.")

        rc_m, out_m, _ = sh(f"sudo -u www-data php '{APP_DIR}/core/migrate.php'", timeout=45)
        log_line(f"migrate.php rc={rc_m} {out_m[:180]}")

        write_state("running", 72, f"پیکربندی وب‌سرور ({web}) و دریافت گواهی SSL برای {domain}...")
        if web == "nginx":
            _, _, php_sock = detect_php_fpm()
            if not php_sock:
                raise RuntimeError("سوکت php-fpm در /run/php پیدا نشد.")
            ngx_file = "/etc/nginx/sites-available/overal-bot.conf"
            with open(ngx_file, "w", encoding="utf-8") as nf:
                nf.write(build_nginx_vhost(domain, php_sock))
            sh(f"ln -sf '{ngx_file}' /etc/nginx/sites-enabled/overal-bot.conf")
            rc_t, _, err_t = sh("nginx -t")
            if rc_t != 0:
                raise RuntimeError(f"خطای کانفیگ Nginx: {err_t[:300]}")
            sh("systemctl reload nginx")
            log_line(f"Nginx vhost active for {domain}. Requesting SSL certificate...")
            ssl_err = get_certificate(domain, email, "nginx")
            if ssl_err:
                raise RuntimeError(ssl_err)
            sh("nginx -t && systemctl reload nginx")
        else:
            apc_file = "/etc/apache2/sites-available/overal.conf"
            with open(apc_file, "w", encoding="utf-8") as af:
                af.write(build_apache_vhost(domain))
            sh("a2enmod rewrite deflate expires >/dev/null 2>&1; a2ensite overal.conf >/dev/null 2>&1; systemctl reload apache2")
            ssl_err = get_certificate(domain, email, "apache")
            if ssl_err:
                raise RuntimeError(ssl_err)
        log_line(f"HTTPS SSL certificate ready for {domain}!")

        write_state("running", 88, "ثبت ربات در دیتابیس و اتصال وبهوک تلگرام...")
        prov_php = """
        require_once '/var/www/html/overal-bot/core/master.php';
        $token = getenv('OV_TOKEN');
        $adminId = (int)getenv('OV_ADMIN');
        $title = getenv('OV_TITLE') ?: 'Over-Panel VPN Bot';
        $pUser = getenv('OV_PUSER') ?: 'admin';
        $pPass = getenv('OV_PPASS');

        $me = tg($token, 'getMe', [], 12);
        if (empty($me['ok']) || empty($me['result']['id'])) {
            echo json_encode(['ok' => false, 'error' => 'توکن ربات توسط تلگرام تایید نشد: ' . ($me['description'] ?? 'timeout')], JSON_UNESCAPED_UNICODE);
            exit(1);
        }
        $botId = (int)$me['result']['id'];
        $botUser = (string)($me['result']['username'] ?? '');
        $botName = mb_substr(trim(($me['result']['first_name'] ?? '') . ' ' . ($me['result']['last_name'] ?? '')), 0, 128);
        $expires = '2099-12-31 23:59:59';
        $features = json_encode(['mini' => 1, 'opay' => 1, 'app' => 1, 'max_servers' => 0, 'max_users' => 0]);

        $ex = tenant_get(1);
        if ($ex) {
            $sec = $ex['webhook_secret'] ?: bin2hex(random_bytes(24));
            overal_q(
                "UPDATE tenants SET `title`=?, bot_token=?, bot_id=?, bot_username=?, bot_name=?, admin_id=?, `plan`='premium', `status`='active', expires_at=?, webhook_secret=?, features=?, panel_user=?, panel_pass_enc=?, node_id=0, moved_at=NULL WHERE id=1",
                'ssississsss',
                $title, $token, $botId, $botUser, $botName, $adminId, $expires, $sec, $features, $pUser, overal_encrypt($pPass)
            );
            $tid = 1;
        } else {
            $sec = bin2hex(random_bytes(24));
            overal_q(
                "INSERT INTO tenants (id, `title`, bot_token, bot_id, bot_username, bot_name, admin_id, `plan`, `status`, expires_at, webhook_secret, features, panel_user, panel_pass_enc, `note`) VALUES (1,?,?,?,?,?,?,'premium','active',?,?,?,?,?,'Over-Panel Integrated')",
                'ssississsss',
                $title, $token, $botId, $botUser, $botName, $adminId, $expires, $sec, $features, $pUser, overal_encrypt($pPass)
            );
            $tid = 1;
        }

        $hasDb = (bool)master_db()->query("SELECT 1 FROM `" . tenant_db_name($tid) . "`.`setting` LIMIT 1");
        if (!$hasDb) tenant_db_init($tid);
        tenant_db_upgrade($tid);
        tenant_data_dir($tid);

        $t = tenant_get($tid);
        $wh = tenant_set_webhook($t, true);
        if (empty($wh['ok'])) {
            echo json_encode(['ok' => false, 'error' => 'ثبت وبهوک تلگرام ناموفق بود: ' . ($wh['description'] ?? 'unknown')], JSON_UNESCAPED_UNICODE);
            exit(1);
        }
        echo json_encode([
            'ok' => true,
            'botUsername' => $botUser,
            'botName' => $botName,
            'panelUrl' => overal_panel_url(),
            'panelUser' => $pUser,
            'webhookUrl' => tenant_bot_url($tid) . 'bot.php',
        ], JSON_UNESCAPED_UNICODE);
        """
        ok_pr, pr_res = run_php(prov_php, extra_env={
            "OV_TOKEN": bot_token,
            "OV_ADMIN": str(admin_id),
            "OV_TITLE": bot_title,
            "OV_PUSER": panel_user,
            "OV_PPASS": panel_pass,
        }, timeout=40)
        if not ok_pr or not pr_res.get("ok"):
            raise RuntimeError(pr_res.get("error") or "خطا در راه‌اندازی ربات")
        log_line(f"Bot @{pr_res.get('botUsername')} provisioned & webhook set: {pr_res.get('webhookUrl')}")

        ok_w, why = setup_private_panel(force=True)
        log_line("private panel address: " + why)
        # the same domain on the page "Domains": that file is written again to match the bot
        sh(f"python3 '{os.path.join(os.path.dirname(os.path.abspath(__file__)), 'overpanel-domains.py')}' refresh </dev/null", timeout=60)

        write_state("running", 96, "تنظیم کرون خودکار ربات (یادآوری، تمدید، بکاپ)...")
        sh(f"touch '{DATA_DIR}/php-errors.log' /var/log/overal-cron.log && chown www-data:www-data '{DATA_DIR}/php-errors.log' /var/log/overal-cron.log")
        with open("/etc/cron.d/overal", "w", encoding="utf-8") as cf:
            cf.write(f"* * * * * www-data /usr/bin/php {APP_DIR}/core/cron.php >> /var/log/overal-cron.log 2>&1\n")
        os.chmod("/etc/cron.d/overal", 0o644)

        # app-download-page custom domains (bot web panel writes DATA/domains/t1.json, this root job does DNS+nginx+SSL)
        os.makedirs(os.path.join(DATA_DIR, "domains"), exist_ok=True)
        os.makedirs(os.path.join(DATA_DIR, "updates"), exist_ok=True)
        sh(f"chown -R www-data:www-data '{DATA_DIR}' && chmod 770 '{DATA_DIR}/domains' '{DATA_DIR}/updates'")
        if web == "nginx":
            worker = (DOMAINS_WORKER_TPL
                      .replace("__DATA__", DATA_DIR)
                      .replace("__WEB__", web)
                      .replace("__CONF__", CONF_FILE)
                      .replace("__EMAIL__", email or ("admin@" + domain)))
            with open("/usr/local/sbin/overal-domains", "w", encoding="utf-8") as wf:
                wf.write(worker)
            os.chmod("/usr/local/sbin/overal-domains", 0o755)
            with open("/etc/cron.d/overal-domains", "w", encoding="utf-8") as df:
                df.write("* * * * * root /usr/local/sbin/overal-domains >> /var/log/overal-domains.log 2>&1\n")
            os.chmod("/etc/cron.d/overal-domains", 0o644)
        with open("/etc/logrotate.d/overal", "w", encoding="utf-8") as lf:
            lf.write("/var/log/overal-cron.log /var/log/overal-domains.log { weekly rotate 4 compress missingok notifempty copytruncate }\n")
        sh("systemctl enable --now certbot.timer >/dev/null 2>&1 || true")
        sh(f"chown -R www-data:www-data '{DATA_DIR}'")
        try:
            os.remove(JOB_CFG_FILE)
        except Exception:
            pass

        log_line("SUCCESS: Over-Panel VPN Sales Bot & Web Panel are LIVE!")
        write_state("done", 100, "ربات فروش و پنل وب با موفقیت فعال شدند!", f"@{pr_res.get('botUsername')} آماده استفاده است.", {
            "botUsername": pr_res.get("botUsername", ""),
            "panelUrl": pr_res.get("panelUrl", ""),
            "panelUser": pr_res.get("panelUser", ""),
        })
    except Exception as exc:
        log_line(f"ERROR: {exc}")
        write_state("error", 0, "خطا در نصب/فعال‌سازی", str(exc))


def action_toggle(payload):
    if not os.path.isfile(CONF_FILE):
        return {"ok": False, "error": "ربات فروش هنوز نصب نشده است."}
    enable = bool(payload.get("enable"))
    php_code = """
    require_once '/var/www/html/overal-bot/core/master.php';
    $en = getenv('OV_EN') === '1';
    $t = tenant_get(1);
    if (!$t) { echo '{"ok":false,"error":"ربات ثبت نشده است."}'; exit; }
    if ($en) {
        overal_q("UPDATE tenants SET `status`='active', expires_at='2099-12-31 23:59:59' WHERE id=1");
        $t = tenant_get(1);
        $wh = tenant_set_webhook($t, false);
        echo json_encode(['ok' => !empty($wh['ok']), 'active' => true, 'message' => !empty($wh['ok']) ? 'ربات فعال شد و وبهوک متصل گردید.' : ('خطا در اتصال وبهوک: ' . ($wh['description'] ?? ''))], JSON_UNESCAPED_UNICODE);
    } else {
        overal_q("UPDATE tenants SET `status`='suspended' WHERE id=1");
        tg($t['bot_token'], 'deleteWebhook', ['drop_pending_updates' => 'false'], 10);
        echo json_encode(['ok' => true, 'active' => false, 'message' => 'ربات موقتاً متوقف شد.'], JSON_UNESCAPED_UNICODE);
    }
    """
    ok_p, res = run_php(php_code, extra_env={"OV_EN": "1" if enable else "0"}, timeout=20)
    return res if ok_p else {"ok": False, "error": res.get("error", "toggle failed")}


def action_update_config(payload):
    # the panel only passes on the action names it knows, so the address and login of the web panel come in here
    if payload.get("webAccess"):
        return action_web_access(payload)
    if not os.path.isfile(CONF_FILE):
        return {"ok": False, "error": "ربات فروش هنوز نصب نشده است."}
    bot_token = str(payload.get("botToken") or "").strip()
    admin_id = re.sub(r"\D", "", str(payload.get("adminId") or "").strip())
    panel_user = re.sub(r"[^a-zA-Z0-9_]", "", str(payload.get("panelUser") or "").strip()).lower()
    panel_pass = str(payload.get("panelPass") or "").strip()
    support = str(payload.get("support") or "").strip()
    bot_title = str(payload.get("botTitle") or "").strip()[:80]
    if support and not support.startswith("@") and not support.startswith("http"):
        support = "@" + support

    php_code = """
    require_once '/var/www/html/overal-bot/core/master.php';
    $t = tenant_get(1);
    if (!$t) { echo '{"ok":false,"error":"ربات ثبت نشده است."}'; exit; }

    $tok = getenv('OV_TOKEN');
    $aid = getenv('OV_ADMIN');
    $pu  = getenv('OV_PUSER');
    $pp  = getenv('OV_PPASS');
    $sup = getenv('OV_SUP');
    $ttl = getenv('OV_TITLE');
    if (function_exists('overal_panel_pass_error')) {
        [$cu, $cp] = tenant_panel_creds(1);
        if ($pu === $cu) $pu = '';
        if ($pp === $cp) $pp = '';
        $e = $pu !== '' ? overal_panel_user_error($pu, 1) : '';
        if ($e === '' && $pp !== '') $e = overal_panel_pass_error($pp);
        if ($e !== '') { echo json_encode(['ok' => false, 'error' => $e], JSON_UNESCAPED_UNICODE); exit; }
    }

    if ($sup !== '__KEEP__') {
        $f = '/etc/overal/config.php';
        $c = require $f;
        $c['support'] = $sup;
        file_put_contents($f, "<?php\\nreturn " . var_export($c, true) . ";\\n");
    }

    $tokenChanged = false;
    if ($tok !== '' && $tok !== $t['bot_token']) {
        $me = tg($tok, 'getMe', [], 10);
        if (empty($me['ok']) || empty($me['result']['id'])) {
            echo json_encode(['ok' => false, 'error' => 'توکن جدید نامعتبر است: ' . ($me['description'] ?? 'timeout')], JSON_UNESCAPED_UNICODE);
            exit;
        }
        $bn = mb_substr(trim(($me['result']['first_name'] ?? '') . ' ' . ($me['result']['last_name'] ?? '')), 0, 128);
        overal_q("UPDATE tenants SET bot_token=?, bot_id=?, bot_username=?, bot_name=? WHERE id=1", 'siss', $tok, (int)$me['result']['id'], (string)($me['result']['username'] ?? ''), $bn);
        $tokenChanged = true;
    }
    if ($aid !== '') overal_q("UPDATE tenants SET admin_id=? WHERE id=1", 'i', (int)$aid);
    if ($ttl !== '') overal_q("UPDATE tenants SET `title`=? WHERE id=1", 's', $ttl);
    if ($pu !== '') overal_q("UPDATE tenants SET panel_user=? WHERE id=1", 's', $pu);
    if ($pp !== '') overal_q("UPDATE tenants SET panel_pass_enc=? WHERE id=1", 's', overal_encrypt($pp));

    if ($tokenChanged) {
        $t2 = tenant_get(1);
        tenant_set_webhook($t2, true);
    }
    echo json_encode(['ok' => true, 'message' => 'تنظیمات ربات با موفقیت ذخیره شد.'], JSON_UNESCAPED_UNICODE);
    """
    ok_p, res = run_php(php_code, extra_env={
        "OV_TOKEN": bot_token,
        "OV_ADMIN": admin_id,
        "OV_PUSER": panel_user,
        "OV_PPASS": panel_pass,
        "OV_SUP": support if "support" in payload else "__KEEP__",
        "OV_TITLE": bot_title,
    }, timeout=20)
    return res if ok_p else {"ok": False, "error": res.get("error", "update failed")}


def action_rewebhook(payload):
    if not os.path.isfile(CONF_FILE):
        return {"ok": False, "error": "ربات فروش هنوز نصب نشده است."}
    php_code = """
    require_once '/var/www/html/overal-bot/core/master.php';
    $t = tenant_get(1);
    if (!$t) { echo '{"ok":false,"error":"ربات ثبت نشده است."}'; exit; }
    $wh = tenant_set_webhook($t, true);
    $wi = tg($t['bot_token'], 'getWebhookInfo', [], 6);
    echo json_encode([
        'ok' => !empty($wh['ok']),
        'message' => !empty($wh['ok']) ? 'وبهوک تلگرام با موفقیت بازنشانی و متصل شد.' : ('خطا: ' . ($wh['description'] ?? 'unknown')),
        'webhook' => $wi['result'] ?? null,
    ], JSON_UNESCAPED_UNICODE);
    """
    ok_p, res = run_php(php_code, timeout=20)
    return res if ok_p else {"ok": False, "error": res.get("error", "rewebhook failed")}


# =====================================================================================================
# Private web panel of the bot: https://<domain>/<random code>/ with a login on every visit.
# The bot files are edited in place (each change is checked first and undone if anything fails), so custom
# changes in the installed bot stay as they are. The code, the username and the password live in the database.
# =====================================================================================================
WEB_VER = "14"
WEB_MARK = os.path.join(DATA_DIR, "op-web-panel.ver")

WEB_MASTER_PHP = """
/* OP_PRIVATE_PANEL_START: every bot has an own random panel address, https://<domain>/<code>/ */
function overal_panel_private() { return !empty(overal_conf('panel_private')); }
function tenant_panel_code($id, $new = false)
{
    $t = tenant_get($id);
    if (!$t) return '';
    $code = (string)($t['panel_path'] ?? '');
    if ($new || !preg_match('/^[a-z0-9]{14}$/', $code)) {
        $abc = 'abcdefghjkmnpqrstuvwxyz23456789';
        do {
            $code = '';
            for ($i = 0; $i < 14; $i++) $code .= $abc[random_int(0, strlen($abc) - 1)];
        } while (overal_q("SELECT id FROM tenants WHERE panel_path=?", 's', $code));
        overal_q("UPDATE tenants SET panel_path=? WHERE id=?", 'si', $code, (int)$id);
    }
    return $code;
}
/** Tenant that owns an address code, or 0. */
function overal_panel_code_tenant($code)
{
    if (!preg_match('/^[a-z0-9]{14}$/', (string)$code)) return 0;
    return (int)(overal_q("SELECT id FROM tenants WHERE panel_path=? AND `status`<>'deleted'", 's', $code)[0]['id'] ?? 0);
}
/** Username and password rules, the same in the bot, the web panel and Over-Panel. Returns an error text or ''. */
function overal_panel_user_error($user, $id)
{
    if (!preg_match('/^[a-z0-9_]{3,32}$/', $user)) return 'نام کاربری باید ۳ تا ۳۲ حرف انگلیسی کوچک، عدد یا _ باشد.';
    if (overal_q("SELECT id FROM tenants WHERE panel_user=? AND id<>?", 'si', $user, (int)$id)) return 'این نام کاربری قبلاً استفاده شده است.';
    return '';
}
function overal_panel_pass_error($pass)
{
    if (!preg_match('/^[\\x21-\\x7E]{8,64}$/', $pass)) return 'رمز باید ۸ تا ۶۴ کاراکتر انگلیسی و بدون فاصله باشد.';
    if (preg_match('/^(.)\\1+$/', $pass) || in_array(strtolower($pass), ['12345678', '123456789', '1234567890', 'password', 'admin123', 'qwertyui'], true)) return 'این رمز خیلی ساده است.';
    return '';
}
function overal_panel_url($id = 0)
{
    if (!overal_panel_private()) return overal_conf('base_url') . 'panel/';
    $id = (int)$id ?: (defined('OVERAL_TENANT_ID') ? (int)OVERAL_TENANT_ID : (int)(overal_q("SELECT id FROM tenants WHERE `status`<>'deleted' ORDER BY id LIMIT 1")[0]['id'] ?? 0));
    return preg_replace('#[^/]+/$#', '', overal_conf('base_url')) . tenant_panel_code($id) . '/';
}
/** Address of one page of the panel. */
function overal_panel_page($file, $id = 0) { return overal_panel_url($id) . (overal_panel_private() ? 'panel/' : '') . $file; }
/* OP_PRIVATE_PANEL_END */
"""

WEB_BOT_PHP = """<?php
/**
 * Bot: address, username and password of the web panel (command /panel and «🔗 آدرس پنل وب»).
 * Only the owner of the bot sees and changes the login; admins with the «پنل وب» permission get the button only.
 */
function op_web_view($note = '')
{
    global $from_id, $admin;
    $rows = [];
    $app = ov_webpanel_app_url();
    if (strpos($app, 'https://') === 0) $rows[] = [['text' => '🌐 باز کردن در تلگرام', 'web_app' => ['url' => $app]]];
    if ($from_id != $admin) {
        $rows[] = [['text' => '🔙 برگشت', 'callback_data' => 'managePanel']];
        return ["🌐 <b>پنل وب</b>\\n\\nبرای ورود روی دکمه‌ی زیر بزنید.", json_encode(['inline_keyboard' => $rows])];
    }
    [$user, $pass] = tenant_panel_creds(OVERAL_TENANT_ID);
    $url = overal_panel_url(OVERAL_TENANT_ID);
    $h = function ($v) { return htmlspecialchars((string)$v, ENT_QUOTES, 'UTF-8'); };
    $rows[] = [['text' => '🔐 باز کردن در مرورگر', 'url' => $url]];
    $rows[] = [['text' => '👤 تغییر نام کاربری', 'callback_data' => 'opWebUser'], ['text' => '🔑 تغییر رمز', 'callback_data' => 'opWebPass']];
    $rows[] = [['text' => '🎲 رمز تصادفی', 'callback_data' => 'opWebRand'], ['text' => '♻️ آدرس جدید', 'callback_data' => 'opWebAddr']];
    $rows[] = [['text' => '🔙 برگشت', 'callback_data' => 'managePanel']];
    $t = ($note !== '' ? $note . "\\n\\n" : '') . "🌐 <b>پنل وب ربات</b>\\n━━━━━━━━━━━━━━\\n🔗 آدرس:\\n<code>" . $h($url) . "</code>\\n\\n👤 نام کاربری: <code>" . $h($user) . "</code>\\n🔑 رمز: <tg-spoiler>" . $h($pass) . "</tg-spoiler>\\n\\nاین آدرس فقط مال ربات شماست و هر بار نام کاربری و رمز می‌خواهد. آن را برای کسی نفرستید.";
    return [$t, json_encode(['inline_keyboard' => $rows])];
}

function op_web_handle()
{
    global $data, $text, $from_id, $admin, $message_id, $userInfo, $cancelKey, $buttonValues, $removeKeyboard, $update;
    if (!function_exists('ov_webpanel_ok') || !ov_webpanel_ok()) return;
    $step = (string)($userInfo['step'] ?? '');
    $id = OVERAL_TENANT_ID;
    $isMsg = isset($update->message);

    if ($text === '/panel' || $data === 'overalWebPanel') {
        if ($step === 'opWebUser' || $step === 'opWebPass') setUser();
        if ($data) alert('');
        [$t, $k] = op_web_view();
        sendMessage($t, $k, 'HTML');
        exit();
    }
    if ($data === 'ovWebAddr') {
        [$t, $k] = op_web_view();
        editText($message_id, $t, $k, 'HTML');
        exit();
    }
    if ($from_id != $admin) return;

    if ($data === 'opWebUser' || $data === 'opWebPass') {
        alert('');
        setUser($data);
        sendMessage($data === 'opWebUser'
            ? "👤 <b>نام کاربری جدید</b> را بفرستید.\\n\\nفقط حروف انگلیسی کوچک، عدد و _ (۳ تا ۳۲ حرف)."
            : "🔑 <b>رمز جدید</b> را بفرستید.\\n\\nحداقل ۸ کاراکتر انگلیسی و بدون فاصله. پیام شما بعد از ثبت پاک می‌شود.", $cancelKey, 'HTML');
        exit();
    }
    if ($data === 'opWebRand') {
        tenant_panel_creds($id, true);
        tenant_log($id, 'panel_pass', 'random, from bot');
        alert('رمز جدید ساخته شد');
        [$t, $k] = op_web_view('✅ رمز جدید ساخته شد. رمز قبلی دیگر کار نمی‌کند.');
        editText($message_id, $t, $k, 'HTML');
        exit();
    }
    if ($data === 'opWebAddr') {
        editText($message_id, "♻️ <b>آدرس جدید ساخته شود؟</b>\\n\\nآدرس فعلی همان لحظه از کار می‌افتد و باید از آدرس جدید وارد شوید.",
            json_encode(['inline_keyboard' => [[['text' => '✅ بله، آدرس جدید', 'callback_data' => 'opWebAddrY']], [['text' => '🔙 برگشت', 'callback_data' => 'ovWebAddr']]]]), 'HTML');
        exit();
    }
    if ($data === 'opWebAddrY') {
        tenant_panel_code($id, true);
        tenant_log($id, 'panel_address', 'new, from bot');
        alert('آدرس جدید ساخته شد');
        [$t, $k] = op_web_view('✅ آدرس جدید ساخته شد. آدرس قبلی دیگر باز نمی‌شود.');
        editText($message_id, $t, $k, 'HTML');
        exit();
    }
    if (!$isMsg || ($step !== 'opWebUser' && $step !== 'opWebPass')) return;
    if ((string)$text === (string)($buttonValues['cancel'] ?? '') || strpos((string)$text, '/') === 0) return;   // the bot's own cancel and commands

    if ($step === 'opWebUser') {
        $v = strtolower(trim((string)$text));
        $err = overal_panel_user_error($v, $id);
        if ($err !== '') { sendMessage('⚠️ ' . $err, $cancelKey, 'HTML'); exit(); }
        overal_q("UPDATE tenants SET panel_user=? WHERE id=?", 'si', $v, $id);
        tenant_log($id, 'panel_user', 'changed from bot');
        $note = '✅ نام کاربری عوض شد.';
    } else {
        $v = trim((string)$text);
        delMessage();
        $err = overal_panel_pass_error($v);
        if ($err !== '') { sendMessage('⚠️ ' . $err, $cancelKey, 'HTML'); exit(); }
        overal_q("UPDATE tenants SET panel_pass_enc=? WHERE id=?", 'si', overal_encrypt($v), $id);
        tenant_log($id, 'panel_pass', 'changed from bot');
        $note = '✅ رمز عوض شد.';
    }
    setUser();
    sendMessage($note, $removeKeyboard ?? json_encode(['remove_keyboard' => true]), 'HTML');
    [$t, $k] = op_web_view();
    sendMessage($t, $k, 'HTML');
    exit();
}
"""

# the login page of the web panel (panel/op_login_view.php)
WEB_LOGIN_PHP = r'''<?php
/** Over-Panel: look of the login page of the bot's web panel. login.php does the checking; this file only draws the page. */
if (!isset($error, $info, $support)) exit;
[$op_c, $op_m] = ov_theme();
$op_i = function ($p, $s = 20) { return '<svg viewBox="0 0 24 24" width="' . $s . '" height="' . $s . '" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' . $p . '</svg>'; };
$op_a = function ($fa, $en) { return htmlspecialchars(ov_en() ? ov_x($en) : $fa); };
$op_link = ov_tg_link($support);
$op_out = ($_GET['e'] ?? '') === 'out';
$op_code = strtoupper(ov_lang());
// flags of the languages (drawings: country-flag-icons, MIT)
$op_fl = [
    'fa' => ['0 0 513 342', '<path fill="#FFF" d="M0 0h512v342H0z"/><path fill="#6DA544" d="M0 0h513v114H0z"/><g fill="#D80027"><path d="M0 227.9h513v114H0zM278.8 134.8c.1 2 8.7 26.2 4.4 39.4-6.6 20.3-15.8 21.8-19.8 24.5V134l-6.9-4.2-6.9 4.2v64.7c-4-2.7-12.4-2.4-19.8-24.5-4.3-12.7 5.7-37.3 5.8-39.2 0 0-9.5 8.1-15.8 24-5.9 14.8 1.9 49.6 29.5 54.8 2.3.4 4.7 5.6 7.2 5.6 2.1 0 4.1-5.2 6-5.5 28.4-4.6 35-41.7 29.9-55.6-5.4-14.6-13.6-23.5-13.6-23.5z"/></g><g fill="#FFF" opacity=".5"><path d="M44.6 98.9h22.3v24.4H44.6zM0 98.9h22.3v24.4H0zM89.2 98.9h22.3v24.4H89.2zM133.8 98.9h22.3v24.4h-22.3zM178.4 98.9h22.3v24.4h-22.3zM223 98.9h22.3v24.4H223zM267.7 98.9H290v24.4h-22.3zM312.3 98.9h22.3v24.4h-22.3zM356.9 98.9h22.3v24.4h-22.3zM401.5 98.9h22.3v24.4h-22.3zM446.1 98.9h22.3v24.4h-22.3zM490.7 98.9H513v24.4h-22.3zM44.6 216.9h22.3v25.5H44.6zM0 216.9h22.3v25.5H0zM89.2 216.9h22.3v25.5H89.2zM133.8 216.9h22.3v25.5h-22.3zM178.4 216.9h22.3v25.5h-22.3zM223 216.9h22.3v25.5H223zM267.7 216.9H290v25.5h-22.3zM312.3 216.9h22.3v25.5h-22.3zM356.9 216.9h22.3v25.5h-22.3zM401.5 216.9h22.3v25.5h-22.3zM446.1 216.9h22.3v25.5h-22.3zM490.7 216.9H513v25.5h-22.3z"/></g>'],
    'en' => ['0 0 513 342', '<path fill="#FFF" d="M0 0h513v342H0z"/><g fill="#D80027"><path d="M0 0h513v26.3H0zM0 52.6h513v26.3H0zM0 105.2h513v26.3H0zM0 157.8h513v26.3H0zM0 210.5h513v26.3H0zM0 263.1h513v26.3H0zM0 315.7h513V342H0z"/></g><path fill="#2E52B2" d="M0 0h256.5v184.1H0z"/><g fill="#FFF"><path d="m47.8 138.9-4-12.8-4.4 12.8H26.2l10.7 7.7-4 12.8 10.9-7.9 10.6 7.9-4.1-12.8 10.9-7.7zM104.1 138.9l-4.1-12.8-4.2 12.8H82.6l10.7 7.7-4 12.8 10.7-7.9 10.8 7.9-4-12.8 10.7-7.7zM160.6 138.9l-4.3-12.8-4 12.8h-13.5l11 7.7-4.2 12.8 10.7-7.9 11 7.9-4.2-12.8 10.7-7.7zM216.8 138.9l-4-12.8-4.2 12.8h-13.3l10.8 7.7-4 12.8 10.7-7.9 10.8 7.9-4.3-12.8 11-7.7zM100 75.3l-4.2 12.8H82.6L93.3 96l-4 12.6 10.7-7.8 10.8 7.8-4-12.6 10.7-7.9h-13.4zM43.8 75.3l-4.4 12.8H26.2L36.9 96l-4 12.6 10.9-7.8 10.6 7.8L50.3 96l10.9-7.9H47.8zM156.3 75.3l-4 12.8h-13.5l11 7.9-4.2 12.6 10.7-7.8 11 7.8-4.2-12.6 10.7-7.9h-13.2zM212.8 75.3l-4.2 12.8h-13.3l10.8 7.9-4 12.6 10.7-7.8 10.8 7.8-4.3-12.6 11-7.9h-13.5zM43.8 24.7l-4.4 12.6H26.2l10.7 7.9-4 12.7L43.8 50l10.6 7.9-4.1-12.7 10.9-7.9H47.8zM100 24.7l-4.2 12.6H82.6l10.7 7.9-4 12.7L100 50l10.8 7.9-4-12.7 10.7-7.9h-13.4zM156.3 24.7l-4 12.6h-13.5l11 7.9-4.2 12.7 10.7-7.9 11 7.9-4.2-12.7 10.7-7.9h-13.2zM212.8 24.7l-4.2 12.6h-13.3l10.8 7.9-4 12.7 10.7-7.9 10.8 7.9-4.3-12.7 11-7.9h-13.5z"/></g>'],
    'ar' => ['0 85.333 512 341.333', '<path fill="#055e1c" d="M0 85.333h512v341.333H0z"/><g fill="#FFF"><path d="M183.548 289.386c0 12.295 9.731 22.261 21.736 22.261h65.208c0 10.244 8.11 18.551 18.114 18.551h21.736c10.004 0 18.114-8.306 18.114-18.551v-22.261H183.548zM330.264 181.791v51.942c0 8.183-6.5 14.84-14.491 14.84v22.261c19.976 0 36.226-16.643 36.226-37.101v-51.942h-21.735zM174.491 233.734c0 8.183-6.5 14.84-14.491 14.84v22.261c19.976 0 36.226-16.643 36.226-37.101v-51.942H174.49v51.942z"/><path d="M297.661 181.788h21.736v51.942h-21.736zM265.057 211.473c0 2.046-1.625 3.71-3.623 3.71-1.998 0-3.623-1.664-3.623-3.71v-29.682h-21.736v29.682c0 2.046-1.625 3.71-3.623 3.71s-3.623-1.664-3.623-3.71v-29.682h-21.736v29.682c0 14.32 11.376 25.971 25.358 25.971 5.385 0 10.38-1.733 14.491-4.677 4.11 2.944 9.106 4.677 14.491 4.677 1.084 0 2.15-.078 3.2-.215-1.54 6.499-7.255 11.345-14.068 11.345v22.261c19.976 0 36.226-16.643 36.226-37.101v-51.943h-21.736l.002 29.682z"/><path d="M207.093 248.57h32.601v22.261h-32.601z"/></g>'],
    'tr' => ['0 0 513 342', '<path fill="#E30A17" d="M0 0h513v342H0z"/><path fill="#FFF" d="M259.7 118.6c-13.1-9.5-29-14.6-45.3-14.5-40.8 0-73.8 30.8-73.8 68.9s33.1 68.9 73.8 68.9c17.1 0 32.9-5.4 45.3-14.5-30 38.6-85.7 45.6-124.3 15.5s-45.6-85.7-15.5-124.3 85.7-45.6 124.3-15.5c5.8 4.5 11 9.8 15.5 15.5zm39.9 65.8-18.1 21.9 1.2-28.4-26.4-10.4 27.3-7.6 1.8-28.3 15.6 23.7 27.5-7.1-17.5 22 15.3 23.9-26.7-9.7z"/>'],
    'ru' => ['0 85.333 512 341.333', '<path fill="#FFF" d="M0 85.33v341.332h512V85.33z"/><path fill="#0052B4" d="M0 85.333h512V426.67H0z"/><path fill="#FFF" d="M0 85.333h512v113.775H0z"/><path fill="#D80027" d="M0 312.884h512v113.775H0z"/>'],
    'zh' => ['0 0 513 342', '<path fill="#D80027" d="M0 0h513v342H0z"/><g fill="#FFDA44"><path d="m226.8 239.2-9.7-15.6-17.9 4.4 11.9-14.1-9.7-15.6 17.1 6.9 11.8-14.1-1.3 18.4 17.1 6.9-17.9 4.4zM290.6 82l-10.1 15.4 11.6 14.3-17.7-4.8-10.1 15.5-1-18.4-17.7-4.8 17.2-6.6-1-18.4 11.6 14.3zM236.2 25.4l-2 18.3 16.8 7.6-18 3.8-2 18.3-9.2-16-17.9 3.8 12.3-13.7-9.2-15.9 16.8 7.5zM292.8 161.8l-14.9 10.9 5.8 17.5-14.9-10.8-14.9 11 5.6-17.6-14.9-10.7 18.4-.1 5.6-17.6 5.8 17.5zM115 46.3l17.3 53.5h56.2l-45.4 32.9 17.3 53.5-45.4-33-45.5 33 17.4-53.5-45.5-32.9h56.3z"/></g>'],
];
$op_flag = function ($k) use ($op_fl) { return isset($op_fl[$k]) ? '<svg class="fl" viewBox="' . $op_fl[$k][0] . '" preserveAspectRatio="xMidYMid slice" aria-hidden="true">' . $op_fl[$k][1] . '</svg>' : ''; };
$op_dot = ['overpanel' => '#dda73a', 'opay' => '#6e56cf', 'teal' => '#0f7d90', 'blue' => '#2f74e8', 'green' => '#17865c', 'red' => '#cf3b56', 'purple' => '#6e56cf', 'gold' => '#dda73a', 'mono' => '#d7dbe0'];
?>
<!doctype html>
<html lang="<?= ov_lang() ?>" dir="<?= ov_dir() ?>"<?= ov_theme_html_attrs() ?>>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="robots" content="noindex,nofollow">
<title>ورود به پنل ربات | Over-Panel</title>
<link rel="icon" type="image/png" href="../assets/brand/favicon.png">
<?= ov_theme_head() ?>
<script>
/* the colour that is on in the main panel comes with the link */
(function (d) { try { var m = (location.hash.match(/^#t=([a-z]+)$/) || [])[1], T = { gold: 'overpanel.dark', cyan: 'blue.dark', emerald: 'green.dark', crimson: 'red.dark', amethyst: 'purple.dark', ivory: 'blue.light' }[m]; if (!T) return; sessionStorage.setItem('opTheme', T); T = T.split('.'); d.dataset.theme = T[0]; d.dataset.mode = d.dataset.pref = T[1]; } catch (e) {} })(document.documentElement);
</script>
<link rel="stylesheet" href="assets/op_base.css?v=<?= (int)@filemtime(__DIR__ . '/assets/op_base.css') ?>">
<style>
*{box-sizing:border-box;margin:0}html{background:var(--bg);color-scheme:dark;-webkit-text-size-adjust:100%}html[data-mode="light"]{color-scheme:light}
body{min-height:100dvh;display:grid;place-items:center;padding:28px;font:500 14px/1.9 Vazirmatn,"Segoe UI",Tahoma,sans-serif;color:var(--text);background:var(--bg);overflow-x:hidden}
button,input{font:inherit;color:inherit}button{cursor:pointer;border:0;background:none}a{color:inherit;text-decoration:none}:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
.box{position:relative;width:100%;max-width:1060px;display:grid;grid-template-columns:minmax(0,1fr) 476px;min-height:min(640px,calc(100dvh - 56px));border-radius:28px;overflow:hidden;background:var(--mn);border:1px solid var(--ge);box-shadow:0 40px 90px -50px rgba(0,0,0,.6)}
.f{display:flex;flex-direction:column;padding:26px 64px 28px;min-width:0}
.top{display:flex;align-items:center;justify-content:flex-end;gap:9px;position:relative;z-index:5;margin-inline-end:-38px}
.dd{position:relative}.dd>summary{list-style:none;height:42px;min-width:42px;padding:0 13px;border-radius:13px;background:var(--gb);border:1px solid var(--ge);box-shadow:var(--gs);display:flex;align-items:center;justify-content:center;gap:9px;cursor:pointer;color:var(--text);font-size:13px;font-weight:600}.dd>summary::-webkit-details-marker{display:none}.dd>summary:hover,.dd[open]>summary{background:var(--gh)}.dd>summary svg:not(.fl){color:var(--accent)}.dd>summary small{font-size:11px;font-weight:700;color:var(--muted)}
.fl{flex:none;width:25px;height:18px;border-radius:5px;box-shadow:0 0 0 1px var(--ge)}
.pop{position:absolute;top:calc(100% + 9px);inset-inline-end:0;width:268px;padding:13px;border-radius:18px;background:var(--card);border:1px solid var(--edge);box-shadow:var(--far)}
.pop.l{width:196px;padding:7px;display:grid;gap:3px}.pop.l a{display:flex;align-items:center;gap:12px;height:42px;padding:0 11px;border-radius:12px;font-weight:600;font-size:13.5px;color:var(--text);border:1px solid transparent}.pop.l a:hover{background:var(--soft)}.pop.l a.on{background:var(--gt);border-color:color-mix(in srgb,var(--accent) 34%,transparent)}
.sw{display:grid;grid-template-columns:repeat(2,1fr);gap:4px}.sw button{display:flex;align-items:center;gap:10px;height:42px;padding:0 11px;border-radius:12px;font-size:13px;font-weight:600;border:1px solid transparent}.sw button:hover{background:var(--soft)}.sw i{flex:none;width:19px;height:19px;border-radius:7px;background:var(--s1);box-shadow:inset 0 1px 0 rgba(255,255,255,.35),0 0 0 1px var(--ge)}.sw .on{background:var(--gt);border-color:color-mix(in srgb,var(--accent) 34%,transparent)}.sw [data-t="gold"],.sw [data-t="opay"]{display:none}
.md{display:grid;grid-template-columns:repeat(3,1fr);gap:3px;margin-top:10px;padding:4px;border-radius:13px;background:var(--fld);border:1px solid var(--line)}.md button{height:34px;border-radius:10px;font-size:12.5px;font-weight:600;color:var(--muted)}.md .on{color:var(--text);background:var(--gh);box-shadow:inset 0 0 0 1px var(--ge),var(--gs)}
form{margin:auto 0;padding:26px 0;display:grid;gap:22px}h1{font-size:29px;font-weight:800;line-height:1.5}.sub{color:var(--muted);font-size:14px;margin-top:4px}
.msg{padding:12px 16px;border-radius:14px;font-size:13px;line-height:1.95;color:var(--bad);background:color-mix(in srgb,var(--bad) 10%,transparent);border:1px solid color-mix(in srgb,var(--bad) 28%,transparent)}.msg.ok{color:var(--ok);background:color-mix(in srgb,var(--ok) 10%,transparent);border-color:color-mix(in srgb,var(--ok) 28%,transparent)}
label.lb{display:block;font-size:13.5px;font-weight:600;margin-bottom:8px}
.in{display:flex;align-items:center;gap:12px;height:52px;padding:0 17px;border-radius:15px;background:var(--fld);border:1px solid var(--line);box-shadow:inset 0 1px 2px var(--line);color:var(--muted);transition:border-color .15s,box-shadow .15s}.in:focus-within{border-color:color-mix(in srgb,var(--accent) 75%,transparent);box-shadow:0 0 0 4px color-mix(in srgb,var(--accent) 15%,transparent)}.in:focus-within>svg{color:var(--accent)}.in input{flex:1;min-width:0;height:100%;border:0;outline:0;background:none;color:var(--text);font-size:15px;font-weight:600;direction:ltr;text-align:start}[dir="rtl"] .in input{text-align:right}
.in input:-webkit-autofill{-webkit-text-fill-color:var(--text);-webkit-box-shadow:0 0 0 99px var(--fld) inset;caret-color:var(--text)}.in button{width:36px;height:36px;margin-inline-end:-9px;border-radius:11px;display:grid;place-items:center;color:var(--muted)}.in button:hover{color:var(--text);background:var(--soft)}
.cap{display:none;margin-top:6px;font-size:12.5px;color:var(--accent)}.cap.on{display:block}
.go{height:52px;margin-top:6px;border-radius:15px;font-size:15.5px;font-weight:700;color:var(--on);background:var(--gm);border:1px solid color-mix(in srgb,var(--main) 74%,#000);box-shadow:inset 0 1.5px 0 rgba(255,255,255,.38),0 10px 24px -14px var(--main);display:flex;align-items:center;justify-content:center;gap:10px;transition:filter .15s}.go:hover{filter:brightness(1.06)}
.go .sp{display:none;width:20px;height:20px;border-radius:50%;border:2.5px solid currentColor;border-inline-end-color:transparent;animation:spin .7s linear infinite}.busy .go{pointer-events:none;opacity:.85}.busy .go .sp{display:block}
.ft{padding-top:16px;border-top:1px solid var(--line);color:var(--muted);font-size:13px}.ft b{direction:ltr;unicode-bidi:isolate;color:var(--accent);background:var(--gt);border-radius:8px;padding:3px 9px}
/* the picture: logo in its rings, a sale told in two messages */
.st{position:relative;overflow:hidden;background:linear-gradient(180deg,var(--fld),var(--fld));border-inline-start:1px solid var(--line)}
.art{position:absolute;left:50%;top:232px;width:460px;height:460px;margin:-230px 0 0 -230px}.art>svg{position:absolute;inset:0;width:460px;height:460px}.art circle{fill:none;stroke:var(--accent)}.g1{stroke-width:7;stroke-opacity:.42;stroke-dasharray:1.2 6.968}.g2{stroke-width:1;stroke-opacity:.2}.g3{stroke-width:1;stroke-opacity:.12}
.ob{position:absolute;left:50%;top:50%;width:calc(var(--r)*2);height:calc(var(--r)*2);margin:calc(var(--r)*-1) 0 0 calc(var(--r)*-1);border-radius:50%;border:1.5px solid transparent;border-top-color:color-mix(in srgb,var(--accent) 78%,transparent);animation:orb 46s linear infinite;will-change:transform}.o2{animation-duration:78s;animation-direction:reverse;border-top-color:color-mix(in srgb,var(--accent) 50%,transparent)}.o3{animation-duration:120s;border-top-color:color-mix(in srgb,var(--accent) 30%,transparent)}
.ob s{position:absolute;left:50%;top:50%;width:11px;height:11px;margin:-5.5px;border-radius:50%;background:var(--accent);box-shadow:0 0 0 4px var(--fld),0 0 0 5px color-mix(in srgb,var(--accent) 55%,transparent);transform:rotate(var(--a)) translateX(var(--r))}.o2 s{width:9px;height:9px;margin:-4.5px}.o3 s{width:7px;height:7px;margin:-3.5px;opacity:.75}
.lg{border-radius:50%;display:grid;place-items:center;background:var(--mn);border:1px solid var(--ge);box-shadow:inset 0 1px 0 rgba(255,255,255,.16),0 18px 44px -18px rgba(0,0,0,.7)}.art .lg{position:absolute;left:50%;top:50%;width:124px;height:124px;margin:-62px}.art .lg img{width:92px;height:92px;object-fit:contain}
.m{position:absolute;display:flex;align-items:center;gap:11px;padding:11px 15px;border-radius:17px;font-size:13px;font-weight:600;line-height:1.7;white-space:nowrap;color:var(--text);background:var(--card);border:1px solid var(--ge);box-shadow:var(--ms)}.m span{width:34px;height:34px;border-radius:11px;display:grid;place-items:center;color:var(--accent);background:var(--gb);box-shadow:inset 0 0 0 1px var(--ge),var(--gs)}.m.a{right:26px;top:96px}.m.b{left:26px;top:330px}.m small{display:block;font-size:12px;font-weight:500;color:var(--muted)}
.nm{position:absolute;left:38px;right:38px;bottom:36px;text-align:left;direction:ltr}.nm h2{font-size:33px;font-weight:800;line-height:1.4}.nm h2 i{font-style:normal;color:var(--accent)}.nm p{color:var(--muted);font-size:13.5px;margin-top:2px}.tg{display:inline-flex;align-items:center;gap:10px;height:42px;margin-top:16px;padding:0 17px;border-radius:13px;font-size:13px;font-weight:600;background:var(--gb);border:1px solid var(--ge);box-shadow:var(--gs)}.tg:hover{background:var(--gh)}.tg svg{color:var(--accent)}
.mh{display:none}@keyframes spin{to{transform:rotate(1turn)}}@keyframes orb{to{transform:rotate(360deg)}}
@media (max-width:1000px){.box{grid-template-columns:1fr;max-width:480px;min-height:0;overflow:visible}.st{position:static;overflow:visible;border:0;background:none;padding:0 28px 26px}.art,.m,.nm h2,.nm p{display:none}.nm{position:static;text-align:center}.nm .tg{margin:0;width:100%;justify-content:center}.f{padding:20px 28px 16px}.top{margin:0}.mh{display:grid;justify-items:center;gap:8px;margin:20px 0 0;position:relative}.mh .dl{position:relative;width:132px;height:132px;display:grid;place-items:center}.mh .dl>svg{position:absolute;inset:0;width:132px;height:132px;fill:none;stroke:var(--accent)}.mh .lg{width:98px;height:98px}.mh .lg img{width:70px;height:70px;object-fit:contain}.mh b{font-size:24px;font-weight:800;direction:ltr;line-height:1.5}form{padding:14px 0 20px;gap:18px;margin:0}form>div:first-child{text-align:center}h1{font-size:20px}.ft{text-align:center}}
@media (max-width:480px){body{padding:14px 12px;place-items:start center}.f{padding:16px 20px 14px}.st{padding:0 20px 20px}.box{border-radius:24px}.mh{margin-top:12px}}
@media (min-width:1001px) and (max-height:660px){.art{top:190px}.m.b{top:272px}.m.a{top:60px}}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}}
</style>
</head>
<body>
<main class="box">
  <section class="f">
    <div class="top">
      <details class="dd"><summary aria-label="<?= $op_a('زبان', 'Language') ?>"><?= $op_flag(ov_lang()) ?><span><?= ov_protect(OV_LANGS[ov_lang()] ?? '') ?></span><small><?= ov_protect($op_code) ?></small><?= $op_i('<path d="m7 10 5 5 5-5"/>', 15) ?></summary><div class="pop l"><?php
        $op_q = $_GET; foreach (OV_LANGS as $k => $n) { $op_q['lang'] = $k; echo '<a href="?' . htmlspecialchars(http_build_query($op_q)) . '" lang="' . $k . '" class="' . (ov_lang() === $k ? 'on' : '') . '">' . $op_flag($k) . ov_protect($n) . '</a>'; } ?></div></details>
      <details class="dd" id="th"><summary aria-label="<?= $op_a('تم و رنگ', 'Theme') ?>"><?= $op_i('<path d="M12 3a9 9 0 1 0 0 18c1.100 0 1.800-.9 1.800-1.900 0-.5-.2-.9-.5-1.300-.3-.3-.5-.8-.5-1.300 0-1 .8-1.800 1.900-1.800H17a4 4 0 0 0 4-4C21 6.600 17 3 12 3z"/><circle cx="7.500" cy="11" r="1.100"/><circle cx="10.500" cy="7" r="1.100"/><circle cx="15.500" cy="7.500" r="1.100"/>', 19) ?></summary><div class="pop"><div class="sw"><?php
        foreach (OV_THEMES as $k => [$n, $a, $b, $en]) echo '<button type="button" data-t="' . $k . '" class="' . ($k === $op_c ? 'on' : '') . '" style="--s1:' . ($op_dot[$k] ?? $a) . '"><i></i>' . ($k === 'overpanel' ? ov_tl('طلایی', 'Gold') : ov_tl($n, $en)) . '</button>'; ?></div><div class="md"><?php
        foreach (OV_MODES as $k => $n) echo '<button type="button" data-m="' . $k . '" class="' . ($k === $op_m ? 'on' : '') . '">' . ov_tl($n, OV_MODES_EN[$k]) . '</button>'; ?></div></div></details>
    </div>
    <div class="mh" aria-hidden="true"><span class="dl"><svg viewBox="0 0 132 132"><circle cx="66" cy="66" r="61" stroke-width="7" stroke-opacity=".42" stroke-dasharray="1.200 5.188"/></svg><span class="lg"><img src="../assets/brand/overal-logo-white.png" alt=""></span></span><b>Over-Panel</b></div>
    <form method="post" action="login.php" autocomplete="on" id="lf">
      <div><h1><?= ov_tl('ورود به پنل ربات', 'Sign in to your bot panel') ?></h1><p class="sub"><?= ov_tl('سرویس‌ها، سفارش‌ها و کاربرهای ربات از همین‌جا مدیریت می‌شود.', 'Manage the services, orders and users of your bot.') ?></p></div>
      <?php if ($error): ?><div class="msg" role="alert"><?= htmlspecialchars($error) ?></div><?php endif; ?>
      <?php if ($info): ?><div class="msg<?= $op_out ? ' ok' : '' ?>" role="status"><?= htmlspecialchars($info) ?></div><?php endif; ?>
      <div><label class="lb" for="u"><?= ov_tl('نام کاربری', 'Username') ?></label><div class="in"><?= $op_i('<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>') ?><input id="u" name="username" required autocomplete="username" autocapitalize="none" spellcheck="false" value="<?= htmlspecialchars($_POST['username'] ?? '') ?>"></div></div>
      <div><label class="lb" for="p"><?= ov_tl('رمز عبور', 'Password') ?></label><div class="in"><?= $op_i('<rect x="4" y="10.500" width="16" height="10" rx="3"/><path d="M8 10.500V7a4 4 0 0 1 8 0v3.500"/>') ?><input id="p" name="password" type="password" required autocomplete="current-password"><button type="button" id="ey" aria-label="<?= $op_a('نمایش رمز', 'Show password') ?>"><?= $op_i('<path d="M2 12s3.500-6.500 10-6.500S22 12 22 12s-3.500 6.500-10 6.500S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>') ?></button></div><p class="cap" id="cp"><?= ov_tl('کلید Caps Lock روشن است.', 'Caps Lock is on.') ?></p></div>
      <button class="go" type="submit"><span class="sp"></span><?= ov_tl('ورود', 'Sign in') ?></button>
    </form>
    <p class="ft"><?= ov_tl('رمز را فراموش کرده‌ای؟ داخل ربات دستور <b>/panel</b> را بفرست.', 'Forgot the password? Send <b>/panel</b> to your bot.') ?></p>
  </section>
  <aside class="st">
    <div class="art" aria-hidden="true"><svg viewBox="0 0 460 460"><circle class="g1" cx="230" cy="230" r="78"/><circle class="g2" cx="230" cy="230" r="112"/><circle class="g2" cx="230" cy="230" r="162"/><circle class="g3" cx="230" cy="230" r="216"/></svg><i class="ob" style="--r:112px"><s style="--a:18deg"></s><s style="--a:198deg"></s></i><i class="ob o2" style="--r:162px"><s style="--a:96deg"></s><s style="--a:214deg"></s><s style="--a:330deg"></s></i><i class="ob o3" style="--r:216px"><s style="--a:40deg"></s><s style="--a:158deg"></s><s style="--a:262deg"></s></i><span class="lg"><img src="../assets/brand/overal-logo-white.png" alt=""></span></div>
    <div class="m a" dir="<?= ov_dir() ?>" aria-hidden="true"><span><?= $op_i('<path d="M3 4h2l2.400 11h10.200L20 7H6"/><circle cx="9" cy="19.500" r="1.300"/><circle cx="16.500" cy="19.500" r="1.300"/>', 18) ?></span><div><?= ov_tl('سفارش جدید', 'New order') ?><small><?= ov_tl('سرویس یک‌ماهه', 'One month service') ?></small></div></div>
    <div class="m b" dir="<?= ov_dir() ?>" aria-hidden="true"><span><?= $op_i('<path d="m5 12.500 4.500 4.500L19 7.500"/>', 18) ?></span><div><?= ov_tl('پرداخت تأیید شد', 'Payment confirmed') ?><small><?= ov_tl('لینک برای مشتری فرستاده شد', 'The link was sent to the customer') ?></small></div></div>
    <div class="nm"><h2>Over-<i>Panel</i></h2><p dir="<?= ov_dir() ?>" style="text-align:left"><?= ov_tl('پنل مدیریت ربات فروش', 'Sales bot management') ?></p>
      <?php if ($op_link): ?><a class="tg" dir="<?= ov_dir() ?>" href="<?= htmlspecialchars($op_link) ?>" target="_blank" rel="noopener"><svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="currentColor" d="M21.900 4.600 18.700 19.700c-.2 1.100-.9 1.300-1.800.8l-4.900-3.600-2.400 2.300c-.3.300-.5.500-1 .5l.4-5 9.100-8.200c.4-.4-.1-.6-.6-.2L6.300 13.400 1.500 11.900c-1-.3-1.100-1 .2-1.500L20.500 3.200c.9-.3 1.600.2 1.400 1.400z"/></svg><?= ov_tl('پشتیبانی در تلگرام', 'Support on Telegram') ?></a><?php endif; ?></div>
  </aside>
</main>
<script>
(function (d) {
  var R = d.documentElement, $ = function (i) { return d.getElementById(i); }, f = $('lf'), p = $('p');
  f.addEventListener('submit', function () { try { sessionStorage.setItem('opTab', '1'); } catch (e) {} f.classList.add('busy'); });
  addEventListener('pageshow', function () { f.classList.remove('busy'); });
  $('ey').onclick = function () { var s = p.type === 'password'; p.type = s ? 'text' : 'password'; this.style.color = s ? 'var(--accent)' : ''; p.focus(); };
  p.addEventListener('keyup', function (e) { if (e.getModifierState) $('cp').classList.toggle('on', e.getModifierState('CapsLock')); });
  if (matchMedia('(min-width:1001px)').matches) ($('u').value ? p : $('u')).focus();
  function mark() { [].forEach.call($('th').querySelectorAll('button'), function (b) { var t = R.dataset.theme; t = t === 'gold' ? 'overpanel' : t === 'opay' ? 'purple' : t; b.classList.toggle('on', b.dataset.t ? b.dataset.t === t : b.dataset.m === R.dataset.pref); }); }
  mark();
  $('th').addEventListener('click', function (e) {
    var b = e.target.closest('button'); if (!b) return; var t = b.dataset.t, m = b.dataset.m;
    try { sessionStorage.removeItem('opTheme'); } catch (x) {}
    if (t) R.dataset.theme = t; else { R.dataset.pref = m; R.dataset.mode = m === 'light' ? 'light' : 'dark'; if (window.__thmResolve) window.__thmResolve(); }
    mark(); fetch('login.php?settheme=' + R.dataset.theme + '&tmode=' + R.dataset.pref, { headers: { 'X-Requested-With': 'fetch' }, credentials: 'same-origin' }).catch(function () {});
  });
  d.addEventListener('click', function (e) { [].forEach.call(d.querySelectorAll('.dd[open]'), function (x) { if (!x.contains(e.target)) x.open = false; }); });
  d.addEventListener('keydown', function (e) { if (e.key === 'Escape') [].forEach.call(d.querySelectorAll('.dd[open]'), function (x) { x.open = false; }); });
})(document);
</script>
</body>
</html>
'''

# the look of the web panel's pages (panel/assets/op_base.css, op_look.css and op_look.js)
WEB_BASE_CSS = r'''/* Over-Panel: font (Vazirmatn, SIL OFL 1.1) and colours of the bot panel */
@font-face{font-family:"Vazirmatn";font-weight:100 900;font-display:swap;src:url(data:font/woff2;base64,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) format("woff2");unicode-range:U+0600-06FF,U+200C-200F,U+2010-2011,U+FB50-FDFF,U+FE70-FEFC}@font-face{font-family:"Vazirmatn";font-weight:100 900;font-display:swap;src:url(data:font/woff2;base64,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) format("woff2");unicode-range:U+0020-007E,U+00A0,U+00B7,U+2013,U+2014,U+2022,U+2026}
html:root[data-theme="overpanel"][data-theme],html:root[data-theme="gold"][data-theme]{--bg:#0f1012;--panel:#17191c;--panel2:#101214;--line:rgba(255,255,255,.08);--text:#f0f0ee;--muted:#9ea3a9;--accent:#edbf5f;--accent2:#dda73a;--cyan:#edbf5f;--hi:#edbf5f;--hi2:#edbf5f;--on:#1a1405;--a:237,191,95;--c:237,191,95;--ln:255,255,255;--fg:255,255,255;--sf:23,25,28;--sf2:23,25,28;--d:16,18,20;--solid:#17191c;--solid2:#202327;--glow:none;--main:#dda73a;--card:#17191c;--up:#202327;--fld:#101214;--edge:rgba(255,255,255,.14);--soft:rgba(255,255,255,.04);--gm:linear-gradient(180deg,color-mix(in srgb,#dda73a 76%,#fff),color-mix(in srgb,#dda73a 97%,#fff) 46%,#dda73a 54%,color-mix(in srgb,#dda73a 90%,#fff));--gt:linear-gradient(180deg,color-mix(in srgb,#dda73a 36%,transparent),color-mix(in srgb,#dda73a 17%,transparent) 50%,color-mix(in srgb,#dda73a 23%,transparent));--gb:linear-gradient(180deg,rgba(255,255,255,.135),rgba(255,255,255,.05) 48%,rgba(255,255,255,.075));--gh:linear-gradient(180deg,rgba(255,255,255,.21),rgba(255,255,255,.10) 48%,rgba(255,255,255,.135));--ge:rgba(255,255,255,.12);--gs:inset 0 1px 0 rgba(255,255,255,.17),inset 0 -1px 0 rgba(0,0,0,.22),0 2px 5px -1px rgba(0,0,0,.42);--cd:linear-gradient(180deg,rgba(255,255,255,.028),rgba(255,255,255,0) 120px),#17191c;--sh:inset 0 1px 0 rgba(255,255,255,.035),0 1px 2px rgba(0,0,0,.28);--ms:inset 0 1px 0 rgba(255,255,255,.13),0 16px 36px -18px rgba(0,0,0,.85);--mn:linear-gradient(180deg,rgba(255,255,255,.055),rgba(255,255,255,.012) 30%,rgba(255,255,255,.02)),#17191c;--far:0 28px 70px -14px rgba(0,0,0,.8);--dim:rgba(0,0,0,.62);--ok:#4fc08d;--warn:#e3ab4c;--bad:#f27a8c;}
html:root[data-mode="light"][data-theme="overpanel"][data-theme],html:root[data-mode="light"][data-theme="gold"][data-theme]{--bg:#f3f5f8;--panel:#ffffff;--panel2:#f7f8fa;--line:rgba(16,24,40,.10);--text:#141a24;--muted:#58637a;--accent:#8a5f08;--accent2:#b07d12;--cyan:#8a5f08;--hi:#8a5f08;--hi2:#8a5f08;--on:#ffffff;--a:138,95,8;--c:138,95,8;--ln:16,24,40;--fg:16,24,40;--sf:255,255,255;--sf2:255,255,255;--d:247,248,250;--solid:#ffffff;--solid2:#ffffff;--glow:none;--main:#b07d12;--card:#ffffff;--up:#ffffff;--fld:#f7f8fa;--edge:rgba(16,24,40,.16);--soft:rgba(16,24,40,.035);--gm:linear-gradient(180deg,color-mix(in srgb,#b07d12 76%,#fff),color-mix(in srgb,#b07d12 97%,#fff) 46%,#b07d12 54%,color-mix(in srgb,#b07d12 90%,#fff));--gt:linear-gradient(180deg,color-mix(in srgb,#b07d12 10%,transparent),color-mix(in srgb,#b07d12 15%,transparent) 50%,color-mix(in srgb,#b07d12 12%,transparent));--gb:linear-gradient(180deg,#fff,#f1f4f9);--gh:linear-gradient(180deg,#fff,#e6ebf4);--ge:rgba(16,24,40,.13);--gs:inset 0 1px 0 #fff,inset 0 -1px 0 rgba(16,24,40,.04),0 1px 2px rgba(16,24,40,.08),0 3px 8px -3px rgba(16,24,40,.12);--cd:#fff;--sh:0 1px 2px rgba(16,24,40,.05);--ms:inset 0 1px 0 #fff,0 1px 2px rgba(16,24,40,.06),0 14px 34px -18px rgba(16,24,40,.28);--mn:#fff;--far:0 24px 60px -12px rgba(16,24,40,.28);--dim:rgba(16,24,40,.42);--ok:#0b7a4b;--warn:#a15c07;--bad:#c81e3a;}
html:root[data-theme="blue"][data-theme]{--bg:#0b0e14;--panel:#131820;--panel2:#0d1117;--line:rgba(255,255,255,.08);--text:#e9eef5;--muted:#96a2b3;--accent:#79aeff;--accent2:#2f74e8;--cyan:#79aeff;--hi:#79aeff;--hi2:#79aeff;--on:#ffffff;--a:121,174,255;--c:121,174,255;--ln:255,255,255;--fg:255,255,255;--sf:19,24,32;--sf2:19,24,32;--d:13,17,23;--solid:#131820;--solid2:#1c232d;--glow:none;--main:#2f74e8;--card:#131820;--up:#1c232d;--fld:#0d1117;--edge:rgba(255,255,255,.14);--soft:rgba(255,255,255,.04);--gm:linear-gradient(180deg,color-mix(in srgb,#2f74e8 76%,#fff),color-mix(in srgb,#2f74e8 97%,#fff) 46%,#2f74e8 54%,color-mix(in srgb,#2f74e8 90%,#fff));--gt:linear-gradient(180deg,color-mix(in srgb,#2f74e8 36%,transparent),color-mix(in srgb,#2f74e8 17%,transparent) 50%,color-mix(in srgb,#2f74e8 23%,transparent));--gb:linear-gradient(180deg,rgba(255,255,255,.135),rgba(255,255,255,.05) 48%,rgba(255,255,255,.075));--gh:linear-gradient(180deg,rgba(255,255,255,.21),rgba(255,255,255,.10) 48%,rgba(255,255,255,.135));--ge:rgba(255,255,255,.12);--gs:inset 0 1px 0 rgba(255,255,255,.17),inset 0 -1px 0 rgba(0,0,0,.22),0 2px 5px -1px rgba(0,0,0,.42);--cd:linear-gradient(180deg,rgba(255,255,255,.028),rgba(255,255,255,0) 120px),#131820;--sh:inset 0 1px 0 rgba(255,255,255,.035),0 1px 2px rgba(0,0,0,.28);--ms:inset 0 1px 0 rgba(255,255,255,.13),0 16px 36px -18px rgba(0,0,0,.85);--mn:linear-gradient(180deg,rgba(255,255,255,.055),rgba(255,255,255,.012) 30%,rgba(255,255,255,.02)),#131820;--far:0 28px 70px -14px rgba(0,0,0,.8);--dim:rgba(0,0,0,.62);--ok:#4fc08d;--warn:#e3ab4c;--bad:#f27a8c;}
html:root[data-mode="light"][data-theme="blue"][data-theme]{--bg:#f3f5f8;--panel:#ffffff;--panel2:#f7f8fa;--line:rgba(16,24,40,.10);--text:#141a24;--muted:#58637a;--accent:#1d4ed8;--accent2:#2563eb;--cyan:#1d4ed8;--hi:#1d4ed8;--hi2:#1d4ed8;--on:#ffffff;--a:29,78,216;--c:29,78,216;--ln:16,24,40;--fg:16,24,40;--sf:255,255,255;--sf2:255,255,255;--d:247,248,250;--solid:#ffffff;--solid2:#ffffff;--glow:none;--main:#2563eb;--card:#ffffff;--up:#ffffff;--fld:#f7f8fa;--edge:rgba(16,24,40,.16);--soft:rgba(16,24,40,.035);--gm:linear-gradient(180deg,color-mix(in srgb,#2563eb 76%,#fff),color-mix(in srgb,#2563eb 97%,#fff) 46%,#2563eb 54%,color-mix(in srgb,#2563eb 90%,#fff));--gt:linear-gradient(180deg,color-mix(in srgb,#2563eb 10%,transparent),color-mix(in srgb,#2563eb 15%,transparent) 50%,color-mix(in srgb,#2563eb 12%,transparent));--gb:linear-gradient(180deg,#fff,#f1f4f9);--gh:linear-gradient(180deg,#fff,#e6ebf4);--ge:rgba(16,24,40,.13);--gs:inset 0 1px 0 #fff,inset 0 -1px 0 rgba(16,24,40,.04),0 1px 2px rgba(16,24,40,.08),0 3px 8px -3px rgba(16,24,40,.12);--cd:#fff;--sh:0 1px 2px rgba(16,24,40,.05);--ms:inset 0 1px 0 #fff,0 1px 2px rgba(16,24,40,.06),0 14px 34px -18px rgba(16,24,40,.28);--mn:#fff;--far:0 24px 60px -12px rgba(16,24,40,.28);--dim:rgba(16,24,40,.42);--ok:#0b7a4b;--warn:#a15c07;--bad:#c81e3a;}
html:root[data-theme="green"][data-theme]{--bg:#0b0f0d;--panel:#131917;--panel2:#0d1211;--line:rgba(255,255,255,.08);--text:#e9f0ec;--muted:#96a69f;--accent:#58cd99;--accent2:#17865c;--cyan:#58cd99;--hi:#58cd99;--hi2:#58cd99;--on:#ffffff;--a:88,205,153;--c:88,205,153;--ln:255,255,255;--fg:255,255,255;--sf:19,25,23;--sf2:19,25,23;--d:13,18,17;--solid:#131917;--solid2:#1b2421;--glow:none;--main:#17865c;--card:#131917;--up:#1b2421;--fld:#0d1211;--edge:rgba(255,255,255,.14);--soft:rgba(255,255,255,.04);--gm:linear-gradient(180deg,color-mix(in srgb,#17865c 76%,#fff),color-mix(in srgb,#17865c 97%,#fff) 46%,#17865c 54%,color-mix(in srgb,#17865c 90%,#fff));--gt:linear-gradient(180deg,color-mix(in srgb,#17865c 36%,transparent),color-mix(in srgb,#17865c 17%,transparent) 50%,color-mix(in srgb,#17865c 23%,transparent));--gb:linear-gradient(180deg,rgba(255,255,255,.135),rgba(255,255,255,.05) 48%,rgba(255,255,255,.075));--gh:linear-gradient(180deg,rgba(255,255,255,.21),rgba(255,255,255,.10) 48%,rgba(255,255,255,.135));--ge:rgba(255,255,255,.12);--gs:inset 0 1px 0 rgba(255,255,255,.17),inset 0 -1px 0 rgba(0,0,0,.22),0 2px 5px -1px rgba(0,0,0,.42);--cd:linear-gradient(180deg,rgba(255,255,255,.028),rgba(255,255,255,0) 120px),#131917;--sh:inset 0 1px 0 rgba(255,255,255,.035),0 1px 2px rgba(0,0,0,.28);--ms:inset 0 1px 0 rgba(255,255,255,.13),0 16px 36px -18px rgba(0,0,0,.85);--mn:linear-gradient(180deg,rgba(255,255,255,.055),rgba(255,255,255,.012) 30%,rgba(255,255,255,.02)),#131917;--far:0 28px 70px -14px rgba(0,0,0,.8);--dim:rgba(0,0,0,.62);--ok:#4fc08d;--warn:#e3ab4c;--bad:#f27a8c;}
html:root[data-mode="light"][data-theme="green"][data-theme]{--bg:#f3f5f8;--panel:#ffffff;--panel2:#f7f8fa;--line:rgba(16,24,40,.10);--text:#141a24;--muted:#58637a;--accent:#0b6b46;--accent2:#17865c;--cyan:#0b6b46;--hi:#0b6b46;--hi2:#0b6b46;--on:#ffffff;--a:11,107,70;--c:11,107,70;--ln:16,24,40;--fg:16,24,40;--sf:255,255,255;--sf2:255,255,255;--d:247,248,250;--solid:#ffffff;--solid2:#ffffff;--glow:none;--main:#17865c;--card:#ffffff;--up:#ffffff;--fld:#f7f8fa;--edge:rgba(16,24,40,.16);--soft:rgba(16,24,40,.035);--gm:linear-gradient(180deg,color-mix(in srgb,#17865c 76%,#fff),color-mix(in srgb,#17865c 97%,#fff) 46%,#17865c 54%,color-mix(in srgb,#17865c 90%,#fff));--gt:linear-gradient(180deg,color-mix(in srgb,#17865c 10%,transparent),color-mix(in srgb,#17865c 15%,transparent) 50%,color-mix(in srgb,#17865c 12%,transparent));--gb:linear-gradient(180deg,#fff,#f1f4f9);--gh:linear-gradient(180deg,#fff,#e6ebf4);--ge:rgba(16,24,40,.13);--gs:inset 0 1px 0 #fff,inset 0 -1px 0 rgba(16,24,40,.04),0 1px 2px rgba(16,24,40,.08),0 3px 8px -3px rgba(16,24,40,.12);--cd:#fff;--sh:0 1px 2px rgba(16,24,40,.05);--ms:inset 0 1px 0 #fff,0 1px 2px rgba(16,24,40,.06),0 14px 34px -18px rgba(16,24,40,.28);--mn:#fff;--far:0 24px 60px -12px rgba(16,24,40,.28);--dim:rgba(16,24,40,.42);--ok:#0b7a4b;--warn:#a15c07;--bad:#c81e3a;}
html:root[data-theme="red"][data-theme]{--bg:#110e0f;--panel:#1a1618;--panel2:#141112;--line:rgba(255,255,255,.08);--text:#f2edef;--muted:#ab9ea3;--accent:#f5869a;--accent2:#cf3b56;--cyan:#f5869a;--hi:#f5869a;--hi2:#f5869a;--on:#ffffff;--a:245,134,154;--c:245,134,154;--ln:255,255,255;--fg:255,255,255;--sf:26,22,24;--sf2:26,22,24;--d:20,17,18;--solid:#1a1618;--solid2:#251f22;--glow:none;--main:#cf3b56;--card:#1a1618;--up:#251f22;--fld:#141112;--edge:rgba(255,255,255,.14);--soft:rgba(255,255,255,.04);--gm:linear-gradient(180deg,color-mix(in srgb,#cf3b56 76%,#fff),color-mix(in srgb,#cf3b56 97%,#fff) 46%,#cf3b56 54%,color-mix(in srgb,#cf3b56 90%,#fff));--gt:linear-gradient(180deg,color-mix(in srgb,#cf3b56 36%,transparent),color-mix(in srgb,#cf3b56 17%,transparent) 50%,color-mix(in srgb,#cf3b56 23%,transparent));--gb:linear-gradient(180deg,rgba(255,255,255,.135),rgba(255,255,255,.05) 48%,rgba(255,255,255,.075));--gh:linear-gradient(180deg,rgba(255,255,255,.21),rgba(255,255,255,.10) 48%,rgba(255,255,255,.135));--ge:rgba(255,255,255,.12);--gs:inset 0 1px 0 rgba(255,255,255,.17),inset 0 -1px 0 rgba(0,0,0,.22),0 2px 5px -1px rgba(0,0,0,.42);--cd:linear-gradient(180deg,rgba(255,255,255,.028),rgba(255,255,255,0) 120px),#1a1618;--sh:inset 0 1px 0 rgba(255,255,255,.035),0 1px 2px rgba(0,0,0,.28);--ms:inset 0 1px 0 rgba(255,255,255,.13),0 16px 36px -18px rgba(0,0,0,.85);--mn:linear-gradient(180deg,rgba(255,255,255,.055),rgba(255,255,255,.012) 30%,rgba(255,255,255,.02)),#1a1618;--far:0 28px 70px -14px rgba(0,0,0,.8);--dim:rgba(0,0,0,.62);--ok:#4fc08d;--warn:#e3ab4c;--bad:#f27a8c;}
html:root[data-mode="light"][data-theme="red"][data-theme]{--bg:#f3f5f8;--panel:#ffffff;--panel2:#f7f8fa;--line:rgba(16,24,40,.10);--text:#141a24;--muted:#58637a;--accent:#b3243f;--accent2:#cf3b56;--cyan:#b3243f;--hi:#b3243f;--hi2:#b3243f;--on:#ffffff;--a:179,36,63;--c:179,36,63;--ln:16,24,40;--fg:16,24,40;--sf:255,255,255;--sf2:255,255,255;--d:247,248,250;--solid:#ffffff;--solid2:#ffffff;--glow:none;--main:#cf3b56;--card:#ffffff;--up:#ffffff;--fld:#f7f8fa;--edge:rgba(16,24,40,.16);--soft:rgba(16,24,40,.035);--gm:linear-gradient(180deg,color-mix(in srgb,#cf3b56 76%,#fff),color-mix(in srgb,#cf3b56 97%,#fff) 46%,#cf3b56 54%,color-mix(in srgb,#cf3b56 90%,#fff));--gt:linear-gradient(180deg,color-mix(in srgb,#cf3b56 10%,transparent),color-mix(in srgb,#cf3b56 15%,transparent) 50%,color-mix(in srgb,#cf3b56 12%,transparent));--gb:linear-gradient(180deg,#fff,#f1f4f9);--gh:linear-gradient(180deg,#fff,#e6ebf4);--ge:rgba(16,24,40,.13);--gs:inset 0 1px 0 #fff,inset 0 -1px 0 rgba(16,24,40,.04),0 1px 2px rgba(16,24,40,.08),0 3px 8px -3px rgba(16,24,40,.12);--cd:#fff;--sh:0 1px 2px rgba(16,24,40,.05);--ms:inset 0 1px 0 #fff,0 1px 2px rgba(16,24,40,.06),0 14px 34px -18px rgba(16,24,40,.28);--mn:#fff;--far:0 24px 60px -12px rgba(16,24,40,.28);--dim:rgba(16,24,40,.42);--ok:#0b7a4b;--warn:#a15c07;--bad:#c81e3a;}
html:root[data-theme="purple"][data-theme],html:root[data-theme="opay"][data-theme]{--bg:#0f0e14;--panel:#181720;--panel2:#121118;--line:rgba(255,255,255,.08);--text:#eeecf4;--muted:#a29fb1;--accent:#b0a0f6;--accent2:#6e56cf;--cyan:#b0a0f6;--hi:#b0a0f6;--hi2:#b0a0f6;--on:#ffffff;--a:176,160,246;--c:176,160,246;--ln:255,255,255;--fg:255,255,255;--sf:24,23,32;--sf2:24,23,32;--d:18,17,24;--solid:#181720;--solid2:#22202c;--glow:none;--main:#6e56cf;--card:#181720;--up:#22202c;--fld:#121118;--edge:rgba(255,255,255,.14);--soft:rgba(255,255,255,.04);--gm:linear-gradient(180deg,color-mix(in srgb,#6e56cf 76%,#fff),color-mix(in srgb,#6e56cf 97%,#fff) 46%,#6e56cf 54%,color-mix(in srgb,#6e56cf 90%,#fff));--gt:linear-gradient(180deg,color-mix(in srgb,#6e56cf 36%,transparent),color-mix(in srgb,#6e56cf 17%,transparent) 50%,color-mix(in srgb,#6e56cf 23%,transparent));--gb:linear-gradient(180deg,rgba(255,255,255,.135),rgba(255,255,255,.05) 48%,rgba(255,255,255,.075));--gh:linear-gradient(180deg,rgba(255,255,255,.21),rgba(255,255,255,.10) 48%,rgba(255,255,255,.135));--ge:rgba(255,255,255,.12);--gs:inset 0 1px 0 rgba(255,255,255,.17),inset 0 -1px 0 rgba(0,0,0,.22),0 2px 5px -1px rgba(0,0,0,.42);--cd:linear-gradient(180deg,rgba(255,255,255,.028),rgba(255,255,255,0) 120px),#181720;--sh:inset 0 1px 0 rgba(255,255,255,.035),0 1px 2px rgba(0,0,0,.28);--ms:inset 0 1px 0 rgba(255,255,255,.13),0 16px 36px -18px rgba(0,0,0,.85);--mn:linear-gradient(180deg,rgba(255,255,255,.055),rgba(255,255,255,.012) 30%,rgba(255,255,255,.02)),#181720;--far:0 28px 70px -14px rgba(0,0,0,.8);--dim:rgba(0,0,0,.62);--ok:#4fc08d;--warn:#e3ab4c;--bad:#f27a8c;}
html:root[data-mode="light"][data-theme="purple"][data-theme],html:root[data-mode="light"][data-theme="opay"][data-theme]{--bg:#f3f5f8;--panel:#ffffff;--panel2:#f7f8fa;--line:rgba(16,24,40,.10);--text:#141a24;--muted:#58637a;--accent:#5b41bf;--accent2:#6e56cf;--cyan:#5b41bf;--hi:#5b41bf;--hi2:#5b41bf;--on:#ffffff;--a:91,65,191;--c:91,65,191;--ln:16,24,40;--fg:16,24,40;--sf:255,255,255;--sf2:255,255,255;--d:247,248,250;--solid:#ffffff;--solid2:#ffffff;--glow:none;--main:#6e56cf;--card:#ffffff;--up:#ffffff;--fld:#f7f8fa;--edge:rgba(16,24,40,.16);--soft:rgba(16,24,40,.035);--gm:linear-gradient(180deg,color-mix(in srgb,#6e56cf 76%,#fff),color-mix(in srgb,#6e56cf 97%,#fff) 46%,#6e56cf 54%,color-mix(in srgb,#6e56cf 90%,#fff));--gt:linear-gradient(180deg,color-mix(in srgb,#6e56cf 10%,transparent),color-mix(in srgb,#6e56cf 15%,transparent) 50%,color-mix(in srgb,#6e56cf 12%,transparent));--gb:linear-gradient(180deg,#fff,#f1f4f9);--gh:linear-gradient(180deg,#fff,#e6ebf4);--ge:rgba(16,24,40,.13);--gs:inset 0 1px 0 #fff,inset 0 -1px 0 rgba(16,24,40,.04),0 1px 2px rgba(16,24,40,.08),0 3px 8px -3px rgba(16,24,40,.12);--cd:#fff;--sh:0 1px 2px rgba(16,24,40,.05);--ms:inset 0 1px 0 #fff,0 1px 2px rgba(16,24,40,.06),0 14px 34px -18px rgba(16,24,40,.28);--mn:#fff;--far:0 24px 60px -12px rgba(16,24,40,.28);--dim:rgba(16,24,40,.42);--ok:#0b7a4b;--warn:#a15c07;--bad:#c81e3a;}
html:root[data-theme="teal"][data-theme]{--bg:#0a0f11;--panel:#12191c;--panel2:#0c1214;--line:rgba(255,255,255,.08);--text:#e6eff1;--muted:#93a5ab;--accent:#63cbdd;--accent2:#0f7d90;--cyan:#63cbdd;--hi:#63cbdd;--hi2:#63cbdd;--on:#ffffff;--a:99,203,221;--c:99,203,221;--ln:255,255,255;--fg:255,255,255;--sf:18,25,28;--sf2:18,25,28;--d:12,18,20;--solid:#12191c;--solid2:#1b2529;--glow:none;--main:#0f7d90;--card:#12191c;--up:#1b2529;--fld:#0c1214;--edge:rgba(255,255,255,.14);--soft:rgba(255,255,255,.04);--gm:linear-gradient(180deg,color-mix(in srgb,#0f7d90 76%,#fff),color-mix(in srgb,#0f7d90 97%,#fff) 46%,#0f7d90 54%,color-mix(in srgb,#0f7d90 90%,#fff));--gt:linear-gradient(180deg,color-mix(in srgb,#0f7d90 36%,transparent),color-mix(in srgb,#0f7d90 17%,transparent) 50%,color-mix(in srgb,#0f7d90 23%,transparent));--gb:linear-gradient(180deg,rgba(255,255,255,.135),rgba(255,255,255,.05) 48%,rgba(255,255,255,.075));--gh:linear-gradient(180deg,rgba(255,255,255,.21),rgba(255,255,255,.10) 48%,rgba(255,255,255,.135));--ge:rgba(255,255,255,.12);--gs:inset 0 1px 0 rgba(255,255,255,.17),inset 0 -1px 0 rgba(0,0,0,.22),0 2px 5px -1px rgba(0,0,0,.42);--cd:linear-gradient(180deg,rgba(255,255,255,.028),rgba(255,255,255,0) 120px),#12191c;--sh:inset 0 1px 0 rgba(255,255,255,.035),0 1px 2px rgba(0,0,0,.28);--ms:inset 0 1px 0 rgba(255,255,255,.13),0 16px 36px -18px rgba(0,0,0,.85);--mn:linear-gradient(180deg,rgba(255,255,255,.055),rgba(255,255,255,.012) 30%,rgba(255,255,255,.02)),#12191c;--far:0 28px 70px -14px rgba(0,0,0,.8);--dim:rgba(0,0,0,.62);--ok:#4fc08d;--warn:#e3ab4c;--bad:#f27a8c;}
html:root[data-mode="light"][data-theme="teal"][data-theme]{--bg:#f3f5f8;--panel:#ffffff;--panel2:#f7f8fa;--line:rgba(16,24,40,.10);--text:#141a24;--muted:#58637a;--accent:#0b6575;--accent2:#0f7d90;--cyan:#0b6575;--hi:#0b6575;--hi2:#0b6575;--on:#ffffff;--a:11,101,117;--c:11,101,117;--ln:16,24,40;--fg:16,24,40;--sf:255,255,255;--sf2:255,255,255;--d:247,248,250;--solid:#ffffff;--solid2:#ffffff;--glow:none;--main:#0f7d90;--card:#ffffff;--up:#ffffff;--fld:#f7f8fa;--edge:rgba(16,24,40,.16);--soft:rgba(16,24,40,.035);--gm:linear-gradient(180deg,color-mix(in srgb,#0f7d90 76%,#fff),color-mix(in srgb,#0f7d90 97%,#fff) 46%,#0f7d90 54%,color-mix(in srgb,#0f7d90 90%,#fff));--gt:linear-gradient(180deg,color-mix(in srgb,#0f7d90 10%,transparent),color-mix(in srgb,#0f7d90 15%,transparent) 50%,color-mix(in srgb,#0f7d90 12%,transparent));--gb:linear-gradient(180deg,#fff,#f1f4f9);--gh:linear-gradient(180deg,#fff,#e6ebf4);--ge:rgba(16,24,40,.13);--gs:inset 0 1px 0 #fff,inset 0 -1px 0 rgba(16,24,40,.04),0 1px 2px rgba(16,24,40,.08),0 3px 8px -3px rgba(16,24,40,.12);--cd:#fff;--sh:0 1px 2px rgba(16,24,40,.05);--ms:inset 0 1px 0 #fff,0 1px 2px rgba(16,24,40,.06),0 14px 34px -18px rgba(16,24,40,.28);--mn:#fff;--far:0 24px 60px -12px rgba(16,24,40,.28);--dim:rgba(16,24,40,.42);--ok:#0b7a4b;--warn:#a15c07;--bad:#c81e3a;}
html:root[data-theme="mono"][data-theme]{--bg:#0f1012;--panel:#17191c;--panel2:#101214;--line:rgba(255,255,255,.08);--text:#f0f0ee;--muted:#9ea3a9;--accent:#e5e7eb;--accent2:#d7dbe0;--cyan:#e5e7eb;--hi:#e5e7eb;--hi2:#e5e7eb;--on:#0f1115;--a:229,231,235;--c:229,231,235;--ln:255,255,255;--fg:255,255,255;--sf:23,25,28;--sf2:23,25,28;--d:16,18,20;--solid:#17191c;--solid2:#202327;--glow:none;--main:#d7dbe0;--card:#17191c;--up:#202327;--fld:#101214;--edge:rgba(255,255,255,.14);--soft:rgba(255,255,255,.04);--gm:linear-gradient(180deg,color-mix(in srgb,#d7dbe0 76%,#fff),color-mix(in srgb,#d7dbe0 97%,#fff) 46%,#d7dbe0 54%,color-mix(in srgb,#d7dbe0 90%,#fff));--gt:linear-gradient(180deg,color-mix(in srgb,#d7dbe0 36%,transparent),color-mix(in srgb,#d7dbe0 17%,transparent) 50%,color-mix(in srgb,#d7dbe0 23%,transparent));--gb:linear-gradient(180deg,rgba(255,255,255,.135),rgba(255,255,255,.05) 48%,rgba(255,255,255,.075));--gh:linear-gradient(180deg,rgba(255,255,255,.21),rgba(255,255,255,.10) 48%,rgba(255,255,255,.135));--ge:rgba(255,255,255,.12);--gs:inset 0 1px 0 rgba(255,255,255,.17),inset 0 -1px 0 rgba(0,0,0,.22),0 2px 5px -1px rgba(0,0,0,.42);--cd:linear-gradient(180deg,rgba(255,255,255,.028),rgba(255,255,255,0) 120px),#17191c;--sh:inset 0 1px 0 rgba(255,255,255,.035),0 1px 2px rgba(0,0,0,.28);--ms:inset 0 1px 0 rgba(255,255,255,.13),0 16px 36px -18px rgba(0,0,0,.85);--mn:linear-gradient(180deg,rgba(255,255,255,.055),rgba(255,255,255,.012) 30%,rgba(255,255,255,.02)),#17191c;--far:0 28px 70px -14px rgba(0,0,0,.8);--dim:rgba(0,0,0,.62);--ok:#4fc08d;--warn:#e3ab4c;--bad:#f27a8c;}
html:root[data-mode="light"][data-theme="mono"][data-theme]{--bg:#f3f5f8;--panel:#ffffff;--panel2:#f7f8fa;--line:rgba(16,24,40,.10);--text:#141a24;--muted:#58637a;--accent:#111827;--accent2:#1f2937;--cyan:#111827;--hi:#111827;--hi2:#111827;--on:#ffffff;--a:17,24,39;--c:17,24,39;--ln:16,24,40;--fg:16,24,40;--sf:255,255,255;--sf2:255,255,255;--d:247,248,250;--solid:#ffffff;--solid2:#ffffff;--glow:none;--main:#1f2937;--card:#ffffff;--up:#ffffff;--fld:#f7f8fa;--edge:rgba(16,24,40,.16);--soft:rgba(16,24,40,.035);--gm:linear-gradient(180deg,color-mix(in srgb,#1f2937 76%,#fff),color-mix(in srgb,#1f2937 97%,#fff) 46%,#1f2937 54%,color-mix(in srgb,#1f2937 90%,#fff));--gt:linear-gradient(180deg,color-mix(in srgb,#1f2937 10%,transparent),color-mix(in srgb,#1f2937 15%,transparent) 50%,color-mix(in srgb,#1f2937 12%,transparent));--gb:linear-gradient(180deg,#fff,#f1f4f9);--gh:linear-gradient(180deg,#fff,#e6ebf4);--ge:rgba(16,24,40,.13);--gs:inset 0 1px 0 #fff,inset 0 -1px 0 rgba(16,24,40,.04),0 1px 2px rgba(16,24,40,.08),0 3px 8px -3px rgba(16,24,40,.12);--cd:#fff;--sh:0 1px 2px rgba(16,24,40,.05);--ms:inset 0 1px 0 #fff,0 1px 2px rgba(16,24,40,.06),0 14px 34px -18px rgba(16,24,40,.28);--mn:#fff;--far:0 24px 60px -12px rgba(16,24,40,.28);--dim:rgba(16,24,40,.42);--ok:#0b7a4b;--warn:#a15c07;--bad:#c81e3a;}
'''
WEB_LOOK_CSS = r'''/* Over-Panel: the bot panel in the look of the main panel */
/* ---- ground ---- */
html:root[data-theme][data-mode] body{font-family:Vazirmatn,"Segoe UI",Tahoma,sans-serif!important;background:var(--bg)!important;font-size:14px;letter-spacing:0;scrollbar-width:thin;scrollbar-color:var(--edge) transparent}html:root[data-theme][data-mode] body::before,html:root[data-theme][data-mode] body::after{display:none!important}html:root[data-theme][data-mode] body *{letter-spacing:0;scrollbar-width:thin;scrollbar-color:var(--edge) transparent}html:root[data-theme][data-mode] body :is(button,input,select,textarea){font-family:inherit!important}html:root[data-theme][data-mode] body :is(code,pre,kbd,.mono){font-family:ui-monospace,Menlo,Consolas,monospace!important}
html:root[data-theme][data-mode]{scrollbar-width:thin;scrollbar-color:var(--edge) transparent;--op-ac:var(--accent)!important;--op-ac-rgb:var(--a)!important;--op-ac-dark:var(--main)!important;--op-ac-light:var(--accent)!important;--op-ac-text:var(--on)!important;--op-font:Vazirmatn,"Segoe UI",Tahoma,sans-serif!important;--op-s-text:var(--text)!important;--op-s-hover:var(--soft)!important;--op-pop-bg:var(--card)!important;--op-pop-bd:var(--edge)!important;--op-pop-txt:var(--text)!important}
html:root[data-theme][data-mode] body .wrap{animation:none!important}
/* ---- menu ---- */
@media (min-width:901px){html:root[data-theme][data-mode] body.has-nav .sidenav{top:12px!important;bottom:12px!important;inset-inline-start:12px!important;width:268px!important;height:auto!important;padding:14px 11px 11px!important;border-radius:22px!important;border:1px solid var(--ge)!important;box-shadow:var(--ms)!important}html:root[data-theme][data-mode] body.has-nav :is(.wrap,.flashes,.page-h,.ob-banner){margin-inline-start:292px!important}html:root[data-theme][data-mode] body.has-nav .wrap{padding:0 12px 40px!important;padding-inline-end:24px!important;max-width:none!important}html:root[data-theme][data-mode] body.has-nav .page-h{padding:22px 12px 16px!important;padding-inline-end:24px!important}}
html:root[data-theme][data-mode] body .sidenav{background:var(--mn)!important;backdrop-filter:none!important;-webkit-backdrop-filter:none!important;gap:0!important;overflow:hidden!important}html:root[data-theme][data-mode] body .sidenav nav{flex:1 1 auto!important;min-height:0;overflow:hidden auto!important;scrollbar-width:none!important;gap:3px!important;padding:2px 0 10px!important}html:root[data-theme][data-mode] body .sidenav nav::-webkit-scrollbar{display:none}html:root[data-theme][data-mode] body .sidenav>*:not(nav){flex:none}
html:root[data-theme][data-mode] body .side-brand{display:flex!important;align-items:center;gap:12px;margin:0 0 10px!important;padding:2px 6px 14px!important;border-bottom:1px solid var(--line)!important}html:root[data-theme][data-mode] body .side-brand img{box-sizing:border-box;width:46px!important;height:46px!important;padding:6px;border-radius:15px;object-fit:contain;background:var(--gb);box-shadow:inset 0 0 0 1px var(--ge),var(--gs);filter:none!important}html:root[data-theme][data-mode] body .side-brand span{font-size:17px!important;font-weight:800!important;background:none!important;-webkit-text-fill-color:var(--text)!important;color:var(--text)!important}
html:root[data-theme][data-mode] body .sidenav .nav-h{display:block;margin:12px 0 4px!important;padding:0 10px!important;font-size:12px!important;font-weight:600!important;line-height:22px!important;color:var(--muted)!important;opacity:.85;background:none!important;border:0!important}html:root[data-theme][data-mode] body .sidenav nav .nav-h:first-child{margin-top:0!important}
html:root[data-theme][data-mode] body .sidenav nav a{position:relative!important;display:flex!important;align-items:center!important;gap:11px!important;min-height:42px!important;margin:0!important;padding:0 7px!important;border-radius:13px!important;border:1px solid transparent!important;font-size:13.5px!important;font-weight:600!important;color:color-mix(in srgb,var(--text) 50%,var(--muted))!important;background:none!important;box-shadow:none!important;transition:background .14s,color .14s!important}html:root[data-theme][data-mode] body .sidenav nav a>span:not(.op-v38-ico){flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:13.5px!important;line-height:1.6!important}
html:root[data-theme][data-mode] body .sidenav nav a>svg,html:root[data-theme][data-mode] body .sidenav nav a>.op-v38-ico{box-sizing:border-box!important;flex:none!important;display:grid!important;place-items:center!important;width:30px!important;height:30px!important;min-width:30px!important;min-height:30px!important;margin:0!important;border:0!important;border-radius:10px!important;color:var(--accent)!important;background:var(--gb)!important;box-shadow:inset 0 0 0 1px var(--ge),var(--gs)!important}html:root[data-theme][data-mode] body .sidenav nav a>svg{padding:6.5px!important}html:root[data-theme][data-mode] body .sidenav nav a>.op-v38-ico svg{width:17px!important;height:17px!important;color:inherit!important}
html:root[data-theme][data-mode] body .sidenav nav a:hover{background:var(--soft)!important;color:var(--text)!important}html:root[data-theme][data-mode] body .sidenav nav a.active{background:var(--gt)!important;border-color:color-mix(in srgb,var(--accent) 34%,transparent)!important;box-shadow:var(--gs)!important;color:var(--text)!important;font-weight:700!important}html:root[data-theme][data-mode] body .sidenav nav a.active>svg,html:root[data-theme][data-mode] body .sidenav nav a.active>.op-v38-ico{color:var(--on)!important;background:var(--gm)!important;box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--main) 72%,#000),inset 0 1.5px 0 rgba(255,255,255,.4)!important}html:root[data-theme][data-mode] body .sidenav nav a::before,html:root[data-theme][data-mode] body .sidenav nav a::after{display:none!important}html:root[data-theme][data-mode] body .sidenav .nav-lock{font-size:0!important;width:16px;height:16px;flex:none;opacity:.7;background:var(--muted);-webkit-mask:var(--lock) center/contain no-repeat;mask:var(--lock) center/contain no-repeat}
html:root[data-theme]{--lock:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Crect x='5' y='10.5' width='14' height='10' rx='2.5'/%3E%3Cpath d='M8 10.5V8a4 4 0 0 1 8 0v2.5'/%3E%3C/svg%3E")}
html:root[data-theme][data-mode] body .sidenav .app-switch{min-height:48px!important;margin:0 0 8px!important;padding:0 8px!important;border-radius:14px!important;gap:11px!important;color:var(--text)!important;background:var(--gb)!important;border:0!important;box-shadow:inset 0 0 0 1px var(--ge),var(--gs)!important}html:root[data-theme][data-mode] body .sidenav .app-switch b{font-size:13.5px!important;font-weight:700!important;color:var(--text)!important}html:root[data-theme][data-mode] body .sidenav .app-switch span{color:var(--accent)!important;background:none!important;border:0!important;box-shadow:none!important}html:root[data-theme][data-mode] body .sidenav .app-switch i{font-size:0!important;width:16px;height:16px;margin-inline-end:6px;background:var(--muted);-webkit-mask:var(--lock) center/contain no-repeat;mask:var(--lock) center/contain no-repeat}html:root[data-theme][data-mode] body .sidenav .app-switch::before,html:root[data-theme][data-mode] body .sidenav .app-switch::after{display:none!important}
html:root[data-theme][data-mode] body .sidenav .tg-support.side{display:none!important}
html:root[data-theme][data-mode] body .sidenav .thm-side{margin:9px 0 0!important}html:root[data-theme][data-mode] body .sidenav .thm-side>.thm-btn,html:root[data-theme][data-mode] body .sidenav .op-v38-sl-bar{height:42px!important;margin:0!important;padding:0 12px!important;border-radius:13px!important;font-size:13px!important;font-weight:600!important;color:var(--text)!important;background:var(--gb)!important;border:0!important;box-shadow:inset 0 0 0 1px var(--ge),var(--gs)!important}html:root[data-theme][data-mode] body .sidenav .thm-side>.thm-btn svg{color:var(--accent)!important}html:root[data-theme][data-mode] body .sidenav .op-v38-sl-wrap{margin:7px 0 0!important;padding:0!important}html:root[data-theme][data-mode] body .sidenav .op-v38-sl-bar *{color:var(--text)!important;font-size:13px!important}
html:root[data-theme][data-mode] body .sidenav :is(.lang-sw,.op-v38-sl-wrap),html:root[data-theme][data-mode] body .op-v38-lang-pop{display:none!important}html:root[data-theme][data-mode] body .op-lgb{position:relative;margin:7px 0 0}html:root[data-theme][data-mode] body .op-lgb>button{display:flex;align-items:center;gap:11px;width:100%;height:42px;padding:0 12px;border:0;border-radius:13px;cursor:pointer;font-size:13px;font-weight:600;color:var(--text);background:var(--gb);box-shadow:inset 0 0 0 1px var(--ge),var(--gs)}html:root[data-theme][data-mode] body .op-lgb>button:hover,html:root[data-theme][data-mode] body .op-lgb>button.on{background:var(--gh)}html:root[data-theme][data-mode] body .op-lgb :is(button,.op-lgl>div) span{flex:1;min-width:0;text-align:start}html:root[data-theme][data-mode] body .op-lgb .fl{flex:none;width:25px;height:18px;border-radius:5px;box-shadow:0 0 0 1px var(--ge)}html:root[data-theme][data-mode] body .op-lgb code{font:600 11.5px/1 Vazirmatn,Tahoma,sans-serif!important;color:var(--muted);background:none;border:0;padding:0}html:root[data-theme][data-mode] body .op-lgb .cv{flex:none;color:var(--muted);transition:transform .15s}html:root[data-theme][data-mode] body .op-lgb .on .cv{transform:rotate(180deg)}
html:root[data-theme][data-mode] body .op-lgl{position:absolute;z-index:90;inset-inline:0;bottom:calc(100% + 8px);display:grid;gap:3px;padding:7px;border-radius:18px;background:var(--card);border:1px solid var(--edge);box-shadow:var(--far)}html:root[data-theme][data-mode] body .op-lgl[hidden]{display:none}html:root[data-theme][data-mode] body .op-lgl>div{cursor:pointer;display:flex;align-items:center;gap:12px;height:42px;padding:0 11px;border-radius:12px;border:1px solid transparent;font-size:13.5px;font-weight:600;color:var(--text)}html:root[data-theme][data-mode] body .op-lgl>div:hover{background:var(--soft)}html:root[data-theme][data-mode] body .op-lgl>div.on{background:var(--gt);border-color:color-mix(in srgb,var(--accent) 34%,transparent)}
html:root[data-theme][data-mode] body .sidenav .side-user{margin:7px 0 0!important;padding:9px!important;border:1px solid var(--line)!important;border-radius:15px!important;background:var(--fld)!important}html:root[data-theme][data-mode] body .sidenav .side-out{height:40px!important;margin:7px 0 0!important;border-radius:13px!important;color:var(--bad)!important;display:grid!important;place-items:center}
html:root[data-theme][data-mode] body .avatar{border-radius:12px!important;color:var(--accent)!important;background:var(--gb)!important;box-shadow:inset 0 0 0 1px var(--ge),var(--gs)!important;font-weight:800}
html:root[data-theme][data-mode] body .thm-pop{border-radius:18px!important;background:var(--card)!important;border:1px solid var(--edge)!important;box-shadow:var(--far)!important;animation:none!important}html:root[data-theme][data-mode] body .thm-sw{gap:7px!important}html:root[data-theme][data-mode] body .thm-sw button{border-radius:12px!important;padding:8px 4px!important}html:root[data-theme][data-mode] body .thm-sw button.on{background:var(--gt)!important;box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--accent) 40%,transparent)!important}html:root[data-theme][data-mode] body .thm-sw i{border-radius:9px!important;background:var(--s1)!important;box-shadow:inset 0 1px 0 rgba(255,255,255,.35),0 0 0 1px var(--ge)!important}html:root[data-theme][data-mode] body .thm-sw button:is([data-t=gold],[data-t=opay]){display:none!important}html:root[data-theme][data-mode] body .thm-mode button{border-radius:10px!important}html:root[data-theme][data-mode] body .thm-mode .on{background:var(--gb)!important;color:var(--text)!important;box-shadow:inset 0 0 0 1px var(--ge),var(--gs)!important}
/* ---- header ---- */
html:root[data-theme][data-mode] body .page-h{display:flex!important;align-items:center;gap:14px;background:none!important;border:0!important}html:root[data-theme][data-mode] body .page-h h1{margin:0!important;padding:0!important;font-size:22px!important;font-weight:800!important;line-height:1.5!important;color:var(--text)!important}html:root[data-theme][data-mode] body .page-h h1::after{display:none!important}html:root[data-theme][data-mode] body .page-h .op-pi{flex:none;width:48px;height:48px;border-radius:14px;display:grid;place-items:center;color:var(--accent);background:var(--gb);box-shadow:inset 0 0 0 1px var(--ge),var(--gs)}html:root[data-theme][data-mode] body .page-h .op-pi svg{width:23px;height:23px}html:root[data-theme][data-mode] body .page-h small{display:block;font-size:13px;font-weight:500;line-height:1.6;color:var(--muted)}
html:root[data-theme][data-mode] body .topbar{background:var(--card)!important;border-bottom:1px solid var(--line)!important;backdrop-filter:none!important;-webkit-backdrop-filter:none!important}
/* ---- cards and numbers ---- */
html:root[data-theme][data-mode] body :is(.card,.stat,.wg,.svc,.tile,.gwt,.gw,.bcard,.op-guide){background:var(--cd)!important;border:1px solid var(--line)!important;border-radius:18px!important;box-shadow:var(--sh)!important;backdrop-filter:none!important;-webkit-backdrop-filter:none!important}html:root[data-theme][data-mode] body .card{padding:20px!important}html:root[data-theme][data-mode] body .card::before,html:root[data-theme][data-mode] body .card::after,html:root[data-theme][data-mode] body .gw::before{display:none!important}
html:root[data-theme][data-mode] body .section-head{margin-bottom:16px!important}html:root[data-theme][data-mode] body .section-head h2,html:root[data-theme][data-mode] body .card h2{font-size:15.5px!important;font-weight:700!important;line-height:1.7!important}html:root[data-theme][data-mode] body .section-head h2::before{display:none!important}
html:root[data-theme][data-mode] body .stats{gap:14px!important}html:root[data-theme][data-mode] body .stat{display:flex!important;align-items:center!important;gap:15px!important;min-height:94px;padding:16px 20px!important;text-align:start!important}html:root[data-theme][data-mode] body .stat .ico,html:root[data-theme][data-mode] body .stat>i{flex:none!important;width:46px!important;height:46px!important;margin:0!important;display:grid!important;place-items:center!important;border:0!important;border-radius:14px!important;color:var(--accent)!important;background:var(--gb)!important;box-shadow:inset 0 0 0 1px var(--ge),var(--gs)!important}html:root[data-theme][data-mode] body .stat span{font-size:13px!important;color:var(--muted)!important}html:root[data-theme][data-mode] body .stat b{font-size:23px!important;font-weight:700!important;line-height:1.5!important;text-shadow:none!important}html:root[data-theme][data-mode] body .stat.ok .ico{color:var(--ok)!important}html:root[data-theme][data-mode] body .stat.off .ico{color:var(--bad)!important}html:root[data-theme][data-mode] body .stat.warn .ico{color:var(--warn)!important}
html:root[data-theme][data-mode] body .meta div,html:root[data-theme][data-mode] body .chip,html:root[data-theme][data-mode] body .op-chip{background:var(--fld)!important;border:1px solid var(--line)!important;border-radius:13px!important;backdrop-filter:none!important;-webkit-backdrop-filter:none!important;box-shadow:none!important}
/* ---- buttons ---- */
html:root[data-theme][data-mode] body .btn{min-height:42px;display:inline-flex;align-items:center;justify-content:center;gap:8px;padding:0 18px!important;border-radius:13px!important;font-size:13.5px!important;font-weight:600!important;line-height:1.4!important;color:var(--text)!important;background:var(--gb)!important;border:1px solid var(--ge)!important;box-shadow:var(--gs)!important;text-shadow:none!important;transform:none!important;transition:background .14s,filter .14s!important}html:root[data-theme][data-mode] body .btn:hover{background:var(--gh)!important}html:root[data-theme][data-mode] body .btn[hidden]{display:none!important}html:root[data-theme][data-mode] body .btn.sm{min-height:36px;padding:0 13px!important;border-radius:11px!important;font-size:13px!important}html:root[data-theme][data-mode] body .btn:is(.block,.full){width:100%}
html:root[data-theme][data-mode] body .btn.primary{color:var(--on)!important;background:var(--gm)!important;border-color:color-mix(in srgb,var(--main) 74%,#000)!important;box-shadow:inset 0 1.5px 0 rgba(255,255,255,.38),0 2px 5px -1px rgba(0,0,0,.4)!important;font-weight:700!important}html:root[data-theme][data-mode] body .btn.primary:hover{background:var(--gm)!important;filter:brightness(1.07)}html:root[data-theme][data-mode] body .btn.ok{color:var(--ok)!important;background:color-mix(in srgb,var(--ok) 13%,transparent)!important;border-color:color-mix(in srgb,var(--ok) 32%,transparent)!important;box-shadow:none!important}html:root[data-theme][data-mode] body .btn.danger,html:root[data-theme][data-mode] body .btn.bad{color:var(--bad)!important;background:color-mix(in srgb,var(--bad) 13%,transparent)!important;border-color:color-mix(in srgb,var(--bad) 32%,transparent)!important;box-shadow:none!important}html:root[data-theme][data-mode] body .btn:disabled{opacity:.5}
html:root[data-theme][data-mode] body .card>form>.btn.primary.full,html:root[data-theme][data-mode] body .card .btn.primary.full{width:auto!important;justify-self:start;min-width:170px}
html:root[data-theme][data-mode] body .chip-btn,html:root[data-theme][data-mode] body .pill-btn,html:root[data-theme][data-mode] body .tabs a,html:root[data-theme][data-mode] body .more>summary,html:root[data-theme][data-mode] body .icon-btn,html:root[data-theme][data-mode] body .op-v40-icon-btn{color:var(--text)!important;background:var(--gb)!important;border:0!important;box-shadow:inset 0 0 0 1px var(--ge),var(--gs)!important;border-radius:11px!important}html:root[data-theme][data-mode] body .chip-btn:hover,html:root[data-theme][data-mode] body .more>summary:hover,html:root[data-theme][data-mode] body .icon-btn:hover{background:var(--gh)!important}html:root[data-theme][data-mode] body .icon-btn:hover{color:var(--text)!important}
/* ---- tabs ---- */
html:root[data-theme][data-mode] body .tabs,html:root[data-theme][data-mode] body .seg{display:flex;width:fit-content;max-width:100%;gap:3px!important;padding:5px!important;border-radius:15px!important;background:var(--fld)!important;border:1px solid var(--line)!important;box-shadow:inset 0 1px 2px var(--line)!important;overflow-x:auto;scrollbar-width:none}html:root[data-theme][data-mode] body .tabs::-webkit-scrollbar,html:root[data-theme][data-mode] body .seg::-webkit-scrollbar{display:none}html:root[data-theme][data-mode] body .tabs a,html:root[data-theme][data-mode] body .tabs button,html:root[data-theme][data-mode] body .seg label>span{height:38px;display:inline-flex;align-items:center;gap:8px;margin:0!important;padding:0 15px!important;border:0!important;border-radius:11px!important;font-size:13.5px!important;font-weight:600!important;white-space:nowrap;color:var(--muted)!important;background:none!important;box-shadow:none!important}html:root[data-theme][data-mode] body .tabs :is(a,button):is(.active,.on),html:root[data-theme][data-mode] body .seg input:checked+span{color:var(--text)!important;background:var(--gh)!important;box-shadow:inset 0 0 0 1px var(--ge),var(--gs)!important;font-weight:700!important}
/* ---- fields ---- */
html:root[data-theme][data-mode] body :is(input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=color]):not([type=file]),select){min-height:46px!important;padding:0 15px!important;border-radius:13px!important;font-size:14px!important;font-weight:500;color:var(--text)!important;background-color:var(--fld)!important;border:1px solid var(--line)!important;box-shadow:inset 0 1px 2px var(--line)!important;outline:none!important}html:root[data-theme][data-mode] body textarea{padding:12px 15px!important;border-radius:14px!important;font-size:14px!important;line-height:1.95!important;color:var(--text)!important;background:var(--fld)!important;border:1px solid var(--line)!important;box-shadow:inset 0 1px 2px var(--line)!important;outline:none!important}html:root[data-theme][data-mode] body :is(input,select,textarea):focus{border-color:color-mix(in srgb,var(--accent) 65%,transparent)!important;box-shadow:0 0 0 4px color-mix(in srgb,var(--accent) 13%,transparent)!important}html:root[data-theme][data-mode] body ::placeholder{color:var(--muted)!important;opacity:.75}html:root[data-theme][data-mode] body label{font-size:13px;font-weight:600;gap:7px;color:var(--muted)}
html:root[data-theme][data-mode] body input:is([type=checkbox],[type=radio]):not(.switch input,.seg input,.colors input,.ml-chip input,.mu-th input,.mu-seg input,.mu-tg input,.iv-days input,.drop input,.mt-t input,.mt-f input,.br-opt input,.bblk-c input,[hidden]){-webkit-appearance:none!important;appearance:none!important;flex:none;display:inline-grid!important;place-items:center;width:20px!important;height:20px!important;min-height:0!important;margin:0!important;padding:0!important;border-radius:7px;background:var(--fld)!important;border:1px solid var(--edge)!important;cursor:pointer}html:root[data-theme][data-mode] body input[type=radio]:not(.switch input,.seg input,.colors input,.ml-chip input,.mu-th input,.mu-seg input,.mu-tg input,.iv-days input,.drop input,.mt-t input,.mt-f input,.br-opt input,.bblk-c input,[hidden]){border-radius:50%}html:root[data-theme][data-mode] body input:is([type=checkbox],[type=radio]):not(.switch input,.seg input,.colors input,.ml-chip input,.mu-th input,.mu-seg input,.mu-tg input,.iv-days input,.drop input,.mt-t input,.mt-f input,.br-opt input,.bblk-c input,[hidden]):checked{background:var(--gm)!important;border-color:color-mix(in srgb,var(--main) 74%,#000)!important}html:root[data-theme][data-mode] body input:is([type=checkbox],[type=radio]):not(.switch input,.seg input,.colors input,.ml-chip input,.mu-th input,.mu-seg input,.mu-tg input,.iv-days input,.drop input,.mt-t input,.mt-f input,.br-opt input,.bblk-c input,[hidden])::before{content:"";width:14px;height:14px;opacity:0;background:var(--on);-webkit-mask:var(--ck) center/contain no-repeat;mask:var(--ck) center/contain no-repeat}html:root[data-theme][data-mode] body input:is([type=checkbox],[type=radio]):not(.switch input,.seg input,.colors input,.ml-chip input,.mu-th input,.mu-seg input,.mu-tg input,.iv-days input,.drop input,.mt-t input,.mt-f input,.br-opt input,.bblk-c input,[hidden]):checked::before{opacity:1}
html:root[data-theme]{--ck:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='3.6' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m5 12.5 4.5 4.5L19 7.5'/%3E%3C/svg%3E")}
html:root[data-theme][data-mode] body .iv-flow .now{background:var(--gt)!important}html:root[data-theme][data-mode] body .iv-days input:checked+span{color:var(--on)!important;background:var(--gm)!important}html:root[data-theme][data-mode] body .ml-chip:has(input:checked){border-color:color-mix(in srgb,var(--accent) 45%,transparent)!important;background:var(--gt)!important}
html:root[data-theme][data-mode] body .switch i{border:0!important;background:color-mix(in srgb,var(--muted) 34%,transparent)!important;box-shadow:inset 0 1px 3px rgba(0,0,0,.35),inset 0 0 0 1px var(--line)!important}html:root[data-theme][data-mode] body .switch input:checked+i{background:linear-gradient(180deg,#1c8a58,#2db477)!important;box-shadow:inset 0 1px 3px rgba(0,0,0,.35)!important}html:root[data-theme][data-mode] body .switch i::after{background:linear-gradient(180deg,#fff,#e3e7ec)!important;box-shadow:0 2px 5px rgba(0,0,0,.38)!important}
html:root[data-theme]{--chev:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%239aa0a8' stroke-width='2.2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m7 10 5 5 5-5'/%3E%3C/svg%3E")}html:root[data-theme][data-mode] body select{-webkit-appearance:none!important;appearance:none!important;background-image:var(--chev)!important;background-repeat:no-repeat!important;background-size:16px!important;background-position:left 13px center!important;padding-inline-end:38px!important}html:root[data-theme][data-mode][dir=ltr] body select{background-position:right 13px center!important}html:root[data-theme][data-mode] body option{background:var(--card);color:var(--text)}
html:root[data-theme][data-mode] body input[type=file]{min-height:50px;padding:7px 9px!important;border-radius:13px!important;color:var(--muted)!important;background:var(--fld)!important;border:1px dashed var(--edge)!important}html:root[data-theme][data-mode] body input[type=file]::file-selector-button{height:34px;margin-inline-end:12px;padding:0 14px;border:0;border-radius:10px;font:600 13px Vazirmatn,Tahoma,sans-serif;color:var(--text);background:var(--gb);box-shadow:inset 0 0 0 1px var(--ge),var(--gs);cursor:pointer}
html:root[data-theme][data-mode] body .switch input:is(:checked)+i::after{background:#fff!important}
/* ---- tables ---- */
html:root[data-theme][data-mode] body .table-wrap,html:root[data-theme][data-mode] body .tbl-wrap{border-radius:16px!important;border:1px solid var(--line)!important;background:var(--fld)!important}html:root[data-theme][data-mode] body .table,html:root[data-theme][data-mode] body table{border-collapse:separate!important;border-spacing:0!important}html:root[data-theme][data-mode] body :is(.table,table) th{height:46px;padding:0 14px!important;font-size:12.5px!important;font-weight:600!important;color:var(--muted)!important;background:var(--card)!important;border:0!important;border-bottom:1px solid var(--line)!important;backdrop-filter:none!important;-webkit-backdrop-filter:none!important}html:root[data-theme][data-mode] body :is(.table,table) td{padding:12px 14px!important;font-size:13.5px!important;border:0!important;border-bottom:1px solid var(--line)!important}html:root[data-theme][data-mode] body :is(.table,table) tr:last-child td{border-bottom:0!important}html:root[data-theme][data-mode] body :is(.table,table) tbody tr:hover td{background:var(--soft)!important}
html:root[data-theme][data-mode] body .badge,html:root[data-theme][data-mode] body .pill-badge{min-height:28px;display:inline-flex;align-items:center;gap:6px;padding:0 11px!important;border-radius:9px!important;font-size:12.5px!important;font-weight:600!important;box-shadow:none!important}
html:root[data-theme][data-mode] body .pager a,html:root[data-theme][data-mode] body .pg-n a{min-width:38px;height:38px;display:inline-grid!important;place-items:center;border-radius:11px!important;color:var(--text)!important;background:var(--gb)!important;border:0!important;box-shadow:inset 0 0 0 1px var(--ge),var(--gs)!important}html:root[data-theme][data-mode] body :is(.pager,.pg-n) a.on{color:var(--on)!important;background:var(--gm)!important}
html:root[data-theme][data-mode="light"] body td b.mono{color:var(--accent)!important}
/* ---- windows ---- */
html:root[data-theme][data-mode] body dialog.sheet{border-radius:22px!important;background:var(--card)!important;border:1px solid var(--ge)!important;box-shadow:var(--ms),var(--far)!important;animation:none!important}html:root[data-theme][data-mode] body dialog.sheet::backdrop{background:var(--dim)!important;backdrop-filter:none!important;-webkit-backdrop-filter:none!important}html:root[data-theme][data-mode] body .sheet-head{padding:18px 22px!important;background:none!important;border-bottom:1px solid var(--line)!important}html:root[data-theme][data-mode] body .more-pop{border-radius:17px!important;padding:7px!important;background:var(--card)!important;border:1px solid var(--edge)!important;box-shadow:var(--far)!important;backdrop-filter:none!important;-webkit-backdrop-filter:none!important}html:root[data-theme][data-mode] body .more-pop :is(a,button){border-radius:11px!important}html:root[data-theme][data-mode] body .toast{border-radius:14px!important;background:var(--card)!important;border:1px solid var(--edge)!important;box-shadow:var(--far)!important;color:var(--text)!important;backdrop-filter:none!important}html:root[data-theme][data-mode] body .flash{border-radius:14px!important;backdrop-filter:none!important}
/* ---- dashboard ---- */
html:root[data-theme][data-mode] body .op-hero{padding:0!important;overflow:hidden}html:root[data-theme][data-mode] body .op-hero-bg{display:none!important}html:root[data-theme][data-mode] body .op-hero>:is(.op-sys,.op-hero-main){margin:22px!important}html:root[data-theme][data-mode] body .op-sys{border-radius:18px!important;background:var(--fld)!important;border:1px solid var(--line)!important;box-shadow:none!important}html:root[data-theme][data-mode] body .op-sys .sg-ring{--col:var(--accent)!important}html:root[data-theme][data-mode] body .op-sys .sg[data-lv=warn] .sg-ring{--col:var(--warn)!important}html:root[data-theme][data-mode] body .op-sys .sg[data-lv=crit] .sg-ring{--col:var(--bad)!important}html:root[data-theme][data-mode] body .op-sys{order:2;flex:0 1 480px!important;padding:20px 16px 14px!important;gap:14px 10px!important}html:root[data-theme][data-mode] body .op-hero{flex-wrap:nowrap!important;gap:0!important}html:root[data-theme][data-mode] body .op-hero::before{display:none!important}html:root[data-theme][data-mode] body .op-hero-main{order:1;margin-inline-end:0!important}html:root[data-theme][data-mode] body .op-hero-chips{max-width:none!important}html:root[data-theme][data-mode] body .sg-ring{width:104px!important;height:104px!important}html:root[data-theme][data-mode] body .sg-cap span{font-size:13px!important;font-weight:700!important}html:root[data-theme][data-mode] body .sg-cap em,html:root[data-theme][data-mode] body .op-sys-foot{font-size:12px!important}html:root[data-theme][data-mode] body .op-sys-foot{border-top:1px solid var(--line)!important;padding:12px 6px 0!important}html:root[data-theme][data-mode] body .op-sys-foot .live{color:var(--ok)!important;font-weight:700!important}html:root[data-theme][data-mode] body .op-sys-foot .live i{animation:none!important;background:var(--ok)!important}html:root[data-theme][data-mode] body .op-chip span{font-size:12.5px!important}html:root[data-theme][data-mode] body .op-hero-sub a{font-size:14px;color:var(--accent)}
html:root[data-theme][data-mode] body .sg-ring{position:relative;box-shadow:none!important;background:none!important}html:root[data-theme][data-mode] body .sg-ring::before{--p:inherit;--col:inherit;content:""!important;position:absolute!important;inset:0!important;border-radius:50%!important;box-shadow:none!important;background:conic-gradient(var(--col) calc(var(--p)*1%),var(--edge) 0)!important;-webkit-mask:repeating-conic-gradient(#000 0 3.4deg,transparent 3.4deg 6deg),radial-gradient(farthest-side,transparent calc(100% - 8px),#000 calc(100% - 7.5px));-webkit-mask-composite:source-in;mask:repeating-conic-gradient(#000 0 3.4deg,transparent 3.4deg 6deg),radial-gradient(farthest-side,transparent calc(100% - 8px),#000 calc(100% - 7.5px));mask-composite:intersect}html:root[data-theme][data-mode] body .sg-ring>*{position:relative;z-index:1}html:root[data-theme][data-mode] body .sg-ring b{font-size:18px!important;font-weight:700!important}
html:root[data-theme][data-mode] body .op-tag{height:28px;display:inline-flex!important;align-items:center;padding:0 12px!important;border-radius:9px!important;color:var(--accent)!important;background:var(--gt)!important;box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--accent) 30%,transparent)!important;border:0!important;font-weight:700!important}html:root[data-theme][data-mode] body .op-tag.soft{color:var(--text)!important;background:var(--gb)!important;box-shadow:inset 0 0 0 1px var(--ge)!important}html:root[data-theme][data-mode] body .op-hero h2{font-size:26px!important;font-weight:800!important}html:root[data-theme][data-mode] body .op-chip{padding:12px 16px!important}html:root[data-theme][data-mode] body .op-chip b{font-size:18px!important;font-weight:700!important}html:root[data-theme][data-mode] body .op-orb,html:root[data-theme][data-mode] body .op-orb-ring{animation:none!important}
html:root[data-theme][data-mode] body .wgrid{gap:14px!important}@media (min-width:901px){html:root[data-theme][data-mode] body .wgrid{grid-template-columns:repeat(4,minmax(0,1fr))!important}}@media (min-width:1700px){html:root[data-theme][data-mode] body .wgrid{grid-template-columns:repeat(8,minmax(0,1fr))!important}html:root[data-theme][data-mode] body .wg{padding:15px!important}html:root[data-theme][data-mode] body .wg-v{font-size:20px!important}html:root[data-theme][data-mode] body .wg-top{gap:8px!important}html:root[data-theme][data-mode] body .wg-top span:not(.delta){font-size:12.5px!important;white-space:nowrap}html:root[data-theme][data-mode] body .wg-top .delta{padding:2px 6px!important;font-size:10.5px!important;letter-spacing:0}}@media (max-width:1180px){html:root[data-theme][data-mode] body .op-hero{flex-wrap:wrap!important}html:root[data-theme][data-mode] body .op-sys{flex:1 1 100%!important}}html:root[data-theme][data-mode] body .wg{padding:17px!important}html:root[data-theme][data-mode] body .wg:hover{border-color:var(--edge)!important;transform:none!important}html:root[data-theme][data-mode] body .wg .ico{width:40px!important;height:40px!important;border:0!important;border-radius:13px!important;color:var(--accent)!important;background:var(--gb)!important;box-shadow:inset 0 0 0 1px var(--ge),var(--gs)!important}html:root[data-theme][data-mode] body .wg-top .delta{white-space:nowrap;border-radius:8px!important;font-size:11.5px!important;font-weight:700!important}html:root[data-theme][data-mode] body .wg-top span:not(.delta){font-size:13.5px!important;font-weight:600;color:var(--muted)!important}html:root[data-theme][data-mode] body .wg-v{font-size:23px!important;font-weight:700!important}html:root[data-theme][data-mode] body .wg-note{border-radius:15px!important;background:none!important;border:1px dashed var(--edge)!important}
html:root[data-theme][data-mode] body .bar-c i,html:root[data-theme][data-mode] body .chart .col i{border-radius:6px 6px 2px 2px!important;box-shadow:none!important;background:linear-gradient(180deg,var(--accent),color-mix(in srgb,var(--accent) 38%,transparent))!important}
html:root[data-theme][data-mode] body :is(.rs-bar i,.upd-bar i,.adm-meter i::after){background:var(--accent)!important;box-shadow:none!important}html:root[data-theme][data-mode] body .bs-steps b,html:root[data-theme][data-mode] body .add .plus,html:root[data-theme][data-mode] body .chip-btn.on,html:root[data-theme][data-mode] body .op-os button.on{color:var(--on)!important;background:var(--gm)!important;box-shadow:none!important}
html:root[data-theme][data-mode] body .dring .arc{filter:none!important;animation:none!important}html:root[data-theme][data-mode] body .dring::before{background:var(--fld)!important;box-shadow:none!important}html:root[data-theme][data-mode] body .dring-in b{text-shadow:none!important;animation:none!important}
html:root[data-theme][data-mode] body .empty-ico{width:68px!important;height:68px!important;margin:0 auto 12px!important;display:grid!important;place-items:center;border-radius:21px!important;border:0!important;color:var(--accent)!important;background:var(--gb)!important;box-shadow:inset 0 0 0 1px var(--ge),var(--gs)!important}
html:root[data-theme][data-mode] body .bs-save,html:root[data-theme][data-mode] body .bk-bar{border-radius:17px!important;background:var(--card)!important;border:1px solid var(--ge)!important;box-shadow:var(--ms)!important;backdrop-filter:none!important;-webkit-backdrop-filter:none!important}
html:root[data-theme][data-mode] body .lock-veil{background:color-mix(in srgb,var(--bg) 72%,transparent)!important}html:root[data-theme][data-mode] body .lock-card{border-radius:24px!important;background:var(--card)!important;border:1px solid var(--ge)!important;box-shadow:var(--ms),var(--far)!important}html:root[data-theme][data-mode] body .lock-card::before{display:none!important}html:root[data-theme][data-mode] body .lock-orbit{border-radius:21px!important;background:var(--gb)!important;box-shadow:inset 0 0 0 1px var(--ge),var(--gs)!important}html:root[data-theme][data-mode] body .lock-upd{animation:none!important;box-shadow:none!important}
html:root[data-theme][data-mode] body.app-mode .sidenav{background:var(--mn)!important}html:root[data-theme][data-mode] body .app-hero{background:var(--cd)!important}html:root[data-theme][data-mode] body .app-logo{animation:none!important;box-shadow:none!important}
@media (max-width:900px){html:root[data-theme][data-mode] body .topbar .lang-sw{display:none!important}html:root[data-theme][data-mode] body.has-nav .wrap{padding:14px 12px 30px!important}html:root[data-theme][data-mode] body.has-nav .page-h{display:none!important}html:root[data-theme][data-mode] body .sidenav{top:8px!important;bottom:8px!important;inset-inline-start:8px!important;width:min(300px,calc(100vw - 58px))!important;padding:13px 10px 10px!important;border-radius:24px!important;border:1px solid var(--ge)!important;transform:translateX(calc(100% + 20px))!important}html:root[data-theme][data-mode][dir=ltr] body .sidenav{transform:translateX(calc(-100% - 20px))!important}html:root[data-theme][data-mode] body.nav-open .sidenav{transform:none!important;box-shadow:var(--far)!important}html:root[data-theme][data-mode][dir=ltr] body.nav-open .sidenav{transform:none!important}html:root[data-theme][data-mode] body.nav-open .nav-backdrop{background:var(--dim)!important}html:root[data-theme][data-mode] body .stats{gap:9px!important}html:root[data-theme][data-mode] body .stat{min-height:78px;padding:12px!important;gap:11px!important}html:root[data-theme][data-mode] body .stat .ico{width:38px!important;height:38px!important}html:root[data-theme][data-mode] body .stat b{font-size:18px!important}html:root[data-theme][data-mode] body .card{padding:16px!important}html:root[data-theme][data-mode] body .op-hero>:is(.op-sys,.op-hero-main){margin:14px!important}html:root[data-theme][data-mode] body .wgrid{gap:9px!important}html:root[data-theme][data-mode] body .wg{padding:13px!important}}
@media (min-width:1700px){html:root[data-theme][data-mode] body .wg .ico{width:34px!important;height:34px!important;border-radius:11px!important}html:root[data-theme][data-mode] body .wg-top span:not(.delta){font-size:12.5px!important}html:root[data-theme][data-mode] body .wg-top .delta{font-size:10.5px!important}html:root[data-theme][data-mode] body .wg-v{font-size:20px!important}}
'''
WEB_LOOK_JS = r'''/* Over-Panel: page headers with their icon, and the theme that was open in the main panel */
(function (d) {
  "use strict";
  var R = d.documentElement, M = { gold: "overpanel.dark", cyan: "blue.dark", emerald: "green.dark", crimson: "red.dark", amethyst: "purple.dark", ivory: "blue.light" };
  try {
    var h = (location.hash.match(/^#t=([a-z]+)$/) || [])[1]; if (h && M[h]) { sessionStorage.setItem("opTheme", M[h]); history.replaceState(null, "", location.pathname + location.search); }
    var t = sessionStorage.getItem("opTheme"), now = R.dataset.theme + "." + R.dataset.pref;
    if (t) { sessionStorage.removeItem("opTheme"); if (t !== now) { var x = t.split("."); R.dataset.theme = x[0]; R.dataset.mode = R.dataset.pref = x[1]; fetch(location.pathname + "?settheme=" + x[0] + "&tmode=" + x[1], { headers: { "X-Requested-With": "fetch" }, credentials: "same-origin" }).catch(function () {}); } }
  } catch (e) {}
  var E = /^\s*(?:[\u{1F000}-\u{1FAFF}\u2300-\u23FF\u2600-\u27BF\u2B00-\u2BFF](?:\uFE0F|\u200D[\u{1F000}-\u{1FAFF}\u2600-\u27BF]\uFE0F?)*\s*)+/u;
  function plain(list) { list.forEach(function (e) { if (e.closest("[class*=prev],[class*=phone],[class*=tg-],[class*=mini]")) return; for (var n = e.firstChild; n; n = n.nextSibling) if (n.nodeType === 3 && E.test(n.data) && n.data.replace(E, "").trim()) n.data = n.data.replace(E, ""); }); }
  /* languages: the same list as in the main panel (flags: country-flag-icons, MIT) */
  var F = {"fa":["0 0 513 342","<path fill=\"#FFF\" d=\"M0 0h512v342H0z\"/><path fill=\"#6DA544\" d=\"M0 0h513v114H0z\"/><g fill=\"#D80027\"><path d=\"M0 227.9h513v114H0zM278.8 134.8c.1 2 8.7 26.2 4.4 39.4-6.6 20.3-15.8 21.8-19.8 24.5V134l-6.9-4.2-6.9 4.2v64.7c-4-2.7-12.4-2.4-19.8-24.5-4.3-12.7 5.7-37.3 5.8-39.2 0 0-9.5 8.1-15.8 24-5.9 14.8 1.9 49.6 29.5 54.8 2.3.4 4.7 5.6 7.2 5.6 2.1 0 4.1-5.2 6-5.5 28.4-4.6 35-41.7 29.9-55.6-5.4-14.6-13.6-23.5-13.6-23.5z\"/><\/g><g fill=\"#FFF\" opacity=\".5\"><path d=\"M44.6 98.9h22.3v24.4H44.6zM0 98.9h22.3v24.4H0zM89.2 98.9h22.3v24.4H89.2zM133.8 98.9h22.3v24.4h-22.3zM178.4 98.9h22.3v24.4h-22.3zM223 98.9h22.3v24.4H223zM267.7 98.9H290v24.4h-22.3zM312.3 98.9h22.3v24.4h-22.3zM356.9 98.9h22.3v24.4h-22.3zM401.5 98.9h22.3v24.4h-22.3zM446.1 98.9h22.3v24.4h-22.3zM490.7 98.9H513v24.4h-22.3zM44.6 216.9h22.3v25.5H44.6zM0 216.9h22.3v25.5H0zM89.2 216.9h22.3v25.5H89.2zM133.8 216.9h22.3v25.5h-22.3zM178.4 216.9h22.3v25.5h-22.3zM223 216.9h22.3v25.5H223zM267.7 216.9H290v25.5h-22.3zM312.3 216.9h22.3v25.5h-22.3zM356.9 216.9h22.3v25.5h-22.3zM401.5 216.9h22.3v25.5h-22.3zM446.1 216.9h22.3v25.5h-22.3zM490.7 216.9H513v25.5h-22.3z\"/><\/g>"],"en":["0 0 513 342","<path fill=\"#FFF\" d=\"M0 0h513v342H0z\"/><g fill=\"#D80027\"><path d=\"M0 0h513v26.3H0zM0 52.6h513v26.3H0zM0 105.2h513v26.3H0zM0 157.8h513v26.3H0zM0 210.5h513v26.3H0zM0 263.1h513v26.3H0zM0 315.7h513V342H0z\"/><\/g><path fill=\"#2E52B2\" d=\"M0 0h256.5v184.1H0z\"/><g fill=\"#FFF\"><path d=\"m47.8 138.9-4-12.8-4.4 12.8H26.2l10.7 7.7-4 12.8 10.9-7.9 10.6 7.9-4.1-12.8 10.9-7.7zM104.1 138.9l-4.1-12.8-4.2 12.8H82.6l10.7 7.7-4 12.8 10.7-7.9 10.8 7.9-4-12.8 10.7-7.7zM160.6 138.9l-4.3-12.8-4 12.8h-13.5l11 7.7-4.2 12.8 10.7-7.9 11 7.9-4.2-12.8 10.7-7.7zM216.8 138.9l-4-12.8-4.2 12.8h-13.3l10.8 7.7-4 12.8 10.7-7.9 10.8 7.9-4.3-12.8 11-7.7zM100 75.3l-4.2 12.8H82.6L93.3 96l-4 12.6 10.7-7.8 10.8 7.8-4-12.6 10.7-7.9h-13.4zM43.8 75.3l-4.4 12.8H26.2L36.9 96l-4 12.6 10.9-7.8 10.6 7.8L50.3 96l10.9-7.9H47.8zM156.3 75.3l-4 12.8h-13.5l11 7.9-4.2 12.6 10.7-7.8 11 7.8-4.2-12.6 10.7-7.9h-13.2zM212.8 75.3l-4.2 12.8h-13.3l10.8 7.9-4 12.6 10.7-7.8 10.8 7.8-4.3-12.6 11-7.9h-13.5zM43.8 24.7l-4.4 12.6H26.2l10.7 7.9-4 12.7L43.8 50l10.6 7.9-4.1-12.7 10.9-7.9H47.8zM100 24.7l-4.2 12.6H82.6l10.7 7.9-4 12.7L100 50l10.8 7.9-4-12.7 10.7-7.9h-13.4zM156.3 24.7l-4 12.6h-13.5l11 7.9-4.2 12.7 10.7-7.9 11 7.9-4.2-12.7 10.7-7.9h-13.2zM212.8 24.7l-4.2 12.6h-13.3l10.8 7.9-4 12.7 10.7-7.9 10.8 7.9-4.3-12.7 11-7.9h-13.5z\"/><\/g>"],"ar":["0 85.333 512 341.333","<path fill=\"#055e1c\" d=\"M0 85.333h512v341.333H0z\"/><g fill=\"#FFF\"><path d=\"M183.548 289.386c0 12.295 9.731 22.261 21.736 22.261h65.208c0 10.244 8.11 18.551 18.114 18.551h21.736c10.004 0 18.114-8.306 18.114-18.551v-22.261H183.548zM330.264 181.791v51.942c0 8.183-6.5 14.84-14.491 14.84v22.261c19.976 0 36.226-16.643 36.226-37.101v-51.942h-21.735zM174.491 233.734c0 8.183-6.5 14.84-14.491 14.84v22.261c19.976 0 36.226-16.643 36.226-37.101v-51.942H174.49v51.942z\"/><path d=\"M297.661 181.788h21.736v51.942h-21.736zM265.057 211.473c0 2.046-1.625 3.71-3.623 3.71-1.998 0-3.623-1.664-3.623-3.71v-29.682h-21.736v29.682c0 2.046-1.625 3.71-3.623 3.71s-3.623-1.664-3.623-3.71v-29.682h-21.736v29.682c0 14.32 11.376 25.971 25.358 25.971 5.385 0 10.38-1.733 14.491-4.677 4.11 2.944 9.106 4.677 14.491 4.677 1.084 0 2.15-.078 3.2-.215-1.54 6.499-7.255 11.345-14.068 11.345v22.261c19.976 0 36.226-16.643 36.226-37.101v-51.943h-21.736l.002 29.682z\"/><path d=\"M207.093 248.57h32.601v22.261h-32.601z\"/><\/g>"],"tr":["0 0 513 342","<path fill=\"#E30A17\" d=\"M0 0h513v342H0z\"/><path fill=\"#FFF\" d=\"M259.7 118.6c-13.1-9.5-29-14.6-45.3-14.5-40.8 0-73.8 30.8-73.8 68.9s33.1 68.9 73.8 68.9c17.1 0 32.9-5.4 45.3-14.5-30 38.6-85.7 45.6-124.3 15.5s-45.6-85.7-15.5-124.3 85.7-45.6 124.3-15.5c5.8 4.5 11 9.8 15.5 15.5zm39.9 65.8-18.1 21.9 1.2-28.4-26.4-10.4 27.3-7.6 1.8-28.3 15.6 23.7 27.5-7.1-17.5 22 15.3 23.9-26.7-9.7z\"/>"],"ru":["0 85.333 512 341.333","<path fill=\"#FFF\" d=\"M0 85.33v341.332h512V85.33z\"/><path fill=\"#0052B4\" d=\"M0 85.333h512V426.67H0z\"/><path fill=\"#FFF\" d=\"M0 85.333h512v113.775H0z\"/><path fill=\"#D80027\" d=\"M0 312.884h512v113.775H0z\"/>"],"zh":["0 0 513 342","<path fill=\"#D80027\" d=\"M0 0h513v342H0z\"/><g fill=\"#FFDA44\"><path d=\"m226.8 239.2-9.7-15.6-17.9 4.4 11.9-14.1-9.7-15.6 17.1 6.9 11.8-14.1-1.3 18.4 17.1 6.9-17.9 4.4zM290.6 82l-10.1 15.4 11.6 14.3-17.7-4.8-10.1 15.5-1-18.4-17.7-4.8 17.2-6.6-1-18.4 11.6 14.3zM236.2 25.4l-2 18.3 16.8 7.6-18 3.8-2 18.3-9.2-16-17.9 3.8 12.3-13.7-9.2-15.9 16.8 7.5zM292.8 161.8l-14.9 10.9 5.8 17.5-14.9-10.8-14.9 11 5.6-17.6-14.9-10.7 18.4-.1 5.6-17.6 5.8 17.5zM115 46.3l17.3 53.5h56.2l-45.4 32.9 17.3 53.5-45.4-33-45.5 33 17.4-53.5-45.5-32.9h56.3z\"/><\/g>"]};
  var N = { fa: "فارسی", en: "English", ar: "العربية", tr: "Türkçe", ru: "Русский", zh: "中文" };
  function flag(k) { var f = F[k]; return f ? '<svg class="fl" viewBox="' + f[0] + '" preserveAspectRatio="xMidYMid slice" aria-hidden="true">' + f[1] + "</svg>" : ""; }
  function langs() {
    var s = d.querySelector(".sidenav .lang-sw"); if (!s || d.querySelector(".op-lgb")) return; var l = [].slice.call(s.querySelectorAll("a[lang]")), on = l.filter(function (a) { return a.classList.contains("on"); })[0] || l[0]; if (!on) return;
    var w = d.createElement("div"), b = d.createElement("button"), m = d.createElement("div"); w.className = "op-lgb"; b.type = "button"; b.setAttribute("aria-haspopup", "menu"); m.className = "op-lgl"; m.setAttribute("role", "menu"); m.hidden = true;
    b.innerHTML = flag(on.lang) + "<span></span><code>" + on.lang.toUpperCase() + '</code><svg class="cv" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.200" stroke-linecap="round" stroke-linejoin="round"><path d="m7 14 5-5 5 5"/></svg>'; b.querySelector("span").textContent = N[on.lang] || on.title;
    l.forEach(function (a) { var x = d.createElement("div"); x.dataset.l = a.lang; x.tabIndex = 0; x.setAttribute("role", "menuitem"); x.onclick = function () { location.href = a.getAttribute("href"); }; x.onkeydown = function (e) { if (e.key === "Enter") x.onclick(); }; if (a === on) x.className = "on"; x.innerHTML = flag(a.lang) + "<span></span><code>" + a.lang.toUpperCase() + "</code>"; x.querySelector("span").textContent = N[a.lang] || a.title; m.appendChild(x); });
    function shut() { m.hidden = true; b.classList.remove("on"); } b.onclick = function (e) { e.stopPropagation(); m.hidden = !m.hidden; b.classList.toggle("on", !m.hidden); };
    d.addEventListener("click", function (e) { if (!w.contains(e.target)) shut(); }); d.addEventListener("keydown", function (e) { if (e.key === "Escape") shut(); });
    w.appendChild(m); w.appendChild(b); s.parentNode.insertBefore(w, s);
  }
  function run() {
    plain(d.querySelectorAll(".op-tag,.tabs a,.iv-flow b,.check,.section-head h2,.card h2,.card h3,.btn,.wrap>h2,.lock-card :is(h2,p,span)"));
    var f = d.querySelector(".op-sys-foot"); if (f) { var c = function () { plain(f.querySelectorAll("span")); }; c(); new MutationObserver(c).observe(f, { childList: true, subtree: true }); }
    langs();
    var p = d.querySelector(".page-h"), a = d.querySelector(".sidenav nav a.active");
    if (p && !p.querySelector(".op-pi")) { var s = a && a.querySelector("svg"), i = d.createElement("span"); i.className = "op-pi"; if (s) i.appendChild(s.cloneNode(true)); else i.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="4" width="16" height="16" rx="4"/><path d="M8 9h8M8 13h5"/></svg>'; p.insertBefore(i, p.firstChild); }
    if (a) { var n = a.parentElement, top = a.offsetTop - n.offsetTop - n.clientHeight / 2; if (top > 0) n.scrollTop = top; }
  }
  if (d.readyState === "loading") d.addEventListener("DOMContentLoaded", run); else run();
})(document);
'''

# (file, text that must be there once, new text). A change is skipped when its new text is already there.
WEB_EDITS = [
    ("core/master.php", "function overal_panel_url() { return overal_conf('base_url') . 'panel/'; }", WEB_MASTER_PHP.strip()),
    ("core/master.php", "    return overal_conf('base_url') . 'panel/login.php?k=' . $token;", "    return overal_panel_page('login.php?k=' . $token, (int)$tenantId);"),
    ("core/master.php", "    return overal_panel_url();\n}", "    return overal_panel_url((int)($t['id'] ?? 0));\n}"),
    ("settings/ov_admin2.php", "function ov_webpanel_url() { return overal_conf('base_url') . 'panel/'; }", "function ov_webpanel_url() { return overal_panel_url(OVERAL_TENANT_ID); }"),
    ("settings/ov_admin2.php", "function ov_webpanel_app_url() { return overal_conf('base_url') . 'panel/tg.php?t=' . OVERAL_TENANT_ID; }", "function ov_webpanel_app_url() { return overal_panel_page('tg.php?t=' . OVERAL_TENANT_ID, OVERAL_TENANT_ID); }"),
    ("bot.php", "// Overal: web panel — opens as a mini app (https) or with a one-time login link\n", "// Over-Panel: web panel address, username and password\nrequire_once __DIR__ . '/settings/op_webaccess.php';\nop_web_handle();\n\n// Overal: web panel — opens as a mini app (https) or with a one-time login link\n"),
    ("panel/includ/psession.php", "if (session_status() !== PHP_SESSION_ACTIVE) {\n", """require_once __DIR__ . '/../../core/master.php';
// Over-Panel: the panel answers only on the bot's own random address (/<code>/panel/...), everything else is 404
$__cookiePath = '/overal-bot/panel/';
if (PHP_SAPI !== 'cli' && function_exists('overal_panel_private') && overal_panel_private() && basename($_SERVER['SCRIPT_FILENAME'] ?? '') !== 'backupnutif.php') {
    $__uri = (string)($_SERVER['REQUEST_URI'] ?? '');
    $__code = preg_match('#^/([a-z0-9]{14})(?=/|$)#', $__uri, $__m) ? $__m[1] : '';
    $__own = $__code !== '' ? overal_panel_code_tenant($__code) : 0;
    if (!$__own) { http_response_code(404); header('Content-Type: text/plain'); header('Cache-Control: no-store'); exit("404 Not Found\\n"); }
    if (strpos($__uri, '/' . $__code . '/panel/') !== 0) { header('Cache-Control: no-store'); header('Location: /' . $__code . '/panel/'); exit; }
    define('OV_PANEL_TENANT', $__own);
    $__cookiePath = '/' . $__code . '/';
}
if (session_status() !== PHP_SESSION_ACTIVE) {
"""),
    ("panel/includ/psession.php", "        'path'     => '/overal-bot/panel/',", "        'path'     => $__cookiePath,"),
    ("panel/includ/db.php", "    $__tid = (int)($_SESSION['ovt'] ?? 0);\n", "    $__tid = (int)($_SESSION['ovt'] ?? 0);\n    if (defined('OV_PANEL_TENANT') && $__tid !== OV_PANEL_TENANT) $__tid = 0;   // this address belongs to another bot\n"),
    ("panel/login.php", "        if ($t && hash_equals(", "        if ($t && defined('OV_PANEL_TENANT') && (int)$t['id'] !== OV_PANEL_TENANT) $t = null;\n        if ($t && hash_equals("),
    ("panel/login.php", "if (!empty($_SESSION['ovt']) && defined('OVERAL_TENANT_ID')) {", "// ?re=1: the address was opened again, so ask for the password again\nif (!isset($_GET['re']) && !empty($_SESSION['ovt']) && defined('OVERAL_TENANT_ID')) {"),
    ("panel/login.php", '<form method="post" class="card login-card" autocomplete="on">', '<form method="post" action="login.php" class="card login-card" autocomplete="on" onsubmit="try{sessionStorage.setItem(\'opTab\',\'1\')}catch(e){}">'),
    ("panel/login.php", """    <p class="muted small" style="line-height:2">یا داخل ربات خود دستور <b dir="ltr" style="color:var(--text)">/panel</b> را بفرستید تا لینک ورود مستقیم دریافت کنید.</p>""", """    <p class="muted small" style="line-height:2">رمز را فراموش کرده‌اید؟ داخل ربات خود دستور <b dir="ltr" style="color:var(--text)">/panel</b> را بفرستید.</p>"""),
    ("panel/login.php", "?>\n<!doctype html>\n", "// Over-Panel: the page itself (the old one below stays as a fallback)\nif (is_file(__DIR__ . '/op_login_view.php')) { require __DIR__ . '/op_login_view.php'; exit; }\n?>\n<!doctype html>\n"),
    ("panel/tg.php", "if (j.ok) location.replace('index.php');", "if (j.ok) { try { sessionStorage.setItem('opTab', '1'); } catch (e) {} location.replace('index.php'); }"),
    ("panel/includ/ui.php", "<script>window.CSRF=<?= json_encode(csrf_token()) ?>;", "<script>try{if(!sessionStorage.getItem('opTab')){document.documentElement.style.display='none';location.replace('login.php?re=1')}}catch(e){}</script>\n<script>window.CSRF=<?= json_encode(csrf_token()) ?>;"),
    ("panel/includ/app_ui.php", """<link rel="icon" type="image/png" href="../assets/brand/favicon.png">
<?= ov_theme_head() ?>
""", """<link rel="icon" type="image/png" href="../assets/brand/favicon.png">
<script>try{if(!sessionStorage.getItem('opTab')){document.documentElement.style.display='none';location.replace('login.php?re=1')}}catch(e){}</script>
<?= ov_theme_head() ?>
"""),
    ("panel/settings.php", """        if (strlen($new) < 8) throw new RuntimeException('رمز جدید باید حداقل ۸ کاراکتر باشد.');
        if ($new !== ($_POST['confirm'] ?? '')) throw new RuntimeException('تکرار رمز جدید یکسان نیست.');
        overal_q("UPDATE tenants SET panel_pass_enc=? WHERE id=?", 'si', overal_encrypt($new), OVERAL_TENANT_ID);
        tenant_log(OVERAL_TENANT_ID, 'panel_pass', 'changed by owner');
        flash('ok', 'رمز عبور پنل تغییر کرد.');""", """        $newUser = strtolower(trim((string)($_POST['username'] ?? $user)));
        if ($newUser !== $user && ($e = overal_panel_user_error($newUser, OVERAL_TENANT_ID)) !== '') throw new RuntimeException($e);
        if ($new !== '') {
            if (($e = overal_panel_pass_error($new)) !== '') throw new RuntimeException($e);
            if ($new !== ($_POST['confirm'] ?? '')) throw new RuntimeException('تکرار رمز جدید یکسان نیست.');
            overal_q("UPDATE tenants SET panel_pass_enc=? WHERE id=?", 'si', overal_encrypt($new), OVERAL_TENANT_ID);
        }
        if ($newUser !== $user) overal_q("UPDATE tenants SET panel_user=? WHERE id=?", 'si', $newUser, OVERAL_TENANT_ID);
        tenant_log(OVERAL_TENANT_ID, 'panel_pass', 'login changed by owner');
        flash('ok', $new !== '' ? ($newUser !== $user ? 'نام کاربری و رمز پنل تغییر کرد.' : 'رمز عبور پنل تغییر کرد.') : ($newUser !== $user ? 'نام کاربری پنل تغییر کرد.' : 'چیزی تغییر نکرد.'));"""),
    ("panel/settings.php", "<h2>تغییر رمز پنل</h2>", "<h2>نام کاربری و رمز پنل</h2>"),
    ("panel/settings.php", """      <label class="full">نام کاربری<input value="<?= h($user) ?>" disabled dir="ltr"></label>""", """      <label class="full">نام کاربری<input name="username" value="<?= h($user) ?>" required pattern="[a-z0-9_]{3,32}" title="۳ تا ۳۲ حرف انگلیسی کوچک، عدد یا _" dir="ltr" autocomplete="username"></label>"""),
    ("panel/settings.php", """<input name="new" type="password" required minlength="8\"""", """<input name="new" type="password" minlength="8" placeholder="خالی = بدون تغییر\""""),
    ("panel/settings.php", """<input name="confirm" type="password" required minlength="8\"""", """<input name="confirm" type="password" minlength="8\""""),
    ("panel/settings.php", """<button class="btn primary full">تغییر رمز</button>""", """<button class="btn primary full">ذخیره</button>"""),
    ("panel/includ/ui.php", """<link rel="stylesheet" href="assets/panel.css?v=<?= (int)@filemtime(__DIR__ . '/../assets/panel.css') ?>">
""", """<link rel="stylesheet" href="assets/panel.css?v=<?= (int)@filemtime(__DIR__ . '/../assets/panel.css') ?>">
<link rel="stylesheet" href="assets/op_base.css?v=<?= (int)@filemtime(__DIR__ . '/../assets/op_base.css') ?>">
<link rel="stylesheet" href="assets/op_look.css?v=<?= (int)@filemtime(__DIR__ . '/../assets/op_look.css') ?>">
<script src="assets/op_look.js?v=<?= (int)@filemtime(__DIR__ . '/../assets/op_look.js') ?>"></script>
"""),
    ("panel/includ/app_ui.php", """<link rel="stylesheet" href="assets/panel.css?v=<?= (int)@filemtime(__DIR__ . '/../assets/panel.css') ?>">
""", """<link rel="stylesheet" href="assets/panel.css?v=<?= (int)@filemtime(__DIR__ . '/../assets/panel.css') ?>">
<link rel="stylesheet" href="assets/op_base.css?v=<?= (int)@filemtime(__DIR__ . '/../assets/op_base.css') ?>">
<link rel="stylesheet" href="assets/op_look.css?v=<?= (int)@filemtime(__DIR__ . '/../assets/op_look.css') ?>">
<script src="assets/op_look.js?v=<?= (int)@filemtime(__DIR__ . '/../assets/op_look.js') ?>"></script>
"""),
    # offset is a reserved word since MariaDB 10.6: the page did not open there
    ("panel/broadcast.php", '$queue = q("SELECT id, type, offset, state, text FROM send_list ORDER BY id");', '$queue = q("SELECT id, type, `offset`, state, text FROM send_list ORDER BY id");'),
]

# payments: the module core/op_pay.php and the places of the bot that use it. Each change stands alone; one that does not fit this bot is left out.
PAY_PHP = r'''<?php
/**
 * Payment gateways of the bot in one place: starting a payment, checking it, prices and live state.
 * A payment is cancelled only when the gateway itself says it was not paid. When the gateway cannot be reached the
 * payment stays open and is asked again: by the customer's page, and by the every-minute job of the bot.
 */
const OP_GATES = [
    'zarinpal' => ['زرین‌پال', 'payment.zarinpal.com'], 'nextpay' => ['نکست‌پی', 'nextpay.org'], 'zibal' => ['زیبال', 'gateway.zibal.ir'],
    'aqaye' => ['آقای پرداخت', 'panel.aqayepardakht.ir'], 'vandar' => ['وندار', 'ipg.vandar.io'], 'paystar' => ['پی‌استار', 'core.paystar.ir'],
    'bitpay' => ['بیت‌پی', 'bitpay.ir'], 'nowpayment' => ['NowPayments', 'api.nowpayments.io'], 'plisio' => ['Plisio', 'api.plisio.net'],
    'tonpays' => ['تون‌پیز', 'api.tonpays.org'], 'pm' => ['پرفکت مانی', 'perfectmoney.com'], 'weswap' => ['درگاه ارزی ریالی', 'changeto.technology'],
];
/** Services that closed for good or are down until further notice, shown to the owner next to the gateway. */
const OP_GATES_NOTE = ['pm' => 'پرفکت مانی از فوریه ۲۰۲۵ تعطیل شده است', 'plisio' => 'Plisio از نوامبر ۲۰۲۶ بعد از هک از دسترس خارج است'];

/** One request to a gateway; asked again when the connection itself fails. [http code, decoded answer or null, raw, error] */
function op_pay_http($url, $post = null, $headers = [], $timeout = 25)
{
    if (is_array($post)) { $post = json_encode($post, JSON_UNESCAPED_UNICODE); $headers[] = 'Content-Type: application/json'; $headers[] = 'Accept: application/json'; }
    for ($i = 0; $i < 3; $i++) {
        [$code, $body, , $err] = gw_http($url, $post, $headers, $timeout);
        if ($code && $code < 500) break;
        if (stripos($err, 'resolve') !== false) break;
        if ($i < 2) usleep(700000);
    }
    $j = json_decode($body, true);
    return [$code, is_array($j) ? $j : null, trim($body), $err];
}
/** Why a gateway did not answer properly, in words for the owner. */
function op_pay_why($code, $err)
{
    if (stripos($err, 'resolve') !== false) return 'آدرس سایت درگاه پیدا نشد؛ احتمالاً تعطیل شده است';
    if (!$code) return stripos($err, 'time') !== false ? 'درگاه به موقع جواب نداد' : 'ارتباط با درگاه برقرار نشد';
    if ($code === 403 || $code === 451) return 'درگاه آی‌پی این سرور را قبول نمی‌کند (' . $code . ')؛ آی‌پی سرور را در پنل درگاه ثبت کنید';
    if ($code === 401) return 'کلید درگاه اشتباه است (401)';
    if ($code >= 500) return 'خود درگاه فعلاً خطا می‌دهد (' . $code . ')';
    return 'کد ' . $code;
}
function op_pay_file($name) { return (defined('OVERAL_DATA') ? OVERAL_DATA : overal_conf('data_dir')) . '/' . $name; }
/** Read and change a small json file without two requests writing over each other. */
function op_pay_store($name, callable $fn)
{
    $h = @fopen(op_pay_file($name), 'c+'); if (!$h) return null;
    flock($h, LOCK_EX);
    $d = json_decode((string)stream_get_contents($h), true); $d = is_array($d) ? $d : [];
    $r = $fn($d);
    ftruncate($h, 0); rewind($h); fwrite($h, json_encode($d)); fflush($h); flock($h, LOCK_UN); fclose($h);
    return $r;
}
/** Tell the owner in Telegram that a gateway has a problem (once an hour for each gateway). */
function op_pay_alert($gate, $why)
{
    global $admin;
    $say = op_pay_store('op_pay_alerts.json', function (&$d) use ($gate) { if (($d[$gate] ?? 0) > time() - 3600) return false; $d[$gate] = time(); return true; });
    if ($say && !empty($admin) && function_exists('sendMessage')) sendMessage('⚠️ درگاه ' . (OP_GATES[$gate][0] ?? $gate) . " کار نکرد:\n" . $why, null, null, $admin);
}

/* ------------------------------------------------------------------ start */

/** Sends the customer to the gateway named in the address. True when this request was answered here. */
function op_pay_start(array $pay, array $keys, $type)
{
    global $botUrl, $connection;
    $gate = ''; foreach (OP_GATES as $g => $x) if (isset($_GET[$g])) { $gate = $g; break; }
    if ($gate === '' || $gate === 'pm' || $gate === 'weswap') return false;
    $hash = (string)$pay['hash_id']; $toman = (int)$pay['price']; $rial = $toman * 10; $type = $type ?: 'خرید اکانت';
    $k = function ($n) use ($keys) { return trim((string)($keys[$n] ?? '')); };
    $back = $botUrl . "pay/back.php?$gate&hash_id=$hash";
    $id = ''; $to = ''; $say = '';
    if ($toman <= 0) { showForm('مبلغ این پرداخت درست نیست؛ از داخل ربات دوباره شروع کنید.'); return true; }
    if ($gate === 'tonpays') {
        [$to, $why, $busy] = op_tp_open($pay, $back, $botUrl . 'pay/back.php?tonpays&ipn=1') + [2 => false];
        if ($to !== '') { header('Location: ' . $to); return true; }
        op_pay_alert($gate, $why);
        showForm($toman < OP_TP_MIN || $toman > OP_TP_MAX ? 'این درگاه برای مبلغ ' . number_format(OP_TP_MIN) . ' تا ' . number_format(OP_TP_MAX) . ' تومان است؛ روش دیگری را انتخاب کنید.' : ($busy ? 'ظرفیت این درگاه همین حالا پر است. یک دقیقه بعد دوباره دکمه پرداخت را بزنید یا روش دیگری را انتخاب کنید.' : 'اتصال به درگاه تون‌پیز ناموفق بود. مبلغی از حساب شما کم نشده است؛ درگاه دیگری را انتخاب کنید یا کمی بعد دوباره امتحان کنید.'));
        return true;
    }
    switch ($gate) {
        case 'zarinpal':
            [$code, $r, , $err] = op_pay_http('https://payment.zarinpal.com/pg/v4/payment/request.json', ['merchant_id' => $k('zarinpal'), 'amount' => $rial, 'callback_url' => $back, 'description' => $type, 'metadata' => ['order_id' => $hash]]);
            if ((int)($r['data']['code'] ?? 0) === 100) { $id = $r['data']['authority'] ?? ''; $to = 'https://payment.zarinpal.com/pg/StartPay/' . $id; }
            elseif (isset($r['errors']['code'])) $say = 'کد ' . (int)$r['errors']['code'] . ' ' . (string)($r['errors']['message'] ?? '');
            break;
        case 'nextpay':
            [$code, $r, , $err] = op_pay_http('https://nextpay.org/nx/gateway/token', http_build_query(['api_key' => $k('nextpay'), 'amount' => $toman, 'order_id' => $pay['id'], 'currency' => 'IRT', 'callback_uri' => $back]));
            if ((string)($r['code'] ?? '') === '-1') { $id = $r['trans_id'] ?? ''; $to = 'https://nextpay.org/nx/gateway/payment/' . $id; }
            elseif (isset($r['code'])) $say = 'کد ' . $r['code'];
            break;
        case 'zibal':
            [$code, $r, , $err] = op_pay_http('https://gateway.zibal.ir/v1/request', ['merchant' => $k('zibal'), 'amount' => $rial, 'callbackUrl' => $back, 'orderId' => $hash, 'description' => $type]);
            if ((int)($r['result'] ?? 0) === 100) { $id = $r['trackId'] ?? ''; $to = 'https://gateway.zibal.ir/start/' . $id; }
            elseif (isset($r['result'])) $say = 'کد ' . $r['result'] . ' ' . (string)($r['message'] ?? '');
            break;
        case 'aqaye':
            [$code, $r, , $err] = op_pay_http('https://panel.aqayepardakht.ir/api/v2/create', ['pin' => $k('aqayepardakht'), 'amount' => $toman, 'callback' => $back, 'invoice_id' => $hash, 'description' => $type]);
            if (($r['status'] ?? '') === 'success') { $id = $r['transid'] ?? ''; $to = 'https://panel.aqayepardakht.ir/startpay/' . $id; }
            elseif (isset($r['code'])) $say = 'کد ' . $r['code'];
            break;
        case 'vandar':
            [$code, $r, , $err] = op_pay_http('https://ipg.vandar.io/api/v3/send', ['api_key' => $k('vandar'), 'amount' => $rial, 'callback_url' => $back, 'factorNumber' => $hash]);
            if ((int)($r['status'] ?? 0) === 1) { $id = $r['token'] ?? ''; $to = 'https://ipg.vandar.io/v3/' . $id; }
            elseif (!empty($r['errors'])) $say = implode(' ', array_map('strval', array_filter((array)$r['errors'], 'is_scalar')));
            break;
        case 'paystar':
            $sign = hash_hmac('sha512', $rial . '#' . $hash . '#' . $back, $k('paystarKey'));
            [$code, $r, , $err] = op_pay_http('https://core.paystar.ir/api/pardakht/create', ['amount' => $rial, 'order_id' => $hash, 'callback' => $back, 'sign' => $sign, 'callback_method' => 1], ['Authorization: Bearer ' . $k('paystarId')]);
            if ((int)($r['status'] ?? 0) === 1 && !empty($r['data']['token'])) { $id = $r['data']['ref_num'] ?? $r['data']['token']; $to = 'https://core.paystar.ir/api/pardakht/payment?token=' . urlencode($r['data']['token']); }
            elseif (isset($r['status'])) $say = 'کد ' . $r['status'] . ' ' . (string)($r['message'] ?? '');
            break;
        case 'bitpay':
            [$code, $r, $raw, $err] = op_pay_http('https://bitpay.ir/payment/gateway-send', http_build_query(['api' => $k('bitpay'), 'amount' => $rial, 'redirect' => $back, 'factorId' => $hash, 'description' => $type]));
            if (ctype_digit($raw) && (int)$raw > 0) { $id = $raw; $to = 'https://bitpay.ir/payment/gateway-' . $raw . '-get'; }
            elseif (preg_match('/^-?\d+$/', $raw)) $say = 'کد ' . $raw;
            break;
        case 'nowpayment':
        case 'plisio':
            $usd = (float)(op_rates_now()['usd'] ?? 0);
            if ($usd <= 0) { op_pay_alert($gate, 'قیمت تتر از هیچ منبعی دریافت نشد؛ در پنل ربات، بخش درگاه‌ها، قیمت را دستی وارد کنید.'); showForm('قیمت لحظه‌ای ارز در دسترس نیست؛ چند دقیقه دیگر دوباره امتحان کنید.'); return true; }
            if ($gate === 'nowpayment') {
                [$code, $r, , $err] = op_pay_http('https://api.nowpayments.io/v1/invoice', ['price_amount' => round($toman / $usd, 2), 'price_currency' => 'usd', 'order_id' => $hash, 'order_description' => $type,
                    'ipn_callback_url' => $botUrl . 'pay/back.php?nowpayment&ipn=1', 'success_url' => $back, 'cancel_url' => $back . '&back=1', 'is_fee_paid_by_user' => true], ['x-api-key: ' . $k('nowpayment')]);
                if (!empty($r['invoice_url'])) { $id = $r['id'] ?? ''; $to = $r['invoice_url']; }
                elseif (!empty($r['message'])) $say = (string)$r['message'];
            } else {
                $q = ['api_key' => $k('plisio'), 'order_number' => $hash, 'order_name' => $type, 'source_currency' => 'USD', 'source_amount' => round($toman / $usd, 2), 'callback_url' => $back . '&json=true', 'success_invoice_url' => $back];
                if ($k('plisioCur') !== '') $q['currency'] = $k('plisioCur');
                [$code, $r, , $err] = op_pay_http('https://api.plisio.net/api/v1/invoices/new?' . http_build_query($q));
                if (($r['status'] ?? '') === 'success' && !empty($r['data']['invoice_url'])) { $id = $r['data']['txn_id'] ?? ''; $to = $r['data']['invoice_url']; }
                elseif (!empty($r['data']['message'])) $say = (string)$r['data']['message'];
            }
            break;
    }
    $id = (string)$id;
    if ($id === '' || $to === '') {
        $why = $say !== '' ? trim($say) : op_pay_why($code, $err);
        if ($say !== '' && in_array($code, [401, 403], true)) $why .= ' (' . $code . ')';
        op_pay_alert($gate, $why);
        showForm('اتصال به درگاه ' . OP_GATES[$gate][0] . ' ناموفق بود. مبلغی از حساب شما کم نشده است؛ درگاه دیگری را انتخاب کنید یا کمی بعد دوباره امتحان کنید.');
        return true;
    }
    $st = $connection->prepare('UPDATE `pays` SET `payid` = ? WHERE `hash_id` = ?'); $st->bind_param('ss', $id, $hash); $st->execute(); $st->close();
    op_pay_store('op_pay_open.json', function (&$d) use ($hash, $gate) { $d[$hash] = ['g' => $gate, 't' => time(), 'n' => 0]; if (count($d) > 500) $d = array_slice($d, -400, null, true); });
    header('Location: ' . $to);
    return true;
}

/* ------------------------------------------------------------------ check */

/**
 * Asks the gateway about a payment. 'ok' paid, 'no' not paid, 'wait' seen but not confirmed yet, 'less' too little, 'unsure' no usable answer.
 * $in: what the gateway sent back with the customer (empty when the bot asks by itself).
 */
function op_pay_verify($gate, array $pay, array $keys, array $in = [])
{
    $k = function ($n) use ($keys) { return trim((string)($keys[$n] ?? '')); };
    $id = (string)$pay['payid']; $toman = (int)$pay['price']; $rial = $toman * 10;
    if ($id === '' && $gate !== 'nowpayment') return ['no', ''];
    switch ($gate) {
        case 'zarinpal':
            [$code, $r, , $err] = op_pay_http('https://payment.zarinpal.com/pg/v4/payment/verify.json', ['merchant_id' => $k('zarinpal'), 'authority' => $id, 'amount' => $rial]);
            $c = (int)($r['data']['code'] ?? 0);
            if ($c === 100 || $c === 101) return ['ok', ''];
            if ($c || isset($r['errors']['code'])) return ['no', 'کد ' . ($c ?: (int)$r['errors']['code'])];
            break;
        case 'nextpay':
            [$code, $r, , $err] = op_pay_http('https://nextpay.org/nx/gateway/verify', http_build_query(['api_key' => $k('nextpay'), 'amount' => $toman, 'currency' => 'IRT', 'trans_id' => $id]));
            if (isset($r['code'])) return (string)$r['code'] === '0' ? ['ok', ''] : ['no', 'کد ' . $r['code']];
            break;
        case 'zibal':
            [$code, $r, , $err] = op_pay_http('https://gateway.zibal.ir/v1/verify', ['merchant' => $k('zibal'), 'trackId' => (int)$id]);
            if (isset($r['result'])) return in_array((int)$r['result'], [100, 201], true) && (int)($r['amount'] ?? $rial) === $rial ? ['ok', ''] : ['no', 'کد ' . $r['result']];
            break;
        case 'aqaye':
            [$code, $r, , $err] = op_pay_http('https://panel.aqayepardakht.ir/api/v2/verify', ['pin' => $k('aqayepardakht'), 'amount' => $toman, 'transid' => $id]);
            if (isset($r['status'])) return $r['status'] === 'success' && in_array((string)($r['code'] ?? ''), ['1', '2'], true) ? ['ok', ''] : ['no', 'کد ' . ($r['code'] ?? '')];
            break;
        case 'vandar':
            [$code, $r, , $err] = op_pay_http('https://ipg.vandar.io/api/v3/verify', ['api_key' => $k('vandar'), 'token' => $id]);
            if (isset($r['status'])) return (int)$r['status'] === 1 && (int)($r['amount'] ?? $rial) === $rial ? ['ok', ''] : ['no', ''];
            break;
        case 'paystar':
            $ref = (string)($in['ref_num'] ?? '');
            $sign = hash_hmac('sha512', $rial . '#' . $ref . '#' . ($in['card_number'] ?? '') . '#' . ($in['tracking_code'] ?? ''), $k('paystarKey'));
            [$code, $r, , $err] = op_pay_http('https://core.paystar.ir/api/pardakht/verify', ['ref_num' => $ref, 'amount' => $rial, 'sign' => $sign], ['Authorization: Bearer ' . $k('paystarId')]);
            if (isset($r['status'])) return (int)$r['status'] === 1 ? ['ok', ''] : ['no', 'کد ' . $r['status']];
            break;
        case 'bitpay':
            [$code, $r, , $err] = op_pay_http('https://bitpay.ir/payment/gateway-result-second', http_build_query(['api' => $k('bitpay'), 'trans_id' => (string)($in['trans_id'] ?? ''), 'id_get' => $id, 'json' => 1]));
            if (isset($r['status'])) return (int)$r['status'] === 1 && (int)($r['amount'] ?? $rial) >= $rial ? ['ok', ''] : ['no', 'کد ' . $r['status']];
            break;
        case 'plisio':
            [$code, $r, , $err] = op_pay_http('https://api.plisio.net/api/v1/operations/' . rawurlencode($id) . '?api_key=' . rawurlencode($k('plisio')));
            $s = (string)($r['data']['status'] ?? '');
            if ($s !== '') return in_array($s, ['completed', 'mismatch'], true) ? ['ok', ''] : (in_array($s, ['new', 'pending', 'pending internal'], true) ? ['wait', ''] : ['no', $s]);
            break;
        case 'nowpayment':
            $np = preg_replace('/\D/', '', (string)($in['payment_id'] ?? $in['NP_id'] ?? ''));
            if ($np === '') return ['wait', ''];
            [$code, $r, , $err] = op_pay_http('https://api.nowpayments.io/v1/payment/' . $np, null, ['x-api-key: ' . $k('nowpayment')]);
            $s = (string)($r['payment_status'] ?? '');
            if ($s !== '') {
                if ((string)($r['order_id'] ?? '') !== (string)$pay['hash_id'] && (string)($r['invoice_id'] ?? '') !== $id) return ['no', 'این پرداخت مال فاکتور دیگری است'];
                if (in_array($s, ['finished', 'confirmed', 'sending'], true)) return ['ok', ''];
                if ($s === 'partially_paid') return ['less', ''];
                return in_array($s, ['waiting', 'confirming'], true) ? ['wait', ''] : ['no', $s];
            }
            break;
    }
    return ['unsure', op_pay_why($code, $err)];
}
/** The payment row, whatever its state is. */
function op_pay_row($hash)
{
    global $connection;
    $st = $connection->prepare('SELECT * FROM `pays` WHERE `hash_id` = ?'); $st->bind_param('s', $hash); $st->execute();
    $p = $st->get_result()->fetch_assoc(); $st->close(); return $p;
}
function op_pay_state($id, $new, $from)
{
    global $connection;
    $st = $connection->prepare('UPDATE `pays` SET `state` = ? WHERE `id` = ? AND `state` = ?'); $st->bind_param('sis', $new, $id, $from); $st->execute();
    $n = $st->affected_rows; $st->close(); return $n;
}
/** The customer (or the gateway itself) comes back from the payment. True when this request was answered here. */
function op_pay_back()
{
    global $paymentKeys;
    if (isset($_GET['ovint'])) return false;
    $gate = ''; foreach (OP_GATES as $g => $x) if (isset($_GET[$g])) { $gate = $g; break; }
    if ($gate === '' || $gate === 'pm' || $gate === 'weswap') return false;
    $title = 'درگاه ' . OP_GATES[$gate][0]; $in = $_POST + $_GET; $ipn = isset($_GET['ipn']); $hash = (string)($_GET['hash_id'] ?? '');
    if ($gate === 'tonpays') { op_tp_back($ipn, $hash); return true; }
    if ($gate === 'nowpayment') {
        if ($ipn) { $b = json_decode((string)file_get_contents('php://input'), true); if (is_array($b)) $in = $b + $in; $hash = (string)($in['order_id'] ?? ''); }
        elseif ($hash === '' && !empty($in['NP_id'])) {   // links made before this version carry only the payment number
            [, $r] = op_pay_http('https://api.nowpayments.io/v1/payment/' . preg_replace('/\D/', '', (string)$in['NP_id']), null, ['x-api-key: ' . trim((string)($paymentKeys['nowpayment'] ?? ''))]);
            $hash = (string)($r['order_id'] ?? '');
        }
    }
    if ($gate === 'paystar' && $hash === '') $hash = (string)($in['order_id'] ?? '');
    $pay = $hash !== '' ? op_pay_row($hash) : null;
    if (!$pay) { if ($ipn) { echo 'unknown'; return true; } showForm('کد پرداخت یافت نشد', 'خطا!'); return true; }
    if (in_array($pay['state'], ['paid', 'approved', 'paid_with_wallet'], true)) { if ($ipn) echo 'done'; else showForm('این پرداخت قبلاً تأیید شده و سفارش شما در ربات فرستاده شده است.', $title, true); return true; }
    if (!in_array($pay['state'], ['pending', 'send', 'canceled'], true)) { if ($ipn) echo 'closed'; else showForm('این پرداخت دیگر باز نیست؛ اگر مبلغی کم شده به پشتیبانی پیام بدهید.', $title); return true; }

    // what came back must belong to this payment, and the customer may simply have pressed «cancel»
    $id = (string)$pay['payid']; $left = false;
    if ($gate === 'zarinpal') $left = ($in['Status'] ?? '') !== 'OK' || (string)($in['Authority'] ?? '') !== $id;
    elseif ($gate === 'zibal') $left = (string)($in['success'] ?? '') !== '1' || (string)($in['trackId'] ?? '') !== $id;
    elseif ($gate === 'aqaye') $left = (string)($in['status'] ?? '') !== '1' || (string)($in['transid'] ?? '') !== $id;
    elseif ($gate === 'nextpay') $left = (string)($in['trans_id'] ?? '') !== $id;
    elseif ($gate === 'vandar') $left = ($in['payment_status'] ?? '') !== 'OK' || (string)($in['token'] ?? '') !== $id;
    elseif ($gate === 'paystar') $left = (string)($in['status'] ?? '') !== '1' || (string)($in['order_id'] ?? '') !== $hash;
    elseif ($gate === 'bitpay') $left = empty($in['trans_id']) || (string)($in['id_get'] ?? '') !== $id;
    elseif ($gate === 'nowpayment') $left = isset($_GET['back']);
    [$s, $why] = $left ? ['no', ''] : op_pay_verify($gate, $pay, $paymentKeys, $in);
    if ($s === 'ok') {
        if ($pay['state'] === 'canceled') op_pay_state($pay['id'], 'pending', 'canceled');
        op_pay_store('op_pay_open.json', function (&$d) use ($hash) { unset($d[$hash]); });
        doAction($pay['id'], $gate);
        return true;
    }
    if ($s === 'no' && $gate !== 'nowpayment') op_pay_state($pay['id'], 'canceled', 'pending');
    if ($s === 'less') op_pay_state($pay['id'], 'low_payment', 'pending');
    if ($s === 'unsure') op_pay_alert($gate, 'جواب تأیید پرداخت نیامد: ' . $why . "\nپرداخت باز مانده و خودکار دوباره بررسی می‌شود.");
    if ($ipn || isset($_GET['json'])) { echo $s; return true; }
    if ($s === 'wait') { header('Refresh: 30'); showForm('پرداخت شما در حال تأیید در شبکه است. این صفحه خودش به‌روز می‌شود و سفارش بعد از تأیید در ربات فرستاده می‌شود؛ می‌توانید صفحه را ببندید.', $title, true); }
    elseif ($s === 'unsure') { header('Refresh: 15'); showForm('درگاه هنوز نتیجه پرداخت را نفرستاده است. این صفحه چند ثانیه دیگر دوباره بررسی می‌کند. اگر مبلغی کم شده، سفارش شما ثبت می‌شود یا مبلغ برمی‌گردد.', $title, true); }
    elseif ($s === 'less') showForm('مبلغ واریزی کمتر از فاکتور بود؛ لطفاً به پشتیبانی پیام بدهید.', $title);
    else showForm('پرداخت انجام نشد' . ($why !== '' ? ' (' . htmlspecialchars($why) . ')' : '') . '. اگر مبلغی از حساب شما کم شده، تا ۷۲ ساعت به‌صورت خودکار برمی‌گردد.', $title);
    return true;
}
/** Every minute: payments whose customer closed the page before coming back to the bot. */
function op_pay_cron()
{
    global $paymentKeys;
    op_gate_scan();
    try { op_tp_cron(); } catch (Throwable $e) { error_log('tonpays: ' . $e->getMessage()); }
    $due = op_pay_store('op_pay_open.json', function (&$d) {
        $o = []; $now = time(); $at = [180, 420, 900, 1800, 3300];
        foreach ($d as $h => $x) {
            if (!empty($x['ok'])) {   // paid for certain, only the delivery is missing: every 10 minutes for a day
                if ($now - ($x['t'] ?? 0) > 86400) unset($d[$h]); elseif ($now - ($x['r'] ?? 0) >= 600) { $d[$h]['r'] = $now; $o[$h] = $x['g'] ?? ''; }
                continue;
            }
            $n = (int)($x['n'] ?? 0);
            if (!isset($at[$n]) || !in_array($x['g'] ?? '', ['zarinpal', 'nextpay', 'zibal', 'aqaye', 'vandar', 'plisio'], true)) { if ($now - ($x['t'] ?? 0) > 3600) unset($d[$h]); continue; }
            if ($now - $x['t'] >= $at[$n]) { $d[$h]['n'] = $n + 1; $o[$h] = $x['g']; if (count($o) >= 8) break; }
        }
        return $o;
    }) ?: [];
    foreach ($due as $hash => $gate) {
        $pay = op_pay_row((string)$hash);
        if (!$pay || $pay['state'] !== 'pending') { op_pay_store('op_pay_open.json', function (&$d) use ($hash) { unset($d[$hash]); }); continue; }
        $was = op_pay_store('op_pay_open.json', function (&$d) use ($hash) { return !empty($d[$hash]['ok']); });
        [$s] = $was ? ['ok'] : op_pay_verify($gate, $pay, $paymentKeys);
        if ($s !== 'ok') continue;
        // the gateway has confirmed it: remembered until the bot has really delivered
        op_pay_store('op_pay_open.json', function (&$d) use ($hash) { if (isset($d[$hash])) { $d[$hash]['ok'] = 1; $d[$hash]['r'] = time(); } });
        if (ov_complete_pay((string)$hash, $gate)) op_pay_store('op_pay_open.json', function (&$d) use ($hash) { unset($d[$hash]); });
        else error_log("payment $hash: confirmed by $gate, but the bot could not open its own address to finish it; it tries again");
    }
}

/* ------------------------------------------------------------------ TonPays (card to card, API v2, amounts in rial) */

/**
 * The customer pays by card on the page of TonPays and somebody there looks at the receipt, so the answer can come hours later.
 * That is why every invoice is kept in its own list until it is settled: it does not depend on the customer coming back, on the
 * payment row staying where it is, or on another gateway being tried for the same order in between.
 * An invoice counts as paid only when TonPays itself says so to a question asked from here.
 */
const OP_TP = 'https://api.tonpays.org/api/v2/invoices/';
const OP_TP_MIN = 10000;
const OP_TP_MAX = 10000000;
const OP_TP_SAY = [
    'invalid_api_key' => 'کلید API تون‌پیز اشتباه است', 'not_authenticated' => 'کلید API تون‌پیز اشتباه است', 'merchant_not_approved' => 'فروشگاه شما در تون‌پیز هنوز تأیید نشده است',
    'merchant_suspended' => 'فروشگاه شما در تون‌پیز معلق شده است', 'merchant_inactive' => 'فروشگاه شما در تون‌پیز غیرفعال است', 'account_banned' => 'حساب شما در تون‌پیز مسدود شده است',
    'amount_below_minimum' => 'مبلغ از حداقل تون‌پیز کمتر است', 'amount_above_maximum' => 'مبلغ از سقف تون‌پیز بیشتر است', 'invoice_creation_disabled' => 'ساخت فاکتور در تون‌پیز فعلاً بسته است',
    'payable_amount_unavailable' => 'تون‌پیز برای این مبلغ فعلاً کارت آزاد ندارد', 'payment_card_unavailable' => 'تون‌پیز فعلاً کارت آزاد ندارد', 'throttled' => 'تعداد درخواست‌ها به تون‌پیز زیاد شده است',
    'validation_failed' => 'تون‌پیز اطلاعات فاکتور را قبول نکرد',
];
const OP_TP_BUSY = ['payable_amount_unavailable', 'payment_card_unavailable', 'throttled', 'invoice_creation_disabled'];

function op_tp_why($code, $r, $err)
{
    $c = (string)($r['code'] ?? '');
    return OP_TP_SAY[$c] ?? ($c !== '' ? 'تون‌پیز قبول نکرد (' . preg_replace('/[^\w-]/', '', $c) . ')' : op_pay_why($code, $err));
}
function op_tp_key() { global $paymentKeys; $k = $paymentKeys; if (!isset($k['tonpays']) && function_exists('ov_json_setting')) $k = ov_json_setting('PAYMENT_KEYS'); return trim((string)($k['tonpays'] ?? '')); }
function op_tp_ask($id, $timeout = 15) { return op_pay_http(OP_TP . rawurlencode($id) . '/', null, ['X-API-Key: ' . op_tp_key(), 'Accept: application/json'], $timeout); }
/** The invoice of an answer, or null. */
function op_tp_inv($r) { $d = $r['data'] ?? null; return ($r['success'] ?? null) === true && is_array($d) && preg_match('/^[A-Za-z0-9_-]{1,128}$/', (string)($d['invoice_id'] ?? '')) ? $d : null; }
/** Only pages of TonPays itself are ever opened for the customer. */
function op_tp_link(array $d, $only = '')
{
    foreach (['web_invoice_url' => '~^https://pay\.tonpays\.org/[^\s"\'<>]+$~', 'bot_invoice_url' => '~^https://t\.me/TonPaysInvoiceApp\?[^\s"\'<>]+$~i'] as $k => $re) if (($only === '' || $only === $k) && preg_match($re, (string)($d[$k] ?? ''))) return $d[$k];
    return '';
}
function op_tp_list(callable $fn) { return op_pay_store('op_tonpays.json', $fn); }
function op_tp_set($id, array $v) { op_tp_list(function (&$d) use ($id, $v) { if (!isset($d[$id])) return; $d[$id] = $v + $d[$id]; if (!empty($d[$id]['done'])) $d[$id]['row'] = ['user_id' => $d[$id]['row']['user_id'] ?? '']; }); }
/** Is the price of this order one that TonPays takes? */
function op_tp_fits($hash) { $p = op_pay_row((string)$hash); return $p && (int)$p['price'] >= OP_TP_MIN && (int)$p['price'] <= OP_TP_MAX; }

function op_tp_url($u) { return preg_match('~^https://(?:[a-z0-9-]+\.)*tonpays\.org/[^\s"\'<>]*$~i', (string)$u) ? (string)$u : ''; }
/** The page where the customer gets money back; empty while there is none to return. */
function op_tp_refund(array $d) { return op_tp_url($d['web_refund_url'] ?? ''); }
/** Large amounts ask the customer for his identity first; after too many wrong answers that invoice can never be paid. */
function op_tp_blocked(array $d) { return ($d['status'] ?? '') === 'pending' && ($d['verification']['status'] ?? '') === 'blocked'; }

/** One order gets one invoice: two presses at the same moment wait for each other. */
function op_tp_lock($hash) { $h = @fopen(op_pay_file('op_tp' . (crc32($hash) % 8) . '.lock'), 'c'); if ($h) flock($h, LOCK_EX); return $h; }
/** May the card be asked for, to show it in the bot itself («درگاه اختصاصی», approved by TonPays for each shop)? After a no it is tried again ten minutes later. */
function op_tp_own($no = false)
{
    $k = substr(md5(op_tp_key()), 0, 8);
    return op_pay_store('op_tp_own.json', function (&$d) use ($no, $k) { if ($no) $d = ['k' => $k, 'no' => time()]; return ($d['k'] ?? '') !== $k || ($d['no'] ?? 0) < time() - 600; });
}
/** [address of the payment page, what went wrong, only busy for a moment, number of the invoice, the invoice when it is new]. $chat: the customer pays in the chat of the bot. */
function op_tp_open(array $pay, $back, $ipn, $chat = false)
{
    $toman = (int)$pay['price']; $hash = (string)$pay['hash_id']; $lock = op_tp_lock($hash);
    if ($toman < OP_TP_MIN || $toman > OP_TP_MAX) return ['', 'مبلغ باید بین ' . number_format(OP_TP_MIN) . ' و ' . number_format(OP_TP_MAX) . ' تومان باشد'];
    // the button pressed twice opens the same invoice again: two cards for one order would end in two transfers
    $old = op_tp_list(function (&$d) use ($hash) { $o = null; foreach ($d as $i => $x) if (($x['h'] ?? '') === $hash && empty($x['done']) && $x['t'] > time() - 172800) $o = ['i' => (string)$i] + $x; return $o; });
    if ($old) {
        [$code, $r, , $err] = op_tp_ask($old['i']); $d = op_tp_inv($r);
        if ($d && $d['status'] === 'approved') return [$back, '', false, $old['i'], null];
        if ($d && !op_tp_blocked($d) && ($d['status'] !== 'pending' || (int)$old['p'] === $toman) && in_array($d['status'], ['pending', 'processing', 'need_action_less', 'need_action_more'], true)) return [op_tp_link($d) ?: $old['u'], '', false, $old['i'], null];
        if (!$d && $code !== 404 && $old['t'] > time() - 3000) return [$old['u'], '', false, $old['i'], null];
    }
    $oid = 'OP' . strtoupper(bin2hex(random_bytes(8)));
    $q = ['order_id' => $oid, 'amount' => $toman * 10, 'payer' => (string)$pay['user_id'], 'callback_url' => $ipn, 'return_url' => $back, 'expiration_minutes' => 60];
    $own = $chat && op_tp_own(); if ($own) $q += ['mode' => 'custom', 'source' => 'telegram'];
    [$code, $r, , $err] = op_pay_http(OP_TP, $q, ['X-API-Key: ' . op_tp_key()]);
    if ($own && in_array($r['code'] ?? '', ['custom_gateway_not_approved', 'custom_gateway_required'], true)) { op_tp_own(true); $own = false; unset($q['mode'], $q['source']); [$code, $r, , $err] = op_pay_http(OP_TP, $q, ['X-API-Key: ' . op_tp_key()]); }
    $d = op_tp_inv($r);
    // the answer was lost on the way: the invoice may exist, so it is looked up by our own number instead of making a second one
    if (!$d && (!$code || $code >= 500 || ($r['code'] ?? '') === 'order_id_already_used')) { [$c2, $r2] = op_tp_ask($oid); if ($d = op_tp_inv($r2)) $r = $r2; }
    if (!$d) return ['', op_tp_why($code, $r, $err), in_array($r['code'] ?? '', OP_TP_BUSY, true)];
    $to = op_tp_link($d);
    if ((string)($d['order_id'] ?? '') !== $oid || ($d['currency'] ?? '') !== 'IRR' || (int)($d['amount'] ?? 0) !== $toman * 10 || $to === '') return ['', 'جواب تون‌پیز با این سفارش جور نبود'];
    $id = (string)$d['invoice_id'];
    $kept = op_tp_list(function (&$l) use ($id, $oid, $hash, $toman, $to, $pay, $own) {
        foreach ($l as $i => $x) if ($x['t'] < time() - 1209600) unset($l[$i]);
        if (count($l) > 3000) $l = array_slice($l, -2500, null, true);
        $l[$id] = ['h' => $hash, 'o' => $oid, 'p' => $toman, 'u' => $to, 't' => time(), 'n' => time() + 60, 'row' => $pay] + ($own ? ['c' => 1] : []); return true;
    });
    if (!$kept) return ['', 'پرونده‌ی فاکتور روی سرور ذخیره نشد (فضای دیسک یا دسترسی پوشه را ببینید)'];
    return [$to, '', false, $id, $d];
}
/** Asks TonPays about one invoice: ['ok'|'wait'|'less'|'more'|'no'|'blocked'|'unsure'|'odd', reason, invoice]. */
function op_tp_look($id, array $x, $timeout = 15)
{
    [$code, $r, , $err] = op_tp_ask($id, $timeout); $d = op_tp_inv($r);
    if (!$d) return ['unsure', op_tp_why($code, $r, $err), []];
    $rial = (int)$x['p'] * 10; $s = (string)($d['status'] ?? '');
    if ((string)$d['invoice_id'] !== (string)$id || (string)($d['order_id'] ?? '') !== $x['o'] || ($d['currency'] ?? '') !== 'IRR' || (int)($d['amount'] ?? 0) !== $rial) return ['odd', 'مشخصات فاکتور با سفارش یکی نیست', $d];
    if ($s === 'approved') return ['ok', '', $d];   // final at TonPays, also when somebody there confirmed it by hand
    if (op_tp_blocked($d)) return ['blocked', '', $d];
    $m = ['pending' => 'wait', 'processing' => 'wait', 'need_action_less' => 'less', 'need_action_more' => 'more', 'rejected' => 'no', 'cancelled' => 'no', 'expired' => 'no'];
    return [$m[$s] ?? 'wait', $s === 'rejected' ? trim((string)($d['rejection']['user_message'] ?? '')) : '', $d];
}
/** The order of a paid invoice, ready to be delivered; null when there is nothing left to do. */
function op_tp_ready($id, array $x)
{
    global $connection;
    // the page of the customer, the message of TonPays and the every-minute job can get here together: only one of them is the first
    $first = op_tp_list(function (&$d) use ($id) { if (!isset($d[$id])) return true; $f = empty($d[$id]['ok']); $d[$id]['ok'] = 1; return $f; });
    if ($first && !empty($x['b'])) { op_tp_show($id, $x, op_tp_view($id, $x, 'ok', '', [])); if (function_exists('ov_q')) ov_q("UPDATE users SET step='none' WHERE userid=? AND step=?", 'ss', (string)($x['row']['user_id'] ?? ''), 'ovTpR_' . $id); }
    $p = op_pay_row($x['h']);
    if (!$p && is_array($x['row'] ?? null)) {   // the bot removes an unpaid order when the customer starts a new one, but this one has been paid for
        $row = $x['row']; unset($row['id']); $row['state'] = 'pending'; $row['price'] = (int)$x['p']; $c = array_keys($row); $v = array_values(array_map(function ($a) { return $a === null ? null : (string)$a; }, $row));
        $st = $connection->prepare('INSERT INTO `pays` (`' . implode('`,`', $c) . '`) VALUES (' . implode(',', array_fill(0, count($c), '?')) . ')'); $st->bind_param(str_repeat('s', count($v)), ...$v); $st->execute(); $st->close();
        $p = op_pay_row($x['h']);
    }
    if (!$p) { op_tp_tell($id, $x, 'سفارش این پرداخت در ربات پیدا نشد؛ دستی بررسی کنید.'); return null; }
    if (in_array($p['state'], ['paid', 'approved', 'paid_with_wallet'], true)) {
        if ($first) op_tp_tell($id, $x, 'این سفارش قبلاً با روش دیگری هم پرداخت و تحویل شده بود؛ مشتری دو بار پول داده است.');
        op_tp_set($id, ['done' => 1]); return null;
    }
    if ((int)$p['price'] > $x['p'] + max(2000, $x['p'] * .02)) { op_tp_tell($id, $x, 'مبلغ سفارش بعد از ساخت فاکتور بیشتر شده بود (' . number_format((int)$p['price']) . ' تومان)؛ خودکار تحویل نشد.'); return null; }
    $st = $connection->prepare("UPDATE `pays` SET `price` = ?, `state` = 'pending' WHERE `id` = ? AND `state` NOT IN ('paid','approved','paid_with_wallet')"); $n = (int)$x['p']; $st->bind_param('ii', $n, $p['id']); $st->execute(); $st->close();
    return op_pay_row($x['h']);
}
/** To the owner, once for each invoice. */
function op_tp_tell($id, array $x, $why)
{
    global $admin;
    op_tp_set($id, ['done' => 1]);
    if (!empty($x['done']) || empty($admin) || !function_exists('sendMessage')) return;
    sendMessage("⚠️ پرداخت تون‌پیز نیاز به بررسی دارد\n\n" . $why . "\n\nشماره فاکتور تون‌پیز: " . $id . "\nمبلغ: " . number_format((int)$x['p']) . " تومان\nآیدی مشتری: " . ($x['row']['user_id'] ?? '') . "\nکد سفارش: " . $x['h'], null, null, $admin);
}
/** Notes the state the customer knows about; false when it is not a new one. */
function op_tp_mark($id, $s, array $d)
{
    $st = (string)($d['status'] ?? ''); $v = (string)($d['verification']['status'] ?? '');
    $now = $st . ($s === 'less' ? ':' . (int)($d['remaining_amount'] ?? 0) : '') . ($s === 'blocked' ? ':blocked' : ($st === 'pending' && $v === 'verified' ? ':verified' : ''));
    return op_tp_list(function (&$l) use ($id, $now) { if (!isset($l[$id]) || ($l[$id]['s'] ?? '') === $now) return false; $l[$id]['s'] = $now; return true; });
}
/** What the customer has to do, sent to him once for each change. */
function op_tp_news($id, array $x, $s, $why, array $d)
{
    $st = (string)($d['status'] ?? ''); $sum = number_format(abs((int)($d['remaining_amount'] ?? 0)) / 10);
    if (!op_tp_mark($id, $s, $d)) return;
    if (!empty($x['b'])) { op_tp_show($id, $x, op_tp_view($id, $x, $s, $why, $d), in_array($s, ['less', 'more', 'blocked'], true) || $st === 'rejected' || $st === 'pending'); return; }
    $uid = $x['row']['user_id'] ?? ''; if (!$uid || !function_exists('sendMessage')) return;
    $rf = op_tp_refund($d); $pay = ['text' => '💳 صفحه پرداخت', 'url' => op_tp_link($d) ?: $x['u']];
    $k = function (...$b) { return $b ? json_encode(['inline_keyboard' => array_map(function ($c) { return [$c]; }, $b)], JSON_UNESCAPED_UNICODE) : null; };
    if ($s === 'less') sendMessage("⚠️ مبلغی که واریز کردید $sum تومان کمتر از فاکتور است.\nباقی‌مانده را به همان کارت واریز کنید و رسیدش را در صفحه پرداخت بفرستید تا سفارش شما انجام شود." . ($rf ? "\nاگر منصرف شده‌اید، پولتان را پس بگیرید." : ''), $rf ? $k($pay, ['text' => '↩️ انصراف و برگشت پول', 'url' => $rf]) : $k($pay), null, $uid);
    elseif ($s === 'more') sendMessage("⚠️ $sum تومان بیشتر از فاکتور واریز کرده‌اید.\nشماره کارت خودتان را برای برگشت مبلغ اضافه ثبت کنید؛ بعد از آن سفارش شما انجام می‌شود.", $k($rf ? ['text' => '↩️ ثبت کارت و برگشت مبلغ اضافه', 'url' => $rf] : $pay), null, $uid);
    elseif ($s === 'blocked') sendMessage("❌ احراز هویت این پرداخت انجام نشد و این فاکتور دیگر قابل پرداخت نیست.\nاز داخل ربات دوباره پرداخت را شروع کنید یا روش دیگری را انتخاب کنید.", null, null, $uid);
    elseif ($st === 'rejected') sendMessage('❌ پرداخت شما تأیید نشد' . ($why !== '' ? ":\n" . $why : '.'), $rf ? $k(['text' => '↩️ برگشت پول', 'url' => $rf]) : null, null, $uid);
}
/** Customer back from the payment page, or the message TonPays sends by itself. */
function op_tp_back($ipn, $hash)
{
    global $paymentKeys;
    if ($ipn) {
        $raw = (string)file_get_contents('php://input', false, null, 0, 65536); $sec = trim((string)($paymentKeys['tonpaysSign'] ?? '')); $b = json_decode($raw, true); $id = is_array($b) ? (string)($b['invoice_id'] ?? '') : '';
        if ($sec !== '') {
            $h = (string)($_SERVER['HTTP_X_TONPAYS_SIGNATURE'] ?? ''); $good = false;
            if (preg_match('/(?:^|,)\s*t=(\d{1,12})/', $h, $m) && abs(time() - (int)$m[1]) <= 300 && preg_match_all('/v1=([0-9a-fA-F]{64})/', $h, $v)) foreach ($v[1] as $g) if (hash_equals(hash_hmac('sha256', $m[1] . '.' . $raw, $sec), strtolower($g))) $good = true;
            if (!$good) { http_response_code(401); echo 'bad signature'; if (isset(op_tp_list(function (&$d) { return $d; })[$id])) op_pay_alert('tonpays', "امضای پیام تون‌پیز با «کلید امضای Callback» جور نیست؛ آن را دوباره از پنل تون‌پیز کپی کنید.\nپرداخت‌ها همچنان با استعلام تأیید می‌شوند."); return; }
        }
        $x = $id !== '' ? (op_tp_list(function (&$d) use ($id) { return $d[$id] ?? null; }) ?: null) : null;
        echo $x ? 'ok' : 'unknown';
        if (!$x || !empty($x['done'])) return;
        if (function_exists('fastcgi_finish_request')) fastcgi_finish_request();   // it wants its answer at once, the order can take a few seconds
        ignore_user_abort(true); [$s, $why, $d] = op_tp_look($id, $x);
        if ($s === 'ok') { if ($p = op_tp_ready($id, $x)) { op_tp_set($id, ['done' => 1]); doAction($p['id'], 'tonpays'); } }
        elseif ($s === 'odd') op_tp_tell($id, $x, $why); elseif ($d) op_tp_news($id, $x, $s, $why, $d);
        return;
    }
    $title = 'درگاه تون‌پیز'; $all = op_tp_list(function (&$d) use ($hash) { return array_filter($d, function ($x) use ($hash) { return ($x['h'] ?? '') === $hash; }); }) ?: [];
    $p = $hash !== '' ? op_pay_row($hash) : null;
    if ($p && in_array($p['state'], ['paid', 'approved', 'paid_with_wallet'], true)) { showForm('این پرداخت تأیید شده و سفارش شما در ربات فرستاده شده است.', $title, true); return; }
    if (!$all) { showForm('کد پرداخت یافت نشد', 'خطا!'); return; }
    $id = (string)array_key_last($all); $x = $all[$id]; [$s, $why, $d] = op_tp_look($id, $x); $to = htmlspecialchars(op_tp_link($d) ?: $x['u']); $link = '<br><br><a href="' . $to . '">بازگشت به صفحه پرداخت</a>'; $rf = op_tp_refund($d); $rfl = $rf ? '<br><br><a href="' . htmlspecialchars($rf) . '">' : ''; $toman = number_format(abs((int)($d['remaining_amount'] ?? 0)) / 10);
    if ($s === 'ok') { if ($p = op_tp_ready($id, $x)) { op_tp_set($id, ['done' => 1]); doAction($p['id'], 'tonpays'); } else showForm('پرداخت شما ثبت شده است؛ اگر سفارش را نگرفتید به پشتیبانی پیام بدهید.', $title, true); return; }
    if ($s === 'odd') { op_tp_tell($id, $x, $why); showForm('پرداخت شما نیاز به بررسی دارد؛ لطفاً به پشتیبانی پیام بدهید.', $title); return; }
    if ($s === 'no') { showForm(($d['status'] ?? '') === 'rejected' ? 'پرداخت تأیید نشد' . ($why !== '' ? ': ' . htmlspecialchars($why) : '.') . ($rf ? $rfl . 'برگشت پول</a>' : '') : 'مهلت این فاکتور تمام شده یا لغو شده است. اگر واریز کرده‌اید، نتیجه خودکار بررسی می‌شود؛ وگرنه از داخل ربات دوباره پرداخت کنید.', $title); return; }
    if ($s === 'blocked') { showForm('احراز هویت این پرداخت انجام نشد و این فاکتور دیگر قابل پرداخت نیست. از داخل ربات دوباره پرداخت کنید یا روش دیگری را انتخاب کنید.', $title); return; }
    header('Refresh: 20');
    if ($s === 'less') showForm('مبلغ واریزی ' . $toman . ' تومان کمتر از فاکتور است؛ باقی‌مانده را به همان کارت واریز کنید و رسیدش را در صفحه پرداخت بفرستید.' . $link . ($rf ? $rfl . 'انصراف و برگشت پول</a>' : ''), $title, true);
    elseif ($s === 'more') showForm($toman . ' تومان بیشتر از فاکتور واریز شده است؛ شماره کارت خودتان را برای برگشت آن ثبت کنید تا سفارش انجام شود.' . ($rf ? $rfl . 'ثبت کارت</a>' : $link), $title, true);
    elseif (($d['status'] ?? '') === 'processing') showForm('رسید شما رسید و در حال بررسی است. بعد از تأیید، سفارش در ربات فرستاده می‌شود؛ می‌توانید این صفحه را ببندید.', $title, true);
    elseif ($s === 'unsure') showForm('تون‌پیز هنوز جواب نداده است. این صفحه خودش دوباره بررسی می‌کند؛ می‌توانید آن را ببندید.', $title, true);
    else showForm('هنوز پرداختی برای این فاکتور ثبت نشده است. اگر واریز کرده‌اید چند دقیقه صبر کنید یا رسید را در صفحه پرداخت بفرستید.' . $link, $title, true);
}
/** Every minute: invoices whose turn has come. Often in the first minutes, rarely after a day, two weeks at most. */
function op_tp_cron()
{
    if (op_tp_key() === '') return;
    $due = op_tp_list(function (&$d) {
        $o = []; $now = time();
        foreach ($d as $i => $x) {
            if (!empty($x['done']) || ($x['n'] ?? 0) > $now) continue;
            $a = $now - $x['t']; if ($a > 1209600) { unset($d[$i]); continue; }
            $d[$i]['n'] = $now + (!empty($x['ok']) ? 600 : ($a < 5400 ? 60 : ($a < 86400 ? 600 : ($a < 259200 ? 3600 : 21600)))) - 5; $o[(string)$i] = $x; if (count($o) >= 12) break;
        }
        return $o;
    }) ?: [];
    foreach ($due as $id => $x) {
        $id = (string)$id; [$s, $why, $d] = !empty($x['ok']) ? ['ok', '', []] : op_tp_look($id, $x, 8);
        if ($s === 'unsure' && !$d) break;   // not reachable now, the rest would only wait as well
        if ($s === 'odd') { op_tp_tell($id, $x, $why); continue; }
        if ($s !== 'ok') { op_tp_news($id, $x, $s, $why, $d); if ($s === 'no' && ($d['status'] ?? '') === 'rejected') op_tp_set($id, ['done' => 1]); continue; }
        op_tp_finish($id, $x);
    }
}
/** Delivers the order of a paid invoice from inside the bot or the every-minute job. */
function op_tp_finish($id, array $x)
{
    if (!op_tp_ready($id, $x)) return;
    ov_complete_pay($x['h'], 'tonpays'); $p = op_pay_row($x['h']);
    if ($p && $p['state'] === 'paid') op_tp_set($id, ['done' => 1]); else error_log("payment {$x['h']}: confirmed by tonpays, but the bot could not open its own address to finish it; it tries again");
}

/* ------------------------------------------------------------------ TonPays in the chat of the bot */
/*
 * With «درگاه اختصاصی» the card, the exact amount and the receipt stay in the bot; without it the same message carries the link of the payment page.
 * There is one message for each invoice. It always shows what is true now, so an old card number does not stay in the chat.
 */

/** Is this a customer writing to the bot? The mini app and the web pages need an address behind the button instead. */
function op_tp_chat() { $u = $GLOBALS['update'] ?? null; return is_object($u) && (isset($u->callback_query) || isset($u->message)) && !(function_exists('ov_mini_mode') && ov_mini_mode() !== ''); }
/** [text, rows of buttons] for the state op_tp_look found. */
function op_tp_view($id, array $x, $s, $why, array $d)
{
    $e = function ($v) { return htmlspecialchars((string)$v, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8'); };
    $b = function ($t, $a) use ($id) { return ['text' => $t, 'callback_data' => 'ovTp' . $a . '_' . $id]; };
    $url = function ($t, $u) { return $u !== '' ? [['text' => $t, 'url' => $u]] : []; };
    $sum = function ($r) { $r = abs((int)$r); return $r % 10 ? '<b>' . number_format($r) . ' ریال</b>' : '<b>' . number_format($r / 10) . ' تومان</b>  (' . number_format($r) . ' ریال)'; };
    $copy = function ($r) { $r = abs((int)$r); $o = []; if ($r % 10 === 0) $o[] = ['text' => '📋 کپی مبلغ به تومان', 'copy_text' => ['text' => (string)intdiv($r, 10)]]; $o[] = ['text' => '📋 کپی مبلغ به ریال', 'copy_text' => ['text' => (string)$r]]; return $o; };
    $st = (string)($d['status'] ?? ''); $rf = op_tp_refund($d); $own = !empty($x['c']); $again = [['text' => '🔁 شروع دوباره', 'callback_data' => 'ovTpPay' . $x['h']]];
    $check = $b('🔄 بررسی پرداخت', 'S'); $photo = $b('📸 ارسال رسید', 'R'); $page = $url('💳 صفحه پرداخت', op_tp_link($d) ?: (string)($x['u'] ?? ''));
    $c = is_array($d['card'] ?? null) ? $d['card'] : (is_array($x['card'] ?? null) ? $x['card'] : []); $num = preg_replace('/\D/', '', (string)($c['card_number'] ?? ''));
    $box = strlen($num) === 16 ? '<blockquote>🔰 <code>' . implode('-', str_split($num, 4)) . "</code>\n👤 " . $e($c['card_name'] ?? '') . (($c['bank_name'] ?? '') !== '' ? ' - بانک ' . $e(preg_replace('/^بانک\s+/u', '', (string)$c['bank_name'])) : '') . '</blockquote>' : '';
    $cc = [['text' => '💳 کپی شماره کارت', 'copy_text' => ['text' => $num]]];
    if ($s === 'ok') return ['✅ پرداخت شما تأیید شد.', []];
    if ($s === 'blocked') return ["❌ احراز هویت این پرداخت انجام نشد و این فاکتور دیگر قابل پرداخت نیست.\nدوباره شروع کنید یا روش دیگری را انتخاب کنید.", [$again]];
    if ($st === 'rejected') return ['❌ پرداخت شما تأیید نشد' . ($why !== '' ? ":\n" . $e($why) : '.'), [$url('↩️ برگشت پول', $rf), $again]];
    if ($st === 'cancelled') return ["✖️ این پرداخت لغو شد. به کارتی که گرفته بودید واریز نکنید.\n\nاگر قبل از لغو واریز کرده‌اید، رسید را در صفحه پرداخت بفرستید.", [$page]];
    if ($st === 'expired') return ["⌛️ مهلت این پرداخت تمام شد. دیگر به آن کارت واریز نکنید.\n\nاگر قبلاً واریز کرده‌اید، عکس رسید را بفرستید؛ وگرنه دوباره شروع کنید.", [$own ? [$photo] : $page, $again]];
    if ($st === 'processing') return ["🕓 رسید شما رسید و در حال بررسی است.\nنتیجه همین‌جا فرستاده می‌شود؛ لازم نیست کاری بکنید.", [[$check]]];
    if ($s === 'more') return ['⚠️ ' . $sum($d['remaining_amount'] ?? 0) . " بیشتر از فاکتور واریز کرده‌اید.\n\nشماره کارت خودتان را برای برگشت مبلغ اضافه ثبت کنید؛ بعد از آن سفارش شما انجام می‌شود.", [$rf !== '' ? $url('↩️ ثبت کارت و برگشت مبلغ اضافه', $rf) : $page, [$check]]];
    if ($s === 'less') {
        $r = $d['remaining_amount'] ?? 0; $here = $own && $box !== '';
        return ["⚠️ مبلغی که واریز کردید کمتر از فاکتور است.\n\n" . ($here ? $box . "\n\n" : '') . '💰 باقی‌مانده: ' . $sum($r) . "\nهمین باقی‌مانده را به همان کارت واریز کنید و " . ($here ? 'عکس رسیدش را همین‌جا بفرستید.' : 'رسیدش را در صفحه پرداخت بفرستید.') . ($rf !== '' ? "\n\nاگر منصرف شده‌اید، پولتان را پس بگیرید." : ''),
            array_merge($here ? [$cc, $copy($r), [$check, $photo]] : [$page, [$check]], [$url('↩️ انصراف و برگشت پول', $rf)])];
    }
    $v = op_tp_url($d['verification']['url'] ?? ''); $end = '';
    if (!empty($d['expires_at'])) try { $end = (new DateTime((string)$d['expires_at']))->setTimezone(new DateTimeZone('Asia/Tehran'))->format('H:i'); } catch (Throwable $t) {}
    $fee = (int)($d['payer_fee_amount'] ?? 0); $f = (int)($d['final_amount'] ?? 0); $stop = [$b('✖️ انصراف', 'X')];
    $money = ($fee > 0 ? '💰 مبلغ با کارمزد درگاه: ' : '💰 مبلغ: ') . $sum($f); $till = $end !== '' ? "\n⏳ مهلت پرداخت: تا ساعت $end" : '';
    if ($own && $v !== '' && ($d['verification']['status'] ?? '') === 'pending') return ["🪪 <b>احراز هویت پرداخت</b>\n\n$money$till\n\nبرای این مبلغ، درگاه تون‌پیز یک بار مشخصات صاحب کارت را می‌پرسد. در صفحه‌ی زیر انجامش بدهید؛ بعد شماره کارت مقصد همین‌جا نشان داده می‌شود.", [$url('🪪 صفحه احراز هویت', $v), [$b('✅ انجام دادم', 'S')], $stop]];
    if ($own && $box !== '') return ["💳 <b>پرداخت کارت به کارت</b>\n\n$box\n\n$money\n⚠️ <b>دقیقاً همین مبلغ</b> را واریز کنید تا خودکار تأیید شود.$till\n\n✅ <i>بعد از واریز، سفارش خودکار انجام می‌شود. اگر چند دقیقه خبری نشد، عکس رسید را همین‌جا بفرستید.</i>",
        [$cc, $copy($f), [$check, $photo], array_merge(!empty($d['can_change_card']) ? [$b('🔁 کارت دیگر', 'C')] : [], $stop)]];
    return ["💳 <b>پرداخت کارت به کارت</b>\n\n$money$till\n\nشماره کارت در صفحه‌ی پرداخت تون‌پیز نشان داده می‌شود. بعد از واریز، سفارش شما خودکار همین‌جا انجام می‌شود.",
        [$url('💳 پرداخت در تلگرام', op_tp_link($d, 'bot_invoice_url')), $url('🌐 پرداخت در مرورگر', op_tp_link($d, 'web_invoice_url')), [$check], $stop]];
}
/** Puts it into the message of this invoice, or into a new one at the bottom when the customer has to notice it. */
function op_tp_show($id, array $x, array $v, $new = false)
{
    $x = op_tp_list(function (&$d) use ($id) { return $d[$id] ?? null; }) ?: $x; $uid = $x['row']['user_id'] ?? ''; $m = (int)($x['m'] ?? 0); if (!$uid || !function_exists('bot')) return;
    $kb = json_encode(['inline_keyboard' => array_values(array_filter($v[1]))], JSON_UNESCAPED_UNICODE);
    if ($m && !$new) { $r = editText($m, $v[0], $kb, 'HTML', $uid); if (!empty($r->ok) || strpos((string)($r->description ?? ''), 'not modified') !== false) return; }
    $r = sendMessage($v[0], $kb, 'HTML', $uid); $n = (int)($r->result->message_id ?? 0);
    if ($n) { op_tp_set($id, ['m' => $n]); if ($m) delMessage($m, $uid); }
}
/** Asks TonPays, finishes a paid order, shows the rest. Returns the short answer for the button. */
function op_tp_turn($id, array $x, $d = null, $new = false)
{
    if ($d && !in_array($d['status'] ?? '', ['pending', 'processing', 'cancelled', 'expired'], true)) $d = null;
    if ($d) { $s = op_tp_blocked($d) ? 'blocked' : 'wait'; $why = ''; } else [$s, $why, $d] = op_tp_look($id, $x, 10);
    if ($s === 'unsure') return 'تون‌پیز الان جواب نمی‌دهد. پرداخت شما باز است و خودکار دوباره بررسی می‌شود.';
    if ($s === 'odd') { op_tp_tell($id, $x, $why); return 'این پرداخت نیاز به بررسی دارد؛ لطفاً به پشتیبانی پیام بدهید.'; }
    if ($s === 'ok') return 'ok';
    if (is_array($d['card'] ?? null)) op_tp_set($id, ['card' => array_intersect_key($d['card'], ['card_number' => 1, 'card_name' => 1, 'bank_name' => 1])]);
    op_tp_mark($id, $s, $d); op_tp_show($id, $x, op_tp_view($id, $x, $s, $why, $d), $new);
    if ($s === 'wait' && $d['status'] === 'pending') return !empty($x['c']) && ($d['verification']['status'] ?? '') === 'pending' ? 'احراز هویت هنوز انجام نشده است.' : 'هنوز واریزی ثبت نشده است. اگر واریز کرده‌اید چند دقیقه صبر کنید' . (!empty($x['c']) ? ' یا عکس رسید را همین‌جا بفرستید.' : ' یا رسید را در صفحه پرداخت بفرستید.');
    return $d['status'] === 'processing' ? 'رسید شما در حال بررسی است.' : '';
}
/** A photo of the customer as jpg, png or webp; '' when it could not be read. */
function op_tp_photo($file)
{
    global $botToken;
    $f = bot('getFile', ['file_id' => $file]); $path = !empty($f->ok) ? (string)($f->result->file_path ?? '') : ''; if ($path === '') return '';
    $ch = curl_init((defined('OVERAL_TG') ? OVERAL_TG : 'https://api.telegram.org') . '/file/bot' . $botToken . '/' . $path);
    curl_setopt_array($ch, [CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 40, CURLOPT_CONNECTTIMEOUT => 10]);
    if (function_exists('ov_tg_proxy') && ($px = ov_tg_proxy())) curl_setopt($ch, CURLOPT_PROXY, $px);
    $img = curl_exec($ch); $code = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE); curl_close($ch);
    return is_string($img) && $code === 200 ? $img : '';
}
/** Buttons and receipts of TonPays in the chat. True when this update was for it. */
function op_tp_bot($data, $step)
{
    global $update, $from_id, $message_id, $botUrl, $mainValues;
    $uid = (string)$from_id; $head = ['X-API-Key: ' . op_tp_key()];
    $mine = function ($id) use ($uid) { $x = op_tp_list(function (&$d) use ($id) { return $d[$id] ?? null; }); return is_array($x) && (string)($x['row']['user_id'] ?? '') === $uid ? $x : null; };
    $paid = function ($id, $x) { if (function_exists('fastcgi_finish_request')) fastcgi_finish_request(); ignore_user_abort(true); op_tp_finish($id, $x); };   // Telegram gets its answer first, making the service can take a while

    if (preg_match('/^ovTpPay([A-Za-z0-9]+)$/', $data, $m)) {
        $p = op_pay_row($m[1]);
        if (!$p || (string)$p['user_id'] !== $uid || $p['state'] !== 'pending') { alert($mainValues['link_has_expired'] ?? 'این لینک پرداخت منقضی شده است', true); return true; }
        if (!ov_gw_on('tonpays')) { alert('این درگاه فعلاً در دسترس نیست', true); return true; }
        alert('⏳ چند لحظه…');
        [$to, $why, $busy, $id, $d] = op_tp_open($p, $botUrl . 'pay/back.php?tonpays&hash_id=' . $m[1], $botUrl . 'pay/back.php?tonpays&ipn=1', true) + [2 => false, 3 => '', 4 => null];
        if ($to === '' || $id === '' || !($x = $mine($id))) {
            op_pay_alert('tonpays', $why); $n = (int)$p['price'];
            sendMessage($n < OP_TP_MIN || $n > OP_TP_MAX ? 'این درگاه برای مبلغ ' . number_format(OP_TP_MIN) . ' تا ' . number_format(OP_TP_MAX) . ' تومان است؛ روش دیگری را انتخاب کنید.' : ($busy ? 'ظرفیت این درگاه همین حالا پر است. یک دقیقه بعد دوباره بزنید یا روش دیگری را انتخاب کنید.' : 'این درگاه الان جواب نمی‌دهد. چند دقیقه بعد دوباره بزنید یا روش دیگری را انتخاب کنید.'), null, null);
            return true;
        }
        op_tp_set($id, ['b' => 1]); $x['b'] = 1; $r = op_tp_turn($id, $x, $d, true);
        if ($r === 'ok') { $paid($id, $x); return true; }
        if (!($mine($id)['m'] ?? 0)) { sendMessage($r !== '' ? $r : 'این درگاه الان جواب نمی‌دهد. چند دقیقه بعد دوباره بزنید.', null, null); return true; }
        if (!empty($x['c'])) setUser('ovTpR_' . $id);   // from now on a photo is the receipt
        // the list of payment ways goes away, but not the message of an earlier invoice: its receipt can still be sent
        if (!op_tp_list(function (&$d) use ($message_id) { foreach ($d as $o) if ((int)($o['m'] ?? 0) === (int)$message_id) return true; return false; })) delMessage();
        return true;
    }
    if (preg_match('/^ovTp([SBRCYX])_([A-Za-z0-9_-]+)$/', $data, $m)) {
        $id = $m[2]; $x = $mine($id);
        if (!$x) { alert($mainValues['link_has_expired'] ?? 'این لینک پرداخت منقضی شده است', true); return true; }
        if (!empty($x['done'])) { alert('این پرداخت بسته شده است.', true); return true; }
        $now = function () use ($id, $x, $paid) { $r = op_tp_turn($id, $x); if ($r === 'ok') { alert('✅ پرداخت تأیید شد'); $paid($id, $x); } else alert($r, $r !== ''); };
        if ($m[1] === 'S') {
            if (!op_tp_list(function (&$d) use ($id) { if (($d[$id]['q'] ?? 0) > time() - 4) return false; $d[$id]['q'] = time(); return true; })) { alert('چند ثانیه صبر کنید…'); return true; }
            $now();
        } elseif ($m[1] === 'B') { $r = op_tp_turn($id, $x); alert($r === 'ok' ? '✅ پرداخت تأیید شد' : ''); if ($r === 'ok') $paid($id, $x); }
        elseif ($m[1] === 'R') { setUser('ovTpR_' . $id); alert(''); sendMessage('📸 عکس رسید واریز را همین‌جا بفرستید.', null, null); }
        elseif ($m[1] === 'C') {
            alert('اگر به این کارت واریز کرده‌اید، کارت را عوض نکنید و عکس رسید را بفرستید.', true);
            editKeys(json_encode(['inline_keyboard' => [[['text' => '✅ واریز نکرده‌ام، کارت دیگر بده', 'callback_data' => 'ovTpY_' . $id]], [['text' => '🔙 برگشت', 'callback_data' => 'ovTpB_' . $id]]]], JSON_UNESCAPED_UNICODE));
        } elseif ($m[1] === 'Y') {
            [$code, $r] = op_pay_http(OP_TP . rawurlencode($id) . '/change-card/', ['reason' => 'transfer_failed'], $head, 15); $d = op_tp_inv($r); $e = (string)($r['code'] ?? '');
            if ($d) { op_tp_turn($id, $x, $d); alert('✅ کارت تازه آماده است'); return true; }
            [, , $n] = op_tp_look($id, $x, 10);   // the answer can get lost on the way although the card was changed
            if ($n && ($n['status'] ?? '') === 'pending' && ($n['card']['card_number'] ?? '') !== '' && $n['card']['card_number'] !== ($x['card']['card_number'] ?? '')) { op_tp_turn($id, $x, $n); alert('✅ کارت تازه آماده است'); return true; }
            if ($n && ($n['status'] ?? '') === 'pending') op_tp_turn($id, $x, $n);
            if ($n && ($n['status'] ?? '') !== 'pending') $now();
            else alert($e === 'card_change_too_soon' ? 'کارت تازه عوض شده است؛ ' . max(1, min(3600, (int)($r['data']['retry_after'] ?? 60))) . ' ثانیه دیگر دوباره بزنید.' : ($e === 'no_other_card_available' ? 'الان کارت دیگری آزاد نیست؛ چند دقیقه بعد دوباره بزنید.' : 'الان نشد؛ یک دقیقه بعد دوباره بزنید.'), true);
        } else {
            [$code, $r] = op_pay_http(OP_TP . rawurlencode($id) . '/cancel/', '', $head, 15); $d = op_tp_inv($r);
            if (!$d) { $now(); return true; }   // it was paid, reviewed or closed meanwhile: show what it is
            op_tp_turn($id, $x, $d); setUser(); alert('لغو شد'); sendMessage($mainValues['reached_main_menu'] ?? 'منوی اصلی', getMainKeys());
        }
        return true;
    }
    if ($data !== '' || !preg_match('/^ovTpR_([A-Za-z0-9_-]+)$/', $step, $m) || !isset($update->message)) return false;
    $msg = $update->message; $doc = $msg->document ?? null; $ph = (array)($msg->photo ?? []); $f = $ph ? end($ph) : ($doc && preg_match('~^image/(jpe?g|png|webp)$~i', (string)($doc->mime_type ?? '')) ? $doc : null);
    if (!$f) { if (!$doc) return false; sendMessage('رسید را به شکل عکس (JPG یا PNG) بفرستید.', null, null); return true; }   // anything typed goes on to the rest of the bot
    $id = $m[1]; $x = $mine($id);
    if (!$x || !empty($x['done'])) { setUser(); if ($x) { sendMessage('این پرداخت قبلاً بسته شده است.', null, null); return true; } return false; }
    if ((int)($f->file_size ?? 0) > 10485760) { sendMessage('حجم عکس بیشتر از ۱۰ مگابایت است؛ عکس کوچک‌تری بفرستید.', null, null); return true; }
    $u = (string)($f->file_unique_id ?? $f->file_id); $same = !op_tp_list(function (&$d) use ($id, $u) { if (in_array($u, $d[$id]['ru'] ?? [], true)) return false; $d[$id]['ru'][] = $u; return true; });
    if ($same) return true;   // Telegram delivers a message again when the first answer took long
    $free = function () use ($id, $u) { op_tp_list(function (&$d) use ($id, $u) { if (isset($d[$id])) $d[$id]['ru'] = array_values(array_diff($d[$id]['ru'] ?? [], [$u])); }); };
    if (function_exists('sendAction')) sendAction('typing');
    $img = op_tp_photo($f->file_id); $t = strncmp($img, "\xFF\xD8\xFF", 3) === 0 ? 'jpeg' : (strncmp($img, "\x89PNG", 4) === 0 ? 'png' : (substr($img, 8, 4) === 'WEBP' ? 'webp' : ''));
    if ($t === '') { $free(); sendMessage('عکس رسید دریافت نشد؛ لطفاً دوباره بفرستید.', null, null); return true; }
    $cut = '----op' . bin2hex(random_bytes(12)); $body = "--$cut\r\nContent-Disposition: form-data; name=\"file\"; filename=\"receipt." . ($t === 'jpeg' ? 'jpg' : $t) . "\"\r\nContent-Type: image/$t\r\n\r\n" . $img . "\r\n--$cut--\r\n";
    [$code, $r] = op_pay_http(OP_TP . rawurlencode($id) . '/receipt/', $body, array_merge($head, ['Accept: application/json', 'Content-Type: multipart/form-data; boundary=' . $cut]), 40); $d = op_tp_inv($r); $e = (string)($r['code'] ?? '');
    if (!$d) {   // lost answer, or closed meanwhile: what TonPays has now decides
        [$s, , $n] = op_tp_look($id, $x, 10);
        if ($s === 'ok') { setUser(); $paid($id, $x); return true; }
        if ($n && (in_array($e, ['receipt_not_allowed', 'verification_required'], true) || (in_array($e, ['receipt_already_used', 'receipt_limit_reached', ''], true) && $n['status'] === 'processing'))) { if ($e !== 'verification_required') setUser(); op_tp_turn($id, $x, null, true); return true; }
        if ($e !== 'receipt_already_used') $free();
        sendMessage(['receipt_already_used' => 'این رسید قبلاً برای پرداخت دیگری ثبت شده است؛ رسید همین واریز را بفرستید.', 'receipt_limit_reached' => 'برای این پرداخت سه رسید ثبت شده و رسید دیگری پذیرفته نمی‌شود؛ به پشتیبانی پیام بدهید.', 'validation_failed' => 'این عکس به‌عنوان رسید پذیرفته نشد؛ عکس واضح رسید را بفرستید.'][$e] ?? 'الان نشد رسید را ثبت کنیم؛ یک دقیقه بعد دوباره بفرستید.', null, null);
        return true;
    }
    setUser(); op_tp_turn($id, $x, $d, true); return true;
}

/* ------------------------------------------------------------------ prices */

function op_rates_ok($v, $lo, $hi) { $v = (float)$v; return $v >= $lo && $v <= $hi ? $v : 0; }
/** Toman price of USDT, TRX and TON; the first source that answers wins, the missing coins come from their dollar price. */
function op_rates_fetch()
{
    $p = ['usd' => 0, 'trx' => 0, 'ton' => 0]; $src = [];
    $put = function ($name, $u, $t, $n) use (&$p, &$src) {
        $a = [op_rates_ok($u, 10000, 1e8), op_rates_ok($t, 100, 1e8), op_rates_ok($n, 1000, 1e9)]; $hit = false;
        foreach (['usd', 'trx', 'ton'] as $i => $k) if (!$p[$k] && $a[$i]) { $p[$k] = $a[$i]; $hit = true; }
        if ($hit) $src[] = $name;
    };
    foreach (['https://apiv2.nobitex.ir', 'https://api.nobitex.ir'] as $b) {
        if ($p['usd'] && $p['trx']) break;
        [, $body] = gw_http($b . '/market/stats?srcCurrency=usdt,trx,ton&dstCurrency=rls'); $s = json_decode($body, true)['stats'] ?? [];
        $v = function ($c) use ($s) { return (float)($s[$c . '-rls']['latest'] ?? 0) / 10; };
        $put('nobitex', $v('usdt'), $v('trx'), $v('ton'));
    }
    if (!$p['usd'] || !$p['trx']) {
        [, $body] = gw_http('https://api.bitpin.ir/api/v1/mkt/tickers/'); $m = [];
        foreach ((array)json_decode($body, true) as $x) if (is_array($x) && isset($x['symbol'])) $m[$x['symbol']] = (float)($x['price'] ?? 0);
        $put('bitpin', $m['USDT_IRT'] ?? 0, $m['TRX_IRT'] ?? 0, $m['TON_IRT'] ?? 0);
    }
    if (!$p['usd'] || !$p['trx']) {
        [, $body] = gw_http('https://api.wallex.ir/v1/markets'); $m = json_decode($body, true)['result']['symbols'] ?? [];
        $v = function ($c) use ($m) { return $m[$c . 'TMN']['stats']['lastPrice'] ?? 0; };
        $put('wallex', $v('USDT'), $v('TRX'), $v('TON'));
    }
    if (!$p['usd']) { [, $body] = gw_http('https://api.tetherland.com/currencies'); $put('tetherland', json_decode($body, true)['data']['currencies']['USDT']['price'] ?? 0, 0, 0); }
    return $p + ['src' => implode('+', $src)];
}
/** Dollar price of TRX and TON, for when only the price of USDT is known (for example typed by hand). */
function op_rates_world()
{
    [, $body] = gw_http('https://api.coingecko.com/api/v3/simple/price?ids=tron,the-open-network&vs_currencies=usd'); $j = json_decode($body, true) ?: [];
    $t = (float)($j['tron']['usd'] ?? 0); $n = (float)($j['the-open-network']['usd'] ?? 0);
    foreach (['TRX' => &$t, 'TON' => &$n] as $c => &$v) if (!$v) { [, $body] = gw_http('https://www.okx.com/api/v5/market/ticker?instId=' . $c . '-USDT'); $v = (float)(json_decode($body, true)['data'][0]['last'] ?? 0); }
    return [$t, $n];
}
function op_rates_manual()
{
    $c = function_exists('ov_json_setting') ? ov_json_setting('GW_CFG') : (function_exists('setting_json') ? setting_json('GW_CFG') : []);
    return (int)($c['_rate']['usd'] ?? 0);
}
/** Stored prices. $ask false: only what is stored, nothing is asked from the internet (used while answering messages). */
function op_rates($force = false, $ask = true)
{
    $file = overal_conf('data_dir') . '/rates.json'; $c = is_readable($file) ? json_decode((string)file_get_contents($file), true) : null; $c = is_array($c) ? $c : [];
    $hand = op_rates_manual();
    if ($ask && ($force || ($c['at'] ?? 0) < time() - 600 || empty($c['trx']) || (empty($c['usd']) && !$hand)) && ($force || ($c['tried'] ?? 0) < time() - 60)) {
        $n = op_rates_fetch(); $u = $n['usd'] ?: ($hand ?: (float)($c['usd'] ?? 0));
        if ($u && (!$n['trx'] || !$n['ton'])) { [$t, $o] = op_rates_world(); if (!$n['trx']) $n['trx'] = $t * $u; if (!$n['ton']) $n['ton'] = $o * $u; }
        $good = $n['usd'] > 0;
        foreach (['usd', 'trx', 'ton'] as $k) $c[$k] = round($n[$k]) ?: ($c[$k] ?? 0);   // a missing price keeps its last good value
        if ($good) { $c['at'] = time(); $c['src'] = $n['src']; } $c['tried'] = time(); $c['stale'] = !$good;
        @file_put_contents($file, json_encode($c), LOCK_EX);
    }
    $c += ['usd' => 0, 'trx' => 0, 'ton' => 0, 'src' => '', 'at' => 0];
    if ($hand > 0) { foreach (['trx', 'ton'] as $k) if ($c['usd'] > 0) $c[$k] = round($c[$k] * $hand / $c['usd']); $c['usd'] = $hand; $c['src'] = 'دستی'; $c['hand'] = true; $c['stale'] = false; }
    return $c;
}
function op_rates_now() { $c = op_rates(false, false); return $c['usd'] > 0 && $c['trx'] > 0 && (!empty($c['hand']) || ($c['at'] ?? 0) > time() - 5400) ? $c : op_rates(); }
/** Prices for the Tron buttons of the bot; without a price the customer is told so instead of getting no answer. */
/** The price in Tron is kept with the payment, but no version ever made the column for it: every Tron payment stopped there. */
function op_tron_column()
{
    global $connection;
    $r = @$connection->query("SHOW COLUMNS FROM `pays` LIKE 'tron_price'");
    if ($r && $r->num_rows == 0) @$connection->query("ALTER TABLE `pays` ADD `tron_price` DOUBLE NULL DEFAULT NULL");
}
function op_need_rates()
{
    op_tron_column();
    global $botState, $mainKeys;
    $c = op_rates_now();
    if ($c['usd'] > 0) $botState['USDRate'] = $c['usd'];
    if ($c['trx'] > 0) $botState['TRXRate'] = $c['trx'];
    if ((float)($botState['USDRate'] ?? 0) > 0 && (float)($botState['TRXRate'] ?? 0) > 0) return;
    op_pay_alert('weswap', 'قیمت ترون از هیچ منبعی دریافت نشد؛ در پنل ربات، بخش درگاه‌ها، قیمت تتر را دستی وارد کنید.');
    sendMessage('⚠️ قیمت لحظه‌ای ترون الان در دسترس نیست. چند دقیقه دیگر دوباره امتحان کنید یا روش پرداخت دیگری را انتخاب کنید.', getMainKeys(), null);
    exit;
}

/* ------------------------------------------------------------------ is the service there at all */

/** Asked by the every-minute job, at most every half hour. */
function op_gate_scan($force = false)
{
    $f = overal_conf('data_dir') . '/gate-hosts.json'; $c = json_decode((string)@file_get_contents($f), true) ?: [];
    if (!$force && ($c['at'] ?? 0) > time() - 1800) return;
    if (gethostbyname('api.telegram.org') === 'api.telegram.org') return;   // this server's own name lookup is down
    $n = ['at' => time(), 'dead' => []];
    foreach (['pm', 'plisio', 'weswap'] as $g) if (gethostbyname(OP_GATES[$g][1]) === OP_GATES[$g][1]) $n['dead'][$g] = 1;
    @file_put_contents($f, json_encode($n), LOCK_EX);
}
function op_gate_dead($g)
{
    static $c = null;
    if ($c === null) $c = json_decode((string)@file_get_contents(overal_conf('data_dir') . '/gate-hosts.json'), true) ?: [];
    return !empty($c['dead'][$g]);
}
/** Buttons under the rial-to-crypto payment: the exchange page only while it exists. */
function op_weswap_keys($trx, $address, $hash)
{
    $k = [];
    if (!op_gate_dead('weswap')) $k[] = [['text' => 'پرداخت با درگاه ارزی ریالی', 'url' => 'https://changeto.technology/quick?amount=' . $trx . '&currency=TRX&address=' . $address]];
    $k[] = [['text' => 'پرداخت کردم ✅', 'callback_data' => 'havePaiedWeSwap' . $hash]];
    return json_encode(['inline_keyboard' => $k]);
}
function op_weswap_amount($pay, $trx, $address)
{
    $a = (float)($pay->pay_amount ?? 0) > 0 ? (float)$pay->pay_amount : (float)$trx;
    return $a . " ترون\n\n📥 آدرس واریز (شبکه TRC20):\n`" . $address . "`\n\nاز هر صرافی یا کیف پولی می‌توانید دقیقاً همین مقدار را به این آدرس بفرستید.";
}

/** Live state of a gateway for the web panel: [tone, text, ms], or null when the old check knows it better. */
function op_gw_check($id, $k)
{
    $g = $id === 'nowpay' ? 'nowpayment' : $id; $base = overal_conf('base_url');
    if (isset(OP_GATES_NOTE[$id]) && gethostbyname(OP_GATES[$id][1]) === OP_GATES[$id][1]) return ['bad', OP_GATES_NOTE[$id] . '؛ دکمه‌اش به مشتری نشان داده نمی‌شود', null];
    if ($id === 'pm') return null;
    $t = microtime(true); $ms = function () use (&$t) { return (int)round((microtime(true) - $t) * 1000); }; $order = 'test-' . time(); $say = ''; $ok = false; $code = 0; $err = '';
    switch ($id) {
        case 'zarinpal':
            if (!preg_match('/^[0-9a-f-]{36}$/i', $k('zarinpal'))) return null;
            [$code, $r, , $err] = op_pay_http('https://payment.zarinpal.com/pg/v4/payment/request.json', ['merchant_id' => $k('zarinpal'), 'amount' => 10000, 'callback_url' => $base, 'description' => 'connection test'], [], 10);
            $ok = (int)($r['data']['code'] ?? 0) === 100; if (isset($r['errors']['code'])) $say = 'زرین‌پال قبول نکرد: کد ' . (int)$r['errors']['code'] . ((int)$r['errors']['code'] === -10 ? ' (آی‌پی یا کد مرچنت اشتباه است)' : ''); break;
        case 'nextpay':
            if (gw_placeholder($k('nextpay'))) return null;
            [$code, $r, , $err] = op_pay_http('https://nextpay.org/nx/gateway/token', http_build_query(['api_key' => $k('nextpay'), 'amount' => 1000, 'order_id' => $order, 'currency' => 'IRT', 'callback_uri' => $base]), [], 10);
            $ok = (string)($r['code'] ?? '') === '-1'; if (isset($r['code'])) $say = 'نکست‌پی کلید را قبول نکرد (' . $r['code'] . ')'; break;
        case 'zibal':
            if (gw_placeholder($k('zibal'))) return null;
            [$code, $r, , $err] = op_pay_http('https://gateway.zibal.ir/v1/request', ['merchant' => $k('zibal'), 'amount' => 10000, 'callbackUrl' => $base, 'orderId' => $order], [], 10);
            $ok = (int)($r['result'] ?? 0) === 100; if (isset($r['result'])) $say = 'زیبال قبول نکرد: ' . ($r['message'] ?? '') . ' (' . $r['result'] . ')'; break;
        case 'aqaye':
            if (gw_placeholder($k('aqayepardakht'))) return null;
            [$code, $r, , $err] = op_pay_http('https://panel.aqayepardakht.ir/api/v2/create', ['pin' => $k('aqayepardakht'), 'amount' => 1000, 'callback' => $base, 'invoice_id' => $order], [], 10);
            $ok = ($r['status'] ?? '') === 'success'; if (isset($r['code'])) $say = 'آقای پرداخت پین را قبول نکرد (' . $r['code'] . ')'; break;
        case 'vandar':
            if ($k('vandar') === '') return null;
            [$code, $r, , $err] = op_pay_http('https://ipg.vandar.io/api/v3/send', ['api_key' => $k('vandar'), 'amount' => 10000, 'callback_url' => $base, 'factorNumber' => $order], [], 10);
            $ok = (int)($r['status'] ?? 0) === 1; if (isset($r['status']) && !$ok) $say = 'وندار قبول نکرد: ' . implode(' ', array_map('strval', array_filter((array)($r['errors'] ?? []), 'is_scalar'))); break;
        case 'paystar':
            if ($k('paystarKey') === '' || $k('paystarId') === '') return null;
            [$code, $r, , $err] = op_pay_http('https://core.paystar.ir/api/pardakht/create', ['amount' => 10000, 'order_id' => $order, 'callback' => $base, 'sign' => hash_hmac('sha512', '10000#' . $order . '#' . $base, $k('paystarKey')), 'callback_method' => 1], ['Authorization: Bearer ' . $k('paystarId')], 10);
            $ok = (int)($r['status'] ?? 0) === 1; if (isset($r['status']) && !$ok) $say = 'پی‌استار قبول نکرد: ' . ($r['message'] ?? $r['status']); break;
        case 'bitpay':
            if ($k('bitpay') === '') return null;
            [$code, , $raw, $err] = op_pay_http('https://bitpay.ir/payment/gateway-send', http_build_query(['api' => $k('bitpay'), 'amount' => 10000, 'redirect' => $base, 'factorId' => $order]), [], 10);
            $ok = ctype_digit($raw) && (int)$raw > 0; if (preg_match('/^-\d+$/', $raw)) $say = 'بیت‌پی کلید را قبول نکرد (' . $raw . ')'; break;
        case 'tonpays':
            if ($k('tonpays') === '') return null;
            [$code, $r, , $err] = op_pay_http(OP_TP . 'OPcheck' . time() . '/', null, ['X-API-Key: ' . $k('tonpays'), 'Accept: application/json'], 10);   // reads an invoice that does not exist: nothing is made
            $ok = $code === 404 && ($r['code'] ?? '') === 'not_found'; if (!$ok && !empty($r['code'])) $say = op_tp_why($code, $r, $err); break;
        case 'plisio':
            if ($k('plisio') === '') return null;
            [$code, $r, , $err] = op_pay_http('https://api.plisio.net/api/v1/operations?page_size=1&api_key=' . rawurlencode($k('plisio')), null, [], 10);
            $ok = ($r['status'] ?? '') === 'success'; if (!empty($r['data']['message'])) $say = 'Plisio کلید را قبول نکرد: ' . $r['data']['message']; break;
        case 'nowpay':
        case 'weswap':
            if (gw_placeholder($k('nowpayment'))) return null;
            [$code, , , $err] = op_pay_http('https://api.nowpayments.io/v1/merchant/coins', null, ['x-api-key: ' . $k('nowpayment')], 10);
            $ok = $code === 200; if ($code === 401 || $code === 403) $say = 'کلید API نوپیمنتس نامعتبر است';
            if ($ok && empty(op_rates_now()['usd'])) return ['warn', 'قیمت تتر دریافت نشد؛ قیمت را دستی وارد کنید', $ms()];
            if ($ok && $id === 'weswap') { if (empty(op_rates_now()['trx'])) return ['warn', 'قیمت ترون دریافت نشد', $ms()]; if (gethostbyname(OP_GATES['weswap'][1]) === OP_GATES['weswap'][1]) return ['warn', 'صفحه‌ی تبدیل ریال (changeto) تعطیل است؛ مشتری باید خودش ترون واریز کند', $ms()]; }
            break;
        default: return null;
    }
    return $ok ? ['ok', 'متصل', $ms()] : [$say !== '' ? 'warn' : 'bad', $say !== '' ? $say : op_pay_why($code, $err), $code ? $ms() : null];
}

/** NOWPayments for the bot's own rial-to-crypto button: with a time limit and a second try, and nothing printed when it fails. */
function op_now($method, $endpoint, $datas)
{
    global $paymentKeys;
    $u = 'https://api.nowpayments.io/v1/' . $endpoint; $h = ['X-API-KEY: ' . ($paymentKeys['nowpayment'] ?? '')];
    if ($method === 'GET' && is_array($datas) && $datas) $u .= '?' . http_build_query($datas);
    elseif ($method === 'GET' && !is_array($datas) && $datas !== '') $u .= '/' . rawurlencode((string)$datas);
    [$code, , $body, $err] = op_pay_http($u, $method === 'POST' ? (array)$datas : null, $h);
    $o = json_decode($body);
    if ($code < 200 || $code > 299 || !is_object($o)) { op_pay_alert('weswap', op_pay_why($code, $err) . (is_object($o) && !empty($o->message) ? ' (' . $o->message . ')' : '')); if (!is_object($o)) $o = (object)['statusCode' => $code]; }
    return $o;
}
/** A Tron transaction as the network's own explorer shows it; the certificate is checked, so nobody in between can make one up. */
function op_tron_tx($hash)
{
    foreach (['apilist.tronscanapi.com', 'apilist.tronscan.org'] as $host) {
        [$code, $body] = gw_http("https://$host/api/transaction-info?hash=" . urlencode($hash), null, [], 15);
        if ($code === 200 && strlen($body) > 2) return $body;
    }
    return '';
}
'''
PAY_EDITS = [
    ('core/gateways.php', "require_once __DIR__ . '/master.php';\n", "require_once __DIR__ . '/master.php';\n@include_once __DIR__ . '/op_pay.php';\n"),
    ('core/gateways.php', 'function ov_rates($force = false)\n{\n', "function ov_rates($force = false) { return function_exists('op_rates') ? op_rates($force) : ov_rates_old($force); }\nfunction ov_rates_old($force = false)\n{\n"),
    ('core/gateways.php', "    if (!$on) return ['off', 'خاموش', null];\n", "    if (!$on) return ['off', 'خاموش', null];\n    if (function_exists('op_gw_check') && ($r = op_gw_check($id, $k)) !== null) return $r;\n"),
    ('pay/index.php', "    if(isset($_GET['nowpayment'])){\n        require_once __DIR__ . '/../core/gateways.php';\n", "    require_once __DIR__ . '/../core/gateways.php';\n    if (function_exists('op_pay_start') && op_pay_start($payParam, $paymentKeys, $type ?? '')) exit;\n    if(isset($_GET['nowpayment'])){\n"),
    ('pay/index.php', '        if($acount != 0 && $acount < $text){\n', "        if($acount != 0 && $acount < max(1, (int)($payParam['agent_count'] ?? 1))){\n"),
    ('pay/back.php', "if(isset($_GET['nowpayment'])){\nif(isset($_GET['NP_id'])){\n", "require_once __DIR__ . '/../core/gateways.php';\nif (function_exists('op_pay_back') && op_pay_back()) exit;\nif(isset($_GET['nowpayment'])){\nif(isset($_GET['NP_id'])){\n"),
    ('pay/back.php', "$payParam = $payInfo->fetch_assoc();\n$rowId = $payParam['id'];\n", "$payParam = $payInfo->fetch_assoc();\nif (!$payParam) { showForm('این پرداخت قبلاً تأیید شده و سفارش شما در ربات فرستاده شده است.', 'پرداخت موفق', true); return; }\n$rowId = $payParam['id'];\n"),
    ('pay/back.php', '$stmt = $connection->prepare("UPDATE `pays` SET `state` = \'paid\' WHERE `id` =?");\n$stmt->bind_param("i", $payRowId);\n$stmt->execute();\n$stmt->close();\n', '// two confirmations of one payment can arrive together: only the first one goes on\n$stmt = $connection->prepare("UPDATE `pays` SET `state` = \'paid\' WHERE `id` = ? AND (`state` = \'pending\' OR `state` = \'send\')");\n$stmt->bind_param("i", $payRowId);\n$stmt->execute();\n$claimed = $stmt->affected_rows;\n$stmt->close();\nif ($claimed !== 1) { showForm(\'این پرداخت قبلاً تأیید شده و سفارش شما در ربات فرستاده شده است.\', \'پرداخت موفق\', true); return; }\n'),
    ('settings/ov_more.php', "    $r = (float)($botState['USDRate'] ?? 0);\n    if ($r > 0) return $r;\n", "    require_once __DIR__ . '/../core/gateways.php';\n    $r = function_exists('op_rates') ? (float)(op_rates(false, false)['usd'] ?? 0) : 0;\n    if ($r > 0) return $r;\n    $r = (float)($botState['USDRate'] ?? 0);\n    if ($r > 0) return $r;\n"),
    ('settings/ov_gateways.php', 'function ov_ton_rate()\n{\n', "function ov_ton_rate()\n{\n    require_once __DIR__ . '/../core/gateways.php';\n    if (function_exists('op_rates_now') && ($r = (float)(op_rates_now()['ton'] ?? 0)) > 0) return $r;\n"),
    ('settings/ov_gateways.php', '        foreach (OV_GW_NEW as $g => [$kind, $label]) {\n            if (!ov_gw_on($g)) continue;\n', "        @include_once __DIR__ . '/../core/op_pay.php';\n        foreach (OV_GW_NEW as $g => [$kind, $label]) {\n            if (!ov_gw_on($g)) continue;\n            if (function_exists('op_gate_dead') && op_gate_dead($g)) continue;   // the service itself does not exist any more\n"),
    ('settings/messageoveral.php', "$rateLimit = $botState['rateLimit'] ?? 0;\n", 'require_once __DIR__ . \'/../core/gateways.php\';\nif (function_exists(\'op_pay_cron\')) { try { op_pay_cron(); } catch (Throwable $e) { fwrite(STDERR, \'payments: \' . $e->getMessage() . "\\n"); } }\n$rateLimit = $botState[\'rateLimit\'] ?? 0;\n'),
    ('bot.php', '    $priceInTrx = round($price / $botState[\'TRXRate\'],2);\n    \n    $stmt = $connection->prepare("UPDATE `pays` SET `tron_price`', '    require_once __DIR__ . \'/core/gateways.php\'; op_need_rates();\n    $priceInTrx = round($price / $botState[\'TRXRate\'],2);\n    \n    $stmt = $connection->prepare("UPDATE `pays` SET `tron_price`'),
    ('bot.php', "if(preg_match('/^payWithTronWallet(.*)/',$userInfo['step'], $match) && $text != $buttonValues['cancel']){", "if(preg_match('/^payWithTronWallet(.*)/',$userInfo['step'], $match) && $text != $buttonValues['cancel'] && !isset($update->callback_query)){"),
    ('config.php', 'function NOWPayments($method, $endpoint, $datas = []){\n    global $paymentKeys;\n', "function NOWPayments($method, $endpoint, $datas = []){\n    global $paymentKeys;\n    require_once __DIR__ . '/core/gateways.php';\n    if (function_exists('op_now')) return op_now($method, $endpoint, $datas);\n"),
    ('settings/tronChecker.php', 'function getWebsite($hash_id){\n', "function getWebsite($hash_id){\n    require_once __DIR__ . '/../core/gateways.php';\n    if (function_exists('op_tron_tx')) return op_tron_tx($hash_id);\n"),
    ('bot.php', "    $priceInUSD = round($price / $botState['USDRate'],2);\n", "    require_once __DIR__ . '/core/gateways.php'; op_need_rates();\n    $priceInUSD = round($price / $botState['USDRate'],2);\n"),
    ('bot.php', '        $keys = json_encode([\'inline_keyboard\'=>[\n            [[\'text\'=>"پرداخت با درگاه ارزی ریالی",\'url\'=>"https://changeto.technology/quick?amount=$priceInTrx&currency=TRX&address=$payAddress"]],\n            [[\'text\'=>"پرداخت کردم ✅",\'callback_data\'=>"havePaiedWeSwap" . $match[1]]]\n            ]]);\n', '        $keys = op_weswap_keys($priceInTrx, $payAddress, $match[1]);\n'),
    ('bot.php', '💰مبلغ : " . $priceInTrx . " ترون', '💰مبلغ : " . op_weswap_amount($pay, $priceInTrx, $payAddress) . "'),
    ('panel/gateways.php', '    /* «OverPay» */\n', "    /* price of USDT typed by hand; 0 = from the exchanges */\n    if ($a === 'rate_save') {\n        $u = (int)preg_replace('/\\D/', '', en_num_keep($_POST['usd'] ?? ''));\n        if ($u !== 0 && ($u < 10000 || $u > 100000000)) throw new RuntimeException('قیمت تتر را به تومان بنویسید.');\n        $cfgAll['_rate'] = ['usd' => $u]; setting_json_save('GW_CFG', $cfgAll); $drop();\n        flash('ok', $u ? 'قیمت دستی تتر ذخیره شد.' : 'قیمت تتر دوباره خودکار شد.');\n        back('');\n    }\n\n    /* «OverPay» */\n"),
    ('panel/gateways.php', '    <div><span class="muted small">قیمت ترون</span><b><?= $rates[\'trx\'] ? money($rates[\'trx\']) : \'—\' ?></b><small class="muted">تومان</small></div>\n  </div>\n', '    <div><span class="muted small">قیمت ترون</span><b><?= $rates[\'trx\'] ? money($rates[\'trx\']) : \'—\' ?></b><small class="muted">تومان</small></div>\n  </div>\n  <form method="post" class="op-rate" style="display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:0"><?= csrf_field() ?><input type="hidden" name="action" value="rate_save">\n    <span class="muted small"><?= !empty($rates[\'hand\']) ? \'قیمت دستی\' : (!empty($rates[\'src\']) ? \'از \' . h($rates[\'src\']) : \'قیمت دریافت نشد\') ?></span>\n    <input name="usd" inputmode="numeric" dir="ltr" style="width:130px" placeholder="قیمت دستی تتر" title="خالی = خودکار" value="<?= !empty($rates[\'hand\']) ? (int)$rates[\'usd\'] : \'\' ?>">\n    <button class="btn">ذخیره</button>\n  </form>\n'),
    ('settings/ov_gateways.php', "    'zibal'    => ['زیبال', ['zibalState'], ['zibal' => '🔑 کد درگاه']],\n", "    'zibal'    => ['زیبال', ['zibalState'], ['zibal' => '🔑 کد درگاه']],\n    'tonpays'  => ['تون\u200cپیز (کارت به کارت)', ['tonpaysState'], ['tonpays' => '🔑 کلید API فروشگاه', 'tonpaysSign' => '🔏 کلید امضای Callback']],\n"),
    ('settings/ov_gateways.php', "const OV_GW_NEW = ['overal' => ['url', '💳 OverPay'], ", "const OV_GW_NEW = ['overal' => ['url', '💳 OverPay'], 'tonpays' => ['url', '💳 کارت به کارت (تون\u200cپیز)'], "),
    ('settings/ov_gateways.php', "            if (function_exists('op_gate_dead') && op_gate_dead($g)) continue;   // the service itself does not exist any more\n", "            if (function_exists('op_gate_dead') && op_gate_dead($g)) continue;   // the service itself does not exist any more\n            if ($g === 'tonpays' && !(function_exists('op_tp_fits') && op_tp_fits($hash))) continue;   // only for amounts it takes\n"),
    ('settings/ov_gateways.php', "            if ($g === 'tonpays' && !(function_exists('op_tp_fits') && op_tp_fits($hash))) continue;   // only for amounts it takes\n", "            if ($g === 'tonpays' && !(function_exists('op_tp_fits') && op_tp_fits($hash))) continue;   // only for amounts it takes\n            if ($g === 'tonpays' && op_tp_chat()) { $add[] = [['text' => $label, 'callback_data' => 'ovTpPay' . $hash]]; continue; }   // the bot itself shows the card or the link\n"),
    ('settings/ov_gateways.php', "    /* TON and Perfect Money (checked inside the bot) */\n", "    if (strpos($data, 'ovTp') === 0 || strpos($step, 'ovTpR_') === 0) { require_once __DIR__ . '/../core/gateways.php'; if (function_exists('op_tp_bot') && op_tp_bot($data, $step)) exit; }   // TonPays in the chat\n    /* TON and Perfect Money (checked inside the bot) */\n"),
    # a keyboard without any of the old gateways carried no number of the order, so the added gateways were missing there: a row that is never sent brings it
    ('settings/ov_gateways.php', "|payWith(?:TronWallet|WeSwap|Stars)([A-Za-z0-9]+)~', $markup, $hm)) {\n        $h = $hm[1] ?: $hm[2];", "|payWith(?:TronWallet|WeSwap|Stars)([A-Za-z0-9]+)|ovPayOrder([A-Za-z0-9]+)~', $markup, $hm)) {\n        $h = end($hm);"),
    ('settings/ov_gateways.php', "    elseif (preg_match('~\"(?:increaseWalletWithCartToCart|payWithCartToCart|", "    elseif (preg_match('~\"ovPayOrder([A-Za-z0-9]{6,})\"~', $markup, $hm)) $hash = $hm[1];\n    elseif (preg_match('~\"(?:increaseWalletWithCartToCart|payWithCartToCart|"),
    ('settings/ov_gateways.php', "            $g = is_array($b) ? ov_gw_of($b) : null;\n", "            if (is_array($b) && strpos((string)($b['callback_data'] ?? ''), 'ovPayOrder') === 0) continue;   // only told which order it is\n            $g = is_array($b) ? ov_gw_of($b) : null;\n"),
    ('settings/ov_gateways.php', "        if ($add) array_splice($km['inline_keyboard'], max(0, count($km['inline_keyboard']) - 1), 0, $add);\n", "        $at = max(0, count($km['inline_keyboard']) - 1);   // next to the other ways of paying, not under the discount button\n        foreach (array_values($km['inline_keyboard']) as $n => $row) if (is_array($row[0] ?? null) && (ov_gw_of($row[0]) !== null || strpos((string)($row[0]['callback_data'] ?? ''), 'ovPayOrder') === 0)) $at = $n + 1;\n        if ($add) array_splice($km['inline_keyboard'], $at, 0, $add);\n"),
    ('settings/ov_invoice.php', "    $k = [];\n    if (function_exists('ov_card_ok') && ov_card_ok())", "    $k = [[['text' => '-', 'callback_data' => 'ovPayOrder' . $hash]]];\n    if (function_exists('ov_card_ok') && ov_card_ok())"),
    ('settings/ov_more.php', "    if (strpos($cb, 'ovPayPm') === 0) return 'pm';\n", "    if (strpos($cb, 'ovPayPm') === 0) return 'pm';\n    if (strpos($cb, 'ovTpPay') === 0) return 'tonpays';\n"),
    ('settings/ov_more.php', "'zibal' => '🏦 زیبال',\n", "'zibal' => '🏦 زیبال', 'tonpays' => '💳 تون\u200cپیز',\n"),
    ('settings/ov_more.php', '~pay/\\?(zarinpal|nextpay|zibal|', '~pay/\\?(zarinpal|nextpay|zibal|tonpays|'),
    ('settings/ov_receipt.php', "const OV_GATE_TITLES = ['overal' => 'OverPay', ", "const OV_GATE_TITLES = ['overal' => 'OverPay', 'tonpays' => 'تون\u200cپیز', "),
    ('core/gateways.php', "    'overal'  => ['title' => 'OverPay', 'states' => ['overalPayState'], 'keys' => []],\n", "    'overal'  => ['title' => 'OverPay', 'states' => ['overalPayState'], 'keys' => []],\n    'tonpays' => ['title' => 'تون\u200cپیز', 'states' => ['tonpaysState'], 'keys' => ['tonpays' => ['کلید API فروشگاه', 'tpk_…'], 'tonpaysSign' => ['کلید امضای Callback (اختیاری)', 'whsec_…']]],\n"),
    ('core/gateways.php', "'aqaye', 'zibal', 'nowpay',", "'aqaye', 'zibal', 'tonpays', 'nowpay',"),
    ('pay/index.php', " && !isset($_GET['plisio'])){\n", " && !isset($_GET['plisio']) && !isset($_GET['tonpays'])){\n"),
    ('panel/gateways.php', "const GW_ORDER_NAMES = ['wallet' => 'کیف پول', 'card' => 'کارت به کارت', 'overal' => 'OverPay', ", "const GW_ORDER_NAMES = ['wallet' => 'کیف پول', 'card' => 'کارت به کارت', 'overal' => 'OverPay', 'tonpays' => 'تون\u200cپیز', "),
    ('panel/gateways.php', "['plisioCur', 'paystarId', 'pmWallet', 'pmPass']", "['plisioCur', 'paystarId', 'pmWallet', 'pmPass', 'tonpaysSign']"),
    ('panel/gateways.php', '  \'nowpay\' => [\'<circle cx="12" cy="12" r="9"/>', '  \'tonpays\' => [\'<rect x="2.5" y="5" width="14" height="10" rx="2"/><path d="M2.5 8.5h14M21.5 10v7a2 2 0 0 1-2 2H9M12 16.500 9 19l3 2.500"/>\', \'#3b82f6\', \'کارت به کارت با تأیید خودکار، از ۱۰ هزار تا ۱۰ میلیون تومان. پول به کارت\u200cهای تون\u200cپیز واریز می\u200cشود و بعد از تأیید، موجودی فروشگاه شما آن\u200cجا شارژ می\u200cشود. کارمزد فعلی ۱۵٪ است.\'],\n  \'nowpay\' => [\'<circle cx="12" cy="12" r="9"/>'),
    ('panel/gateways.php', "    <?php elseif (isset(GW_MORE[$id])): foreach (GW_MORE[$id]['keys'] as $k => [$label, $ph]): ?>\n", '    <?php elseif (isset(GW_MORE[$id])): if ($id === \'tonpays\'): ?>\n      <p class="hint full">کلیدها در پنل تون\u200cپیز، بخش «تنظیمات» هستند: «کلید API» و «امضای Callback».<br>برای این\u200cکه شماره کارت داخل ربات خودتان نشان داده شود، همان\u200cجا از «درگاه اختصاصی» برای ربات تلگرامتان درخواست بدهید؛ بعد از تأیید، خودش فعال می\u200cشود.</p>\n      <details class="full" style="font-size:12.5px;line-height:2;opacity:.85"><summary style="cursor:pointer">قبل از روشن کردن بخوانید ▾</summary>پول مشتری به کارت\u200cهای تون\u200cپیز واریز می\u200cشود، نه کارت شما؛ بعد از تأیید، موجودی فروشگاهتان آن\u200cجا شارژ می\u200cشود.<br>برداشت ۱ تا ۲۴ ساعت طول می\u200cکشد؛ ریالی از ۲۰ هزار تومان و ترون از ۵۰۰ هزار تومان.<br>کارمزد فعلی ۱۵٪ است و سهم خودتان و مشتری را در پنل تون\u200cپیز تعیین می\u200cکنید.<br>برای مبلغ\u200cهای بالا، تون\u200cپیز از مشتری شماره کارت، کد ملی و تاریخ تولد می\u200cگیرد.<br>به گفته\u200cی تون\u200cپیز، کارت\u200cهایشان زیاد مسدود می\u200cشود و خودشان حلش می\u200cکنند؛ اگر فروش چیزی غیر از VPN باعثش باشد، هزینه\u200cاش با فروشنده است.</details>\n    <?php endif; foreach (GW_MORE[$id][\'keys\'] as $k => [$label, $ph]): ?>\n'),
]
# payments end

# further changes of the bot: new files, and the places that use them. Each change stands alone; one that does not fit this bot is left out.
BOT_FILES = {
    'settings/op_join.php': r'''<?php
/**
 * Forced join: every lock channel the user has not joined gets its own button in one message, and "I have joined" checks all
 * of them at once. A channel that was joined leaves the list; when none is left the user goes on where he stopped.
 */

/** Asks Telegram about all channels at the same time. [channel => status] */
function op_join_ask(array $chs, $uid)
{
    global $botToken;
    if (count($chs) < 2 || !function_exists('curl_multi_init')) {
        $o = [];
        foreach ($chs as $c) { $r = bot('getChatMember', ['chat_id' => $c, 'user_id' => $uid]); $o[$c] = $r->result ?? null; }
        return $o;
    }
    $m = curl_multi_init(); $h = [];
    foreach ($chs as $c) {
        $x = curl_init(OVERAL_TG . '/bot' . $botToken . '/getChatMember');
        curl_setopt_array($x, [CURLOPT_RETURNTRANSFER => true, CURLOPT_POST => true, CURLOPT_POSTFIELDS => http_build_query(['chat_id' => $c, 'user_id' => $uid]), CURLOPT_TIMEOUT => 12, CURLOPT_CONNECTTIMEOUT => 6]);
        if (function_exists('ov_tg_proxy') && ($p = ov_tg_proxy())) curl_setopt($x, CURLOPT_PROXY, $p);
        curl_multi_add_handle($m, $x); $h[$c] = $x;
    }
    do { $s = curl_multi_exec($m, $run); if ($run) curl_multi_select($m, 1.0); } while ($run && $s === CURLM_OK);
    $o = [];
    foreach ($h as $c => $x) { $j = json_decode((string)curl_multi_getcontent($x)); $o[$c] = $j->result ?? null; curl_multi_remove_handle($m, $x); }
    curl_multi_close($m);
    return $o;
}

/** The lock channels this user has not joined. A channel Telegram gives no answer for never locks anybody out. */
function op_join_left($uid)
{
    global $admin, $userInfo;
    if ($uid == $admin || !empty($userInfo['isAdmin'])) return [];
    $left = [];
    foreach (op_join_ask(ov_lock_channels(), $uid) as $c => $r) {
        $st = $r->status ?? '';
        if ($st === 'left' || $st === 'kicked' || ($st === 'restricted' && empty($r->is_member))) $left[] = (string)$c;
    }
    return $left;
}

/** Name and join link of a channel, asked once a day. A private channel needs an invite link, which only the bot as admin can get. */
function op_join_info($c, $fresh = false)
{
    $all = ov_json_setting('JOIN_INFO'); $i = $all[$c] ?? null;
    if (!$fresh && $i && time() - (int)($i['at'] ?? 0) < (($i['u'] ?? '') !== '' ? 86400 : 600)) return $i;
    $r = bot('getChat', ['chat_id' => $c])->result ?? null;
    $u = strpos($c, '@') === 0 ? 'https://t.me/' . substr($c, 1) : (string)ov_cfg2('lockLink_' . $c, '');
    if ($u === '' && !empty($r->username)) $u = 'https://t.me/' . $r->username;
    if ($u === '' && !empty($r->invite_link)) $u = $r->invite_link;
    if ($u === '' && !empty($i['u'])) $u = $i['u'];
    if ($u === '') $u = (string)(bot('createChatInviteLink', ['chat_id' => $c, 'name' => 'bot'])->result->invite_link ?? '');
    $i = ['t' => trim((string)($r->title ?? '')) ?: ($i['t'] ?? $c), 'u' => $u, 'at' => time()];
    $all[$c] = $i; ov_setting_put('JOIN_INFO', json_encode($all, JSON_UNESCAPED_UNICODE));
    return $i;
}

/** The message and its buttons: one per channel, then "I have joined". */
function op_join_view(array $left, $after)
{
    global $mainValues, $buttonValues;
    $rows = []; $names = []; $bare = false;
    foreach ($left as $c) {
        $i = op_join_info($c); $names[] = '▫️ ' . htmlspecialchars($i['t']); $bare = $bare || $i['u'] === '';
        $label = trim((string)$buttonValues['join_channel']);
        if (count($left) > 1 || !$i['u']) $label = '📢 ' . (mb_strlen($i['t']) > 40 ? mb_substr($i['t'], 0, 39) . '…' : $i['t']);
        if ($i['u'] !== '') $rows[] = [['text' => $label, 'url' => $i['u']]];
    }
    $many = count($left) > 1 || $bare; $t = (string)$mainValues['join_channel_message'];
    if (strpos($t, 'CHANNEL-ID') !== false) $t = str_replace('CHANNEL-ID', implode("\n", $many ? $names : $left), $t);
    elseif ($many) $t = rtrim(count($left) > 1 ? str_replace('کانال زیر', 'کانال‌های زیر', $t) : $t) . "\n\n" . implode("\n", $names);
    // Telegram takes 64 bytes at most behind a button; without the limit a longer message got no answer at all
    $cb = 'haveJoined' . $after; if ($after === '' || strlen($cb) > 64 || !mb_check_encoding($cb, 'UTF-8')) $cb = 'haveJoined/start';
    $rows[] = [['text' => $buttonValues['have_joined'], 'callback_data' => $cb]];
    return [$t, json_encode(['inline_keyboard' => $rows], JSON_UNESCAPED_UNICODE)];
}

/** Called by bot.php. Returns the text to go on with after a finished join, or null when nothing changes. */
function op_join_gate(array $left, $data, $text)
{
    global $mainValues, $message_id, $update;
    $pressed = strpos((string)$data, 'haveJoined') === 0; $after = $pressed ? substr((string)$data, 10) : (isset($update->message->text) ? (string)$text : '');
    if (!$left) {
        if (!$pressed) return null;
        alert('✅'); delMessage();
        return $after !== '' ? $after : '/start';
    }
    [$t, $k] = op_join_view($left, $after);
    if ($pressed) {
        $names = implode('، ', array_map(function ($c) { return op_join_info($c)['t']; }, $left));
        $shown = json_encode($update->callback_query->message->reply_markup->inline_keyboard ?? null, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
        $now = json_encode(json_decode($k)->inline_keyboard, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
        $say = trim((string)$mainValues['not_joine_yet']) . "\n\n" . $names;
        alert(mb_strlen($say) > 195 ? mb_substr($say, 0, 194) . '…' : $say, true);
        if ($shown !== $now) editText($message_id, $t, $k, 'HTML');
    } else {
        if ($data) alert('🔒');
        sendMessage($t, $k, 'HTML');
    }
    exit;
}

/** For the list of lock channels in the bot's settings: names instead of numbers, and a hint when a channel has no join link. */
function op_join_admin()
{
    $rows = []; $bare = [];
    foreach (ov_lock_channels() as $n => $c) {
        $i = op_join_info((string)$c); if ($i['u'] === '') $bare[] = $i['t'];
        $rows[] = [['text' => '❌', 'callback_data' => 'ovChLDel' . $n], ['text' => $i['t'] . ($i['u'] === '' ? ' ⚠️' : ''), 'callback_data' => 'overalch']];
    }
    return [$rows, $bare ? "\n\n⚠️ لینک عضویت این کانال پیدا نشد: " . implode('، ', $bare) . "\nدر تنظیمات ادمین‌های کانال، دسترسی «دعوت کاربران با لینک» را به ربات بدهید." : ''];
}
''',
    'settings/op_links.php': r'''<?php
/**
 * Config links of an order.
 *  - 3x-ui v3 / Over-Panel: the panel makes the link itself, so every protocol and transport is right
 *    (Shadowsocks, Hysteria2, WireGuard, paths, ALPN, XHTTP extras, …). The bot only puts in its own
 *    server address and the name of the service.
 *  - older panels: built from the inbound with its real path, host and SNI.
 */

/** The inbound row and the client an order belongs to: [row, client]. */
function op_find_client($sid, $key, $email, $inboundId)
{
    $rows = getJson($sid)->obj ?? null;
    if (!is_array($rows)) return [null, null];
    foreach ($rows as $row) {
        if ((int)$inboundId > 0 && (int)$row->id !== (int)$inboundId) continue;
        $set = json_decode((string)($row->settings ?? ''), true) ?: [];
        $cl = is_array($set['clients'] ?? null) ? $set['clients'] : [];
        if ((int)$inboundId === 0) $cl = array_slice($cl, 0, 1);
        foreach ($cl as $c) {
            if ($key !== '' && (($c['id'] ?? null) === $key || ($c['password'] ?? null) === $key || ($c['auth'] ?? null) === $key)) return [$row, $c];
        }
        if ((int)$inboundId > 0) foreach ($cl as $c) if (($c['email'] ?? null) === $email) return [$row, $c];
    }
    return [null, null];
}

function op_links($sid, $key, $protocol, $remark, $port, $net, $inboundId = 0)
{
    $srv = xui_server($sid);
    if (!$srv || $srv['type'] === 'marzban') return [];
    [$row, $client] = op_find_client($sid, (string)$key, (string)$remark, $inboundId);
    if (!$row || !$client) return [];
    if (empty(xui_state($sid)['v3'])) {
        return function_exists('_ov_build_modern_links')
            ? array_values(array_filter(_ov_build_modern_links($sid, $key, $protocol, $remark, $port, $net, $inboundId), 'is_string')) : [];
    }
    $email = (string)($client['email'] ?? '');
    if ($email === '') return [];
    $links = op_panel_links($sid, $email);
    if (!$links) return [];

    $st = json_decode((string)($row->streamSettings ?? ''), true) ?: [];
    $ep = is_array($st['externalProxy'] ?? null) ? array_values($st['externalProxy']) : [];
    $own = $ep || (($row->shareAddrStrategy ?? '') === 'custom' && trim((string)($row->shareAddr ?? '')) !== '');
    if (!$ep) {   // a client can also be on other inbounds: the order is about this one
        $same = array_values(array_filter($links, fn($l) => op_link_port($l) === (int)$row->port));
        if ($same) $links = $same;
    }
    $hosts = $own ? [null] : (preg_split('/[\s,]+/', trim((string)$srv['ip']), -1, PREG_SPLIT_NO_EMPTY) ?: [null]);
    $sni = trim((string)$srv['sni']);
    $out = [];
    foreach ($links as $i => $l) {
        $name = $remark . (count($ep) > 1 && !empty($ep[$i]['remark']) ? '-' . $ep[$i]['remark'] : '');
        foreach ($hosts as $h) {
            if (stripos($l, 'wireguard://') === 0) { $c = op_wg_conf($l, $h, $name, (int)$row->id); if ($c !== '') $out[] = $c; break; }
            $out[] = op_link_put($l, $h, $name, $sni);
        }
    }
    return array_values(array_unique($out));
}

/** The links the panel itself gives for a client. */
function op_panel_links($sid, $email)
{
    [, $b] = xui_call($sid, 'GET', '/panel/api/clients/links/' . rawurlencode($email));
    $j = json_decode((string)$b, true);
    return (!empty($j['success']) && is_array($j['obj'])) ? array_values(array_filter($j['obj'], 'is_string')) : [];
}

function op_link_port($l)
{
    if (stripos($l, 'vmess://') === 0) return (int)(json_decode((string)base64_decode(substr($l, 8)), true)['port'] ?? 0);
    return preg_match('~@(?:\[[^\]]+\]|[^:/?#@]+):(\d+)~', $l, $m) ? (int)$m[1] : 0;
}

/** Same link with another address and name. $h null = keep the address. */
function op_link_put($l, $h, $name, $sni = '')
{
    if ($h !== null) $h = trim($h, '[]');
    if (stripos($l, 'vmess://') === 0) {
        $v = json_decode((string)base64_decode(substr($l, 8)), true);
        if (!is_array($v)) return $l;
        if ($h !== null) $v['add'] = $h;
        $v['ps'] = $name;
        if (($v['tls'] ?? '') === 'tls' && ($v['sni'] ?? '') === '' && $sni !== '') $v['sni'] = $sni;
        return 'vmess://' . base64_encode(json_encode($v, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE));
    }
    [$main] = explode('#', $l, 2);
    if ($h !== null) $main = preg_replace_callback('~@(\[[^\]]+\]|[^:/?#@]+):(\d+)~', fn($m) => '@' . (strpos($h, ':') !== false ? "[$h]" : $h) . ':' . $m[2], $main, 1);
    if ($sni !== '' && preg_match('/[?&]security=tls(&|$)/', $main) && !preg_match('/[?&]sni=[^&]/', $main)) $main .= '&sni=' . rawurlencode($sni);
    return $main . '#' . rawurlencode($name);
}

/** wireguard:// link of the panel → the .conf text the official app reads. */
function op_wg_conf($l, $h, $name, $inboundId)
{
    if (!preg_match('~^wireguard://([^@]+)@(\[[^\]]+\]|[^:/?#@]+):(\d+)/?\??([^#]*)~i', $l, $m)) return '';
    parse_str($m[4], $q);
    [$host, $port] = ov_wg_resolve_endpoint($inboundId, $h ?? $m[2], (int)$m[3]);
    if (substr_count($host, ':') > 1 && $host[0] !== '[') $host = "[$host]";
    return ov_wg_build_conf_text($name, rawurldecode($m[1]), str_replace(',', ', ', $q['address'] ?? '10.0.0.2/32'),
        $q['publickey'] ?? '', $host, $port, (int)($q['mtu'] ?? 1280), (int)($q['keepalive'] ?? 15), $q['presharedkey'] ?? '');
}

/** «لینک جدید» for the protocols that do not use the uuid: gives the client a new secret. */
function op_new_secret(array $c, $protocol, array $settings)
{
    $p = strtolower((string)$protocol);
    if ($p === 'shadowsocks') {
        $m = (string)($settings['method'] ?? '');
        $c['password'] = strpos($m, '2022-') === 0 ? base64_encode(random_bytes(strpos($m, 'aes-128') ? 16 : 32)) : bin2hex(random_bytes(12));
    } elseif ($p === 'hysteria' || $p === 'hysteria2') {
        $c['auth'] = bin2hex(random_bytes(16));
    } elseif ($p === 'wireguard') {
        $k = ov_wg_gen_keypair();
        $c['privateKey'] = $k['privateKey'];
        $c['publicKey'] = $k['publicKey'];
    }
    return $c;
}

/** Links of an order; an order that was saved without a usable link is repaired on the way. */
function op_order_links(array $o)
{
    global $connection;
    $l = json_decode((string)($o['link'] ?? ''), true);
    $l = is_array($l) ? array_values(array_filter($l, fn($x) => is_string($x) && trim($x) !== '')) : [];
    if ($l || empty($o['id'])) return $l;
    $l = op_links($o['server_id'], (string)$o['uuid'], $o['protocol'], $o['remark'], 0, '', (int)$o['inbound_id']);
    if ($l) {
        $j = json_encode($l);
        $s = $connection->prepare("UPDATE `orders_list` SET `link` = ? WHERE `id` = ?");
        $s->bind_param('si', $j, $o['id']);
        $s->execute();
        $s->close();
    }
    return $l;
}

/** Keys for a new WireGuard client, and a free address when the inbound also has peers that were added by hand. */
function op_wg_address(array $settings)
{
    $k = ov_wg_gen_keypair();
    $keys = ['privateKey' => $k['privateKey'], 'publicKey' => $k['publicKey']];   // not every panel makes them itself
    $peers = is_array($settings['peers'] ?? null) ? $settings['peers'] : [];
    if (!$peers) return $keys;   // the panel picks one itself
    $used = [];
    foreach (array_merge($peers, is_array($settings['clients'] ?? null) ? $settings['clients'] : []) as $p)
        foreach ((array)($p['allowedIPs'] ?? []) as $ip) $used[strtok((string)$ip, '/')] = true;
    for ($n = 0; $n < 4 * 254; $n++) {
        $ip = '10.0.' . intdiv($n, 254) . '.' . ($n % 254 + 1);
        if ($n > 0 && !isset($used[$ip])) return $keys + ['allowedIPs' => [$ip . '/32']];
    }
    return $keys;
}

/**
 * WireGuard services this bot sold before as bare peers of the inbound: the current panel does not run such peers,
 * so they never connect. Each one becomes a client of the panel, with the same keys. Returns how many were changed.
 */
function op_wg_adopt()
{
    global $connection;
    $n = 0;
    $r = $connection->query("SELECT o.*, p.`volume` pv, p.`limitip` pl FROM `orders_list` o LEFT JOIN `server_plans` p ON p.`id` = o.`fileid` WHERE o.`protocol` = 'wireguard' AND o.`inbound_id` > 0 AND o.`expire_date` > " . time());
    while ($r && ($o = $r->fetch_assoc())) {
        $sid = (int)$o['server_id'];
        $rows = getJson($sid)->obj ?? null;
        if (!is_array($rows) || empty(xui_state($sid)['v3'])) continue;
        foreach ($rows as $row) {
            if ((int)$row->id !== (int)$o['inbound_id'] || strtolower((string)$row->protocol) !== 'wireguard') continue;
            $set = json_decode((string)$row->settings, true) ?: [];
            $peer = null;
            foreach ((array)($set['peers'] ?? []) as $p) if (($p['email'] ?? null) === $o['remark'] && !empty($p['privateKey'])) $peer = $p;
            foreach ((array)($set['clients'] ?? []) as $c) if (($c['email'] ?? null) === $o['remark'] || ($c['id'] ?? null) === $o['uuid']) $peer = null;
            if (!$peer) break;
            $new = ['id' => $o['uuid'], 'email' => $o['remark'], 'enable' => true, 'limitIp' => (int)$o['pl'], 'totalGB' => (int)floor((float)$o['pv'] * 1073741824), 'expiryTime' => (int)$o['expire_date'] * 1000,
                'subId' => RandomString(16), 'privateKey' => $peer['privateKey'], 'publicKey' => $peer['publicKey'], 'allowedIPs' => $peer['allowedIPs']];
            for ($try = 0; $try < 2; $try++) {
                [, $b] = xui_call($sid, 'POST', '/panel/api/clients/add', ['client' => xui_client_body($new), 'inboundIds' => [(int)$row->id]], true);
                if (!empty(json_decode((string)$b, true)['success'])) break;
                unset($new['allowedIPs']);   // the address is taken by now
            }
            if ($try < 2) {
                $n++;
                $hosts = preg_split('/[\s,]+/', trim((string)xui_server($sid)['ip']), -1, PREG_SPLIT_NO_EMPTY);
                $l = op_wg_conf(op_panel_links($sid, $o['remark'])[0] ?? '', $hosts[0] ?? null, $o['remark'], (int)$row->id);
                if ($l !== '') {
                    $j = json_encode([$l]);
                    $s = $connection->prepare("UPDATE `orders_list` SET `link` = ? WHERE `id` = ?");
                    $s->bind_param('si', $j, $o['id']);
                    $s->execute();
                    $s->close();
                }
            }
            break;
        }
    }
    return $n;
}

/** Inbound list as the old code expects it: settings, streamSettings, sniffing as JSON text, with every {} kept as {}. */
function op_inbounds($raw)
{
    $o = json_decode((string)$raw);
    $rows = is_array($o->obj ?? null) ? $o->obj : [];
    foreach ($rows as $r) {
        foreach (['settings', 'streamSettings', 'sniffing', 'allocate'] as $k) {
            if (isset($r->$k) && !is_string($r->$k)) $r->$k = json_encode($r->$k, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
        }
        if (!isset($r->clientStats)) $r->clientStats = [];
    }
    return $rows;
}

/* ------------------------------------------------------------------ «مشخصات کانفیگ»: a service by its link or its id */

/** The secret inside a config link; any other text comes back as it is. */
function op_link_secret($t)
{
    $t = trim((string)$t);
    if (preg_match('~^PrivateKey\s*=\s*([A-Za-z0-9+/=]{40,})~mi', $t, $m)) return $m[1];   // the text of a WireGuard file
    if (preg_match('~^vmess://([A-Za-z0-9+/=_-]+)~', $t, $m)) return trim((string)(json_decode((string)base64_decode(strtr($m[1], '-_', '+/')), true)['id'] ?? ''));
    if (!preg_match('~^([a-z0-9]+)://([^@#?\s]+)@~i', $t, $m)) return $t;
    $u = rawurldecode($m[2]);
    if (strtolower($m[1]) === 'ss') {
        $d = strpos($u, ':') === false ? (string)base64_decode(strtr($u, '-_', '+/')) : $u;
        return strpos($d, ':') === false ? '' : substr((string)strrchr($d, ':'), 1);
    }
    return strtolower($m[1]) === 'tuic' ? explode(':', $u)[0] : $u;
}
/** Does this text look like a link or an id somebody could own? */
function op_lookup_ok($t) { return preg_match('/^\S{10,}$/', op_link_secret($t)) === 1; }

/** Finds the one service that has exactly this secret; the values are the ones both look-up pages show ($num: numbers in GB). */
function op_lookup($text, $num = false)
{
    global $buttonValues;
    $k = op_link_secret($text); $no = ['found' => false, 'isMarzban' => false];
    if (strlen($k) < 10) return $no;
    $size = function ($b) use ($num) { return $num ? sumerize2($b) : sumerize($b); };
    $make = function ($sid, $mz, $name, $on, $up, $down, $total, $end, $loc) use ($size, $buttonValues) {   // $end in seconds
        $left = max(0, $total - $up - $down);
        return ['found' => true, 'isMarzban' => $mz, 'serverId' => $sid, 'remark' => $name, 'state' => $on ? $buttonValues['active'] : $buttonValues['deactive'],
            'upload' => $size($up), 'download' => $size($down), 'totalUsed' => $size($up + $down),
            'total' => $total > 0 ? $size($total) : 'نامحدود', 'leftMb' => $total > 0 ? $size($left) : 'نامحدود',
            'expiryTime' => $end > 0 ? jdate('Y-m-d H:i:s', $end) : ($end < 0 ? 'از اولین اتصال' : 'نامحدود'),
            'expiryDay' => $end > 0 ? max(0, (int)floor(($end - time()) / 86400)) : ($end < 0 ? (int)round(-$end / 86400) : 'نامحدود'), 'configLocation' => $loc];
    };
    foreach (ov_q('SELECT id, type FROM server_config') ?: [] as $s) {
        $sid = (int)$s['id'];
        if ($s['type'] === 'marzban') {
            foreach ((array)(getMarzbanJson($sid)->users ?? []) as $u) {
                $hit = false;
                foreach ((array)($u->proxies ?? $u->proxy_settings ?? []) as $x) if (is_object($x) && in_array($k, [$x->id ?? '', $x->password ?? '', $x->auth ?? ''], true)) $hit = true;
                if ($hit) return $make($sid, true, $u->username, in_array($u->status ?? '', ['active', 'on_hold'], true), 0, (float)($u->used_traffic ?? 0), (float)($u->data_limit ?? 0),
                    ($u->status ?? '') === 'on_hold' ? -(int)($u->on_hold_expire_duration ?? 0) : (int)($u->expire ?? 0), ['remark' => $u->username, 'uuid' => $k, 'marzban' => true]);
            }
            continue;
        }
        foreach ((array)(getJson($sid)->obj ?? []) as $row) {
            foreach (json_decode((string)($row->settings ?? ''), true)['clients'] ?? [] as $c) {
                $ids = array_values(array_unique(array_filter([$c['id'] ?? '', $c['password'] ?? '', $c['auth'] ?? ''])));
                if (!in_array($k, $ids, true) && ($c['privateKey'] ?? '') !== $k) continue;
                $o = null;
                foreach ($ids as $i) if ($o = ov_q('SELECT uuid, inbound_id, remark FROM orders_list WHERE uuid=? AND server_id=? AND status=1 ORDER BY id DESC LIMIT 1', 'si', (string)$i, $sid)[0] ?? null) break;
                $uuid = $o['uuid'] ?? ($ids[0] ?? ''); $email = (string)($c['email'] ?? '');
                $own = $o ? (int)$o['inbound_id'] === 0 : ((float)($c['totalGB'] ?? 0) == 0 && (float)($c['expiryTime'] ?? 0) == 0 && ((float)$row->total > 0 || (float)$row->expiryTime != 0));   // an inbound of its own
                $st = null;
                foreach ((array)($row->clientStats ?? []) as $x) if (($x->email ?? null) === $email) { $st = $x; break; }
                if ($own || !$st) return $make($sid, false, $o['remark'] ?? ($row->remark ?: $email), !empty($row->enable), (float)$row->up, (float)$row->down, (float)$row->total,
                    $row->expiryTime / 1000, ['uuid' => $uuid, 'remark' => $row->remark]);
                return $make($sid, false, $email, !empty($row->enable) && !empty($st->enable) && ($c['enable'] ?? true), (float)$st->up, (float)$st->down, (float)($c['totalGB'] ?? 0),
                    ($c['expiryTime'] ?? 0) / 1000, ['id' => $row->id, 'remark' => $email, 'uuid' => $uuid]);
            }
        }
    }
    return $no;
}
''',
    'settings/op_fix.php': r'''<?php
/** Small helpers for the sales bot. */

/** Name of the server a settings button is about (the number in its match). */
function op_server_name($match)
{
    global $connection;
    $id = 0;
    foreach (array_slice((array)$match, 1) as $m) if (ctype_digit((string)$m)) { $id = (int)$m; break; }
    if (!$id) return '';
    $s = $connection->prepare("SELECT `title`, `flag` FROM `server_info` WHERE `id` = ?");
    $s->bind_param('i', $id);
    $s->execute();
    $r = $s->get_result()->fetch_assoc();
    $s->close();
    return $r ? htmlspecialchars(trim($r['flag'] . ' ' . $r['title']), ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') : '';
}

/** The saved invite banner; the one that came with the bot (its picture belongs to another bot) becomes a text. */
function op_invite($value)
{
    $b = json_decode((string)$value, true);
    $photo = is_array($b) && ($b['type'] ?? '') === 'photo' && !empty($b['file_id']) && strpos($b['file_id'], 'AgACAgQAAxkBAAJRKWRtX3wObRa3qAR') !== 0;
    if ($photo || (is_array($b) && trim((string)($b['text'] ?? '')) !== '')) return $b;
    return ['type' => 'text', 'text' => "🔰 اینترنت پرسرعت و پایدار، با تحویل فوری و پشتیبانی.\n✅ از لینک زیر وارد ربات شو و سرویس خودت رو بگیر:\n\n🔗 LINK"];
}

/** A «منوی اصلی» button that only goes one step back is called «برگشت»; no button is left without a text. */
function op_back_labels($markup)
{
    global $buttonValues;
    $main = $buttonValues['back_to_main'] ?? '';
    $back = $buttonValues['back_button'] ?? '';
    if ($main === '' || $back === '') return $markup;
    $k = is_string($markup) ? json_decode($markup, true) : $markup;
    if (!is_array($k) || empty($k['inline_keyboard'])) return $markup;
    $hit = false;
    foreach ($k['inline_keyboard'] as &$row) {
        if (!is_array($row)) continue;
        foreach ($row as &$b) {
            if (is_array($b) && isset($b['text']) && (string)$b['text'] === '') { $b['text'] = '—'; $hit = true; }   // Telegram refuses the whole message because of one empty button
            if (is_array($b) && ($b['text'] ?? '') === $main && !empty($b['callback_data']) && $b['callback_data'] !== 'mainMenu') { $b['text'] = $back; $hit = true; }
        }
        unset($b);
    }
    unset($row);
    if (!$hit) return $markup;
    return is_string($markup) ? json_encode($k, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES) : $k;
}

/** The inbounds of a server, for the step that asks for one: «12 · name · vless · 443». */
function op_inbound_list($sid)
{
    $rows = getJson((int)$sid)->obj ?? null;
    if (!is_array($rows) || !$rows) return '';
    $t = '';
    foreach (array_slice($rows, 0, 40) as $r) {
        $t .= "\n<code>" . (int)$r->id . "</code>  " . htmlspecialchars(mb_substr((string)$r->remark, 0, 28), ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') . "  (" . $r->protocol . "، " . (int)$r->port . ")";
    }
    return "\n\n<blockquote expandable>" . trim($t) . "</blockquote>";
}

/** Protocols a plan can have. */
function op_plan_protocol_ok($p, $shared)
{
    return in_array($p, $shared ? ['vless', 'vmess', 'trojan', 'shadowsocks', 'hysteria', 'wireguard'] : ['vless', 'vmess', 'trojan'], true);
}

/** A wrong discount code: the person can simply send another one. */
function op_bad_code()
{
    global $mainValues, $cancelKey;
    sendMessage(rtrim($mainValues['not_valid_discount_code'] ?? '⚠️ این کد تخفیف معتبر نیست.') . "\n\nکد دیگری بفرستید یا دکمه انصراف را بزنید.", $cancelKey);
    exit;
}

/** The panel's words for «name taken» / «port taken» as the bot's retries know them. */
function op_panel_msg(array $a)
{
    $m = (string)($a['msg'] ?? '');
    if (preg_match('/email already in use|duplicate email/i', $m) && strpos($m, 'Duplicate email') === false) $a['msg'] = 'Duplicate email: ' . $m;
    elseif (preg_match('/port \d+ .*already used|port .*already exists|address already in use/i', $m) && strpos($m, 'Port already exists') === false) $a['msg'] = 'Port already exists: ' . $m;
    return $a;
}

/** New end time (ms) of a service that gets more days: 0 = never ends and stays so, below 0 = days that start at the first use. */
function op_extend($end, $add)
{
    if ((float)$end == 0) return 0;
    return $end < 0 ? $end - $add : max($end, floor(microtime(true) * 1000)) + $add;
}

/** Telegram could not read the markup of a text (a name or a message with < _ * in it): the same message once more as plain text. */
function op_plain_retry($method, $datas, $res)
{
    if (!is_object($res) || !empty($res->ok) || (int)($res->error_code ?? 0) !== 400 || stripos((string)($res->description ?? ''), "can't parse") === false) return $res;
    $k = isset($datas['text']) ? 'text' : 'caption';
    if (!isset($datas[$k])) return $res;
    if (strtolower((string)($datas['parse_mode'] ?? '')) === 'html') $datas[$k] = html_entity_decode((string)preg_replace('~</?(?:b|strong|i|em|u|ins|s|strike|del|a|code|pre|blockquote|tg-spoiler|tg-emoji|span)\b[^<>]*>~i', '', (string)$datas[$k]), ENT_QUOTES | ENT_HTML5, 'UTF-8');
    unset($datas['parse_mode']);
    return overal_bot_call($method, $datas);
}
/** Ticket texts stored by older versions carry backslashes. */
function op_ticket_text($t) { return str_replace(['\\/', "\\'", '\\#'], ['/', "'", '#'], (string)$t); }

/** What a gift changes on a service with these limits (nothing on an unlimited one): [MB, days]. */
function op_gift($total, $end, $mb, $days) { return [(float)$total > 0 ? (float)$mb : 0, (float)$end != 0 ? (float)$days : 0]; }
function op_gift_text($mb, $days) { return implode(' و ', array_filter([$mb != 0 ? "$mb مگابایت حجم" : '', $days != 0 ? "$days روز زمان" : ''])); }
''',
    'settings/op_move.php': r'''<?php
/** Services of a customer: who may touch them, moving one to another server, answers of a failed delete. */

/** Buttons that carry the number of a service work only for its owner (and the bot's admins). */
function op_own_gate($data)
{
    global $from_id;
    $data = (string)$data;
    if ($data === '' || ov_is_admin()) return;
    if (preg_match('/^(?:closeTicket|replySupport|latestMsg|rate)_(\d+)/', $data, $m)) {   // tickets
        $t = ov_q("SELECT user_id FROM chats WHERE id=?", 'i', (int)$m[1]);
        if (!$t || (string)$t[0]['user_id'] !== (string)$from_id) { alert('این تیکت پیدا نشد', true); exit; }
        return;
    }
    if (!preg_match('/(?:changeNetworkType|changeAccProtocol)\d+_(\d+)/', $data, $m)   // the first number is the plan
        && !preg_match('/(?:DeleteConfig|deleteMyConfig|ConnectionLink|renewAccount|increaseADay|increaseAVolume|switchLocation|selectPlanDayIncrease|increaseVolumePlan)(\d+)/', $data, $m)
        && !preg_match('/switchServer\d+_(\d+)/', $data, $m)) return;
    $o = ov_q("SELECT userid FROM orders_list WHERE id=?", 'i', (int)$m[1]);
    if (!$o || (string)$o[0]['userid'] !== (string)$from_id) { alert(ov_mv('no_order_found', 'سفارشی یافت نشد'), true); exit; }
}

/** Result of deleteClient()/deleteInbound() as numbers; when the panel does not answer the service is kept and the person is told. */
function op_deleted($r)
{
    if (is_array($r)) return $r;
    if ($r === null || (is_object($r) && ($r->msg ?? '') === 'client not found')) return ['total' => 0, 'up' => 0, 'down' => 0, 'expiryTime' => 0];   // it is no longer on the panel
    alert('🔻 سرور این سرویس الان جواب نمی‌دهد؛ چیزی حذف نشد. چند دقیقه بعد دوباره امتحان کنید.', true);
    exit;
}

/** Servers a service of server $sid can move to are of the same kind (x-ui ↔ x-ui, Marzban ↔ Marzban, PasarGuard ↔ PasarGuard). */
function op_server_kind($sid)
{
    $s = xui_server($sid);
    if (!$s) return '';
    return $s['type'] === 'marzban' ? (ov_is_pg($sid) ? 'pg' : 'marzban') : 'xui';
}
function op_switch_targets($sid)
{
    $k = op_server_kind($sid);
    $o = [];
    foreach (ov_q("SELECT id, title, flag FROM server_info WHERE active=1 AND state=1 AND ucount>0 AND id<>? ORDER BY id", 'i', (int)$sid) as $s)
        if (op_server_kind($s['id']) === $k && ov_server_allowed($s['id'])) $o[] = $s;
    return $o;
}

/** Where a shared service goes on the new server: the inbound of the plan most like its own, else an inbound that is the same there. */
function op_target_inbound($sid, array $o, $from)
{
    $rows = getJson($sid)->obj ?? null;
    if (!is_array($rows)) return null;
    $by = [];
    foreach ($rows as $r) if (!empty($r->enable)) $by[(int)$r->id] = $r;
    $net = fn($r) => json_decode((string)($r->streamSettings ?? ''), true)['network'] ?? '';
    $proto = strtolower((string)$from->protocol);
    $plan = ov_q("SELECT title, catid, volume, days FROM server_plans WHERE id=?", 'i', (int)$o['fileid'])[0] ?? [];
    $best = null; $score = -1;
    foreach (ov_q("SELECT inbound_id, title, catid, volume, days FROM server_plans WHERE server_id=? AND active=1 AND inbound_id>0 AND rahgozar=?", 'ii', (int)$sid, (int)$o['rahgozar']) as $p) {
        $r = $by[(int)$p['inbound_id']] ?? null;
        if (!$r) continue;
        $s = (strtolower((string)$r->protocol) === $proto ? 16 : 0) + ($net($r) === $net($from) ? 8 : 0) + ($p['title'] === ($plan['title'] ?? null) ? 4 : 0) + ($p['catid'] == ($plan['catid'] ?? -1) ? 2 : 0) + ($p['volume'] == ($plan['volume'] ?? -1) ? 1 : 0);
        if ($s > $score) { $best = $r; $score = $s; }
    }
    if ($best) return $best;
    foreach ($by as $r) if (strtolower((string)$r->protocol) === $proto && $net($r) === $net($from) && ($r->remark === $from->remark || (int)$r->id === (int)$from->id)) return $r;
    return null;
}

function op_switch($sid, $oid)
{
    global $connection, $from_id, $message_id, $botState, $buttonValues;
    $o = ov_q("SELECT * FROM orders_list WHERE id=?", 'i', $oid)[0] ?? null;
    if (!$o) { alert('این سرویس پیدا نشد.', true); return; }
    $from = (int)$o['server_id'];
    $no = function ($t) use ($from_id, $oid) {
        $meta = ov_meta($from_id);   // a move that did not happen does not count for the limit
        if (isset($meta['switch'][$oid])) { unset($meta['switch'][$oid]); ov_meta_put($from_id, $meta); }
        alert($t, true);
    };
    $new = null;
    foreach (op_switch_targets($from) as $s) if ((int)$s['id'] === $sid) $new = $s;
    if (!$new) return $no('این سرور الان برای تغییر لوکیشن در دسترس نیست.');
    $old = (string)$o['remark'];
    $pre = ov_q("SELECT remark FROM server_info WHERE id=?", 'i', $sid)[0]['remark'] ?? '';
    $name = ($botState['remark'] ?? '') === 'digits' ? $pre . '-' . rand(10000, 99999) : $pre . '-' . $o['userid'] . '-' . rand(1111, 99999);
    $busy = '🔻 سرور جواب نداد؛ لوکیشن عوض نشد و سرویس شما سر جایش است. چند دقیقه بعد دوباره امتحان کنید.';
    $set = ['server_id' => $sid, 'remark' => $name];
    $left = fn($total, $used) => $total > 0 ? max(1, (int)$total - (int)$used) : 0;

    if (op_server_kind($from) !== 'xui') {
        $u = getMarzbanUser($from, $old);
        if (!is_object($u) || !isset($u->username)) return $no($busy);
        $exp = is_numeric($u->expire ?? null) ? (int)$u->expire : (int)strtotime((string)($u->expire ?? ''));
        if (($u->status ?? '') === 'limited' || ($exp > 0 && $exp < time())) return $no('⚠️ سرویس شما غیرفعال است؛ ابتدا آن را تمدید کنید.');
        $p = ov_q("SELECT volume, days, catid FROM server_plans WHERE id=?", 'i', (int)$o['fileid'])[0] ?? ['volume' => 0, 'days' => 0, 'catid' => 0];
        $pid = (int)(ov_q("SELECT id FROM server_plans WHERE server_id=? AND active=1 ORDER BY (volume=?) DESC, (days=?) DESC, (catid=?) DESC, id LIMIT 1", 'idii', $sid, (float)$p['volume'], (int)$p['days'], (int)$p['catid'])[0]['id'] ?? 0);
        if (!$pid) return $no('روی این سرور هنوز پلنی ساخته نشده است؛ سرور دیگری را انتخاب کنید.');
        $vol = $left((float)($u->data_limit ?? 0), (float)($u->used_traffic ?? 0)) / 1073741824;
        $r = addMarzbanUser($sid, $name, $vol, $exp > 0 ? ($exp - time()) / 86400 : 0, $pid);
        if (empty($r->success)) { error_log('switch: ' . json_encode($r, JSON_UNESCAPED_UNICODE)); return $no($busy); }
        $set['uuid'] = $set['token'] = str_replace('/sub/', '', (string)$r->sub_link);
        $set['link'] = json_encode($r->vray_links);
        deleteMarzban($from, $old);
    } else {
        [$row, $c] = op_find_client($from, (string)$o['uuid'], $old, (int)$o['inbound_id']);
        if (!$row) return $no(getJson($from)->success ?? false ? 'این سرویس روی سرور فعلی پیدا نشد؛ به پشتیبانی پیام دهید.' : $busy);
        $flow = ov_q("SELECT flow FROM server_plans WHERE id=?", 'i', (int)$o['fileid'])[0]['flow'] ?? 'None';
        if ((int)$o['inbound_id'] > 0) {
            $st = null;
            foreach ((array)$row->clientStats as $x) if (($x->email ?? '') === $c['email']) $st = $x;
            $total = (int)($c['totalGB'] ?? 0); $used = (int)($st->up ?? 0) + (int)($st->down ?? 0); $exp = (int)($c['expiryTime'] ?? 0);
            if (($total > 0 && $used >= $total) || ($exp > 0 && $exp < time() * 1000)) return $no('⚠️ سرویس شما غیرفعال است؛ ابتدا آن را تمدید کنید.');
            $to = op_target_inbound($sid, $o, $row);
            if (!$to) return $no(getJson($sid)->success ?? false ? 'روی این سرور هنوز سرویسی از این نوع ساخته نشده است؛ سرور دیگری را انتخاب کنید.' : $busy);
            $proto = strtolower((string)$to->protocol);
            $id = (string)$o['uuid'];
            if ($proto === 'trojan' || !preg_match('/^[0-9a-f-]{36}$/i', $id)) $id = generateRandomString(42, $proto);
            $arr = [$proto === 'trojan' ? 'password' : 'id' => $id, 'email' => $name, 'enable' => true, 'limitIp' => (int)($c['limitIp'] ?? 0),
                'totalGB' => $left($total, $used), 'expiryTime' => $exp, 'subId' => RandomString(16)];
            if ($proto === 'vless' && (xui_server($sid)['reality'] ?? '') === 'true' && $flow !== 'None' && $flow !== '') $arr['flow'] = $flow;
            $r = addInboundAccount($sid, '', (int)$to->id, 1, $name, 0, 1, $arr);
            if (!is_object($r) || empty($r->success)) { error_log('switch: ' . json_encode($r, JSON_UNESCAPED_UNICODE)); return $no($busy); }
            $net = json_decode((string)($to->streamSettings ?? ''), true)['network'] ?? 'tcp';
            $l = getConnectionLink($sid, $id, $proto, $name, (int)$to->port, $net, (int)$to->id, !empty($o['rahgozar']));
            $set += ['uuid' => $id, 'inbound_id' => (int)$to->id, 'protocol' => $proto, 'link' => json_encode($l)];
            deleteClient($from, (int)$o['inbound_id'], (string)$o['uuid'], 1);
        } else {
            $total = (int)$row->total; $used = (int)$row->up + (int)$row->down; $exp = (int)$row->expiryTime;
            if (($total > 0 && $used >= $total) || ($exp > 0 && $exp < time() * 1000)) return $no('⚠️ سرویس شما غیرفعال است؛ ابتدا آن را تمدید کنید.');
            $proto = strtolower((string)$row->protocol);
            $s = json_decode((string)$row->streamSettings, true) ?: [];
            $net = $s['network'] ?? 'tcp'; $sec = $s['security'] ?? 'none';
            $id = (string)$o['uuid']; $port = (int)$row->port; $r = null;
            for ($i = 0; $i < 3; $i++) {
                $r = addUser($sid, $id, $proto, $port, $exp, $name, $left($total, $used) / 1073741824, $net, $sec, !empty($o['rahgozar']), (int)$o['fileid']);
                if (is_object($r) && !empty($r->success)) break;
                $port = rand(10000, 60000);   // the port is taken on the new server
            }
            if (!is_object($r) || empty($r->success)) { error_log('switch: ' . json_encode($r, JSON_UNESCAPED_UNICODE)); return $no($busy); }
            $set['link'] = json_encode(getConnectionLink($sid, $id, $proto, $name, $port, $net, 0, !empty($o['rahgozar'])));
            deleteInbound($from, (string)$o['uuid'], 1);
        }
    }
    $sql = implode(', ', array_map(fn($k) => "`$k` = ?", array_keys($set)));
    ov_q("UPDATE orders_list SET $sql WHERE id = " . (int)$oid, str_repeat('s', count($set)), ...array_map('strval', array_values($set)));
    ov_q("UPDATE server_info SET ucount = ucount + 1 WHERE id=?", 'i', $from);
    ov_q("UPDATE server_info SET ucount = ucount - 1 WHERE id=?", 'i', $sid);
    editText($message_id, "📍 لوکیشن سرویس <b>" . htmlspecialchars($old) . "</b> به «" . htmlspecialchars(trim($new['flag'] . ' ' . $new['title'])) . "» عوض شد.\n\nنام جدید سرویس: <code>" . htmlspecialchars($name) . "</code>\nلینک قبلی دیگر کار نمی‌کند؛ لینک جدید را از مشخصات سرویس بردارید (اگر با لینک ساب وصل می‌شوید، فقط ساب را بروز کنید).",
        json_encode(['inline_keyboard' => [[['text' => '📄 مشخصات و لینک جدید', 'callback_data' => 'orderDetails' . (int)$oid]], [['text' => $buttonValues['back_to_main'], 'callback_data' => 'mainMenu']]]]), 'HTML');
}
''',
    'settings/op_own.php': r'''<?php
/**
 * «پلن اختصاصی»: a service with an inbound of its own. The old code writes the inbound by hand and knows only tcp, ws
 * and grpc; everything else ended in broken JSON («invalid character '}'»), Trojan got no password, and WireGuard
 * cannot be sold like that at all: it is a client of an inbound that is already on the panel.
 */

/** Stream settings of a new inbound. */
function op_own_stream($net, $sec, $tls)
{
    $net = strtolower((string)$net);
    $kind = ['httpupgrade' => 'httpupgrade', 'splithttp' => 'xhttp', 'xhttp' => 'xhttp', 'http' => 'xhttp', 'h2' => 'xhttp', 'kcp' => 'kcp', 'ws' => 'ws', 'grpc' => 'grpc'][$net] ?? 'tcp';   // quic and udp are gone from Xray
    $s = ['network' => $kind, 'security' => 'none'];
    if ($sec === 'tls' && $kind !== 'kcp') { $s['security'] = 'tls'; $s['tlsSettings'] = is_string($tls) ? (json_decode($tls) ?: new stdClass) : $tls; }
    $none = new stdClass;
    $s += ['httpupgrade' => ['httpupgradeSettings' => ['path' => '/', 'host' => '', 'headers' => $none]],
        'xhttp' => ['xhttpSettings' => ['path' => '/', 'host' => '', 'mode' => 'auto']],
        'kcp' => ['kcpSettings' => ['mtu' => 1350, 'tti' => 20, 'uplinkCapacity' => 5, 'downlinkCapacity' => 20, 'congestion' => false, 'readBufferSize' => 2, 'writeBufferSize' => 2]],
        'ws' => ['wsSettings' => ['path' => '/', 'host' => '', 'headers' => $none]],
        'grpc' => ['grpcSettings' => ['serviceName' => '']],
        'tcp' => ['tcpSettings' => ['header' => ['type' => 'none']]]][$kind];
    return json_encode($s, JSON_UNESCAPED_SLASHES);
}

/** The form of a new inbound, just before it goes to the panel. */
function op_own_inbound(array $d, $net, $sec, $tls)
{
    if (json_decode((string)($d['streamSettings'] ?? '')) === null || !in_array(strtolower((string)$net), ['tcp', 'ws', 'grpc'], true)) $d['streamSettings'] = op_own_stream($net, $sec, $tls);
    if ($d['protocol'] === 'trojan' && is_array($set = json_decode((string)$d['settings'], true)) && !empty($set['clients'])) {
        foreach ($set['clients'] as &$c) if (empty($c['password']) && !empty($c['id'])) { $c['password'] = $c['id']; unset($c['id']); }
        unset($c, $set['decryption']);
        $d['settings'] = json_encode($set, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
    }
    return $d;
}

/** The WireGuard inbound of a server: [id, name, how many there are]; id 0 when there is none, null when the panel does not answer, false for Marzban. */
function op_wg_inbound($sid)
{
    if ((xui_server($sid)['type'] ?? '') === 'marzban') return false;
    $j = json_decode((string)xui_legacy((int)$sid, '/panel/inbound/list', []), true);
    if (empty($j['success']) || !is_array($j['obj'] ?? null)) return null;
    $wg = array_values(array_filter($j['obj'], fn($r) => strtolower((string)($r['protocol'] ?? '')) === 'wireguard'));
    usort($wg, fn($a, $b) => [empty($a['enable']), (int)$a['id']] <=> [empty($b['enable']), (int)$b['id']]);
    return $wg ? [(int)$wg[0]['id'], (string)$wg[0]['remark'], count($wg)] : [0, '', 0];
}

/** What is missing when a WireGuard plan has no inbound. */
function op_wg_why($wg)
{
    if ($wg === null) return 'پنل این سرور جواب نداد؛ آدرس و رمز پنل را در بخش «سرورها» بررسی کنید.';
    if (!$wg[0]) return 'روی پنل این سرور اینباند وایرگارد نیست. اول یک اینباند WireGuard در پنل بسازید، بعد پلن را ذخیره کنید.';
    return 'این سرور ' . $wg[2] . ' اینباند وایرگارد دارد؛ یکی را از لیست اینباندها انتخاب کنید. این لیست در سربرگ «پلن اشتراکی» است.';
}

/** WireGuard plans that were saved without an inbound are put on the WireGuard inbound of their server. */
function op_wg_plans()
{
    global $connection, $admin;
    $r = $connection->query("SELECT `id`, `title`, `server_id` FROM `server_plans` WHERE `protocol` = 'wireguard' AND `inbound_id` = 0 AND `title` <> '' AND (`active` = 1 OR `step` = 10) AND `server_id` IN (SELECT `id` FROM `server_config` WHERE `type` <> 'marzban') LIMIT 50");
    $rows = $r ? $r->fetch_all(MYSQLI_ASSOC) : [];
    if (!$rows) return 0;
    $f = OVERAL_DATA . '/op_wg.txt';
    if (time() - (int)@file_get_contents($f) < 120) return 0;   // the server had none a moment ago
    $n = 0;
    foreach ($rows as $p) {
        $wg = op_wg_inbound($p['server_id']);
        if (!$wg || !$wg[0]) { @file_put_contents($f, time()); continue; }
        $s = $connection->prepare("UPDATE `server_plans` SET `inbound_id` = ?, `type` = 'udp', `acount` = IF(`acount` < 1, 1000, `acount`) WHERE `id` = ? AND `inbound_id` = 0");
        $s->bind_param('ii', $wg[0], $p['id']);
        $s->execute();
        $hit = $s->affected_rows > 0;
        $s->close();
        if (!$hit) continue;
        $n++;
        $e = fn($t) => htmlspecialchars((string)$t, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
        sendMessage("🔧 <b>پلن وایرگارد اصلاح شد</b>\n\nپلن «" . $e($p['title']) . "» اینباند نداشت و خریدش خطا می‌داد. حالا روی اینباند <b>" . $e($wg[1] ?: '#' . $wg[0]) . "</b> (آیدی {$wg[0]}) است و از «پلن اشتراکی» قابل ویرایش است."
            . ($wg[2] > 1 ? "\n\nاین سرور {$wg[2]} اینباند وایرگارد دارد؛ اگر دیگری را می‌خواهید، از پنل وب عوضش کنید." : ''), null, 'HTML', $admin);
    }
    return $n;
}

/** Settings of a service that keeps its network (grpc) but changes its protocol: the client gets the new secret in the right place. */
function op_same_settings($settings, $secret, $protocol)
{
    $s = json_decode((string)$settings, true);
    if (!is_array($s) || empty($s['clients'][0])) return $settings;
    unset($s['clients'][0]['id'], $s['clients'][0]['password'], $s['clients'][0]['flow'], $s['clients'][0]['security']);
    $s['clients'][0][$protocol === 'trojan' ? 'password' : 'id'] = $secret;
    if ($protocol === 'vless') $s['decryption'] = 'none'; else unset($s['decryption'], $s['encryption']);
    return json_encode($s, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
}
''',
}
BOT_EDITS = [
    ('config.php', 'include_once __DIR__ . "/core/welcome.php";\n', 'include_once __DIR__ . "/core/welcome.php";\n@include_once __DIR__ . "/settings/op_join.php";\n'),
    ('config.php', '@include_once __DIR__ . "/settings/op_join.php";\n', '@include_once __DIR__ . "/settings/op_join.php";\n@include_once __DIR__ . "/settings/op_links.php";\n@include_once __DIR__ . "/settings/op_fix.php";\n@include_once __DIR__ . "/settings/op_move.php";\n'),
    ('config.php', "    foreach (ov_lock_channels() as $__ch) {\n        $__st = bot('getChatMember', ['chat_id' => $__ch, 'user_id' => $from_id])->result->status ?? '';\n        if ($__st === 'left' || $__st === 'kicked') { $channelLock = $__ch; $joniedState = $__st; break; }\n    }\n", "    if (function_exists('op_join_left')) { $opLeft = op_join_left($from_id); if ($opLeft) { $channelLock = $opLeft[0]; $joniedState = 'left'; } }\n    else foreach (ov_lock_channels() as $__ch) {\n        $__st = bot('getChatMember', ['chat_id' => $__ch, 'user_id' => $from_id])->result->status ?? '';\n        if ($__st === 'left' || $__st === 'kicked') { $channelLock = $__ch; $joniedState = $__st; break; }\n    }\n"),
    ('bot.php', 'if(preg_match("/^haveJoined(.*)/",$data,$match)){\n    if ($joniedState== "kicked"', 'if (isset($opLeft) && ($opGo = op_join_gate($opLeft, $data ?? \'\', $text ?? \'\')) !== null) { $text = $opGo; $data = null; }\nelseif(preg_match("/^haveJoined(.*)/",$data,$match)){\n    if ($joniedState== "kicked"'),
    ('bot.php', '        $txt .= "\\n ❗ $channelLock \\n";\n', '        if ($channelLock !== \'\') $txt .= "\\n ❗ $channelLock \\n";\n'),
    ('settings/ov_admin2.php', "    foreach (ov_lock_channels() as $i => $c) $rows[] = [['text' => '❌', 'callback_data' => 'ovChLDel' . $i], ['text' => $c, 'callback_data' => 'overalch']];\n", "    $opNote = '';\n    if (function_exists('op_join_admin')) [$rows, $opNote] = op_join_admin();\n    else foreach (ov_lock_channels() as $i => $c) $rows[] = [['text' => '❌', 'callback_data' => 'ovChLDel' . $i], ['text' => $c, 'callback_data' => 'overalch']];\n"),
    ('settings/ov_admin2.php', 'باید عضو همه این کانال\u200cها باشد تا بتواند از ربات استفاده کند.", ov_kb($rows)];', 'باید عضو همه این کانال\u200cها باشد تا بتواند از ربات استفاده کند." . $opNote, ov_kb($rows)];'),
    ('config.php', "function setUser($value = 'none', $field = 'step'){\n    global $connection, $from_id, $username, $first_name;\n", 'function setUser($value = \'none\', $field = \'step\', $uid = null){\n    global $connection, $from_id, $username, $first_name;\n    if ($uid !== null && in_array($field, [\'step\', \'temp\', \'wallet\', \'phone\', \'is_agent\', \'agent_date\', \'discount_percent\', \'freetrial\'], true)) {\n        $stmt = $connection->prepare("UPDATE `users` SET `$field` = ? WHERE `userid` = ?");\n        $stmt->bind_param("si", $value, $uid);\n        $stmt->execute();\n        $stmt->close();\n        return;\n    }\n'),
    ('config.php', 'function getFileUrl($fileid){\n', 'function getFileUrl($fileid){\n    global $botToken;\n'),
    ('config.php', 'substr(md5(time()),5,15) : generateUID();', 'substr(bin2hex(random_bytes(8)),0,15) : generateUID();'),
    ('config.php', "foreach($discounts['plans'] as $planId=>$discount){", "foreach(($discounts['plans'] ?? []) ?: [] as $planId=>$discount){"),
    ('config.php', "foreach($discounts['servers'] as $serverId=>$discount){", "foreach(($discounts['servers'] ?? []) ?: [] as $serverId=>$discount){"),
    ('config.php', '    $normal = $discounts[\'normal\'];\n    $keys[] = [[\'text\'=>" ",\'callback_data\'=>"overalch"],', '    $normal = $discounts[\'normal\'] ?? 0;\n    $keys[] = [[\'text\'=>" ",\'callback_data\'=>"overalch"],'),
    ('config.php', '    $orig = _ov_orig_getConnectionLink($server_id, $uniqid, $protocol, $remark, $port, $netType, $inbound_id, $rahgozar,', "    if (!$rahgozar && function_exists('op_links')) {\n        $op = op_links($server_id, $uniqid, $protocol, $remark, $port, $netType, $inbound_id);\n        if ($op) return $op;\n    }\n    $orig = _ov_orig_getConnectionLink($server_id, $uniqid, $protocol, $remark, $port, $netType, $inbound_id, $rahgozar,"),
    ('config.php', "            : (!empty($srv['sni']) ? trim((string)$srv['sni']) : (string)($rs['serverNames'][0] ?? ''));", "            : (string)(($rs['serverNames'][0] ?? '') ?: trim((string)$srv['sni']));"),
    ('config.php', "            : (!empty($srv['sni']) ? trim((string)$srv['sni']) : (string)($tls['serverName'] ?? ($tset['serverName'] ?? '')));", "            : (string)(($tset['serverName'] ?? '') ?: (($tls['serverName'] ?? '') ?: trim((string)$srv['sni'])));"),
    ('config.php', "    else $settings['clients'][0]['id'] = $newUuid;\n", "    else $settings['clients'][0]['id'] = $newUuid;\n    if (function_exists('op_new_secret')) $settings['clients'][0] = op_new_secret($settings['clients'][0], $protocol, $settings);\n"),
    ('config.php', "    else $settings['clients'][$client_key]['id'] = $newUuid;\n", "    else $settings['clients'][$client_key]['id'] = $newUuid;\n    if (function_exists('op_new_secret')) $settings['clients'][$client_key] = op_new_secret($settings['clients'][$client_key], $protocol, $settings);\n"),
    ('settings/xui_compat.php', "'reset', 'security', 'auth', 'limitHwid'];", "'reset', 'security', 'auth', 'limitHwid', 'privateKey', 'publicKey', 'preSharedKey', 'allowedIPs'];"),
    ('config.php', "    if (strtolower((string)$protocol) === 'wireguard') {\n        $kp = ov_wg_gen_keypair();", "    if (strtolower((string)$protocol) === 'wireguard' && empty(xui_state($server_id)['v3'])) {\n        $kp = ov_wg_gen_keypair();"),
    ('config.php', "        $settings['clients'][] = $newClient;\n    }elseif(is_array($newarr)) $settings['clients'][] = $newarr;\n\n    $settings['clients'] = array_values($settings['clients']);\n    $settings = json_encode($settings);\n\n    $dataArr = array('up' => $row->up,'down' => $row->down,'total' => $row->total,'remark' => $row->remark,'enable' => 'true',", "        if (strtolower((string)$protocol) === 'wireguard') $newClient += op_wg_address($settings);\n        $settings['clients'][] = $newClient;\n    }elseif(is_array($newarr)){\n        if (strtolower((string)$protocol) === 'wireguard') $newarr += op_wg_address($settings);\n        $settings['clients'][] = $newarr;\n    }\n\n    $settings['clients'] = array_values($settings['clients']);\n    $settings = json_encode($settings);\n\n    $dataArr = array('up' => $row->up,'down' => $row->down,'total' => $row->total,'remark' => $row->remark,'enable' => 'true',"),
    ('config.php', "            if (strtolower((string)$protocol) === 'wireguard') {\n        if (!empty($GLOBALS['__ovLastWgConf']['conf']) && ($GLOBALS['__ovLastWgConf']['remark'] === (string)$remark || $GLOBALS['__ovLastWgConf']['uniqid'] === (string)$uniqid)) {\n            return [$GLOBALS['__ovLastWgConf']['conf']];\n        }\n        $wgRows = getJson($server_id)->obj ?? [];\n        foreach ((array)$wgRows as $wRow) {\n            if ((int)$inbound_id > 0 && (int)$wRow->id !== (int)$inbound_id) continue;\n            if (strtolower((string)($wRow->protocol ?? '')) !== 'wireguard') continue;\n            $ws = json_decode((string)$wRow->settings, true);\n            $srvPub = trim((string)($ws['publicKey'] ?? ''));\n            if ($srvPub === '' && !empty($ws['secretKey'])) $srvPub = ov_wg_public_from_private($ws['secretKey']);\n            $peers = is_array($ws['peers'] ?? null) ? $ws['peers'] : [];\n            $picked = null;\n            foreach ($peers as $pp) {\n                if ((string)($pp['email'] ?? '') === (string)$remark || (string)($pp['publicKey'] ?? '') === (string)$uniqid) { $picked = $pp; break; }\n            }\n            if (!$picked && count($peers) > 0) $picked = end($peers);\n            if ($picked) {\n                $clAddr = is_array($picked['allowedIPs'] ?? null) ? ($picked['allowedIPs'][0] ?? '10.0.0.2/32') : '10.0.0.2/32';\n                list($effHost, $effPort) = ov_wg_resolve_endpoint($wRow->id, $server_ip, $wRow->port);\n                return [ov_wg_build_conf_text($remark, $picked['privateKey'] ?? '', $clAddr, $srvPub, $effHost, $effPort, (int)($ws['mtu'] ?? 1280), (int)($picked['keepAlive'] ?? 15), $picked['preSharedKey'] ?? '')];\n            }\n        }\n    }\n    $response = getJson($server_id)->obj;\n            if($inbound_id == 0) {\n                foreach($response as $row){\n                    $clients = json_decode($row->settings)->clients;\n                    if($clients[0]->id == $uuid || $clients[0]->password == $uuid) {\n                        $total = $row->total;\n                        $up = $row->up;\n                        $enable = $row->enable;", '            $response = getJson($server_id)->obj;\n            if($inbound_id == 0) {\n                foreach($response as $row){\n                    $clients = json_decode($row->settings)->clients;\n                    if($clients[0]->id == $uuid || $clients[0]->password == $uuid) {\n                        $total = $row->total;\n                        $up = $row->up;\n                        $enable = $row->enable;'),
    ('config.php', '                      "expiryTime": 0\n                      "subId":', '                      "expiryTime": 0,\n                      "subId":'),
    ('settings/subLink.php', '        if ($links && json_encode($links) !== json_encode($stored)) {', "        if ($links && strpos($stored[0] ?? '', '[Interface]') === false && json_encode($links) !== json_encode($stored)) {"),
    ('settings/ov_cron.php', "'notice' => [], 'survey' => []]; file_put_contents($stateFile, json_encode($st)); exit; }\n", "'notice' => [], 'survey' => []]; file_put_contents($stateFile, json_encode($st)); exit; }\nif (empty($st['opWg']) && function_exists('op_wg_adopt')) {   // once: WireGuard services sold as bare peers\n    $st['opWg'] = 1;\n    file_put_contents($stateFile, json_encode($st));\n    try { op_wg_adopt(); } catch (Throwable $e) { error_log('wireguard: ' . $e->getMessage()); }\n}\n"),
    ('bot.php', 'if(($data == "addNewMarzbanPanel" || $data==\'addNewServer\') and', 'if(($data == "addNewOverPanel" || $data == "addNewServer") and ($from_id == $admin || $userInfo[\'isAdmin\'] == true)){\n    $pgm = ov_meta($from_id); $pgm[\'opAdd\'] = $data == "addNewOverPanel" ? 1 : 0; ov_meta_put($from_id, $pgm);\n    $data = "addNewServer";\n}\nif(($data == "addNewMarzbanPanel" || $data==\'addNewServer\') and'),
    ('settings/ov_admin2.php', '|addNewServer|addNewMarzbanPanel|', '|addNewServer|addNewOverPanel|addNewMarzbanPanel|'),
    ('bot.php', '        $keys = getServerListKeys();\n        sendMessage("☑️ مدیریت سرور ها",$keys);\n    }else{', '        $keys = getServerListKeys();\n        sendMessage("☑️ مدیریت سرور ها",$keys);\n    }elseif(!empty(($pgm = ov_meta($from_id))[\'opAdd\'])){\n        unset($pgm[\'opAdd\']); ov_meta_put($from_id, $pgm);\n        $connection->query("UPDATE `server_config` SET `type` = \'sanaei\' WHERE `id` = " . (int)$rowId);\n        if (function_exists(\'ov_op_set\')) ov_op_set($rowId, true);\n        sendMessage("🟢 این سرور به\u200cعنوان <b>Over-Panel</b> ثبت شد.", getServerConfigKeys($rowId), "HTML");\n    }else{'),
    ('bot.php', '            $end = "برای خالی کردن متن /empty را وارد کنید";', '            $end = "\\n\\nبرای خالی کردن، متن /empty را بفرستید";'),
    ('bot.php', '    sendMessage("🔘|لطفا " . $txt . " جدید را وارد کنید" . $end,$cancelKey);', '    sendMessage("🔘|لطفا " . $txt . " جدید را وارد کنید" . ($end ?? \'\'),$cancelKey);'),
    ('bot.php', '    editText($message_id, "☑️ مدیریت سرور ها: $cname",$keys);', '    editText($message_id, "☑️ مدیریت سرور ها: " . op_server_name([0, $srvId]),$keys);'),
    ('bot.php', "    $data['panel_ip'] = $text;\n    setUser('addServerSni' .", '    $data[\'panel_ip\'] = $text;\n    if(!empty(ov_meta($from_id)[\'opAdd\'])){\n        foreach([\'sni\', \'header_type\', \'response_header\', \'request_header\', \'security\', \'tls_setting\'] as $opK) $data[$opK] = "/empty";\n        setUser(\'addServerPanelUser\' . json_encode($data, JSON_UNESCAPED_UNICODE));\n        sendMessage("▪️لطفا یوزر پنل را وارد کنید:");\n        exit();\n    }\n    setUser(\'addServerSni\' .'),
    ('settings/ov_features.php', '    if (is_file($mark)) return;\n    global $connection;', '    global $connection;\n    if (is_file($mark) && ($has = $connection->query("SHOW TABLES LIKE \'ov_short\'")) && $has->num_rows) return;   // a restored or new database may not have them'),
    ('bot.php', '}else sendMessage("عددی بزرگتر و یا مساوی به 0 واردکنید");\n    }else sendMessage($mainValues[\'send_only_number\']);\n}\nif(preg_match(\'/switchLocation(.+)_(.+)_(.+)_(.+)/\', $data,$match)){\n    $order_id = $match[1];\n    $server_id = $match[2];\n    $leftgp = $match[3];\n    $expire = $match[4]; \n    if($expire < time() or $leftgp <= 0) {\n        alert("⚠️ سرویس شما غیرفعال است؛ ابتدا آن را تمدید کنید.",true);exit;\n    }\n    $stmt = $connection->prepare("SELECT * FROM `server_info` WHERE `active` = 1 and `state` = 1 and ucount > 0 AND `id` != ?");\n    $stmt->bind_param("i", $server_id);\n    $stmt->execute();\n    $respd = $stmt->get_result();\n    $stmt->close();\n    if($respd->num_rows == 0){\n        alert(\'در حال حاضر هیچ سرور فعالی برای تغییر لوکیشن وجود ندارد\',true);\n        exit;\n    }\n    $keyboard = [];\n    while($cat = $respd->fetch_assoc()){\n        $sid = $cat[\'id\'];\n        $name = $cat[\'title\'];\n        $keyboard[] = [\'text\' => "$name", \'callback_data\' => "switchServer{$sid}_{$order_id}"];\n    }\n    $keyboard = array_chunk($keyboard,2);\n    $keyboard[] = [[\'text\' => $buttonValues[\'back_button\'], \'callback_data\' => "mainMenu"]];\n    editText($message_id, \' 📍 لطفا برای تغییر لوکیشن سرویس فعلی, یکی از سرورها را انتخاب کنید👇\',json_encode([\n            \'inline_keyboard\' => $keyboard\n        ]));\n}\n', '}else sendMessage("عددی بزرگتر و یا مساوی به 0 واردکنید");\n    }else sendMessage($mainValues[\'send_only_number\']);\n}\n'),
    ('bot.php', '    $stmt = $connection->prepare("SELECT * FROM `server_info` WHERE `active` = 1 and `state` = 1 and ucount > 0 AND `id` != ?");\n    $stmt->bind_param("i", $server_id);\n    $stmt->execute();\n    $respd = $stmt->get_result();\n    $stmt->close();\n    if($respd->num_rows == 0){\n        alert(\'در حال حاضر هیچ سرور فعالی برای تغییر لوکیشن وجود ندارد\',true);\n        exit;\n    }\n    $keyboard = [];\n    while($cat = $respd->fetch_assoc()){\n        $sid = $cat[\'id\'];\n        $name = $cat[\'title\'];\n        $keyboard[] = [\'text\' => "$name", \'callback_data\' => "switchServer{$sid}_{$order_id}"];\n    }\n', '    $opTo = op_switch_targets($server_id);\n    if(!$opTo){\n        alert(\'در حال حاضر هیچ سرور فعالی برای تغییر لوکیشن وجود ندارد\',true);\n        exit;\n    }\n    $keyboard = [];\n    foreach($opTo as $cat) $keyboard[] = [\'text\' => trim($cat[\'flag\'] . \' \' . $cat[\'title\']), \'callback_data\' => "switchServer{$cat[\'id\']}_{$order_id}"];\n'),
    ('bot.php', "if(preg_match('/switchServer(.+)_(.+)/',$data,$match)){\n", "if(preg_match('/switchServer(\\d+)_(\\d+)/',$data,$match)){\n    op_switch((int)$match[1], (int)$match[2]);\n    exit();\n"),
    ('settings/ov_delivery.php', "    if ($data === '') return;\n\n    // nobody may touch someone else's config through these buttons\n", "    if ($data === '') return;\n\n    // nobody may touch someone else's config through these buttons\n    if (function_exists('op_own_gate')) op_own_gate($data);\n"),
    ('bot.php', '        else $res = deleteInbound($server_id, $uuid, 1);\n        \n        $leftMb', '        else $res = deleteInbound($server_id, $uuid, 1);\n        $res = op_deleted($res);\n        $leftMb'),
    ('bot.php', '        else $res = deleteInbound($server_id, $uuid, 1);\n\t}else{', '        else $res = deleteInbound($server_id, $uuid, 1);\n        op_deleted($res);\n\t}else{'),
    ('bot.php', "            }else sendMessage($mainValues['not_valid_discount_code']);\n        }else sendMessage($mainValues['not_valid_discount_code']);\n        setUser();", '            }else op_bad_code();\n        }else op_bad_code();\n        setUser();'),
    ('bot.php', "                }else sendMessage($mainValues['not_valid_discount_code']);\n        }else sendMessage($mainValues['not_valid_discount_code']);\n    }else{", '                }else op_bad_code();\n        }else op_bad_code();\n        setUser();\n    }else{'),
    ('bot.php', "            }else sendMessage($mainValues['not_valid_discount_code'], $removeKeyboard);\n        }else sendMessage($mainValues['not_valid_discount_code'], $removeKeyboard);\n        setUser();", '            }else op_bad_code();\n        }else op_bad_code();\n        setUser();'),
    ('bot.php', '\'callback_data\' => "selectCategory{$call_id}_{$sid}_{$match[\'buyType\']}"]];\n    $priceC', '\'callback_data\' => "selectCategory{$call_id}_{$sid}_" . ($match[\'buyType\'] ?? \'none\')]];\n    $priceC'),
    ('bot.php', "        $id = $payInfo['type'];\n    \t$volume = $payInfo['volume'];", "        $id = $payInfo['plan_id'];\n    \t$volume = $payInfo['volume'];"),
    ('settings/xui_compat.php', "    } elseif ($isList && !empty($dec['success'])) {\n        $lists[$sid] = $r;\n    }", "    } elseif ($isList && !empty($dec['success'])) {\n        $lists[$sid] = $r;\n    } elseif (empty($dec['success']) && function_exists('op_panel_msg')) $r = json_encode(op_panel_msg($dec), JSON_UNESCAPED_UNICODE);   // so that the retries with another name / port work"),
    ('settings/xui_compat.php', "if (!empty($j['success']) && is_array($j['obj'])) $j['obj'] = array_map('xui_normalize_inbound', $j['obj']);", "if (!empty($j['success']) && is_array($j['obj'])) $j['obj'] = function_exists('op_inbounds') ? op_inbounds($b) : array_map('xui_normalize_inbound', $j['obj']);"),
    ('settings/xui_compat.php', "                $j2['obj'] = array_map('xui_normalize_inbound', $j2['obj']);", "                $j2['obj'] = function_exists('op_inbounds') ? op_inbounds($b2) : array_map('xui_normalize_inbound', $j2['obj']);"),
    ('bot.php', "    if($protocol == 'trojan') $netType = 'tcp';\n    $uniqid = generateRandomString(42,$protocol); ", "    if(!isset($port)){ alert('🔻 این سرویس روی سرور پیدا نشد یا سرور جواب نمی\u200cدهد؛ چیزی عوض نشد.', true); exit; }\n    if($protocol == 'trojan' && $netType != 'ws') $netType = 'tcp';\n    $uniqid = generateRandomString(42,$protocol); "),
    ('bot.php', '    $update_response = editInbound($server_id, $uniqid, $uuid, $protocol, $netType, $security, $rahgozar);\n', "    $update_response = editInbound($server_id, $uniqid, $uuid, $protocol, $netType, $security, $rahgozar);\n    if(!is_object($update_response) || empty($update_response->success)){ alert('🔻 پنل این تغییر را قبول نکرد؛ سرویس همان قبلی است.', true); exit; }\n"),
    ('bot.php', 'if(($data=="openTickets" or $data=="newTickets" or $data == "allTickets")  and  $from_id ==$admin){', 'if(($data=="openTickets" or $data=="newTickets" or $data == "allTickets") and ($from_id == $admin || $userInfo[\'isAdmin\'] == true)){'),
    ('pay/back.php', "    $uuid = $payParam['description'];\n    $inbound_id = $payParam['volume']; \n    \n    if(isset($isMarzban)){", "    $inbound_id = $payParam['volume']; \n    \n    if($isMarzban){"),
    ('pay/back.php', '\t\talert(\'🔻مشکل فنی در اتصال به سرور. لطفا به مدیریت اطلاع بدید\',true);\n\t\texit;\n\t}\n\t$stmt = $connection->prepare("INSERT INTO `increase_order` VALUES (NULL, ?, ?, ?, ?, ?, ?);");\n\t$stmt->bind_param("iiisii", $user_id, $server_id, $inbound_id, $remark, $price, $time);', '\t\tshowForm(\'پرداخت شما با موفقیت انجام شد ولی سرور جواب نداد؛ مبلغ \' . number_format($amount) . \' تومان به کیف پول شما اضافه شد.\',$payDescription);\n\t\t$stmt = $connection->prepare("UPDATE `users` SET `wallet` = `wallet` + ? WHERE `userid` = ?");\n\t\t$stmt->bind_param("ii", $amount, $user_id);\n\t\t$stmt->execute();\n\t\t$stmt->close();\n\t\tsendMessage("✅ مبلغ " . number_format($amount). " تومان به حساب شما اضافه شد",null,null,$user_id);\n\t\tsendMessage("✅ مبلغ " . number_format($amount) . " تومان به کیف پول کاربر $user_id اضافه شد؛ می\u200cخواست سرویس $remark را تمدید کند ولی سرور جواب نداد.",null,null,$admin);\n\t\texit;\n\t}\n\t$price = $amount;\n\t$stmt = $connection->prepare("INSERT INTO `increase_order` VALUES (NULL, ?, ?, ?, ?, ?, ?);");\n\t$stmt->bind_param("iiisii", $user_id, $server_id, $inbound_id, $remark, $price, $time);'),
    ('settings/tronChecker.php', "                    $uuid = $payParam['description'];\n                    $inbound_id = $payParam['volume']; \n                    \n                    if($isMarzban){", "                    $inbound_id = $payParam['volume']; \n                    \n                    if($isMarzban){"),
    ('settings/rewardReport.php', "            $remark = $payInfo['description'];\n            $inbound_id = $payInfo['volume']; \n            \n            if($isMarzban){", "            $inbound_id = $payInfo['volume']; \n            \n            if($isMarzban){"),
    ('settings/rewardReport.php', 'null,null,$user_Id);', 'null,null,$user_id);'),
    ('core/cron.php', "$lock = fopen(sys_get_temp_dir() . '/overal-cron.lock', 'c');\nif (!flock($lock, LOCK_EX | LOCK_NB)) exit;", "$lock = @fopen(rtrim((string)overal_conf('data_dir'), '/') . '/cron-run.lock', 'c');\nif ($lock && !flock($lock, LOCK_EX | LOCK_NB)) exit;"),
    ('settings/warnusers.php', 'می\u200cتوانید از بخش «کانفیگ\u200cهای من» سرویس را تمدید کنید یا سرویس جدید بخرید.";\n', 'می\u200cتوانید از بخش «کانفیگ\u200cهای من» سرویس را تمدید کنید یا سرویس جدید بخرید.";\n                    if($send == "روز" ? $expiryTime <= time() : $leftgb <= 0) $msg = "⛔️ " . ($send == "روز" ? "زمان" : "حجم") . " سرویس $remark تمام شد.\\nبرای وصل شدن دوباره، سرویس را تمدید کنید.";\n'),
    ('bot.php', "if(preg_match('/^discountRenew(\\d+)_(\\d+)/',$userInfo['step'], $match) || preg_match('/renewAccount(\\d+)/',$data,$match) && $text != $buttonValues['cancel']){", "if($text != $buttonValues['cancel'] && preg_match('/^discountRenew(\\d+)_(\\d+)/',$userInfo['step'], $match) || preg_match('/renewAccount(\\d+)/',$data,$match)){"),
    ('bot.php', '        $vraylink = getConnectionLink($server_id, $uuid, $protocol, $remark, $port, $netType, $inboundId, $rahgozar, $customPath, $customPort, $customSni);\n        \n    }\n    $vray_link = json_encode($vraylink);', "        if(empty($iId)){\n            sendMessage(is_array($response) ? '⚠️ این سرویس در پنل سرور پیدا نشد؛ لینک قبلی دست نخورد.' : '⚠️ پنل سرور جواب نداد؛ کمی بعد دوباره بزنید.');\n            exit();\n        }\n        $vraylink = getConnectionLink($server_id, $uuid, $protocol, $remark, $port, $netType, $inboundId, $rahgozar, $customPath, $customPort, $customSni);\n        \n    }\n    $vray_link = json_encode($vraylink);"),
    ('settings/ov_gateways.php', '    $r = curl_exec($ch); $code = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE); curl_close($ch);\n    return $r !== false && $code > 0 && $code < 500;', "    curl_setopt($ch, CURLOPT_CONNECTTIMEOUT, 8);\n    $r = curl_exec($ch); $code = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE);\n    if ($code >= 400 || ($r === false && curl_getinfo($ch, CURLINFO_PRETRANSFER_TIME) == 0)) {   // did not reach the bot: once more straight to this server\n        $h = parse_url($u); $port = $h['port'] ?? (($h['scheme'] ?? '') === 'http' ? 80 : 443);\n        curl_setopt($ch, CURLOPT_RESOLVE, [$h['host'] . ':' . $port . ':127.0.0.1']); curl_setopt($ch, CURLOPT_FRESH_CONNECT, true);\n        $r = curl_exec($ch); $code = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE);\n    }\n    curl_close($ch);\n    return $r !== false && $code > 0 && $code < 400;"),
    ('config.php', '        "expire" => time() + (86400 * $days),\n        "data_limit" => $volume * 1073741824,\n        "username" => urlencode($remark)\n    );', '        "expire" => $days > 0 ? time() + (86400 * $days) : 0,\n        "data_limit" => (int)round($volume * 1073741824),\n        "username" => urlencode($remark)\n    );'),
    ('config.php', "    $configState = $configInfo->status;\n    \n    if(isset($info['plus_day'])){\n        if($expireTime < time())", "    $configState = $configInfo->status;\n    if (!isset($configInfo->username)) return (object) ['success'=>false, 'msg'=>is_string($configInfo->detail ?? null) ? $configInfo->detail : 'پنل سرور جواب نداد'];\n    $opHold = $configState === 'on_hold' && !isset($info['days']) ? (int)($configInfo->on_hold_expire_duration ?? 0) : 0;   // not used yet: its days start later\n    \n    if(isset($info['plus_day'])){\n        if($opHold > 0) $opHold += 86400 * $info['plus_day'];\n        elseif((int)$expireTime <= 0) $expireTime = 0;\n        elseif($expireTime < time())"),
    ('config.php', "    elseif(isset($info['days'])) $expireTime = (ov_flag('renewCumulative') ? max(time(), (int)$expireTime) : time()) + (86400 * $info['days']);\n    \n    if(isset($info['plus_volume'])) $volume += $info['plus_volume'] * 1073741824;", "    elseif(isset($info['days'])) $expireTime = $info['days'] > 0 ? (ov_flag('renewCumulative') ? max(time(), (int)$expireTime) : time()) + (86400 * $info['days']) : 0;\n    \n    if(isset($info['plus_volume'])) { if((int)$volume > 0) $volume += $info['plus_volume'] * 1073741824; }"),
    ('config.php', "return ov_pg_modify($server_id, $remark, ['expire' => (int)$expireTime, 'data_limit' => (int)$volume, 'status' => 'active']);", "return ov_pg_modify($server_id, $remark, $opHold > 0 ? ['data_limit' => (int)$volume, 'status' => 'on_hold', 'on_hold_expire_duration' => $opHold] : ['expire' => (int)$expireTime, 'data_limit' => (int)$volume, 'status' => 'active']);"),
    ('config.php', '        "expire" => $expireTime,\n        "data_limit" => $volume,\n        "username" => urlencode($remark),\n        "note" => $configInfo->note,\n        "data_limit_reset_strategy"=> $configInfo->data_limit_reset_strategy,\n        "status" => "active"\n    );', '        "expire" => $opHold > 0 ? 0 : (int)$expireTime,\n        "data_limit" => (int)round($volume),\n        "username" => urlencode($remark),\n        "note" => $configInfo->note,\n        "data_limit_reset_strategy"=> $configInfo->data_limit_reset_strategy,\n        "status" => $opHold > 0 ? "on_hold" : "active"\n    );\n    if($opHold > 0) $postFields[\'on_hold_expire_duration\'] = $opHold;'),
    ('config.php', '    $response = curl_exec($curl);\n    curl_close($curl);\n    if(isset($response->detail)){\n\t\t$detail = $response->detail;\n        return (object) [\'success\'=>false, \'msg\' => is_object($detail)?implode("-", (array) $detail):$detail];\n    }\n    return (object) [\'success\'=>true];\n}\nfunction resetMarzbanTraffic(', '    $response = json_decode((string)curl_exec($curl));\n    curl_close($curl);\n    if(!is_object($response)) return (object) [\'success\'=>false, \'msg\'=>\'پنل سرور جواب نداد\'];\n    if(isset($response->detail)){\n\t\t$detail = $response->detail;\n        return (object) [\'success\'=>false, \'msg\' => is_object($detail)?implode("-", (array) $detail):$detail];\n    }\n    return (object) [\'success\'=>true];\n}\nfunction resetMarzbanTraffic('),
    ('config.php', '    $response = curl_exec($curl);\n    curl_close($curl);\n    if(isset($response->detail)){\n\t\t$detail = $response->detail;\n        return (object) [\'success\'=>false, \'msg\' => is_object($detail)?implode("-", (array) $detail):$detail];\n    }\n    return (object) [\'success\'=>true];\n}\nfunction renewMarzbanUUID(', '    $response = json_decode((string)curl_exec($curl));\n    curl_close($curl);\n    if(!is_object($response)) return (object) [\'success\'=>false, \'msg\'=>\'پنل سرور جواب نداد\'];\n    if(isset($response->detail)){\n\t\t$detail = $response->detail;\n        return (object) [\'success\'=>false, \'msg\' => is_object($detail)?implode("-", (array) $detail):$detail];\n    }\n    return (object) [\'success\'=>true];\n}\nfunction renewMarzbanUUID('),
    ('config.php', '    $response = json_decode(curl_exec($curl));\n    curl_close($curl);\n    \n    if(isset($response->detail)){\n\t\t$detail = $response->detail;\n        return (object) [\'success\'=>false, \'msg\' => is_object($detail)?implode("-", (array) $detail):$detail];\n    }\n    \n    return (object) [\'success\'=>true];\n}\nfunction changeMarzbanState', "    $response = json_decode((string)curl_exec($curl));\n    $opCode = (int)curl_getinfo($curl, CURLINFO_HTTP_CODE);\n    curl_close($curl);\n    // Marzban answers a deletion with a «detail» text too, PasarGuard with nothing: only the code tells\n    if(($opCode >= 200 && $opCode < 300) || $opCode == 404) return (object) ['success'=>true];\n    $detail = $response->detail ?? 'پنل سرور جواب نداد';\n    return (object) ['success'=>false, 'msg' => is_scalar($detail) ? (string)$detail : json_encode($detail, JSON_UNESCAPED_UNICODE)];\n}\nfunction changeMarzbanState"),
    ('settings/warnusers.php', '            if($expiryTime <= time()) $send = true; elseif($leftgb <= 0) $send = true;\n', '            if(!$found) $send = true; elseif((int)$expiryTime > 0 && $expiryTime <= time()) $send = true; elseif((float)$total > 0 && $leftgb <= 0) $send = true;\n'),
    ('settings/warnusers.php', '        \t\tif(!is_null($res)){\n', "        \t\tif(is_null($res) || !is_object($res) || !empty($res->success) || ($res->msg ?? '') === 'client not found'){\n"),
    ('bot.php', '\t    $configInfo = getMarzbanUser($server_id, $remark);\n\t    deleteMarzban($server_id, $remark);\n', '\t    $configInfo = getMarzbanUser($server_id, $remark);\n\t    $res = deleteMarzban($server_id, $remark);\n\t    if(empty($res->success)) op_deleted($res);\n'),
    ('bot.php', '\t    $res = deleteMarzban($server_id, $remark);\n\t}\n    \n\n    $stmt = $connection->prepare("UPDATE `server_info` SET `ucount` = `ucount` + 1', '\t    $res = deleteMarzban($server_id, $remark);\n\t    if(empty($res->success)) op_deleted($res);\n\t}\n    \n\n    $stmt = $connection->prepare("UPDATE `server_info` SET `ucount` = `ucount` + 1'),
    ('settings/ov_extra.php', "    if ($cfg[0]['type'] === 'marzban') $r = deleteMarzban($o['server_id'], $o['remark']);\n", "    if ($cfg[0]['type'] === 'marzban') { $r = deleteMarzban($o['server_id'], $o['remark']); if (empty($r->success)) $r = null; }\n"),
    ('search.php', '$state = $config->status == "active"?', '$state = in_array($config->status ?? "", ["active", "on_hold"], true)?'),
    ('bot.php', '$state = $config->status == "active"?', '$state = in_array($config->status ?? "", ["active", "on_hold"], true)?'),
    ('settings/gift2all.php', '$state = $config->status == "active"?true:false;', '$state = in_array($config->status ?? "", ["active", "on_hold"], true);'),
    ('config.php', '[\'status\' => $configInfo->status == "active" ? "disabled" : "active"]', '[\'status\' => in_array($configInfo->status, ["active", "on_hold"], true) ? "disabled" : (empty($configInfo->expire) && !empty($configInfo->on_hold_expire_duration) ? "on_hold" : "active")]'),
    ('config.php', '$configInfo->status == "active"?"disabled":"active"', 'in_array($configInfo->status, ["active", "on_hold"], true)?"disabled":(empty($configInfo->expire) && !empty($configInfo->on_hold_expire_duration) ? "on_hold" : "active")'),
    ('settings/ov_delivery.php', "$lastOn = $lo > 0 ? jdate('Y-m-d H:i', $lo) : '';", "$lastOn = $lo > 0 ? jdate('Y-m-d H:i', $lo) : (empty($c['found']) ? '—' : ($used > 0 ? 'ثبت نشده' : 'هنوز وصل نشده'));"),
    ('settings/ov_delivery.php', "$lastUpd = $touched ? jdate('Y-m-d H:i', $touched) : '';", "$lastUpd = $touched ? jdate('Y-m-d H:i', $touched) : '—';"),
    ('bot.php', '                $rate = "\\nرأی: ". $row[\'rate\'];\n            }\n', '                $rate = "\\nرأی: ". $row[\'rate\'];\n            }\n            if($state != 2) $rate = \'\';\n'),
    ('bot.php', '    setUser();\n\n    if($fileid !== null) {\n        $stmt = $connection->prepare("INSERT INTO `send_list`', '    setUser();\n\n    if(($fileid ?? null) !== null) {\n        $stmt = $connection->prepare("INSERT INTO `send_list`'),
    ('config.php', '    $response = json_decode(curl_exec($curl));\n    \n    curl_close($curl);\n    return $response;\n}\nfunction addMarzbanUser(', "    $response = json_decode(curl_exec($curl));\n    \n    curl_close($curl);\n    if(isset($response->inbounds)) $response->inbounds = array_values(array_filter((array)$response->inbounds, fn($i) => in_array($i->protocol ?? '', ['vless', 'vmess', 'trojan', 'shadowsocks'], true)));\n    return $response;\n}\nfunction addMarzbanUser("),
    ('config.php', '        "proxies" => $planInfo[\'proxies\'],\n', '        "proxies" => array_map(fn($p) => (object)$p, (array)($planInfo[\'proxies\'] ?? [])),\n'),
    ('bot.php', '                $networkType[] = [[\'text\'=>$inbound->tag, \'callback_data\'=>"planNetworkType{$inbound->protocol}*_*{$inbound->tag}"]];\n            }\n', '                $networkType[] = [[\'text\'=>$inbound->tag, \'callback_data\'=>mb_strcut("planNetworkType{$inbound->protocol}*_*{$inbound->tag}", 0, 64)]];\n            }\n            if(ov_is_pg($serverId)) $networkType[] = [[\'text\'=>"همه گروه\u200cها", \'callback_data\'=>"savePlanNetworkType"]];\n'),
    ('bot.php', '            if($keyboard[0][\'callback_data\'] == $data) $markup[$key][0][\'text\'] = $keyboard[\'0\'][\'text\'] == $match[\'tag\'] . " ✅" ? $match[\'tag\']:$match[\'tag\'] . " ✅";\n        }\n\n        if(strstr', '            if($keyboard[0][\'callback_data\'] == $data) $markup[$key][0][\'text\'] = mb_substr($keyboard[0][\'text\'], -2) == " ✅" ? mb_substr($keyboard[0][\'text\'], 0, -2) : $keyboard[0][\'text\'] . " ✅";\n        }\n\n        if(strstr'),
    ('bot.php', '\'callback_data\'=>"selectHost{$match[1]}*_*{$inbound->protocol}*_*{$inbound->tag}"]];', '\'callback_data\'=>mb_strcut("selectHost{$match[1]}*_*{$inbound->protocol}*_*{$inbound->tag}", 0, 64)]];'),
    ('bot.php', '        if($keyboard[0][\'callback_data\'] == $data) $markup[$key][0][\'text\'] = $keyboard[\'0\'][\'text\'] == $match[\'tag\'] . " ✅" ? $match[\'tag\']:$match[\'tag\'] . " ✅";\n    }\n        \n', '        if($keyboard[0][\'callback_data\'] == $data) $markup[$key][0][\'text\'] = mb_substr($keyboard[0][\'text\'], -2) == " ✅" ? mb_substr($keyboard[0][\'text\'], 0, -2) : $keyboard[0][\'text\'] . " ✅";\n    }\n        \n'),
    ('bot.php', "$imgtxt = '☑️ | پنل با موفقیت ثبت و ایجاد شد ( لذت ببرید ) ';\n        sendMessage($imgtxt,$removeKeyboard);\n        sendMessage($mainValues['reached_main_menu'],getAdminKeys());\n        setUser();\n    }\n}\nif($data == 'backplan'", "$imgtxt = '☑️ | پلن با موفقیت ثبت شد.';\n        sendMessage($imgtxt,$removeKeyboard);\n        sendMessage($mainValues['reached_main_menu'],getAdminKeys());\n        setUser();\n    }\n}\nif($data == 'backplan'"),
    ('bot.php', '▪️لطفا آدرس پنل x-ui رو به صورت مثال زیر وارد کن:\n\n❕https://yourdomain.com:54321\n❕https://yourdomain.com:54321/path\n❗️http://125.12.12.36:54321\n', '▪️آدرس پنل را مثل نمونه\u200cهای زیر وارد کنید:\n\n❕https://yourdomain.com:54321\n❕https://yourdomain.com:54321/path\n❗️http://125.12.12.36:54321\n'),
    ('config.php', '        elseif($leftGB > 0 && $total > 0) $total = $total + $extend_volume;', '        elseif($editType != "renew" && $total <= 0) $total = 0;\n        elseif($leftGB > 0 && $total > 0) $total = $total + $extend_volume;'),
    ('config.php', '        $volume = ($client_total > 0) ? $client_total + $extend_volume : $extend_volume;\n', '        $volume = ($client_total > 0) ? $client_total + $extend_volume : ($editType == "renew" ? $extend_volume : 0);\n'),
    ('settings/ov_delivery.php', "    $rows[] = $info('⏰ تاریخ انقضاء:', $exp ?", "    if (!$exp) $pick['day'] = null;   // nothing to sell on an unlimited service\n    if (!empty($c['found']) && $total <= 0) $pick['vol'] = null;\n    $rows[] = $info('⏰ تاریخ انقضاء:', $exp ?"),
    ('settings/ov_delivery.php', "    if (empty($c['found'])) $state = '⚠️ روی سرور پیدا نشد';", "    if (empty($c['found'])) $state = empty($c['offline']) ? '⚠️ روی سرور پیدا نشد' : '⚠️ سرور جواب نمی\u200cدهد';"),
    ('settings/ov_features.php', 'function ov_renew_sql() { return ov_flag(', 'function ov_renew_sql($days = 1) { return $days > 0 && ov_flag('),
    ('pay/back.php', 'پرداخت شما با موفقیت انجام شد ولی به دلیل مشکل فنی امکان افزایش حجم نیست. لطفا به مدیریت اطلاع بدید یا 5دقیقه دیگر دوباره تست کنید مبلغ ', 'پرداخت شما با موفقیت انجام شد ولی سرور جواب نداد و سرویس تغییر نکرد. مبلغ '),
    ('settings/rewardReport.php', 'پرداخت شما با موفقیت انجام شد ولی به دلیل مشکل فنی امکان افزایش حجم نیست. لطفا به مدیریت اطلاع بدید یا 5دقیقه دیگر دوباره تست کنید مبلغ " . number_format($price) . " تومان به کیف پول شما اضافه شد", $user_id);', 'پرداخت شما با موفقیت انجام شد ولی سرور جواب نداد و سرویس تغییر نکرد. مبلغ " . number_format($price) . " تومان به کیف پول شما اضافه شد", null, null, $user_id);'),
    ('settings/ov_admin2.php', "        [$code, $body] = xui_call((int)$m[1], 'GET', '/server/getDb');\n", "        foreach (['/panel/api/server/getDb', '/server/getDb'] as $opP) {\n            [$code, $body] = xui_call((int)$m[1], 'GET', $opP);\n            if ($code === 200 && substr((string)$body, 0, 15) === 'SQLite format 3') break;\n        }\n"),
    ('settings/ov_admin2.php', "    [$code, $body] = xui_call($sid, 'POST', '/server/importDB', ['db' => new CURLFile($file, 'application/octet-stream', 'x-ui.db')]);\n    $j = json_decode((string)$body, true);\n", "    foreach (['/panel/api/server/importDB', '/server/importDB'] as $p) {\n        [$code, $body] = xui_call($sid, 'POST', $p, ['db' => new CURLFile($file, 'application/octet-stream', 'x-ui.db')]);\n        $j = json_decode((string)$body, true);\n        if ($code !== 404) break;\n    }\n"),
    ('settings/xui_compat.php', '    if ($body !== null) curl_setopt($ch, CURLOPT_POSTFIELDS, is_array($body) ? http_build_query($body) : $body);\n', "    $opFile = is_array($body) && array_filter($body, fn($v) => $v instanceof CURLFile);   // a file is sent as a form with parts\n    if ($opFile || preg_match('#/server/(getDb|importDB)$#', (string)$path)) curl_setopt($ch, CURLOPT_TIMEOUT, 120);\n    if ($body !== null) curl_setopt($ch, CURLOPT_POSTFIELDS, is_array($body) && !$opFile ? http_build_query($body) : $body);\n"),
    ('bot.php', 'if($userInfo[\'step\'] == "showAccount" and $text != $buttonValues[\'cancel\']){\n    if(preg_match(\'/^vmess', 'if($userInfo[\'step\'] == "showAccount" and $text != $buttonValues[\'cancel\']){\n    $opAsked = (string)$text;\n    if(op_lookup_ok($opAsked)) $marzbanText = $text = op_link_secret($opAsked);\n    elseif(preg_match(\'/^vmess'),
    ('bot.php', '    $found = false; \n    $isMarzban = false;\n    while($row = $serversList->fetch_assoc()){\n        $serverId = $row[\'id\'];\n        $serverType = $row[\'type\'];\n        \n        if($serverType == "marzban"){\n            $usersList = getMarzbanJson($serverId)->users;\n            if(strstr(', '    $found = false; \n    $isMarzban = false;\n    extract(op_lookup($opAsked));\n    while(false){\n        $serverId = $row[\'id\'];\n        $serverType = $row[\'type\'];\n        \n        if($serverType == "marzban"){\n            $usersList = getMarzbanJson($serverId)->users;\n            if(strstr('),
    ('search.php', "    $config_link = $_REQUEST['id'];\n", "    $config_link = $opAsked = is_string($_REQUEST['id']) ? $_REQUEST['id'] : '';\n"),
    ('search.php', "    if(preg_match('/^vmess:\\/\\/(.*)/',$config_link,$match)){", "    if(op_lookup_ok($opAsked)) $connectionLink = $config_link;\n    elseif(preg_match('/^vmess:\\/\\/(.*)/',$config_link,$match)){"),
    ('search.php', '    $isMarzban = false;\n    while($row = $serversList->fetch_assoc()){', '    $isMarzban = false;\n    extract(op_lookup($opAsked, true));\n    while(false){'),
    ('settings/ov_delivery.php', "if (($c->id ?? $c->password ?? '') !== $uuid) continue;", "if (!in_array($uuid, [$c->id ?? '', $c->password ?? '', $c->auth ?? ''], true)) continue;"),
    ('settings/import.php', '(https?|vless|vmess|trojan|ss|hysteria2|hy2|tuic)://', '(https?|vless|vmess|trojan|ss|hysteria2|hy2|tuic|wireguard|wg)://'),
    ('config.php', '        $res = overal_bot_call($method, $datas);\n    }\n    // a copy / link button', "        $res = overal_bot_call($method, $datas);\n    }\n    if (function_exists('op_plain_retry')) $res = op_plain_retry($method, $datas, $res);\n    // a copy / link button"),
    ('bot.php', "if(preg_match('/^closeTicket_(\\d+)/',$data,$match) and  $from_id != $admin){", "if(preg_match('/^closeTicket_(\\d+)/',$data,$match) and  $from_id != $admin && $userInfo['isAdmin'] != true){"),
    ('bot.php', "if(preg_match('/^answer_(.*)/',$userInfo['step'],$match) and  $from_id ==$admin  and", "if(preg_match('/^answer_(.*)/',$userInfo['step'],$match) and  ($from_id ==$admin || $userInfo['isAdmin'] == true)  and"),
    ('bot.php', 'if(preg_match("/^rate_+([0-9])+_+([0-9])/",$data,$match)){', 'if(preg_match("/^rate_(\\d+)_([1-5])$/",$data,$match)){'),
    ('bot.php', '        sendMessage("\\[$ticketTitle] _{$ticketCat}_\\n\\n" . $text,json_encode(', '        sendMessage("[" . htmlspecialchars(op_ticket_text($ticketTitle)) . "] <i>" . htmlspecialchars($ticketCat) . "</i>\\n\\n" . htmlspecialchars($text),json_encode('),
    ('bot.php', '            ]]),"MarkDown", $userId);        ', '            ]]),"HTML", $userId);        '),
    ('bot.php', '        sendPhoto($fileid, "\\[$ticketTitle] _{$ticketCat}_\\n\\n" . $caption,$keyboard, "MarkDown", $userId);', '        sendPhoto($fileid, "[" . htmlspecialchars(op_ticket_text($ticketTitle)) . "] <i>" . htmlspecialchars($ticketCat) . "</i>\\n\\n" . htmlspecialchars($caption),$keyboard, "HTML", $userId);'),
    ('bot.php', '$text = "تصویر /dlPic" . $rowId; \n\n        $output .=', '$text = "تصویر /dlPic" . $rowId; \n        else $text = htmlspecialchars(mb_strimwidth(op_ticket_text($text), 0, 380, \'…\'));\n\n        $output .='),
    ('settings/gift2all.php', "            if($total > 0 && ($ovAll || ($expiry_time > 0 && $state))){\n                $editReponse = editMarzbanConfig($server_id, ['remark'=>$remark, 'plus_volume'=>$volume/1024, 'plus_day'=> $day]);\n            }\n\n            if(!is_null($editReponse)){", "            $editReponse = null;\n            [$opGB, $opDay] = op_gift($total, ($config->status ?? '') === 'on_hold' ? 1 : $expiry_time, $volume, $day);\n            if(($opGB != 0 || $opDay != 0) && ($ovAll || $state)){\n                $editReponse = editMarzbanConfig($server_id, ['remark'=>$remark, 'plus_volume'=>$opGB/1024, 'plus_day'=> $opDay]);\n            }\n\n            if(!empty($editReponse->success)){"),
    ('settings/gift2all.php', '                    if(count($clients) > 1 && $clientTotal > 0 && ($ovAll || ($clientExpiry > 0 && $clientEnable))){\n                        $responseEdit = editClientTraffic($server_id, $inbound_id, $uuid, ($volume / 1024), $day);', '                    $opOwn = (float)$clientTotal <= 0 && (float)$clientExpiry == 0 && ((float)$total > 0 || (float)$expiry_time != 0);   // the limits are on the inbound itself\n                    [$opGB, $opDay] = $opOwn ? op_gift($total, $expiry_time, $volume, $day) : op_gift($clientTotal, $clientExpiry, $volume, $day);\n                    if(!$opOwn && ($opGB != 0 || $opDay != 0) && ($ovAll || $clientEnable)){\n                        $responseEdit = editClientTraffic($server_id, $inbound_id, $uuid, ($opGB / 1024), $opDay);'),
    ('settings/gift2all.php', '                    elseif($total > 0 && ($ovAll || ($expiry_time > 0 && $inboundEnable))){\n                        $responseEdit = editInboundTraffic($server_id, $uuid, ($volume/1024), $day);', '                    elseif($opOwn && ($opGB != 0 || $opDay != 0) && ($ovAll || $inboundEnable)){\n                        $responseEdit = editInboundTraffic($server_id, $uuid, ($opGB/1024), $opDay);'),
    ('settings/gift2all.php', '                    if(!is_null($responseEdit)){\n                        $orderExistStmt->execute();', '                    if(!empty($responseEdit->success)){\n                        $orderExistStmt->execute();'),
    ('settings/gift2all.php', '                if($total > 0 && $expiry_time > 0 && $inboundEnable){\n                    $responseEdit = editInboundTraffic($server_id, $uuid, ($volume/1024), $day);\n                    if(!is_null($responseEdit)){', '                [$opGB, $opDay] = op_gift($total, $expiry_time, $volume, $day);\n                if(($opGB != 0 || $opDay != 0) && ($ovAll || $inboundEnable)){\n                    $responseEdit = editInboundTraffic($server_id, $uuid, ($opGB/1024), $opDay);\n                    if(!empty($responseEdit->success)){'),
    ('bot.php', '    sendMessage($output, null, "html");\n', '    sendMessage($output !== "" ? $output : "ℹ️ هنوز پیامی در این تیکت نیست.", null, "html");\n'),
    ('bot.php', '    $discounts = json_decode($info[\'discount_percent\'],true);\n    if($match[\'type\'] == "Server") unset(', '    $userName = $info[\'name\'];\n    $discounts = json_decode($info[\'discount_percent\'],true);\n    if($match[\'type\'] == "Server") unset('),
    ('bot.php', '        $discountInfo = json_decode($info[\'discount_percent\'],true);\n        if($match[1] == "Server") $discountInfo', '        $userName = $info[\'name\'];\n        $discountInfo = json_decode($info[\'discount_percent\'],true);\n        if($match[1] == "Server") $discountInfo'),
    ('bot.php', "    $inviteText = $inviteText != null?json_decode($inviteText,true):array('type'=>'text');", '    $inviteText = op_invite($inviteText);'),
    ('bot.php', '        $inviteText = json_decode($inviteText,true);\n    ', '        $inviteText = op_invite($inviteText);\n    '),
    ('bot.php', '            $txt = str_replace(\'LINK\',"<code>$link</code>",$inviteText[\'text\']);', '            $txt = str_replace(\'LINK\',"https://$link",$inviteText[\'text\']);'),
    ('bot.php', '            $txt = str_replace(\'LINK\',"$link",$inviteText[\'caption\']);', '            $txt = str_replace(\'LINK\',"https://$link",(string)$inviteText[\'caption\']);'),
    ('bot.php', 'json_encode([\'inline_keyboard\'=>[[[\'text\'=>$buttonValues[\'back_to_main\'],\'callback_data\'=>"mainMenu"]]]]),null,null,$msgId);', 'json_encode([\'inline_keyboard\'=>[[[\'text\'=>"📤 فرستادن برای دوستان",\'url\'=>"https://t.me/share/url?url=" . rawurlencode("https://$link")]],[[\'text\'=>$buttonValues[\'back_to_main\'],\'callback_data\'=>"mainMenu"]]]]),null,null,$msgId);'),
    ('settings/ov_more.php', "    if (isset($datas['reply_markup'])) $datas['reply_markup'] = ov_gw_reorder($datas['reply_markup']);\n", "    if (isset($datas['reply_markup'])) $datas['reply_markup'] = ov_gw_reorder($datas['reply_markup']);\n    if (isset($datas['reply_markup']) && function_exists('op_back_labels')) $datas['reply_markup'] = op_back_labels($datas['reply_markup']);\n"),
    ('bot.php', '        QRcode::png($link, $file, $ecc, $pixel_Size, $frame_size);', '        QRcode::png($link, $file, $ecc, $pixel_Size, $frame_Size);'),
    ('bot.php', "        sendMessage($mainValues['reached_main_menu'],getCategoriesKeys());\n    }", "        sendMessage($mainValues['reached_main_menu'],getCategoriesKeys());\n        setUser();\n    }"),
    ('bot.php', "    if($step==3 and $text!=$buttonValues['cancel']){\n        $srvkey = [];\n", "    if($step==3 and $text!=$buttonValues['cancel']){\n        if(!in_array([$text], $catkey, true)){\n            sendMessage('‼️ لطفا فقط یکی از گزینه های پیشنهادی زیر را انتخاب کنید', json_encode(['keyboard'=>$catkey,'resize_keyboard'=>true]));\n            exit();\n        }\n        $srvkey = [];\n"),
    ('bot.php', '            $stmt->bind_param("i", $catid);\n            $stmt->execute();\n            $stmt->close();\n\n            sendMessage($msg,$cancelKey);\n        }else{\n            $msg = \'‼️ لطفا فقط یکی از گزینه های پیشنهادی زیر را انتخاب کنید\';\n            sendMessage($msg,$catkey);\n        }', '            $stmt->bind_param("i", $catid);\n            $stmt->execute();\n            $stmt->close();\n        }'),
    ('bot.php', '        else $msg =  "📡 | لطفا پروتکل پلن مورد نظر را وارد کنید (vless | vmess | trojan)";', '        else $msg =  "📡 | لطفا پروتکل پلن مورد نظر را وارد کنید (vless | vmess | trojan" . ($match[1] == "Shared" ? " | shadowsocks | hysteria | wireguard" : "") . ")";'),
    ('bot.php', '        if($text != "vless" && $text != "vmess" && $text != "trojan" && $userInfo[\'step\'] == "addNewPlan"){\n            sendMessage("لطفا فقط پروتکل های vless و vmess را وارد کنید",$cancelKey);', '        $text = strtolower(trim($text));\n        if(!op_plan_protocol_ok($text, true) && $userInfo[\'step\'] == "addNewPlan"){\n            sendMessage("لطفا یکی از این پروتکل\u200cها را بنویسید: vless | vmess | trojan | shadowsocks | hysteria | wireguard",$cancelKey);'),
    ('bot.php', '        if($userInfo[\'step\'] == "addNewPlan" && $text != "vless" && $text != "vmess" && $text != "trojan"){\n            sendMessage("لطفا فقط پروتکل های vless و vmess را وارد کنید",$cancelKey);', '        $text = strtolower(trim($text));\n        if($userInfo[\'step\'] == "addNewPlan" && !op_plan_protocol_ok($text, false)){\n            sendMessage("لطفا یکی از این پروتکل\u200cها را بنویسید: vless | vmess | trojan",$cancelKey);'),
    ('bot.php', "☑️ | پنل با موفقیت ثبت و ایجاد شد ( لذت ببرید ) ';\n            \n            sendMessage($imgtxt,$removeKeyboard);\n            sendMessage($mainValues['reached_main_menu'],getAdminKeys());\n            setUser();\n        }\n        $stmt->bind_param", "☑️ | پلن با موفقیت ثبت شد.';\n            \n            sendMessage($imgtxt,$removeKeyboard);\n            sendMessage($mainValues['reached_main_menu'],getAdminKeys());\n            setUser();\n        }\n        $stmt->bind_param"),
    ('bot.php', '        sendMessage("🛡 | لطفا آیدی سطر کانکشن در پنل را وارد کنید:");', '        $opSid = $connection->query("SELECT `server_id` FROM `server_plans` WHERE `active` = 0 AND `step` = 63 ORDER BY `id` DESC LIMIT 1")->fetch_row()[0] ?? 0;\n        sendMessage("🛡 | لطفا آیدی اینباند (سطر کانکشن در پنل) را وارد کنید:" . op_inbound_list($opSid), null, "HTML");'),
    ('bot.php', '            if($row->id == $text) {\n                $netType = json_decode($row->streamSettings)->network;\n            }\n        }        \n        if(is_null($netType)){', "            if($row->id == $text) {\n                $netType = json_decode((string)$row->streamSettings)->network ?? 'tcp';\n                $opProto = strtolower((string)$row->protocol);\n            }\n        }        \n        if(is_null($netType)){"),
    ('bot.php', '        $stmt->bind_param("si", $netType, $text);\n        $stmt->execute();\n        $stmt->close();\n\n        sendMessage("لطفا ظرفیت تعداد اکانت رو پورت مورد نظر را وارد کنید");', '        $stmt->bind_param("si", $netType, $text);\n        $stmt->execute();\n        $stmt->close();\n        if(!empty($opProto)) $connection->query("UPDATE `server_plans` SET `protocol` = \'" . $connection->real_escape_string($opProto) . "\' WHERE `active` = 0 AND `step` = 64");   // the plan takes the protocol of its inbound\n\n        sendMessage("لطفا ظرفیت تعداد اکانت رو پورت مورد نظر را وارد کنید");'),
    ('panel/plans.php', "                elseif ($net) $f['type'] = $net;", "                elseif ($net) $f['type'] = $net;\n                if ($kind === 'shared' && !empty($hit['protocol'])) $f['protocol'] = strtolower((string)$hit['protocol']);"),
    ('panel/plans.php', "active=0 AND step < 10 AND title='' AND date < ?", 'active=0 AND step <> 10 AND date < ?'),
    ('config.php', "include_once 'settings/jdf.php';\ninclude_once 'baseInfo.php';", '@include_once __DIR__ . "/settings/op_own.php";\ninclude_once \'settings/jdf.php\';\ninclude_once \'baseInfo.php\';'),
    ('config.php', '    if($serverType == "sanaei") $url = "$panel_url/panel/inbound/add";', '    if (function_exists(\'op_own_inbound\')) {\n        if ($protocol === \'wireguard\') return (object)[\'success\' => false, \'msg\' => op_wg_why(op_wg_inbound($server_id))];\n        $dataArr = op_own_inbound($dataArr, $netType, $security, $tlsSettings);\n    }\n    if($serverType == "sanaei") $url = "$panel_url/panel/inbound/add";'),
    ('config.php', 'function getConnectionLink($server_id, $uniqid, $protocol, $remark, $port, $netType, $inbound_id = 0, $rahgozar = false, $customPath = false, $customPort = 0, $customSni = null) {\n', "function getConnectionLink($server_id, $uniqid, $protocol, $remark, $port, $netType, $inbound_id = 0, $rahgozar = false, $customPath = false, $customPort = 0, $customSni = null) {\n    if ($rahgozar && function_exists('op_links') && !in_array(strtolower((string)$protocol), ['vless', 'vmess', 'trojan'], true)) {\n        $op = op_links($server_id, $uniqid, $protocol, $remark, $port, $netType, $inbound_id);\n        if ($op) return $op;\n    }\n"),
    ('bot.php', "if (($text === '/panel' || $data === 'overalWebPanel') && ov_webpanel_ok()) {", "if ((string)($data ?? '') !== '' && function_exists('op_wg_plans')) { try { op_wg_plans(); } catch (Throwable $e) { error_log('wireguard: ' . $e->getMessage()); } }\nif (($text === '/panel' || $data === 'overalWebPanel') && ov_webpanel_ok()) {"),
    ('settings/ov_cron.php', '/* new members */\n', "if (function_exists('op_wg_plans')) { try { op_wg_plans(); } catch (Throwable $e) { error_log('wireguard: ' . $e->getMessage()); } }\n\n/* new members */\n"),
    ('panel/plans.php', "        if ($f['inbound_id'] > 0) {\n            // the inbound must exist on the panel, and the plan takes its network type\n", "        $opNote = '';\n        if ($f['protocol'] === 'wireguard' && $f['inbound_id'] < 1 && is_file(__DIR__ . '/../settings/op_own.php')) {   // WireGuard is always sold on an inbound that is there\n            $GLOBALS['connection'] = $GLOBALS['conn'];\n            require_once __DIR__ . '/../settings/xui_compat.php';\n            require_once __DIR__ . '/../settings/op_own.php';\n            $wg = op_wg_inbound($f['server_id']);\n            if ($wg !== false) {\n                if (!$wg || $wg[2] !== 1) throw new RuntimeException(op_wg_why($wg));\n                $f['inbound_id'] = $wg[0];\n                if ($f['acount'] < 1) $f['acount'] = 1000;\n                $opNote = ' سرویس\u200cها روی اینباند وایرگارد «' . $wg[1] . '» ساخته می\u200cشوند' . ($kind === 'single' ? ' و پلن در سربرگ «پلن اشتراکی» است.' : '.');\n            }\n        }\n        if ($f['inbound_id'] > 0) {\n            // the inbound must exist on the panel, and the plan takes its network type\n"),
    ('panel/plans.php', "flash('ok', 'پلن ذخیره شد.');", "flash('ok', 'پلن ذخیره شد.' . $opNote);"),
    ('panel/plans.php', "flash('ok', 'پلن ساخته شد و در ربات قابل خرید است.');", "flash('ok', 'پلن ساخته شد و در ربات قابل خرید است.' . $opNote);"),
    ('panel/plans.php', '<option>splithttp</option><option>udp</option><option>kcp</option><option>http</option><option>quic</option></select>', "<option>splithttp</option><option>kcp</option><?php if ($tab !== 'single'): ?><option>udp</option><option>http</option><option>quic</option><?php endif; ?></select>"),
]
# the same change in every place of a file: (file, old, new, how often it is there)
BOT_ALL = [
    ('bot.php', "if(ov_card_ok()) $keyboard[] = ", "$keyboard[] = [['text' => '-', 'callback_data' => 'ovPayOrder' . $hash_id]]; if(ov_card_ok()) $keyboard[] = ", 7),
    ('settings/gift2all.php', 'if($volume != 0) $gift = "$volume مگابایت حجم ";', '$gift = op_gift_text($opGB, $opDay);', 3),
    ('settings/gift2all.php', '$gift .= " و $day روز زمان";', '', 3),
    ('bot.php', "$lastmsg = $ticketInfo['text'];", "$lastmsg = op_ticket_text($ticketInfo['text']);", 3),
    ('bot.php', "$title = $ticketInfo['title'];", "$title = op_ticket_text($ticketInfo['title']);", 3),
    ('bot.php', "$ticketTitle = $ticketInfo['title'];", "$ticketTitle = op_ticket_text($ticketInfo['title']);", 2),
    ('bot.php', "$title = $row['title'];\n            $category = $row['category'];", "$title = op_ticket_text($row['title']);\n            $category = $row['category'];", 2),
    ('bot.php', "$title = $row['title'];\n                $category = $row['category'];", "$title = op_ticket_text($row['title']);\n                $category = $row['category'];", 1),
    ('bot.php', '$ticketTitle = str_replace(["/","\'","#"],[\'\\/\',"\\\'","\\#"],$ticketTitle);', '$ticketTitle = (string)$ticketTitle;', 2),
    ('bot.php', '$text = str_replace(["/","\'","#"],[\'\\/\',"\\\'","\\#"],$text);', '$text = (string)$text;', 3),
    ('bot.php', 'به دلیل مشکل فنی امکان افزایش حجم نیست. لطفا به مدیریت اطلاع بدید یا 5دقیقه دیگر دوباره تست کنید', 'سرویس تغییر نکرد: سرور الان جواب نمی\u200cدهد. چند دقیقه دیگر دوباره امتحان کنید.', 4),
    ('config.php', "'found' => $found, 'active' =>", '\'found\' => $found, \'offline\' => $serverType == "marzban" ? !isset($info->username) && ($info->detail ?? \'\') !== \'User not found\' : !is_array($response ?? null), \'active\' =>', 2),
    ('bot.php', 'ov_renew_sql()', 'ov_renew_sql($days ?? 1)', 3),
    ('pay/back.php', 'ov_renew_sql()', 'ov_renew_sql($days ?? 1)', 1),
    ('settings/tronChecker.php', 'ov_renew_sql()', 'ov_renew_sql($days ?? 1)', 1),
    ('settings/rewardReport.php', 'ov_renew_sql()', 'ov_renew_sql($days ?? 1)', 1),
    ('settings/ov_more.php', 'ov_renew_sql()', 'ov_renew_sql($days ?? 1)', 1),
    ('bot.php', '$expire_microdate = floor(microtime(true) * 1000) + (864000 * $days * 100);', '$expire_microdate = $days > 0 ? floor(microtime(true) * 1000) + (864000 * $days * 100) : 0;', 7),
    ('bot.php', '$expire_date = $date + (86400 * $days);', '$expire_date = $days > 0 ? $date + (86400 * $days) : 0;', 7),
    ('bot.php', '$newExpire = $time + $days * 86400;', '$newExpire = $days > 0 ? $time + $days * 86400 : 0;', 3),
    ('pay/back.php', '$expire_microdate = floor(microtime(true) * 1000) + (864000 * $days * 100);', '$expire_microdate = $days > 0 ? floor(microtime(true) * 1000) + (864000 * $days * 100) : 0;', 1),
    ('pay/back.php', '$expire_date = $date + (86400 * $days);', '$expire_date = $days > 0 ? $date + (86400 * $days) : 0;', 1),
    ('pay/back.php', '$newExpire = $time + $days * 86400;', '$newExpire = $days > 0 ? $time + $days * 86400 : 0;', 1),
    ('settings/tronChecker.php', '$expire_microdate = floor(microtime(true) * 1000) + (864000 * $days * 100);', '$expire_microdate = $days > 0 ? floor(microtime(true) * 1000) + (864000 * $days * 100) : 0;', 1),
    ('settings/tronChecker.php', '$expire_date = $date + (86400 * $days);', '$expire_date = $days > 0 ? $date + (86400 * $days) : 0;', 1),
    ('settings/tronChecker.php', '$newExpire = $time + $days * 86400;', '$newExpire = $days > 0 ? $time + $days * 86400 : 0;', 1),
    ('settings/rewardReport.php', '$expire_microdate = floor(microtime(true) * 1000) + (864000 * $days * 100);', '$expire_microdate = $days > 0 ? floor(microtime(true) * 1000) + (864000 * $days * 100) : 0;', 1),
    ('settings/rewardReport.php', '$expire_date = $date + (86400 * $days);', '$expire_date = $days > 0 ? $date + (86400 * $days) : 0;', 1),
    ('settings/rewardReport.php', '$newExpire = $time + $days * 86400;', '$newExpire = $days > 0 ? $time + $days * 86400 : 0;', 1),
    ('settings/ov_more.php', '$newExpire = $time + $days * 86400;', '$newExpire = $days > 0 ? $time + $days * 86400 : 0;', 1),
    ('bot.php', 'SET `expire_date` = `expire_date` + ?', 'SET `expire_date` = `expire_date` + IF(`expire_date` > 0, ?, 0)', 3),
    ('pay/back.php', 'SET `expire_date` = `expire_date` + ?', 'SET `expire_date` = `expire_date` + IF(`expire_date` > 0, ?, 0)', 1),
    ('settings/tronChecker.php', 'SET `expire_date` = `expire_date` + ?', 'SET `expire_date` = `expire_date` + IF(`expire_date` > 0, ?, 0)', 1),
    ('settings/rewardReport.php', 'SET `expire_date` = `expire_date` + ?', 'SET `expire_date` = `expire_date` + IF(`expire_date` > 0, ?, 0)', 1),
    ('settings/gift2all.php', 'SET `expire_date` = `expire_date` + ?', 'SET `expire_date` = `expire_date` + IF(`expire_date` > 0, ?, 0)', 3),
    ('panel/index.php', 'status=1 AND expire_date > ?', 'status=1 AND (expire_date = 0 OR expire_date > ?)', 1),
    ('panel/reports.php', 'status=1 AND expire_date > ?"', 'status=1 AND (expire_date = 0 OR expire_date > ?)"', 1),
    ('panel/stats.php', 'status=1 AND expire_date > ?', 'status=1 AND (expire_date = 0 OR expire_date > ?)', 1),
    ('panel/orders.php', 'status=1 AND expire_date > ?', 'status=1 AND (expire_date = 0 OR expire_date > ?)', 1),
    ('panel/user.php', 'status=1 AND expire_date > ?', 'status=1 AND (expire_date = 0 OR expire_date > ?)', 1),
    ('panel/reports.php', 'o.status=1 AND o.expire_date > ?', 'o.status=1 AND (o.expire_date = 0 OR o.expire_date > ?)', 2),
    ('settings/ov_tools.php', 'o.status=1 AND o.expire_date > ?', 'o.status=1 AND (o.expire_date = 0 OR o.expire_date > ?)', 1),
    ('config.php', "$link_status = $order['expire_date'] > time()  ?", "$link_status = (int)$order['expire_date'] === 0 || $order['expire_date'] > time() ?", 2),
    ('config.php', '        else $expire_microdate = ($now_microdate > $expiryTime) ?', '        elseif($editType != "renew") $expire_microdate = op_extend($expiryTime, $extend_date);\n        else  $expire_microdate = ($now_microdate > $expiryTime) ?', 2),
    ('config.php', "        $price = $order['amount'];\n        \n    \t$stmt", "        $price = $order['amount'];\n        $total = $up = $down = 0; $enable = false;\n    \t$stmt", 2),
    ('config.php', '$enable = $info->status =="active"?true:false;', '$enable = in_array($info->status ?? "", ["active", "on_hold"], true);', 2),
    ('settings/warnusers.php', '$enable = $info->status == "active"?true:false;', '$enable = in_array($info->status ?? "", ["active", "on_hold"], true);', 2),
    ('config.php', '                $leftgb = round( ($total - $up - $down) / 1073741824, 2) . " GB";\n', '                $leftgb = $found ? round( ($total - $up - $down) / 1073741824, 2) . " GB" : "⚠️";\n', 1),
    ('bot.php', 'لطفا یکی از سرور های زیر را انتخاب کنید", ov_target_keys', '👥 پیام برای چه کسانی فرستاده شود؟", ov_target_keys', 2),
    ('settings/ov_admin2.php', 'لطفا یکی از سرور های زیر را انتخاب کنید", ov_target_keys', '👥 پیام برای چه کسانی فرستاده شود؟", ov_target_keys', 1),
    ('bot.php', "($userInfo['isAdmin'] == true && $permissions['servers'])", "$userInfo['isAdmin'] == true", 2),
    ('bot.php', "$mainValues['valid_discount_code']));", "$mainValues['valid_discount_code']), $removeKeyboard);", 2),
    ('bot.php', '`active`=0 AND `step` < 10', '`active`=0 AND `step` <> 10', 18),
    ('bot.php', '`active` = 0 AND `step` < 10', '`active` = 0 AND `step` <> 10', 2),
    ('bot.php', 'active=0 AND step < 10', 'active=0 AND step <> 10', 1),
    ('config.php', '`active` = 0 AND `step` < 10', '`active` = 0 AND `step` <> 10', 1),
    ('panel/plans.php', 'step>=10', 'step=10', 2),
    ('bot.php', 'مدیریت سرور ها: $cname"', 'مدیریت سرور ها: " . op_server_name($match)', 4),
    ('bot.php', '"مدیریت سرور $cname"', '"مدیریت سرور " . op_server_name($match)', 3),
    ('config.php', "$acc_link = json_decode($order['link']) ?: [];", '$acc_link = op_order_links($order);', 2),
    ('config.php', "$settings['clients'][0]['enable'] = true;\n\n    $editedClient = $settings['clients'][$client_key];", "$settings['clients'][0]['enable'] = true;\n\n    $editedClient = $settings['clients'][0];", 2),
    ('config.php', '            $settings = $row->settings;\n            break;\n', "            $settings = $row->settings;\n            if (isset($uniqid) && function_exists('op_same_settings')) $settings = op_same_settings($settings, $uniqid, $protocol);\n            break;\n", 2),
]
# further changes end

NGX_PRIVATE = """    # OP_PRIVATE_PANEL_START: the web panel opens only on its own random address
    rewrite ^/overal-bot/t/\\d+/+panel(?:/|$) /__closed last;
    rewrite "^/([a-z0-9]{14})/?$" /overal-bot/panel/login.php last;
    rewrite "^/[a-z0-9]{14}/(.+)$" /overal-bot/$1 last;
    location = /overal-bot/panel { return 404; }
    location = /overal-bot/panel/ { internal; index index.php; }
    location ~ ^/overal-bot/panel/.*\\.php$ {
        internal;
        include snippets/fastcgi-php.conf;
        fastcgi_pass __PASS__;
        fastcgi_read_timeout 300;
    }
    # OP_PRIVATE_PANEL_END
"""


def private_vhost(text):
    """nginx file of the bot -> the same file with the private panel address, or None when it is not the file we know."""
    text = re.sub(r"    # OP_PRIVATE_PANEL_START.*?# OP_PRIVATE_PANEL_END\n", "", text, flags=re.S)
    m = re.search(r"fastcgi_pass\s+([^;]+);", text)
    anchor = re.search(r"^[ \t]*rewrite \^/overal-bot/t/.*$", text, re.M)
    if not m or not anchor:
        return None
    text = text[:anchor.start()] + NGX_PRIVATE.replace("__PASS__", m.group(1).strip()) + text[anchor.start():]
    text = re.sub(r"location = / \{ return 302 /overal-bot/panel/; \}", "location = / { return 404; }", text)
    text = re.sub(r"^[ \t]*location = /overal-bot/panel \{ return 301 /overal-bot/panel/; \}\n", "", text, flags=re.M)
    return text


def bot_vhost_file():
    for p in ("/etc/nginx/sites-available/overal-bot.conf", "/etc/nginx/sites-enabled/overal-bot.conf"):
        if os.path.isfile(p):
            return os.path.realpath(p)
    return ""


def web_panel_ready():
    try:
        return open(WEB_MARK, encoding="utf-8").read().strip() == WEB_VER
    except OSError:
        return False


def setup_private_panel(force=False):
    """Give the installed bot its private panel address. Returns (ok, message); on any problem everything is put back."""
    if not os.path.isfile(CONF_FILE) or not os.path.isfile(os.path.join(APP_DIR, "bot.php")):
        return False, "bot is not installed"
    if web_panel_ready() and not force:
        return True, "already done"
    vhost = bot_vhost_file()
    if detect_webserver() != "nginx" or not vhost:
        return False, "the bot is not served by nginx on this server"
    backup = {}

    def put(path, data):
        if path not in backup:
            backup[path] = open(path, "rb").read() if os.path.isfile(path) else None
        st = os.stat(path) if os.path.isfile(path) else os.stat(os.path.dirname(path))
        with open(path + ".op-new", "w", encoding="utf-8", newline="") as f:
            f.write(data)
        os.chmod(path + ".op-new", (st.st_mode & 0o777) if os.path.isfile(path) else 0o644)
        os.chown(path + ".op-new", st.st_uid, st.st_gid)
        os.replace(path + ".op-new", path)

    def undo(why):
        for path, data in backup.items():
            if data is None:
                os.remove(path) if os.path.isfile(path) else None
            else:
                with open(path, "wb") as f:
                    f.write(data)
        sh("nginx -t && systemctl reload nginx")
        log_line("private panel address: " + why)
        return False, why

    try:
        files = {}
        extra = PAY_EDITS + BOT_EDITS
        for name, old, new in WEB_EDITS + extra:
            path = os.path.join(APP_DIR, name)
            if (name.endswith("broadcast.php") or (name, old, new) in extra) and not os.path.isfile(path):
                continue
            if path not in files:
                with open(path, encoding="utf-8", newline="") as f:
                    files[path] = f.read()
            crlf = "\r\n" in files[path]
            o, n = (old.replace("\n", "\r\n"), new.replace("\n", "\r\n")) if crlf else (old, new)
            if n in files[path] and (o in n or o not in files[path]):
                continue
            if files[path].count(o) != 1:
                if (name, old, new) in extra:
                    log_line(f"bot: {name} is different from the version this update knows ({old.strip()[:50]})")
                    continue
                if "op_login_view.php" in new or "op_look.css" in new or name.endswith("broadcast.php"):  # not needed for the private address: the old pages keep working
                    log_line(f"look of the web panel: {name} is different from the version this update knows")
                    continue
                return undo(f"{name} is different from the version this update knows ({old.strip()[:50]})")
            files[path] = files[path].replace(o, n)
        for name, old, new, times in BOT_ALL:
            path = os.path.join(APP_DIR, name)
            if path not in files:
                if not os.path.isfile(path):
                    continue
                with open(path, encoding="utf-8", newline="") as f:
                    files[path] = f.read()
            if "\r\n" in files[path]:
                old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
            if old in new and new in files[path]:
                continue
            n = files[path].count(old)
            if n and n != times:
                log_line(f"bot: {name} is different from the version this update knows ({old.strip()[:50]}: {n} of {times})")
            files[path] = files[path].replace(old, new)
        ngx = private_vhost(open(vhost, encoding="utf-8").read())
        if not ngx:
            return undo("the nginx file of the bot is different from the version this update knows")
        put(os.path.join(APP_DIR, "settings", "op_webaccess.php"), WEB_BOT_PHP)
        put(os.path.join(APP_DIR, "core", "op_pay.php"), PAY_PHP)
        for name, body in BOT_FILES.items():
            put(os.path.join(APP_DIR, *name.split("/")), body)
        put(os.path.join(APP_DIR, "panel", "op_login_view.php"), WEB_LOGIN_PHP)
        put(os.path.join(APP_DIR, "panel", "assets", "op_base.css"), WEB_BASE_CSS)
        put(os.path.join(APP_DIR, "panel", "assets", "op_look.css"), WEB_LOOK_CSS)
        put(os.path.join(APP_DIR, "panel", "assets", "op_look.js"), WEB_LOOK_JS)
        for path, data in files.items():
            put(path, data)
        for path in backup:
            if not path.endswith(".php"):
                continue
            rc, out, err = sh(["php", "-l", path])
            if rc != 0:
                return undo(f"php check failed: {os.path.basename(path)} {out or err}"[:300])
        rc, res = run_php("""
            require_once '/var/www/html/overal-bot/core/master.php';
            $c = overal_q("SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='tenants' AND COLUMN_NAME='panel_path'");
            if (!$c) master_db()->query("ALTER TABLE tenants ADD COLUMN panel_path VARCHAR(32) NOT NULL DEFAULT '', ADD KEY k_panel_path (panel_path)");
            foreach (overal_q("SELECT id FROM tenants WHERE `status`<>'deleted'") ?: [] as $r) tenant_panel_code($r['id']);
            $ok = overal_q("SELECT COUNT(*) n FROM tenants WHERE `status`<>'deleted' AND CHAR_LENGTH(panel_path)<>14");
            echo json_encode(['ok' => $ok !== false && (int)$ok[0]['n'] === 0]);
        """, timeout=30)
        if not rc or not res.get("ok"):
            return undo("database: " + str(res.get("error") or "the address column could not be added")[:200])
        put(vhost, ngx)
        rc, out, err = sh("nginx -t")
        if rc != 0:
            return undo("nginx: " + (err or out)[-200:])
        cfg = open(CONF_FILE, encoding="utf-8").read()
        if "'panel_private'" not in cfg:
            put(CONF_FILE, re.sub(r"\n\)?\s*[\])];\s*$", lambda m: "\n    'panel_private' => true," + m.group(0), cfg, count=1))
        rc, out, err = sh(["php", "-r", "$c=require '" + CONF_FILE + "'; echo !empty($c['panel_private']) && !empty($c['db_pass']) ? 'yes' : 'no';"])
        if out != "yes":
            return undo("the bot's config file could not be updated")
        sh("systemctl reload nginx; systemctl reload 'php*-fpm'")
        with open(WEB_MARK, "w", encoding="utf-8") as f:
            f.write(WEB_VER)
        log_line("private panel address is on")
        return True, "ok"
    except Exception as exc:
        return undo(f"{type(exc).__name__}: {exc}"[:300])


def action_web_access(payload):
    """Over-Panel owner: new random address, username and password for the bot's web panel."""
    if not os.path.isfile(CONF_FILE):
        return {"ok": False, "error": "ربات فروش هنوز نصب نشده است."}
    ok_w, why = setup_private_panel()
    if not ok_w:
        return {"ok": False, "error": "آدرس اختصاصی پنل ربات فعال نشد: " + why}
    php_code = """
    require_once '/var/www/html/overal-bot/core/master.php';
    $out = function ($a) { echo json_encode($a, JSON_UNESCAPED_UNICODE); exit; };
    $id = (int)(overal_q("SELECT id FROM tenants WHERE `status`<>'deleted' ORDER BY id LIMIT 1")[0]['id'] ?? 0);
    if (!$id) $out(['ok' => false, 'error' => 'ربات ثبت نشده است.']);
    [$user, $pass] = tenant_panel_creds($id);
    $nu = strtolower(trim((string)getenv('OV_PUSER'))); $np = (string)getenv('OV_PPASS');
    if ($nu !== '' && $nu !== $user) { $e = overal_panel_user_error($nu, $id); if ($e !== '') $out(['ok' => false, 'error' => $e]); }
    if ($np !== '') { $e = overal_panel_pass_error($np); if ($e !== '') $out(['ok' => false, 'error' => $e]); }
    if ($nu !== '' && $nu !== $user) overal_q("UPDATE tenants SET panel_user=? WHERE id=?", 'si', $user = $nu, $id);
    if ($np !== '') overal_q("UPDATE tenants SET panel_pass_enc=? WHERE id=?", 'si', overal_encrypt($pass = $np), $id);
    if (getenv('OV_NEWADDR') === '1') tenant_panel_code($id, true);
    tenant_log($id, 'panel_access', 'changed in Over-Panel');
    $out(['ok' => true, 'panelUrl' => overal_panel_url($id), 'panelUser' => $user, 'panelPass' => $pass]);
    """
    ok_p, res = run_php(php_code, extra_env={
        "OV_PUSER": str(payload.get("panelUser") or ""),
        "OV_PPASS": str(payload.get("panelPass") or ""),
        "OV_NEWADDR": "1" if payload.get("newAddress") else "0",
    }, timeout=20)
    return res if ok_p else {"ok": False, "error": res.get("error", "update failed")}


def action_logs(payload):
    return {
        "ok": True,
        "installLog": tail_file(LOG_FILE, 100),
        "phpLog": tail_file(os.path.join(DATA_DIR, "php-errors.log"), 80),
        "cronLog": tail_file("/var/log/overal-cron.log", 80),
    }


def action_uninstall(payload):
    wipe_data = bool(payload.get("wipeData", False))
    if os.path.isfile(CONF_FILE) and os.path.isfile(os.path.join(APP_DIR, "core", "master.php")):
        run_php("""
        require_once '/var/www/html/overal-bot/core/master.php';
        $t = tenant_get(1);
        if ($t && !empty($t['bot_token'])) tg($t['bot_token'], 'deleteWebhook', ['drop_pending_updates' => 'false'], 6);
        echo '{"ok":true}';
        """, timeout=10)
    sh("rm -f /etc/nginx/sites-enabled/overal-dom-*.conf /etc/nginx/sites-available/overal-dom-*.conf /usr/local/sbin/overal-domains /usr/local/sbin/overal-ctl /etc/sudoers.d/overal /etc/logrotate.d/overal")
    for f in ("/etc/cron.d/overal", "/etc/cron.d/overal-domains", "/etc/nginx/sites-enabled/overal-bot.conf", "/etc/nginx/sites-available/overal-bot.conf"):
        if os.path.exists(f):
            try:
                os.remove(f)
            except Exception:
                pass
    sh("nginx -t >/dev/null 2>&1 && systemctl reload nginx >/dev/null 2>&1 || true")
    sh("a2dissite overal.conf >/dev/null 2>&1 && systemctl reload apache2 >/dev/null 2>&1 || true")
    if os.path.isdir(APP_DIR):
        shutil.rmtree(APP_DIR, ignore_errors=True)
    if wipe_data:
        sh("mysql -e 'DROP DATABASE IF EXISTS ovt_1; DROP DATABASE IF EXISTS overal_master;' >/dev/null 2>&1 || true")
        for d in (CONF_DIR, DATA_DIR):
            if os.path.isdir(d):
                shutil.rmtree(d, ignore_errors=True)
    return {"ok": True, "message": "ربات فروش VPN با موفقیت متوقف و حذف شد."}


def main():
    cmd = (sys.argv[1] if len(sys.argv) > 1 else "status").strip().lower()
    if cmd == "_worker":
        run_install_worker()
        return
    if cmd == "private-panel":
        if "--files" in sys.argv:  # what the setup changes, for a backup before it
            print("\n".join(sorted({os.path.join(APP_DIR, e[0]) for e in WEB_EDITS + PAY_EDITS + BOT_EDITS + BOT_ALL}) + [bot_vhost_file()]))
            return
        if "--show" in sys.argv:
            print(run_php("require_once '" + APP_DIR + "/core/master.php'; echo json_encode(['url' => overal_panel_url((int)(overal_q(\"SELECT id FROM tenants WHERE `status`<>'deleted' ORDER BY id LIMIT 1\")[0]['id'] ?? 0))]);")[1].get("url", ""))
            return
        ok_w, why = setup_private_panel(force="--force" in sys.argv)
        print(("ok: " if ok_w else "not changed: ") + why)
        sys.exit(0 if ok_w else 1)

    # the panel reads everything this script prints as one JSON reply, so a stray warning would break the page
    reply = os.dup(1)
    try:
        log = os.open("/var/log/overpanel-salesbot.err", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    except OSError:
        log = os.open(os.devnull, os.O_WRONLY)
    if not sys.stderr.isatty():
        os.dup2(log, 2)
    os.dup2(2, 1)

    raw_in = sys.stdin.read().strip() if not sys.stdin.isatty() else ""
    try:
        payload = json.loads(raw_in) if raw_in else {}
    except Exception:
        payload = {}

    handlers = {
        "status": action_status,
        "install": action_install,
        "toggle": action_toggle,
        "update-config": action_update_config,
        "rewebhook": action_rewebhook,
        "web-access": action_web_access,
        "connect-local": action_connect_local,
        "logs": action_logs,
        "uninstall": action_uninstall,
    }
    fn = handlers.get(cmd)
    if not fn:
        out = {"ok": False, "error": f"unknown action: {cmd}"}
    else:
        try:
            out = fn(payload)
        except Exception as exc:
            out = {"ok": False, "error": str(exc)}
    data = json.dumps(out).encode("ascii")
    while data:
        data = data[os.write(reply, data):]


if __name__ == "__main__":
    main()
