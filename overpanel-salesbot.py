#!/usr/bin/env python3
# Over-Panel v21.1 — Integrated VPN Sales Bot (Overal Bot + Web Panel) Manager
# Standalone deployment of Overal Sales Bot & Bot Web Panel (SaaS Owner Panel completely removed)
# Includes One-Click Quick Connect to the local Over-Panel server!
import json
import os
import re
import secrets
import shutil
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
    _, out, _ = sh("hostname -I | awk '{print $1}'")
    return out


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
            'panelUrl' => overal_panel_url(),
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
    if not email or "@" not in email:
        email = f"admin@{domain}"
    if not panel_pass:
        panel_pass = secrets.token_urlsafe(10).replace("-", "").replace("_", "")[:12]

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
            rc_ssl, out_ssl, err_ssl = sh(
                f"certbot --nginx --non-interactive --agree-tos --keep-until-expiring -m '{email}' -d '{domain}' --redirect",
                timeout=120,
            )
            if rc_ssl != 0:
                rc_ex, _, _ = sh(f"certbot install --nginx --cert-name '{domain}' --redirect --non-interactive", timeout=30)
                if rc_ex != 0:
                    raise RuntimeError(f"دریافت SSL برای {domain} ناموفق بود (رکورد A دامنه باید به IP همین سرور باشد، پروکسی کلودفلر خاموش و پورت 80 باز باشد): {(err_ssl or out_ssl)[-280:]}")
            sh("nginx -t && systemctl reload nginx")
        else:
            apc_file = "/etc/apache2/sites-available/overal.conf"
            with open(apc_file, "w", encoding="utf-8") as af:
                af.write(build_apache_vhost(domain))
            sh("a2enmod rewrite deflate expires >/dev/null 2>&1; a2ensite overal.conf >/dev/null 2>&1; systemctl reload apache2")
            rc_ssl, out_ssl, err_ssl = sh(
                f"certbot --apache --non-interactive --agree-tos --keep-until-expiring -m '{email}' -d '{domain}' --redirect",
                timeout=120,
            )
            if rc_ssl != 0:
                raise RuntimeError(f"دریافت SSL آپاچی برای {domain} ناموفق بود: {(err_ssl or out_ssl)[-280:]}")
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
        sh("command -v ufw >/dev/null && ufw status | grep -q 'Status: active' && { ufw allow 80 >/dev/null; ufw allow 443 >/dev/null; } || true")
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


def action_magic_link(payload):
    if not os.path.isfile(CONF_FILE):
        return {"ok": False, "error": "ربات فروش هنوز نصب نشده است."}
    php_code = """
    require_once '/var/www/html/overal-bot/core/master.php';
    $t = tenant_get(1);
    if (!$t) { echo '{"ok":false,"error":"ربات ثبت نشده است."}'; exit; }
    $url = overal_panel_login_link(1);
    echo json_encode(['ok' => true, 'url' => $url], JSON_UNESCAPED_UNICODE);
    """
    ok_p, res = run_php(php_code, timeout=15)
    return res if ok_p else {"ok": False, "error": res.get("error", "magic-link failed")}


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
        "magic-link": action_magic_link,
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
    sys.stdout.write(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
