#!/usr/bin/env python3
import urllib.error, urllib.request
import base64, hashlib, html, importlib.util, io, json, os, re, shutil, sqlite3, ssl, subprocess, tarfile, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DB_PATH = "/etc/over-panel/over-panel.db"
DB_URI = f"file:{DB_PATH}?mode=ro"
WG_CACHE_PATH = "/etc/over-panel/wg_stats_cache.json"
NGINX_CONF = "/etc/nginx/conf.d/overpanel-online-badge.conf"
JS_PATH = "/usr/local/over-panel/ov_online_badge.js"
PROXY_PORT = 12054
SUB_PROXY_PORT = 12096
API_PORT = 2055
WINDOW_SEC = 120
WG_WINDOW_SEC = 150

LAST_STATE = {
    "port": None, "listen": None, "cert": None, "key": None,
    "sub_port": None, "sub_path": "/sub/", "sub_cert": None, "sub_key": None,
    "pub_ip": "",
}

WG_LOCK = threading.Lock()
WG_SUB_MAP = {}       # sub_id -> dict(peer info, conf, uri, iid, port, remark, pname)
WG_PREV_BYTES = {}    # port_str -> (rx_bytes, tx_bytes)
WG_PREV_KERNEL = {}   # pubkey -> (rx_bytes, tx_bytes)
WG_PENDING = {}       # iid -> [pending_up, pending_down]
WG_ACTIVE_TS = {}     # port_str -> unix_sec
WG_CT_SYNCED = set()  # iid synced into client_traffics



HAPP_CACHE = {}


def generate_qr_png(data):
    data = str(data or "").strip()
    if not data:
        return None
    try:
        pr = subprocess.run(
            ["qrencode", "-t", "PNG", "-s", "8", "-m", "2", "-l", "M", "-o", "-"],
            input=data.encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=5,
        )
        if pr.returncode == 0 and pr.stdout:
            return pr.stdout
    except Exception:
        pass
    return None


def encrypt_happ_url(sub_url):
    sub_url = str(sub_url or "").strip()
    if not sub_url:
        return ""
    if sub_url in HAPP_CACHE:
        return HAPP_CACHE[sub_url]
    try:
        req = urllib.request.Request(
            "https://crypto.happ.su/api.php",
            data=json.dumps({"url": sub_url}).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "Over-Panel/1.0"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=6) as resp:
            raw = resp.read().decode("utf-8", errors="ignore").strip()
        enc = raw if raw.startswith("happ://") else ""
        if not enc:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                enc = str(obj.get("encrypted_link") or obj.get("url") or obj.get("result") or "").strip()
        if enc:
            HAPP_CACHE[sub_url] = enc
            return enc
    except Exception:
        pass
    return f"happ://add/{sub_url}"


def run_cmd(cmd, timeout=5):
    try:
        return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)
    except Exception:
        return subprocess.CompletedProcess(cmd, 1, "", "")


def load_wg_cache():
    try:
        if os.path.isfile(WG_CACHE_PATH):
            d = json.load(open(WG_CACHE_PATH, encoding="utf-8"))
            if isinstance(d, dict):
                return d
    except Exception:
        pass
    return {}


def save_wg_cache(data):
    try:
        tmp = WG_CACHE_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, WG_CACHE_PATH)
    except Exception:
        pass


def get_public_ip():
    if LAST_STATE.get("pub_ip"):
        return LAST_STATE["pub_ip"]
    for url in ("https://api.ipify.org", "https://ifconfig.me/ip"):
        r = run_cmd(["curl", "-s4", "--max-time", "3", url], timeout=4)
        ip = (r.stdout or "").strip()
        if re.match(r"^\d+\.\d+\.\d+\.\d+$", ip):
            LAST_STATE["pub_ip"] = ip
            return ip
    r = run_cmd(["hostname", "-I"], timeout=2)
    ips = [x for x in (r.stdout or "").split() if re.match(r"^\d+\.\d+\.\d+\.\d+$", x)]
    return ips[0] if ips else "127.0.0.1"


def get_panel_settings():
    con = sqlite3.connect(DB_URI, uri=True, timeout=2.0)
    try:
        rows = dict(
            con.execute(
                "SELECT key, value FROM settings WHERE key IN "
                "('webPort','webListen','webCertFile','webKeyFile','webBasePath',"
                "'subPort','subListen','subPath','subDomain','subURI','subCertFile','subKeyFile')"
            ).fetchall()
        )
    finally:
        con.close()

    def parse_port(val, default):
        try:
            p = int(str(val or "").strip())
            return p if 1 <= p <= 65535 else default
        except ValueError:
            return default

    port = parse_port(rows.get("webPort"), 2053)
    sub_port = parse_port(rows.get("subPort"), 2096)

    listen = str(rows.get("webListen") or "").strip()
    if not listen or listen in ("0.0.0.0", "::", "*"):
        listen = "127.0.0.1"

    sub_listen = str(rows.get("subListen") or "").strip()
    if not sub_listen or sub_listen in ("0.0.0.0", "::", "*"):
        sub_listen = "127.0.0.1"

    cert = str(rows.get("webCertFile") or "").strip()
    key = str(rows.get("webKeyFile") or "").strip()
    if not (cert and key and os.path.isfile(cert) and os.path.isfile(key)):
        cert, key = "", ""

    sub_cert = str(rows.get("subCertFile") or "").strip()
    sub_key = str(rows.get("subKeyFile") or "").strip()
    if not (sub_cert and sub_key and os.path.isfile(sub_cert) and os.path.isfile(sub_key)):
        sub_cert, sub_key = "", ""

    sub_path = str(rows.get("subPath") or "/sub/").strip()
    if not sub_path.startswith("/"):
        sub_path = "/" + sub_path
    if not sub_path.endswith("/"):
        sub_path += "/"

    return {
        "base": ("/" + str(rows.get("webBasePath") or "").strip().strip("/") + "/").replace("//", "/"),
        "port": port, "listen": listen, "cert": cert, "key": key,
        "sub_port": sub_port, "sub_listen": sub_listen,
        "sub_cert": sub_cert, "sub_key": sub_key, "sub_path": sub_path,
        "sub_uri": str(rows.get("subURI") or "").strip().rstrip("/"),
        "sub_domain": str(rows.get("subDomain") or "").strip(),
    }


def derive_wg_pubkey(priv_b64):
    if not priv_b64:
        return ""
    try:
        p = subprocess.run(
            ["wg", "pubkey"], input=priv_b64.strip() + "\n",
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=2
        )
        if p.returncode == 0 and p.stdout.strip():
            return p.stdout.strip()
    except Exception:
        pass
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("ovd", "/usr/local/over-panel/overpanel-direct.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m.curve25519_public_key(priv_b64.strip()) or ""
    except Exception:
        return ""


def build_wg_conf(remark, peer_name, peer, srv_pub, server_ip, port, mtu):
    cl_priv = str(peer.get("privateKey") or "").strip()
    allowed = peer.get("allowedIPs") or ["10.0.0.2/32"]
    addr = allowed[0] if isinstance(allowed, list) and allowed else "10.0.0.2/32"
    ka = int(peer.get("keepAlive") or 15)
    c_mtu = min(1420, max(1200, int(mtu or 1280)))
    return "\n".join([
        "[Interface]",
        f"# {remark} ({peer_name})",
        f"PrivateKey = {cl_priv}",
        f"Address = {addr}",
        "DNS = 1.1.1.1, 8.8.8.8",
        f"MTU = {c_mtu}",
        "",
        "[Peer]",
        f"PublicKey = {srv_pub}",
        f"Endpoint = {server_ip}:{port}",
        "AllowedIPs = 0.0.0.0/0",
        f"PersistentKeepalive = {ka}",
    ]) + "\n"


def build_wg_uri(remark, peer_name, peer, srv_pub, server_ip, port, mtu):
    cl_priv = str(peer.get("privateKey") or "").strip()
    allowed = peer.get("allowedIPs") or ["10.0.0.2/32"]
    addr = allowed[0] if isinstance(allowed, list) and allowed else "10.0.0.2/32"
    c_mtu = min(1420, max(1200, int(mtu or 1280)))
    qp = urllib.parse.urlencode({
        "publickey": srv_pub,
        "address": addr,
        "mtu": str(c_mtu),
        "reserved": "0,0,0",
    })
    label = urllib.parse.quote(f"{remark}-{peer_name}")
    return f"wireguard://{urllib.parse.quote(cl_priv, safe='')}@{server_ip}:{port}?{qp}#{label}"


def make_wg_sub_id(iid, pk, pname, native_sid=""):
    if native_sid:
        return re.sub(r"[^a-zA-Z0-9_-]", "", native_sid)[:32]
    return hashlib.sha256(f"{iid}:{pk}:{pname}:ovwgsub".encode("utf-8")).hexdigest()[:16]


def wg_address(con, iid, port, host):
    """host:port that the configs of a WireGuard inbound show: the host list of the panel, then the tunnel address of our window, then the
    share address of the inbound, as the panel itself does it; otherwise this server."""
    try:
        rows = con.execute("SELECT address, port FROM hosts WHERE inbound_id = ? AND COALESCE(is_disabled, 0) = 0 ORDER BY sort_order, id", (int(iid),)).fetchall()
        for a, p in rows:
            if str(a or "").strip():
                return str(a).strip().strip("[]"), str(int(p or 0) or port)
    except (sqlite3.Error, ValueError):
        pass
    try:
        with open("/etc/over-panel/wg_extproxy.json", encoding="utf-8") as f:
            for e in json.load(f).get(str(iid)) or []:
                if str(e.get("dest") or "").strip():
                    return str(e["dest"]).strip().strip("[]"), str(int(e.get("port") or 0) or port)
    except (OSError, ValueError, AttributeError):
        pass
    try:
        how, addr, listen = con.execute("SELECT share_addr_strategy, share_addr, listen FROM inbounds WHERE id = ?", (int(iid),)).fetchone()
        addr = str((addr if how == "custom" else listen if how == "listen" else "") or "").strip().strip("[]")
        if addr and addr not in ("0.0.0.0", "::", "*", "127.0.0.1", "::1", "localhost") and addr[0] not in "/@":
            return addr, str(port)
    except (sqlite3.Error, TypeError):
        pass
    return host, str(port)


def refresh_wg_sub_map(cfg=None):
    """Build deterministic subId entries for all WireGuard peers so Nginx routes <subPath><subId> seamlessly."""
    if not os.path.isfile(DB_PATH):
        return []
    if cfg is None:
        cfg = get_panel_settings()
    pub_ip = get_public_ip()
    con = sqlite3.connect(DB_URI, uri=True, timeout=2.0)
    new_map = {}
    try:
        rows = con.execute(
            "SELECT id, port, remark, up, down, total, expiry_time, settings, enable "
            "FROM inbounds WHERE lower(protocol)='wireguard'"
        ).fetchall()
        where = {r[0]: wg_address(con, r[0], r[1], pub_ip) for r in rows}
    finally:
        con.close()

    for iid, port, remark, up, down, total, exp, settings_raw, enable in rows:
        p = str(port)
        rem = str(remark or f"WG-{p}").strip()
        try:
            sobj = json.loads(settings_raw or "{}")
        except Exception:
            sobj = {}
        peers = sobj.get("peers") if isinstance(sobj.get("peers"), list) else []
        srv_pub = derive_wg_pubkey(str(sobj.get("secretKey") or ""))
        mtu = int(sobj.get("mtu") or 1280)
        host, hport = where[iid]
        host = f"[{host}]" if ":" in host else host
        for idx, peer in enumerate(peers, start=1):
            if not isinstance(peer, dict):
                continue
            pname = str(peer.get("email") or peer.get("remark") or peer.get("name") or f"wg-peer-{idx}").strip()
            pk = str(peer.get("publicKey") or "").strip()
            sid = make_wg_sub_id(iid, pk, pname, str(peer.get("subId") or "").strip())
            new_map[sid] = {
                "sid": sid,
                "iid": int(iid),
                "port": p,
                "remark": rem,
                "pname": pname,
                "pk": pk,
                "enable": bool(enable),
                "total": int(total or 0),
                "expiry": int(exp or 0),
                "host": f"{host}:{hport}",
                "conf": build_wg_conf(rem, pname, peer, srv_pub, host, hport, mtu),
                "uri": build_wg_uri(rem, pname, peer, srv_pub, host, hport, mtu),
            }

    with WG_LOCK:
        WG_SUB_MAP.clear()
        WG_SUB_MAP.update(new_map)
    return sorted(new_map.keys())


def badge_version():
    """v<installed version>-<script build>: the panel shows this version and browsers reload the script after every update."""
    ver = ""
    try:
        with open("/usr/local/over-panel/VERSION", encoding="utf-8") as f:
            m = re.search(r"\d+\.\d+\.\d+", f.read())
            ver = m.group(0) if m else ""
    except OSError:
        pass
    try:
        build = int(os.path.getmtime(JS_PATH))
    except OSError:
        build = 0
    return f"v{ver or '1.7.7'}-{build}"


# one line for every app that fetches its subscription: overpanel-sessions.py takes the name of the device from it
SUB_LOG = "/var/log/nginx/ov_sub.log"
SUB_LOG_FORMAT = """log_format ov_sub escape=json '{"t":"$msec","ip":"$remote_addr","u":"$uri","s":"$status","a":"$http_user_agent",'
    '"h":"$http_x_hwid","o":"$http_x_device_os","v":"$http_x_ver_os","m":"$http_x_device_model"}';"""


def sub_page_locations(sub_path, upstream, ssl_proxy):
    """Browsers get the subscription page from sub_page.html (through this API); VPN apps keep talking to the panel."""
    if not sub_path or sub_path == "/" or not re.match(r"^/[A-Za-z0-9._~/-]+/$", sub_path):
        return ""
    hdr = """        proxy_http_version 1.1;
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
"""
    return f"""    # === OP_SUB_PAGE_START ===
    location ^~ {sub_path} {{
        set $ov_html 0;
        if ($http_accept ~* "text/html") {{ set $ov_html 1; }}
        if ($arg_raw != "") {{ set $ov_html 0; }}
        if ($request_method != GET) {{ set $ov_html 0; }}
        error_page 418 = @ov_sub_page;
        recursive_error_pages on;
        if ($ov_html = 1) {{ return 418; }}
        access_log {SUB_LOG} ov_sub;
        proxy_pass {upstream};
{hdr}        proxy_read_timeout 120s;
{ssl_proxy}    }}
    location @ov_sub_page {{
        proxy_pass http://127.0.0.1:{API_PORT};
{hdr}        proxy_set_header X-OV-Sub-Page 1;
        proxy_connect_timeout 2s;
        proxy_read_timeout 20s;
        proxy_intercept_errors on;
        recursive_error_pages on;
        error_page 502 503 504 = @ov_sub_direct;
    }}
    location @ov_sub_direct {{
        proxy_pass {upstream};
{hdr}        proxy_read_timeout 120s;
{ssl_proxy}    }}
    # === OP_SUB_PAGE_END ===
"""


# The new interface is one script. On a weak line (phones) it can stop half way, and what stays is the bare page of the program
# below it, which looks like an old version. So the page is covered until the script is there; a script that did not arrive is
# fetched again, and only a browser that cannot run it gets the bare page. No single quotes and no dollar sign in here: it stands
# in an nginx string, and nginx takes no parameter above 4096 characters.
BOOT_HEAD = (
    '(function(w,d){var l=0,f=/lang=(fa|ar)/.test(d.cookie)||/^(fa|ar)/.test(navigator.language||""),b=d.createElement("div");'
    'try{l=localStorage.getItem("op_ui_theme_v16")=="ivory"}catch(e){}'
    'b.id="op-boot";b.dir=f?"rtl":"ltr";'
    'b.innerHTML="<style>#op-boot{position:fixed;inset:0;z-index:2147483647;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:18px;'
    'padding:24px;text-align:center;font:500 14px/1.9 Vazirmatn,Vazir,system-ui,sans-serif;background:"+(l?"#f3f4f6;color:#414a59":"#0d0e10;color:#b4b5ae")+";opacity:0;animation:opbI .25s .6s forwards}'
    '#op-boot i{width:32px;height:32px;border-radius:50%;border:3px solid;border-color:currentColor transparent transparent;opacity:.75;animation:opbR .9s linear infinite}'
    '#op-boot p{margin:0;max-width:320px}#op-boot a{display:inline-block;padding:8px 20px;border-radius:12px;border:1px solid;color:inherit;text-decoration:none;font-weight:700;cursor:pointer}'
    '@keyframes opbI{to{opacity:1}}@keyframes opbR{to{transform:rotate(360deg)}}</style><i></i><p></p>";'
    'd.body.appendChild(b);'
    'w.__opBoot=function(k){var p=b.querySelector("p"),a;'
    'p.textContent=k==1?(f?"\u0627\u06cc\u0646\u062a\u0631\u0646\u062a \u0636\u0639\u06cc\u0641 \u0627\u0633\u062a\u061b \u062f\u0631 \u062d\u0627\u0644 \u062a\u0644\u0627\u0634 \u062f\u0648\u0628\u0627\u0631\u0647\u2026":"Weak connection, trying again\u2026")'
    ':(f?"\u0635\u0641\u062d\u0647 \u06a9\u0627\u0645\u0644 \u0628\u0627\u0632 \u0646\u0634\u062f. \u0627\u06cc\u0646\u062a\u0631\u0646\u062a \u0631\u0627 \u0628\u0631\u0631\u0633\u06cc \u06a9\u0646\u06cc\u062f.":"The page did not load completely. Check your connection.");'
    'if(k==2&&!b.querySelector("a")){b.querySelector("i").remove();a=d.createElement("a");a.textContent=f?"\u062a\u0644\u0627\u0634 \u062f\u0648\u0628\u0627\u0631\u0647":"Try again";a.onclick=function(){location.reload()};b.appendChild(a)}}'
    '})(window,document)'
)
BOOT_TAIL = (
    '(function(w,d){if(w.__opOK)return;var u="/__ov_badge.js?v=@V@",b=d.getElementById("op-boot"),s={},n=0,c;'
    'try{s=w.sessionStorage;if(localStorage.getItem("op_bare")=="@V@")c=9}catch(e){}'
    'c=c||+s.op_try||0;if(c>1){try{localStorage.setItem("op_bare","@V@");s.removeItem("op_try")}catch(e){}if(b)b.remove();return}'
    'try{w.stop()}catch(e){}'
    'function again(){if(++n>1&&w.__opBoot)w.__opBoot(1);if(n<12)setTimeout(go,Math.min(5e3,400*n));else if(w.__opBoot)w.__opBoot(2)}'
    'function go(){fetch(u,{cache:"reload"}).then(function(r){if(!r.ok)throw 0;return r.text()}).then(function(t){if(t.slice(-40).indexOf("OP_END")<0)throw 0;'
    'try{s.op_try=c+1}catch(e){}location.reload()}).catch(again)}'
    'go()})(window,document)'
)


def boot_filter():
    v = badge_version()
    tag = '<script nonce="$ov_nonce" data-cfasync="false">'   # the page only runs scripts that carry the number of this answer
    return (f"        set $ov_b1 '{BOOT_HEAD}';\n        set $ov_b2 '{BOOT_TAIL.replace('@V@', v)}';\n"
            f"        sub_filter_once on;\n        sub_filter '</body>' '{tag}$ov_b1</script>"
            f"<script data-cfasync=\"false\" src=\"/__ov_badge.js?v={v}\"></script>{tag}$ov_b2</script></body>';\n")


def build_nginx_conf(cfg, wg_sids):
    port = cfg["port"]
    listen = cfg["listen"]
    cert, key = cfg["cert"], cfg["key"]
    sub_port = cfg["sub_port"]
    sub_listen = cfg["sub_listen"]
    sub_cert, sub_key = cfg["sub_cert"], cfg["sub_key"]
    sub_path = cfg["sub_path"]

    use_ssl = bool(cert and key)
    scheme = "https" if use_ssl else "http"
    listen_block = (
        f"    listen {PROXY_PORT} ssl;\n"
        f"    listen [::]:{PROXY_PORT} ssl;\n"
        f"    ssl_certificate {cert};\n"
        f"    ssl_certificate_key {key};\n"
        if use_ssl
        else f"    listen {PROXY_PORT};\n    listen [::]:{PROXY_PORT};\n"
    )
    ssl_proxy = "        proxy_ssl_verify off;\n" if use_ssl else ""

    wg_loc_blocks = ""
    for sid in wg_sids:
        wg_loc_blocks += f"""    location = {sub_path}{sid} {{
        proxy_pass http://127.0.0.1:{API_PORT};
        proxy_set_header Host $http_host;
        proxy_set_header X-Forwarded-Proto $scheme;
        add_header Cache-Control "no-store" always;
    }}
"""

    same_port = (sub_port == port)
    sub_locs = sub_page_locations(
        sub_path,
        f"{scheme}://{listen}:{port}" if same_port else f"{'https' if (sub_cert and sub_key) else 'http'}://{sub_listen}:{sub_port}",
        ssl_proxy if same_port else ("        proxy_ssl_verify off;\n" if (sub_cert and sub_key) else ""),
    )
    panel_server = f"""server {{
{listen_block}    server_name _;
    client_max_body_size 100m;

    # below the base path too, because the cookie of the login is only sent there
    location ~ "^/(?:[^/]+/)*__ov_(?<ovk>onlines|multiplier|notes|sessions|split|tgproxy)$" {{
        proxy_pass http://127.0.0.1:{API_PORT}/__ov_$ovk$is_args$args;
        proxy_read_timeout 180s;
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $ov_ip;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $ov_proto;
        proxy_set_header X-OV-Reseller "";
        proxy_set_header X-OV-Sub-Page "";
        proxy_hide_header Cache-Control;
        add_header Cache-Control "no-store" always;
    }}
    location ^~ /__ov_tun/ {{
        proxy_pass http://127.0.0.1:{API_PORT};
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $ov_ip;
        proxy_read_timeout 600s;
        proxy_buffering off;
    }}
    location = /__ov_qr {{
        proxy_pass http://127.0.0.1:{API_PORT};
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $ov_ip;
        add_header Cache-Control "no-store" always;
    }}

    location = /__ov_happ {{
        proxy_pass http://127.0.0.1:{API_PORT};
        proxy_set_header Host $http_host;
        add_header Cache-Control "no-store" always;
    }}



    # === OP_OPENAPI_NGX_START ===
    location = /__ov_openapi.json {{
        alias /usr/local/over-panel/dist/openapi.json;
        default_type application/json;
    }}
    location ~* /panel/api/openapi[.]json$ {{
        alias /usr/local/over-panel/dist/openapi.json;
        default_type application/json;
    }}
    # === OP_OPENAPI_NGX_END ===

    location = /__ov_badge.js {{
        alias {JS_PATH};
        default_type application/javascript;
        add_header Cache-Control $ov_badge_cache always;
    }}

{(wg_loc_blocks + sub_locs) if same_port else ""}    gzip on;
    gzip_types text/plain text/css application/json application/javascript text/xml application/xml text/javascript;
    gzip_min_length 1024;
    gzip_comp_level 5;
    gzip_proxied any;
    gzip_vary on;

    # the API of a reseller (must stand before the next block, which also has /api/ in it)
    location ~* "^(?:/[^/]+)?/reseller/[a-z0-9_-]+/api(?:/.*)?$" {{
        proxy_pass http://127.0.0.1:{API_PORT};
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $ov_ip;
        proxy_set_header X-Forwarded-Proto $ov_proto;
        proxy_set_header X-OV-Reseller 1;
        client_max_body_size 256k;
        proxy_connect_timeout 3s;
        proxy_read_timeout 60s;
    }}

    location ~* ^/.+/(api|assets|static|res)/ {{
        proxy_pass {scheme}://{listen}:{port};
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $ov_ip;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $ov_proto;
        proxy_read_timeout 120s;
{ssl_proxy}    }}

    location ~* ^/[^/]+/(assets|panel/api|api)/ {{
        proxy_pass {scheme}://{listen}:{port};
        proxy_http_version 1.1;
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $ov_ip;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $ov_proto;
        proxy_buffering off;
        proxy_read_timeout 120s;
{ssl_proxy}    }}



    # who of the reseller's customers was connected, and from where
    location ~* "^(?:/[^/]+)?/reseller-api/portal/client/sessions$" {{
        rewrite ^ /__ov_rsessions break;
        proxy_pass http://127.0.0.1:{API_PORT};
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $ov_ip;
        proxy_set_header X-Forwarded-Proto $ov_proto;
        client_max_body_size 8k;
        proxy_read_timeout 30s;
    }}

    # === OP_RESELLER_CLEAN_NGX_V2 ===
    location ~* "^(?:/[^/]+)?/reseller/(?:sub-preview|manifest)" {{
        proxy_pass {scheme}://{listen}:{port};
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $ov_conn_upgrade;
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $ov_ip;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $ov_proto;
        proxy_read_timeout 300s;
    }}
    # every reseller has an own secret address; /reseller itself and unknown addresses are answered with 404
    location ~* "^(?:/[^/]+)?/reseller(?:/.*)?$" {{
        proxy_pass http://127.0.0.1:{API_PORT};
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $ov_ip;
        proxy_set_header X-Forwarded-Proto $ov_proto;
        proxy_set_header X-OV-Reseller 1;
        proxy_connect_timeout 3s;
        proxy_read_timeout 60s;
    }}
    # === OP_RESELLER_CLEAN_NGX_END ===

    location / {{
        proxy_pass {scheme}://{listen}:{port};
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $ov_conn_upgrade;
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $ov_ip;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $ov_proto;
        proxy_set_header Accept-Encoding "";
        proxy_read_timeout 300s;
{ssl_proxy}
{boot_filter()}    }}
}}
"""

    sub_server = ""
    if not same_port:
        sub_ssl = bool(sub_cert and sub_key)
        sub_scheme = "https" if sub_ssl else "http"
        sub_listen_block = (
            f"    listen {SUB_PROXY_PORT} ssl;\n"
            f"    listen [::]:{SUB_PROXY_PORT} ssl;\n"
            f"    ssl_certificate {sub_cert};\n"
            f"    ssl_certificate_key {sub_key};\n"
            if sub_ssl
            else f"    listen {SUB_PROXY_PORT};\n    listen [::]:{SUB_PROXY_PORT};\n"
        )
        sub_ssl_proxy = "        proxy_ssl_verify off;\n" if sub_ssl else ""
        sub_server = f"""
server {{
{sub_listen_block}    server_name _;
    client_max_body_size 20m;
    gzip on;
    gzip_proxied any;
    gzip_comp_level 5;
    gzip_vary on;
    gzip_types text/plain application/json;

{wg_loc_blocks}{sub_locs}    location / {{
        proxy_pass {sub_scheme}://{sub_listen}:{sub_port};
        proxy_http_version 1.1;
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
{sub_ssl_proxy}    }}
}}
"""

    return f"""{SUB_LOG_FORMAT}

map $http_upgrade $ov_conn_upgrade {{
    default upgrade;
    ''      "";
}}

map $upstream_http_content_security_policy $ov_nonce {{
    default "";
    "~nonce-(?<ovn>[A-Za-z0-9+/=_-]+)" $ovn;
}}

# behind the domain of the panel (nginx of this server): the visitor and https are what that one says
map "$remote_addr $http_x_forwarded_proto" $ov_proto {{
    default $scheme;
    "~^(?:127[.]0[.]0[.]1|::1) (?<ovp>https?)$" $ovp;
}}
map "$remote_addr $http_x_real_ip" $ov_ip {{
    default $remote_addr;
    "~^(?:127[.]0[.]0[.]1|::1) (?<ovi>[0-9a-fA-F.:]+)$" $ovi;
}}

# the script carries its version in the address, so a browser that has it need not ask for it again on every page
map $arg_v $ov_badge_cache {{
    default "private, max-age=31536000";
    ''      "no-cache, must-revalidate";
}}

{panel_server}{sub_server}"""


def ensure_iptables_proxy(tool, panel_port, sub_port):
    if run_cmd(["which", tool]).returncode != 0:
        return

    # NAT Redirect chain for BOTH panel webPort -> 12054 and subPort -> 12096
    run_cmd([tool, "-t", "nat", "-N", "OV_PANEL_PROXY"])
    if run_cmd([tool, "-t", "nat", "-C", "PREROUTING", "-j", "OV_PANEL_PROXY"]).returncode != 0:
        run_cmd([tool, "-t", "nat", "-I", "PREROUTING", "1", "-j", "OV_PANEL_PROXY"])

    desired_nat = [
        (panel_port, PROXY_PORT),
    ]
    if sub_port and sub_port != panel_port and sub_port != SUB_PROXY_PORT:
        desired_nat.append((sub_port, SUB_PROXY_PORT))

    cur_nat = run_cmd([tool, "-t", "nat", "-S", "OV_PANEL_PROXY"]).stdout
    need_nat_rebuild = False
    for src_p, dst_p in desired_nat:
        exp = f"-A OV_PANEL_PROXY ! -i lo -p tcp -m tcp --dport {src_p} -j REDIRECT --to-ports {dst_p}"
        if exp not in cur_nat:
            need_nat_rebuild = True
    if need_nat_rebuild or len([l for l in cur_nat.splitlines() if l.startswith("-A OV_PANEL_PROXY")]) != len(desired_nat):
        run_cmd([tool, "-t", "nat", "-F", "OV_PANEL_PROXY"])
        for src_p, dst_p in desired_nat:
            run_cmd([
                tool, "-t", "nat", "-A", "OV_PANEL_PROXY",
                "!", "-i", "lo", "-p", "tcp", "--dport", str(src_p),
                "-j", "REDIRECT", "--to-ports", str(dst_p),
            ])

    # Allow redirected traffic to local 12054 and 12096 in INPUT
    run_cmd([tool, "-t", "filter", "-N", "OV_PANEL_IN"])
    if run_cmd([tool, "-t", "filter", "-C", "INPUT", "-j", "OV_PANEL_IN"]).returncode != 0:
        run_cmd([tool, "-t", "filter", "-I", "INPUT", "1", "-j", "OV_PANEL_IN"])
    for p in (PROXY_PORT, SUB_PROXY_PORT):
        if run_cmd([tool, "-t", "filter", "-C", "OV_PANEL_IN", "-p", "tcp", "--dport", str(p), "-j", "ACCEPT"]).returncode != 0:
            run_cmd([tool, "-t", "filter", "-A", "OV_PANEL_IN", "-p", "tcp", "--dport", str(p), "-j", "ACCEPT"])


def reset_direct(tool, panel_port):
    """While the redirect stands, a packet for the panel's own port is from a connection that was opened when it was missing
    (start of the server, a firewall that was reloaded). It gets the bare page again and again, so it is closed and the browser
    opens a new one, which goes the right way. Never without the redirect: then this port is the only way in."""
    if run_cmd(["which", tool]).returncode != 0:
        return
    nat = run_cmd([tool, "-t", "nat", "-S", "OV_PANEL_PROXY"])
    ok = nat.returncode == 0 and f"--dport {panel_port} -j REDIRECT" in nat.stdout and run_cmd([tool, "-t", "nat", "-C", "PREROUTING", "-j", "OV_PANEL_PROXY"]).returncode == 0
    cur = [l for l in run_cmd([tool, "-t", "filter", "-S", "OV_PANEL_IN"]).stdout.splitlines() if "tcp-reset" in l and "! -i lo" in l]
    for l in cur:
        if not ok or f"--dport {panel_port} " not in l:
            run_cmd([tool, "-t", "filter", "-D", "OV_PANEL_IN"] + l.split()[2:])
    if ok and not any(f"--dport {panel_port} " in l for l in cur):
        run_cmd([tool, "-t", "filter", "-A", "OV_PANEL_IN", "!", "-i", "lo", "-p", "tcp", "--dport", str(panel_port), "-j", "REJECT", "--reject-with", "tcp-reset"])


def ensure_local_proxy(tool, ports):
    """Somebody whose VPN ends on this very server comes to the panel from inside, where the redirect above does not reach, and got the
    bare page: it looks like an old version. So the same redirect for connections to this server's own public addresses. nginx itself
    asks at 127.0.0.1, which is left alone; a panel that listens on another address has no such rule (nginx would ask itself)."""
    if run_cmd(["which", tool]).returncode != 0:
        return
    lo = "127.0.0.0/8" if tool == "iptables" else "::1/128"
    want = [["!", "-d", lo, "-p", "tcp", "-m", "addrtype", "--dst-type", "LOCAL", "-m", "tcp", "--dport", str(a), "-j", "REDIRECT", "--to-ports", str(b)] for a, b in ports]
    if want:
        run_cmd([tool, "-t", "nat", "-N", "OV_PANEL_LOCAL"])
    cur = [l for l in run_cmd([tool, "-t", "nat", "-S", "OV_PANEL_LOCAL"]).stdout.splitlines() if l.startswith("-A ")]
    if len(cur) != len(want) or any(run_cmd([tool, "-t", "nat", "-C", "OV_PANEL_LOCAL"] + r).returncode != 0 for r in want):
        run_cmd([tool, "-t", "nat", "-F", "OV_PANEL_LOCAL"])
        for r in want:
            run_cmd([tool, "-t", "nat", "-A", "OV_PANEL_LOCAL"] + r)
    if want and run_cmd([tool, "-t", "nat", "-C", "OUTPUT", "-p", "tcp", "-j", "OV_PANEL_LOCAL"]).returncode != 0:
        run_cmd([tool, "-t", "nat", "-I", "OUTPUT", "1", "-p", "tcp", "-j", "OV_PANEL_LOCAL"])
    # a connection from before the rule goes on with the bare page: closed once, and the browser opens a new one
    ok = [r for r in want if run_cmd([tool, "-t", "nat", "-C", "OV_PANEL_LOCAL"] + r).returncode == 0]
    rej = [["-i", "lo", "!", "-d", lo, "-p", "tcp", "-m", "tcp", "--dport", r[r.index("--dport") + 1], "-j", "REJECT", "--reject-with", "tcp-reset"] for r in ok[:1]]
    for l in run_cmd([tool, "-t", "filter", "-S", "OV_PANEL_IN"]).stdout.splitlines():
        if "tcp-reset" in l and " -i lo " in l and "! -i lo" not in l and not (rej and f"--dport {rej[0][rej[0].index('--dport') + 1]} " in l):
            run_cmd([tool, "-t", "filter", "-D", "OV_PANEL_IN"] + l.split()[2:])
    for r in rej:
        if run_cmd([tool, "-t", "filter", "-C", "OV_PANEL_IN"] + r).returncode != 0:
            run_cmd([tool, "-t", "filter", "-A", "OV_PANEL_IN"] + r)


def ensure_wg_accounting(wg_ports):
    if not wg_ports:
        return
    for tool in ("iptables", "ip6tables"):
        if run_cmd(["which", tool]).returncode != 0:
            continue
        run_cmd([tool, "-t", "filter", "-N", "OV_WG_IN"])
        run_cmd([tool, "-t", "filter", "-N", "OV_WG_OUT"])
        if run_cmd([tool, "-t", "filter", "-C", "INPUT", "-j", "OV_WG_IN"]).returncode != 0:
            run_cmd([tool, "-t", "filter", "-I", "INPUT", "1", "-j", "OV_WG_IN"])
        if run_cmd([tool, "-t", "filter", "-C", "OUTPUT", "-j", "OV_WG_OUT"]).returncode != 0:
            run_cmd([tool, "-t", "filter", "-I", "OUTPUT", "1", "-j", "OV_WG_OUT"])
        for p in wg_ports:
            ps = str(p)
            if run_cmd([tool, "-t", "filter", "-C", "OV_WG_IN", "-p", "udp", "--dport", ps, "-j", "RETURN"]).returncode != 0:
                run_cmd([tool, "-t", "filter", "-A", "OV_WG_IN", "-p", "udp", "--dport", ps, "-j", "RETURN"])
            if run_cmd([tool, "-t", "filter", "-C", "OV_WG_OUT", "-p", "udp", "--sport", ps, "-j", "RETURN"]).returncode != 0:
                run_cmd([tool, "-t", "filter", "-A", "OV_WG_OUT", "-p", "udp", "--sport", ps, "-j", "RETURN"])


def read_wg_iptables_bytes():
    totals = {}
    for tool in ("iptables", "ip6tables"):
        if run_cmd(["which", tool]).returncode != 0:
            continue
        for chain, idx, key_re in (
            ("OV_WG_IN", 0, r"dpt:(\d+)"),
            ("OV_WG_OUT", 1, r"spt:(\d+)"),
        ):
            r = run_cmd([tool, "-t", "filter", "-nvx", "-L", chain], timeout=3)
            if r.returncode != 0 or not r.stdout:
                continue
            for ln in r.stdout.splitlines():
                m_p = re.search(key_re, ln)
                if not m_p:
                    continue
                parts = ln.split()
                if len(parts) < 2 or not parts[1].isdigit():
                    continue
                p = m_p.group(1)
                totals.setdefault(p, [0, 0])[idx] += int(parts[1])
    return totals


def read_kernel_wg_peers():
    res = {}
    r = run_cmd(["wg", "show", "all", "dump"], timeout=3)
    if r.returncode != 0 or not r.stdout:
        return res
    for line in r.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) >= 8:
            iface, pub = parts[0], parts[1].strip()
            try:
                hs = int(parts[5] or 0)
                rx = int(parts[6] or 0)
                tx = int(parts[7] or 0)
            except ValueError:
                hs, rx, tx = 0, 0, 0
            res[pub] = {"handshake": hs, "rx": rx, "tx": tx, "iface": iface}
    return res


def meter_wireguard_once():
    if not os.path.isfile(DB_PATH):
        return
    try:
        con_ro = sqlite3.connect(DB_URI, uri=True, timeout=2.0)
        try:
            wg_rows = con_ro.execute(
                "SELECT id, port, up, down, settings FROM inbounds WHERE lower(protocol)='wireguard' AND enable=1"
            ).fetchall()
        finally:
            con_ro.close()
    except Exception:
        return

    if not wg_rows:
        return

    ports = [str(r[1]) for r in wg_rows]
    ensure_wg_accounting(ports)
    cur_bytes = read_wg_iptables_bytes()
    kernel_wg = read_kernel_wg_peers()
    cache = load_wg_cache()
    cache_dirty = False
    now_s = int(time.time())
    now_ms = int(time.time() * 1000)

    to_write = []
    with WG_LOCK:
        for iid, port, db_up, db_down, settings_raw in wg_rows:
            p = str(port)
            try:
                peers = json.loads(settings_raw or "{}").get("peers") or []
            except Exception:
                peers = []

            rx, tx = cur_bytes.get(p, [0, 0])
            if p not in WG_PREV_BYTES:
                WG_PREV_BYTES[p] = (rx, tx)
                d_up, d_down = 0, 0
            else:
                prev_rx, prev_tx = WG_PREV_BYTES[p]
                WG_PREV_BYTES[p] = (rx, tx)
                d_up = rx - prev_rx if rx >= prev_rx else rx
                d_down = tx - prev_tx if tx >= prev_tx else tx

            # Also check kernel wg deltas if kernel interface exists for any peer
            k_up, k_down, k_active = 0, 0, False
            for peer in peers:
                if not isinstance(peer, dict):
                    continue
                pk = str(peer.get("publicKey") or "").strip()
                kw = kernel_wg.get(pk)
                if not kw:
                    continue
                if kw["handshake"] > 0 and (now_s - kw["handshake"]) <= WG_WINDOW_SEC:
                    k_active = True
                if pk in WG_PREV_KERNEL:
                    pr, pt = WG_PREV_KERNEL[pk]
                    k_up += kw["rx"] - pr if kw["rx"] >= pr else kw["rx"]
                    k_down += kw["tx"] - pt if kw["tx"] >= pt else kw["tx"]
                WG_PREV_KERNEL[pk] = (kw["rx"], kw["tx"])

            if k_up > d_up:
                d_up = k_up
            if k_down > d_down:
                d_down = k_down

            active_now = k_active or (d_up > 0 and d_down > 0) or (d_up + d_down >= 512)
            if active_now:
                WG_ACTIVE_TS[p] = now_s

            c_entry = cache.get(p) or {"up": int(db_up or 0), "down": int(db_down or 0)}
            c_entry["up"] = max(int(c_entry.get("up") or 0), int(db_up or 0)) + d_up
            c_entry["down"] = max(int(c_entry.get("down") or 0), int(db_down or 0)) + d_down
            if d_up > 0 or d_down > 0 or p not in cache:
                cache[p] = c_entry
                cache_dirty = True

            pname = ""
            if len(peers) == 1 and isinstance(peers[0], dict):
                pname = str(peers[0].get("email") or peers[0].get("remark") or peers[0].get("name") or "wg-peer-1").strip()

            pend = WG_PENDING.get(iid, [0, 0])
            tot_up = pend[0] + d_up
            tot_down = pend[1] + d_down
            need_initial_ct = (len(peers) == 1 and bool(pname) and iid not in WG_CT_SYNCED)
            if tot_up > 0 or tot_down > 0 or active_now or need_initial_ct:
                to_write.append((iid, p, tot_up, tot_down, active_now, len(peers), pname))
                WG_PENDING[iid] = [tot_up, tot_down]

    if cache_dirty:
        save_wg_cache(cache)

    if not to_write:
        return

    try:
        con_rw = sqlite3.connect(DB_PATH, timeout=5.0)
        try:
            cols = {r[1] for r in con_rw.execute("PRAGMA table_info(client_traffics)").fetchall()}
            for iid, p, add_up, add_down, active_now, peer_cnt, pname in to_write:
                if add_up > 0 or add_down > 0:
                    con_rw.execute(
                        "UPDATE inbounds SET up = COALESCE(up, 0) + ?, down = COALESCE(down, 0) + ? WHERE id = ?",
                        (int(add_up), int(add_down), int(iid)),
                    )
                if peer_cnt == 1 and pname:
                    cur_inb = con_rw.execute(
                        "SELECT up, down, total, expiry_time FROM inbounds WHERE id = ?", (int(iid),)
                    ).fetchone()
                    inb_u = int(cur_inb[0] or 0) if cur_inb else 0
                    inb_d = int(cur_inb[1] or 0) if cur_inb else 0
                    inb_tot = int(cur_inb[2] or 0) if cur_inb else 0
                    inb_exp = int(cur_inb[3] or 0) if cur_inb else 0

                    ct_row = con_rw.execute(
                        "SELECT id FROM client_traffics WHERE inbound_id = ? LIMIT 1", (int(iid),)
                    ).fetchone()
                    if not ct_row:
                        dup = con_rw.execute(
                            "SELECT id FROM client_traffics WHERE email = ? LIMIT 1", (pname,)
                        ).fetchone()
                        use_email = pname if not dup else f"{pname}-{p}"
                        rec = {
                            "inbound_id": int(iid),
                            "enable": 1,
                            "email": use_email,
                            "up": inb_u,
                            "down": inb_d,
                            "expiry_time": inb_exp,
                            "total": inb_tot,
                            "reset": 0,
                            "all_time": inb_u + inb_d,
                            "last_online": now_ms if active_now else 0,
                        }
                        use_cols = [k for k in rec if k in cols]
                        q_cols = ", ".join(use_cols)
                        q_vals = ", ".join("?" for _ in use_cols)
                        try:
                            con_rw.execute(
                                f"INSERT INTO client_traffics ({q_cols}) VALUES ({q_vals})",
                                tuple(rec[k] for k in use_cols),
                            )
                        except sqlite3.IntegrityError:
                            pass
                    else:
                        ct_id = ct_row[0]
                        sets = ["up = ?", "down = ?"]
                        vals = [inb_u, inb_d]
                        if "all_time" in cols:
                            sets.append("all_time = MAX(COALESCE(all_time, 0), ?)")
                            vals.append(inb_u + inb_d)
                        if active_now and "last_online" in cols:
                            sets.append("last_online = ?")
                            vals.append(now_ms)
                        vals.append(int(ct_id))
                        con_rw.execute(f"UPDATE client_traffics SET {', '.join(sets)} WHERE id = ?", tuple(vals))
            con_rw.commit()
            with WG_LOCK:
                for iid, *_ in to_write:
                    WG_PENDING[iid] = [0, 0]
                    WG_CT_SYNCED.add(iid)
        finally:
            con_rw.close()
    except Exception:
        pass


def wg_meter_loop():
    while True:
        try:
            meter_wireguard_once()
        except Exception:
            pass
        time.sleep(5)


def sync_proxy():
    try:
        cfg = get_panel_settings()
        if cfg["port"] == PROXY_PORT:
            return
        wg_sids = refresh_wg_sub_map(cfg)
        conf = build_nginx_conf(cfg, wg_sids)
        old_conf = ""
        if os.path.isfile(NGINX_CONF):
            with open(NGINX_CONF, "r", encoding="utf-8") as f:
                old_conf = f.read()
        if not os.path.exists("/proc/net/if_inet6"):   # IPv6 is switched off in the kernel: nginx refuses the whole file then
            conf = re.sub(r"\n *listen \[::\]:[^\n]*", "", conf)
        if conf != old_conf:
            with open(NGINX_CONF, "w", encoding="utf-8") as f:
                f.write(conf)
            if run_cmd(["nginx", "-t"]).returncode == 0:
                run_cmd(["systemctl", "reload", "nginx"])
                if os.path.isfile("/etc/nginx/conf.d/overpanel-dom-panel.conf"):   # the domain of the panel comes through this server: http or https may have changed
                    run_cmd(["python3", "/usr/local/over-panel/overpanel-domains.py", "refresh"], timeout=60)
            else:
                if old_conf:
                    with open(NGINX_CONF, "w", encoding="utf-8") as f:
                        f.write(old_conf)
                return
        ensure_iptables_proxy("iptables", cfg["port"], cfg["sub_port"])
        ensure_iptables_proxy("ip6tables", cfg["port"], cfg["sub_port"])
        reset_direct("iptables", cfg["port"])
        reset_direct("ip6tables", cfg["port"])
        inside = [(a, b) for a, b, at in ((cfg["port"], PROXY_PORT, cfg["listen"]), (cfg["sub_port"], SUB_PROXY_PORT, cfg["sub_listen"])) if at == "127.0.0.1" and a and a != b]
        ensure_local_proxy("iptables", inside[:1] if len(inside) > 1 and inside[0][0] == inside[1][0] else inside)
        ensure_local_proxy("ip6tables", inside[:1] if len(inside) > 1 and inside[0][0] == inside[1][0] else inside)
        LAST_STATE.update({
            "port": cfg["port"], "listen": cfg["listen"], "cert": cfg["cert"], "key": cfg["key"],
            "sub_port": cfg["sub_port"], "sub_path": cfg["sub_path"],
            "sub_cert": cfg["sub_cert"], "sub_key": cfg["sub_key"],
        })
    except Exception:
        pass


def sync_loop():
    while True:
        sync_proxy()
        time.sleep(10)


def is_expired(exp, total_bytes, used_bytes, now_ms, now_s):
    if exp and exp > 0:
        if exp > 1000000000000:
            if exp <= now_ms:
                return True
        else:
            if exp <= now_s:
                return True
    if total_bytes and total_bytes > 0 and used_bytes >= total_bytes:
        return True
    return False


def is_online(last_on, now_ms, now_s):
    if not last_on or last_on <= 0:
        return False
    if last_on > 1000000000000:
        return (now_ms - last_on) <= WINDOW_SEC * 1000
    return (now_s - last_on) <= WINDOW_SEC


def fmt_bytes(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{int(n) if unit == 'B' else round(n, 2)} {unit}"
        n /= 1024.0
    return "0 B"


SUB_PAGE_PATH = "/usr/local/over-panel/sub_page.html"


RESELLER_PAGE = "/usr/local/over-panel/reseller_portal.html"
RESELLER_DB = "/etc/over-panel/resellers.db"
RESELLER_TPL = {"key": None, "body": b""}


def reseller_address_exists(slug):
    if not re.match(r"^[a-z0-9_-]{4,40}$", slug):
        return False
    conn = None
    try:
        conn = sqlite3.connect(f"file:{RESELLER_DB}?mode=ro", uri=True, timeout=5)
        return conn.execute("SELECT 1 FROM resellers WHERE slug = ?", (slug,)).fetchone() is not None
    except sqlite3.Error:
        return False
    finally:
        if conn:
            conn.close()


def send_reseller_page(h, path):
    slug = path.rstrip("/").rsplit("/", 1)[-1].lower()
    body, status = b"404 page not found\n", 404
    if path.lower().rstrip("/").endswith("/reseller/" + slug) and reseller_address_exists(slug):
        try:
            st = os.stat(RESELLER_PAGE)
            key = (st.st_mtime_ns, st.st_size)
            if RESELLER_TPL["key"] != key:
                with open(RESELLER_PAGE, "rb") as f:
                    RESELLER_TPL["body"] = f.read()
                RESELLER_TPL["key"] = key
            body, status = RESELLER_TPL["body"], 200
        except OSError:
            body, status = b"The reseller page is missing on this server.\n", 500
    h.send_response(status)
    h.send_header("Content-Type", "text/html; charset=utf-8" if status == 200 else "text/plain; charset=utf-8")
    h.send_header("Cache-Control", "no-store")
    h.send_header("X-Frame-Options", "SAMEORIGIN")
    h.send_header("X-Robots-Tag", "noindex, nofollow")
    h.send_header("Referrer-Policy", "no-referrer")
    h.send_header("Content-Length", str(len(body)))
    h.end_headers()
    if h.command != "HEAD":
        h.wfile.write(body)


# === OV_RESELLER_API_START === the API of a reseller, for its own bot: /reseller/<address>/api
RESELLER_PY = "/usr/local/over-panel/overpanel-reseller.py"
RESELLER_MOD = {"key": None, "mod": None}
RESELLER_API_RE = re.compile(r"^(?:/[^/]+)?/reseller/([A-Za-z0-9_-]{4,40})/api(?:/(.*))?$")
RESELLER_MOD_LOCK = threading.Lock()


def reseller_module():
    st = os.stat(RESELLER_PY)
    key = (st.st_mtime_ns, st.st_size)
    with RESELLER_MOD_LOCK:
        if RESELLER_MOD["key"] != key:
            spec = importlib.util.spec_from_file_location("ov_reseller", RESELLER_PY)
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            RESELLER_MOD.update(key=key, mod=m)
        return RESELLER_MOD["mod"]


DIRECT_MOD = {"key": None, "mod": None}


def direct_module():
    p = os.path.join(os.path.dirname(RESELLER_PY), "overpanel-direct.py")
    st = os.stat(p)
    key = (st.st_mtime_ns, st.st_size)
    with RESELLER_MOD_LOCK:
        if DIRECT_MOD["key"] != key:
            spec = importlib.util.spec_from_file_location("ov_direct", p)
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            DIRECT_MOD.update(key=key, mod=m)
        return DIRECT_MOD["mod"]


def panel_call(path, body):
    """The panel's own API, asked from here."""
    m = reseller_module()
    conn = m.connect_panel_db()
    try:
        return m.panel_api(conn, path, body)
    finally:
        conn.close()


TGP_PY = os.path.join(os.path.dirname(RESELLER_PY), "overpanel-tgproxy.py")
TGP_MOD = {"key": None, "mod": None}


def tgproxy_module():
    st = os.stat(TGP_PY)
    key = (st.st_mtime_ns, st.st_size)
    with RESELLER_MOD_LOCK:
        if TGP_MOD["key"] != key:
            spec = importlib.util.spec_from_file_location("ov_tgproxy", TGP_PY)
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            TGP_MOD.update(key=key, mod=m)
        return TGP_MOD["mod"]


def tgproxy_request(h):
    """Telegram proxies: {"act": "state" | "port" | "free" | "test" | "reach", …}"""
    if not _ov_tm_verify_admin(h) or h.headers.get("X-Requested-With") != "XMLHttpRequest":
        return _ov_tm_json_reply(h, 403, {"ok": False, "error": "unauthorized"})
    try:
        q = json.loads(h.rfile.read(min(int(h.headers.get("Content-Length") or 0), 4000)) or b"{}")
        return _ov_tm_json_reply(h, 200, tgproxy_module().handle(q, get_public_ip, lambda a, p: direct_module().reach_from_iran(a, p, abroad=True)))
    except Exception as e:
        return _ov_tm_json_reply(h, 500, {"ok": False, "error": type(e).__name__})


def tgproxy_loop():
    """The ports of the Telegram proxies in the firewall, how many people may use them at the same time, and how their channels grow."""
    while True:
        busy = False
        try:
            tgproxy_module().ports()
            busy = tgproxy_module().guard()
            tgproxy_module().watch()
        except Exception as e:
            print("tgproxy:", type(e).__name__, e, flush=True)
        time.sleep(3 if busy else 12)


def split_request(h):
    """Separate download of an XHTTP inbound: {"act": "state" | "save" | "reach" | "test" | "port" | "make", …}"""
    if not _ov_tm_verify_admin(h) or h.headers.get("X-Requested-With") != "XMLHttpRequest":   # no other site can send this header
        return _ov_tm_json_reply(h, 403, {"ok": False, "error": "unauthorized"})
    try:
        q = json.loads(h.rfile.read(min(int(h.headers.get("Content-Length") or 0), 20000)) or b"{}")
        d, act = direct_module(), q.get("act")
        if act == "state":
            a = d.split_state(int(q.get("inboundId") or 0))
        elif act == "save":
            a = d.split_save(q)
        elif act == "reach":
            host = str(q.get("address") or "").strip().strip("[]")
            a = d.reach_from_iran(host, int(q.get("port") or 0)) if d.HOST_RX.match(host) else {"ok": False, "error": "address"}
        elif act == "test":
            a = d.split_test(int(q.get("inboundId") or 0))
        elif act == "port":
            a = {"ok": True, "port": d.split_port()}
        elif act == "make":
            a = d.split_make(q, panel_call)
        elif act == "kit":
            a = d.kit_state()
        elif act == "kit-make":
            a = d.kit_make(q, panel_call)
        elif act == "kit-users":
            a = d.kit_attach(panel_call)
        elif act == "kit-check":
            a = d.kit_check(panel_call)
        elif act == "kit-auto":
            a = d.kit_auto(q.get("on"))
        elif act == "kit-remove":
            a = d.kit_remove(panel_call, "cdn" if q.get("kind") == "cdn" else "")
        elif act == "kit-tunnel":
            a = d.kit_tunnel(bool(q.get("on")), str(q.get("peer") or ""))
        elif act == "kit-cdn":
            a = d.kit_cdn(q, panel_call)
        else:
            a = {"ok": False, "error": "Unknown request"}
        return _ov_tm_json_reply(h, 200, a)
    except Exception as e:
        print("split:", type(e).__name__, e, flush=True)
        return _ov_tm_json_reply(h, 200, {"ok": False, "error": str(e)[:200]})


def reseller_api(h):
    """True when the request was one for the API of a reseller (and is answered)."""
    if h.headers.get("X-OV-Reseller") != "1":
        return False
    u = urllib.parse.urlsplit(h.path)
    m = RESELLER_API_RE.match(u.path)
    if not m:
        return False
    try:
        n = int(h.headers.get("Content-Length") or 0)
    except ValueError:
        n = 0
    if n > 262144:
        status, heads, body = 413, [("Content-Type", "application/json")], b'{"ok": false, "error": "too large"}'
    else:
        raw = h.rfile.read(n) if n > 0 else b""
        try:
            status, heads, body = reseller_module().api_http(
                h.command, m.group(1), m.group(2) or "", u.query, h.headers, raw, h.headers.get("X-Real-IP") or "0.0.0.0", h.headers.get("Host") or "", h.headers.get("X-Forwarded-Proto") or "http")
        except Exception as e:
            print("reseller api:", type(e).__name__, e, flush=True)
            status, heads, body = 500, [("Content-Type", "application/json")], b'{"ok": false, "success": false, "error": "server error", "msg": "server error"}'
    h.send_response(status)
    for k, v in heads:
        h.send_header(k, v)
    h.send_header("Content-Length", str(len(body)))
    h.end_headers()
    if h.command != "HEAD":
        h.wfile.write(body)
    return True
# === OV_RESELLER_API_END ===


SUB_TPL = {"key": None, "html": ""}
SUB_INJECT_RE = re.compile(r"((?:<script>window\.__OP_[A-Z_]+__=.*?</script>\s*)+)</head>", re.S)


def sub_page_template():
    try:
        st = os.stat(SUB_PAGE_PATH)
        key = (st.st_mtime_ns, st.st_size)
        if SUB_TPL["key"] != key:
            with open(SUB_PAGE_PATH, encoding="utf-8") as f:
                SUB_TPL["html"] = f.read()
            SUB_TPL["key"] = key
        return SUB_TPL["html"]
    except OSError:
        return ""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


# === OV_SESSIONS_START === who was connected, from where, with which device and how long
SESS_PY = "/usr/local/over-panel/overpanel-sessions.py"
SESS_MOD = {"mod": None}
SESS_LOCK = threading.Lock()


def sessions_module():
    with SESS_LOCK:
        if SESS_MOD["mod"] is None:
            spec = importlib.util.spec_from_file_location("ov_sessions", SESS_PY)
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            SESS_MOD["mod"] = m
        return SESS_MOD["mod"]


def sessions_loop():
    own = set()
    try:
        own = set(run_cmd(["hostname", "-I"]).stdout.split()) | {get_public_ip()}
    except Exception:
        pass
    while True:
        try:
            sessions_module().loop(own)
        except Exception as e:
            print("sessions:", type(e).__name__, e, flush=True)
        time.sleep(60)


def limited_now():
    try:
        return sessions_module().limited()
    except Exception:
        return {}


def sub_devices(sid, emails=()):
    """What a customer sees about its own subscription (the addresses are shortened)."""
    try:
        return sessions_module().report(emails, sub=sid, mask=True, rows=40)
    except Exception as e:
        print("devices of a subscription:", type(e).__name__, e, flush=True)
        return None


def devices_script(d):
    return "<script>window.__OP_DEVICES__=" + json.dumps(d, ensure_ascii=False).replace("<", "\\u003c") + ";</script>" if d else ""


def reseller_sessions(h):
    """The same for a customer of a reseller; the cookie and the number of the tab are checked like for every page of the portal."""
    try:
        payload = json.loads(h.rfile.read(min(int(h.headers.get("Content-Length") or 0), 8192)) or b"{}")
        payload = payload if isinstance(payload, dict) else {}
        m = re.search(r"(?:^|;\s*)op_reseller_tok=([^;]+)", h.headers.get("Cookie") or "")
        payload["_token"] = urllib.parse.unquote(m.group(1)) if m else ""
        res = reseller_module().portal_client_sessions(payload, sessions_module().report)
    except (OSError, ValueError):
        res = {"ok": False, "_httpStatus": 400, "error": "bad request"}
    except Exception as e:
        print("reseller sessions:", type(e).__name__, e, flush=True)
        res = {"ok": False, "_httpStatus": 500, "error": "server error"}
    return _ov_tm_json_reply(h, res.pop("_httpStatus", 200), res)
# === OV_SESSIONS_END ===


def proxy_sub_page(h):
    """Ask the panel for the page as usual (it checks the link and adds the shop's branding), then use the current page file."""
    import ssl as _ssl
    parts = urllib.parse.urlsplit(h.path)
    sid = urllib.parse.unquote(parts.path.rstrip("/").rsplit("/", 1)[-1])
    if urllib.parse.parse_qs(parts.query).get("devices"):   # the open page asks again
        d = sub_devices(sid)
        return _ov_tm_json_reply(h, 200 if d else 503, d or {"ok": False})
    cfg = get_panel_settings()
    scheme = "https" if (cfg["sub_cert"] and cfg["sub_key"]) else "http"
    if cfg["sub_port"] == cfg["port"]:
        scheme = "https" if (cfg["cert"] and cfg["key"]) else "http"
    ctx = _ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = _ssl.CERT_NONE
    opener = urllib.request.build_opener(_NoRedirect, urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx))
    req = urllib.request.Request(f"{scheme}://{cfg['sub_listen']}:{cfg['sub_port']}{h.path}")
    for k in ("Host", "User-Agent", "Accept", "Accept-Language", "X-Real-IP", "X-Forwarded-For", "X-Forwarded-Proto"):
        if h.headers.get(k):
            req.add_header(k, h.headers[k])
    try:
        resp = opener.open(req, timeout=15)
    except urllib.error.HTTPError as e:
        resp = e
    body = resp.read()
    ctype = resp.headers.get("Content-Type") or "text/plain; charset=utf-8"
    status = resp.status if hasattr(resp, "status") else resp.code
    if status == 200 and "text/html" in ctype and b"data-op-sub-theme" in body:
        tpl = sub_page_template()
        if "</head>" in tpl:
            m = SUB_INJECT_RE.search(body.decode("utf-8", "replace"))
            body = tpl.replace("</head>", (m.group(1) if m else "") + devices_script(sub_devices(sid)) + "</head>", 1).encode("utf-8")
    h.send_response(status)
    h.send_header("Content-Type", ctype)
    for k in ("Location", "Subscription-Userinfo", "Profile-Title", "Profile-Update-Interval", "Content-Disposition"):
        if resp.headers.get(k):
            h.send_header(k, resp.headers[k])
    h.send_header("Cache-Control", "no-store")
    h.send_header("Content-Length", str(len(body)))
    h.end_headers()
    h.wfile.write(body)


def render_wg_sub_html(entry, sub_url, up_b, down_b, is_on):
    pub_ip = get_public_ip()
    extras = [{
        "proto": "WIREGUARD",
        "net": "UDP",
        "sec": "WG",
        "host": entry["host"],
        "remark": f"{entry['remark']}-{entry['pname']}",
        "raw": entry["uri"],
    }]
    inject = f"<script>window.__OP_SUB_EXTRAS__={json.dumps(extras, ensure_ascii=False)};</script>" + devices_script(sub_devices("", [entry["pname"]]))
    if os.path.isfile(SUB_PAGE_PATH):
        tpl = open(SUB_PAGE_PATH, encoding="utf-8").read()
        if "</head>" in tpl:
            return tpl.replace("</head>", inject + "</head>", 1)
        return inject + tpl
    return f"<!doctype html><html><head>{inject}</head><body><pre>{html.escape(entry['conf'])}</pre></body></html>"

def query_status(host_header=""):
    con = sqlite3.connect(DB_URI, uri=True, timeout=2.0)
    try:
        now_ms = int(time.time() * 1000)
        now_s = int(time.time())
        cfg = get_panel_settings()
        sub_port = cfg["sub_port"]
        sub_path = cfg["sub_path"]
        sub_uri_base = cfg["sub_uri"]
        sub_scheme = "https" if cfg["sub_cert"] else "http"
        req_host = (host_header.split(":")[0] if host_header else "") or cfg["sub_domain"] or get_public_ip()

        def make_sub_url(sid):
            if sub_uri_base:
                return f"{sub_uri_base}/{sid}"
            return f"{sub_scheme}://{req_host}:{sub_port}{sub_path}{sid}"

        id_to_port = {}
        by_port_sets = {}
        by_port_clients = {}
        port_remarks = {}
        wg_inbounds = []
        sub_links = {}
        wg_traffic = {}
        wg_peer_traffic = {}

        for iid, port, remark, proto, up, down, settings_raw, enable in con.execute(
            "SELECT id, port, remark, protocol, up, down, settings, enable FROM inbounds"
        ):
            p = str(port)
            rem = str(remark or f"Inbound #{iid}").strip()
            id_to_port[iid] = p
            by_port_sets[p] = set()
            by_port_clients[p] = {}
            port_remarks[p] = rem
            proto_l = str(proto or "").lower()
            try:
                sobj = json.loads(settings_raw or "{}")
            except Exception:
                sobj = {}
            if proto_l == "wireguard":
                wg_inbounds.append((iid, p, rem, int(up or 0), int(down or 0), sobj, int(enable or 0)))
            else:
                for cl in sobj.get("clients") or []:
                    if isinstance(cl, dict) and cl.get("email") and cl.get("subId"):
                        sub_links[cl["email"]] = make_sub_url(str(cl["subId"]).strip())

        clients_meta = {}
        cid_to_email = {}
        global_status = {}
        try:
            for cid, email, total_gb, exp, enable in con.execute(
                "SELECT id, email, total_gb, expiry_time, enable FROM clients"
            ):
                if not email:
                    continue
                c_total = 0
                if total_gb and total_gb > 0:
                    c_total = int(total_gb * 1073741824) if total_gb < 1048576 else int(total_gb)
                clients_meta[email] = (c_total, exp or 0)
                cid_to_email[cid] = email
                global_status[email] = "expired" if is_expired(exp or 0, 0, 0, now_ms, now_s) else "offline"
        except Exception:
            pass

        try:
            for cid, iid in con.execute("SELECT client_id, inbound_id FROM client_inbounds"):
                email = cid_to_email.get(cid)
                p = id_to_port.get(iid)
                if email and p:
                    by_port_clients[p].setdefault(email, global_status.get(email, "offline"))
        except Exception:
            pass

        prio = {"offline": 0, "expired": 1, "online": 2}
        for iid, email, enable, up, down, exp, total, last_on in con.execute(
            "SELECT inbound_id, email, enable, up, down, expiry_time, total, last_online FROM client_traffics"
        ):
            if not email:
                continue
            used = int(up or 0) + int(down or 0)
            c_total, c_exp = clients_meta.get(email, (0, 0))
            eff_total = int(total) if (total and total > 0) else c_total
            eff_exp = exp if (exp and exp != 0) else c_exp

            if is_expired(eff_exp, eff_total, used, now_ms, now_s):
                st = "expired"
            elif is_online(last_on, now_ms, now_s):
                st = "online"
            else:
                st = "offline"

            p = id_to_port.get(iid)
            if p:
                prev_p = by_port_clients[p].get(email, "offline")
                if prio[st] >= prio.get(prev_p, 0):
                    by_port_clients[p][email] = st
                if st == "online":
                    by_port_sets[p].add(email)

            prev_g = global_status.get(email, "offline")
            if prio[st] >= prio.get(prev_g, 0):
                global_status[email] = st

        kernel_wg = read_kernel_wg_peers()
        cache = load_wg_cache()
        with WG_LOCK:
            active_snapshot = dict(WG_ACTIVE_TS)

        for iid, p, remark, inb_up, inb_down, sobj, enable in wg_inbounds:
            peers = sobj.get("peers") if isinstance(sobj.get("peers"), list) else []
            ipt_active = (now_s - int(active_snapshot.get(p, 0))) <= WG_WINDOW_SEC
            c_ent = cache.get(p) or {}
            port_up = max(inb_up, int(c_ent.get("up") or 0))
            port_down = max(inb_down, int(c_ent.get("down") or 0))
            src_mode = "iptables-acct"

            for idx, peer in enumerate(peers, start=1):
                if not isinstance(peer, dict):
                    continue
                pname = str(peer.get("email") or peer.get("remark") or peer.get("name") or f"wg-peer-{idx}").strip()
                pk = str(peer.get("publicKey") or "").strip()
                kw = kernel_wg.get(pk)

                if kw:
                    src_mode = "kernel-wg"
                    p_online = kw["handshake"] > 0 and (now_s - kw["handshake"]) <= WG_WINDOW_SEC
                    peer_up, peer_down = kw["rx"], kw["tx"]
                    port_up = max(port_up, kw["rx"])
                    port_down = max(port_down, kw["tx"])
                else:
                    p_online = ipt_active
                    peer_up = port_up if len(peers) == 1 else 0
                    peer_down = port_down if len(peers) == 1 else 0

                st = "online" if p_online else ("offline" if enable else "expired")
                by_port_clients[p][pname] = st
                if p_online:
                    by_port_sets[p].add(pname)
                prev_g = global_status.get(pname, "offline")
                if prio[st] >= prio.get(prev_g, 0):
                    global_status[pname] = st

                sid = make_wg_sub_id(iid, pk, pname, str(peer.get("subId") or "").strip())
                sub_links[pname] = make_sub_url(sid)
                wg_peer_traffic[pname] = {
                    "up": peer_up,
                    "down": peer_down,
                    "total": peer_up + peer_down,
                    "port": p,
                }

            wg_traffic[p] = {
                "up": port_up,
                "down": port_down,
                "total": port_up + port_down,
                "active": ipt_active or (len(by_port_sets[p]) > 0),
                "source": src_mode,
            }

        by_port = {p: len(s) for p, s in by_port_sets.items()}
        return {
            "webPort": cfg["port"],
            "subPort": sub_port,
            "subPath": sub_path,
            "ssl": bool(cfg["cert"]),
            "byPort": by_port,
            "byPortClients": by_port_clients,
            "portRemarks": port_remarks,
            "clients": global_status,
            "subLinks": sub_links,
            "wgTraffic": wg_traffic,
            "wgPeerTraffic": wg_peer_traffic,
            "total": sum(by_port.values()),
        }
    finally:
        con.close()



# === OP_V43_TM_API_START ===
def _ov_tm_json_reply(handler, status, payload):
    import json as _ov_json
    body = _ov_json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)

_OV_SEEN = {}
_OV_SEEN_LOCK = threading.Lock()


def _ov_tm_verify_admin(handler):
    """Only somebody who is signed in to the panel. The panel itself is asked, and its answer counts for half a minute."""
    h = handler.headers
    # nginx always adds one of these; without them the question comes from this server itself
    if not any(h.get(k) for k in ("X-Real-IP", "X-Forwarded-For", "X-Forwarded-Proto", "X-OV-Sub-Page", "X-OV-Reseller")):
        return True
    cookie, auth = (h.get("Cookie") or "").strip(), (h.get("Authorization") or "").strip()
    if not cookie and not auth:
        return False
    key, now = hashlib.sha256((cookie + "\n" + auth).encode("utf-8", "ignore")).hexdigest(), time.time()
    with _OV_SEEN_LOCK:
        hit = _OV_SEEN.get(key)
        if hit and now < hit[0]:
            return hit[1]
        if len(_OV_SEEN) > 500:
            for k in [k for k, v in _OV_SEEN.items() if v[0] < now] or list(_OV_SEEN)[:250]:
                _OV_SEEN.pop(k, None)
    ok = False
    try:
        cfg = get_panel_settings()
        hd = {"User-Agent": h.get("User-Agent") or "Over-Panel", "X-Requested-With": "XMLHttpRequest"}
        for k in ("Host", "Cookie", "Authorization", "X-Real-IP", "X-Forwarded-For", "X-Forwarded-Proto"):
            if h.get(k):
                hd[k] = h.get(k)
        host = f"[{cfg['listen']}]" if ":" in cfg["listen"] else cfg["listen"]
        url = f"{'https' if cfg['cert'] else 'http'}://{host}:{cfg['port']}{cfg['base']}panel/api/server/status"
        ctx = ssl._create_unverified_context() if cfg["cert"] else None
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect, *([urllib.request.HTTPSHandler(context=ctx)] if ctx else []))
        with opener.open(urllib.request.Request(url, headers=hd), timeout=4) as x:
            ok = x.status == 200 and json.loads(x.read(400000) or b"{}").get("success") is True
    except (OSError, ValueError):
        ok = False
    with _OV_SEEN_LOCK:
        _OV_SEEN[key] = (now + (30 if ok else 3), ok)
    return ok

def _ov_parse_ep_list(stream_settings_str):
    import json as _ov_json
    out = []
    try:
        ss = _ov_json.loads(stream_settings_str or "{}")
        raw = ss.get("externalProxy") or ss.get("external_proxy") or []
        if isinstance(raw, list):
            for ep in raw:
                if not isinstance(ep, dict):
                    continue
                dest = str(ep.get("dest") or ep.get("address") or "").strip()
                if not dest:
                    continue
                out.append({
                    "dest": dest,
                    "port": int(ep.get("port") or 0),
                    "remark": str(ep.get("remark") or "").strip(),
                    "forceTls": str(ep.get("forceTls") or "same").strip().lower()
                })
    except Exception:
        pass
    return out

def _ov_build_ep_links_for_email(email):
    import json as _ov_json, base64 as _ov_b64, sqlite3 as _ov_sql
    from urllib.parse import urlencode as _ov_ue, quote as _ov_q
    email = str(email or "").strip()
    if not email:
        return []
    con = _ov_sql.connect("file:/etc/over-panel/over-panel.db?mode=ro", uri=True, timeout=10.0)
    con.row_factory = _ov_sql.Row
    cli = con.execute("SELECT * FROM clients WHERE email = ? LIMIT 1", (email,)).fetchone()
    inb_ids = []
    if cli:
        for r in con.execute("SELECT inbound_id FROM client_inbounds WHERE client_id = ?", (cli["id"],)):
            if r["inbound_id"] not in inb_ids:
                inb_ids.append(r["inbound_id"])
    for r in con.execute("SELECT inbound_id FROM client_traffics WHERE email = ?", (email,)):
        if r["inbound_id"] and r["inbound_id"] not in inb_ids:
            inb_ids.append(r["inbound_id"])

    all_inbs = con.execute("SELECT id, remark, port, protocol, settings, stream_settings FROM inbounds ORDER BY id ASC").fetchall()
    matched_inbs = []
    for inb in all_inbs:
        if inb["id"] in inb_ids:
            matched_inbs.append(inb)
            continue
        try:
            st = _ov_json.loads(inb["settings"] or "{}")
            for c in (st.get("clients") or []):
                if isinstance(c, dict) and str(c.get("email") or "").strip() == email:
                    matched_inbs.append(inb)
                    break
        except Exception:
            pass
    con.close()

    results = []
    for inb in matched_inbs:
        eps = _ov_parse_ep_list(inb["stream_settings"])
        if not eps:
            continue
        proto = str(inb["protocol"] or "vless").lower()
        inb_port = int(inb["port"] or 443)
        inb_rem = str(inb["remark"] or f"inb-{inb['id']}")
        try:
            st = _ov_json.loads(inb["settings"] or "{}")
        except Exception:
            st = {}
        try:
            ss = _ov_json.loads(inb["stream_settings"] or "{}")
        except Exception:
            ss = {}

        # Resolve client credentials (clients table -> inbound settings.clients fallback)
        c_uuid = (cli["uuid"] if cli and cli["uuid"] else "") or ""
        c_pass = (cli["password"] if cli and cli["password"] else "") or ""
        c_flow = (cli["flow"] if cli and cli["flow"] else "") or ""
        for c in (st.get("clients") or []):
            if isinstance(c, dict) and str(c.get("email") or "").strip() == email:
                c_uuid = c_uuid or str(c.get("id") or "")
                c_pass = c_pass or str(c.get("password") or "")
                c_flow = c_flow or str(c.get("flow") or "")
                break

        net = str(ss.get("network") or "tcp").lower()
        base_sec = str(ss.get("security") or "none").lower()

        for idx, ep in enumerate(eps):
            dest = ep["dest"]
            eport = ep["port"] or inb_port
            host_fmt = f"[{dest}]" if (":" in dest and not dest.startswith("[")) else dest
            sec = base_sec
            if ep["forceTls"] == "tls":
                sec = "tls"
            elif ep["forceTls"] == "none":
                sec = "none"
            ep_rem = ep["remark"] or inb_rem
            frag = f"{ep_rem}-{email}" if email not in ep_rem else ep_rem
            uri = ""

            if proto in ("vless", "trojan"):
                cred = c_uuid if proto == "vless" else (c_pass or c_uuid)
                if not cred:
                    continue
                params = [("type", net)]
                if proto == "vless":
                    params.append(("encryption", str(st.get("decryption") or "none") if st.get("decryption") == "none" else "none"))
                if net in ("ws", "httpupgrade", "xhttp", "splithttp"):
                    ns = ss.get(f"{net}Settings") or ss.get("wsSettings") or ss.get("xhttpSettings") or {}
                    if ns.get("path"): params.append(("path", str(ns["path"])))
                    hval = ns.get("host") or (ns.get("headers") or {}).get("Host") or (ns.get("headers") or {}).get("host")
                    if hval: params.append(("host", str(hval)))
                    if ns.get("mode"): params.append(("mode", str(ns["mode"])))
                    if net in ("xhttp", "splithttp") and reseller_module().xhttp_extra(ns): params.append(("extra", reseller_module().xhttp_extra(ns)))
                elif net == "grpc":
                    gs = ss.get("grpcSettings") or {}
                    if gs.get("serviceName"): params.append(("serviceName", str(gs["serviceName"])))
                    if gs.get("authority"): params.append(("authority", str(gs["authority"])))
                    if gs.get("multiMode"): params.append(("mode", "multi"))
                elif net == "tcp":
                    ts_tcp = ss.get("tcpSettings") or {}
                    hdr = ts_tcp.get("header") or {}
                    if hdr.get("type") == "http":
                        params.append(("headerType", "http"))
                        req_h = hdr.get("request") or {}
                        pths = req_h.get("path") or []
                        if pths: params.append(("path", str(pths[0])))
                        hsts = (req_h.get("headers") or {}).get("Host") or []
                        if hsts: params.append(("host", str(hsts[0] if isinstance(hsts, list) else hsts)))

                params.append(("security", sec))
                if sec == "reality":
                    rs = ss.get("realitySettings") or {}
                    rset = rs.get("settings") or {}
                    pbk = rset.get("publicKey") or rs.get("publicKey") or ""
                    fp = rset.get("fingerprint") or "chrome"
                    snis = rs.get("serverNames") or []
                    sids = rs.get("shortIds") or []
                    spx = rset.get("spiderX") or "/"
                    if pbk: params.append(("pbk", str(pbk)))
                    if fp: params.append(("fp", str(fp)))
                    if snis and snis[0]: params.append(("sni", str(snis[0])))
                    if sids and sids[0]: params.append(("sid", str(sids[0])))
                    if spx: params.append(("spx", str(spx)))
                elif sec == "tls":
                    tls = ss.get("tlsSettings") or {}
                    tset = tls.get("settings") or {}
                    if tls.get("serverName"): params.append(("sni", str(tls["serverName"])))
                    if tset.get("fingerprint"): params.append(("fp", str(tset["fingerprint"])))
                    if tls.get("alpn"): params.append(("alpn", ",".join(tls["alpn"])))
                    if tset.get("allowInsecure"): params.append(("allowInsecure", "1"))
                if proto == "vless" and c_flow and sec in ("tls", "reality") and net in ("tcp", "raw", "xhttp"):
                    params.append(("flow", c_flow))
                uri = f"{proto}://{_ov_q(cred, safe='')}@{host_fmt}:{eport}?{_ov_ue(params)}#{_ov_q(frag, safe='')}"

            elif proto == "vmess" and c_uuid:
                ws = ss.get(f"{net}Settings") or {}
                tls = ss.get("tlsSettings") or {}
                obj = {
                    "v": "2", "ps": frag, "add": dest, "port": str(eport),
                    "id": c_uuid, "aid": "0", "scy": "auto", "net": net, "type": "none",
                    "host": str(ws.get("host") or (ws.get("headers") or {}).get("Host") or ""),
                    "path": str(ws.get("path") or ws.get("serviceName") or ""),
                    "tls": "tls" if sec == "tls" else "",
                    "sni": str(tls.get("serverName") or "")
                }
                if net in ("xhttp", "splithttp"):
                    obj.update(mode=str(ws.get("mode") or "auto"), **_ov_json.loads(reseller_module().xhttp_extra(ws) or "{}"))
                uri = "vmess://" + _ov_b64.b64encode(_ov_json.dumps(obj, ensure_ascii=False).encode("utf-8")).decode("ascii")

            elif proto == "shadowsocks":
                method = str(st.get("method") or "aes-256-gcm")
                spwd = c_pass or str(st.get("password") or "")
                if spwd:
                    tok = _ov_b64.b64encode(f"{method}:{spwd}".encode("utf-8")).decode("ascii")
                    uri = f"ss://{tok}@{host_fmt}:{eport}#{_ov_q(frag, safe='')}"

            if uri:
                results.append({
                    "index": idx + 1,
                    "inbound_id": inb["id"],
                    "inbound_remark": inb_rem,
                    "protocol": proto,
                    "dest": dest,
                    "port": eport,
                    "remark": ep_rem,
                    "forceTls": ep["forceTls"],
                    "uri": uri
                })
    return results

# === OV_TM_ENGINE_START === what the multiplier needs to work: its tables, and a counter that corrects the traffic every few seconds
def _ov_tm_tables(con):
    con.execute("CREATE TABLE IF NOT EXISTS ov_traffic_multipliers (target_type TEXT NOT NULL, target_id INTEGER NOT NULL, multiplier REAL NOT NULL DEFAULT 1.0, updated_at INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (target_type, target_id))")
    con.execute("CREATE TABLE IF NOT EXISTS ov_client_multipliers (email TEXT PRIMARY KEY, multiplier REAL NOT NULL DEFAULT 1.0, updated_at INTEGER NOT NULL DEFAULT 0)")
    con.execute("CREATE TABLE IF NOT EXISTS ov_tm_watermarks (ct_id INTEGER PRIMARY KEY, last_up INTEGER NOT NULL DEFAULT 0, last_down INTEGER NOT NULL DEFAULT 0, updated_at INTEGER NOT NULL DEFAULT 0)")


_OV_TM_FRAC = {}
_OV_TM_LAST = [0.0]


def _ov_tm_tick():
    """Only clients that have a multiplier are followed. What they used since the last look is counted again with it."""
    con = sqlite3.connect("/etc/over-panel/over-panel.db", timeout=15.0, isolation_level=None)
    try:
        con.execute("PRAGMA busy_timeout = 15000;")
        try:
            by = {(str(k), int(i)): float(m) for k, i, m in con.execute("SELECT target_type, target_id, multiplier FROM ov_traffic_multipliers")}
            own = {str(e): float(m) for e, m in con.execute("SELECT email, multiplier FROM ov_client_multipliers")}
            # after a long pause of this service the traffic of the pause is left as it is, not corrected all at once
            old = 0 if _OV_TM_LAST[0] else int(time.time()) - 3600
            marks = {int(c): (int(u), int(d)) for c, u, d, at in con.execute("SELECT ct_id, last_up, last_down, updated_at FROM ov_tm_watermarks") if int(at or 0) >= old}
            _OV_TM_LAST[0] = time.time()
        except sqlite3.OperationalError:
            _ov_tm_tables(con)
            return
        if not by and not own:
            if con.execute("SELECT 1 FROM ov_tm_watermarks LIMIT 1").fetchone():
                con.execute("DELETE FROM ov_tm_watermarks")
            return
        node = dict(con.execute("SELECT id, COALESCE(node_id, 0) FROM inbounds"))

        def rate(iid, email):
            for m in (own.get(email), by.get(("inbound", iid)), by.get(("node", node.get(iid) or -1))):
                if m and abs(m - 1.0) > 0.0001:
                    return m
            return 1.0

        sql = "SELECT id, COALESCE(inbound_id, 0), COALESCE(email, ''), COALESCE(up, 0), COALESCE(down, 0) FROM client_traffics"
        todo, gone = [], []
        for cid, iid, email, up, down in con.execute(sql):
            if rate(iid, email) == 1.0:
                if cid in marks:
                    gone.append((cid,))
            elif marks.get(cid) != (up, down):
                todo.append(cid)
        if not todo and not gone:
            return
        now = int(time.time())
        con.execute("BEGIN IMMEDIATE")
        con.executemany("DELETE FROM ov_tm_watermarks WHERE ct_id = ?", gone)
        for c in todo:
            row = con.execute(sql + " WHERE id = ?", (c,)).fetchone()
            if not row:
                continue
            cid, iid, email, up, down = row
            seen = marks.get(cid)
            if seen and up >= seen[0] and down >= seen[1]:   # lower means the counter was reset: start again from here
                m, frac, new = rate(iid, email) - 1.0, _OV_TM_FRAC.get(cid, (0.0, 0.0)), []
                exact = ((up - seen[0]) * m + frac[0], (down - seen[1]) * m + frac[1])
                add = (int(exact[0]), int(exact[1]))
                _OV_TM_FRAC[cid] = (exact[0] - add[0], exact[1] - add[1])
                new = (max(0, up + add[0]), max(0, down + add[1]))
                if new != (up, down):
                    du, dd = new[0] - up, new[1] - down
                    con.execute("UPDATE client_traffics SET up = ?, down = ? WHERE id = ?", (new[0], new[1], cid))
                    con.execute("UPDATE inbounds SET up = MAX(0, COALESCE(up, 0) + ?), down = MAX(0, COALESCE(down, 0) + ?) WHERE id = ?", (du, dd, iid))
                    try:
                        con.execute("UPDATE client_global_traffics SET up = MAX(0, COALESCE(up, 0) + ?), down = MAX(0, COALESCE(down, 0) + ?) WHERE email = ?", (du, dd, email))
                    except sqlite3.OperationalError:
                        pass
                    up, down = new
            else:
                _OV_TM_FRAC.pop(cid, None)
            con.execute("INSERT OR REPLACE INTO ov_tm_watermarks (ct_id, last_up, last_down, updated_at) VALUES (?, ?, ?, ?)", (cid, up, down, now))
        con.execute("COMMIT")
    except Exception:
        try:
            con.execute("ROLLBACK")
        except Exception:
            pass
    finally:
        con.close()


def _ov_tm_loop():
    while True:
        try:
            _ov_tm_tick()
        except Exception:
            pass
        time.sleep(4.0)
# === OV_TM_ENGINE_END ===


# === OV_WARP_DEVICES_START ===
# Every new WARP address is a new device at Cloudflare and the panel never signs the old one off. A WARP+ key allows five
# devices, so after a few changes the key stopped working. The device that is no longer in use is signed off here.
_OV_WP_FILE = "/etc/over-panel/warp_devices.json"
_OV_WP_API = "https://api.cloudflareclient.com/v0a4005/reg/"


def _ov_wp_tick():
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=10.0)
    try:
        cur = dict(con.execute("SELECT key, value FROM settings WHERE key IN ('warp', 'xrayTemplateConfig')").fetchall())
    finally:
        con.close()
    try:
        dev = json.loads(cur.get("warp") or "{}") or {}
    except ValueError:
        return
    mark = lambda k: hashlib.sha256(str(k or "").encode()).hexdigest()[:16]
    now = {"id": str(dev.get("device_id") or ""), "token": str(dev.get("access_token") or ""), "key": mark(dev.get("private_key"))}
    try:
        with open(_OV_WP_FILE, encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError):
        st = {}
    if not st and not now["id"]:
        return
    before = json.dumps(st, sort_keys=True)
    last, old = st.get("now") or {}, [o for o in st.get("old") or [] if o.get("id")]
    if last.get("id") and last["id"] != now["id"]:
        old.append(dict(last, tries=0, at=time.time() + 25))
    used = set()
    try:
        for o in json.loads(cur.get("xrayTemplateConfig") or "{}").get("outbounds") or []:
            used.add(mark((o.get("settings") or {}).get("secretKey")))
    except (ValueError, AttributeError):
        return
    keep = []
    for o in old:
        if o["id"] == now["id"]:
            continue
        if time.time() < o.get("at", 0) or o.get("key") in used:   # still carries traffic, or only just replaced
            keep.append(o)
            continue
        code = 0
        try:
            r = urllib.request.Request(_OV_WP_API + urllib.parse.quote(o["id"]), method="DELETE", headers={
                "Authorization": "Bearer " + str(o.get("token") or ""), "CF-Client-Version": "a-6.30-3596", "User-Agent": "okhttp/3.12.1"})
            with urllib.request.urlopen(r, timeout=12) as x:
                code = x.status
        except urllib.error.HTTPError as e:
            code = e.code
        except Exception:
            pass
        if code in (200, 204, 401, 403, 404):
            continue
        o["tries"], o["at"] = int(o.get("tries") or 0) + 1, time.time() + 600
        if o["tries"] < 12:
            keep.append(o)
    st = {"now": now, "old": keep[-20:]}
    if json.dumps(st, sort_keys=True) != before:
        fd = os.open(_OV_WP_FILE + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(st, f)
        os.replace(_OV_WP_FILE + ".tmp", _OV_WP_FILE)


def _ov_wp_loop():
    while True:
        try:
            _ov_wp_tick()
        except Exception:
            pass
        time.sleep(4.0)
# === OV_WARP_DEVICES_END ===


# === OV_KEEP_XRAY_START ===
# One wrong inbound (a certificate file that is gone, a key of the wrong length) keeps Xray from starting, and with it every
# user is offline. Two things are watched here: the passwords of Shadowsocks 2022, which the panel mixes up when a client is
# also on another protocol, and an Xray that does not come up: then the inbound at fault is found and switched off.
_OV_KX_FILE = "/etc/over-panel/xray_guard.json"
_OV_KX_CFG = "/usr/local/over-panel/bin/config.json"
_OV_KX_LOCK = threading.Lock()


def _ov_kx_notes():
    try:
        with open(_OV_KX_FILE, encoding="utf-8") as f:
            return [n for n in json.load(f) if isinstance(n, dict)]
    except (OSError, ValueError):
        return []


def _ov_kx_save(notes):
    fd = os.open(_OV_KX_FILE + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(notes[-12:], f, ensure_ascii=False)
    os.replace(_OV_KX_FILE + ".tmp", _OV_KX_FILE)


def _ov_kx_note(kind, **kw):
    with _OV_KX_LOCK:
        old = _ov_kx_notes()
        same = [n for n in old if n.get("kind") == kind and n.get("inbound") == kw.get("inbound") and n.get("email") == kw.get("email")]
        if same and same[-1].get("why") == kw.get("why") and kind == "xray":
            return
        _ov_kx_save([n for n in old if n not in same] + [dict(kw, kind=kind, id=hashlib.sha256(os.urandom(16)).hexdigest()[:12], at=int(time.time()))])


def _ov_kx_forget(nid):
    with _OV_KX_LOCK:
        _ov_kx_save([n for n in _ov_kx_notes() if nid != "all" and n.get("id") != nid])


def _ov_xray_pids():
    out = []
    for p in os.listdir("/proc"):
        if p.isdigit():
            try:
                with open(f"/proc/{p}/cmdline", "rb") as f:
                    a = f.read().decode("utf-8", "ignore").split("\0")
            except OSError:
                continue
            if "xray" in os.path.basename(a[0]) and any(x.endswith("bin/config.json") for x in a[1:]):
                out.append(int(p))
    return out


def _ov_xray_reload():
    """The panel starts Xray again by itself with the settings of the database."""
    for p in _ov_xray_pids():
        try:
            os.kill(p, 15)
        except OSError:
            pass


_OV_SS = {"ok": None}


def _ov_ss_len(method):
    m = str(method or "")
    return 0 if not m.startswith("2022-blake3-") else 16 if "aes-128" in m else 32


def _ov_ss_key(pw, n):
    try:
        return len(base64.b64decode(str(pw or ""), validate=True)) == n
    except ValueError:
        return False


def _ov_ss_tick():
    """A client has one password for all its inbounds. On Shadowsocks 2022 it must be a key of the right length."""
    ro = sqlite3.connect(DB_URI, uri=True, timeout=10.0)
    try:
        if not ro.execute("SELECT 1 FROM inbounds WHERE protocol = 'shadowsocks' AND settings LIKE '%2022-blake3-%' LIMIT 1").fetchone():
            return False
        sign = (ro.execute("SELECT COUNT(*), MAX(updated_at), TOTAL(LENGTH(password)) FROM clients").fetchone(), ro.execute("SELECT COUNT(*), TOTAL(client_id * 7 + inbound_id) FROM client_inbounds").fetchone(),
                ro.execute("SELECT COUNT(*), TOTAL(LENGTH(settings)) FROM inbounds").fetchone())
        if sign == _OV_SS["ok"]:
            return False
        rows = ro.execute("SELECT id, protocol, settings FROM inbounds WHERE protocol IN ('shadowsocks', 'trojan', 'tuic') AND COALESCE(node_id, 0) = 0").fetchall()
        js, need = {}, {}
        names = {i: str(r or "") for i, r in ro.execute("SELECT id, remark FROM inbounds WHERE protocol = 'shadowsocks'")}
        for iid, proto, s in rows:
            try:
                js[iid] = json.loads(s or "{}") or {}
            except ValueError:
                continue
            if proto == "shadowsocks" and _ov_ss_len(js[iid].get("method")):
                need[iid] = _ov_ss_len(js[iid].get("method"))
        if not need:
            _OV_SS["ok"] = sign
            return False
        q = ",".join("?" * len(need))
        links, who = {}, {}
        for cid, iid, email, pw in ro.execute("SELECT c.id, ci.inbound_id, c.email, c.password FROM client_inbounds ci JOIN clients c ON c.id = ci.client_id "
                                              f"WHERE c.id IN (SELECT client_id FROM client_inbounds WHERE inbound_id IN ({q})) ORDER BY ci.created_at, ci.rowid", list(need)):
            links.setdefault(cid, []).append(iid)
            who[cid] = (str(email or ""), str(pw or ""))
    finally:
        ro.close()

    def entry(iid, email):
        for c in js.get(iid, {}).get("clients") or []:
            if isinstance(c, dict) and str(c.get("email") or "").lower() == email.lower():
                return c

    todo = []
    for cid, iids in links.items():
        email, pw = who[cid]
        mine = [i for i in iids if i in need]
        n = need[mine[0]]
        drop = [i for i in mine if need[i] != n]
        if _ov_ss_key(pw, n):
            key = pw
        else:
            key = next((c["password"] for i in mine if i not in drop for c in [entry(i, email)] if c and _ov_ss_key(c.get("password"), n)), "") or base64.b64encode(os.urandom(n)).decode()
        off = [i for i in iids if i in js and i not in drop and (entry(i, email) or {}).get("password") not in (None, key)]
        if key != pw or drop or off:
            todo.append((cid, email, key, drop, off))
    if not todo:
        _OV_SS["ok"] = sign
        return False
    con = sqlite3.connect(DB_PATH, timeout=15.0, isolation_level=None)
    try:
        con.execute("PRAGMA busy_timeout = 15000;")
        con.execute("BEGIN IMMEDIATE")
        for cid, email, key, drop, off in todo:
            for iid in set(drop + off):
                row = con.execute("SELECT settings FROM inbounds WHERE id = ?", (iid,)).fetchone()
                o = json.loads(row[0] or "{}") if row else {}
                cl = []
                for c in o.get("clients") or []:
                    if isinstance(c, dict) and str(c.get("email") or "").lower() == email.lower():
                        if iid in drop:
                            continue
                        c["password"] = key
                    cl.append(c)
                o["clients"] = cl
                con.execute("UPDATE inbounds SET settings = ? WHERE id = ?", (json.dumps(o, indent=2, ensure_ascii=False), iid))
            for iid in drop:
                con.execute("DELETE FROM client_inbounds WHERE client_id = ? AND inbound_id = ?", (cid, iid))
            con.execute("UPDATE clients SET password = ?, snapshot_revision = lower(hex(randomblob(16))) WHERE id = ?", (key, cid))
        con.execute("COMMIT")
    except Exception:
        try:
            con.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        con.close()
    for cid, email, key, drop, off in todo:
        for iid in drop:
            _ov_kx_note("client-off", email=email, inbound=iid, name=names.get(iid, ""), why="keylen")
    return True


def _ov_ss_kcp():
    """Shadowsocks over mKCP: its own UDP listener would sit on the same port and take half of the packets."""
    con = sqlite3.connect(DB_PATH, timeout=15.0)
    try:
        todo = []
        for iid, s, st in con.execute("SELECT id, settings, stream_settings FROM inbounds WHERE protocol = 'shadowsocks' AND stream_settings LIKE '%kcp%'").fetchall():
            o, n = json.loads(s or "{}"), json.loads(st or "{}").get("network")
            if n in ("kcp", "mkcp") and "udp" in str(o.get("network") or "tcp,udp"):
                o["network"] = "tcp"
                todo.append((json.dumps(o, indent=2, ensure_ascii=False), iid))
        if todo:
            con.executemany("UPDATE inbounds SET settings = ? WHERE id = ?", todo)
            con.commit()
        return bool(todo)
    finally:
        con.close()


def _ov_empty_maps():
    """An empty {} that another program sent back as [] (ws headers, for example): Xray refuses the whole file because of it."""
    def walk(o):
        n = 0
        if isinstance(o, dict):
            for k, v in o.items():
                if v == [] and isinstance(v, list) and (k in ("headers", "header", "settings", "extra", "sockopt") or k.endswith("Settings")):
                    o[k] = {}
                    n += 1
                else:
                    n += walk(v)
        elif isinstance(o, list):
            n = sum(walk(x) for x in o)
        return n

    con = sqlite3.connect(DB_PATH, timeout=15.0)
    try:
        todo = []
        for iid, st in con.execute("SELECT id, stream_settings FROM inbounds WHERE stream_settings LIKE '%[]%'").fetchall():
            try:
                o = json.loads(st)
            except ValueError:
                continue
            if walk(o):
                todo.append((json.dumps(o, indent=2, ensure_ascii=False), iid))
        if todo:
            con.executemany("UPDATE inbounds SET stream_settings = ? WHERE id = ?", todo)
            con.commit()
        return bool(todo)
    finally:
        con.close()


def _ov_kx_test(cfg):
    """None when Xray accepts this configuration, otherwise what it says."""
    d = os.path.dirname(os.path.dirname(_OV_KX_CFG))
    exe = next((os.path.join(d, "bin", f) for f in sorted(os.listdir(os.path.join(d, "bin"))) if f.startswith("xray-linux")), "")
    if not exe:
        return None
    tmp = "/etc/over-panel/.xray_guard_test.json"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        r = subprocess.run([exe, "run", "-test", "-c", tmp], cwd=d, capture_output=True, text=True, timeout=40, env=dict(os.environ, XRAY_LOCATION_ASSET=os.path.join(d, "bin")))
        return None if r.returncode == 0 else (r.stdout + "\n" + r.stderr)[-6000:]
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def _ov_kx_last(e):
    """The one line of Xray that says what is wrong, without the long way to it."""
    ls = [x.strip() for x in e.split("\n") if x.strip() and not re.search(r"\[(Warning|Info|Debug)\]", x)]
    x = next((x for x in ls if "Failed to start" in x or x.startswith("panic")), ls[-1] if ls else "")
    return re.sub(r"^.*?(Failed to start: |panic: )", "", x)


def _ov_kx_why(e):
    x = _ov_kx_last(e).lower()
    if "certificate" in x or re.search(r"\.(crt|pem|cer|key)\b", x):
        return "cert"
    if "reality" in x or "servernames" in x:
        return "reality"
    if "bad key" in x or "len(slice)" in x or "psk" in x or "base64" in x or "secretkey" in x:
        return "key"
    return "other"


_OV_KX = {"down": 0, "seen": ""}


def _ov_kx_tick():
    if _ov_xray_pids():
        _OV_KX["down"] = 0
        return
    _OV_KX["down"] += 1
    if _OV_KX["down"] < 3:
        return
    try:
        with open(_OV_KX_CFG, "rb") as f:
            raw = f.read()
        mark = hashlib.sha256(raw).hexdigest()
        if mark == _OV_KX["seen"]:
            return
        cfg = json.loads(raw)
    except (OSError, ValueError):
        return
    _OV_KX["seen"] = mark
    err = _ov_kx_test(cfg)
    if err is None:   # nothing wrong with the settings: somebody stopped Xray on purpose
        return
    con = sqlite3.connect(DB_URI, uri=True, timeout=10.0)
    try:
        rows = {str(t): (i, str(r or ""), p) for i, t, r, p in con.execute("SELECT id, tag, remark, port FROM inbounds WHERE enable = 1")}
    finally:
        con.close()
    mine = lambda: [x for x in cfg.get("inbounds") or [] if str(x.get("tag")) in rows]
    bad, first = [], err
    while err is not None and len(bad) < 20:
        m = [t for t in re.findall(r"with tag (\S+)", err) if t in rows and t not in [b[0] for b in bad]]
        hit = m[0] if m else None
        if not hit:   # Xray does not name it: leave each one out in turn
            for x in mine():
                if _ov_kx_test(dict(cfg, inbounds=[y for y in cfg["inbounds"] if y is not x])) is None:
                    hit = str(x.get("tag"))
                    break
        if not hit:
            break
        bad.append((hit, _ov_kx_why(err), _ov_kx_last(err).split(" > ")[-1][:200]))
        cfg["inbounds"] = [y for y in cfg["inbounds"] if str(y.get("tag")) != hit]
        err = _ov_kx_test(cfg)
    if err is not None or not bad:   # not the fault of an inbound: say it, change nothing
        _ov_kx_note("xray", why=_ov_kx_last(first)[-260:])
        return
    with open(_OV_KX_CFG, "rb") as f:   # somebody may have put it right in the meantime
        if _ov_xray_pids() or hashlib.sha256(f.read()).hexdigest() != mark:
            _OV_KX["seen"] = ""
            return
    con = sqlite3.connect(DB_PATH, timeout=15.0)
    try:
        con.executemany("UPDATE inbounds SET enable = 0 WHERE id = ?", [(rows[t][0],) for t, _, _ in bad])
        con.commit()
    finally:
        con.close()
    for t, why, text in bad:
        _ov_kx_note("inbound-off", inbound=rows[t][0], name=rows[t][1], port=rows[t][2], why=why, text=text)


# MTProto inbounds are served by a small program next to Xray that the package did not contain, so they never answered.
_OV_MTG = {"at": 0.0, "tries": 0}
_OV_MTG_URL = "https://github.com/mhsanaei/mtg-multi/releases/download/v1.17.0/mtg-multi-1.17.0-linux-{a}.tar.gz"
_OV_MTG_SUM = {"amd64": "583eeb93790e60c6b8472aabce7256a2f24d944e7a774bb023eab123bb4b8c1d", "arm64": "1f5d62e78a421dd38339e985667500144b056dd938c3101409d05db5ab4f42e3"}


# The panel starts this file instead of the program. A phone whose clock is 3 seconds wrong, or whose first packet is that late, was
# answered like a stranger ("unavailable"); the official proxy of Telegram allows 2 minutes. The name in the process list stays.
_OV_MTG_SH = '''#!/bin/bash
for f in "$@"; do case "$f" in *.toml) grep -q "^tolerate-time-skewness" "$f" || sed -i '1i tolerate-time-skewness = "2m"' "$f";; esac; done
exec -a "$0" "$(dirname "$0")/mtg-multi-{a}" "$@"
'''


def _ov_mtg_front(exe, arch):
    with open(exe + ".tmp", "w", encoding="ascii") as f:
        f.write(_OV_MTG_SH.replace("{a}", arch))
    os.chmod(exe + ".tmp", 0o755)
    os.replace(exe + ".tmp", exe)


def _ov_mtg_tick():
    arch = {"x86_64": "amd64", "aarch64": "arm64"}.get(os.uname().machine)
    if not arch:
        return
    exe, real = (os.path.join(os.path.dirname(_OV_KX_CFG), f"mtg-{n}-{arch}") for n in ("linux", "multi"))
    if os.path.isfile(exe) and os.path.getsize(exe) > 65536:   # the program itself, from before
        os.replace(exe, real)
        _ov_mtg_front(exe, arch)
        subprocess.run(["pkill", "-f", r"mtg-linux-[a-z0-9]+ run .*mtproto/mtg-"], capture_output=True, timeout=10)   # the panel starts them again
    if os.path.isfile(exe) and os.path.isfile(real) or time.time() < _OV_MTG["at"]:
        return
    con = sqlite3.connect(DB_URI, uri=True, timeout=10.0)
    try:
        if not con.execute("SELECT 1 FROM inbounds WHERE protocol = 'mtproto' AND enable = 1 AND COALESCE(node_id, 0) = 0 LIMIT 1").fetchone():
            _OV_MTG["at"] = time.time() + 6
            return
    finally:
        con.close()
    _OV_MTG["at"], _OV_MTG["tries"] = time.time() + 600, _OV_MTG["tries"] + 1
    try:
        with urllib.request.urlopen(_OV_MTG_URL.format(a=arch), timeout=60) as x:
            raw = x.read(40_000_000)
        if hashlib.sha256(raw).hexdigest() != _OV_MTG_SUM[arch]:
            raise ValueError("wrong file")
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as z:
            body = z.extractfile(next(m for m in z.getmembers() if m.isfile() and m.name.endswith("/mtg-multi"))).read()
        with open(real + ".tmp", "wb") as f:
            f.write(body)
        os.chmod(real + ".tmp", 0o755)
        os.replace(real + ".tmp", real)
        _ov_mtg_front(exe, arch)
    except Exception:
        if _OV_MTG["tries"] == 1:
            _ov_kx_note("mtproto", why="download")


_OV_RES_PORTS = "/proc/sys/net/ipv4/ip_local_reserved_ports"


def _ov_ports_tick():
    """Linux gives outgoing connections (of a tunnel, of nginx) any free port from 32768 up. When it takes the port of an inbound
    while Xray starts, Xray cannot listen there and does not start at all. Reserved ports are left alone; Xray may still use them."""
    con = sqlite3.connect(DB_URI, uri=True, timeout=10.0)
    try:
        want = {int(p) for p, in con.execute("SELECT DISTINCT port FROM inbounds WHERE enable = 1 AND COALESCE(node_id, 0) = 0 AND port BETWEEN 1024 AND 65535")}
    finally:
        con.close()
    with open("/proc/sys/net/ipv4/ip_local_port_range", encoding="ascii") as f:
        lo, hi = (int(x) for x in f.read().split()[:2])
    with open(_OV_RES_PORTS, encoding="ascii") as f:
        have = set()
        for x in f.read().strip().split(","):
            if x:
                a, _, b = x.partition("-")
                have.update(range(int(a), int(b or a) + 1))
    new = {p for p in want if lo <= p <= hi} - have
    if not new:
        return
    s, out = sorted(have | new), []
    for p in s:
        if out and p == out[-1][1] + 1:
            out[-1][1] = p
        else:
            out.append([p, p])
    with open(_OV_RES_PORTS, "w", encoding="ascii") as f:
        f.write(",".join(str(a) if a == b else f"{a}-{b}" for a, b in out))


def _ov_kx_loop():
    con, last = None, None
    while True:
        try:
            if con is None:
                con = sqlite3.connect(DB_URI, uri=True, timeout=10.0, check_same_thread=False)
            v = con.execute("PRAGMA data_version").fetchone()[0]
            if v != last:
                last = v
                try:
                    _ov_ports_tick()
                except (OSError, ValueError):   # a container without the right to change it
                    pass
                if any([_ov_ss_tick(), _ov_ss_kcp(), _ov_empty_maps()]):
                    _ov_xray_reload()
                    _OV_KX["down"] = -3   # the panel needs a moment to start it with the right keys
            _ov_kx_tick()
            _ov_mtg_tick()
        except sqlite3.Error:
            con = None
        except Exception:
            pass
        time.sleep(3.0)
# === OV_KEEP_XRAY_END ===


def _ov_tm_read_state():
    import sqlite3 as _ov_sql
    con = _ov_sql.connect("/etc/over-panel/over-panel.db", timeout=15.0)
    con.execute("PRAGMA busy_timeout = 15000;")
    mults = {"inbound": {}, "node": {}}
    clients_mult = {}
    try:
        for tt, tid, mv in con.execute("SELECT target_type, target_id, multiplier FROM ov_traffic_multipliers"):
            if tt in mults:
                mults[tt][str(tid)] = round(float(mv), 4)
    except Exception:
        pass
    try:
        for em, mv in con.execute("SELECT email, multiplier FROM ov_client_multipliers"):
            if em:
                clients_mult[str(em)] = round(float(mv), 4)
    except Exception:
        pass
    inbounds = []
    try:
        for row in con.execute("SELECT id, remark, port, protocol, tag, COALESCE(node_id, 0), stream_settings FROM inbounds ORDER BY id ASC"):
            iid = row[0]
            mv = mults["inbound"].get(str(iid), 1.0)
            inbounds.append({
                "id": iid, "remark": row[1] or "", "port": row[2] or 0,
                "protocol": row[3] or "", "tag": row[4] or "", "node_id": row[5] or 0,
                "multiplier": mv, "enabled": abs(mv - 1.0) > 0.0001,
                "external_proxies": _ov_parse_ep_list(row[6])
            })
    except Exception:
        pass
    nodes = []
    try:
        for row in con.execute("SELECT id, name, remark, address, port FROM nodes ORDER BY id ASC"):
            nid = row[0]
            mv = mults["node"].get(str(nid), 1.0)
            nodes.append({
                "id": nid, "name": row[1] or "", "remark": row[2] or "",
                "address": row[3] or "", "port": row[4] or 0,
                "multiplier": mv, "enabled": abs(mv - 1.0) > 0.0001
            })
    except Exception:
        pass
    client_emails = []
    try:
        seen_em = set()
        for q_sql in ("SELECT email FROM clients ORDER BY id ASC", "SELECT email FROM client_traffics ORDER BY id ASC"):
            for (em,) in con.execute(q_sql):
                em = str(em or "").strip()
                if em and em not in seen_em:
                    seen_em.add(em)
                    client_emails.append(em)
    except Exception:
        pass
    con.close()
    return {"ok": True, "multipliers": mults, "clients": clients_mult, "client_emails": client_emails, "inbounds": inbounds, "nodes": nodes}

def _ov_tm_handle_request(handler, method):
    import json as _ov_json, sqlite3 as _ov_sql, time as _ov_time
    from urllib.parse import urlparse as _ov_up, parse_qs as _ov_pqs
    if not _ov_tm_verify_admin(handler):
        return _ov_tm_json_reply(handler, 403, {"ok": False, "error": "unauthorized"})
    if method == "GET":
        try:
            qs = _ov_pqs(_ov_up(handler.path).query)
            ep_email = (qs.get("ep_email") or [""])[0].strip()
            if ep_email:
                return _ov_tm_json_reply(handler, 200, {"ok": True, "email": ep_email, "links": _ov_build_ep_links_for_email(ep_email)})
            return _ov_tm_json_reply(handler, 200, _ov_tm_read_state())
        except Exception as e:
            return _ov_tm_json_reply(handler, 500, {"ok": False, "error": str(e)})
    try:
        clen = int(handler.headers.get("Content-Length", "0") or "0")
        raw = handler.rfile.read(min(clen, 65536)).decode("utf-8", "ignore") if clen > 0 else "{}"
        data = _ov_json.loads(raw or "{}")
        tt = str(data.get("target_type", "inbound")).strip().lower()
        enabled = data.get("enabled", True)
        if isinstance(enabled, str):
            enabled = enabled.strip().lower() not in ("0", "false", "off", "no")
        if not enabled:
            mv = 1.0
        else:
            mv = round(float(data.get("multiplier", 1.0)), 4)
            if mv < 0.1 or mv > 100.0:
                return _ov_tm_json_reply(handler, 400, {"ok": False, "error": "multiplier out of range (0.1 - 100)"})

        con = _ov_sql.connect("/etc/over-panel/over-panel.db", timeout=15.0)
        con.execute("PRAGMA busy_timeout = 15000;")
        _ov_tm_tables(con)

        if tt == "client":
            email = str(data.get("email", "")).strip()
            if not email:
                con.close()
                return _ov_tm_json_reply(handler, 400, {"ok": False, "error": "missing email"})
            if (not enabled) or abs(mv - 1.0) < 0.0001:
                con.execute("DELETE FROM ov_client_multipliers WHERE email = ?", (email,))
                mv = 1.0
                enabled = False
            else:
                con.execute(
                    "INSERT OR REPLACE INTO ov_client_multipliers (email, multiplier, updated_at) VALUES (?, ?, ?)",
                    (email, mv, int(_ov_time.time()))
                )
            con.commit()
            con.close()
            res = _ov_tm_read_state()
            res["saved"] = {"target_type": "client", "email": email, "enabled": bool(enabled), "multiplier": mv}
            return _ov_tm_json_reply(handler, 200, res)

        if tt not in ("inbound", "node"):
            con.close()
            return _ov_tm_json_reply(handler, 400, {"ok": False, "error": "invalid target_type"})

        tid = int(data.get("target_id", 0) or 0)
        if tid <= 0 and tt == "inbound":
            port_q = int(data.get("port", 0) or 0)
            rem_q = str(data.get("remark", "") or "").strip()
            row = None
            if port_q > 0 and rem_q:
                row = con.execute("SELECT id FROM inbounds WHERE port = ? AND remark = ? ORDER BY id DESC LIMIT 1", (port_q, rem_q)).fetchone()
            if not row and port_q > 0:
                row = con.execute("SELECT id FROM inbounds WHERE port = ? ORDER BY id DESC LIMIT 1", (port_q,)).fetchone()
            if not row and rem_q:
                row = con.execute("SELECT id FROM inbounds WHERE remark = ? ORDER BY id DESC LIMIT 1", (rem_q,)).fetchone()
            if row:
                tid = int(row[0])
        if tid <= 0:
            con.close()
            return _ov_tm_json_reply(handler, 400, {"ok": False, "error": "invalid target_id"})

        if (not enabled) or abs(mv - 1.0) < 0.0001:
            con.execute("DELETE FROM ov_traffic_multipliers WHERE target_type = ? AND target_id = ?", (tt, tid))
            mv = 1.0
            enabled = False
        else:
            con.execute(
                "INSERT OR REPLACE INTO ov_traffic_multipliers (target_type, target_id, multiplier, updated_at) VALUES (?, ?, ?, ?)",
                (tt, tid, mv, int(_ov_time.time()))
            )
        con.commit()
        con.close()
        res = _ov_tm_read_state()
        res["saved"] = {"target_type": tt, "target_id": tid, "enabled": bool(enabled), "multiplier": mv}
        return _ov_tm_json_reply(handler, 200, res)
    except Exception as e:
        return _ov_tm_json_reply(handler, 400, {"ok": False, "error": str(e)})
# === OP_V43_TM_API_END ===


# Files for the one command that builds the Iran side of a tunnel (overtun-orchestrator.py makes them, with a random address that lives one hour)
WAY_DIR = "/etc/over-panel/overtun-way2"


def _way_dir(path):
    m = re.match(r"^/__ov_tun/([0-9a-f]{32})/([a-z0-9-]{2,12})$", path.split("?", 1)[0])
    d = os.path.join(WAY_DIR, m.group(1)) if m else ""
    return (d, m.group(2)) if d and os.path.isdir(d) and time.time() - os.path.getmtime(WAY_DIR) < 4000 else ("", "")


def _way_end(h, code, text=""):
    body = text.encode()
    h.send_response(code)
    h.send_header("Content-Type", "text/plain; charset=utf-8")
    h.send_header("Cache-Control", "no-store")
    h.send_header("Content-Length", str(len(body)))
    h.end_headers()
    h.wfile.write(body)


def send_way_file(h, path):
    d, name = _way_dir(path)
    f = os.path.join(d, name) if d and name in ("go", "over-tun", "frp-amd64", "frp-arm64", "udp2raw") else ""
    if d and name in ("has-amd64", "has-arm64"):
        arch = name[4:]
        return _way_end(h, 200, "yes" if os.path.isfile(os.path.join(d, "frp-" + arch)) else "no" if os.path.isfile(os.path.join(d, "no-frp-" + arch)) else "wait")
    if not f or not os.path.isfile(f):
        return _way_end(h, 404)
    h.send_response(200)
    h.send_header("Content-Type", "application/octet-stream")
    h.send_header("Cache-Control", "no-store")
    h.send_header("Content-Length", str(os.path.getsize(f)))
    h.end_headers()
    with open(f, "rb") as src:
        shutil.copyfileobj(src, h.wfile, 262144)


def take_way_answer(h, path):
    d, name = _way_dir(path)
    size = int(h.headers.get("Content-Length") or 0)
    if not d or name not in ("tell", "code") or not 0 < size < 16384:
        return _way_end(h, 404)
    body = h.rfile.read(size).decode("utf-8", "ignore")
    ip = (h.headers.get("X-Real-IP") or "").strip()
    if name == "tell":
        q = urllib.parse.parse_qs(body)
        rec = {"s": (q.get("s") or [""])[0][:20], "m": (q.get("m") or [""])[0][:300], "ip": ip}
    else:
        rec = {"b": body.strip(), "ip": ip}
    tmp = os.path.join(d, name + ".new")
    with open(tmp, "w") as f:
        json.dump(rec, f)
    os.replace(tmp, os.path.join(d, name + ".json"))
    return _way_end(h, 200, "ok")


class Handler(BaseHTTPRequestHandler):
    # === OP_V43_TM_ROUTE_POST_START ===
    def do_PATCH(self):
        if not reseller_api(self):
            self.send_error(405)

    do_PUT = do_DELETE = do_OPTIONS = do_PATCH

    def do_POST(self):
        if reseller_api(self):
            return
        path = self.path.split('?', 1)[0]
        if path in ('/__ov_multiplier', '/__ov_notes') and not self.headers.get("X-OV-Panel-Path"):   # sent by the panel page only
            return _ov_tm_json_reply(self, 403, {"ok": False, "error": "unauthorized"})
        if path == '/__ov_multiplier':
            return _ov_tm_handle_request(self, 'POST')
        if path == "/__ov_rsessions":
            return reseller_sessions(self)
        if path == "/__ov_split":
            return split_request(self)
        if path == "/__ov_tgproxy":
            return tgproxy_request(self)
        if path == '/__ov_notes':
            if not _ov_tm_verify_admin(self):
                return _ov_tm_json_reply(self, 403, {"ok": False, "error": "unauthorized"})
            try:
                _ov_kx_forget(str(json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 2000)) or b"{}").get("id") or ""))
            except (OSError, ValueError):
                pass
            return _ov_tm_json_reply(self, 200, {"ok": True, "notes": _ov_kx_notes()})
        if self.path.startswith("/__ov_tun/"):
            return take_way_answer(self, self.path)
        self.send_response(404)
        self.end_headers()
    # === OP_V43_TM_ROUTE_POST_END ===

    def do_GET(self):
        if reseller_api(self):
            return
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        sub_path = LAST_STATE.get("sub_path") or "/sub/"
        if LAST_STATE.get("port") is None and self.headers.get("X-OV-Sub-Page") == "1":   # asked in the first seconds after a start
            sub_path = get_panel_settings()["sub_path"]
        # === OP_V43_TM_ROUTE_GET_START ===
        if path == "/__ov_multiplier":
            return _ov_tm_handle_request(self, "GET")
        # === OP_V43_TM_ROUTE_GET_END ===
        if path == "/__ov_sessions":
            if not _ov_tm_verify_admin(self):
                return _ov_tm_json_reply(self, 403, {"ok": False, "error": "unauthorized"})
            try:
                return _ov_tm_json_reply(self, 200, sessions_module().report([(qs.get("email") or [""])[0]]))
            except Exception as e:
                return _ov_tm_json_reply(self, 500, {"ok": False, "error": str(e)})
        if path.startswith("/__ov_tun/"):
            return send_way_file(self, path)
        if path == "/__ov_qr":
            png = generate_qr_png((qs.get("d") or [""])[0])
            if not png:
                self.send_response(500)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Cache-Control", "private, max-age=300")
            self.send_header("Content-Length", str(len(png)))
            self.end_headers()
            self.wfile.write(png)
            return

        if path == "/__ov_happ":
            enc = encrypt_happ_url((qs.get("u") or [""])[0])
            body = json.dumps({"ok": bool(enc), "url": enc}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return



        if self.headers.get("X-OV-Reseller") == "1":
            return send_reseller_page(self, path)

        if self.headers.get("X-OV-Sub-Page") == "1" and path.startswith(sub_path):
            try:
                return proxy_sub_page(self)
            except Exception:
                # nginx falls back to the panel's own page
                self.send_response(502)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

        # Serve standard WireGuard Subscription on <subPath><subId>
        if path.startswith(sub_path) and len(path) > len(sub_path):
            sid = path[len(sub_path):].strip("/")
            with WG_LOCK:
                entry = WG_SUB_MAP.get(sid)
            if not entry:
                refresh_wg_sub_map()
                with WG_LOCK:
                    entry = WG_SUB_MAP.get(sid)
            if not entry:
                body = b"Not Found"
                self.send_response(404)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            cache = load_wg_cache()
            c_ent = cache.get(entry["port"]) or {}
            up_b = int(c_ent.get("up") or 0)
            down_b = int(c_ent.get("down") or 0)
            with WG_LOCK:
                is_on = (int(time.time()) - int(WG_ACTIVE_TS.get(entry["port"], 0))) <= WG_WINDOW_SEC

            exp_s = entry["expiry"] // 1000 if entry["expiry"] > 1000000000000 else entry["expiry"]
            userinfo = f"upload={up_b}; download={down_b}; total={entry['total']}; expire={exp_s}"
            fmt = (qs.get("format") or [""])[0].lower()
            ua = (self.headers.get("User-Agent") or "").lower()
            accept = (self.headers.get("Accept") or "").lower()
            is_vpn_app = bool(re.search(r"v2ray|hiddify|happ|clash|sing-?box|streisand|shadowrocket|neko|karing|foxray|v2box|flclash|mihomo|meta|curl|wget", ua))

            if fmt == "conf" or "wireguard" in ua:
                body = entry["conf"].encode("utf-8")
                disp = "attachment" if (qs.get("dl") or [""])[0] == "1" else "inline"
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Disposition", f'{disp}; filename="{entry["remark"]}-{entry["pname"]}.conf"')
                self.send_header("Subscription-Userinfo", userinfo)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if "text/html" in accept and not is_vpn_app and fmt not in ("sub", "raw") and not self.headers.get("X-Requested-With"):
                proto = self.headers.get("X-Forwarded-Proto") or ("https" if LAST_STATE.get("sub_cert") else "http")
                host = self.headers.get("Host") or f"{get_public_ip()}:{LAST_STATE.get('sub_port') or 2096}"
                full_url = f"{proto}://{host}{sub_path}{sid}"
                body = render_wg_sub_html(entry, full_url, up_b, down_b, is_on).encode("utf-8")
                title_b64 = base64.b64encode(f"{entry['remark']}-{entry['pname']}".encode("utf-8")).decode("ascii")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Subscription-Userinfo", userinfo)
                self.send_header("Profile-Title", f"base64:{title_b64}")
                self.send_header("Profile-Update-Interval", "12")
                self.send_header("Access-Control-Expose-Headers", "Subscription-Userinfo, Profile-Title, Profile-Update-Interval")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            # Standard Base64 subscription response (100% identical to VLESS/Trojan subs)
            b64_payload = base64.b64encode((entry["uri"] + "\n").encode("utf-8"))
            title_b64 = base64.b64encode(f"{entry['remark']}-{entry['pname']}".encode("utf-8")).decode("ascii")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Subscription-Userinfo", userinfo)
            self.send_header("Profile-Update-Interval", "12")
            self.send_header("Profile-Title", f"base64:{title_b64}")
            self.send_header("Access-Control-Expose-Headers", "Subscription-Userinfo, Profile-Title, Profile-Update-Interval")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(b64_payload)))
            self.end_headers()
            self.wfile.write(b64_payload)
            return

        if not _ov_tm_verify_admin(self):   # names of the clients and their links: only for the admin
            return _ov_tm_json_reply(self, 403, {"error": "unauthorized", "byPort": {}, "clients": {}, "byPortClients": {}})
        try:
            body = json.dumps(dict(query_status(self.headers.get("Host", "")), notes=_ov_kx_notes(), limited=limited_now()), ensure_ascii=False).encode("utf-8")
            self.send_response(200)
        except Exception as e:
            body = json.dumps({"error": str(e), "byPort": {}, "clients": {}, "byPortClients": {}}).encode("utf-8")
            self.send_response(500)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass



# === OP_V65_PORT_WATCHER_START ===
def _ov_v65_start_ep_port_watcher():
    """When an inbound gets another port, the addresses that were shown with the old port follow it. Others (443 of a CDN) stay."""
    def run():
        con, seen, last = None, {}, None
        while True:
            try:
                if con is None:
                    con = sqlite3.connect(DB_URI, uri=True, timeout=5.0, check_same_thread=False)
                v = con.execute("PRAGMA data_version").fetchone()[0]
                if v != last:
                    last = v
                    now = {int(i): int(p or 0) for i, p in con.execute("SELECT id, port FROM inbounds")}
                    for iid, port in now.items():
                        was = seen.get(iid)
                        if was and port and was != port:
                            _ov_ep_follow(iid, was, port)
                    seen = now
                    direct_module().split_sync()
            except sqlite3.Error:
                con = None
            except Exception:
                pass
            time.sleep(1.5)

    threading.Thread(target=run, name="ov-v65-ep-port-watcher", daemon=True).start()


def _ov_kit_watcher():
    """Backup ways of the direct connection: looked at from Iran every ten minutes."""
    def run():
        time.sleep(40)
        while True:
            try:
                direct_module().kit_tick(panel_call)
            except Exception as e:
                print("kit:", type(e).__name__, e, flush=True)
            time.sleep(20)

    threading.Thread(target=run, name="ov-kit", daemon=True).start()


def _ov_ep_follow(iid, was, port):
    con = sqlite3.connect(DB_PATH, timeout=8.0, isolation_level=None)
    try:
        con.execute("PRAGMA busy_timeout = 8000;")
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT stream_settings FROM inbounds WHERE id = ?", (iid,)).fetchone()
        ss = json.loads(row[0] or "{}") if row else {}
        n = 0
        for k in ("externalProxy", "external_proxy"):
            for ep in ss.get(k) or []:
                if isinstance(ep, dict) and str(ep.get("port") or "") == str(was):
                    ep["port"] = port
                    n += 1
        if n:
            con.execute("UPDATE inbounds SET stream_settings = ? WHERE id = ?", (json.dumps(ss, ensure_ascii=False), iid))
        n += con.execute("UPDATE hosts SET port = ? WHERE inbound_id = ? AND port = ?", (port, iid, was)).rowcount
        if n:
            con.execute("UPDATE clients SET snapshot_revision = lower(hex(randomblob(16))) WHERE id IN (SELECT client_id FROM client_inbounds WHERE inbound_id = ?)", (iid,))
        con.execute("COMMIT")
    except Exception:
        try:
            con.execute("ROLLBACK")
        except sqlite3.Error:
            pass
    finally:
        con.close()
# === OP_V65_PORT_WATCHER_END ===


if __name__ == "__main__":
    sync_proxy()
    meter_wireguard_once()
    threading.Thread(target=sync_loop, daemon=True).start()
    threading.Thread(target=wg_meter_loop, daemon=True).start()
    threading.Thread(target=_ov_tm_loop, daemon=True).start()
    threading.Thread(target=_ov_wp_loop, daemon=True).start()
    threading.Thread(target=_ov_kx_loop, daemon=True).start()
    threading.Thread(target=sessions_loop, daemon=True).start()
    threading.Thread(target=tgproxy_loop, daemon=True).start()
    _ov_v65_start_ep_port_watcher()
    _ov_kit_watcher()
    ThreadingHTTPServer(("127.0.0.1", API_PORT), Handler).serve_forever()
