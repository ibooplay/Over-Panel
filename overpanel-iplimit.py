#!/usr/bin/env python3
"""
Over-Panel v21.12 — Tunnel-Aware Concurrent User, Real-IP & HWID Limit Engine
Solves the Iran<->Foreign tunnel IP-limit problem without ever banning the tunnel IP:
  1) Auto-detects Tunnel Peer IPs (loopback, LAN, or shared Iran server IP carrying 3+ users).
  2) Reads live Xray access.log + PROXY Protocol real IPs + HWID device records + session bursts.
  3) Enforces limitIp safely at the CLIENT level (temporary cooldown pause) instead of IP-banning Iran.
  4) Exposes live per-client session/online/device telemetry to the Over-Panel UI (/iplimit-api/).
"""
import ipaddress
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from collections import defaultdict
from datetime import datetime

DB_DIR = os.environ.get("OP_DB_FOLDER", "/etc/over-panel")
PANEL_DB = os.path.join(DB_DIR, "over-panel.db")
LIMIT_DB = os.path.join(DB_DIR, "overpanel_iplimit.db")
XRAY_CFG_CANDS = [
    "/usr/local/over-panel/bin/config.json",
    "/usr/local/x-ui/bin/config.json",
]
LOG_CANDS = [
    "/var/log/xray/access.log",
    "/usr/local/over-panel/bin/access.log",
    "/usr/local/over-panel/access.log",
    "/var/log/over-panel/access.log",
]

DEFAULT_SETTINGS = {
    "enabled": True,
    "auto_enforce": True,
    "sync_hwid_with_ip_limit": True,
    "window_seconds": 90,
    "cooldown_seconds": 300,
    "tunnel_burst_sensitivity": "balanced",  # conservative | balanced | strict
    "tunnel_ips": [],
}

LOG_RE = re.compile(
    r"^(\d{4}/\d{2}/\d{2}\s+\d{2}:\d{2}:\d{2})(?:\.\d+)?\s+"
    r"(?:from\s+)?(?:tcp:|udp:)?\[?([0-9a-fA-F:.]+)\]?:(\d+)\s+"
    r"accepted\s+(?:tcp:|udp:)?([^\s]+)\s+.*?\bemail:\s*([^\s]+)"
)


def init_limit_db():
    os.makedirs(DB_DIR, exist_ok=True)
    conn = sqlite3.connect(LIMIT_DB, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS iplimit_kv (
            k TEXT PRIMARY KEY,
            v TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS client_devices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL,
            sub_id TEXT DEFAULT '',
            hwid TEXT NOT NULL,
            device_os TEXT DEFAULT '',
            device_model TEXT DEFAULT '',
            user_agent TEXT DEFAULT '',
            last_ip TEXT DEFAULT '',
            first_seen INTEGER NOT NULL,
            last_seen INTEGER NOT NULL,
            UNIQUE(email, hwid)
        );
        CREATE TABLE IF NOT EXISTS client_strikes (
            email TEXT PRIMARY KEY,
            strikes INTEGER NOT NULL DEFAULT 0,
            last_check INTEGER NOT NULL DEFAULT 0,
            paused_until INTEGER NOT NULL DEFAULT 0,
            inbound_id INTEGER NOT NULL DEFAULT 0,
            prev_enabled INTEGER NOT NULL DEFAULT 1,
            last_reason TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS violation_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL,
            inbound_id INTEGER DEFAULT 0,
            limit_ip INTEGER DEFAULT 0,
            detected_users INTEGER DEFAULT 0,
            reason TEXT DEFAULT '',
            action TEXT DEFAULT '',
            created_at INTEGER NOT NULL
        );
    """)
    conn.commit()
    return conn


def get_settings(lconn):
    row = lconn.execute("SELECT v FROM iplimit_kv WHERE k = 'settings'").fetchone()
    cfg = dict(DEFAULT_SETTINGS)
    if row:
        try:
            loaded = json.loads(row["v"])
            if isinstance(loaded, dict):
                cfg.update(loaded)
        except Exception:
            pass
    return cfg


def save_settings(lconn, data):
    cur = get_settings(lconn)
    for k in DEFAULT_SETTINGS:
        if k in data:
            cur[k] = data[k]
    cur["window_seconds"] = max(30, min(600, int(cur.get("window_seconds", 90) or 90)))
    cur["cooldown_seconds"] = max(30, min(86400, int(cur.get("cooldown_seconds", 300) or 300)))
    if not isinstance(cur.get("tunnel_ips"), list):
        cur["tunnel_ips"] = []
    cur["tunnel_ips"] = [str(x).strip() for x in cur["tunnel_ips"] if str(x).strip()]
    lconn.execute(
        "INSERT INTO iplimit_kv(k, v) VALUES('settings', ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v",
        (json.dumps(cur, ensure_ascii=False),),
    )
    lconn.commit()
    return cur


def is_private_or_loopback(ip_str):
    try:
        ip = ipaddress.ip_address(ip_str)
        return ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_unspecified
    except Exception:
        return ip_str in ("127.0.0.1", "::1", "localhost", "")


def find_xray_access_log():
    for cfg_p in XRAY_CFG_CANDS:
        if os.path.isfile(cfg_p):
            try:
                cfg = json.load(open(cfg_p, "r", encoding="utf-8", errors="ignore"))
                acc = str((cfg.get("log") or {}).get("access") or "").strip()
                if acc and acc.lower() != "none":
                    if not os.path.isabs(acc):
                        cand = os.path.join(os.path.dirname(cfg_p), acc)
                        if os.path.isfile(cand):
                            return cand, True
                    if os.path.isfile(acc):
                        return acc, True
                    return acc, False
            except Exception:
                pass
    for c in LOG_CANDS:
        if os.path.isfile(c) and os.path.getsize(c) > 0:
            return c, True
    return "", False


def tail_lines(path, max_bytes=1024 * 1024):
    if not path or not os.path.isfile(path):
        return []
    try:
        sz = os.path.getsize(path)
        with open(path, "rb") as f:
            if sz > max_bytes:
                f.seek(sz - max_bytes)
                f.readline()  # discard partial first line
            raw = f.read()
        return raw.decode("utf-8", errors="ignore").splitlines()
    except Exception:
        return []


def load_panel_clients():
    """Load clients + limitIp + limitHwid + inbound mapping + v3 client_hwids from over-panel.db."""
    clients = {}
    sub_to_email = {}
    v3_hwids = defaultdict(list)
    if not os.path.isfile(PANEL_DB):
        return clients, sub_to_email, v3_hwids

    pconn = sqlite3.connect(PANEL_DB, timeout=10)
    pconn.row_factory = sqlite3.Row
    try:
        for row in pconn.execute("SELECT id, remark, port, protocol, settings, stream_settings FROM inbounds").fetchall():
            try:
                so = json.loads(row["settings"] or "{}")
            except Exception:
                continue
            try:
                ss = json.loads(row["stream_settings"] or "{}")
            except Exception:
                ss = {}
            sockopt = ss.get("sockopt") if isinstance(ss, dict) else {}
            accept_pp = bool(isinstance(sockopt, dict) and sockopt.get("acceptProxyProtocol"))
            for cl in (so.get("clients") or []):
                if not isinstance(cl, dict):
                    continue
                em = str(cl.get("email") or "").strip()
                if not em:
                    continue
                key = em.lower()
                sub_id = str(cl.get("subId") or "").strip()
                if sub_id:
                    sub_to_email[sub_id] = em
                clients[key] = {
                    "email": em,
                    "inbound_id": int(row["id"]),
                    "inbound_remark": str(row["remark"] or f"Inbound #{row['id']}"),
                    "port": int(row["port"] or 0),
                    "limit_ip": int(cl.get("limitIp") or 0),
                    "limit_hwid": int(cl.get("limitHwid") or 0),
                    "enable": bool(cl.get("enable", True)),
                    "sub_id": sub_id,
                    "accept_proxy_protocol": accept_pp,
                }

        # Check normalized v3.11+ clients table if present
        tbls = {r[0] for r in pconn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "clients" in tbls:
            cols = {r[1] for r in pconn.execute("PRAGMA table_info(clients)").fetchall()}
            sel_cols = [c for c in ("email", "limit_ip", "limit_hwid", "enable", "sub_id") if c in cols]
            if "email" in sel_cols:
                for r in pconn.execute(f"SELECT {', '.join(sel_cols)} FROM clients").fetchall():
                    em = str(r["email"] or "").strip()
                    if not em:
                        continue
                    key = em.lower()
                    if key not in clients:
                        clients[key] = {
                            "email": em,
                            "inbound_id": 0,
                            "inbound_remark": "",
                            "port": 0,
                            "limit_ip": int(r["limit_ip"] or 0) if "limit_ip" in sel_cols else 0,
                            "limit_hwid": int(r["limit_hwid"] or 0) if "limit_hwid" in sel_cols else 0,
                            "enable": bool(r["enable"]) if "enable" in sel_cols else True,
                            "sub_id": str(r["sub_id"] or "") if "sub_id" in sel_cols else "",
                            "accept_proxy_protocol": False,
                        }
                    else:
                        if "limit_ip" in sel_cols and int(r["limit_ip"] or 0) > 0:
                            clients[key]["limit_ip"] = int(r["limit_ip"])
                        if "limit_hwid" in sel_cols and int(r["limit_hwid"] or 0) > 0:
                            clients[key]["limit_hwid"] = int(r["limit_hwid"])
                    if clients[key].get("sub_id"):
                        sub_to_email[clients[key]["sub_id"]] = em

        if "client_hwids" in tbls:
            cols = {r[1] for r in pconn.execute("PRAGMA table_info(client_hwids)").fetchall()}
            em_col = "email" if "email" in cols else ("client_email" if "client_email" in cols else None)
            hw_col = "hwid" if "hwid" in cols else None
            if em_col and hw_col:
                for r in pconn.execute(f"SELECT * FROM client_hwids").fetchall():
                    em = str(r[em_col] or "").strip().lower()
                    hw = str(r[hw_col] or "").strip()
                    if em and hw:
                        v3_hwids[em].append({
                            "hwid": hw,
                            "device_os": str(r["device_os"] or "") if "device_os" in cols else "",
                            "device_model": str(r["device_model"] or "") if "device_model" in cols else "",
                            "source": "panel_v3",
                        })
    finally:
        pconn.close()
    return clients, sub_to_email, v3_hwids


def analyze_sessions(lconn):
    cfg = get_settings(lconn)
    window = int(cfg.get("window_seconds", 90) or 90)
    manual_tunnels = set(cfg.get("tunnel_ips") or [])
    clients, _, v3_hwids = load_panel_clients()
    log_path, log_active = find_xray_access_log()
    lines = tail_lines(log_path) if log_active else []
    now = time.time()

    # Parse recent log events
    ip_to_emails = defaultdict(set)
    email_events = defaultdict(list)  # email_low -> list of (ts, ip, src_port, dest_host)

    for ln in lines:
        if "email:" not in ln or "accepted" not in ln:
            continue
        m = LOG_RE.match(ln)
        if not m:
            continue
        ts_str, ip, src_port_s, dest, email = m.groups()
        try:
            dt = datetime.strptime(ts_str, "%Y/%m/%d %H:%M:%S")
            ts = dt.timestamp()
        except Exception:
            continue
        if now - ts > window:
            continue
        em_low = email.strip().lower()
        dest_host = dest.rsplit(":", 1)[0].lower()
        # Extract root domain family (e.g. instagram.com, google.com, telegram)
        parts = dest_host.split(".")
        dom_family = ".".join(parts[-2:]) if len(parts) >= 2 and not dest_host.replace(".", "").isdigit() else dest_host
        ip_to_emails[ip].add(em_low)
        email_events[em_low].append((ts, ip, int(src_port_s), dom_family))

    # Auto-detect tunnel peer IPs: loopback/private OR any IP shared by >= 3 distinct client emails simultaneously
    detected_tunnel_ips = set(manual_tunnels)
    for ip, ems in ip_to_emails.items():
        if is_private_or_loopback(ip) or len(ems) >= 3:
            detected_tunnel_ips.add(ip)

    # Load recorded HWID devices from our SQLite DB
    db_devices = defaultdict(list)
    for r in lconn.execute("SELECT * FROM client_devices ORDER BY last_seen DESC").fetchall():
        db_devices[r["email"].lower()].append({
            "hwid": r["hwid"],
            "device_os": r["device_os"],
            "device_model": r["device_model"],
            "last_ip": r["last_ip"],
            "last_seen": r["last_seen"],
            "source": "overpanel_sub",
        })

    # Load strikes / pause states
    strikes_map = {}
    for r in lconn.execute("SELECT * FROM client_strikes").fetchall():
        strikes_map[r["email"].lower()] = dict(r)

    sens = str(cfg.get("tunnel_burst_sensitivity") or "balanced")
    # Thresholds for estimating multiple simultaneous users behind a raw NAT/Iran tunnel (without PROXY protocol):
    # A single user's device typically opens connections to a moderate set of domains per 10s;
    # Two+ simultaneous phones produce wider disjoint port-range clusters & higher distinct domain-family velocity.
    dom_per_user = 14 if sens == "strict" else (22 if sens == "balanced" else 34)
    conn_per_user = 45 if sens == "strict" else (75 if sens == "balanced" else 115)

    sessions = {}
    all_keys = set(clients.keys()) | set(email_events.keys()) | set(db_devices.keys())
    for key in all_keys:
        cmeta = clients.get(key, {"email": key, "inbound_id": 0, "limit_ip": 0, "limit_hwid": 0, "enable": True})
        evs = email_events.get(key, [])
        real_ips = sorted({ip for _, ip, _, _ in evs if ip not in detected_tunnel_ips and not is_private_or_loopback(ip)})
        tun_evs = [e for e in evs if e[1] in detected_tunnel_ips or is_private_or_loopback(e[1])]
        is_tunneled = len(tun_evs) > 0 and len(real_ips) == 0

        # Merge unique HWID devices (panel v3 + overpanel sub tracker)
        hw_seen = {}
        for d in v3_hwids.get(key, []) + db_devices.get(key, []):
            hw_seen[d["hwid"]] = d
        devices = list(hw_seen.values())
        recent_devices = [d for d in devices if not d.get("last_seen") or (now - int(d["last_seen"])) <= 86400 * 3]

        # Estimate concurrent users behind raw tunnel if no real IPs were forwarded
        tunnel_est = 0
        if tun_evs:
            # Group into 15s sliding buckets and take median-high estimate to prevent single-page-load spikes
            buckets = defaultdict(lambda: {"doms": set(), "conns": 0})
            for ts, _, _, dom in tun_evs:
                b = int(ts // 15)
                buckets[b]["doms"].add(dom)
                buckets[b]["conns"] += 1
            est_per_bucket = []
            for bdata in buckets.values():
                e_dom = max(1, len(bdata["doms"]) // dom_per_user + (1 if len(bdata["doms"]) >= dom_per_user else 0))
                e_con = max(1, bdata["conns"] // conn_per_user + (1 if bdata["conns"] >= conn_per_user else 0))
                est_per_bucket.append(min(e_dom, e_con))
            # Only report > 1 if sustained across >= 2 buckets
            est_per_bucket.sort(reverse=True)
            tunnel_est = est_per_bucket[1] if len(est_per_bucket) >= 2 else (est_per_bucket[0] if est_per_bucket else 1)
            tunnel_est = max(1, tunnel_est)

        online = len(evs) > 0
        if real_ips:
            detected_users = len(real_ips)
            detect_method = "real_ip"
        elif is_tunneled:
            # Combine tunnel activity with active HWID count if multiple devices registered & actively connecting
            hwid_active = len(recent_devices) if len(recent_devices) > 1 else 0
            detected_users = max(tunnel_est, hwid_active)
            detect_method = "tunnel_hwid" if hwid_active >= tunnel_est and hwid_active > 1 else "tunnel_heuristic"
        else:
            detected_users = 0
            detect_method = "offline"

        st_row = strikes_map.get(key, {})
        paused_until = int(st_row.get("paused_until") or 0)
        is_paused = paused_until > int(now)
        lim = int(cmeta.get("limit_ip") or 0)

        sessions[cmeta["email"]] = {
            "email": cmeta["email"],
            "inbound_id": cmeta.get("inbound_id", 0),
            "online": online,
            "detected_users": detected_users,
            "limit_ip": lim,
            "limit_hwid": int(cmeta.get("limit_hwid") or 0),
            "exceeded": (lim > 0 and detected_users > lim),
            "real_ips": real_ips,
            "is_tunneled": is_tunneled,
            "detect_method": detect_method,
            "active_conns": len(evs),
            "devices": devices,
            "device_count": len(devices),
            "paused_until": paused_until if is_paused else 0,
            "paused_reason": st_row.get("last_reason", "") if is_paused else "",
        }

    violations = [
        dict(r)
        for r in lconn.execute("SELECT * FROM violation_logs ORDER BY id DESC LIMIT 40").fetchall()
    ]

    return {
        "ok": True,
        "settings": cfg,
        "log_path": log_path,
        "log_active": log_active,
        "tunnel_ips": sorted(detected_tunnel_ips),
        "sessions": sessions,
        "violations": violations,
        "ts": int(now),
    }


def set_client_enable_db(email, enabled):
    """Safely toggle ONLY the specific client in over-panel.db (never bans tunnel IP)."""
    if not os.path.isfile(PANEL_DB):
        return False
    pconn = sqlite3.connect(PANEL_DB, timeout=15)
    changed = False
    try:
        for row_id, raw in pconn.execute("SELECT id, settings FROM inbounds").fetchall():
            try:
                so = json.loads(raw or "{}")
            except Exception:
                continue
            cls = so.get("clients")
            if not isinstance(cls, list):
                continue
            mod = False
            for cl in cls:
                if isinstance(cl, dict) and str(cl.get("email") or "").strip().lower() == email.lower():
                    if bool(cl.get("enable", True)) != bool(enabled):
                        cl["enable"] = bool(enabled)
                        mod = True
                        changed = True
            if mod:
                pconn.execute(
                    "UPDATE inbounds SET settings = ? WHERE id = ?",
                    (json.dumps(so, indent=2, ensure_ascii=False), row_id),
                )
        pconn.execute(
            "UPDATE client_traffics SET enable = ? WHERE lower(email) = lower(?)",
            (1 if enabled else 0, email),
        )
        tbls = {r[0] for r in pconn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "clients" in tbls:
            pconn.execute(
                "UPDATE clients SET enable = ? WHERE lower(email) = lower(?)",
                (1 if enabled else 0, email),
            )
        pconn.commit()
    finally:
        pconn.close()
    return changed


def trigger_xray_soft_reload():
    """Reload Xray cleanly via panel restart only when a client pause/restore occurred."""
    try:
        subprocess.run(["systemctl", "reload-or-restart", "over-panel"], timeout=20, check=False)
    except Exception:
        pass


def cmd_enforce():
    lconn = init_limit_db()
    cfg = get_settings(lconn)
    if not cfg.get("enabled") or not cfg.get("auto_enforce"):
        return {"ok": True, "skipped": True}

    now = int(time.time())
    res = analyze_sessions(lconn)
    sessions = res["sessions"]
    need_reload = False
    actions = []

    # 1. Restore any previously paused clients whose cooldown expired
    for row in lconn.execute("SELECT * FROM client_strikes WHERE paused_until > 0 AND paused_until <= ?", (now,)).fetchall():
        em = row["email"]
        if row["prev_enabled"]:
            if set_client_enable_db(em, True):
                need_reload = True
        lconn.execute(
            "UPDATE client_strikes SET strikes = 0, paused_until = 0, last_reason = '' WHERE email = ?",
            (em,),
        )
        lconn.execute(
            "INSERT INTO violation_logs(email, inbound_id, limit_ip, detected_users, reason, action, created_at) VALUES(?,?,?,?,?,?,?)",
            (em, row["inbound_id"], 0, 0, "Cooldown finished", "auto_restored", now),
        )
        actions.append(f"restored:{em}")

    # 2. Check active violations (require 2 consecutive checks so transient bursts never false-trigger)
    cooldown = int(cfg.get("cooldown_seconds", 300) or 300)
    for em, info in sessions.items():
        lim = int(info.get("limit_ip") or 0)
        det = int(info.get("detected_users") or 0)
        if lim <= 0 or info.get("paused_until", 0) > now:
            continue
        em_low = em.lower()
        row = lconn.execute("SELECT * FROM client_strikes WHERE email = ?", (em_low,)).fetchone()
        if det > lim:
            strikes = (int(row["strikes"]) + 1) if row else 1
            reason = f"Detected {det} users (limit {lim}) via {info.get('detect_method')}"
            if strikes >= 2:
                if set_client_enable_db(em, False):
                    need_reload = True
                lconn.execute(
                    """INSERT INTO client_strikes(email, strikes, last_check, paused_until, inbound_id, prev_enabled, last_reason)
                       VALUES(?,?,?,?,?,?,?)
                       ON CONFLICT(email) DO UPDATE SET strikes=excluded.strikes, last_check=excluded.last_check,
                       paused_until=excluded.paused_until, inbound_id=excluded.inbound_id, last_reason=excluded.last_reason""",
                    (em_low, strikes, now, now + cooldown, info.get("inbound_id", 0), 1, reason),
                )
                lconn.execute(
                    "INSERT INTO violation_logs(email, inbound_id, limit_ip, detected_users, reason, action, created_at) VALUES(?,?,?,?,?,?,?)",
                    (em, info.get("inbound_id", 0), lim, det, reason, f"paused_{cooldown}s", now),
                )
                actions.append(f"paused:{em}({det}/{lim})")
            else:
                lconn.execute(
                    """INSERT INTO client_strikes(email, strikes, last_check, paused_until, inbound_id, prev_enabled, last_reason)
                       VALUES(?,?,?,?,?,?,?)
                       ON CONFLICT(email) DO UPDATE SET strikes=excluded.strikes, last_check=excluded.last_check, last_reason=excluded.last_reason""",
                    (em_low, strikes, now, 0, info.get("inbound_id", 0), 1, reason),
                )
        elif row and int(row["strikes"]) > 0 and int(row["paused_until"]) == 0:
            lconn.execute("UPDATE client_strikes SET strikes = 0, last_check = ? WHERE email = ?", (now, em_low))

    lconn.execute("DELETE FROM violation_logs WHERE id NOT IN (SELECT id FROM violation_logs ORDER BY id DESC LIMIT 200)")
    lconn.commit()
    lconn.close()

    if need_reload:
        trigger_xray_soft_reload()

    return {"ok": True, "actions": actions}


def cmd_record_sub(payload):
    """Record client device HWID on subscription fetch & check HWID limit."""
    lconn = init_limit_db()
    cfg = get_settings(lconn)
    sub_id = str(payload.get("sub_id") or "").strip()
    hwid = str(payload.get("hwid") or "").strip()
    dev_os = str(payload.get("device_os") or "").strip()[:64]
    dev_model = str(payload.get("device_model") or "").strip()[:96]
    ua = str(payload.get("user_agent") or "").strip()[:160]
    ip = str(payload.get("ip") or "").strip()[:64]
    if not sub_id or not hwid:
        lconn.close()
        return {"ok": True, "allowed": True}

    clients, sub_to_email, _ = load_panel_clients()
    email = sub_to_email.get(sub_id)
    if not email:
        lconn.close()
        return {"ok": True, "allowed": True}

    cmeta = clients.get(email.lower(), {})
    lim = int(cmeta.get("limit_hwid") or 0)
    if lim <= 0 and cfg.get("sync_hwid_with_ip_limit"):
        lim = int(cmeta.get("limit_ip") or 0)

    now = int(time.time())
    existing = lconn.execute(
        "SELECT id FROM client_devices WHERE lower(email) = lower(?) AND hwid = ?",
        (email, hwid),
    ).fetchone()
    if existing:
        lconn.execute(
            "UPDATE client_devices SET device_os=?, device_model=?, user_agent=?, last_ip=?, last_seen=? WHERE id=?",
            (dev_os, dev_model, ua, ip, now, existing["id"]),
        )
        lconn.commit()
        lconn.close()
        return {"ok": True, "allowed": True}

    cur_count = lconn.execute(
        "SELECT COUNT(*) FROM client_devices WHERE lower(email) = lower(?)",
        (email,),
    ).fetchone()[0]

    if cfg.get("enabled") and lim > 0 and cur_count >= lim:
        lconn.execute(
            "INSERT INTO violation_logs(email, inbound_id, limit_ip, detected_users, reason, action, created_at) VALUES(?,?,?,?,?,?,?)",
            (email, cmeta.get("inbound_id", 0), lim, cur_count + 1, f"Extra HWID device ({dev_model or hwid[:10]})", "sub_hwid_blocked", now),
        )
        lconn.commit()
        lconn.close()
        return {"ok": True, "allowed": False, "reason": f"Device limit reached ({cur_count}/{lim})"}

    lconn.execute(
        "INSERT OR IGNORE INTO client_devices(email, sub_id, hwid, device_os, device_model, user_agent, last_ip, first_seen, last_seen) VALUES(?,?,?,?,?,?,?,?,?)",
        (email, sub_id, hwid, dev_os, dev_model, ua, ip, now, now),
    )
    lconn.commit()
    lconn.close()
    return {"ok": True, "allowed": True}


def cmd_clear_devices(payload):
    email = str(payload.get("email") or "").strip()
    if not email:
        return {"ok": False, "error": "email required"}
    lconn = init_limit_db()
    lconn.execute("DELETE FROM client_devices WHERE lower(email) = lower(?)", (email,))
    lconn.execute("DELETE FROM client_strikes WHERE lower(email) = lower(?)", (email,))
    lconn.commit()
    lconn.close()
    # Also clear v3 client_hwids if present
    if os.path.isfile(PANEL_DB):
        pconn = sqlite3.connect(PANEL_DB, timeout=10)
        try:
            tbls = {r[0] for r in pconn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "client_hwids" in tbls:
                cols = {r[1] for r in pconn.execute("PRAGMA table_info(client_hwids)").fetchall()}
                em_col = "email" if "email" in cols else ("client_email" if "client_email" in cols else None)
                if em_col:
                    pconn.execute(f"DELETE FROM client_hwids WHERE lower({em_col}) = lower(?)", (email,))
                    pconn.commit()
        finally:
            pconn.close()
    set_client_enable_db(email, True)
    return {"ok": True, "email": email}


def cmd_enable_access_log():
    """Ensure Xray access.log is enabled in over-panel.db xrayTemplateConfig so tunnel session detection works."""
    if not os.path.isfile(PANEL_DB):
        return {"ok": False, "error": "over-panel.db not found"}
    os.makedirs("/var/log/xray", exist_ok=True)
    log_file = "/var/log/xray/access.log"
    if not os.path.exists(log_file):
        open(log_file, "a").close()
    pconn = sqlite3.connect(PANEL_DB, timeout=15)
    try:
        row = pconn.execute("SELECT value FROM settings WHERE key = 'xrayTemplateConfig'").fetchone()
        if not row:
            return {"ok": False, "error": "xrayTemplateConfig setting not found"}
        cfg = json.loads(row[0] or "{}")
        if not isinstance(cfg.get("log"), dict):
            cfg["log"] = {}
        cfg["log"]["access"] = log_file
        if not cfg["log"].get("loglevel") or cfg["log"]["loglevel"] == "none":
            cfg["log"]["loglevel"] = "warning"
        pconn.execute(
            "UPDATE settings SET value = ? WHERE key = 'xrayTemplateConfig'",
            (json.dumps(cfg, indent=2, ensure_ascii=False),),
        )
        pconn.commit()
    finally:
        pconn.close()
    trigger_xray_soft_reload()
    return {"ok": True, "log_path": log_file}


def cmd_toggle_proxy_protocol(payload):
    """Enable/Disable acceptProxyProtocol on an inbound in over-panel.db for exact real-IP behind FRP/HAProxy/Nginx tunnels."""
    inb_id = int(payload.get("inbound_id") or 0)
    enable_pp = bool(payload.get("enable", True))
    if inb_id <= 0 or not os.path.isfile(PANEL_DB):
        return {"ok": False, "error": "invalid inbound_id"}
    pconn = sqlite3.connect(PANEL_DB, timeout=15)
    try:
        row = pconn.execute("SELECT stream_settings FROM inbounds WHERE id = ?", (inb_id,)).fetchone()
        if not row:
            return {"ok": False, "error": "inbound not found"}
        ss = json.loads(row[0] or "{}")
        if not isinstance(ss.get("sockopt"), dict):
            ss["sockopt"] = {}
        ss["sockopt"]["acceptProxyProtocol"] = enable_pp
        pconn.execute(
            "UPDATE inbounds SET stream_settings = ? WHERE id = ?",
            (json.dumps(ss, indent=2, ensure_ascii=False), inb_id),
        )
        pconn.commit()
    finally:
        pconn.close()
    trigger_xray_soft_reload()
    return {"ok": True, "inbound_id": inb_id, "acceptProxyProtocol": enable_pp}


def main():
    action = (sys.argv[1] if len(sys.argv) > 1 else "sessions").strip().lower()
    raw_in = ""
    if not sys.stdin.isatty():
        try:
            raw_in = sys.stdin.read()
        except Exception:
            raw_in = ""
    payload = {}
    if raw_in.strip():
        try:
            payload = json.loads(raw_in)
        except Exception:
            payload = {}

    if action == "sessions":
        lconn = init_limit_db()
        out = analyze_sessions(lconn)
        lconn.close()
    elif action == "enforce":
        out = cmd_enforce()
    elif action == "save-settings":
        lconn = init_limit_db()
        out = {"ok": True, "settings": save_settings(lconn, payload)}
        lconn.close()
    elif action == "clear-devices":
        out = cmd_clear_devices(payload)
    elif action == "record-sub":
        out = cmd_record_sub(payload)
    elif action == "enable-access-log":
        out = cmd_enable_access_log()
    elif action == "toggle-proxy-protocol":
        out = cmd_toggle_proxy_protocol(payload)
    else:
        out = {"ok": False, "error": f"unknown action: {action}"}

    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
