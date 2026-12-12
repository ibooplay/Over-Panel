#!/usr/bin/env python3
import urllib.request
import base64, hashlib, html, json, os, re, sqlite3, subprocess, threading, time, urllib.parse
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
                "('webPort','webListen','webCertFile','webKeyFile',"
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
                "conf": build_wg_conf(rem, pname, peer, srv_pub, pub_ip, p, mtu),
                "uri": build_wg_uri(rem, pname, peer, srv_pub, pub_ip, p, mtu),
            }

    with WG_LOCK:
        WG_SUB_MAP.clear()
        WG_SUB_MAP.update(new_map)
    return sorted(new_map.keys())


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
    panel_server = f"""server {{
{listen_block}    server_name _;
    client_max_body_size 100m;

    location = /__ov_onlines {{
        proxy_pass http://127.0.0.1:{API_PORT}/;
        proxy_set_header Host $http_host;
        proxy_set_header X-Forwarded-Proto $scheme;
        add_header Cache-Control "no-store" always;
    }}

    location = /__ov_qr {{
        proxy_pass http://127.0.0.1:{API_PORT};
        proxy_set_header Host $http_host;
        add_header Cache-Control "no-store" always;
    }}

    location = /__ov_happ {{
        proxy_pass http://127.0.0.1:{API_PORT};
        proxy_set_header Host $http_host;
        add_header Cache-Control "no-store" always;
    }}

    location = /__ov_badge.js {{
        alias {JS_PATH};
        default_type application/javascript;
        add_header Cache-Control "public, max-age=31536000, immutable" always;
    }}

{wg_loc_blocks if same_port else ""}    gzip on;
    gzip_types text/plain text/css application/json application/javascript text/xml application/xml text/javascript;
    gzip_min_length 1024;
    gzip_comp_level 5;
    gzip_proxied any;
    gzip_vary on;

    location ~* ^/.+/(api|assets|static|res)/ {{
        proxy_pass {scheme}://{listen}:{port};
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
{ssl_proxy}    }}

    location ~* ^/[^/]+/(assets|panel/api|api)/ {{
        proxy_pass {scheme}://{listen}:{port};
        proxy_http_version 1.1;
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_buffering off;
        proxy_read_timeout 120s;
{ssl_proxy}    }}

    location / {{
        proxy_pass {scheme}://{listen}:{port};
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $ov_conn_upgrade;
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Accept-Encoding "";
        proxy_read_timeout 300s;
{ssl_proxy}
        sub_filter_once on;
        sub_filter '</body>' '<script src="/__ov_badge.js?v=26"></script></body>';
    }}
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

{wg_loc_blocks}    location / {{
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

    return f"""map $http_upgrade $ov_conn_upgrade {{
    default upgrade;
    ''      "";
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
        if conf != old_conf:
            with open(NGINX_CONF, "w", encoding="utf-8") as f:
                f.write(conf)
            if run_cmd(["nginx", "-t"]).returncode == 0:
                run_cmd(["systemctl", "reload", "nginx"])
            else:
                if old_conf:
                    with open(NGINX_CONF, "w", encoding="utf-8") as f:
                        f.write(old_conf)
                return
        ensure_iptables_proxy("iptables", cfg["port"], cfg["sub_port"])
        ensure_iptables_proxy("ip6tables", cfg["port"], cfg["sub_port"])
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


def render_wg_sub_html(entry, sub_url, up_b, down_b, is_on):
    pub_ip = get_public_ip()
    extras = [{
        "proto": "WIREGUARD",
        "net": "UDP",
        "sec": "WG",
        "host": f"{pub_ip}:{entry['port']}",
        "remark": f"{entry['remark']}-{entry['pname']}",
        "raw": entry["uri"],
    }]
    inject = f"<script>window.__OP_SUB_EXTRAS__={json.dumps(extras, ensure_ascii=False)};</script>"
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


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        sub_path = LAST_STATE.get("sub_path") or "/sub/"
        if path == "/__ov_qr":
            png = generate_qr_png((qs.get("d") or [""])[0])
            if not png:
                self.send_response(500)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Cache-Control", "no-store")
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

        try:
            body = json.dumps(query_status(self.headers.get("Host", "")), ensure_ascii=False).encode("utf-8")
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


if __name__ == "__main__":
    sync_proxy()
    meter_wireguard_once()
    threading.Thread(target=sync_loop, daemon=True).start()
    threading.Thread(target=wg_meter_loop, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", API_PORT), Handler).serve_forever()
