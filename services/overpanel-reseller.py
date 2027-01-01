#!/usr/bin/env python3
"""
Over-Panel v20.15 — Pro Reseller Management, Announcements, White-Label Sub Branding & TOTP 2FA Engine
Zero external dependencies (Python 3 standard library only).
"""
import base64
import email.parser as email_parser
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import ssl
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid as uuid_mod

STATE_DIR = "/etc/over-panel"
RESELLER_DB = os.path.join(STATE_DIR, "resellers.db")
PANEL_DB_CANDS = [
    "/etc/over-panel/over-panel.db",
    "/etc/x-ui/x-ui.db",
]

SESSION_TTL = 24 * 3600
MAX_LOGIN_FAILS = 5
LOCKOUT_SEC = 600
GB_BYTES = 1024 * 1024 * 1024
ONLINE_WINDOW_SEC = 180


def find_panel_db():
    env_p = os.environ.get("OP_PANEL_DB", "").strip()
    if env_p and os.path.isfile(env_p):
        return env_p
    for p in PANEL_DB_CANDS:
        if os.path.isfile(p):
            return p
    return PANEL_DB_CANDS[0]


def get_reseller_db_path():
    env_p = os.environ.get("OP_RESELLER_DB", "").strip()
    return env_p if env_p else RESELLER_DB


def connect_reseller_db(readonly=False):
    dbp = get_reseller_db_path()
    if readonly:
        if not os.path.isfile(dbp):
            return None
        conn = sqlite3.connect(f"file:{dbp}?mode=ro", uri=True, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn
    os.makedirs(os.path.dirname(dbp), exist_ok=True)
    conn = sqlite3.connect(dbp, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA foreign_keys=ON")
    init_reseller_schema(conn)
    try:
        os.chmod(dbp, 0o600)
    except OSError:
        pass
    return conn


def connect_panel_db(readonly=False):
    dbp = find_panel_db()
    if not os.path.isfile(dbp):
        return None
    conn = sqlite3.connect(f"file:{dbp}?mode=ro", uri=True, timeout=15) if readonly else sqlite3.connect(dbp, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_col(conn, table, col, ddl):
    cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if col not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


def init_reseller_schema(conn):
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS resellers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            display_name TEXT DEFAULT '',
            active INTEGER DEFAULT 1,
            total_quota_bytes INTEGER DEFAULT 0,
            archived_used_bytes INTEGER DEFAULT 0,
            max_clients INTEGER DEFAULT 0,
            expiry_time INTEGER DEFAULT 0,
            allowed_inbounds TEXT DEFAULT '[]',
            auto_suspend INTEGER DEFAULT 1,
            quota_mode TEXT DEFAULT 'usage',
            note TEXT DEFAULT '',
            telegram TEXT DEFAULT '',
            sub_branding TEXT DEFAULT '{}',
            totp_secret TEXT DEFAULT '',
            totp_enabled INTEGER DEFAULT 0,
            totp_pending_secret TEXT DEFAULT '',
            created_at INTEGER DEFAULT 0,
            updated_at INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS reseller_clients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reseller_id INTEGER NOT NULL,
            inbound_id INTEGER NOT NULL,
            client_email TEXT UNIQUE NOT NULL,
            client_uuid TEXT DEFAULT '',
            sub_id TEXT DEFAULT '',
            allocated_bytes INTEGER DEFAULT 0,
            created_at INTEGER DEFAULT 0,
            FOREIGN KEY (reseller_id) REFERENCES resellers(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS reseller_sessions (
            token TEXT PRIMARY KEY,
            reseller_id INTEGER NOT NULL,
            ip TEXT DEFAULT '',
            expires_at INTEGER NOT NULL,
            FOREIGN KEY (reseller_id) REFERENCES resellers(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS reseller_login_fails (
            ip TEXT PRIMARY KEY,
            count INTEGER DEFAULT 0,
            first_at INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS reseller_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reseller_id INTEGER DEFAULT 0,
            actor TEXT DEFAULT '',
            action TEXT DEFAULT '',
            detail TEXT DEFAULT '',
            created_at INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS reseller_announcements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            level TEXT DEFAULT 'info',
            pinned INTEGER DEFAULT 0,
            active INTEGER DEFAULT 1,
            target_reseller_id INTEGER DEFAULT 0,
            created_at INTEGER DEFAULT 0,
            updated_at INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS reseller_telemetry (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reseller_id INTEGER NOT NULL,
            ts INTEGER NOT NULL,
            total_used_bytes INTEGER DEFAULT 0,
            live_up_bytes INTEGER DEFAULT 0,
            live_down_bytes INTEGER DEFAULT 0,
            online_count INTEGER DEFAULT 0,
            client_count INTEGER DEFAULT 0,
            FOREIGN KEY (reseller_id) REFERENCES resellers(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_reseller_tel_rid_ts ON reseller_telemetry (reseller_id, ts);
        """
    )
    _ensure_col(conn, "resellers", "sub_branding", "TEXT DEFAULT '{}'")
    _ensure_col(conn, "resellers", "totp_secret", "TEXT DEFAULT ''")
    _ensure_col(conn, "resellers", "totp_enabled", "INTEGER DEFAULT 0")
    _ensure_col(conn, "resellers", "totp_pending_secret", "TEXT DEFAULT ''")
    _ensure_col(conn, "resellers", "slug", "TEXT DEFAULT ''")
    _ensure_col(conn, "resellers", "slug_random", "INTEGER DEFAULT 0")
    _ensure_col(conn, "reseller_sessions", "tab_key", "TEXT DEFAULT ''")
    for col, ddl in (("api_hash", "TEXT DEFAULT ''"), ("api_hint", "TEXT DEFAULT ''"), ("api_enabled", "INTEGER DEFAULT 0"), ("api_allowed", "INTEGER DEFAULT 1"),
                     ("api_created", "INTEGER DEFAULT 0"), ("api_last", "INTEGER DEFAULT 0"), ("api_last_ip", "TEXT DEFAULT ''"), ("api_calls", "INTEGER DEFAULT 0")):
        _ensure_col(conn, "resellers", col, ddl)
    fill_missing_slugs(conn)
    conn.commit()


# ---- every reseller has its own login address: /reseller/<random code>, there is no common one ----
SLUG_CHARS = "abcdefghjkmnpqrstuvwxyz23456789"
SLUG_LEN = 14


def clean_slug(raw):
    return re.sub(r"[^a-z0-9_-]", "", str(raw or "").strip().lower())[:32]


def new_slug(conn):
    while True:
        slug = "".join(secrets.choice(SLUG_CHARS) for _ in range(SLUG_LEN))
        if not conn.execute("SELECT 1 FROM resellers WHERE slug = ?", (slug,)).fetchone():
            return slug


def fill_missing_slugs(conn):
    """Also replaces addresses of an earlier version that were made from the shop name."""
    for row in conn.execute("SELECT id FROM resellers WHERE COALESCE(slug, '') = '' OR COALESCE(slug_random, 0) = 0").fetchall():
        conn.execute("UPDATE resellers SET slug = ?, slug_random = 1 WHERE id = ?", (new_slug(conn), int(row[0])))


def check_username(conn, raw, exclude_id=0):
    name = re.sub(r"[^A-Za-z0-9._-]", "", str(raw or "").strip())
    if len(name) < 3 or len(name) > 32:
        return "", {"ok": False, "code": "username_invalid", "error": "Username must be 3-32 alphanumeric characters (a-z, 0-9, ., _, -)."}
    if conn.execute("SELECT 1 FROM resellers WHERE lower(username) = lower(?) AND id <> ?", (name, int(exclude_id))).fetchone():
        return "", {"ok": False, "code": "username_taken", "error": f"Username '{name}' is already taken."}
    return name, None


def portal_brand(rconn, slug):
    """Name and logo for the login page of one reseller (the same data its public subscription page shows)."""
    row = rconn.execute("SELECT * FROM resellers WHERE lower(slug) = ?", (clean_slug(slug),)).fetchone()
    if not row:
        return {"ok": True, "found": False}
    b = sanitize_sub_branding(safe_json_loads(row["sub_branding"], {}), row)
    return {"ok": True, "found": True, "slug": str(row["slug"]), "name": str(row["display_name"] or row["username"]),
            "logo": str(b.get("logoData") or ""), "supportUrl": str(b.get("supportUrl") or "")}


def hash_password(pw):
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, 200000)
    return salt.hex() + "$" + dk.hex()


def verify_password(pw, stored):
    try:
        salt_hex, dk_hex = stored.split("$", 1)
        dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt_hex), 200000).hex()
        return hmac.compare_digest(dk, dk_hex)
    except Exception:
        return False


def gen_totp_secret():
    return base64.b32encode(os.urandom(20)).decode("ascii").rstrip("=")


def _totp_at(secret_b32, counter):
    pad = "=" * ((8 - (len(secret_b32) % 8)) % 8)
    key = base64.b32decode(secret_b32.upper() + pad, casefold=True)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    off = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[off : off + 4])[0] & 0x7FFFFFFF) % 1000000
    return f"{code_int:06d}"


def verify_totp(secret_b32, code_str, window=1):
    clean = re.sub(r"\s+", "", str(code_str or ""))
    if not re.match(r"^\d{6}$", clean) or not secret_b32:
        return False
    now_step = int(time.time() // 30)
    for delta in range(-window, window + 1):
        try:
            if hmac.compare_digest(_totp_at(secret_b32, now_step + delta), clean):
                return True
        except Exception:
            return False
    return False


def make_totp_uri(username, secret_b32, issuer="Over-Panel"):
    label = urllib.parse.quote(f"{issuer}:{username}")
    qs = urllib.parse.urlencode({"secret": secret_b32, "issuer": issuer, "algorithm": "SHA1", "digits": "6", "period": "30"})
    return f"otpauth://totp/{label}?{qs}"


def add_log(rconn, reseller_id, actor, action, detail=""):
    try:
        rconn.execute(
            "INSERT INTO reseller_logs (reseller_id, actor, action, detail, created_at) VALUES (?, ?, ?, ?, ?)",
            (int(reseller_id or 0), str(actor)[:64], str(action)[:64], str(detail)[:240], int(time.time())),
        )
        rconn.execute("DELETE FROM reseller_logs WHERE id NOT IN (SELECT id FROM reseller_logs ORDER BY id DESC LIMIT 400)")
    except Exception:
        pass


def gen_sub_id(n=16):
    alphabet = "abcdefghijklmnopqrstuvwxyz0123456789"
    return "".join(secrets.choice(alphabet) for _ in range(n))


def gen_rand_str(n=16):
    alphabet = "abcdefghijklmnopqrstuvwxyz0123456789"
    return "".join(secrets.choice(alphabet) for _ in range(n))


def safe_json_loads(s, default):
    if isinstance(s, (dict, list)):
        return s
    try:
        return json.loads(s or "")
    except Exception:
        return default


def default_sub_branding(res_row=None):
    bname = str((res_row["display_name"] if res_row else "") or "Over-Panel")
    tg = str((res_row["telegram"] if res_row else "") or "")
    sup_url = ""
    if tg:
        sup_url = tg if tg.startswith(("http://", "https://")) else ("https://t.me/" + tg.lstrip("@"))
    return {
        "brandName": bname,
        "kickerText": "اطلاعات اشتراک و اتصال سریع",
        "badgeText": "VIP",
        "logoData": "",
        "supportUrl": sup_url,
        "supportLabel": tg or ("پشتیبانی " + bname),
        "theme": "gold",
        "noticeText": "",
        "showApps": True,
        "showFooter": True,
    }


def sanitize_sub_branding(raw, res_row=None):
    base = default_sub_branding(res_row)
    if not isinstance(raw, dict):
        return base
    out = dict(base)
    out["brandName"] = str(raw.get("brandName") if raw.get("brandName") is not None else base["brandName"]).strip()[:48] or "Over-Panel"
    out["kickerText"] = str(raw.get("kickerText") if raw.get("kickerText") is not None else base["kickerText"]).strip()[:70]
    out["badgeText"] = str(raw.get("badgeText") if raw.get("badgeText") is not None else base["badgeText"]).strip()[:18]
    logo = str(raw.get("logoData") or "").strip()
    if logo and len(logo) <= 450000 and (logo.startswith("data:image/") or logo.startswith("https://") or logo.startswith("http://")):
        out["logoData"] = logo
    elif raw.get("logoData") == "":
        out["logoData"] = ""
    sup_u = str(raw.get("supportUrl") if raw.get("supportUrl") is not None else base["supportUrl"]).strip()[:180]
    if sup_u and not re.match(r"^(https?://|tg://)", sup_u, re.I):
        sup_u = ("https://t.me/" + sup_u.lstrip("@")) if sup_u.startswith("@") else ("https://" + sup_u)
    out["supportUrl"] = sup_u
    out["supportLabel"] = str(raw.get("supportLabel") if raw.get("supportLabel") is not None else base["supportLabel"]).strip()[:48]

    # Map any legacy v20.0 themePreset cleanly onto the 6 exact real Over-Panel sub_page.html themes
    legacy_map = {"cosmic": "violet", "ocean": "cyan", "ruby": "crimson", "ivory": "light", "forest": "emerald"}
    raw_th = str(raw.get("theme") or raw.get("themePreset") or "gold").strip().lower()
    raw_th = legacy_map.get(raw_th, raw_th)
    out["theme"] = raw_th if raw_th in ("violet", "gold", "cyan", "emerald", "crimson", "light") else "gold"

    out["noticeText"] = str(raw.get("noticeText") or "").strip()[:240]
    out["showApps"] = bool(raw.get("showApps", True))
    out["showFooter"] = bool(raw.get("showFooter", True))
    return out


def get_panel_settings(pconn):
    out = {}
    if not pconn:
        return out
    try:
        for row in pconn.execute("SELECT key, value FROM settings").fetchall():
            if row["key"]:
                out[str(row["key"])] = str(row["value"] or "")
    except Exception:
        pass
    return out


def get_server_host(payload, settings):
    req_host = str(payload.get("_host") or "").strip()
    if req_host:
        if req_host.startswith("["):
            m = re.match(r"^(\[[^\]]+\])", req_host)
            host_only = m.group(1) if m else req_host
        else:
            host_only = req_host.split(":")[0]
        if host_only and host_only not in ("127.0.0.1", "localhost"):
            return host_only
    sub_dom = settings.get("subDomain", "").strip()
    if sub_dom:
        return sub_dom
    try:
        out = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=3).stdout
        for tok in out.split():
            if re.match(r"^\d+\.\d+\.\d+\.\d+$", tok) and not tok.startswith(("127.", "10.", "192.168.")):
                return tok
    except Exception:
        pass
    return "127.0.0.1"


def build_sub_url(sub_id, payload, settings):
    if not sub_id:
        return ""
    sub_uri = settings.get("subURI", "").strip()
    if sub_uri:
        return sub_uri.rstrip("/") + "/" + sub_id
    host = settings.get("subDomain", "").strip() or get_server_host(payload, settings)
    sub_port = settings.get("subPort", "").strip() or "2096"
    sub_path = settings.get("subPath", "").strip() or "/sub/"
    if not sub_path.startswith("/"):
        sub_path = "/" + sub_path
    if not sub_path.endswith("/"):
        sub_path = sub_path + "/"
    has_tls = bool(settings.get("subCertFile", "").strip() and settings.get("subKeyFile", "").strip())
    scheme = "https" if has_tls else ("https" if str(payload.get("_scheme") or "") == "https" else "http")
    port_part = "" if ((scheme == "https" and sub_port == "443") or (scheme == "http" and sub_port == "80")) else f":{sub_port}"
    return f"{scheme}://{host}{port_part}{sub_path}{sub_id}"


def is_wireguard_proto(proto):
    p = str(proto or "").strip().lower()
    return p in ("wireguard", "amneziawg", "wg", "awg")


def curve25519_public_key(b64_priv):
    """Pure-Python RFC 7748 X25519 public key derivation (zero external deps)."""
    try:
        s = str(b64_priv or "").strip().replace("-", "+").replace("_", "/")
        if not s:
            return ""
        s += "=" * ((4 - len(s) % 4) % 4)
        raw = base64.b64decode(s)
        if len(raw) != 32:
            return ""
        k = bytearray(raw)
        k[0] &= 248
        k[31] &= 127
        k[31] |= 64
        scalar = int.from_bytes(k, "little")
        p = (1 << 255) - 19
        a24 = 121665
        x1 = 9
        x2, z2 = 1, 0
        x3, z3 = 9, 1
        swap = 0
        for t in range(254, -1, -1):
            kt = (scalar >> t) & 1
            swap ^= kt
            if swap:
                x2, x3 = x3, x2
                z2, z3 = z3, z2
            swap = kt
            A = (x2 + z2) % p
            AA = (A * A) % p
            B = (x2 - z2) % p
            BB = (B * B) % p
            E = (AA - BB) % p
            C = (x3 + z3) % p
            D = (x3 - z3) % p
            DA = (D * A) % p
            CB = (C * B) % p
            x3 = pow((DA + CB) % p, 2, p)
            z3 = (x1 * pow((DA - CB) % p, 2, p)) % p
            x2 = (AA * BB) % p
            z2 = (E * (AA + a24 * E)) % p
        if swap:
            x2, x3 = x3, x2
            z2, z3 = z3, z2
        res = (x2 * pow(z2, p - 2, p)) % p
        return base64.b64encode(res.to_bytes(32, "little")).decode("ascii")
    except Exception:
        return ""


def panel_host_rows(iid):
    """Rows that the panel itself keeps for the addresses of an inbound: [(address, port, remark, security)], the ones in use and in its order.
    None without any row."""
    con = connect_panel_db(readonly=True)
    if not con:
        return None
    try:
        rows = con.execute("SELECT address, port, remark, security, COALESCE(is_disabled, 0) FROM hosts WHERE inbound_id = ? ORDER BY sort_order, id", (int(iid),)).fetchall()
    except (sqlite3.Error, ValueError):
        return None      # a panel without this table
    finally:
        con.close()
    return [tuple(r)[:4] for r in rows if not r[4]] if rows else None


def share_address(inb_row):
    """The address that the owner typed into the inbound itself: "share address", or the one it listens on."""
    keys = inb_row.keys()
    how = str(inb_row["share_addr_strategy"] or "").strip().lower() if "share_addr_strategy" in keys else ""
    addr = str(inb_row["share_addr"] or "").strip() if how == "custom" and "share_addr" in keys else str(inb_row["listen"] or "").strip() if how == "listen" and "listen" in keys else ""
    return "" if addr in ("", "0.0.0.0", "::", "*", "127.0.0.1", "::1", "localhost") or addr.startswith(("/", "@")) else addr.strip("[]")


def get_inbound_ext_proxies(inb_row):
    """Addresses that the configs of an inbound show instead of the server's own, the same ones that the panel puts into its links."""
    share = ""
    try:
        share = share_address(inb_row)
        iid = str(inb_row["id"]) if "id" in inb_row.keys() else ""
        if iid and is_wireguard_proto(str(inb_row["protocol"] or "").lower()):
            rows = panel_host_rows(iid)
            if rows is not None:
                own = [{"dest": str(a or "").strip() or share, "port": int(p or 0) or int(inb_row["port"] or 0), "remark": str(r or ""), "forceTls": "same"} for a, p, r, _ in rows]
                own = [e for e in own if e["dest"]]
                return own or ([{"dest": share, "port": int(inb_row["port"] or 0), "remark": "", "share": True}] if share else [])
        if iid:
            wg_ep_file = "/etc/over-panel/wg_extproxy.json"
            if os.path.isfile(wg_ep_file):
                wg_map = safe_json_loads(open(wg_ep_file, "r", encoding="utf-8").read(), {})
                weps = wg_map.get(iid) if isinstance(wg_map, dict) else None
                if isinstance(weps, list) and weps:
                    return [e for e in weps if isinstance(e, dict) and str(e.get("dest") or "").strip()]
        ss = safe_json_loads(inb_row["stream_settings"], {})
        eps = ss.get("externalProxy") if isinstance(ss, dict) else None
        eps = [e for e in eps if isinstance(e, dict) and str(e.get("dest") or "").strip()] if isinstance(eps, list) else []
        if eps:
            return eps
        if share:
            return [{"dest": share, "port": int(inb_row["port"] or 0), "remark": "", "share": True}]
    except Exception:
        pass
    return []


def build_wireguard_conf(inb_row, cl_obj, host, peer_idx=0, port_override=0):
    inb_set = safe_json_loads(inb_row["settings"], {})
    eps = get_inbound_ext_proxies(inb_row)
    if eps and not port_override:
        host = str(eps[0].get("dest") or host).strip() or host
        port = int(eps[0].get("port") or inb_row["port"] or 0)
    else:
        port = int(port_override or inb_row["port"] or 0)
    priv = str(cl_obj.get("privateKey") or cl_obj.get("secretKey") or cl_obj.get("wgPrivateKey") or cl_obj.get("password") or "").strip()
    srv_pub = str(inb_set.get("publicKey") or inb_set.get("pubKey") or "").strip()
    if not srv_pub and inb_set.get("secretKey"):
        srv_pub = curve25519_public_key(str(inb_set.get("secretKey")))
    psk = str(cl_obj.get("preSharedKey") or cl_obj.get("presharedKey") or "").strip()
    aips = cl_obj.get("allowedIPs")
    if isinstance(aips, list) and aips:
        addr = ", ".join(str(x).strip() for x in aips if str(x).strip())
    elif isinstance(aips, str) and aips.strip():
        addr = aips.strip()
    elif cl_obj.get("wgIp"):
        addr = str(cl_obj.get("wgIp")).strip()
    else:
        addr = f"10.0.0.{peer_idx + 2}/32"
    if "/" not in addr:
        addr += "/32"
    mtu_raw = int(inb_set.get("mtu") or 0)
    base_mtu = mtu_raw if 1200 <= mtu_raw <= 1500 else 1280
    mtu = min(base_mtu, 1200) if eps and not eps[0].get("share") else min(base_mtu, 1280)
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    keepalive = int(cl_obj.get("keepAlive") or 12) or 12

    lines = [
        "[Interface]",
        f"PrivateKey = {priv or 'REPLACE_WITH_CLIENT_PRIVATE_KEY'}",
        f"Address = {addr}",
        "DNS = 1.1.1.1, 8.8.8.8",
        f"MTU = {mtu}",
    ]
    obf = inb_set.get("obfuscation") if isinstance(inb_set.get("obfuscation"), dict) else inb_set
    for k, lbl in (("jc", "Jc"), ("jmin", "Jmin"), ("jmax", "Jmax"), ("s1", "S1"), ("s2", "S2"), ("h1", "H1"), ("h2", "H2"), ("h3", "H3"), ("h4", "H4")):
        v = obf.get(k) if k in obf else obf.get(lbl)
        if v is not None and str(v).strip() not in ("", "0"):
            lines.append(f"{lbl} = {v}")
    lines += [
        "",
        "[Peer]",
        f"PublicKey = {srv_pub or 'REPLACE_WITH_SERVER_PUBLIC_KEY'}",
    ]
    if psk:
        lines.append(f"PresharedKey = {psk}")
    lines += [
        f"Endpoint = {host}:{port}",
        "AllowedIPs = 0.0.0.0/0",
        f"PersistentKeepalive = {keepalive}",
    ]
    return "\n".join(lines) + "\n"


XHTTP_CLIENT = ("downloadSettings", "headers", "noGRPCHeader", "scMaxEachPostBytes", "scMinPostsIntervalMs", "seqKey", "seqPlacement", "sessionIDKey", "sessionIDLength",
                "sessionIDPlacement", "sessionIDTable", "sessionKey", "sessionPlacement", "uplinkChunkSize", "uplinkDataKey", "uplinkDataPlacement", "uplinkHTTPMethod",
                "xPaddingBytes", "xPaddingHeader", "xPaddingKey", "xPaddingMethod", "xPaddingObfsMode", "xPaddingPlacement", "xmux")


def xhttp_extra(x):
    """What a client has to know of an XHTTP inbound besides path, host and mode, the way the panel writes it in its links."""
    e = {k: x[k] for k in XHTTP_CLIENT if x.get(k) not in (None, "", [], {}, 0, False)}
    e.update(safe_json_loads(x["extra"], {}) if isinstance(x.get("extra"), str) else x.get("extra") or {})
    return json.dumps(e, separators=(",", ":"), ensure_ascii=False) if e else ""


def build_client_uri(inb_row, cl_obj, host, peer_idx=0, ext_override=None):
    proto = str(inb_row["protocol"] or "vless").lower()
    port = int(inb_row["port"] or 0)
    remark = str(inb_row["remark"] or f"in-{port}")
    eps = [ext_override] if isinstance(ext_override, dict) else get_inbound_ext_proxies(inb_row)
    ext_force_tls = ""
    if eps:
        ep0 = eps[0]
        if str(ep0.get("dest") or "").strip():
            host = str(ep0.get("dest")).strip()
        if int(ep0.get("port") or 0) > 0:
            port = int(ep0.get("port"))
        if str(ep0.get("remark") or "").strip():
            remark = str(ep0.get("remark")).strip()
        ext_force_tls = str(ep0.get("forceTls") or "same").lower()
    email = str(cl_obj.get("email") or cl_obj.get("remark") or f"client-{peer_idx + 1}")
    tag_name = f"{remark}-{email}" if remark and remark.lower() not in email.lower() else email
    inb_set = safe_json_loads(inb_row["settings"], {})
    stream = safe_json_loads(inb_row["stream_settings"], {})
    net = str(stream.get("network") or "tcp").lower()
    sec = str(stream.get("security") or "none").lower()
    if ext_force_tls in ("tls", "none"):
        sec = ext_force_tls
    rs = stream.get("realitySettings") or {}
    rs_sub = rs.get("settings") or {}
    tls_s = stream.get("tlsSettings") or {}
    ws_s = stream.get("wsSettings") or {}
    grpc_s = stream.get("grpcSettings") or {}
    httpup_s = stream.get("httpupgradeSettings") or {}
    xhttp_s = stream.get("xhttpSettings") or stream.get("splithttpSettings") or {}
    th = (stream.get("tcpSettings") or {}).get("header") or {}
    tcp_http = None
    if str(th.get("type") or "") == "http":   # RAW with the look of HTTP: the client must send the same host and path
        rq = th.get("request") or {}
        hh = next((v for k, v in (rq.get("headers") or {}).items() if str(k).lower() == "host"), "")
        tcp_http = (str(hh[0] if isinstance(hh, list) and hh else hh or ""), str((rq.get("path") or ["/"])[0]))

    if is_wireguard_proto(proto):
        priv = str(cl_obj.get("privateKey") or cl_obj.get("secretKey") or cl_obj.get("wgPrivateKey") or cl_obj.get("password") or "").strip()
        srv_pub = str(inb_set.get("publicKey") or inb_set.get("pubKey") or "").strip()
        if not srv_pub and inb_set.get("secretKey"):
            srv_pub = curve25519_public_key(str(inb_set.get("secretKey")))
        aips = cl_obj.get("allowedIPs")
        addr = ",".join(str(x) for x in aips) if isinstance(aips, list) and aips else (str(aips) if isinstance(aips, str) and aips else f"10.0.0.{peer_idx + 2}/32")
        mtu = int(inb_set.get("mtu") or 1280) or 1280
        params = [("address", addr), ("publickey", srv_pub), ("mtu", str(mtu))]
        psk = str(cl_obj.get("preSharedKey") or cl_obj.get("presharedKey") or "").strip()
        if psk:
            params.append(("presharedkey", psk))
        obf = inb_set.get("obfuscation") if isinstance(inb_set.get("obfuscation"), dict) else inb_set
        for k in ("jc", "jmin", "jmax", "s1", "s2", "h1", "h2", "h3", "h4"):
            v = obf.get(k) or obf.get(k.capitalize())
            if v is not None and str(v).strip() not in ("", "0"):
                params.append((k, str(v)))
        scheme = "amneziawg" if proto in ("amneziawg", "awg") else "wireguard"
        return f"{scheme}://{urllib.parse.quote(priv, safe='')}@{host}:{port}?{urllib.parse.urlencode(params)}#{urllib.parse.quote(tag_name)}"

    if proto in ("hysteria2", "hysteria", "hy2"):
        pw = str(cl_obj.get("auth") or cl_obj.get("password") or cl_obj.get("id") or "")
        sni = str(tls_s.get("serverName") or inb_set.get("sni") or "")
        params = [("security", "tls")]
        if tls_s.get("alpn"):
            params.append(("alpn", ",".join(tls_s["alpn"])))
        if sni:
            params.append(("sni", sni))
        salt = next((m for m in ((stream.get("finalmask") or {}).get("udp") or []) if isinstance(m, dict) and m.get("type") == "salamander"), None)
        if salt:
            params += [("obfs", "salamander"), ("obfs-password", str((salt.get("settings") or {}).get("password") or ""))]
        if (tls_s.get("settings") or {}).get("allowInsecure"):
            params.append(("insecure", "1"))
        obfs = inb_set.get("obfs") or {}
        if isinstance(obfs, dict) and obfs.get("type"):
            params.append(("obfs", str(obfs.get("type"))))
            if obfs.get("password"):
                params.append(("obfs-password", str(obfs.get("password"))))
        q = ("?" + urllib.parse.urlencode(params)) if params else ""
        return f"hysteria2://{urllib.parse.quote(pw, safe='')}@{host}:{port}{q}#{urllib.parse.quote(tag_name)}"

    if proto == "tuic":
        uid = str(cl_obj.get("id") or cl_obj.get("uuid") or "")
        pw = str(cl_obj.get("password") or "")
        sni = str(tls_s.get("serverName") or "")
        params = [("congestion_control", str(inb_set.get("congestionControl") or inb_set.get("congestion_control") or "bbr")), ("alpn", ",".join(tls_s.get("alpn") or ["h3"])), ("udp_relay_mode", "native")]
        if sni:
            params.append(("sni", sni))
        return f"tuic://{urllib.parse.quote(uid, safe='')}:{urllib.parse.quote(pw, safe='')}@{host}:{port}?{urllib.parse.urlencode(params)}#{urllib.parse.quote(tag_name)}"

    if proto in ("socks", "socks5", "http"):
        user = str(cl_obj.get("user") or cl_obj.get("email") or "")
        pw = str(cl_obj.get("pass") or cl_obj.get("password") or "")
        if proto == "http":
            auth = f"{urllib.parse.quote(user)}:{urllib.parse.quote(pw)}@" if user else ""
            return f"http://{auth}{host}:{port}#{urllib.parse.quote(tag_name)}"
        cred_b64 = base64.b64encode(f"{user}:{pw}".encode("utf-8")).decode("ascii") if user else ""
        auth = f"{cred_b64}@" if cred_b64 else ""
        return f"socks://{auth}{host}:{port}#{urllib.parse.quote(tag_name)}"

    if proto == "vmess":
        vm = {
            "v": "2", "ps": tag_name, "add": host, "port": str(port),
            "id": str(cl_obj.get("id") or ""), "aid": "0", "scy": str(cl_obj.get("security") or "auto"),
            "net": net, "type": "none", "host": "", "path": "",
            "tls": "tls" if sec == "tls" else "", "sni": str(tls_s.get("serverName") or ""),
        }
        if net == "ws":
            vm.update(host=str((ws_s.get("headers") or {}).get("Host") or ws_s.get("host") or ""), path=str(ws_s.get("path") or "/"))
        elif net == "grpc":
            vm.update(path=str(grpc_s.get("serviceName") or ""), authority=str(grpc_s.get("authority") or ""), type="multi" if grpc_s.get("multiMode") else "gun")
        elif net == "httpupgrade":
            vm.update(host=str(httpup_s.get("host") or ""), path=str(httpup_s.get("path") or "/"))
        elif net in ("xhttp", "splithttp"):
            vm.update(host=str(xhttp_s.get("host") or ""), path=str(xhttp_s.get("path") or "/"), type=str(xhttp_s.get("mode") or "auto"), mode=str(xhttp_s.get("mode") or "auto"))
            vm.update(safe_json_loads(xhttp_extra(xhttp_s), {}))
        elif net == "tcp" and tcp_http:
            vm.update(type="http", host=tcp_http[0], path=tcp_http[1])
        if sec == "tls":
            vm.update(alpn=",".join(tls_s.get("alpn") or []), fp=str((tls_s.get("settings") or {}).get("fingerprint") or ""))
        return "vmess://" + base64.b64encode(json.dumps(vm, separators=(",", ":")).encode("utf-8")).decode("ascii")

    if proto == "shadowsocks":
        method = str(inb_set.get("method") or "2022-blake3-aes-128-gcm")
        srv_pw = str(inb_set.get("password") or "")
        cl_pw = str(cl_obj.get("password") or "")
        cred = f"{method}:{srv_pw}:{cl_pw}" if (srv_pw and "2022" in method) else f"{method}:{cl_pw or srv_pw}"
        # the keys of Shadowsocks 2022 are written plainly (SIP022), older ciphers as base64
        user = ":".join(urllib.parse.quote(x, safe="") for x in cred.split(":")) if cred.startswith("2022-") else base64.b64encode(cred.encode("utf-8")).decode("ascii")
        return f"ss://{user}@{host}:{port}#{urllib.parse.quote(tag_name)}"

    user_key = str(cl_obj.get("password") if proto == "trojan" else cl_obj.get("id") or "")
    params = [("type", net)]
    if proto == "vless":
        params.append(("encryption", str(inb_set.get("encryption") or "none")))
    params.append(("security", sec))
    if sec == "reality":
        pbk = str(rs_sub.get("publicKey") or rs.get("publicKey") or "")
        fp = str(rs_sub.get("fingerprint") or rs.get("fingerprint") or "chrome")
        snis = rs.get("serverNames") or []
        sni_val = str(snis[0] if isinstance(snis, list) and snis else rs.get("serverName") or "")
        sids = rs.get("shortIds") or []
        sid_val = str(sids[0] if isinstance(sids, list) and sids else rs.get("shortId") or "")
        spx = str(rs_sub.get("spiderX") or rs.get("spiderX") or "/")
        if pbk: params.append(("pbk", pbk))
        if fp: params.append(("fp", fp))
        if sni_val: params.append(("sni", sni_val))
        if sid_val: params.append(("sid", sid_val))
        if spx: params.append(("spx", spx))
        if rs_sub.get("mldsa65Verify"): params.append(("pqv", str(rs_sub["mldsa65Verify"])))
    elif sec == "tls":
        sni_val = str(tls_s.get("serverName") or "")
        if sni_val: params.append(("sni", sni_val))
        fp = str((tls_s.get("settings") or {}).get("fingerprint") or "")
        if fp: params.append(("fp", fp))
        if tls_s.get("alpn"): params.append(("alpn", ",".join(tls_s["alpn"])))

    if net == "ws":
        if ws_s.get("path"): params.append(("path", str(ws_s.get("path"))))
        wh = str((ws_s.get("headers") or {}).get("Host") or ws_s.get("host") or "")
        if wh: params.append(("host", wh))
    elif net == "grpc":
        params += [("serviceName", str(grpc_s.get("serviceName") or "")), ("authority", str(grpc_s.get("authority") or ""))]
        if grpc_s.get("multiMode"): params.append(("mode", "multi"))
    elif net == "tcp" and tcp_http:
        params += [("headerType", "http"), ("path", tcp_http[1]), ("host", tcp_http[0])]
    elif net == "httpupgrade":
        if httpup_s.get("path"): params.append(("path", str(httpup_s.get("path"))))
        if httpup_s.get("host"): params.append(("host", str(httpup_s.get("host"))))
    elif net in ("xhttp", "splithttp"):
        if xhttp_s.get("path"): params.append(("path", str(xhttp_s.get("path"))))
        if xhttp_s.get("host"): params.append(("host", str(xhttp_s.get("host"))))
        params.append(("mode", str(xhttp_s.get("mode") or "auto")))
        if xhttp_extra(xhttp_s): params.append(("extra", xhttp_extra(xhttp_s)))

    flow = str(cl_obj.get("flow") or "")
    if proto == "vless" and flow:
        params.append(("flow", flow))
    return f"{proto}://{urllib.parse.quote(user_key, safe='')}@{host}:{port}?{urllib.parse.urlencode(params)}#{urllib.parse.quote(tag_name)}"

def trigger_xray_live_reload():
    if os.environ.get("OP_RESELLER_NO_RELOAD") == "1":
        return
    try:   # only the Xray of the panel, the panel starts it again with the new settings
        subprocess.run(["pkill", "-TERM", "-f", r"xray[^ ]* .*bin/config[.]json"], capture_output=True, timeout=5)
    except Exception:
        pass


# ---- the panel's own API: what is changed there reaches the running Xray at once, nobody else loses the connection ----
PANEL_KEY_FILE = os.path.join(STATE_DIR, ".reseller_panel_key")
PANEL_KEY_NAME = "Over-Panel resellers"


def _panel_key(new=False):
    if not new:
        try:
            with open(PANEL_KEY_FILE, encoding="ascii") as f:
                k = f.read().strip()
            if k:
                return k
        except OSError:
            pass
    k = secrets.token_urlsafe(40)
    conn = connect_panel_db()
    if not conn:
        return ""
    try:
        if not _table_exists(conn, "api_tokens"):
            return ""
        with conn:
            conn.execute("DELETE FROM api_tokens WHERE name = ?", (PANEL_KEY_NAME,))
            conn.execute("INSERT INTO api_tokens (name, token, enabled, created_at, scope, expires_at) VALUES (?, ?, 1, ?, 'admin', 0)",
                         (PANEL_KEY_NAME, hashlib.sha256(k.encode()).hexdigest(), int(time.time())))
    except sqlite3.Error:
        return ""
    finally:
        conn.close()
    fd = os.open(PANEL_KEY_FILE + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as f:
        f.write(k)
    os.replace(PANEL_KEY_FILE + ".tmp", PANEL_KEY_FILE)
    return k


def panel_api(pconn, path, body):
    """Answer of the panel, or None when it cannot be reached this way (the caller then writes to the database itself)."""
    if os.environ.get("OP_RESELLER_NO_RELOAD") == "1" or os.environ.get("OP_PANEL_DB"):
        return None
    s = get_panel_settings(pconn)
    tls = bool(s.get("webCertFile", "").strip() and s.get("webKeyFile", "").strip())
    listen = s.get("webListen", "").strip()
    host = "127.0.0.1" if listen in ("", "0.0.0.0", "::") else f"[{listen}]" if ":" in listen else listen
    url = f"{'https' if tls else 'http'}://{host}:{s.get('webPort') or 2053}{(s.get('webBasePath') or '/').rstrip('/')}/panel/api/{path}"
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx))
    for attempt in (0, 1):
        try:
            key = _panel_key(new=attempt > 0)
            if not key:
                return None
            h = {"Authorization": "Bearer " + key, "Content-Type": "application/json", "Accept": "application/json", "X-Requested-With": "XMLHttpRequest"}
            if s.get("webDomain", "").strip():
                h["Host"] = s["webDomain"].strip()
            data = None if body is None else json.dumps(body).encode()
            with opener.open(urllib.request.Request(url, data=data, headers=h, method="GET" if data is None else "POST"), timeout=25) as x:
                a = json.loads(x.read().decode("utf-8", "replace"))
                return a if isinstance(a, dict) and "success" in a else None
        except urllib.error.HTTPError as e:
            if e.code not in (401, 403, 404):
                return None
        except (OSError, ValueError):
            return None
    return None


def panel_msg(a):
    """Its error in few words: «…(text)» → text."""
    m = str((a or {}).get("msg") or "").strip()
    x = re.search(r"\((.+)\)\s*$", m, re.S)
    return (x.group(1) if x else m).strip()[:200] or "The panel refused the change."


def live_client(cl):
    """A client of an inbound's settings → the body of the panel's client API. What is not named stays as it is."""
    keep = ("id", "password", "auth", "email", "enable", "totalGB", "expiryTime", "limitIp", "limitHwid", "subId", "tgId", "reset", "trafficReset", "comment", "flow", "security")
    o = {k: cl[k] for k in keep if cl.get(k) is not None}
    g = cl.get("groupName", cl.get("group"))
    if g is not None:
        o["group"] = str(g)
    return o


def inbound_flow(inb_row, settings=None):
    """Vision on a REALITY inbound: a new client gets the flow the others have."""
    st = safe_json_loads(inb_row["stream_settings"], {})
    if str(inb_row["protocol"] or "").lower() != "vless" or str(st.get("network") or "tcp").lower() != "tcp" or str(st.get("security") or "").lower() != "reality":
        return ""
    so = settings if settings is not None else safe_json_loads(inb_row["settings"], {})
    return next((str(c["flow"]) for c in (so.get("clients") or []) if isinstance(c, dict) and c.get("flow")), "")


def live_create(pconn, specs, ids, tpl):
    """Create clients through the panel. None: not possible this way. {"error": …} or {"ok": True}."""
    rows = [pconn.execute("SELECT id, protocol, settings, stream_settings FROM inbounds WHERE id = ?", (i,)).fetchone() for i in ids]
    if any(x is None for x in rows):
        return {"error": "Inbound not found"}
    so = [safe_json_loads(x["settings"], {}) for x in rows]
    flow = next((f for f in (inbound_flow(x, s) for x, s in zip(rows, so)) if f), "")
    made = []
    for em, uid, sid, pw, auth in specs:
        cl = live_client(dict(tpl, email=em, id=uid, subId=sid, password=shared_password(so, pw), auth=auth))
        if flow:
            cl["flow"] = flow
        a = panel_api(pconn, "clients/add", {"client": cl, "inboundIds": ids})
        if a is None and not made:
            return None
        if not a or not a.get("success"):
            if made:
                panel_api(pconn, "clients/bulkDel", {"emails": made, "keepTraffic": False})
            return {"error": panel_msg(a)}
        made.append(em)
    return {"ok": True}


def live_update(pconn, email, cl, cur_ids=None, want_ids=None):
    """None: not possible this way. "" when done, otherwise the error."""
    a = panel_api(pconn, "clients/update/" + urllib.parse.quote(email, safe=""), live_client(cl))
    if a is None:
        return None
    if not a.get("success"):
        return panel_msg(a)
    if want_ids is not None:
        for act, ids in (("attach", [i for i in want_ids if i not in cur_ids]), ("detach", [i for i in cur_ids if i not in want_ids])):
            if ids:
                a = panel_api(pconn, f"clients/{urllib.parse.quote(email, safe='')}/{act}", {"inboundIds": ids})
                if not a or not a.get("success"):
                    return panel_msg(a)
    return ""


def live_links(pconn, email, host):
    """The links the panel itself gives for a client, with the address the reseller uses. [] when it cannot be asked."""
    a = panel_api(pconn, "clients/links/" + urllib.parse.quote(email, safe=""), None)
    out = []
    own = {}
    for r in pconn.execute("SELECT port, stream_settings FROM inbounds").fetchall():
        own[int(r["port"] or 0)] = bool((safe_json_loads(r["stream_settings"], {}) or {}).get("externalProxy"))
    for u in (a or {}).get("obj") or []:
        if not isinstance(u, str) or not u:
            continue
        if u.startswith("vmess://"):
            try:
                v = json.loads(base64.b64decode(u[8:]))
            except ValueError:
                continue
            if own.get(int(v.get("port") or 0)) is False:
                v["add"] = host.strip("[]")
            u = "vmess://" + base64.b64encode(json.dumps(v, ensure_ascii=False).encode()).decode()
        else:
            m = re.search(r"@(\[[^\]]+\]|[^:/?#@]+):(\d+)", u)
            if m and own.get(int(m.group(2))) is False:
                u = u[:m.start(1)] + host + u[m.end(1):]
        out.append(u)
    return out


def live_emails(pconn, act, emails):
    """bulkEnable / bulkDisable / bulkDel / resetTraffic. True when the panel did it."""
    if not emails:
        return False
    if act == "resetTraffic":
        a = panel_api(pconn, "clients/resetTraffic/" + urllib.parse.quote(emails[0], safe=""), {})
    else:
        a = panel_api(pconn, "clients/" + act, dict({"emails": list(emails)}, **({"keepTraffic": False} if act == "bulkDel" else {})))
    return bool(a and a.get("success"))


def shared_password(settings_list, wanted):
    """A client has one password for all its inbounds. Shadowsocks 2022 wants a key of a fixed length, any other protocol takes it too."""
    need = 0
    for so in settings_list:
        m = str((so or {}).get("method") or "")
        if m.startswith("2022-blake3-"):
            need = need or (16 if "aes-128" in m else 32)
    if not need:
        return wanted
    try:
        if len(base64.b64decode(str(wanted or ""), validate=True)) == need:
            return wanted
    except ValueError:
        pass
    return base64.b64encode(os.urandom(need)).decode("ascii")


def fetch_panel_inbounds(pconn):
    if not pconn:
        return []
    rows = pconn.execute("SELECT id, port, protocol, remark, enable, settings, stream_settings, tag FROM inbounds ORDER BY id ASC").fetchall()
    out = []
    for r in rows:
        st = safe_json_loads(r["stream_settings"], {})
        set_obj = safe_json_loads(r["settings"], {})
        clients = set_obj.get("clients") if isinstance(set_obj.get("clients"), list) else []
        out.append({
            "id": int(r["id"]), "port": int(r["port"]), "protocol": str(r["protocol"] or "vless").upper(),
            "remark": str(r["remark"] or f"Inbound #{r['id']}"), "enable": bool(r["enable"]),
            "network": str(st.get("network") or "tcp").upper(), "security": str(st.get("security") or "none").upper(),
            "clientCount": len(clients), "tag": str(r["tag"] or ""),
        })
    return out


def _is_client_online(last_online_val, now_sec):
    try:
        v = int(last_online_val or 0)
    except (ValueError, TypeError):
        return False
    if v <= 0:
        return False
    ts_sec = (v // 1000) if v > 10**12 else v
    return (now_sec - ts_sec) <= ONLINE_WINDOW_SEC


def limited_clients():
    """{client: until} of those that are limited now because of too many devices (written by overpanel-sessions.py)."""
    try:
        con = sqlite3.connect("file:/etc/over-panel/sessions.db?mode=ro", uri=True, timeout=2)
    except sqlite3.Error:
        return {}
    try:
        return {str(m).lower(): int(e) for m, e in con.execute("SELECT email, MAX(e) FROM ban WHERE e > ? GROUP BY email", (int(time.time()),))}
    except sqlite3.Error:
        return {}
    finally:
        con.close()


def compute_reseller_metrics(rconn, pconn, res_row):
    rid = int(res_row["id"])
    rc_rows = rconn.execute(
        "SELECT id, inbound_id, client_email, client_uuid, sub_id, allocated_bytes, created_at FROM reseller_clients WHERE reseller_id = ? ORDER BY id DESC",
        (rid,),
    ).fetchall()

    ct_map, inb_map, client_cfg_map, extra = {}, {}, {}, {}
    if pconn:
        try:
            ct_cols = {r[1] for r in pconn.execute("PRAGMA table_info(client_traffics)").fetchall()}
            lo_sel = "last_online" if "last_online" in ct_cols else "0 as last_online"
            for tr in pconn.execute(f"SELECT inbound_id, email, enable, up, down, total, expiry_time, {lo_sel} FROM client_traffics").fetchall():
                ct_map[str(tr["email"])] = dict(tr)
        except Exception:
            pass
        email_inb_ids = {}
        try:
            for x in pconn.execute("SELECT email, limit_hwid, group_name FROM clients").fetchall():
                extra[str(x["email"])] = (int(x["limit_hwid"] or 0), str(x["group_name"] or ""))
        except sqlite3.Error:
            pass
        try:
            for ir in pconn.execute("SELECT id, port, protocol, remark, enable, settings, stream_settings, tag FROM inbounds").fetchall():
                inb_map[int(ir["id"])] = ir
                for cl in (safe_json_loads(ir["settings"], {}).get("clients") or []):
                    em = str(cl.get("email") or "")
                    if em:
                        client_cfg_map[(int(ir["id"]), em)] = cl
                        email_inb_ids.setdefault(em, []).append(int(ir["id"]))
        except Exception:
            pass

    now_sec = int(time.time())
    now_ms = now_sec * 1000
    live_up = live_down = live_used = allocated_active = active_clients = online_clients = expired_or_full = disabled_clients = 0
    detailed_clients = []

    for rc in rc_rows:
        em = str(rc["client_email"])
        inb_id = int(rc["inbound_id"])
        inb = inb_map.get(inb_id)
        cl_cfg = client_cfg_map.get((inb_id, em))
        if inb is None or cl_cfg is None:
            continue
        ct = ct_map.get(em) or {}
        up_b, down_b = int(ct.get("up") or 0), int(ct.get("down") or 0)
        used_b = up_b + down_b
        total_b = int(cl_cfg.get("totalGB") or ct.get("total") or 0)
        exp_ms = int(cl_cfg.get("expiryTime") or ct.get("expiry_time") or 0)
        en = bool(cl_cfg.get("enable", True)) and (ct.get("enable", 1) != 0)
        limit_ip = int(cl_cfg.get("limitIp") or 0)
        last_on = int(ct.get("last_online") or 0)
        is_exp = (exp_ms > 0 and exp_ms <= now_ms)
        is_full = (total_b > 0 and used_b >= total_b)
        is_online = en and (not is_exp) and (not is_full) and _is_client_online(last_on, now_sec)

        live_up += up_b
        live_down += down_b
        live_used += used_b
        allocated_active += max(0, total_b)
        if not en:
            disabled_clients += 1
        elif is_exp or is_full:
            expired_or_full += 1
        else:
            active_clients += 1
            if is_online:
                online_clients += 1

        _st = safe_json_loads(inb["stream_settings"], {})
        attached_ids = email_inb_ids.get(em) or [inb_id]
        detailed_clients.append({
            "email": em, "inboundId": inb_id, "inboundIds": attached_ids, "inboundCount": len(attached_ids),
            "inboundRemark": str(inb["remark"] or f"Inbound #{inb_id}"),
            "port": int(inb["port"] or 0), "protocol": str(inb["protocol"] or "vless").upper(),
            "network": str(_st.get("network") or "tcp").upper(),
            "security": str(_st.get("security") or "none").upper(),
            "uuid": str(cl_cfg.get("id") or cl_cfg.get("password") or rc["client_uuid"] or ""),
            "subId": str(cl_cfg.get("subId") or rc["sub_id"] or ""),
            "enable": en, "online": is_online, "isExpired": is_exp, "isDepleted": is_full, "lastOnline": last_on,
            "up": up_b, "down": down_b, "used": used_b, "total": total_b, "expiryTime": exp_ms,
            "limitIp": limit_ip, "limitHwid": int(cl_cfg.get("limitHwid") or extra.get(em, (0, ""))[0]),
            "groupName": str(cl_cfg.get("groupName") or cl_cfg.get("group") or extra.get(em, (0, ""))[1]), "trafficReset": str(cl_cfg.get("trafficReset") or "never"),
            "reset": int(cl_cfg.get("reset") or 0),
            "comment": str(cl_cfg.get("comment") or ""), "createdAt": int(rc["created_at"] or 0),
            "_inbRow": inb, "_clCfg": cl_cfg,
        })

    held = limited_clients()
    for c in detailed_clients:
        c["limitedUntil"] = held.get(c["email"].lower(), 0)
    archived = int(res_row["archived_used_bytes"] or 0)
    total_used = live_used + archived
    quota_bytes = int(res_row["total_quota_bytes"] or 0)
    quota_mode = str(res_row["quota_mode"] or "usage")
    effective_consumed = (allocated_active + archived) if quota_mode == "allocated" else total_used
    remaining_bytes = max(0, quota_bytes - effective_consumed) if quota_bytes > 0 else -1
    exp_time = int(res_row["expiry_time"] or 0)

    return {
        "liveUpBytes": live_up, "liveDownBytes": live_down, "liveUsedBytes": live_used, "archivedUsedBytes": archived, "totalUsedBytes": total_used,
        "allocatedBytes": allocated_active, "quotaBytes": quota_bytes, "quotaMode": quota_mode,
        "effectiveConsumedBytes": effective_consumed, "remainingBytes": remaining_bytes,
        "clientCount": len(detailed_clients), "activeClientCount": active_clients,
        "onlineClientCount": online_clients, "expiredOrFullClientCount": expired_or_full,
        "disabledClientCount": disabled_clients,
        "isExpired": (exp_time > 0 and now_ms >= exp_time),
        "isQuotaExceeded": (quota_bytes > 0 and effective_consumed >= quota_bytes),
        "clients": detailed_clients,
    }


def set_reseller_clients_enabled(rconn, pconn, reseller_id, enable_flag):
    if not pconn:
        return 0
    rows = rconn.execute("SELECT inbound_id, client_email FROM reseller_clients WHERE reseller_id = ?", (int(reseller_id),)).fetchall()
    if not rows:
        return 0
    by_inb = {}
    for r in rows:
        by_inb.setdefault(int(r["inbound_id"]), set()).add(str(r["client_email"]))
    changed = 0
    differ = set()
    for inb_id, emails in by_inb.items():
        ir = pconn.execute("SELECT settings FROM inbounds WHERE id = ?", (inb_id,)).fetchone()
        for cl in (safe_json_loads(ir["settings"], {}).get("clients") or []) if ir else []:
            if str(cl.get("email") or "") in emails and bool(cl.get("enable", True)) != bool(enable_flag):
                differ.add(str(cl["email"]))
    if differ and live_emails(pconn, "bulkEnable" if enable_flag else "bulkDisable", sorted(differ)):
        return len(differ)
    pconn.execute("BEGIN IMMEDIATE")
    try:
        for inb_id, emails in by_inb.items():
            ir = pconn.execute("SELECT settings FROM inbounds WHERE id = ?", (inb_id,)).fetchone()
            if not ir: continue
            so = safe_json_loads(ir["settings"], {})
            clients = so.get("clients")
            if not isinstance(clients, list): continue
            mod = False
            for cl in clients:
                if str(cl.get("email") or "") in emails and bool(cl.get("enable", True)) != bool(enable_flag):
                    cl["enable"] = bool(enable_flag)
                    cl["updated_at"] = int(time.time() * 1000)
                    mod = True
                    changed += 1
            if mod:
                pconn.execute("UPDATE inbounds SET settings = ? WHERE id = ?", (json.dumps(so, indent=2, ensure_ascii=False), inb_id))
            for em in emails:
                pconn.execute("UPDATE client_traffics SET enable = ? WHERE inbound_id = ? AND email = ?", (1 if enable_flag else 0, inb_id, em))
                sync_v3_client_update_fields(pconn, em, enable=bool(enable_flag))
        pconn.commit()
    except Exception:
        pconn.rollback()
        raise
    if changed > 0:
        trigger_xray_live_reload()
    return changed



def record_reseller_telemetry(rconn, reseller_id, metrics, min_interval=12):
    now = int(time.time())
    try:
        last = rconn.execute(
            "SELECT ts FROM reseller_telemetry WHERE reseller_id = ? ORDER BY ts DESC LIMIT 1",
            (int(reseller_id),),
        ).fetchone()
        if last and (now - int(last["ts"] or 0)) < min_interval:
            return
        rconn.execute(
            """INSERT INTO reseller_telemetry
               (reseller_id, ts, total_used_bytes, live_up_bytes, live_down_bytes, online_count, client_count)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                int(reseller_id),
                now,
                int(metrics.get("totalUsedBytes") or 0),
                int(metrics.get("liveUpBytes") or 0),
                int(metrics.get("liveDownBytes") or 0),
                int(metrics.get("onlineClientCount") or 0),
                int(metrics.get("clientCount") or 0),
            ),
        )
        rconn.execute(
            """DELETE FROM reseller_telemetry
               WHERE reseller_id = ? AND id NOT IN (
                 SELECT id FROM reseller_telemetry WHERE reseller_id = ? ORDER BY ts DESC LIMIT 72
               )""",
            (int(reseller_id), int(reseller_id)),
        )
        rconn.commit()
    except Exception:
        pass


def build_dashboard_analytics(rconn, reseller_id, metrics, allowed_inb, clients_out):
    now = int(time.time())
    rows = rconn.execute(
        "SELECT ts, total_used_bytes, live_up_bytes, live_down_bytes, online_count, client_count "
        "FROM reseller_telemetry WHERE reseller_id = ? ORDER BY ts ASC LIMIT 48",
        (int(reseller_id),),
    ).fetchall()

    series = []
    prev = None
    for row in rows:
        ts = int(row["ts"] or 0)
        used = int(row["total_used_bytes"] or 0)
        up = int(row["live_up_bytes"] or 0)
        down = int(row["live_down_bytes"] or 0)
        online = int(row["online_count"] or 0)
        cl_cnt = int(row["client_count"] or 0)
        rate_bps = 0
        up_bps = 0
        down_bps = 0
        if prev is not None:
            dt = max(1, ts - prev["ts"])
            if dt <= 3600:
                rate_bps = max(0, int((used - prev["used"]) / dt))
                up_bps = max(0, int((up - prev["up"]) / dt))
                down_bps = max(0, int((down - prev["down"]) / dt))
        pt = {
            "ts": ts,
            "used": used,
            "up": up,
            "down": down,
            "rateBps": rate_bps,
            "upBps": up_bps,
            "downBps": down_bps,
            "online": online,
            "clients": cl_cnt,
        }
        series.append(pt)
        prev = pt

    # Ensure at least 2 points for smooth canvas rendering even on brand-new reseller accounts
    if not series:
        cur_used = int(metrics.get("totalUsedBytes") or 0)
        cur_up = int(metrics.get("liveUpBytes") or 0)
        cur_down = int(metrics.get("liveDownBytes") or 0)
        cur_on = int(metrics.get("onlineClientCount") or 0)
        cur_cl = int(metrics.get("clientCount") or 0)
        series = [
            {"ts": now - 60, "used": cur_used, "up": cur_up, "down": cur_down, "rateBps": 0, "upBps": 0, "downBps": 0, "online": cur_on, "clients": cur_cl},
            {"ts": now, "used": cur_used, "up": cur_up, "down": cur_down, "rateBps": 0, "upBps": 0, "downBps": 0, "online": cur_on, "clients": cur_cl},
        ]
    elif len(series) == 1:
        p0 = dict(series[0])
        p0["ts"] = max(0, p0["ts"] - 60)
        series.insert(0, p0)

    # 7-day new clients bar chart (UTC day buckets)
    day_sec = 86400
    today_start = now - (now % day_sec)
    day_starts = [today_start - (6 - i) * day_sec for i in range(7)]
    day_counts = {ds: 0 for ds in day_starts}
    for rc in rconn.execute(
        "SELECT created_at FROM reseller_clients WHERE reseller_id = ? AND created_at >= ?",
        (int(reseller_id), day_starts[0]),
    ).fetchall():
        ca = int(rc["created_at"] or 0)
        b = ca - (ca % day_sec)
        if b in day_counts:
            day_counts[b] += 1
    daily_creations = [{"ts": ds, "count": day_counts[ds]} for ds in day_starts]

    # Inbound breakdown
    inb_stats = {}
    for inb in allowed_inb:
        inb_stats[int(inb["id"])] = {
            "id": int(inb["id"]),
            "remark": str(inb["remark"]),
            "protocol": str(inb["protocol"]),
            "port": int(inb["port"]),
            "clients": 0,
            "online": 0,
            "usedBytes": 0,
        }
    for c in clients_out:
        iid = int(c.get("inboundId") or 0)
        if iid not in inb_stats:
            inb_stats[iid] = {
                "id": iid,
                "remark": str(c.get("inboundRemark") or f"#{iid}"),
                "protocol": str(c.get("protocol") or "VLESS"),
                "port": int(c.get("port") or 0),
                "clients": 0,
                "online": 0,
                "usedBytes": 0,
            }
        inb_stats[iid]["clients"] += 1
        if c.get("online"):
            inb_stats[iid]["online"] += 1
        inb_stats[iid]["usedBytes"] += int(c.get("used") or 0)
    inbound_breakdown = sorted(inb_stats.values(), key=lambda x: (-x["usedBytes"], -x["clients"], x["id"]))

    # Top 6 consumers
    top_clients = sorted(clients_out, key=lambda c: (-int(c.get("used") or 0), -int(c.get("createdAt") or 0)))[:6]
    top_compact = [
        {
            "email": c["email"],
            "protocol": c["protocol"],
            "port": c["port"],
            "inboundRemark": c["inboundRemark"],
            "used": c["used"],
            "total": c["total"],
            "up": c["up"],
            "down": c["down"],
            "online": c["online"],
            "enable": c["enable"],
            "isExpired": c["isExpired"],
            "isDepleted": c["isDepleted"],
        }
        for c in top_clients
    ]

    # Recent logs for this reseller
    recent_logs = [
        {
            "action": str(r["action"] or ""),
            "detail": str(r["detail"] or ""),
            "createdAt": int(r["created_at"] or 0),
        }
        for r in rconn.execute(
            "SELECT action, detail, created_at FROM reseller_logs WHERE reseller_id = ? ORDER BY id DESC LIMIT 10",
            (int(reseller_id),),
        ).fetchall()
    ]

    latest = series[-1]
    peak_rate = max((p["rateBps"] for p in series), default=0)
    avg_rate = int(sum(p["rateBps"] for p in series) / max(1, len(series)))
    peak_online = max((p["online"] for p in series), default=0)
    avg_online = round(sum(p["online"] for p in series) / max(1, len(series)), 1)
    return {
        "liveRateBps": latest["rateBps"],
        "liveUpBps": latest["upBps"],
        "liveDownBps": latest["downBps"],
        "peakRateBps": peak_rate,
        "avgRateBps": avg_rate,
        "peakOnline": peak_online,
        "avgOnline": avg_online,
        "series": series,
        "dailyCreations": daily_creations,
        "inboundBreakdown": inbound_breakdown,
        "topClients": top_compact,
        "recentLogs": recent_logs,
        "serverTime": now,
    }


def enforce_all_resellers(rconn, pconn):
    if not pconn:
        return {"checked": 0, "suspendedClients": 0}
    resellers = rconn.execute("SELECT * FROM resellers").fetchall()
    suspended_total = 0
    for r in resellers:
        m = compute_reseller_metrics(rconn, pconn, r)
        record_reseller_telemetry(rconn, int(r["id"]), m, min_interval=90)
        if not int(r["auto_suspend"] or 0): continue
        if ((not bool(r["active"])) or m["isExpired"] or m["isQuotaExceeded"]) and m["activeClientCount"] > 0:
            n = set_reseller_clients_enabled(rconn, pconn, int(r["id"]), False)
            suspended_total += n
            if n > 0:
                reason = "disabled" if not r["active"] else ("expired" if m["isExpired"] else "quota_exceeded")
                add_log(rconn, int(r["id"]), "system", "auto_suspend", f"Disabled {n} client(s): {reason}")
                rconn.commit()
    return {"checked": len(resellers), "suspendedClients": suspended_total}


def format_reseller_public(r_row, metrics):
    allowed = safe_json_loads(r_row["allowed_inbounds"], [])
    branding = sanitize_sub_branding(safe_json_loads(r_row["sub_branding"], {}), r_row)
    return {
        "id": int(r_row["id"]), "username": str(r_row["username"]), "slug": str(r_row["slug"] or ""),
        "displayName": str(r_row["display_name"] or r_row["username"]), "active": bool(r_row["active"]),
        "totalQuotaBytes": int(r_row["total_quota_bytes"] or 0),
        "totalQuotaGb": round(int(r_row["total_quota_bytes"] or 0) / GB_BYTES, 2),
        "usedBytes": metrics["totalUsedBytes"], "liveUsedBytes": metrics["liveUsedBytes"], "liveUpBytes": metrics.get("liveUpBytes", 0), "liveDownBytes": metrics.get("liveDownBytes", 0),
        "archivedUsedBytes": metrics["archivedUsedBytes"], "allocatedBytes": metrics["allocatedBytes"],
        "remainingBytes": metrics["remainingBytes"], "quotaMode": metrics["quotaMode"],
        "maxClients": int(r_row["max_clients"] or 0), "clientCount": metrics["clientCount"],
        "activeClientCount": metrics["activeClientCount"], "onlineClientCount": metrics["onlineClientCount"],
        "expiredOrFullClientCount": metrics["expiredOrFullClientCount"],
        "disabledClientCount": metrics["disabledClientCount"],
        "expiryTime": int(r_row["expiry_time"] or 0), "isExpired": metrics["isExpired"],
        "isQuotaExceeded": metrics["isQuotaExceeded"],
        "allowedInbounds": [int(x) for x in allowed if str(x).isdigit()],
        "autoSuspend": bool(r_row["auto_suspend"]), "note": str(r_row["note"] or ""),
        "telegram": str(r_row["telegram"] or ""), "totpEnabled": bool(r_row["totp_enabled"]),
        "subBranding": branding, "createdAt": int(r_row["created_at"] or 0),
        "api": {k: v for k, v in api_state(r_row).items() if k in ("allowed", "enabled", "lastAt")},
    }



def _table_exists(conn, tbl_name):
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tbl_name,)).fetchone())


def _table_schema(conn, tbl_name):
    return [
        {"name": r[1], "type": str(r[2] or "").upper(), "notnull": int(r[3] or 0), "dflt": r[4], "pk": int(r[5] or 0)}
        for r in conn.execute(f"PRAGMA table_info({tbl_name})").fetchall()
    ]


def _pick_ts_unit(conn, tbl_name, now_ms):
    try:
        r = conn.execute(f"SELECT created_at FROM {tbl_name} WHERE created_at IS NOT NULL AND created_at > 0 LIMIT 1").fetchone()
        if r and int(r[0]) < 10**11:
            return int(now_ms // 1000)
    except Exception:
        pass
    return int(now_ms)


def _fill_missing_notnull(schema, data, sample_row=None):
    for col in schema:
        cn = col["name"]
        if col["pk"] or cn in data:
            continue
        if col["notnull"] and col["dflt"] is None:
            if sample_row is not None and cn in sample_row.keys() and sample_row[cn] is not None:
                sv = sample_row[cn]
                if isinstance(sv, (int, float)):
                    data[cn] = 0
                elif isinstance(sv, str) and sv.strip() in ("[]", "{}"):
                    data[cn] = sv.strip()
                else:
                    data[cn] = ""
            else:
                t = col["type"]
                data[cn] = 0 if any(k in t for k in ("INT", "REAL", "NUM", "BOOL", "FLOAT", "DOUBLE")) else ""


def sync_v3_client_upsert(pconn, inbound_id, cl_obj, up_b=0, down_b=0):
    """Sync client into Over-Panel 3.11+ normalized tables: clients, client_inbounds, client_global_traffics."""
    email = str(cl_obj.get("email") or "").strip()
    if not email:
        return None
    now_ms = int(time.time() * 1000)
    client_row_id = None

    # 1) clients table
    if _table_exists(pconn, "clients"):
        schema = _table_schema(pconn, "clients")
        col_names = {c["name"] for c in schema}
        ts_val = _pick_ts_unit(pconn, "clients", now_ms)
        created_v = int(cl_obj.get("created_at") or now_ms)
        if ts_val < 10**11 and created_v > 10**11:
            created_v //= 1000
        updated_v = ts_val

        sample_row = pconn.execute("SELECT * FROM clients LIMIT 1").fetchone()
        existing = pconn.execute("SELECT id FROM clients WHERE lower(email) = lower(?)", (email,)).fetchone()

        cand = {
            "email": email,
            "sub_id": str(cl_obj.get("subId") or ""),
            "uuid": str(cl_obj.get("id") or ""),
            "password": str(cl_obj.get("password") or gen_rand_str(16)),
            "auth": str(cl_obj.get("auth") or gen_rand_str(16)),
            "flow": str(cl_obj.get("flow") or ""),
            "security": str(cl_obj.get("security") or "auto"),
            "limit_ip": int(cl_obj.get("limitIp") or 0),
            "limit_hwid": int(cl_obj.get("limitHwid") or 0),
            "total_gb": int(cl_obj.get("totalGB") or 0),
            "expiry_time": int(cl_obj.get("expiryTime") or 0),
            "enable": 1 if cl_obj.get("enable", True) else 0,
            "tg_id": int(cl_obj.get("tgId") or 0) if str(cl_obj.get("tgId") or "0").lstrip("-").isdigit() else 0,
            "group_name": str(cl_obj.get("groupName") or ""),
            "comment": str(cl_obj.get("comment") or ""),
            "reset": int(cl_obj.get("reset") or 0),
            "reset_day": int(cl_obj.get("resetDay") or 0),
            "reset_weekday": int(cl_obj.get("resetWeekday") or 0),
            "reset_max": int(cl_obj.get("resetMax") or 0),
            "traffic_reset": str(cl_obj.get("trafficReset") or "never"),
            "traffic_reset_day": int(cl_obj.get("trafficResetDay") or 1),
            "created_at": created_v,
            "updated_at": updated_v,
        }
        data = {k: v for k, v in cand.items() if k in col_names}
        if existing:
            client_row_id = int(existing["id"])
            upd_cols = [k for k in data if k not in ("email", "created_at")]
            if upd_cols:
                pconn.execute(
                    f"UPDATE clients SET {', '.join(f'{k} = ?' for k in upd_cols)} WHERE id = ?",
                    [data[k] for k in upd_cols] + [client_row_id],
                )
        else:
            _fill_missing_notnull(schema, data, sample_row)
            cols_ins = list(data.keys())
            cur = pconn.execute(
                f"INSERT INTO clients ({', '.join(cols_ins)}) VALUES ({', '.join('?' for _ in cols_ins)})",
                [data[k] for k in cols_ins],
            )
            client_row_id = int(cur.lastrowid)

    # 2) client_inbounds junction table
    if _table_exists(pconn, "client_inbounds") and inbound_id:
        schema = _table_schema(pconn, "client_inbounds")
        col_names = {c["name"] for c in schema}
        sample_row = pconn.execute("SELECT * FROM client_inbounds LIMIT 1").fetchone()
        exists_link = None
        if "client_id" in col_names and "inbound_id" in col_names and client_row_id is not None:
            exists_link = pconn.execute(
                "SELECT 1 FROM client_inbounds WHERE client_id = ? AND inbound_id = ?",
                (client_row_id, int(inbound_id)),
            ).fetchone()
        elif "email" in col_names and "inbound_id" in col_names:
            exists_link = pconn.execute(
                "SELECT 1 FROM client_inbounds WHERE lower(email) = lower(?) AND inbound_id = ?",
                (email, int(inbound_id)),
            ).fetchone()
        elif "client_email" in col_names and "inbound_id" in col_names:
            exists_link = pconn.execute(
                "SELECT 1 FROM client_inbounds WHERE lower(client_email) = lower(?) AND inbound_id = ?",
                (email, int(inbound_id)),
            ).fetchone()

        if not exists_link:
            ts_val = _pick_ts_unit(pconn, "client_inbounds", now_ms) if "created_at" in col_names else now_ms
            cand_ci = {
                "client_id": client_row_id,
                "inbound_id": int(inbound_id),
                "email": email,
                "client_email": email,
                "sub_id": str(cl_obj.get("subId") or ""),
                "enable": 1 if cl_obj.get("enable", True) else 0,
                "created_at": ts_val,
                "updated_at": ts_val,
            }
            ci_data = {k: v for k, v in cand_ci.items() if k in col_names and v is not None}
            _fill_missing_notnull(schema, ci_data, sample_row)
            cols_ci = list(ci_data.keys())
            if cols_ci:
                pconn.execute(
                    f"INSERT OR IGNORE INTO client_inbounds ({', '.join(cols_ci)}) VALUES ({', '.join('?' for _ in cols_ci)})",
                    [ci_data[k] for k in cols_ci],
                )

    # 3) client_global_traffics table (if used by panel)
    if _table_exists(pconn, "client_global_traffics"):
        schema = _table_schema(pconn, "client_global_traffics")
        col_names = {c["name"] for c in schema}
        sample_row = pconn.execute("SELECT * FROM client_global_traffics LIMIT 1").fetchone()
        ex_gt = None
        if "client_id" in col_names and client_row_id is not None:
            ex_gt = pconn.execute("SELECT rowid FROM client_global_traffics WHERE client_id = ?", (client_row_id,)).fetchone()
        elif "email" in col_names:
            ex_gt = pconn.execute("SELECT rowid FROM client_global_traffics WHERE lower(email) = lower(?)", (email,)).fetchone()
        if not ex_gt:
            cand_gt = {
                "client_id": client_row_id,
                "email": email,
                "enable": 1 if cl_obj.get("enable", True) else 0,
                "up": int(up_b or 0),
                "down": int(down_b or 0),
                "all_time": int(up_b or 0) + int(down_b or 0),
                "total": int(cl_obj.get("totalGB") or 0),
                "expiry_time": int(cl_obj.get("expiryTime") or 0),
                "reset": int(cl_obj.get("reset") or 0),
                "last_online": 0,
            }
            gt_data = {k: v for k, v in cand_gt.items() if k in col_names and v is not None}
            _fill_missing_notnull(schema, gt_data, sample_row)
            cols_gt = list(gt_data.keys())
            if cols_gt:
                pconn.execute(
                    f"INSERT OR IGNORE INTO client_global_traffics ({', '.join(cols_gt)}) VALUES ({', '.join('?' for _ in cols_gt)})",
                    [gt_data[k] for k in cols_gt],
                )

    return client_row_id


def sync_v3_client_update_fields(pconn, email, enable=None, total_bytes=None, expiry_ms=None, limit_ip=None, limit_hwid=None, group_name=None, comment=None, traffic_reset=None, reset_days=None, reset_traffic=False):
    now_ms = int(time.time() * 1000)
    client_row_id = None
    if _table_exists(pconn, "clients"):
        cols = {c["name"] for c in _table_schema(pconn, "clients")}
        row = pconn.execute("SELECT id FROM clients WHERE lower(email) = lower(?)", (email,)).fetchone()
        if row:
            client_row_id = int(row["id"])
            upd = {}
            if enable is not None and "enable" in cols:
                upd["enable"] = 1 if enable else 0
            if total_bytes is not None and "total_gb" in cols:
                upd["total_gb"] = int(total_bytes)
            if expiry_ms is not None and "expiry_time" in cols:
                upd["expiry_time"] = int(expiry_ms)
            if limit_ip is not None and "limit_ip" in cols:
                upd["limit_ip"] = int(limit_ip)
            if limit_hwid is not None and "limit_hwid" in cols:
                upd["limit_hwid"] = int(limit_hwid)
            if group_name is not None and "group_name" in cols:
                upd["group_name"] = str(group_name)
            if comment is not None and "comment" in cols:
                upd["comment"] = str(comment)
            if traffic_reset is not None and "traffic_reset" in cols:
                upd["traffic_reset"] = str(traffic_reset)
            if reset_days is not None and "reset" in cols:
                upd["reset"] = int(reset_days)
            if "updated_at" in cols:
                upd["updated_at"] = _pick_ts_unit(pconn, "clients", now_ms)
            if upd:
                pconn.execute(
                    f"UPDATE clients SET {', '.join(f'{k} = ?' for k in upd)} WHERE id = ?",
                    list(upd.values()) + [client_row_id],
                )
    if _table_exists(pconn, "client_global_traffics"):
        cols = {c["name"] for c in _table_schema(pconn, "client_global_traffics")}
        upd = {}
        if enable is not None and "enable" in cols:
            upd["enable"] = 1 if enable else 0
        if total_bytes is not None and "total" in cols:
            upd["total"] = int(total_bytes)
        if expiry_ms is not None and "expiry_time" in cols:
            upd["expiry_time"] = int(expiry_ms)
        if reset_traffic:
            if "up" in cols: upd["up"] = 0
            if "down" in cols: upd["down"] = 0
        if upd:
            if "client_id" in cols and client_row_id is not None:
                pconn.execute(
                    f"UPDATE client_global_traffics SET {', '.join(f'{k} = ?' for k in upd)} WHERE client_id = ?",
                    list(upd.values()) + [client_row_id],
                )
            elif "email" in cols:
                pconn.execute(
                    f"UPDATE client_global_traffics SET {', '.join(f'{k} = ?' for k in upd)} WHERE lower(email) = lower(?)",
                    list(upd.values()) + [email],
                )


def sync_v3_client_inbounds_set(pconn, email, desired_inb_ids):
    """Synchronize client_inbounds junction rows to exactly match desired_inb_ids."""
    if not _table_exists(pconn, "client_inbounds"):
        return
    client_row_id = None
    if _table_exists(pconn, "clients"):
        r = pconn.execute("SELECT id FROM clients WHERE lower(email) = lower(?)", (email,)).fetchone()
        if r:
            client_row_id = int(r["id"])
    schema = _table_schema(pconn, "client_inbounds")
    cols = {c["name"] for c in schema}
    sample_row = pconn.execute("SELECT * FROM client_inbounds LIMIT 1").fetchone()
    if "client_id" in cols and client_row_id is not None:
        pconn.execute("DELETE FROM client_inbounds WHERE client_id = ?", (client_row_id,))
    elif "email" in cols:
        pconn.execute("DELETE FROM client_inbounds WHERE lower(email) = lower(?)", (email,))
    elif "client_email" in cols:
        pconn.execute("DELETE FROM client_inbounds WHERE lower(client_email) = lower(?)", (email,))
    now_ms = int(time.time() * 1000)
    ts_val = _pick_ts_unit(pconn, "client_inbounds", now_ms) if "created_at" in cols else now_ms
    for iid in desired_inb_ids:
        cand = {
            "client_id": client_row_id,
            "inbound_id": int(iid),
            "email": email,
            "client_email": email,
            "enable": 1,
            "created_at": ts_val,
            "updated_at": ts_val,
        }
        ci_data = {k: v for k, v in cand.items() if k in cols and v is not None}
        _fill_missing_notnull(schema, ci_data, sample_row)
        c_ins = list(ci_data.keys())
        if c_ins:
            pconn.execute(
                f"INSERT OR IGNORE INTO client_inbounds ({', '.join(c_ins)}) VALUES ({', '.join('?' for _ in c_ins)})",
                [ci_data[k] for k in c_ins],
            )


def sync_v3_client_delete(pconn, inbound_id, email):
    client_row_id = None
    if _table_exists(pconn, "clients"):
        row = pconn.execute("SELECT id FROM clients WHERE lower(email) = lower(?)", (email,)).fetchone()
        if row:
            client_row_id = int(row["id"])
    if _table_exists(pconn, "client_inbounds"):
        cols = {c["name"] for c in _table_schema(pconn, "client_inbounds")}
        if "client_id" in cols and client_row_id is not None:
            pconn.execute("DELETE FROM client_inbounds WHERE client_id = ?", (client_row_id,))
        elif "email" in cols:
            pconn.execute("DELETE FROM client_inbounds WHERE lower(email) = lower(?)", (email,))
        elif "client_email" in cols:
            pconn.execute("DELETE FROM client_inbounds WHERE lower(client_email) = lower(?)", (email,))
    if _table_exists(pconn, "client_global_traffics"):
        cols = {c["name"] for c in _table_schema(pconn, "client_global_traffics")}
        if "client_id" in cols and client_row_id is not None:
            pconn.execute("DELETE FROM client_global_traffics WHERE client_id = ?", (client_row_id,))
        elif "email" in cols:
            pconn.execute("DELETE FROM client_global_traffics WHERE lower(email) = lower(?)", (email,))
    if _table_exists(pconn, "clients") and client_row_id is not None:
        pconn.execute("DELETE FROM clients WHERE id = ?", (client_row_id,))


def backfill_v3_clients(rconn, pconn):
    """Ensure every reseller client in over-panel.db has matching rows in v3 clients/client_inbounds/client_global_traffics."""
    if not pconn:
        return {"synced": 0}
    rc_rows = rconn.execute("SELECT inbound_id, client_email FROM reseller_clients").fetchall()
    if not rc_rows:
        return {"synced": 0}
    by_inb = {}
    for r in rc_rows:
        by_inb.setdefault(int(r["inbound_id"]), set()).add(str(r["client_email"]))

    synced = 0
    pconn.execute("BEGIN IMMEDIATE")
    try:
        for inb_id, emails in by_inb.items():
            ir = pconn.execute("SELECT settings FROM inbounds WHERE id = ?", (inb_id,)).fetchone()
            if not ir:
                continue
            so = safe_json_loads(ir["settings"], {})
            cls = so.get("clients")
            if not isinstance(cls, list):
                continue
            mod_json = False
            for cl in cls:
                em = str(cl.get("email") or "")
                if em not in emails:
                    continue
                if "tgId" in cl and not isinstance(cl["tgId"], int):
                    v = str(cl["tgId"] or "").strip()
                    cl["tgId"] = int(v) if v.lstrip("-").isdigit() else 0
                    mod_json = True
                if not cl.get("auth"):
                    cl["auth"] = gen_rand_str(16)
                    mod_json = True
                if not cl.get("password"):
                    cl["password"] = gen_rand_str(16)
                    mod_json = True
                if not cl.get("security"):
                    cl["security"] = "auto"
                    mod_json = True
                ct = pconn.execute("SELECT up, down FROM client_traffics WHERE inbound_id = ? AND email = ?", (inb_id, em)).fetchone()
                up_b = int(ct["up"] or 0) if ct else 0
                down_b = int(ct["down"] or 0) if ct else 0
                sync_v3_client_upsert(pconn, inb_id, cl, up_b=up_b, down_b=down_b)
                synced += 1
            if mod_json:
                pconn.execute("UPDATE inbounds SET settings = ? WHERE id = ?", (json.dumps(so, indent=2, ensure_ascii=False), inb_id))
        pconn.commit()
    except Exception:
        pconn.rollback()
        raise
    return {"synced": synced}


def insert_client_traffic_row(pconn, inbound_id, email, total_bytes, expiry_ms, enable=1):
    cols = {r[1] for r in pconn.execute("PRAGMA table_info(client_traffics)").fetchall()}
    data = {
        "inbound_id": int(inbound_id), "enable": 1 if enable else 0, "email": str(email),
        "up": 0, "down": 0, "all_time": 0, "expiry_time": int(expiry_ms),
        "total": int(total_bytes), "reset": 0, "last_online": 0,
    }
    use_cols = [c for c in data if c in cols]
    pconn.execute(
        f"INSERT OR IGNORE INTO client_traffics ({', '.join(use_cols)}) VALUES ({', '.join('?' for _ in use_cols)})",
        [data[c] for c in use_cols],
    )


def delete_client_from_panel_db(rconn, pconn, reseller_id, inbound_id, email):
    consumed = sum(int(ct["up"] or 0) + int(ct["down"] or 0) for ct in pconn.execute("SELECT up, down FROM client_traffics WHERE lower(email) = lower(?)", (str(email),)).fetchall())
    live = live_emails(pconn, "bulkDel", [str(email)])
    pconn.execute("BEGIN IMMEDIATE")
    try:
        for ir in pconn.execute("SELECT id, settings FROM inbounds").fetchall():
            so = safe_json_loads(ir["settings"], {})
            clients = so.get("clients")
            if isinstance(clients, list):
                new_clients = [c for c in clients if str(c.get("email") or "").lower() != str(email).lower()]
                if len(new_clients) != len(clients):
                    so["clients"] = new_clients
                    pconn.execute("UPDATE inbounds SET settings = ? WHERE id = ?", (json.dumps(so, indent=2, ensure_ascii=False), int(ir["id"])))
        pconn.execute("DELETE FROM client_traffics WHERE lower(email) = lower(?)", (str(email),))
        sync_v3_client_delete(pconn, int(inbound_id), str(email))
        pconn.commit()
    except Exception:
        pconn.rollback()
        raise
    if consumed > 0:
        rconn.execute("UPDATE resellers SET archived_used_bytes = archived_used_bytes + ? WHERE id = ?", (consumed, int(reseller_id)))
    rconn.execute("DELETE FROM reseller_clients WHERE reseller_id = ? AND lower(client_email) = lower(?)", (int(reseller_id), str(email)))
    rconn.commit()
    if not live:
        trigger_xray_live_reload()
    return consumed


def fetch_announcements(rconn, reseller_id=None):
    if reseller_id is None:
        rows = rconn.execute("SELECT * FROM reseller_announcements ORDER BY pinned DESC, id DESC LIMIT 60").fetchall()
    else:
        rows = rconn.execute(
            "SELECT * FROM reseller_announcements WHERE active = 1 AND (target_reseller_id = 0 OR target_reseller_id = ?) ORDER BY pinned DESC, id DESC LIMIT 30",
            (int(reseller_id),),
        ).fetchall()
    return [{
        "id": int(r["id"]), "title": str(r["title"]), "body": str(r["body"]),
        "level": str(r["level"] or "info"), "pinned": bool(r["pinned"]), "active": bool(r["active"]),
        "targetResellerId": int(r["target_reseller_id"] or 0),
        "createdAt": int(r["created_at"] or 0), "updatedAt": int(r["updated_at"] or 0),
    } for r in rows]


def load_global_shop_branding():
    bf = "/etc/over-panel/domains_branding.json"
    if not os.path.isfile(bf):
        return {}
    try:
        data = json.load(open(bf, "r", encoding="utf-8"))
        b = data.get("branding") if isinstance(data, dict) else None
        if not isinstance(b, dict) or not b.get("applyToSubDefault", True):
            return {}
        out = dict(b)
        tmap = {"amethyst": "violet", "ivory": "light", "purple": "violet"}
        th = str(out.get("theme") or "gold").strip().lower()
        out["theme"] = tmap.get(th, th) if tmap.get(th, th) in ("gold", "violet", "cyan", "emerald", "crimson", "light") else "gold"
        if "showQuickApps" in out and "showApps" not in out:
            out["showApps"] = bool(out["showQuickApps"])
        has_custom = (
            any(str(out.get(k) or "").strip() for k in ("brandName", "badgeText", "kickerText", "logoData", "supportUrl", "supportLabel", "channelUrl", "channelLabel", "noticeText", "footerText"))
            or out.get("theme") != "gold"
            or any(out.get(k) is False for k in ("showQuickApps", "showApps", "showConfigs", "showQrBox", "showFooter", "allowThemeSwitch"))
        )
        return out if has_custom else {}
    except Exception:
        return {}


def sub_brand_lookup(sub_id):
    sid = str(sub_id or "").strip()
    if not sid or len(sid) > 64:
        return load_global_shop_branding()
    rconn = connect_reseller_db(readonly=True)
    if rconn:
        try:
            row = rconn.execute(
                "SELECT r.display_name, r.telegram, r.sub_branding FROM reseller_clients rc JOIN resellers r ON r.id = rc.reseller_id WHERE rc.sub_id = ? LIMIT 1",
                (sid,),
            ).fetchone()
            if row:
                raw = safe_json_loads(row["sub_branding"], {})
                if raw:
                    return sanitize_sub_branding(raw, row)
        except Exception:
            pass
        finally:
            rconn.close()
    return load_global_shop_branding()




def sub_extras_lookup(sub_id, req_host=""):
    """Collect protocol-accurate delivery items (especially WireGuard/AmneziaWG .conf files
    and non-standard protocols like Hysteria2/TUIC/SOCKS5) directly from over-panel.db for sub_id."""
    sid = str(sub_id or "").strip()
    if not sid or len(sid) > 64:
        return []
    pconn = connect_panel_db(readonly=True)
    if not pconn:
        return []
    items = []
    try:
        # Resolve effective host (prefer subDomain -> req_host -> panel public IP)
        host = ""
        try:
            for (k, v) in pconn.execute("SELECT key, value FROM settings WHERE key IN ('subDomain','subURI')").fetchall():
                if k == "subDomain" and v and str(v).strip():
                    host = str(v).strip()
                    break
        except Exception:
            pass
        if not host:
            host = str(req_host or "").split(":")[0].strip()
        if not host or host in ("127.0.0.1", "localhost"):
            host = get_panel_public_ip() if "get_panel_public_ip" in globals() else "127.0.0.1"

        rows = pconn.execute("SELECT * FROM inbounds WHERE enable = 1 ORDER BY id ASC").fetchall()
        for row in rows:
            proto = str(row["protocol"] or "").strip().lower()
            # Native Go SubService already outputs VLESS/VMess/Trojan/SS/Hysteria2/TUIC cleanly;
            # extras should ONLY enrich WireGuard/AmneziaWG (.conf) and SOCKS5 (tg://socks) to prevent 4->8 duplication.
            if not (is_wireguard_proto(proto) or proto in ("socks", "socks5")):
                continue
            port = int(row["port"] or 0)
            remark = str(row["remark"] or f"in-{port}")
            inb_set = safe_json_loads(row["settings"], {})
            stream = safe_json_loads(row["stream_settings"], {})
            net = str(stream.get("network") or ("udp" if is_wireguard_proto(proto) or proto in ("hysteria2", "tuic") else "tcp")).upper()
            sec = str(stream.get("security") or ("none" if is_wireguard_proto(proto) else "")).upper()
            if sec == "NONE":
                sec = ""

            c_list = inb_set.get("clients") if isinstance(inb_set.get("clients"), list) else []
            p_list = inb_set.get("peers") if isinstance(inb_set.get("peers"), list) else []
            entries = c_list if c_list else p_list

            for idx, cl in enumerate(entries):
                if not isinstance(cl, dict):
                    continue
                if cl.get("enable") is False:
                    continue
                c_sid = str(cl.get("subId") or "").strip()
                c_em = str(cl.get("email") or cl.get("remark") or "").strip()
                if c_sid != sid and c_em != sid:
                    continue

                ext_proxies = get_inbound_ext_proxies(row)
                ep_targets = ext_proxies if ext_proxies else [None]
                for ep_item in ep_targets:
                    eff_host = str(ep_item.get("dest") or host).strip() if ep_item else host
                    eff_port = int(ep_item.get("port") or port) if ep_item else port
                    eff_rem = str(ep_item.get("remark") or remark).strip() if ep_item else remark
                    if ":" in eff_host and not eff_host.startswith("["):
                        eff_host = f"[{eff_host}]"
                    tag = f"{eff_rem}-{c_em}" if (c_em and eff_rem.lower() not in c_em.lower()) else (c_em or eff_rem)
                    uri = build_client_uri(row, cl, eff_host, idx, ext_override=ep_item)
                    rec = {
                        "proto": proto.upper(),
                        "net": net,
                        "sec": sec,
                        "host": f"{eff_host}:{eff_port}",
                        "remark": tag,
                        "raw": uri,
                    }
                    if is_wireguard_proto(proto):
                        rec["isWg"] = True
                        rec["proto"] = "AMNEZIAWG" if proto in ("amneziawg", "awg") else "WIREGUARD"
                        rec["net"] = "UDP"
                        rec["confText"] = build_wireguard_conf(row, cl, eff_host, idx, port_override=eff_port)
                        rec["mtu"] = int((re.search(r"^MTU = (\d+)", rec["confText"], re.M) or [0, 1280])[1])
                        safe_fn = re.sub(r"[^A-Za-z0-9._-]+", "_", tag).strip("_")[:40] or f"wireguard_{eff_port}"
                        rec["fileName"] = safe_fn + ".conf"
                    elif proto in ("socks", "socks5"):
                        u_s = str(cl.get("user") or cl.get("email") or "")
                        p_s = str(cl.get("pass") or cl.get("password") or "")
                        tg_q = urllib.parse.urlencode({"server": eff_host, "port": str(eff_port), "user": u_s, "pass": p_s})
                        rec["tgSocks"] = f"tg://socks?{tg_q}"
                    items.append(rec)
    except Exception:
        return items
    finally:
        pconn.close()
    return items


def sub_page_data_lookup(sub_id, req_host=""):
    return {
        "brand": sub_brand_lookup(sub_id),
        "extras": sub_extras_lookup(sub_id, req_host),
    }


# ---- OWNER ADMIN ----

# === OP_RS_ASSIGN_HELPERS_START ===
def fetch_all_panel_clients_for_admin(rconn, pconn):
    if not pconn:
        return []
    owner_map = {}
    try:
        rows = rconn.execute(
            """SELECT rc.client_email, rc.reseller_id, rc.inbound_id,
                      r.username, r.display_name
               FROM reseller_clients rc
               JOIN resellers r ON r.id = rc.reseller_id"""
        ).fetchall()
        for row in rows:
            em_low = str(row["client_email"] or "").strip().lower()
            if em_low:
                owner_map[em_low] = {
                    "resellerId": int(row["reseller_id"]),
                    "resellerUsername": str(row["username"] or ""),
                    "resellerName": str(row["display_name"] or row["username"] or ""),
                    "inboundId": int(row["inbound_id"] or 0),
                }
    except Exception:
        pass

    ct_map = {}
    try:
        for tr in pconn.execute("SELECT email, enable, up, down, total, expiry_time FROM client_traffics").fetchall():
            em_low = str(tr["email"] or "").strip().lower()
            if em_low:
                ct_map[em_low] = dict(tr)
    except Exception:
        pass

    out = []
    seen = set()
    try:
        inbs = pconn.execute("SELECT id, port, protocol, remark, enable, settings FROM inbounds ORDER BY id ASC").fetchall()
    except Exception:
        inbs = []

    for ir in inbs:
        inb_id = int(ir["id"])
        inb_port = int(ir["port"] or 0)
        inb_proto = str(ir["protocol"] or "vless").upper()
        inb_remark = str(ir["remark"] or f"Inbound #{inb_id}")
        so = safe_json_loads(ir["settings"], {})
        raw_clients = so.get("clients")
        if not isinstance(raw_clients, list):
            raw_clients = []
        for cl in raw_clients:
            if not isinstance(cl, dict):
                continue
            em = str(cl.get("email") or "").strip()
            if not em:
                continue
            key = (inb_id, em.lower())
            if key in seen:
                continue
            seen.add(key)
            ct = ct_map.get(em.lower()) or {}
            up_b = int(ct.get("up") or 0)
            down_b = int(ct.get("down") or 0)
            total_b = int(cl.get("totalGB") or ct.get("total") or 0)
            exp_ms = int(cl.get("expiryTime") or ct.get("expiry_time") or 0)
            en = bool(cl.get("enable", True)) and (ct.get("enable", 1) != 0)
            own = owner_map.get(em.lower())
            out.append({
                "inboundId": inb_id,
                "inboundRemark": inb_remark,
                "inboundPort": inb_port,
                "protocol": inb_proto,
                "email": em,
                "uuid": str(cl.get("id") or cl.get("password") or cl.get("publicKey") or ""),
                "subId": str(cl.get("subId") or ""),
                "enable": en,
                "totalBytes": max(0, total_b),
                "usedBytes": max(0, up_b + down_b),
                "expiryTime": max(0, exp_ms),
                "assignedResellerId": own["resellerId"] if own else 0,
                "assignedResellerName": own["resellerName"] if own else "",
                "assignedResellerUsername": own["resellerUsername"] if own else "",
            })
    return out


def assign_existing_clients_to_reseller(rconn, pconn, rid, allowed_inb, client_items=None, assign_all=False, reassign_existing=False):
    if not pconn or rid <= 0:
        return {"assignedCount": 0, "skippedCount": 0, "addedInbounds": []}
    now = int(time.time())
    all_inbs = pconn.execute("SELECT id, enable, settings FROM inbounds ORDER BY id ASC").fetchall()
    inb_by_id = {int(ir["id"]): ir for ir in all_inbs}

    target_inb_ids = set(int(x) for x in (allowed_inb or []) if str(x).isdigit())
    if not target_inb_ids:
        target_inb_ids = {int(ir["id"]) for ir in all_inbs if ir["enable"]}
        if not target_inb_ids:
            target_inb_ids = set(inb_by_id.keys())

    # Current ownership map: lower(email) -> reseller_id
    existing_owners = {}
    for row in rconn.execute("SELECT client_email, reseller_id FROM reseller_clients").fetchall():
        existing_owners[str(row["client_email"] or "").strip().lower()] = int(row["reseller_id"])

    # Build lookup of panel clients: (inb_id, lower_email) -> cl_dict, plus lower_email -> (inb_id, cl_dict)
    cl_by_pair = {}
    cl_by_email = {}
    for ir in all_inbs:
        iid = int(ir["id"])
        so = safe_json_loads(ir["settings"], {})
        for cl in (so.get("clients") or []):
            if not isinstance(cl, dict):
                continue
            em = str(cl.get("email") or "").strip()
            if not em:
                continue
            cl_by_pair[(iid, em.lower())] = cl
            if em.lower() not in cl_by_email:
                cl_by_email[em.lower()] = (iid, cl)

    candidates = []
    seen_em = set()
    if assign_all:
        for iid in sorted(target_inb_ids):
            ir = inb_by_id.get(iid)
            if not ir:
                continue
            so = safe_json_loads(ir["settings"], {})
            for cl in (so.get("clients") or []):
                if not isinstance(cl, dict):
                    continue
                em = str(cl.get("email") or "").strip()
                if not em or em.lower() in seen_em:
                    continue
                seen_em.add(em.lower())
                candidates.append((iid, em, cl))
    elif isinstance(client_items, list):
        for item in client_items:
            iid = 0
            em_raw = ""
            if isinstance(item, dict):
                em_raw = str(item.get("email") or "").strip()
                try:
                    iid = int(item.get("inboundId") or 0)
                except Exception:
                    iid = 0
            elif isinstance(item, str):
                em_raw = item.strip()
            if not em_raw or em_raw.lower() in seen_em:
                continue
            cl = None
            if iid and (iid, em_raw.lower()) in cl_by_pair:
                cl = cl_by_pair[(iid, em_raw.lower())]
            elif em_raw.lower() in cl_by_email:
                iid, cl = cl_by_email[em_raw.lower()]
            if not cl:
                continue
            exact_em = str(cl.get("email") or em_raw)
            seen_em.add(exact_em.lower())
            candidates.append((iid, exact_em, cl))

    assigned = 0
    skipped = 0
    touched_inbs = set()
    for iid, em, cl in candidates:
        cur_owner = existing_owners.get(em.lower())
        if cur_owner and cur_owner != rid and not reassign_existing:
            skipped += 1
            continue
        cid = str(cl.get("id") or cl.get("password") or cl.get("publicKey") or "")
        sid = str(cl.get("subId") or "")
        alloc_b = max(0, int(cl.get("totalGB") or 0))
        rconn.execute(
            """INSERT INTO reseller_clients
               (reseller_id, inbound_id, client_email, client_uuid, sub_id, allocated_bytes, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(client_email) DO UPDATE SET
                 reseller_id = excluded.reseller_id,
                 inbound_id = excluded.inbound_id,
                 client_uuid = excluded.client_uuid,
                 sub_id = excluded.sub_id,
                 allocated_bytes = excluded.allocated_bytes""",
            (rid, iid, em, cid, sid, alloc_b, now),
        )
        existing_owners[em.lower()] = rid
        touched_inbs.add(iid)
        assigned += 1

    # Ensure reseller's allowed_inbounds includes touched inbounds if restricted
    added_inbs = []
    if touched_inbs:
        rrow = rconn.execute("SELECT allowed_inbounds FROM resellers WHERE id = ?", (rid,)).fetchone()
        if rrow:
            cur_allowed = safe_json_loads(rrow["allowed_inbounds"], [])
            if isinstance(cur_allowed, list) and len(cur_allowed) > 0:
                cur_set = set(int(x) for x in cur_allowed if str(x).isdigit())
                new_inbs = sorted(touched_inbs - cur_set)
                if new_inbs:
                    merged = sorted(cur_set | touched_inbs)
                    rconn.execute("UPDATE resellers SET allowed_inbounds = ?, updated_at = ? WHERE id = ?", (json.dumps(merged), now, rid))
                    added_inbs = new_inbs

    if assigned > 0:
        add_log(rconn, rid, "admin", "assign_clients", f"assigned={assigned}, skipped={skipped}, mode={'all' if assign_all else 'selected'}")
    return {"assignedCount": assigned, "skippedCount": skipped, "addedInbounds": added_inbs}


def delete_clients_batch_from_panel_db(rconn, pconn, reseller_id, owned_rows):
    if not owned_rows:
        return 0, 0
    target_emails_low = {str(r["client_email"] or "").strip().lower() for r in owned_rows if str(r["client_email"] or "").strip()}
    if not target_emails_low:
        return 0, 0
    consumed = sum(int(ct["up"] or 0) + int(ct["down"] or 0) for ct in pconn.execute("SELECT email, up, down FROM client_traffics").fetchall()
                   if str(ct["email"] or "").strip().lower() in target_emails_low)
    live = live_emails(pconn, "bulkDel", [str(r["client_email"]).strip() for r in owned_rows if str(r["client_email"] or "").strip()])
    pconn.execute("BEGIN IMMEDIATE")
    try:
        for ir in pconn.execute("SELECT id, settings FROM inbounds").fetchall():
            so = safe_json_loads(ir["settings"], {})
            clients = so.get("clients")
            if isinstance(clients, list):
                new_clients = [c for c in clients if str(c.get("email") or "").strip().lower() not in target_emails_low]
                if len(new_clients) != len(clients):
                    so["clients"] = new_clients
                    pconn.execute("UPDATE inbounds SET settings = ? WHERE id = ?", (json.dumps(so, indent=2, ensure_ascii=False), int(ir["id"])))
        for r in owned_rows:
            em = str(r["client_email"] or "").strip()
            iid = int(r["inbound_id"] or 0)
            pconn.execute("DELETE FROM client_traffics WHERE lower(email) = lower(?)", (em,))
            try:
                sync_v3_client_delete(pconn, iid, em)
            except Exception:
                pass
        pconn.commit()
    except Exception:
        pconn.rollback()
        raise

    if consumed > 0:
        rconn.execute("UPDATE resellers SET archived_used_bytes = archived_used_bytes + ? WHERE id = ?", (consumed, int(reseller_id)))
    for r in owned_rows:
        em = str(r["client_email"] or "").strip()
        rconn.execute("DELETE FROM reseller_clients WHERE reseller_id = ? AND lower(client_email) = lower(?)", (int(reseller_id), em))
    rconn.commit()
    if not live:
        trigger_xray_live_reload()
    return len(owned_rows), consumed


def admin_assign_clients(payload):
    rid = int(payload.get("id") or payload.get("resellerId") or 0)
    if rid <= 0:
        return {"ok": False, "error": "Invalid reseller ID"}
    rconn = connect_reseller_db()
    pconn = connect_panel_db(readonly=True)
    try:
        row = rconn.execute("SELECT * FROM resellers WHERE id = ?", (rid,)).fetchone()
        if not row:
            return {"ok": False, "error": "Reseller not found"}
        allowed_inb = payload.get("inboundIds")
        if not isinstance(allowed_inb, list):
            allowed_inb = safe_json_loads(row["allowed_inbounds"], [])
        res = assign_existing_clients_to_reseller(
            rconn, pconn, rid, allowed_inb,
            client_items=payload.get("assignClients") or [],
            assign_all=bool(payload.get("assignAllClients")),
            reassign_existing=bool(payload.get("reassignExisting")),
        )
        unassign = payload.get("unassignClients") or []
        unassigned = 0
        if isinstance(unassign, list) and unassign:
            for em in unassign:
                em_s = str(em or "").strip()
                if not em_s:
                    continue
                cur = rconn.execute("DELETE FROM reseller_clients WHERE reseller_id = ? AND lower(client_email) = lower(?)", (rid, em_s))
                unassigned += cur.rowcount
            if unassigned > 0:
                add_log(rconn, rid, "admin", "unassign_clients", f"unassigned={unassigned}")
        rconn.commit()
        return {"ok": True, **res, "unassignedCount": unassigned}
    finally:
        rconn.close()
        if pconn:
            pconn.close()
# === OP_RS_ASSIGN_HELPERS_END ===


def admin_overview(payload):
    rconn = connect_reseller_db()
    pconn = connect_panel_db(readonly=False)
    try:
        enforce_all_resellers(rconn, pconn)
        inbounds = fetch_panel_inbounds(pconn)
        res_rows = rconn.execute("SELECT * FROM resellers ORDER BY id DESC").fetchall()
        resellers, tot_clients, tot_used, tot_online = [], 0, 0, 0
        for r in res_rows:
            m = compute_reseller_metrics(rconn, pconn, r)
            tot_clients += m["clientCount"]
            tot_used += m["totalUsedBytes"]
            tot_online += m["onlineClientCount"]
            resellers.append(format_reseller_public(r, m))
        announcements = fetch_announcements(rconn, reseller_id=None)
        logs = [dict(row) for row in rconn.execute("SELECT id, reseller_id, actor, action, detail, created_at FROM reseller_logs ORDER BY id DESC LIMIT 40").fetchall()]
        base_path = str(payload.get("_basePath") or "").rstrip("/")
        scheme = str(payload.get("_scheme") or "http")
        host_hdr = str(payload.get("_host") or "")
        portal_url = f"{scheme}://{host_hdr}{base_path}/reseller" if host_hdr else f"{base_path}/reseller"
        return {
            "ok": True, "portalUrl": portal_url,
            "summary": {
                "totalResellers": len(resellers),
                "activeResellers": sum(1 for x in resellers if x["active"] and not x["isExpired"] and not x["isQuotaExceeded"]),
                "totalClients": tot_clients, "onlineClients": tot_online, "totalUsedBytes": tot_used,
            },
            "resellers": resellers, "inbounds": inbounds, "existingClients": fetch_all_panel_clients_for_admin(rconn, pconn), "announcements": announcements, "logs": logs,
        }
    finally:
        rconn.close()
        if pconn: pconn.close()


def admin_create(payload):
    username = re.sub(r"[^A-Za-z0-9._-]", "", str(payload.get("username") or "").strip())
    password = str(payload.get("password") or "")
    display_name = str(payload.get("displayName") or username).strip()[:48]
    if len(username) < 3 or len(username) > 32:
        return {"ok": False, "error": "Username must be 3-32 alphanumeric characters (a-z, 0-9, ., _, -)."}
    if len(password) < 4:
        return {"ok": False, "error": "Password must be at least 4 characters."}
    total_gb = max(0.0, float(payload.get("totalGb") or 0))
    max_clients = max(0, int(payload.get("maxClients") or 0))
    expiry_days = max(0, int(payload.get("expiryDays") or 0))
    quota_mode = "allocated" if str(payload.get("quotaMode") or "usage") == "allocated" else "usage"
    auto_suspend = 1 if payload.get("autoSuspend", True) else 0
    allowed_inb = [int(x) for x in (payload.get("allowedInbounds") or []) if str(x).isdigit()]
    note = str(payload.get("note") or "").strip()[:200]
    telegram = str(payload.get("telegram") or "").strip()[:64]
    now = int(time.time())
    exp_ms = (now + expiry_days * 86400) * 1000 if expiry_days > 0 else 0
    total_bytes = int(round(total_gb * GB_BYTES))

    rconn = connect_reseller_db()
    try:
        if rconn.execute("SELECT id FROM resellers WHERE lower(username) = lower(?)", (username,)).fetchone():
            return {"ok": False, "error": f"Reseller '{username}' already exists."}
        cur = rconn.execute(
            """INSERT INTO resellers
               (username, password_hash, display_name, active, total_quota_bytes, archived_used_bytes,
                max_clients, expiry_time, allowed_inbounds, auto_suspend, quota_mode, note, telegram,
                sub_branding, totp_secret, totp_enabled, totp_pending_secret, created_at, updated_at)
               VALUES (?, ?, ?, 1, ?, 0, ?, ?, ?, ?, ?, ?, ?, '{}', '', 0, '', ?, ?)""",
            (username, hash_password(password), display_name, total_bytes, max_clients, exp_ms,
             json.dumps(allowed_inb), auto_suspend, quota_mode, note, telegram, now, now),
        )
        rid = cur.lastrowid
        slug = new_slug(rconn)
        rconn.execute("UPDATE resellers SET slug = ?, slug_random = 1 WHERE id = ?", (slug, rid))
        add_log(rconn, rid, "admin", "create_reseller", f"{username} | {total_gb} GB | maxClients={max_clients} | days={expiry_days}")
        # === OP_RS_ASSIGN_CREATE_START ===
        assign_res = {"assignedCount": 0, "skippedCount": 0}
        if payload.get("assignAllClients") or (isinstance(payload.get("assignClients"), list) and len(payload.get("assignClients")) > 0):
            pconn_a = connect_panel_db(readonly=True)
            try:
                assign_res = assign_existing_clients_to_reseller(
                    rconn, pconn_a, rid, allowed_inb,
                    client_items=payload.get("assignClients") or [],
                    assign_all=bool(payload.get("assignAllClients")),
                    reassign_existing=bool(payload.get("reassignExisting")),
                )
            finally:
                if pconn_a:
                    pconn_a.close()
        # === OP_RS_ASSIGN_CREATE_END ===
        rconn.commit()
        return {"ok": True, "id": rid, "slug": slug, "username": username, "assignedCount": assign_res.get("assignedCount", 0), "skippedCount": assign_res.get("skippedCount", 0), "message": f"Reseller '{username}' created successfully."}
    finally:
        rconn.close()


def admin_update(payload):
    rid = int(payload.get("id") or 0)
    if rid <= 0:
        return {"ok": False, "error": "Invalid reseller ID"}
    rconn = connect_reseller_db()
    pconn = connect_panel_db(readonly=False)
    try:
        row = rconn.execute("SELECT * FROM resellers WHERE id = ?", (rid,)).fetchone()
        if not row:
            return {"ok": False, "error": "Reseller not found"}
        updates, notes = {}, []
        if payload.get("newAddress"):
            updates["slug"], updates["slug_random"] = new_slug(rconn), 1
            rconn.execute("DELETE FROM reseller_sessions WHERE reseller_id = ?", (rid,))
            notes.append("new_login_address")
        if str(payload.get("username") or "").strip():
            uname, uname_err = check_username(rconn, payload.get("username"), rid)
            if uname_err:
                return uname_err
            if uname != str(row["username"]):
                updates["username"] = uname
                rconn.execute("DELETE FROM reseller_sessions WHERE reseller_id = ?", (rid,))
                notes.append(f"username->{uname}")
        if "displayName" in payload: updates["display_name"] = str(payload["displayName"] or "").strip()[:48] or row["username"]
        if "note" in payload: updates["note"] = str(payload["note"] or "").strip()[:200]
        if "telegram" in payload: updates["telegram"] = str(payload["telegram"] or "").strip()[:64]
        if "quotaMode" in payload: updates["quota_mode"] = "allocated" if str(payload["quotaMode"]) == "allocated" else "usage"
        if "autoSuspend" in payload: updates["auto_suspend"] = 1 if payload["autoSuspend"] else 0
        if "apiAllowed" in payload:
            updates["api_allowed"] = 1 if payload["apiAllowed"] else 0
            notes.append("api_open" if payload["apiAllowed"] else "api_closed")
        if "allowedInbounds" in payload and isinstance(payload["allowedInbounds"], list):
            updates["allowed_inbounds"] = json.dumps([int(x) for x in payload["allowedInbounds"] if str(x).isdigit()])
        if "maxClients" in payload and payload["maxClients"] is not None:
            updates["max_clients"] = max(0, int(payload["maxClients"]))
        if "totalGb" in payload and payload["totalGb"] is not None:
            gb = max(0.0, float(payload["totalGb"]))
            updates["total_quota_bytes"] = int(round(gb * GB_BYTES))
            notes.append(f"quota={gb}GB")
        if "addGb" in payload and payload["addGb"]:
            add_gb = float(payload["addGb"])
            cur_q = int(updates.get("total_quota_bytes", row["total_quota_bytes"] or 0))
            updates["total_quota_bytes"] = max(0, cur_q + int(round(add_gb * GB_BYTES)))
            notes.append(f"addGb={add_gb:+g}")
        if "expiryDays" in payload and payload["expiryDays"] is not None:
            days = max(0, int(payload["expiryDays"]))
            updates["expiry_time"] = (int(time.time()) + days * 86400) * 1000 if days > 0 else 0
            notes.append(f"days={days}")
        if "addDays" in payload and payload["addDays"]:
            add_d = int(payload["addDays"])
            base_ms = max(int(time.time() * 1000), int(row["expiry_time"] or 0))
            updates["expiry_time"] = base_ms + add_d * 86400 * 1000
            notes.append(f"addDays=+{add_d}")
        if "password" in payload and str(payload["password"] or "").strip():
            pw = str(payload["password"])
            if len(pw) < 4:
                return {"ok": False, "error": "Password must be at least 4 characters."}
            updates["password_hash"] = hash_password(pw)
            rconn.execute("DELETE FROM reseller_sessions WHERE reseller_id = ?", (rid,))
            notes.append("password_reset")
        if payload.get("reset2fa"):
            updates["totp_enabled"] = 0
            updates["totp_secret"] = ""
            updates["totp_pending_secret"] = ""
            notes.append("2fa_reset")
        if "active" in payload:
            new_active = 1 if payload["active"] else 0
            updates["active"] = new_active
            notes.append("enabled" if new_active else "suspended")
            if new_active == 0:
                rconn.execute("DELETE FROM reseller_sessions WHERE reseller_id = ?", (rid,))
        # === OP_RS_ASSIGN_UPDATE_START ===
        assign_res = {"assignedCount": 0, "skippedCount": 0}
        unassigned_cnt = 0
        has_assign_op = bool(payload.get("assignAllClients") or (isinstance(payload.get("assignClients"), list) and payload.get("assignClients")) or (isinstance(payload.get("unassignClients"), list) and payload.get("unassignClients")))
        if payload.get("assignAllClients") or (isinstance(payload.get("assignClients"), list) and payload.get("assignClients")):
            eff_inbs = payload.get("inboundIds") if isinstance(payload.get("inboundIds"), list) else safe_json_loads(updates.get("allowed_inbounds", row["allowed_inbounds"]), [])
            assign_res = assign_existing_clients_to_reseller(rconn, pconn, rid, eff_inbs, client_items=payload.get("assignClients") or [], assign_all=bool(payload.get("assignAllClients")), reassign_existing=bool(payload.get("reassignExisting")))
            if assign_res.get("assignedCount", 0) > 0: notes.append(f"assigned={assign_res['assignedCount']}")
        if isinstance(payload.get("unassignClients"), list) and payload.get("unassignClients"):
            for u_em in payload.get("unassignClients"):
                u_s = str(u_em or "").strip()
                if u_s: unassigned_cnt += rconn.execute("DELETE FROM reseller_clients WHERE reseller_id = ? AND lower(client_email) = lower(?)", (rid, u_s)).rowcount
            if unassigned_cnt > 0:
                add_log(rconn, rid, "admin", "unassign_clients", f"unassigned={unassigned_cnt}")
                notes.append(f"unassigned={unassigned_cnt}")
        if has_assign_op and not updates:
            rconn.execute("UPDATE resellers SET updated_at = ? WHERE id = ?", (int(time.time()), rid))
            rconn.commit()
            return {"ok": True, "assignedCount": assign_res.get("assignedCount", 0), "skippedCount": assign_res.get("skippedCount", 0), "unassignedCount": unassigned_cnt, "message": "Client assignments updated."}
        # === OP_RS_ASSIGN_UPDATE_END ===
        if updates:
            updates["updated_at"] = int(time.time())
            rconn.execute(f"UPDATE resellers SET {', '.join(f'{k} = ?' for k in updates)} WHERE id = ?", list(updates.values()) + [rid])
            add_log(rconn, rid, "admin", "update_reseller", f"{row['username']}: {', '.join(notes) or 'updated'}")
            rconn.commit()
        if pconn and "active" in payload and bool(payload.get("syncClients", True)):
            set_reseller_clients_enabled(rconn, pconn, rid, bool(payload["active"]))
        elif pconn and payload.get("reenableClients") and ("addGb" in payload or "totalGb" in payload or "addDays" in payload):
            fresh = rconn.execute("SELECT * FROM resellers WHERE id = ?", (rid,)).fetchone()
            m = compute_reseller_metrics(rconn, pconn, fresh)
            if fresh["active"] and not m["isExpired"] and not m["isQuotaExceeded"]:
                set_reseller_clients_enabled(rconn, pconn, rid, True)
        return {"ok": True, "assignedCount": assign_res.get("assignedCount", 0), "skippedCount": assign_res.get("skippedCount", 0), "unassignedCount": unassigned_cnt, "slug": str(updates.get("slug", row["slug"]) or ""), "username": str(updates.get("username", row["username"])), "message": "Reseller updated successfully."}
    finally:
        rconn.close()
        if pconn: pconn.close()


def admin_delete(payload):
    rid = int(payload.get("id") or 0)
    delete_clients = bool(payload.get("deleteClients", False))
    rconn = connect_reseller_db()
    pconn = connect_panel_db(readonly=False)
    try:
        row = rconn.execute("SELECT * FROM resellers WHERE id = ?", (rid,)).fetchone()
        if not row:
            return {"ok": False, "error": "Reseller not found"}
        if delete_clients and pconn:
            for cr in rconn.execute("SELECT inbound_id, client_email FROM reseller_clients WHERE reseller_id = ?", (rid,)).fetchall():
                delete_client_from_panel_db(rconn, pconn, rid, int(cr["inbound_id"]), str(cr["client_email"]))
        rconn.execute("DELETE FROM resellers WHERE id = ?", (rid,))
        add_log(rconn, 0, "admin", "delete_reseller", f"{row['username']} (deleteClients={delete_clients})")
        rconn.commit()
        return {"ok": True, "message": f"Reseller '{row['username']}' deleted."}
    finally:
        rconn.close()
        if pconn: pconn.close()


def admin_reseller_clients(payload):
    rid = int(payload.get("id") or 0)
    rconn = connect_reseller_db()
    pconn = connect_panel_db(readonly=True)
    try:
        row = rconn.execute("SELECT * FROM resellers WHERE id = ?", (rid,)).fetchone()
        if not row:
            return {"ok": False, "error": "Reseller not found"}
        settings = get_panel_settings(pconn)
        host = get_server_host(payload, settings)
        m = compute_reseller_metrics(rconn, pconn, row)
        clients_out = []
        for c in m["clients"]:
            inb_r, cl_c = c.pop("_inbRow"), c.pop("_clCfg")
            c["configUri"] = build_client_uri(inb_r, cl_c, host)
            if is_wireguard_proto(inb_r["protocol"]):
                c["wgConf"] = build_wireguard_conf(inb_r, cl_c, host)
                c["fileName"] = re.sub(r"[^A-Za-z0-9._-]+", "_", str(c.get("email") or "wireguard"))[:36] + ".conf"
            c["subUrl"] = build_sub_url(c["subId"], payload, settings)
            clients_out.append(c)
        return {"ok": True, "reseller": format_reseller_public(row, m), "clients": clients_out}
    finally:
        rconn.close()
        if pconn: pconn.close()


def admin_announcement_create(payload):
    title = str(payload.get("title") or "").strip()[:100]
    body = str(payload.get("body") or "").strip()[:1200]
    level = str(payload.get("level") or "info").strip().lower()
    if level not in ("info", "warning", "urgent", "success"): level = "info"
    pinned = 1 if payload.get("pinned") else 0
    target_id = max(0, int(payload.get("targetResellerId") or 0))
    if not title or not body:
        return {"ok": False, "error": "Title and message body are required."}
    now = int(time.time())
    rconn = connect_reseller_db()
    try:
        cur = rconn.execute(
            "INSERT INTO reseller_announcements (title, body, level, pinned, active, target_reseller_id, created_at, updated_at) VALUES (?, ?, ?, ?, 1, ?, ?, ?)",
            (title, body, level, pinned, target_id, now, now),
        )
        add_log(rconn, target_id, "admin", "announcement_create", f"[{level}] {title}")
        rconn.commit()
        return {"ok": True, "id": cur.lastrowid, "message": "Announcement published."}
    finally:
        rconn.close()


def admin_announcement_update(payload):
    aid = int(payload.get("id") or 0)
    if aid <= 0:
        return {"ok": False, "error": "Invalid announcement ID"}
    rconn = connect_reseller_db()
    try:
        if not rconn.execute("SELECT id FROM reseller_announcements WHERE id = ?", (aid,)).fetchone():
            return {"ok": False, "error": "Announcement not found"}
        updates = {}
        if "title" in payload and str(payload["title"]).strip(): updates["title"] = str(payload["title"]).strip()[:100]
        if "body" in payload and str(payload["body"]).strip(): updates["body"] = str(payload["body"]).strip()[:1200]
        if "level" in payload and str(payload["level"]).lower() in ("info", "warning", "urgent", "success"): updates["level"] = str(payload["level"]).lower()
        if "pinned" in payload: updates["pinned"] = 1 if payload["pinned"] else 0
        if "active" in payload: updates["active"] = 1 if payload["active"] else 0
        if "targetResellerId" in payload: updates["target_reseller_id"] = max(0, int(payload["targetResellerId"] or 0))
        if updates:
            updates["updated_at"] = int(time.time())
            rconn.execute(f"UPDATE reseller_announcements SET {', '.join(f'{k} = ?' for k in updates)} WHERE id = ?", list(updates.values()) + [aid])
            rconn.commit()
        return {"ok": True, "message": "Announcement updated."}
    finally:
        rconn.close()


def admin_announcement_delete(payload):
    aid = int(payload.get("id") or 0)
    rconn = connect_reseller_db()
    try:
        rconn.execute("DELETE FROM reseller_announcements WHERE id = ?", (aid,))
        add_log(rconn, 0, "admin", "announcement_delete", f"id={aid}")
        rconn.commit()
        return {"ok": True, "message": "Announcement deleted."}
    finally:
        rconn.close()


# ---- RESELLER PORTAL ----
def auth_login(payload):
    username = str(payload.get("username") or "").strip()
    password = str(payload.get("password") or "")
    totp_code = str(payload.get("totpCode") or "").strip()
    ip = str(payload.get("_ip") or "0.0.0.0")
    slug = str(payload.get("slug") or "").strip().lower()
    now = int(time.time())
    rconn = connect_reseller_db()
    try:
        if payload.get("brandOnly"):
            return portal_brand(rconn, slug)
        fail = rconn.execute("SELECT count, first_at FROM reseller_login_fails WHERE ip = ?", (ip,)).fetchone()
        cnt, first_at = (int(fail["count"]), int(fail["first_at"])) if fail else (0, now)
        if now - first_at > LOCKOUT_SEC:
            cnt, first_at = 0, now
        if cnt >= MAX_LOGIN_FAILS:
            wait = max(1, LOCKOUT_SEC - (now - first_at))
            return {"ok": False, "error": f"Too many failed attempts. Try again in {wait}s.", "locked": True, "wait": wait}
        row = rconn.execute("SELECT * FROM resellers WHERE lower(username) = lower(?)", (username,)).fetchone()
        # only on its own address, and nowhere else
        if row and (not slug or str(row["slug"] or "").lower() != slug):
            row = None
        if not row or not verify_password(password, str(row["password_hash"])):
            rconn.execute(
                "INSERT INTO reseller_login_fails (ip, count, first_at) VALUES (?, ?, ?) ON CONFLICT(ip) DO UPDATE SET count = ?, first_at = ?",
                (ip, cnt + 1, first_at, cnt + 1, first_at),
            )
            add_log(rconn, row["id"] if row else 0, username or ip, "login_failed", f"from {ip}")
            rconn.commit()
            return {"ok": False, "error": "Invalid username or password."}
        if not bool(row["active"]):
            return {"ok": False, "error": "Your reseller account is suspended. Contact admin."}
        if bool(row["totp_enabled"]) and str(row["totp_secret"] or ""):
            if not totp_code:
                return {"ok": False, "require2fa": True, "error": "Enter your 6-digit 2FA verification code."}
            if not verify_totp(str(row["totp_secret"]), totp_code, window=1):
                rconn.execute(
                    "INSERT INTO reseller_login_fails (ip, count, first_at) VALUES (?, ?, ?) ON CONFLICT(ip) DO UPDATE SET count = ?, first_at = ?",
                    (ip, cnt + 1, first_at, cnt + 1, first_at),
                )
                add_log(rconn, int(row["id"]), str(row["username"]), "2fa_failed", f"from {ip}")
                rconn.commit()
                return {"ok": False, "require2fa": True, "error": "Invalid 2FA verification code."}
        token = secrets.token_urlsafe(36)
        # the browser keeps this key only while the page is open: opening the address again always asks for the password
        tab_key = secrets.token_urlsafe(18)
        rconn.execute("DELETE FROM reseller_login_fails WHERE ip = ?", (ip,))
        rconn.execute("DELETE FROM reseller_sessions WHERE expires_at < ?", (now,))
        rconn.execute("INSERT INTO reseller_sessions (token, reseller_id, ip, expires_at, tab_key) VALUES (?, ?, ?, ?, ?)", (token, int(row["id"]), ip, now + SESSION_TTL, tab_key))
        add_log(rconn, int(row["id"]), str(row["username"]), "login", f"from {ip}")
        rconn.commit()
        return {"ok": True, "_setToken": token, "tabKey": tab_key, "username": str(row["username"]), "displayName": str(row["display_name"] or row["username"])}
    finally:
        rconn.close()


def auth_logout(payload):
    token = str(payload.get("_token") or "")
    rconn = connect_reseller_db()
    try:
        if token:
            rconn.execute("DELETE FROM reseller_sessions WHERE token = ?", (token,))
            rconn.commit()
        return {"ok": True, "_clearToken": True}
    finally:
        rconn.close()


def resolve_reseller_session(rconn, payload):
    if getattr(_API, "rid", None):   # a request of the API, its key is already checked
        return rconn.execute("SELECT * FROM resellers WHERE id = ?", (_API.rid,)).fetchone()
    token = str(payload.get("_token") or "").strip()
    if not token:
        return None
    now = int(time.time())
    sess = rconn.execute("SELECT reseller_id, expires_at, tab_key FROM reseller_sessions WHERE token = ?", (token,)).fetchone()
    if not sess or int(sess["expires_at"]) <= now:
        if sess:
            rconn.execute("DELETE FROM reseller_sessions WHERE token = ?", (token,))
            rconn.commit()
        return None
    if not secrets.compare_digest(str(sess["tab_key"] or "-"), str(payload.get("tabKey") or "")):
        return None
    rconn.execute("UPDATE reseller_sessions SET expires_at = ? WHERE token = ?", (now + SESSION_TTL, token))
    rconn.commit()
    return rconn.execute("SELECT * FROM resellers WHERE id = ?", (int(sess["reseller_id"]),)).fetchone()


def get_allowed_inbounds_for_reseller(res_row, all_inbounds):
    allowed_ids = {int(x) for x in safe_json_loads(res_row["allowed_inbounds"], []) if str(x).isdigit()}
    if not allowed_ids:
        return [i for i in all_inbounds if i["enable"]]
    return [i for i in all_inbounds if i["enable"] and i["id"] in allowed_ids]


def portal_me(payload):
    rconn = connect_reseller_db()
    pconn = connect_panel_db(readonly=False)
    try:
        res_row = resolve_reseller_session(rconn, payload)
        if not res_row:
            return {"ok": False, "_httpStatus": 401, "error": "unauthorized"}
        enforce_all_resellers(rconn, pconn)
        rid = int(res_row["id"])
        res_row = rconn.execute("SELECT * FROM resellers WHERE id = ?", (rid,)).fetchone()
        settings = get_panel_settings(pconn)
        host = get_server_host(payload, settings)
        allowed_inb = get_allowed_inbounds_for_reseller(res_row, fetch_panel_inbounds(pconn))
        m = compute_reseller_metrics(rconn, pconn, res_row)
        clients_out = []
        for c in m["clients"]:
            inb_r, cl_c = c.pop("_inbRow"), c.pop("_clCfg")
            c["configUri"] = build_client_uri(inb_r, cl_c, host)
            if is_wireguard_proto(inb_r["protocol"]):
                c["wgConf"] = build_wireguard_conf(inb_r, cl_c, host)
                c["fileName"] = re.sub(r"[^A-Za-z0-9._-]+", "_", str(c.get("email") or "wireguard"))[:36] + ".conf"
            c["subUrl"] = build_sub_url(c["subId"], payload, settings)
            clients_out.append(c)
        record_reseller_telemetry(rconn, rid, m, min_interval=12)
        analytics = build_dashboard_analytics(rconn, rid, m, allowed_inb, clients_out)
        return {
            "ok": True,
            "reseller": format_reseller_public(res_row, m),
            "inbounds": allowed_inb,
            "clients": clients_out,
            "announcements": fetch_announcements(rconn, reseller_id=rid),
            "analytics": analytics,
            "sampleSubUrl": build_sub_url("demo1234567890ab", payload, settings),
            "subJsonPath": settings.get("subJsonPath", "").strip(),
            "subClashPath": settings.get("subClashPath", "").strip(),
        }
    finally:
        rconn.close()
        if pconn: pconn.close()


def portal_client_create(payload):
    rconn = connect_reseller_db()
    pconn = connect_panel_db(readonly=False)
    try:
        res_row = resolve_reseller_session(rconn, payload)
        if not res_row:
            return {"ok": False, "_httpStatus": 401, "error": "unauthorized"}
        if not pconn:
            return {"ok": False, "error": "Panel database unavailable"}
        rid = int(res_row["id"])
        m = compute_reseller_metrics(rconn, pconn, res_row)
        if not bool(res_row["active"]): return {"ok": False, "error": "Your reseller account is suspended."}
        if m["isExpired"]: return {"ok": False, "error": "Your reseller account has expired."}
        if m["isQuotaExceeded"]: return {"ok": False, "error": "Your traffic quota is exhausted."}

        quantity = max(1, min(20, int(payload.get("quantity") or 1)))
        max_cl = int(res_row["max_clients"] or 0)
        if max_cl > 0 and (m["clientCount"] + quantity) > max_cl:
            return {"ok": False, "error": f"Client limit reached ({m['clientCount']}+{quantity}/{max_cl})."}

        allowed_inb = get_allowed_inbounds_for_reseller(res_row, fetch_panel_inbounds(pconn))
        allowed_ids = {i["id"] for i in allowed_inb}

        raw_inb_ids = payload.get("inboundIds")
        selected_ids = []
        if isinstance(raw_inb_ids, list) and raw_inb_ids:
            for x in raw_inb_ids:
                try:
                    ix = int(x)
                    if ix in allowed_ids and ix not in selected_ids:
                        selected_ids.append(ix)
                except (ValueError, TypeError):
                    pass
        else:
            single_id = int(payload.get("inboundId") or 0)
            if single_id in allowed_ids:
                selected_ids = [single_id]

        if not selected_ids:
            return {"ok": False, "error": "Please select at least one allowed inbound."}

        base_email = re.sub(r"[^A-Za-z0-9._@-]", "", str(payload.get("email") or "").strip())
        if not base_email:
            base_email = f"{res_row['username']}-{gen_rand_str(6)}"
        if len(base_email) < 2 or len(base_email) > 42:
            return {"ok": False, "error": "Client name must be 2-42 characters (letters, numbers, ., _, -, @)."}

        client_gb = max(0.0, float(payload.get("totalGb") or 0))
        days = max(0, int(payload.get("expiryDays") or 0))
        start_after_first = bool(payload.get("startAfterFirstUse", False))
        explicit_exp_ms = int(payload.get("expiryTime") or 0)
        limit_ip = max(0, int(payload.get("limitIp") or 0))
        limit_hwid = max(0, int(payload.get("limitHwid") or 0))
        init_enable = bool(payload.get("enable", True))
        traffic_reset = str(payload.get("trafficReset") or "never").strip().lower()
        if traffic_reset not in ("never", "daily", "weekly", "monthly"):
            traffic_reset = "never"
        auto_reset_days = max(0, int(payload.get("reset") or 0))
        group_name = str(payload.get("groupName") or "").strip()[:48]
        comment_extra = str(payload.get("comment") or "").strip()[:120]
        raw_tg = str(payload.get("tgId") or "0").strip()
        tg_id_int = int(raw_tg) if raw_tg.lstrip("-").isdigit() else 0
        # Always auto-inherit protocol flow/security safely from main panel inbound
        custom_flow = ""
        client_sec = "auto"

        client_bytes = int(round(client_gb * GB_BYTES))
        total_req_bytes = client_bytes * quantity

        if m["quotaBytes"] > 0:
            if m["quotaMode"] == "allocated":
                if client_bytes <= 0:
                    return {"ok": False, "error": "Unlimited client traffic is not allowed under allocated quota mode."}
                if total_req_bytes > m["remainingBytes"]:
                    return {"ok": False, "error": f"Not enough remaining quota! Requested {round(total_req_bytes/GB_BYTES, 2)} GB, remaining {round(m['remainingBytes']/GB_BYTES, 2)} GB."}
            elif total_req_bytes > m["remainingBytes"] and m["remainingBytes"] >= 0:
                return {"ok": False, "error": f"Requested quota ({round(total_req_bytes/GB_BYTES, 2)} GB) cannot exceed your remaining quota ({round(m['remainingBytes']/GB_BYTES, 2)} GB)."}

        now_ms = int(time.time() * 1000)
        res_exp_ms = int(res_row["expiry_time"] or 0)
        if start_after_first and days > 0:
            client_exp_ms = -(days * 86400 * 1000)
            if res_exp_ms > 0:
                max_rem_ms = max(86400 * 1000, res_exp_ms - now_ms)
                if abs(client_exp_ms) > max_rem_ms:
                    client_exp_ms = -int(max_rem_ms)
        elif explicit_exp_ms > now_ms:
            client_exp_ms = explicit_exp_ms
            if res_exp_ms > 0 and client_exp_ms > res_exp_ms:
                client_exp_ms = res_exp_ms
        else:
            client_exp_ms = (now_ms + days * 86400 * 1000) if days > 0 else 0
            if res_exp_ms > 0 and (client_exp_ms == 0 or client_exp_ms > res_exp_ms):
                client_exp_ms = res_exp_ms

        # Build list of (email, uuid, sub_id, pass, auth) specs for 1..quantity clients
        specs = []
        for idx in range(quantity):
            em_i = base_email if quantity == 1 else f"{base_email}-{idx + 1}"
            if pconn.execute("SELECT id FROM client_traffics WHERE lower(email) = lower(?)", (em_i,)).fetchone() or \
               rconn.execute("SELECT id FROM reseller_clients WHERE lower(client_email) = lower(?)", (em_i,)).fetchone():
                return {"ok": False, "error": f"Client name '{em_i}' already exists."}
            if quantity == 1:
                req_uuid = str(payload.get("uuid") or "").strip()
                try:
                    u_i = str(uuid_mod.UUID(req_uuid)) if req_uuid else str(uuid_mod.uuid4())
                except Exception:
                    u_i = str(uuid_mod.uuid4())
                req_sub = re.sub(r"[^A-Za-z0-9_-]", "", str(payload.get("subId") or "").strip())
                s_i = req_sub if 6 <= len(req_sub) <= 32 else gen_sub_id(16)
                req_pw = str(payload.get("password") or "").strip()[:48]
                p_i = req_pw if len(req_pw) >= 4 else gen_rand_str(16)
            else:
                u_i, s_i, p_i = str(uuid_mod.uuid4()), gen_sub_id(16), gen_rand_str(16)
            specs.append((em_i, u_i, s_i, p_i, gen_rand_str(16)))

        primary_inb_id = selected_ids[0]
        created_out = []
        settings = get_panel_settings(pconn)
        host = get_server_host(payload, settings)

        def created_item(inb_row, cl):
            stream = safe_json_loads(inb_row["stream_settings"], {})
            item = {
                "email": cl["email"], "inboundId": primary_inb_id, "inboundIds": selected_ids, "inboundCount": len(selected_ids),
                "inboundRemark": str(inb_row["remark"] or f"Inbound #{primary_inb_id}"),
                "port": int(inb_row["port"] or 0),
                "protocol": str(inb_row["protocol"] or "vless").upper(),
                "network": str(stream.get("network") or "tcp").upper(),
                "security": str(stream.get("security") or "none").upper(),
                "uuid": cl.get("id") or cl.get("password") or "",
                "subId": cl["subId"], "total": client_bytes, "expiryTime": client_exp_ms,
                "configUri": build_client_uri(inb_row, cl, host),
                "subUrl": build_sub_url(cl["subId"], payload, settings),
            }
            if is_wireguard_proto(inb_row["protocol"]):
                item["wgConf"] = build_wireguard_conf(inb_row, cl, host)
            return item

        live = live_create(pconn, specs, selected_ids, {
            "enable": init_enable, "expiryTime": client_exp_ms, "limitIp": limit_ip, "limitHwid": limit_hwid, "reset": auto_reset_days,
            "security": client_sec, "tgId": tg_id_int, "totalGB": client_bytes, "trafficReset": traffic_reset, "group": group_name,
            "comment": comment_extra or f"reseller:{res_row['username']}",
        })
        if live and live.get("error"):
            return {"ok": False, "error": live["error"]}
        if live:
            inb_row = pconn.execute("SELECT id, port, protocol, remark, settings, stream_settings, tag FROM inbounds WHERE id = ?", (primary_inb_id,)).fetchone()
            by_mail = {str(c.get("email") or "").lower(): c for c in (safe_json_loads(inb_row["settings"], {}).get("clients") or [])}
            for em_i, u_i, s_i, p_i, a_i in specs:
                created_out.append(created_item(inb_row, by_mail.get(em_i.lower()) or {"email": em_i, "id": u_i, "subId": s_i, "password": p_i, "auth": a_i}))

        pconn.execute("BEGIN IMMEDIATE")
        try:
            inb_cache = {}
            for iid in ([] if live else selected_ids):
                inb_row = pconn.execute("SELECT id, port, protocol, remark, settings, stream_settings, tag FROM inbounds WHERE id = ?", (iid,)).fetchone()
                if not inb_row:
                    pconn.rollback()
                    return {"ok": False, "error": f"Inbound #{iid} not found"}
                so = safe_json_loads(inb_row["settings"], {})
                clients_list = so.get("clients") if isinstance(so.get("clients"), list) else []
                for ex_c in clients_list:
                    if isinstance(ex_c, dict) and ("tgId" in ex_c) and not isinstance(ex_c["tgId"], int):
                        try:
                            ex_c["tgId"] = int(ex_c["tgId"]) if str(ex_c["tgId"]).strip().lstrip("-").isdigit() else 0
                        except Exception:
                            ex_c["tgId"] = 0
                inb_cache[iid] = (inb_row, so, clients_list, safe_json_loads(inb_row["stream_settings"], {}))

            for em_i, u_i, s_i, p_i, a_i in ([] if live else specs):
                primary_item = None
                p_i = shared_password([inb_cache[i][1] for i in selected_ids], p_i)
                for iid in selected_ids:
                    inb_row, so, clients_list, stream = inb_cache[iid]
                    if any(str(c.get("email") or "").lower() == em_i.lower() for c in clients_list):
                        pconn.rollback()
                        return {"ok": False, "error": f"Client '{em_i}' already exists in inbound #{iid}."}
                    proto = str(inb_row["protocol"] or "vless").lower()
                    inferred_flow = custom_flow
                    if not inferred_flow and proto == "vless" and str(stream.get("network") or "tcp").lower() == "tcp" and str(stream.get("security") or "").lower() == "reality":
                        for ex_cl in clients_list:
                            if ex_cl.get("flow"):
                                inferred_flow = str(ex_cl["flow"])
                                break
                    new_cl = {
                        "auth": a_i, "email": em_i, "enable": init_enable, "expiryTime": client_exp_ms,
                        "id": u_i, "limitIp": limit_ip, "limitHwid": limit_hwid, "password": p_i,
                        "reset": auto_reset_days, "resetDay": 0, "resetMax": 0, "resetWeekday": 0,
                        "security": client_sec, "subId": s_i, "tgId": tg_id_int, "totalGB": client_bytes,
                        "trafficReset": traffic_reset, "trafficResetDay": 1,
                        "groupName": group_name,
                        "comment": comment_extra or f"reseller:{res_row['username']}",
                        "created_at": now_ms, "updated_at": now_ms,
                    }
                    if proto == "vless" and inferred_flow:
                        new_cl["flow"] = inferred_flow
                    clients_list.append(new_cl)
                    insert_client_traffic_row(pconn, iid, em_i, client_bytes, client_exp_ms, enable=1 if init_enable else 0)
                    sync_v3_client_upsert(pconn, iid, new_cl, up_b=0, down_b=0)
                    if iid == primary_inb_id:
                        primary_item = created_item(inb_row, new_cl)
                created_out.append(primary_item)

            for iid in inb_cache:
                _, so, clients_list, _ = inb_cache[iid]
                so["clients"] = clients_list
                pconn.execute("UPDATE inbounds SET settings = ? WHERE id = ?", (json.dumps(so, indent=2, ensure_ascii=False), iid))
            pconn.commit()
        except Exception as exc:
            pconn.rollback()
            return {"ok": False, "error": f"Database error: {exc}"}

        now_sec = int(time.time())
        for em_i, u_i, s_i, _, _ in specs:
            rconn.execute(
                "INSERT INTO reseller_clients (reseller_id, inbound_id, client_email, client_uuid, sub_id, allocated_bytes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (rid, primary_inb_id, em_i, u_i, s_i, client_bytes, now_sec),
            )
        add_log(rconn, rid, str(res_row["username"]), "create_client", f"{base_email} x{quantity} ({client_gb}GB, {len(selected_ids)} inb)")
        rconn.commit()
        if not live:
            trigger_xray_live_reload()
        return {
            "ok": True,
            "createdCount": len(created_out),
            "client": created_out[0],
            "clients": created_out,
        }
    finally:
        rconn.close()
        if pconn: pconn.close()


def portal_client_update(payload):
    rconn = connect_reseller_db()
    pconn = connect_panel_db(readonly=False)
    try:
        res_row = resolve_reseller_session(rconn, payload)
        if not res_row: return {"ok": False, "_httpStatus": 401, "error": "unauthorized"}
        if not pconn: return {"ok": False, "error": "Panel database unavailable"}
        rid = int(res_row["id"])
        email = str(payload.get("email") or "").strip()
        own = rconn.execute(
            "SELECT * FROM reseller_clients WHERE reseller_id = ? AND lower(client_email) = lower(?)",
            (rid, email),
        ).fetchone()
        if not own: return {"ok": False, "error": "Client not found."}
        email = str(own["client_email"])
        inbound_id = int(own["inbound_id"])
        m = compute_reseller_metrics(rconn, pconn, res_row)
        action = str(payload.get("action") or "update").strip().lower()
        if action == "toggle" and payload.get("enable") is True and (not res_row["active"] or m["isExpired"] or m["isQuotaExceeded"]):
            return {"ok": False, "error": "Cannot enable client: reseller quota exceeded or account expired."}

        allowed_inb = get_allowed_inbounds_for_reseller(res_row, fetch_panel_inbounds(pconn))
        allowed_ids = {i["id"] for i in allowed_inb}

        archived_delta = 0
        new_allocated_bytes = None
        new_primary_inb_id = None
        log_note = ""
        live = False

        pconn.execute("BEGIN IMMEDIATE")
        try:
            now_ms = int(time.time() * 1000)
            all_inb_rows = pconn.execute("SELECT id, protocol, settings, stream_settings FROM inbounds").fetchall()
            inb_by_id = {}
            matched_rows = []
            for ir in all_inb_rows:
                iid_r = int(ir["id"])
                so = safe_json_loads(ir["settings"], {})
                inb_by_id[iid_r] = (ir, so)
                target = next((c for c in (so.get("clients") or []) if str(c.get("email") or "").lower() == email.lower()), None)
                if target:
                    matched_rows.append((iid_r, so, target))
            if not matched_rows:
                pconn.rollback()
                return {"ok": False, "error": "Client missing in inbound"}

            if action == "toggle":
                new_en = bool(payload.get("enable"))
                pconn.rollback()
                live = live_emails(pconn, "bulkEnable" if new_en else "bulkDisable", [email])
                pconn.execute("BEGIN IMMEDIATE")
                for iid_m, so_m, t_m in ([] if live else matched_rows):
                    t_m["enable"] = new_en
                    t_m["updated_at"] = now_ms
                    pconn.execute("UPDATE inbounds SET settings = ? WHERE id = ?", (json.dumps(so_m, indent=2, ensure_ascii=False), iid_m))
                if not live:
                    pconn.execute("UPDATE client_traffics SET enable = ? WHERE lower(email) = lower(?)", (1 if new_en else 0, email))
                    sync_v3_client_update_fields(pconn, email, enable=new_en)
                log_note = f"{email} enable={new_en}"

            elif action == "reset-traffic":
                for ct in pconn.execute("SELECT up, down FROM client_traffics WHERE lower(email) = lower(?)", (email,)).fetchall():
                    archived_delta += int(ct["up"] or 0) + int(ct["down"] or 0)
                pconn.rollback()
                live = live_emails(pconn, "resetTraffic", [email])
                pconn.execute("BEGIN IMMEDIATE")
                if not live:
                    pconn.execute("UPDATE client_traffics SET up = 0, down = 0 WHERE lower(email) = lower(?)", (email,))
                    sync_v3_client_update_fields(pconn, email, reset_traffic=True)
                log_note = f"{email} reset_traffic"

            else:
                ref_cl = matched_rows[0][2]
                cur_total_b = int(ref_cl.get("totalGB") or 0)
                cur_exp_ms = int(ref_cl.get("expiryTime") or 0)

                # --- Volume update: supports exact totalGb OR incremental addGb ---
                upd_tot = None
                if "totalGb" in payload and payload["totalGb"] is not None:
                    req_gb = max(0.0, float(payload["totalGb"]))
                    target_b = int(round(req_gb * GB_BYTES))
                    if target_b != cur_total_b:
                        if m["quotaBytes"] > 0:
                            if m["quotaMode"] == "allocated" and target_b <= 0:
                                pconn.rollback()
                                return {"ok": False, "error": "Unlimited client traffic is not allowed under allocated quota mode."}
                            delta_b = target_b - cur_total_b
                            if delta_b > 0 and delta_b > m["remainingBytes"]:
                                pconn.rollback()
                                return {"ok": False, "error": f"Insufficient quota: requested +{round(delta_b/GB_BYTES, 2)} GB, remaining {round(m['remainingBytes']/GB_BYTES, 2)} GB."}
                            if m["quotaMode"] != "allocated" and target_b > 0 and target_b > (m["remainingBytes"] + cur_total_b):
                                pconn.rollback()
                                return {"ok": False, "error": f"Client quota ({req_gb} GB) exceeds your remaining quota."}
                        upd_tot = target_b
                        new_allocated_bytes = target_b
                else:
                    add_gb = max(0.0, float(payload.get("addGb") or 0))
                    add_bytes = int(round(add_gb * GB_BYTES))
                    if add_bytes > 0:
                        if m["quotaBytes"] > 0 and add_bytes > m["remainingBytes"]:
                            pconn.rollback()
                            return {"ok": False, "error": f"Insufficient quota: requested +{add_gb} GB, remaining {round(m['remainingBytes']/GB_BYTES, 2)} GB."}
                        upd_tot = cur_total_b + add_bytes
                        new_allocated_bytes = upd_tot

                # --- Expiry update: supports expiryMode (keep|add_days|date|first_use|unlimited) OR legacy addDays ---
                upd_exp = None
                res_exp_ms = int(res_row["expiry_time"] or 0)
                exp_mode = str(payload.get("expiryMode") or "").strip().lower()
                if exp_mode == "unlimited":
                    if res_exp_ms > 0:
                        upd_exp = res_exp_ms
                    else:
                        upd_exp = 0
                elif exp_mode == "date":
                    exp_ts = int(payload.get("expiryTime") or 0)
                    if exp_ts > 0:
                        if res_exp_ms > 0 and exp_ts > res_exp_ms:
                            exp_ts = res_exp_ms
                        upd_exp = exp_ts
                elif exp_mode == "first_use":
                    f_days = max(1, int(payload.get("expiryDays") or 0))
                    neg_ms = -(f_days * 86400 * 1000)
                    if res_exp_ms > 0:
                        max_rem = max(86400 * 1000, res_exp_ms - now_ms)
                        if abs(neg_ms) > max_rem:
                            neg_ms = -int(max_rem)
                    upd_exp = neg_ms
                elif exp_mode == "add_days" or (not exp_mode and int(payload.get("addDays") or 0) > 0):
                    add_days = max(0, int(payload.get("addDays") or payload.get("expiryDays") or 0))
                    if add_days > 0:
                        if cur_exp_ms < 0:
                            upd_exp = cur_exp_ms - add_days * 86400 * 1000
                        else:
                            upd_exp = max(now_ms, cur_exp_ms) + add_days * 86400 * 1000
                            if res_exp_ms > 0 and upd_exp > res_exp_ms:
                                upd_exp = res_exp_ms

                upd_en = bool(payload["enable"]) if ("enable" in payload and payload["enable"] is not None) else None
                if upd_en is True and (not res_row["active"] or m["isExpired"] or m["isQuotaExceeded"]):
                    pconn.rollback()
                    return {"ok": False, "error": "Cannot enable client: reseller quota exceeded or account expired."}

                upd_ip = max(0, int(payload["limitIp"])) if ("limitIp" in payload and payload["limitIp"] is not None) else None
                upd_hwid = max(0, int(payload["limitHwid"])) if ("limitHwid" in payload and payload["limitHwid"] is not None) else None
                upd_grp = str(payload["groupName"]).strip()[:48] if ("groupName" in payload and payload["groupName"] is not None) else None
                upd_cm = str(payload["comment"]).strip()[:120] if ("comment" in payload and payload["comment"] is not None) else None
                upd_tr = None
                if "trafficReset" in payload and payload["trafficReset"] is not None:
                    tr_val = str(payload["trafficReset"]).strip().lower()
                    if tr_val in ("never", "daily", "weekly", "monthly"):
                        upd_tr = tr_val
                upd_rst = max(0, int(payload["reset"])) if ("reset" in payload and payload["reset"] is not None) else None

                # Build canonical updated client template from ref_cl
                base_cl = dict(ref_cl)
                if upd_tot is not None: base_cl["totalGB"] = upd_tot
                if upd_exp is not None: base_cl["expiryTime"] = upd_exp
                if upd_en is not None: base_cl["enable"] = upd_en
                if upd_ip is not None: base_cl["limitIp"] = upd_ip
                if upd_hwid is not None: base_cl["limitHwid"] = upd_hwid
                if upd_grp is not None: base_cl["groupName"] = upd_grp
                if upd_cm is not None: base_cl["comment"] = upd_cm
                if upd_tr is not None: base_cl["trafficReset"] = upd_tr
                if upd_rst is not None: base_cl["reset"] = upd_rst
                base_cl["updated_at"] = now_ms
                if "tgId" in base_cl and not isinstance(base_cl["tgId"], int):
                    v_tg = str(base_cl["tgId"] or "").strip()
                    base_cl["tgId"] = int(v_tg) if v_tg.lstrip("-").isdigit() else 0

                # --- Optional Multi-Inbound Re-assignment ---
                desired_inb_ids = None
                raw_inb_ids = payload.get("inboundIds")
                if isinstance(raw_inb_ids, list) and raw_inb_ids:
                    picked = []
                    for x in raw_inb_ids:
                        try:
                            ix = int(x)
                            if ix in allowed_ids and ix in inb_by_id and ix not in picked:
                                picked.append(ix)
                        except (ValueError, TypeError):
                            pass
                    if not picked:
                        pconn.rollback()
                        return {"ok": False, "error": "Please select at least one allowed inbound."}
                    desired_inb_ids = picked
                    new_primary_inb_id = picked[0]

                cur_ids = {iid_m for iid_m, _, _ in matched_rows}
                pconn.rollback()
                live_cl = dict(base_cl)
                if desired_inb_ids is not None:
                    live_cl["password"] = shared_password([inb_by_id[i][1] for i in desired_inb_ids], live_cl.get("password"))
                    if not live_cl.get("flow"):
                        live_cl["flow"] = next((f for f in (inbound_flow(inb_by_id[i][0], inb_by_id[i][1]) for i in desired_inb_ids) if f), "")
                err = live_update(pconn, email, live_cl, sorted(cur_ids), desired_inb_ids)
                if err:
                    return {"ok": False, "error": err}
                live = err is not None
                pconn.execute("BEGIN IMMEDIATE")
                if live:
                    if desired_inb_ids is not None:
                        pconn.execute("UPDATE client_traffics SET inbound_id = ? WHERE lower(email) = lower(?)", (new_primary_inb_id, email))
                elif desired_inb_ids is not None:
                    new_pw = shared_password([inb_by_id[i][1] for i in desired_inb_ids], base_cl.get("password"))
                    if new_pw != base_cl.get("password"):
                        base_cl["password"] = new_pw
                        if _table_exists(pconn, "clients"):
                            pconn.execute("UPDATE clients SET password = ? WHERE lower(email) = lower(?)", (new_pw, email))
                    # Remove from deselected inbounds
                    for rem_id in (cur_ids - set(desired_inb_ids)):
                        _, so_r = inb_by_id[rem_id]
                        cls_r = so_r.get("clients")
                        if isinstance(cls_r, list):
                            so_r["clients"] = [c for c in cls_r if str(c.get("email") or "").lower() != email.lower()]
                            pconn.execute("UPDATE inbounds SET settings = ? WHERE id = ?", (json.dumps(so_r, indent=2, ensure_ascii=False), rem_id))
                    # Update or add in desired inbounds
                    for keep_id in desired_inb_ids:
                        ir_k, so_k = inb_by_id[keep_id]
                        cls_k = so_k.get("clients") if isinstance(so_k.get("clients"), list) else []
                        ex_idx = next((idx for idx, c in enumerate(cls_k) if str(c.get("email") or "").lower() == email.lower()), -1)
                        cl_copy = dict(base_cl)
                        proto_k = str(ir_k["protocol"] or "vless").lower()
                        stream_k = safe_json_loads(ir_k["stream_settings"], {})
                        if proto_k == "vless" and str(stream_k.get("network") or "tcp").lower() == "tcp" and str(stream_k.get("security") or "").lower() == "reality":
                            if not cl_copy.get("flow"):
                                for ex_c in cls_k:
                                    if ex_c.get("flow"):
                                        cl_copy["flow"] = str(ex_c["flow"])
                                        break
                        else:
                            cl_copy.pop("flow", None)
                        if ex_idx >= 0:
                            cls_k[ex_idx] = cl_copy
                        else:
                            cls_k.append(cl_copy)
                        so_k["clients"] = cls_k
                        pconn.execute("UPDATE inbounds SET settings = ? WHERE id = ?", (json.dumps(so_k, indent=2, ensure_ascii=False), keep_id))
                    pconn.execute("UPDATE client_traffics SET inbound_id = ? WHERE lower(email) = lower(?)", (new_primary_inb_id, email))
                else:
                    for iid_m, so_m, t_m in matched_rows:
                        if upd_tot is not None: t_m["totalGB"] = upd_tot
                        if upd_exp is not None: t_m["expiryTime"] = upd_exp
                        if upd_en is not None: t_m["enable"] = upd_en
                        if upd_ip is not None: t_m["limitIp"] = upd_ip
                        if upd_hwid is not None: t_m["limitHwid"] = upd_hwid
                        if upd_grp is not None: t_m["groupName"] = upd_grp
                        if upd_cm is not None: t_m["comment"] = upd_cm
                        if upd_tr is not None: t_m["trafficReset"] = upd_tr
                        if upd_rst is not None: t_m["reset"] = upd_rst
                        t_m["updated_at"] = now_ms
                        pconn.execute("UPDATE inbounds SET settings = ? WHERE id = ?", (json.dumps(so_m, indent=2, ensure_ascii=False), iid_m))

                if upd_tot is not None and not live:
                    pconn.execute("UPDATE client_traffics SET total = ? WHERE lower(email) = lower(?)", (upd_tot, email))
                if upd_exp is not None and not live:
                    pconn.execute("UPDATE client_traffics SET expiry_time = ? WHERE lower(email) = lower(?)", (upd_exp, email))
                if upd_en is not None and not live:
                    pconn.execute("UPDATE client_traffics SET enable = ? WHERE lower(email) = lower(?)", (1 if upd_en else 0, email))

                # Ensure v3 clients table has this client and stays 100% synced
                known = live or not _table_exists(pconn, "clients") or pconn.execute("SELECT id FROM clients WHERE lower(email) = lower(?)", (email,)).fetchone()
                if not known:
                    sync_v3_client_upsert(pconn, new_primary_inb_id or inbound_id, base_cl)
                elif not live:
                    sync_v3_client_update_fields(
                        pconn, email,
                        enable=upd_en, total_bytes=upd_tot, expiry_ms=upd_exp,
                        limit_ip=upd_ip, limit_hwid=upd_hwid, group_name=upd_grp,
                        comment=upd_cm, traffic_reset=upd_tr, reset_days=upd_rst,
                    )
                if desired_inb_ids is not None and not live:
                    sync_v3_client_inbounds_set(pconn, email, desired_inb_ids)

                gb_log = f"{round((upd_tot if upd_tot is not None else cur_total_b)/GB_BYTES, 1)}GB"
                log_note = f"{email} ({gb_log})"

            pconn.commit()
        except Exception as exc:
            pconn.rollback()
            return {"ok": False, "error": f"Update error: {exc}"}

        if archived_delta > 0:
            rconn.execute("UPDATE resellers SET archived_used_bytes = archived_used_bytes + ? WHERE id = ?", (archived_delta, rid))
        if new_allocated_bytes is not None:
            rconn.execute("UPDATE reseller_clients SET allocated_bytes = ? WHERE reseller_id = ? AND lower(client_email) = lower(?)", (new_allocated_bytes, rid, email))
        if new_primary_inb_id is not None:
            rconn.execute("UPDATE reseller_clients SET inbound_id = ? WHERE reseller_id = ? AND lower(client_email) = lower(?)", (new_primary_inb_id, rid, email))
        add_log(rconn, rid, str(res_row["username"]), f"client_{action}", log_note or email)
        rconn.commit()
        if not live:
            trigger_xray_live_reload()
        return {"ok": True, "message": "Client updated successfully."}
    finally:
        rconn.close()
        if pconn: pconn.close()


def portal_client_sessions(payload, report):
    """Who was connected with one of the own clients (called by overpanel-online-api.py, which also gives the report)."""
    rconn = connect_reseller_db()
    try:
        res_row = resolve_reseller_session(rconn, payload)
        if not res_row: return {"ok": False, "_httpStatus": 401, "error": "unauthorized"}
        row = rconn.execute("SELECT client_email FROM reseller_clients WHERE reseller_id = ? AND client_email = ? COLLATE NOCASE", (int(res_row["id"]), str(payload.get("email") or "").strip())).fetchone()
    finally:
        rconn.close()
    if not row: return {"ok": False, "_httpStatus": 404, "error": "Client not found."}
    return report([row["client_email"]])


def portal_client_delete(payload):
    rconn = connect_reseller_db()
    pconn = connect_panel_db(readonly=False)
    try:
        res_row = resolve_reseller_session(rconn, payload)
        if not res_row: return {"ok": False, "_httpStatus": 401, "error": "unauthorized"}
        if not pconn: return {"ok": False, "error": "Panel database unavailable"}
        rid = int(res_row["id"])
        if payload.get("deleteAll"):
            owned_rows = rconn.execute("SELECT inbound_id, client_email FROM reseller_clients WHERE reseller_id = ?", (rid,)).fetchall()
            if not owned_rows:
                return {"ok": True, "deleted": 0, "message": "No clients to delete."}
            deleted_cnt, consumed = delete_clients_batch_from_panel_db(rconn, pconn, rid, owned_rows)
            add_log(rconn, rid, str(res_row["username"]), "delete_all_clients", f"count={deleted_cnt} (archived {round(consumed/1048576, 1)}MB)")
            rconn.commit()
            return {"ok": True, "deleted": deleted_cnt, "message": f"{deleted_cnt} clients deleted."}
        emails_list = payload.get("emails")
        if isinstance(emails_list, list) and len(emails_list) > 0:
            wanted = {str(x or "").strip().lower() for x in emails_list if str(x or "").strip()}
            all_own = rconn.execute("SELECT inbound_id, client_email FROM reseller_clients WHERE reseller_id = ?", (rid,)).fetchall()
            owned_rows = [r for r in all_own if str(r["client_email"] or "").strip().lower() in wanted]
            if not owned_rows:
                return {"ok": False, "error": "No matching clients found."}
            deleted_cnt, consumed = delete_clients_batch_from_panel_db(rconn, pconn, rid, owned_rows)
            add_log(rconn, rid, str(res_row["username"]), "bulk_delete_clients", f"count={deleted_cnt} (archived {round(consumed/1048576, 1)}MB)")
            rconn.commit()
            return {"ok": True, "deleted": deleted_cnt, "message": f"{deleted_cnt} clients deleted."}
        email = str(payload.get("email") or "").strip()
        own = rconn.execute("SELECT * FROM reseller_clients WHERE reseller_id = ? AND lower(client_email) = lower(?)", (rid, email)).fetchone()
        if not own: return {"ok": False, "error": "Client not found."}
        consumed = delete_client_from_panel_db(rconn, pconn, rid, int(own["inbound_id"]), str(own["client_email"]))
        add_log(rconn, rid, str(res_row["username"]), "delete_client", f"{own['client_email']} (archived {round(consumed/1048576, 1)}MB)")
        rconn.commit()
        return {"ok": True, "deleted": 1, "message": f"Client '{own['client_email']}' deleted."}
    finally:
        rconn.close()
        if pconn: pconn.close()



def portal_sub_template(payload):
    rconn = connect_reseller_db()
    try:
        res_row = resolve_reseller_session(rconn, payload)
        if not res_row:
            return {"ok": False, "_httpStatus": 401, "error": "unauthorized"}
    finally:
        rconn.close()

    cands = [
        "/usr/local/over-panel/sub_page.html",
        "/root/Over-Panel/sub_page.html",
        "/root/Over-Panel-Factory/brand_assets/sub_page.html",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "brand_assets", "sub_page.html"),
    ]
    for p in cands:
        if os.path.isfile(p) and os.path.getsize(p) > 2000:
            try:
                return {"ok": True, "html": open(p, "r", encoding="utf-8", errors="ignore").read()}
            except OSError:
                continue
    return {"ok": False, "error": "sub_page.html not found on server"}


def portal_branding_save(payload):
    rconn = connect_reseller_db()
    try:
        res_row = resolve_reseller_session(rconn, payload)
        if not res_row: return {"ok": False, "_httpStatus": 401, "error": "unauthorized"}
        rid = int(res_row["id"])
        clean = sanitize_sub_branding(payload.get("branding") if isinstance(payload.get("branding"), dict) else payload, res_row)
        rconn.execute("UPDATE resellers SET sub_branding = ?, updated_at = ? WHERE id = ?", (json.dumps(clean, ensure_ascii=False), int(time.time()), rid))
        add_log(rconn, rid, str(res_row["username"]), "update_sub_branding", f"brand={clean['brandName']}, theme={clean['theme']}")
        rconn.commit()
        return {"ok": True, "branding": clean, "message": "Subscription branding saved."}
    finally:
        rconn.close()


def portal_account_update(payload):
    rconn = connect_reseller_db()
    try:
        res_row = resolve_reseller_session(rconn, payload)
        if not res_row: return {"ok": False, "_httpStatus": 401, "error": "unauthorized"}
        if payload.get("api"):
            return portal_api(rconn, res_row, str(payload["api"]))
        rid = int(res_row["id"])
        if not verify_password(str(payload.get("currentPassword") or ""), str(res_row["password_hash"])):
            return {"ok": False, "error": "Current password is incorrect."}
        updates, notes = {}, []
        if "username" in payload and str(payload["username"] or "").strip():
            new_u = re.sub(r"[^A-Za-z0-9._-]", "", str(payload["username"]).strip())
            if len(new_u) < 3 or len(new_u) > 32:
                return {"ok": False, "error": "Username must be 3-32 alphanumeric characters (a-z, 0-9, ., _, -)."}
            if new_u.lower() != str(res_row["username"]).lower():
                if rconn.execute("SELECT id FROM resellers WHERE lower(username) = lower(?) AND id != ?", (new_u, rid)).fetchone():
                    return {"ok": False, "error": f"Username '{new_u}' is already taken."}
                updates["username"] = new_u
                notes.append(f"username->{new_u}")
        if "displayName" in payload and str(payload["displayName"] or "").strip():
            updates["display_name"] = str(payload["displayName"]).strip()[:48]
            notes.append("displayName")
        if "telegram" in payload:
            updates["telegram"] = str(payload["telegram"] or "").strip()[:64]
        new_pw = str(payload.get("newPassword") or "")
        if new_pw:
            if len(new_pw) < 4:
                return {"ok": False, "error": "New password must be at least 4 characters."}
            updates["password_hash"] = hash_password(new_pw)
            notes.append("password")
        if not updates:
            return {"ok": True, "message": "No changes detected."}
        updates["updated_at"] = int(time.time())
        rconn.execute(f"UPDATE resellers SET {', '.join(f'{k} = ?' for k in updates)} WHERE id = ?", list(updates.values()) + [rid])
        add_log(rconn, rid, str(updates.get("username") or res_row["username"]), "update_account", ", ".join(notes))
        rconn.commit()
        return {"ok": True, "message": "Account settings updated successfully."}
    finally:
        rconn.close()


def portal_2fa_setup(payload):
    rconn = connect_reseller_db()
    try:
        res_row = resolve_reseller_session(rconn, payload)
        if not res_row: return {"ok": False, "_httpStatus": 401, "error": "unauthorized"}
        rid = int(res_row["id"])
        secret = gen_totp_secret()
        rconn.execute("UPDATE resellers SET totp_pending_secret = ? WHERE id = ?", (secret, rid))
        rconn.commit()
        return {"ok": True, "secret": secret, "otpauthUri": make_totp_uri(str(res_row["username"]), secret, issuer="Over-Panel")}
    finally:
        rconn.close()


def portal_2fa_enable(payload):
    rconn = connect_reseller_db()
    try:
        res_row = resolve_reseller_session(rconn, payload)
        if not res_row: return {"ok": False, "_httpStatus": 401, "error": "unauthorized"}
        rid = int(res_row["id"])
        pending = str(res_row["totp_pending_secret"] or "")
        if not pending: return {"ok": False, "error": "No pending 2FA setup. Click Setup 2FA first."}
        if not verify_totp(pending, str(payload.get("code") or ""), window=1):
            return {"ok": False, "error": "Invalid 6-digit verification code."}
        rconn.execute("UPDATE resellers SET totp_secret = ?, totp_enabled = 1, totp_pending_secret = '', updated_at = ? WHERE id = ?", (pending, int(time.time()), rid))
        add_log(rconn, rid, str(res_row["username"]), "2fa_enabled", "TOTP active")
        rconn.commit()
        return {"ok": True, "message": "Two-Factor Authentication enabled successfully."}
    finally:
        rconn.close()


def portal_2fa_disable(payload):
    rconn = connect_reseller_db()
    try:
        res_row = resolve_reseller_session(rconn, payload)
        if not res_row: return {"ok": False, "_httpStatus": 401, "error": "unauthorized"}
        rid = int(res_row["id"])
        if not verify_password(str(payload.get("password") or ""), str(res_row["password_hash"])):
            return {"ok": False, "error": "Password is incorrect."}
        if bool(res_row["totp_enabled"]) and str(res_row["totp_secret"] or ""):
            if not verify_totp(str(res_row["totp_secret"]), str(payload.get("code") or ""), window=1):
                return {"ok": False, "error": "Current 6-digit 2FA code is incorrect."}
        rconn.execute("UPDATE resellers SET totp_secret = '', totp_enabled = 0, totp_pending_secret = '', updated_at = ? WHERE id = ?", (int(time.time()), rid))
        add_log(rconn, rid, str(res_row["username"]), "2fa_disabled", "self")
        rconn.commit()
        return {"ok": True, "message": "Two-Factor Authentication disabled."}
    finally:
        rconn.close()


# ==================== API of a reseller: https://<panel>/reseller/<address>/api ====================
# Two ways in, both with the reseller's own key and never with the password of the portal:
#   1. as an ordinary 3x-ui panel (address, username, key as password), so ready-made sales bots can use it;
#   2. a small JSON API under /v1 for an own bot (Authorization: Bearer <key>).
# Only the reseller's own clients and the inbounds the owner allows are visible, and every limit of the portal applies.
API_KEY_PREFIX = "opr_"
API_SESSION_TTL = 24 * 3600
API_MAX_PER_MIN = 240
API_MAX_FAILS = 20
_API = threading.local()       # the reseller a request of the API belongs to; cannot be set from outside
_API_RATE = {}
_API_LOCK = threading.Lock()


def api_hash(key):
    return hashlib.sha256(str(key).encode("utf-8", "replace")).hexdigest()


def api_state(row):
    return {
        "allowed": bool(int(row["api_allowed"] if row["api_allowed"] is not None else 1)), "enabled": bool(row["api_hash"]) and bool(row["api_enabled"]),
        "hasKey": bool(row["api_hash"]), "hint": str(row["api_hint"] or ""), "createdAt": int(row["api_created"] or 0),
        "lastAt": int(row["api_last"] or 0), "lastIp": str(row["api_last_ip"] or ""), "calls": int(row["api_calls"] or 0),
        "username": str(row["username"]), "path": f"/reseller/{row['slug']}/api",
    }


def portal_api(rconn, res_row, act):
    """The «API» page of the portal: see, new key, on, off."""
    rid, name = int(res_row["id"]), str(res_row["username"])
    st = api_state(res_row)
    if act not in ("state", "create", "on", "off", "delete"):
        return {"ok": False, "error": "Unknown action."}
    if act != "state" and not st["allowed"]:
        return {"ok": False, "error": "API access is not enabled for your account. Contact admin."}
    out = {}
    if act == "create":
        key = API_KEY_PREFIX + "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789") for _ in range(36))
        rconn.execute("UPDATE resellers SET api_hash = ?, api_hint = ?, api_enabled = 1, api_created = ?, api_last = 0, api_last_ip = '', api_calls = 0 WHERE id = ?",
                      (api_hash(key), key[-4:], int(time.time()), rid))
        add_log(rconn, rid, name, "api_key", "new key")
        out["key"] = key
    elif act in ("on", "off"):
        rconn.execute("UPDATE resellers SET api_enabled = ? WHERE id = ?", (1 if act == "on" else 0, rid))
        add_log(rconn, rid, name, "api_" + act, "")
    elif act == "delete":
        rconn.execute("UPDATE resellers SET api_hash = '', api_hint = '', api_enabled = 0 WHERE id = ?", (rid,))
        add_log(rconn, rid, name, "api_key", "deleted")
    rconn.commit()
    return dict({"ok": True, "api": api_state(rconn.execute("SELECT * FROM resellers WHERE id = ?", (rid,)).fetchone())}, **out)


class ApiStop(Exception):
    def __init__(self, status, error):
        super().__init__(error)
        self.status, self.error = status, error


def _api_links(pconn, c, host, exact=False):
    """A link for every inbound the client is on; for a single client as the panel itself writes them."""
    if exact:
        out = live_links(pconn, c["email"], host)
        if out:
            return out
    out = []
    for iid in c["inboundIds"]:
        row = c["_inbRow"] if iid == c["inboundId"] else pconn.execute("SELECT id, port, protocol, remark, settings, stream_settings, tag FROM inbounds WHERE id = ?", (iid,)).fetchone()
        cfg = c["_clCfg"] if iid == c["inboundId"] else next((x for x in (safe_json_loads(row["settings"], {}).get("clients") or []) if str(x.get("email") or "") == c["email"]), None) if row else None
        u = build_client_uri(row, cfg, host) if cfg else ""
        if u and u not in out:
            out.append(u)
    return out


def _api_client_public(pconn, c, host_payload, settings, host, exact=False):
    """One client as /v1 shows it."""
    inb, cfg = c["_inbRow"], c["_clCfg"]
    now_ms = int(time.time() * 1000)
    exp = c["expiryTime"]
    out = {
        "name": c["email"], "enabled": c["enable"], "online": c["online"], "expired": c["isExpired"], "finished": c["isDepleted"],
        "totalGb": round(c["total"] / GB_BYTES, 3), "usedGb": round(c["used"] / GB_BYTES, 3),
        "leftGb": None if c["total"] <= 0 else round(max(0, c["total"] - c["used"]) / GB_BYTES, 3),
        "expiresAt": exp // 1000 if exp > 0 else 0, "daysLeft": None if exp == 0 else max(0, round((exp - now_ms) / 86400000, 1)) if exp > 0 else round(-exp / 86400000, 1),
        "startsOnFirstUse": exp < 0, "limitIp": c["limitIp"], "limitDevices": c["limitHwid"], "comment": "" if c["comment"].startswith("reseller:") else c["comment"], "id": c["uuid"], "subId": c["subId"],
        "inboundIds": c["inboundIds"], "protocol": c["protocol"].lower(), "lastOnlineAt": c["lastOnline"] // 1000 if c["lastOnline"] > 10**12 else c["lastOnline"], "createdAt": c["createdAt"],
        "subUrl": build_sub_url(c["subId"], host_payload, settings), "links": _api_links(pconn, c, host, exact),
    }
    if is_wireguard_proto(inb["protocol"]):
        out["wireguardConf"] = build_wireguard_conf(inb, cfg, host)
    return out


def _api_num(v, what, whole=False):
    try:
        n = float(v)
        if n != n or n < 0 or n > 10**9:
            raise ValueError
        return int(n) if whole else n
    except (TypeError, ValueError):
        raise ApiStop(400, f"'{what}' must be a number of 0 or more.") from None


class ResellerApi:
    def __init__(self, rconn, pconn, row, payload):
        self.r, self.p, self.row, self.pl = rconn, pconn, row, payload
        self.rid = int(row["id"])
        self.settings = get_panel_settings(pconn)
        self.host = get_server_host(payload, self.settings)

    # ---- shared
    def metrics(self):
        return compute_reseller_metrics(self.r, self.p, self.r.execute("SELECT * FROM resellers WHERE id = ?", (self.rid,)).fetchone())

    def inbounds(self):
        return get_allowed_inbounds_for_reseller(self.row, fetch_panel_inbounds(self.p))

    def call(self, fn, body):
        """A command of the portal in the name of this reseller."""
        for k in ("_token", "_host", "_scheme", "_ip", "api"):
            body.pop(k, None)
        a = fn(dict(body, _host=self.pl.get("_host"), _scheme=self.pl.get("_scheme"), _ip=self.pl.get("_ip")))
        if not a.get("ok"):
            raise ApiStop(404 if "not found" in str(a.get("error")).lower() else 400, str(a.get("error") or "failed"))
        return a

    def find(self, name, m=None):
        low = str(name or "").strip().lower()
        c = next((x for x in (m or self.metrics())["clients"] if x["email"].lower() == low), None)
        if not c:
            raise ApiStop(404, "Client not found.")
        return c

    def show(self, name):
        return {"ok": True, "client": _api_client_public(self.p, self.find(name), self.pl, self.settings, self.host, True)}

    # ---- /v1
    def v1(self, method, parts, q, body):
        head = parts[0] if parts else ""
        if head in ("", "me") and method == "GET":
            m = self.metrics()
            exp = int(self.row["expiry_time"] or 0)
            return {"ok": True, "account": {
                "username": str(self.row["username"]), "name": str(self.row["display_name"] or self.row["username"]), "expired": m["isExpired"], "expiresAt": exp // 1000,
                "quotaGb": round(m["quotaBytes"] / GB_BYTES, 3) if m["quotaBytes"] else None, "usedGb": round(m["effectiveConsumedBytes"] / GB_BYTES, 3),
                "leftGb": None if m["remainingBytes"] < 0 else round(m["remainingBytes"] / GB_BYTES, 3), "quotaFinished": m["isQuotaExceeded"],
                "clients": m["clientCount"], "maxClients": int(self.row["max_clients"] or 0) or None, "online": m["onlineClientCount"]}}
        if head == "inbounds" and method == "GET":
            return {"ok": True, "inbounds": [{"id": i["id"], "name": i["remark"], "protocol": i["protocol"].lower(), "port": i["port"], "network": i["network"].lower(), "security": i["security"].lower()} for i in self.inbounds()]}
        if head != "clients":
            raise ApiStop(404, "Unknown address. See the API page of your reseller panel.")
        name = parts[1] if len(parts) > 1 else ""
        act = parts[2] if len(parts) > 2 else ""
        if not name and method == "GET":
            m = self.metrics()
            find = (q.get("search") or [""])[0].strip().lower()
            rows = [c for c in m["clients"] if find in c["email"].lower() or find in c["comment"].lower()]
            off = _api_num((q.get("offset") or ["0"])[0], "offset", True)
            lim = max(1, min(200, _api_num((q.get("limit") or ["50"])[0], "limit", True)))
            return {"ok": True, "total": len(rows), "clients": [_api_client_public(self.p, c, self.pl, self.settings, self.host) for c in rows[off:off + lim]]}
        if not name and method == "POST":
            ids = body.get("inboundIds") if isinstance(body.get("inboundIds"), list) else [body["inboundId"]] if body.get("inboundId") else [i["id"] for i in self.inbounds()][:1]
            want = str(body.get("name") or body.get("email") or "").strip()
            if want and re.sub(r"[^A-Za-z0-9._@-]", "", want) != want:
                raise ApiStop(400, "Client name may only have letters, numbers and . _ - @")
            days = _api_num(body.get("days") or 0, "days", True)
            a = self.call(portal_client_create, {
                "email": want, "inboundIds": ids, "totalGb": _api_num(body.get("gb") or 0, "gb"), "expiryDays": days, "startAfterFirstUse": bool(body.get("startOnFirstUse")),
                "limitIp": _api_num(body.get("limitIp") or 0, "limitIp", True), "limitHwid": _api_num(body.get("limitDevices") or 0, "limitDevices", True), "comment": str(body.get("comment") or "")})
            return dict(self.show(a["client"]["email"]), created=True)
        if name and not act and method == "GET":
            return self.show(name)
        if name and not act and method in ("PATCH", "PUT", "POST"):
            c = self.find(name)
            u = {"email": c["email"]}
            for src, dst in (("gb", "totalGb"), ("addGb", "addGb")):
                if body.get(src) is not None:
                    u[dst] = _api_num(body[src], src)
            if body.get("days") is not None:
                d = _api_num(body["days"], "days", True)
                u.update({"expiryMode": "unlimited"} if d == 0 else {"expiryMode": "first_use", "expiryDays": d} if body.get("startOnFirstUse") else {"expiryMode": "date", "expiryTime": int((time.time() + d * 86400) * 1000)})
            elif body.get("addDays") is not None:
                u.update(expiryMode="add_days", addDays=_api_num(body["addDays"], "addDays", True))
            for src, dst in (("limitIp", "limitIp"), ("limitDevices", "limitHwid")):
                if body.get(src) is not None:
                    u[dst] = _api_num(body[src], src, True)
            if body.get("comment") is not None:
                u["comment"] = str(body["comment"])
            if isinstance(body.get("inboundIds"), list):
                u["inboundIds"] = body["inboundIds"]
            if body.get("resetUsage"):
                self.call(portal_client_update, {"email": c["email"], "action": "reset-traffic"})
            if len(u) > 1:
                self.call(portal_client_update, u)
            if body.get("enabled") is not None:
                self.call(portal_client_update, {"email": c["email"], "action": "toggle", "enable": bool(body["enabled"])})
            return self.show(c["email"])
        if name and act in ("reset", "enable", "disable") and method == "POST":
            c = self.find(name)
            self.call(portal_client_update, {"email": c["email"], "action": "reset-traffic"} if act == "reset" else {"email": c["email"], "action": "toggle", "enable": act == "enable"})
            return self.show(c["email"])
        if name and act == "newlink" and method == "POST":
            c = self.find(name)
            self.new_secret(c, str(uuid_mod.uuid4()), gen_rand_str(16))
            return self.show(c["email"])
        if name and not act and method == "DELETE":
            c = self.find(name)
            self.call(portal_client_delete, {"email": c["email"]})
            return {"ok": True, "deleted": c["email"]}
        raise ApiStop(405, "This method is not possible here.")

    def new_secret(self, c, uid, pw):
        """Another uuid / password: the old links stop working."""
        settings = [safe_json_loads(x["settings"], {}) for x in self.p.execute(f"SELECT settings FROM inbounds WHERE id IN ({','.join('?' * len(c['inboundIds']))})", c["inboundIds"]).fetchall()]
        cl = dict(c["_clCfg"], id=uid, password=shared_password(settings, pw), auth=gen_rand_str(20))
        err = live_update(self.p, c["email"], cl)
        if err or err is None:
            raise ApiStop(502, err or "The panel does not answer.")
        self.r.execute("UPDATE reseller_clients SET client_uuid = ? WHERE reseller_id = ? AND lower(client_email) = lower(?)", (uid, self.rid, c["email"]))
        self.r.commit()

    # ---- as a 3x-ui panel
    def xui_rows(self, m, objects):
        own = {}
        for c in m["clients"]:
            for i in c["inboundIds"]:
                own.setdefault(i, []).append(c)
        ok = {i["id"] for i in self.inbounds()} | set(own)
        out = []
        for ir in self.p.execute("SELECT * FROM inbounds ORDER BY id").fetchall():
            iid = int(ir["id"])
            if iid not in ok:
                continue
            so, st = safe_json_loads(ir["settings"], {}), safe_json_loads(ir["stream_settings"], {}) or {}
            mine = {c["email"].lower() for c in own.get(iid, [])}
            keep = {k: so[k] for k in ("method", "password", "network", "ivCheck", "decryption", "encryption", "version", "mtu", "address") if k in so}
            if is_wireguard_proto(ir["protocol"]) and so.get("secretKey"):
                keep["publicKey"] = curve25519_public_key(so["secretKey"])
            keep["clients"] = [c for c in (so.get("clients") or []) if str(c.get("email") or "").lower() in mine]
            if isinstance(st.get("realitySettings"), dict):   # secrets of the server are not for a reseller
                st["realitySettings"] = {k: v for k, v in st["realitySettings"].items() if k not in ("privateKey", "mldsa65Seed")}
            if isinstance(st.get("tlsSettings"), dict):
                st["tlsSettings"] = {k: v for k, v in st["tlsSettings"].items() if k not in ("certificates", "echServerKeys")}
            sn = safe_json_loads(ir["sniffing"], {}) if "sniffing" in ir.keys() else {}
            stats = [self.xui_stat(c, iid) for c in own.get(iid, [])]
            j = (lambda o: o) if objects else (lambda o: json.dumps(o, ensure_ascii=False))
            out.append({"id": iid, "up": sum(s["up"] for s in stats), "down": sum(s["down"] for s in stats), "total": 0, "remark": str(ir["remark"] or ""), "enable": bool(ir["enable"]), "expiryTime": 0,
                        "clientStats": stats, "listen": "", "port": int(ir["port"] or 0), "protocol": str(ir["protocol"]), "settings": j(keep), "streamSettings": j(st), "tag": str(ir["tag"] or ""), "sniffing": j(sn or {})})
        return out

    @staticmethod
    def xui_stat(c, iid=None):
        return {"id": c["inboundId"], "inboundId": iid or c["inboundId"], "enable": c["enable"], "email": c["email"], "uuid": c["uuid"], "subId": c["subId"], "up": c["up"], "down": c["down"], "allTime": c["used"],
                "expiryTime": c["expiryTime"], "total": c["total"], "reset": c["reset"], "lastOnline": c["lastOnline"]}

    def by_key(self, key, m=None):
        """The client a bot means: its uuid, password or name."""
        for c in (m or self.metrics())["clients"]:
            cfg = c["_clCfg"]
            if key and key in (cfg.get("id"), cfg.get("password"), cfg.get("auth"), c["email"]):
                return c
        raise ApiStop(200, "client not found")

    def xui_add(self, ids, cl):
        name = str(cl.get("email") or "").strip()
        if re.sub(r"[^A-Za-z0-9._@-]", "", name) != name or len(name) < 2:
            raise ApiStop(200, "Client name may only have letters, numbers and . _ - @")
        exp = int(cl.get("expiryTime") or 0)
        b = {"email": name, "inboundIds": ids, "totalGb": max(0, int(cl.get("totalGB") or 0)) / GB_BYTES, "limitIp": cl.get("limitIp") or 0, "limitHwid": cl.get("limitHwid") or 0, "enable": cl.get("enable", True),
             "tgId": cl.get("tgId") or 0, "comment": cl.get("comment") or "", "uuid": cl.get("id") or "", "password": cl.get("password") or cl.get("auth") or "", "subId": cl.get("subId") or "", "reset": cl.get("reset") or 0}
        if exp > 0:
            b["expiryTime"] = exp
        elif exp < 0:
            b.update(startAfterFirstUse=True, expiryDays=max(1, round(-exp / 86400000)))
        self.call(portal_client_create, b)

    def xui_update(self, c, new):
        u = {"email": c["email"]}
        if new.get("totalGB") is not None:
            u["totalGb"] = max(0, int(new["totalGB"] or 0)) / GB_BYTES
        if new.get("expiryTime") is not None and int(new["expiryTime"] or 0) != c["expiryTime"]:
            e = int(new["expiryTime"] or 0)
            u.update({"expiryMode": "unlimited"} if e == 0 else {"expiryMode": "date", "expiryTime": e} if e > 0 else {"expiryMode": "first_use", "expiryDays": max(1, round(-e / 86400000))})
        for k in ("limitIp", "limitHwid", "comment", "reset"):
            if new.get(k) is not None:
                u[k] = new[k]
        if new.get("enable") is not None and bool(new["enable"]) != c["enable"]:
            u["enable"] = bool(new["enable"])
        self.call(portal_client_update, u)
        cfg = c["_clCfg"]
        uid, pw = str(new.get("id") or cfg.get("id") or ""), str(new.get("password") or cfg.get("password") or "")
        if (uid, pw) != (str(cfg.get("id") or ""), str(cfg.get("password") or "")):
            self.new_secret(self.find(c["email"]), uid or str(uuid_mod.uuid4()), pw)

    def xui(self, method, path, body, objects):
        good = lambda obj=None: {"success": True, "msg": "", "obj": obj}
        only = "This is a reseller account: inbounds are made by the owner of the server. Use plans on a shared port."
        p = re.sub(r"^(?:panel/api/inbounds|panel/inbound|xui/api/inbounds|xui/inbound)(?=/|$)", "inbounds", path, flags=re.I)
        p = re.sub(r"^panel/api/", "", p)
        x = [urllib.parse.unquote(s) for s in p.split("/") if s]
        a = x[1] if len(x) > 1 else ""
        if x[:1] == ["inbounds"]:
            if a in ("", "list", "options"):
                return good(self.xui_rows(self.metrics(), objects))
            if a == "get" and len(x) > 2:
                row = next((r for r in self.xui_rows(self.metrics(), objects) if str(r["id"]) == x[2]), None)
                return good(row) if row else {"success": False, "msg": "inbound not found", "obj": None}
            if a in ("getClientTraffics", "getClientTrafficsById") and len(x) > 2:
                try:
                    return good(self.xui_stat(self.by_key(x[2]))) if a == "getClientTraffics" else good([self.xui_stat(self.by_key(x[2]))])
                except ApiStop:
                    return good(None)
            if a in ("onlines", "lastOnline"):
                cs = self.metrics()["clients"]
                return good([c["email"] for c in cs if c["online"]] if a == "onlines" else {c["email"]: c["lastOnline"] for c in cs})
            if a in ("clientIps", "clearClientIps"):
                return good("No IP Record" if a == "clientIps" else None)
            if method != "POST":
                raise ApiStop(404, "not found")
            if a == "addClient":
                for cl in safe_json_loads(str(body.get("settings") or "") if not isinstance(body.get("settings"), dict) else json.dumps(body["settings"]), {}).get("clients") or []:
                    self.xui_add([body.get("id")], cl)
                return good()
            if a == "updateClient" and len(x) > 2:
                new = (safe_json_loads(str(body.get("settings") or "") if not isinstance(body.get("settings"), dict) else json.dumps(body["settings"]), {}).get("clients") or [{}])[0]
                self.xui_update(self.by_key(x[2]), new)
                return good()
            if len(x) > 3 and x[2] in ("delClient", "delClientByEmail"):
                self.call(portal_client_delete, {"email": self.by_key(x[3])["email"]})
                return good()
            if len(x) > 3 and x[2] == "resetClientTraffic":
                self.call(portal_client_update, {"email": self.by_key(x[3])["email"], "action": "reset-traffic"})
                return good()
            return {"success": False, "msg": only, "obj": None}
        if x[:1] == ["clients"]:   # the newer client routes of 3x-ui
            if a in ("onlines", "lastOnline"):
                return self.xui(method, "panel/api/inbounds/" + a, body, objects)
            if a == "list":
                return good([dict(c["_clCfg"], traffic=self.xui_stat(c), inboundIds=c["inboundIds"]) for c in self.metrics()["clients"]])
            if a == "add" and method == "POST":
                self.xui_add(body.get("inboundIds") or [], body.get("client") or {})
                return good()
            if len(x) > 2:
                c = self.by_key(x[2])
                if a == "get":
                    return good({"client": c["_clCfg"], "inboundIds": c["inboundIds"], "traffic": self.xui_stat(c)})
                if a == "traffic":
                    return good(self.xui_stat(c))
                if a == "links":
                    return good(_api_links(self.p, c, self.host, True))
                if method == "POST" and a == "update":
                    self.xui_update(c, body)
                    return good()
                if method == "POST" and a == "del":
                    self.call(portal_client_delete, {"email": c["email"]})
                    return good()
                if method == "POST" and a == "resetTraffic":
                    self.call(portal_client_update, {"email": c["email"], "action": "reset-traffic"})
                    return good()
                if a in ("ips", "clearIps"):
                    return good("No IP Record" if a == "ips" else None)
        if p in ("server/status", "panel/server/status"):
            return good({"cpu": 0, "mem": {"current": 0, "total": 1}, "xray": {"state": "running", "errorMsg": "", "version": "26"}, "uptime": 0})
        raise ApiStop(404, "not found")


def _api_rate(rid):
    now = time.time()
    with _API_LOCK:
        at, n = _API_RATE.get(rid, (now, 0))
        if now - at >= 60:
            at, n = now, 0
        _API_RATE[rid] = (at, n + 1)
        return n + 1 <= API_MAX_PER_MIN


def _api_sign(row, exp, v3):
    return hmac.new(str(row["api_hash"]).encode(), f"{row['id']}.{exp}.{v3}".encode(), hashlib.sha256).hexdigest()


def api_http(method, slug, path, query, headers, raw, ip, host, scheme):
    """One request of the API → (status, headers, body)."""
    path = path.strip("/")
    v1 = path == "v1" or path.startswith("v1/")
    h = {str(k).lower(): str(v) for k, v in headers.items()}
    out = [("Cache-Control", "no-store"), ("X-Robots-Tag", "noindex, nofollow")]

    def reply(status, obj, more=()):
        return status, [("Content-Type", "application/json; charset=utf-8")] + out + list(more), json.dumps(obj, ensure_ascii=False).encode("utf-8")

    def refuse(status, text):
        return reply(status, {"ok": False, "error": text} if v1 else {"success": False, "msg": text, "obj": None})

    ctype = h.get("content-type", "").lower()
    body = {}
    if raw:
        if "json" in ctype or raw.lstrip()[:1] == b"{":
            body = safe_json_loads(raw.decode("utf-8", "replace"), None)
            if not isinstance(body, dict):
                return refuse(400, "The body must be a JSON object.")
        elif "multipart/form-data" in ctype:
            msg = email_parser.BytesParser().parsebytes(b"Content-Type: " + h["content-type"].encode("latin-1", "replace") + b"\r\n\r\n" + raw)
            for part in msg.get_payload() if msg.is_multipart() else []:
                nm = part.get_param("name", header="content-disposition")
                if nm:
                    body[str(nm)] = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
        else:
            body = {k: v[0] for k, v in urllib.parse.parse_qs(raw.decode("utf-8", "replace"), keep_blank_values=True).items()}
    rconn = connect_reseller_db()
    pconn = None
    try:
        row = rconn.execute("SELECT * FROM resellers WHERE lower(slug) = lower(?)", (slug,)).fetchone()
        if not row:
            return 404, [("Content-Type", "text/plain")] + out, b"404 page not found\n"
        st = api_state(row)
        now = int(time.time())
        cookie = dict(x.strip().split("=", 1) for x in h.get("cookie", "").split(";") if "=" in x)
        if path == "csrf-token" and method == "GET":
            return reply(200, {"success": True, "msg": "", "obj": secrets.token_urlsafe(24)})
        fkey = "api:" + str(ip)
        fail = rconn.execute("SELECT count, first_at FROM reseller_login_fails WHERE ip = ?", (fkey,)).fetchone()
        fails, first = (int(fail["count"]), int(fail["first_at"])) if fail and now - int(fail["first_at"]) < LOCKOUT_SEC else (0, now)
        if fails >= API_MAX_FAILS:
            return refuse(429, "Too many wrong keys. Try again in a few minutes.")

        def wrong(text):
            rconn.execute("INSERT INTO reseller_login_fails (ip, count, first_at) VALUES (?, ?, ?) ON CONFLICT(ip) DO UPDATE SET count = ?, first_at = ?", (fkey, fails + 1, first, fails + 1, first))
            rconn.commit()
            return refuse(200 if path == "login" else 401, text)

        usable = st["allowed"] and st["enabled"]
        right = lambda k: usable and bool(k) and hmac.compare_digest(api_hash(k), str(row["api_hash"]))
        why = "The API is switched off for this account." if not usable else "Wrong API key."
        v3 = 0
        if path == "login":
            if method != "POST":
                return refuse(405, "POST only")
            if str(body.get("username") or "").strip().lower() != str(row["username"]).lower() or not right(str(body.get("password") or "").strip()):
                return wrong(why if not usable else "Wrong username or API key.")
            v3 = 1 if h.get("x-csrf-token") else 0
            exp = now + API_SESSION_TTL
            tok = f"{exp}.{v3}.{_api_sign(row, exp, v3)}"
            c = f"3x-ui={tok}; Path=/; Max-Age={API_SESSION_TTL}; HttpOnly; SameSite=Lax" + ("; Secure" if scheme == "https" else "")
            rconn.execute("DELETE FROM reseller_login_fails WHERE ip = ?", (fkey,))
            add_log(rconn, int(row["id"]), str(row["username"]), "api_login", f"from {ip}")
            rconn.commit()
            return reply(200, {"success": True, "msg": "", "obj": None}, [("Set-Cookie", c)])
        if path in ("", "logout"):
            return reply(200, {"success": True, "msg": "Over-Panel reseller API", "obj": None})
        given = re.sub(r"^bearer\s+", "", h.get("authorization", ""), flags=re.I).strip() or h.get("x-api-key", "").strip()
        if given:
            if not right(given):
                return wrong(why)
            v3 = 1
        else:
            m = re.match(r"^(\d+)\.([01])\.([0-9a-f]{64})$", cookie.get("3x-ui", ""))
            if not (usable and m and int(m.group(1)) > now and hmac.compare_digest(m.group(3), _api_sign(row, m.group(1), m.group(2)))):
                return refuse(401, "Send the API key: Authorization: Bearer <key>" if v1 else "login first")
            v3 = int(m.group(2))
        if not _api_rate(int(row["id"])):
            return refuse(429, f"More than {API_MAX_PER_MIN} requests in a minute.")
        rconn.execute("UPDATE resellers SET api_last = ?, api_last_ip = ?, api_calls = api_calls + 1 WHERE id = ?", (now, str(ip), int(row["id"])))
        rconn.commit()
        if not bool(row["active"]):
            return refuse(403, "This reseller account is suspended.")
        pconn = connect_panel_db(readonly=False)
        if not pconn:
            return refuse(503, "Panel database unavailable")
        _API.rid = int(row["id"])
        api = ResellerApi(rconn, pconn, row, {"_host": host, "_scheme": scheme, "_ip": ip})
        try:
            if v1:
                return reply(200, api.v1(method, [urllib.parse.unquote(s) for s in path.split("/")[1:] if s], urllib.parse.parse_qs(query), body))
            return reply(200, api.xui(method, path, body, bool(v3)))
        except ApiStop as e:
            text = re.sub(r"^Client name '(.+)' already exists\.$", r"Duplicate email: \1", e.error) if not v1 else e.error
            return refuse(e.status if v1 or e.status == 404 else 200, text)
        except (TypeError, ValueError, KeyError) as e:
            return refuse(400, f"Bad request: {e}")
    finally:
        _API.rid = None
        rconn.close()
        if pconn:
            pconn.close()
# ==================== end of the API ====================


def main():
    if len(sys.argv) < 2:
        print(json.dumps({"ok": False, "error": "Missing command"}))
        sys.exit(1)
    cmd = sys.argv[1].strip().lower()
    if cmd == "sub-brand":
        print(json.dumps(sub_brand_lookup(sys.argv[2] if len(sys.argv) > 2 else ""), ensure_ascii=False).replace("<", "\\u003c"))
        return
    if cmd == "sub-page-data":
        sid_arg = sys.argv[2] if len(sys.argv) > 2 else ""
        host_arg = sys.argv[3] if len(sys.argv) > 3 else ""
        # this JSON is placed inside a <script> of a public page: keep a brand text from closing it
        print(json.dumps(sub_page_data_lookup(sid_arg, host_arg), ensure_ascii=False).replace("<", "\\u003c"))
        return
    raw_in = sys.stdin.read().strip() if not sys.stdin.isatty() else ""
    payload = safe_json_loads(raw_in, {}) if raw_in else {}
    if not isinstance(payload, dict): payload = {}

    dispatch = {
        "admin/overview": admin_overview,
        "admin/create": admin_create,
        "admin/update": admin_update,
        "admin/delete": admin_delete,
        "admin/clients": admin_reseller_clients,
        "admin/assign-clients": admin_assign_clients,
        "admin/announcements/create": admin_announcement_create,
        "admin/announcements/update": admin_announcement_update,
        "admin/announcements/delete": admin_announcement_delete,
        "auth/login": auth_login,
        "auth/logout": auth_logout,
        "portal/me": portal_me,
        "portal/client/create": portal_client_create,
        "portal/client/update": portal_client_update,
        "portal/client/delete": portal_client_delete,
        "portal/sub-template": portal_sub_template,
        "portal/branding": portal_branding_save,
        "portal/account": portal_account_update,
        "portal/2fa/setup": portal_2fa_setup,
        "portal/2fa/enable": portal_2fa_enable,
        "portal/2fa/disable": portal_2fa_disable,
    }
    if cmd == "backfill":
        rconn = connect_reseller_db()
        pconn = connect_panel_db(readonly=False)
        try:
            res = {"ok": True, **backfill_v3_clients(rconn, pconn)}
        finally:
            rconn.close()
            if pconn: pconn.close()
    elif cmd in ("enforce", "admin/sync"):
        rconn = connect_reseller_db()
        pconn = connect_panel_db(readonly=False)
        try:
            res = {"ok": True, **enforce_all_resellers(rconn, pconn)}
        finally:
            rconn.close()
            if pconn: pconn.close()
    elif cmd in dispatch:
        res = dispatch[cmd](payload)
    else:
        res = {"ok": False, "error": f"Unknown reseller command: {cmd}"}
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
