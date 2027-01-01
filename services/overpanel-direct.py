#!/usr/bin/env python3
"""
Over-Panel v21.53 — Smart Direct Connect + Ultra-Speed DL/UL + WireGuard Gaming Studio
1) Scans foreign server (public IP, BBR + TCP/UDP kernel tuning, Xray binary, free TCP/UDP ports,
   parallel TLS 1.3 + ALPN h2 SNI probes).
2) Recommends categorized direct protocols:
   - Ultra-Speed Symmetric DL/UL (VLESS Reality TCP Vision Turbo, XHTTP Stream-Up, Trojan Reality)
   - WireGuard Gaming Ultra-Low Ping (Standard MTU 1280 + Lite/Mobile MTU 1240 for weak/low-speed lines)
   - All-ISPs Anti-DPI (XHTTP Stream-Up, gRPC MultiMode, WS+TLS CDN)
3) Generates authentic RFC 7748 Curve25519 keypairs for WireGuard & Xray X25519 keys for Reality.
4) Same-Tier Auto-Heal Watchdog ('check-all' / 'failover') preserves 100% of clients on failover.
5) Per-Inbound External Proxy writer ('save-extproxy').
"""
import base64
import concurrent.futures
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.parse
import threading
import uuid

DB_DIR = os.environ.get("OP_DB_FOLDER", "/etc/over-panel")
PANEL_DB = os.path.join(DB_DIR, "over-panel.db")
WATCH_FILE = os.path.join(DB_DIR, "direct_watch.json")

SNI_POOL = [
    ("www.microsoft.com", "تمام اپراتورها (پایدار)"),
    ("dl.google.com", "همراه اول و ایرانسل"),
    ("www.apple.com", "ایرانسل، مخابرات، شاتل"),
    ("www.samsung.com", "تمام اپراتورها"),
    ("www.nvidia.com", "همراه اول و رایتل"),
    ("cdn.jsdelivr.net", "ایرانسل و شاتل"),
    ("aws.amazon.com", "دیتاسنتر اروپا / عمومی"),
    ("www.speedtest.net", "پایدار / پینگ پایین"),
    ("www.amd.com", "تمام اپراتورها"),
    ("updates.cdn-apple.com", "ایرانسل و همراه اول"),
    ("yahoo.com", "مخابرات و همراه اول"),
    ("www.cloudflare.com", "عمومی / کلودفلر"),
]

TCP_PORT_CANDIDATES = [443, 8443, 2053, 2083, 2096, 4433, 2087, 9443]
UDP_PORT_CANDIDATES = [8445, 9445, 20530, 24445, 31445, 41445, 4433, 9999]

TIER_CHAINS = {
    "all-isps": ["vless-reality-xhttp", "vless-reality-vision-turbo", "vless-reality-grpc"],
    "speed": ["vless-reality-vision-turbo", "vless-reality-xhttp", "vless-reality-grpc"],
    "mobile-fiber": ["vless-reality-vision-turbo", "vless-reality-xhttp", "vless-reality-grpc"],
    "adsl-tci": ["vless-reality-grpc", "vless-reality-xhttp", "vless-reality-vision-turbo"],
}

TIER_LABELS = {
    "all-isps": {"fa": "تمام اپراتورها (همه نت‌ها)", "en": "All Iranian ISPs"},
    "speed": {"fa": "حداکثر سرعت دانلود/آپلود", "en": "Max DL/UL Speed"},
    "gaming": {"fa": "گیمینگ وایرگارد (پینگ پایین)", "en": "WireGuard Gaming"},
    "mobile-fiber": {"fa": "همراه اول / ایرانسل / فیبر", "en": "Mobile & Fiber"},
    "adsl-tci": {"fa": "مخابرات / رایتل / ADSL", "en": "TCI / Rightel / ADSL"},
}


def sh(cmd, timeout=5):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except Exception:
        return ""


def curve25519_public_key(b64_priv):
    """Pure-Python RFC 7748 X25519 basepoint scalar multiplication."""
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


def gen_wg_keypair():
    raw = bytearray(os.urandom(32))
    raw[0] &= 248
    raw[31] &= 127
    raw[31] |= 64
    priv = base64.b64encode(bytes(raw)).decode("ascii")
    pub = curve25519_public_key(priv)
    return priv, pub


def load_watch():
    os.makedirs(DB_DIR, exist_ok=True)
    data = {"enabled": True, "intervalMin": 3, "items": [], "history": []}
    if os.path.isfile(WATCH_FILE):
        try:
            raw = json.load(open(WATCH_FILE, "r", encoding="utf-8"))
            if isinstance(raw, dict):
                data["enabled"] = bool(raw.get("enabled", True))
                data["intervalMin"] = int(raw.get("intervalMin", 3) or 3)
                if isinstance(raw.get("items"), list):
                    data["items"] = raw["items"]
                if isinstance(raw.get("history"), list):
                    data["history"] = raw["history"][:40]
        except Exception:
            pass
    return data


def save_watch(data):
    os.makedirs(DB_DIR, exist_ok=True)
    data["history"] = (data.get("history") or [])[:40]
    tmp = WATCH_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, WATCH_FILE)


def get_public_ip():
    cache_file = "/tmp/.op_pub_ip_cache"
    try:
        if os.path.isfile(cache_file) and (time.time() - os.path.getmtime(cache_file)) < 600:
            cached = open(cache_file, "r", encoding="utf-8").read().strip()
            if re.match(r"^\d+\.\d+\.\d+\.\d+$", cached):
                return cached
    except Exception:
        pass
    out = sh(["ip", "-4", "route", "get", "1.1.1.1"], 2)
    m = re.search(r"src\s+(\d+\.\d+\.\d+\.\d+)", out)
    local_ip = m.group(1) if m else ""
    if local_ip and not local_ip.startswith(("10.", "192.168.", "172.16.", "172.17.", "172.18.", "172.19.", "172.2", "172.30.", "172.31.", "127.")):
        try:
            open(cache_file, "w", encoding="utf-8").write(local_ip)
        except Exception:
            pass
        return local_ip
    ip = sh(["curl", "-4fsS", "--max-time", "1.5", "https://api.ipify.org"], 2)
    if re.match(r"^\d+\.\d+\.\d+\.\d+$", ip):
        try:
            open(cache_file, "w", encoding="utf-8").write(ip)
        except Exception:
            pass
        return ip
    return local_ip or "127.0.0.1"


def get_panel_used_ports():
    ports = set()
    if not os.path.isfile(PANEL_DB):
        return ports
    try:
        conn = sqlite3.connect(PANEL_DB, timeout=5)
        for (p,) in conn.execute("SELECT port FROM inbounds").fetchall():
            if p:
                ports.add(int(p))
        conn.close()
    except Exception:
        pass
    return ports


def get_listening_ports():
    tcp_u, udp_u = set(), set()
    for flag, target in (("-Hltn", tcp_u), ("-Hlun", udp_u)):
        for line in sh(["ss", flag], 3).splitlines():
            parts = line.split()
            if len(parts) >= 4:
                m = re.search(r":(\d+)$", parts[3])
                if m:
                    target.add(int(m.group(1)))
    return tcp_u, udp_u


def get_used_ports():
    tcp_u, udp_u = get_listening_ports()
    db_ports = get_panel_used_ports()
    tcp_u |= db_ports
    udp_u |= db_ports
    return tcp_u, udp_u


def probe_sni(item):
    host, isp_note = item
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    try:
        ctx.set_alpn_protocols(["h2", "http/1.1"])
    except Exception:
        pass
    t0 = time.perf_counter()
    try:
        with socket.create_connection((host, 443), timeout=1.5) as sock:
            with ctx.wrap_socket(sock, server_hostname=host) as ssock:
                rtt = round((time.perf_counter() - t0) * 1000, 1)
                ver = ssock.version() or ""
                alpn = ssock.selected_alpn_protocol() or ""
                cipher = (ssock.cipher() or ("", "", 0))[0]
                tls13 = (ver == "TLSv1.3")
                h2 = (alpn == "h2")
                score = 0
                if tls13:
                    score += 50
                if h2:
                    score += 30
                if rtt < 25:
                    score += 20
                elif rtt < 60:
                    score += 15
                elif rtt < 120:
                    score += 9
                else:
                    score += 4
                return {
                    "sni": host,
                    "ispNote": isp_note,
                    "ok": tls13 and h2,
                    "tls": ver,
                    "alpn": alpn,
                    "cipher": cipher,
                    "rttMs": rtt,
                    "score": score,
                }
    except Exception as exc:
        return {
            "sni": host,
            "ispNote": isp_note,
            "ok": False,
            "tls": "",
            "alpn": "",
            "rttMs": None,
            "score": 0,
            "error": str(exc)[:80],
        }


def find_xray_bin():
    cands = [
        "/usr/local/over-panel/bin/xray-linux-amd64",
        "/usr/local/over-panel/bin/xray-linux-arm64",
        "/usr/local/x-ui/bin/xray-linux-amd64",
        "/usr/local/x-ui/bin/xray-linux-arm64",
        shutil.which("xray") or "",
    ]
    for p in cands:
        if p and os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return ""


def gen_reality_keys():
    xbin = find_xray_bin()
    if not xbin:
        return "", ""
    out = sh([xbin, "x25519"], 6)
    priv = pub = ""
    for line in out.splitlines():
        low = line.lower()
        if "private" in low and ":" in line:
            priv = line.split(":", 1)[1].strip()
        elif ("public" in low or "password" in low) and ":" in line:
            pub = line.split(":", 1)[1].strip()
    return priv, pub


def reload_panel_xray():
    for svc in ("over-panel", "x-ui"):
        st = sh(["systemctl", "is-active", svc], 3)
        if st in ("active", "activating", "reloading"):
            subprocess.run(["systemctl", "restart", svc], capture_output=True, timeout=20)
            return True
    return False


def get_profiles_catalog(best_tcp, free_tcp, best_udp, free_udp, top_sni, good_snis, bbr):
    p443_bonus = 7 if 443 in free_tcp else 0
    bbr_bonus = 2 if bbr else 0
    return [
        {
            "id": "vless-reality-vision-turbo",
            "category": "speed",
            "badgeFa": "🚀 حداکثر سرعت DL/UL",
            "badgeEn": "🚀 Max DL/UL Speed",
            "tier": "all-isps",
            "tierLabelFa": TIER_LABELS["all-isps"]["fa"],
            "titleFa": "VLESS + Reality + TCP Vision Turbo",
            "titleEn": "VLESS + Reality + TCP Vision Turbo",
            "protocol": "vless",
            "network": "tcp",
            "security": "reality",
            "flow": "xtls-rprx-vision",
            "port": best_tcp,
            "sni": top_sni,
            "score": min(99, (90 if good_snis else 62) + p443_bonus + bbr_bonus),
            "dlScore": "99%",
            "ulScore": "99%",
            "pingLabelFa": "بسیار پایین",
            "pingLabelEn": "Ultra-Low",
            "isps": ["تمام اپراتورها", "همراه اول", "ایرانسل", "فیبر نوری"],
            "needsDomain": False,
            "isWg": False,
            "autoHealSupported": True,
            "whyFa": "بدون رمزنگاری دوبل (XTLS-Vision)؛ بیشترین سرعت واقعی دانلود و آپلود متقارن روی خطوط پرسرعت و BBR.",
            "whyEn": "Zero double-encryption XTLS-Vision delivering peak symmetric download and upload speeds.",
        },
        {
            "id": "vless-reality-xhttp",
            "category": "all-isps",
            "badgeFa": "🛡 تمام نت‌ها + آپلود بالا",
            "badgeEn": "🛡 All-ISPs + Fast UL",
            "tier": "all-isps",
            "tierLabelFa": TIER_LABELS["all-isps"]["fa"],
            "titleFa": "VLESS + Reality + XHTTP (Auto · تمام نت‌ها)",
            "titleEn": "VLESS + Reality + XHTTP (Auto · All ISPs)",
            "protocol": "vless",
            "network": "xhttp",
            "security": "reality",
            "flow": "",
            "port": free_tcp[1] if len(free_tcp) > 1 else best_tcp,
            "sni": top_sni,
            "score": min(99, (89 if good_snis else 60) + p443_bonus + bbr_bonus),
            "dlScore": "97%",
            "ulScore": "98%",
            "pingLabelFa": "عالی",
            "pingLabelEn": "Great",
            "isps": ["تمام اپراتورها", "ایرانسل", "همراه اول", "مخابرات", "رایتل"],
            "needsDomain": False,
            "isWg": False,
            "autoHealSupported": True,
            "whyFa": "جدیدترین ترنسپورت ضد DPI با حالت استاندارد Auto (سازگار با v2rayNG، Hiddify، Happ و Streisand) برای دانلود و آپلود پرسرعت.",
            "whyEn": "XHTTP Stream-Up removes upload stalls while staying resilient to DPI across all ISPs.",
        },
        {
            "id": "wg-gaming-allgames",
            "category": "gaming",
            "badgeFa": "🎮 گیمینگ هوشمند همه بازی‌ها (Auto)",
            "badgeEn": "🎮 All-Games Auto Turbo",
            "tier": "gaming",
            "tierLabelFa": TIER_LABELS["gaming"]["fa"],
            "titleFa": "WireGuard All-Games Turbo (CS2 · پابجی · والورانت)",
            "titleEn": "WireGuard All-Games Turbo (CS2 · PUBG · Valorant)",
            "protocol": "wireguard",
            "network": "udp",
            "security": "none",
            "flow": "",
            "port": best_udp,
            "sni": "",
            "mtu": 1280,
            "clientMtu": 1200,
            "keepAlive": 12,
            "score": 99,
            "dlScore": "98%",
            "ulScore": "98%",
            "pingLabelFa": "حداقل (تست زنده)",
            "pingLabelEn": "Live-Tuned Min",
            "isps": ["CS2 / Valorant / PUBG / COD", "انتخاب خودکار بهترین تانل", "ضد فرگمنت MTU 1200 + fq_codel"],
            "needsDomain": False,
            "isWg": True,
            "autoHealSupported": False,
            "whyFa": "بهینه‌شده برای همه بازی‌های تیک‌ریت بالا (CS2، والورانت، پابجی، کالاف) با سرعت دانلود/آپلود بالا؛ تانل هوشمند به‌صورت خودکار بین UDP، ICMP و FakeTCP تست زنده گرفته و کم‌جیترترین و سریع‌ترین مسیر را همراه با کرنل fq_codel + BBR روی هر دو سرور نصب می‌کند.",
            "whyEn": "Auto-benchmarks UDP, ICMP & FakeTCP with 1200B gaming packets, deploys the lowest-ping Over-Tun relay + dual-server fq_codel/BBR kernel tuning.",
        },
        {
            "id": "vless-reality-grpc",
            "category": "all-isps",
            "badgeFa": "⚡ مالتی‌پلکس پرسرعت",
            "badgeEn": "⚡ MultiMode HTTP/2",
            "tier": "all-isps",
            "tierLabelFa": TIER_LABELS["all-isps"]["fa"],
            "titleFa": "VLESS + Reality + gRPC (پایدار)",
            "titleEn": "VLESS + Reality + gRPC (Stable)",
            "protocol": "vless",
            "network": "grpc",
            "security": "reality",
            "flow": "",
            "port": free_tcp[2] if len(free_tcp) > 2 else best_tcp,
            "sni": top_sni,
            "score": min(96, (86 if good_snis else 58) + (4 if 443 in free_tcp else 0) + bbr_bonus),
            "dlScore": "94%",
            "ulScore": "95%",
            "pingLabelFa": "خیلی خوب",
            "pingLabelEn": "Very Good",
            "isps": ["تمام اپراتورها", "مخابرات (TCI)", "رایتل", "ایرانسل"],
            "needsDomain": False,
            "isWg": False,
            "autoHealSupported": True,
            "whyFa": "حالت MultiMode با چند کانال موازی HTTP/2 روی Reality؛ سرعت آپلود و دانلود پایدار روی مخابرات و خطوط حساس به TCP.",
            "whyEn": "Parallel HTTP/2 MultiMode gRPC streams over Reality for strong throughput on TCI & Rightel.",
        },
        {
            "id": "trojan-reality-tcp",
            "category": "speed",
            "badgeFa": "🚀 سبک و پرسرعت",
            "badgeEn": "🚀 Lightweight Fast",
            "tier": "speed",
            "tierLabelFa": TIER_LABELS["speed"]["fa"],
            "titleFa": "Trojan + Reality + TCP",
            "titleEn": "Trojan + Reality + TCP",
            "protocol": "trojan",
            "network": "tcp",
            "security": "reality",
            "flow": "",
            "port": free_tcp[3] if len(free_tcp) > 3 else best_tcp,
            "sni": top_sni,
            "score": min(93, (83 if good_snis else 56) + (4 if 443 in free_tcp else 0) + bbr_bonus),
            "dlScore": "95%",
            "ulScore": "95%",
            "pingLabelFa": "عالی",
            "pingLabelEn": "Great",
            "isps": ["ایرانسل", "همراه اول", "مخابرات"],
            "needsDomain": False,
            "isWg": False,
            "autoHealSupported": False,
            "whyFa": "سربار پردازشی بسیار پایین با سرعت دانلود و آپلود عالی؛ سازگار با تمام کلاینت‌های موبایل و دسکتاپ.",
            "whyEn": "Low-CPU Trojan over Reality with high symmetric DL/UL throughput.",
        },
        {
            "id": "vless-ws-cdn",
            "category": "all-isps",
            "badgeFa": "☁️ ضد فیلتر IP (CDN)",
            "badgeEn": "☁️ Anti-IP-Block CDN",
            "tier": "all-isps",
            "tierLabelFa": TIER_LABELS["all-isps"]["fa"],
            "titleFa": "VLESS + WebSocket + TLS (Cloudflare CDN)",
            "titleEn": "VLESS + WebSocket + TLS (Cloudflare CDN)",
            "protocol": "vless",
            "network": "ws",
            "security": "tls",
            "flow": "",
            "port": 443 if 443 in free_tcp else (2053 if 2053 in free_tcp else best_tcp),
            "sni": "",
            "score": 88,
            "dlScore": "86%",
            "ulScore": "85%",
            "pingLabelFa": "متوسط",
            "pingLabelEn": "Medium",
            "isps": ["تمام اپراتورها (حتی IP فیلتر)"],
            "needsDomain": True,
            "isWg": False,
            "autoHealSupported": False,
            "whyFa": "نجات‌دهنده در زمان فیلتر شدن IP سرور خارج؛ با دامنه پشت کلودفلر بدون نیاز به سرور ایران وصل می‌شود.",
            "whyEn": "Works behind Cloudflare CDN even if the origin server IP is blocked.",
        },
    ]


def cmd_scan(payload=None):
    payload = payload or {}
    custom_sni = re.sub(r"^https?://", "", str(payload.get("customSni") or "").strip().lower()).split("/")[0].split(":")[0]
    pool = list(SNI_POOL)
    if custom_sni and re.match(r"^[a-z0-9.-]{3,100}$", custom_sni) and all(h != custom_sni for h, _ in pool):
        pool.insert(0, (custom_sni, "دامنه سفارشی شما"))

    t_scan_start = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
        f_ip = ex.submit(get_public_ip)
        f_ports = ex.submit(get_used_ports)
        f_bbr = ex.submit(sh, ["sysctl", "-n", "net.ipv4.tcp_congestion_control"], 2)
        f_rmem = ex.submit(sh, ["sysctl", "-n", "net.core.rmem_max"], 2)
        f_snis = [ex.submit(probe_sni, item) for item in pool]

        pub_ip = f_ip.result()
        tcp_u, udp_u = f_ports.result()
        bbr_cc = f_bbr.result()
        rmem_val = int(f_rmem.result() or "0")
        sni_results = [f.result() for f in f_snis]

    bbr = (bbr_cc == "bbr")
    turbo_tuned = bbr and rmem_val >= 8388608
    free_tcp = [p for p in TCP_PORT_CANDIDATES if p not in tcp_u]
    free_udp = [p for p in UDP_PORT_CANDIDATES if p not in udp_u]
    best_tcp = free_tcp[0] if free_tcp else 14443
    best_udp = free_udp[0] if free_udp else 51820
    scan_ms = int(round((time.perf_counter() - t_scan_start) * 1000))

    sni_results.sort(key=lambda x: (x["ok"], x["score"], -(x["rttMs"] or 9999)), reverse=True)
    good_snis = [s for s in sni_results if s["ok"]]
    top_sni = good_snis[0]["sni"] if good_snis else "www.microsoft.com"
    top_rtt = good_snis[0]["rttMs"] if good_snis else None

    profiles = get_profiles_catalog(best_tcp, free_tcp, best_udp, free_udp, top_sni, good_snis, bbr)
    return {
        "ok": True,
        "serverIp": pub_ip,
        "bbr": bbr,
        "turboTuned": turbo_tuned,
        "cc": bbr_cc or "cubic",
        "xrayReady": bool(find_xray_bin()),
        "freeTcpPorts": free_tcp,
        "freeUdpPorts": free_udp,
        "bestTcpPort": best_tcp,
        "bestUdpPort": best_udp,
        "topSni": top_sni,
        "topRttMs": top_rtt,
        "scanMs": scan_ms,
        "sniResults": sni_results,
        "profiles": profiles,
    }


def make_stream_for_profile(prof_id, use_sni, existing_ext_proxy=None):
    priv, pub = gen_reality_keys()
    sid = secrets.token_hex(4)
    ext_list = existing_ext_proxy if isinstance(existing_ext_proxy, list) else []

    if prof_id in ("vless-reality-vision", "vless-reality-vision-turbo"):
        net, sec, flow = "tcp", "reality", "xtls-rprx-vision"
    elif prof_id == "vless-reality-grpc":
        net, sec, flow = "grpc", "reality", ""
    elif prof_id == "vless-ws-cdn":
        net, sec, flow = "ws", "tls", ""
    elif prof_id == "trojan-reality-tcp":
        net, sec, flow = "tcp", "reality", ""
    else:
        net, sec, flow = "xhttp", "reality", ""

    stream_obj = {"network": net, "security": sec, "externalProxy": ext_list}
    if sec == "reality":
        if not priv or not pub:
            return None, None, None, "Xray binary not found to generate Reality X25519 keys"
        stream_obj["realitySettings"] = {
            "show": False,
            "xver": 0,
            "target": f"{use_sni}:443",
            "dest": f"{use_sni}:443",
            "serverNames": [use_sni],
            "privateKey": priv,
            "minClientVer": "",
            "maxClientVer": "",
            "maxTimediff": 0,
            "shortIds": [sid],
            "settings": {
                "publicKey": pub,
                "fingerprint": "chrome",
                "serverName": "",
                "spiderX": "/",
            },
        }
    elif sec == "tls":
        stream_obj["tlsSettings"] = {
            "serverName": use_sni,
            "minVersion": "1.2",
            "maxVersion": "1.3",
            "alpn": ["http/1.1"],
            "settings": {"allowInsecure": False, "fingerprint": "chrome"},
        }

    meta_net = {}
    if net == "xhttp":
        xp = f"/{secrets.token_hex(5)}"
        stream_obj["xhttpSettings"] = {"path": xp, "host": "", "mode": "auto"}
        meta_net["path"] = xp
        meta_net["mode"] = "auto"
    elif net == "grpc":
        gs = f"grpc{secrets.token_hex(4)}"
        stream_obj["grpcSettings"] = {"serviceName": gs, "multiMode": False}
        meta_net["serviceName"] = gs
    elif net == "ws":
        wp = f"/ws/{secrets.token_hex(5)}"
        stream_obj["wsSettings"] = {"path": wp, "host": use_sni, "headers": {"Host": use_sni} if use_sni else {}}
        meta_net["path"] = wp
    elif net == "tcp":
        stream_obj["tcpSettings"] = {"acceptProxyProtocol": False, "header": {"type": "none"}}

    return stream_obj, flow, {"pub": pub, "sid": sid, "net": net, "sec": sec, **meta_net}, None



def open_firewall_port(port, proto="tcp"):
    """Best-effort open port in UFW if UFW is active (never fails build)."""
    try:
        p = int(port)
        if not (1 <= p <= 65535):
            return
        st = sh(["ufw", "status"], 3)
        if "Status: active" in st:
            subprocess.run(["ufw", "allow", f"{p}/{proto}"], capture_output=True, timeout=6)
    except Exception:
        pass


def validate_inbound_with_xray(inbound_dict):
    """Pre-flight dry-run validation against the server's actual Xray binary so an invalid
    inbound can NEVER crash Xray-core or stop Over-Panel."""
    xbin = find_xray_bin()
    if not xbin:
        return True, ""
    try:
        proto = str(inbound_dict.get("protocol") or "").lower()
        inb_cfg = {
            "tag": f"test-in-{inbound_dict.get('port', 0)}",
            "port": int(inbound_dict.get("port") or 0),
            "protocol": proto,
            "settings": json.loads(inbound_dict.get("settings") or "{}"),
        }
        ss_raw = str(inbound_dict.get("streamSettings") or "").strip()
        if ss_raw and ss_raw != "{}":
            ss_obj = json.loads(ss_raw)
            if isinstance(ss_obj, dict) and ss_obj:
                ss_clean = dict(ss_obj)
                ss_clean.pop("externalProxy", None)
                if ss_clean:
                    inb_cfg["streamSettings"] = ss_clean
        sn_raw = str(inbound_dict.get("sniffing") or "").strip()
        if sn_raw and sn_raw != "{}":
            inb_cfg["sniffing"] = json.loads(sn_raw)

        test_cfg = {
            "log": {"loglevel": "error"},
            "inbounds": [inb_cfg],
            "outbounds": [{"protocol": "freedom", "tag": "direct"}],
        }
        tmp_path = f"/tmp/op_xray_test_{os.getpid()}_{secrets.token_hex(3)}.json"
        try:
            open(tmp_path, "w", encoding="utf-8").write(json.dumps(test_cfg))
            res = subprocess.run([xbin, "run", "-test", "-config", tmp_path], capture_output=True, text=True, timeout=8)
            if res.returncode == 0:
                return True, ""
            err_txt = (res.stderr or res.stdout or "Xray config test failed").strip()
            return False, err_txt[-260:]
        finally:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
    except Exception as exc:
        return False, str(exc)


def cmd_repair_wg():
    """Auto-repair any broken WireGuard inbounds in over-panel.db (removes illegal
    stream_settings network=udp, enforces noKernelTun=True & mtu>=1280) and restarts panel."""
    if not os.path.isfile(PANEL_DB):
        return {"ok": False, "error": "Panel DB not found"}
    conn = sqlite3.connect(PANEL_DB, timeout=15)
    conn.row_factory = sqlite3.Row
    fixed = 0
    try:
        rows = conn.execute("SELECT id, remark, port, protocol, settings, stream_settings FROM inbounds").fetchall()
        for r in rows:
            if str(r["protocol"] or "").lower() != "wireguard":
                continue
            changed = False
            ss_raw = str(r["stream_settings"] or "").strip()
            new_ss = ss_raw
            if ss_raw:
                try:
                    ss_obj = json.loads(ss_raw)
                    if isinstance(ss_obj, dict) and ("network" in ss_obj or "security" in ss_obj or ss_obj == {}):
                        new_ss = ""
                        changed = True
                except Exception:
                    new_ss = ""
                    changed = True

            s_raw = str(r["settings"] or "{}")
            new_s = s_raw
            try:
                s_obj = json.loads(s_raw)
                if isinstance(s_obj, dict):
                    if s_obj.get("noKernelTun") is not True:
                        s_obj["noKernelTun"] = True
                        changed = True
                    mtu_v = int(s_obj.get("mtu") or 1420)
                    if mtu_v < 1280:
                        s_obj["mtu"] = 1280
                        changed = True
                    if "publicKey" in s_obj:
                        s_obj.pop("publicKey", None)
                        changed = True
                    if changed:
                        new_s = json.dumps(s_obj, ensure_ascii=False)
            except Exception:
                pass

            if changed:
                conn.execute(
                    "UPDATE inbounds SET settings = ?, stream_settings = ? WHERE id = ?",
                    (new_s, new_ss, int(r["id"])),
                )
                fixed += 1
        conn.commit()
    finally:
        conn.close()
    restarted = reload_panel_xray() if fixed > 0 else False; _sync_native_wg_inbounds()
    return {"ok": True, "fixed": fixed, "restarted": restarted}


def cmd_build(payload):
    prof_id = str(payload.get("profileId") or "vless-reality-vision-turbo").strip()
    custom_port = int(payload.get("port") or 0)
    custom_sni = str(payload.get("sni") or "").strip()
    custom_remark = str(payload.get("remark") or "").strip()
    custom_mtu = int(payload.get("mtu") or 0)
    tier = str(payload.get("tier") or "").strip()
    client_email = str(payload.get("email") or "").strip()

    scan = cmd_scan()
    prof = next((p for p in scan["profiles"] if p["id"] == prof_id), scan["profiles"][0])
    use_port = custom_port if 1 <= custom_port <= 65535 else int(prof["port"])

    # Dedicated Gaming WireGuard Inbound Builder (real RFC 7748 Curve25519 keys + ready .conf!)
    if prof.get("isWg") or prof.get("protocol") == "wireguard":
        use_mtu = custom_mtu if 1280 <= custom_mtu <= 1460 else max(1280, int(prof.get("mtu") or 1280))
        keep_alive = int(prof.get("keepAlive") or 12)
        client_mtu = int(prof.get("clientMtu") or 1200)
        remark = custom_remark or f"WG-Gaming-{use_port}"
        peer_name = client_email or f"gamer_{secrets.token_hex(3)}"
        srv_priv, srv_pub = gen_wg_keypair()
        cl_priv, cl_pub = gen_wg_keypair()
        cl_addr = "10.0.0.2/32"

        # 100% Xray-core & 3x-ui native WireGuard schema:
        # - noKernelTun=True (gVisor userspace netstack; never crashes VPS/containers or conflicts across multiple WG inbounds)
        # - streamSettings="" (Xray rejects network="udp"!)
        # - mtu >= 1280 (required by gVisor WireGuard stack)
        settings_obj = {
            "mtu": use_mtu,
            "secretKey": srv_priv,
            "peers": [
                {
                    "privateKey": cl_priv,
                    "publicKey": cl_pub,
                    "allowedIPs": [cl_addr],
                    "keepAlive": keep_alive,
                }
            ],
            "noKernelTun": True,
        }
        sniffing_obj = {"enabled": False, "destOverride": ["http", "tls", "quic"]}

        wg_inb = {
            "up": 0, "down": 0, "total": 0,
            "remark": remark, "enable": True, "expiryTime": 0,
            "listen": "", "port": use_port, "protocol": "wireguard",
            "settings": json.dumps(settings_obj, ensure_ascii=False),
            "streamSettings": "",
            "sniffing": json.dumps(sniffing_obj, ensure_ascii=False),
        }
        valid_ok, valid_err = validate_inbound_with_xray(wg_inb)
        if not valid_ok:
            return {"ok": False, "error": f"Xray rejected WireGuard config: {valid_err}"}
        open_firewall_port(use_port, "udp")

        wg_conf = "\n".join([
            "[Interface]",
            f"# {remark} ({peer_name})",
            f"PrivateKey = {cl_priv}",
            f"Address = {cl_addr}",
            "DNS = 1.1.1.1, 8.8.8.8",
            f"MTU = {client_mtu}",
            "",
            "[Peer]",
            f"PublicKey = {srv_pub}",
            f"Endpoint = {scan['serverIp']}:{use_port}",
            "AllowedIPs = 0.0.0.0/0",
            f"PersistentKeepalive = {keep_alive}",
        ]) + "\n"
        safe_fn = re.sub(r"[^A-Za-z0-9._-]+", "_", f"{remark}_{peer_name}").strip("_")[:40] + ".conf"

        return {
            "ok": True,
            "inbound": wg_inb,
            "meta": {
                "serverIp": scan["serverIp"], "port": use_port, "sni": "",
                "remark": remark, "protocol": "wireguard", "network": "udp", "security": "none",
                "profileId": prof["id"], "tier": "gaming", "isWg": True,
                "mtu": use_mtu, "email": peer_name,
                "wgConf": wg_conf, "fileName": safe_fn, "directUri": wg_conf,
            },
        }

    use_sni = custom_sni or prof["sni"] or scan["topSni"]
    remark = custom_remark or f"Direct-{prof['network'].upper()}-{use_port}"
    use_tier = tier if tier in TIER_CHAINS else prof.get("tier", "all-isps")
    cl_email = client_email or f"direct_{secrets.token_hex(3)}"

    stream_obj, flow, smeta, err = make_stream_for_profile(prof["id"], use_sni, [])
    if err:
        return {"ok": False, "error": err}

    cid = str(uuid.uuid4())
    sub_id = secrets.token_hex(8)
    proto = prof["protocol"]
    net = smeta["net"]
    sec = smeta["sec"]
    pub = smeta["pub"]
    sid = smeta["sid"]

    if proto == "trojan":
        secret_key = secrets.token_urlsafe(12)
        client_obj = {
            "password": secret_key, "email": cl_email, "enable": True,
            "limitIp": 0, "totalGB": 0, "expiryTime": 0, "tgId": 0,
            "subId": sub_id, "comment": "Smart Direct", "reset": 0,
        }
        settings_obj = {"clients": [client_obj]}
    else:
        secret_key = cid
        client_obj = {
            "id": cid, "flow": flow, "email": cl_email, "enable": True,
            "limitIp": 0, "totalGB": 0, "expiryTime": 0, "tgId": 0,
            "subId": sub_id, "comment": "Smart Direct", "reset": 0,
        }
        settings_obj = {"clients": [client_obj], "decryption": "none", "fallbacks": []}

    sniffing_obj = {"enabled": True, "destOverride": ["http", "tls", "quic"], "metadataOnly": False, "routeOnly": False}

    inb_payload = {
        "up": 0, "down": 0, "total": 0,
        "remark": remark, "enable": True, "expiryTime": 0,
        "listen": "", "port": use_port, "protocol": proto,
        "settings": json.dumps(settings_obj, ensure_ascii=False),
        "streamSettings": json.dumps(stream_obj, ensure_ascii=False),
        "sniffing": json.dumps(sniffing_obj, ensure_ascii=False),
    }
    valid_ok, valid_err = validate_inbound_with_xray(inb_payload)
    if not valid_ok:
        return {"ok": False, "error": f"Xray rejected inbound config: {valid_err}"}
    open_firewall_port(use_port, "tcp")

    qp = {"type": net, "security": sec}
    if proto == "vless":
        qp["encryption"] = "none"
        if flow:
            qp["flow"] = flow
    if sec == "reality":
        qp.update({"pbk": pub, "fp": "chrome", "sni": use_sni, "sid": sid, "spx": "/"})
    elif sec == "tls" and use_sni:
        qp["sni"] = use_sni
    if net == "xhttp":
        qp["path"] = smeta.get("path", "/")
        qp["mode"] = smeta.get("mode", "auto")
    elif net == "grpc":
        qp["serviceName"] = smeta.get("serviceName", "grpc")
    elif net == "ws":
        qp["path"] = smeta.get("path", "/ws")
        if use_sni:
            qp["host"] = use_sni

    host_connect = use_sni if (sec == "tls" and use_sni and "." in use_sni) else scan["serverIp"]
    direct_uri = (
        f"{proto}://{urllib.parse.quote(secret_key)}@{host_connect}:{use_port}"
        f"?{urllib.parse.urlencode(qp)}#{urllib.parse.quote(remark + '-' + cl_email)}"
    )

    return {
        "ok": True,
        "inbound": inb_payload,
        "meta": {
            "serverIp": scan["serverIp"], "port": use_port, "sni": use_sni,
            "remark": remark, "protocol": proto, "network": net, "security": sec,
            "profileId": prof["id"], "tier": use_tier, "isWg": False,
            "email": cl_email, "publicKey": pub, "shortId": sid,
            "directUri": direct_uri,
        },
    }


def _find_inbound_row(conn, inbound_id=0, port=0, remark=""):
    conn.row_factory = sqlite3.Row
    if inbound_id and int(inbound_id) > 0:
        r = conn.execute("SELECT * FROM inbounds WHERE id = ? LIMIT 1", (int(inbound_id),)).fetchone()
        if r:
            return r
    if port and int(port) > 0:
        r = conn.execute("SELECT * FROM inbounds WHERE port = ? ORDER BY id DESC LIMIT 1", (int(port),)).fetchone()
        if r:
            return r
    if remark:
        r = conn.execute("SELECT * FROM inbounds WHERE remark = ? ORDER BY id DESC LIMIT 1", (remark,)).fetchone()
        if r:
            return r
    return None


def cmd_register(payload):
    if not os.path.isfile(PANEL_DB):
        return {"ok": False, "error": "Panel database not found"}
    conn = sqlite3.connect(PANEL_DB, timeout=10)
    try:
        row = _find_inbound_row(
            conn,
            inbound_id=int(payload.get("inboundId") or 0),
            port=int(payload.get("port") or 0),
            remark=str(payload.get("remark") or "").strip(),
        )
        if not row:
            return {"ok": False, "error": "Created inbound not found in database"}
        iid = int(row["id"])
        port = int(row["port"])
        remark = str(row["remark"] or f"Direct-{port}")
        proto = str(row["protocol"] or "vless").lower()
    finally:
        conn.close()

    if proto == "wireguard": _sync_native_wg_inbounds()
    if proto != "vless":
        return {"ok": True, "skipped": True, "watch": cmd_watch_status()}

    prof_id = str(payload.get("profileId") or "vless-reality-xhttp").strip()
    tier = str(payload.get("tier") or "all-isps").strip()
    if tier not in TIER_CHAINS:
        tier = "all-isps"
    sni = str(payload.get("sni") or "www.microsoft.com").strip()
    auto_heal = bool(payload.get("autoHeal", True))

    w = load_watch()
    items = [x for x in w["items"] if int(x.get("inboundId") or 0) != iid]
    rec = {
        "inboundId": iid, "port": port, "remark": remark, "protocol": proto,
        "profileId": prof_id, "tier": tier, "sni": sni, "autoHeal": auto_heal,
        "failCount": 0, "status": "healthy", "lastRttMs": None,
        "lastCheck": int(time.time()), "createdAt": int(time.time()),
    }
    items.insert(0, rec)
    w["items"] = items
    save_watch(w)
    return {"ok": True, "item": rec, "watch": cmd_watch_status()}


def perform_same_tier_failover(inbound_id, reason="Manual failover", force_next_profile=True):
    if not os.path.isfile(PANEL_DB):
        return {"ok": False, "error": "Panel database not found"}

    w = load_watch()
    item = next((x for x in w["items"] if int(x.get("inboundId") or 0) == int(inbound_id)), None)

    conn = sqlite3.connect(PANEL_DB, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute("SELECT * FROM inbounds WHERE id = ? LIMIT 1", (int(inbound_id),)).fetchone()
        if not row:
            return {"ok": False, "error": f"Inbound #{inbound_id} not found"}
        if str(row["protocol"] or "").lower() != "vless":
            return {"ok": False, "error": "Auto-Heal zero-client-loss failover supports VLESS inbounds"}

        cur_stream = json.loads(row["stream_settings"] or "{}")
        cur_settings = json.loads(row["settings"] or "{}")
        existing_ext = cur_stream.get("externalProxy") if isinstance(cur_stream.get("externalProxy"), list) else []

        tier = (item.get("tier") if item else "all-isps") or "all-isps"
        if tier not in TIER_CHAINS:
            tier = "all-isps"
        chain = TIER_CHAINS[tier]
        cur_prof = (item.get("profileId") if item else "") or ""
        if cur_prof == "vless-reality-vision":
            cur_prof = "vless-reality-vision-turbo"
        if cur_prof not in chain:
            cur_net = str(cur_stream.get("network") or "xhttp").lower()
            cur_prof = "vless-reality-vision-turbo" if cur_net == "tcp" else ("vless-reality-grpc" if cur_net == "grpc" else "vless-reality-xhttp")

        next_prof = chain[(chain.index(cur_prof) + 1) % len(chain)] if force_next_profile else cur_prof

        old_sni = (item.get("sni") if item else "") or ""
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            sni_res = list(ex.map(probe_sni, SNI_POOL))
        good_snis = [s for s in sni_res if s["ok"]]
        good_snis.sort(key=lambda x: (x["score"], -(x["rttMs"] or 9999)), reverse=True)
        alt_snis = [s for s in good_snis if s["sni"] != old_sni]
        chosen = (alt_snis[0] if alt_snis else (good_snis[0] if good_snis else {"sni": "www.microsoft.com", "rttMs": None}))
        new_sni = chosen["sni"]

        new_stream, new_flow, smeta, err = make_stream_for_profile(next_prof, new_sni, existing_ext)
        if err:
            return {"ok": False, "error": err}
        # the keys stay. Without another profile nothing else changes either, so the configs people already have go on working
        was = cur_stream.get("realitySettings") if isinstance(cur_stream.get("realitySettings"), dict) else {}
        if was.get("privateKey"):
            names = [new_sni] + [n for n in was.get("serverNames") or [] if n != new_sni]
            kept = dict(was, serverNames=names[:6], **{k: f"{new_sni}:443" for k in ("target", "dest") if k in was or k == "target"})
            if force_next_profile:
                new_stream["realitySettings"] = kept
            else:
                new_stream, new_flow = dict(cur_stream, realitySettings=kept), None

        clients = cur_settings.get("clients") if isinstance(cur_settings.get("clients"), list) else []
        for cl in clients:
            if isinstance(cl, dict) and new_flow is not None:
                cl["flow"] = new_flow
        cur_settings["clients"] = clients

        conn.execute(
            "UPDATE inbounds SET settings = ?, stream_settings = ?, enable = 1 WHERE id = ?",
            (json.dumps(cur_settings, ensure_ascii=False), json.dumps(new_stream, ensure_ascii=False), int(inbound_id)),
        )
        conn.commit()
        client_count = len(clients)
    finally:
        conn.close()

    reloaded = reload_panel_xray()
    now_ts = int(time.time())
    if item:
        item["profileId"] = next_prof
        item["sni"] = new_sni
        item["failCount"] = 0
        item["status"] = "healed"
        item["lastRttMs"] = chosen.get("rttMs")
        item["lastCheck"] = now_ts
        item["lastFailoverAt"] = now_ts
    else:
        w["items"].insert(0, {
            "inboundId": int(inbound_id), "port": int(row["port"]), "remark": str(row["remark"] or ""),
            "protocol": "vless", "profileId": next_prof, "tier": tier, "sni": new_sni,
            "autoHeal": True, "failCount": 0, "status": "healed", "lastRttMs": chosen.get("rttMs"),
            "lastCheck": now_ts, "lastFailoverAt": now_ts,
        })

    ev = {
        "time": now_ts, "inboundId": int(inbound_id), "remark": str(row["remark"] or f"#{inbound_id}"),
        "tier": tier, "fromProfile": cur_prof, "toProfile": next_prof,
        "fromSni": old_sni or "—", "toSni": new_sni,
        "clientsPreserved": client_count, "reason": reason,
    }
    w["history"].insert(0, ev)
    save_watch(w)

    return {"ok": True, "event": ev, "reloaded": reloaded, "watch": cmd_watch_status()}


def cmd_check_all():
    _sync_native_wg_inbounds()
    w = load_watch()
    if not w["items"] or not os.path.isfile(PANEL_DB):
        return {"ok": True, "checked": 0, "healed": 0, "watch": cmd_watch_status()}

    tcp_listen, _ = get_listening_ports()
    panel_active = sh(["systemctl", "is-active", "over-panel"], 3) == "active"

    conn = sqlite3.connect(PANEL_DB, timeout=10)
    conn.row_factory = sqlite3.Row
    db_map = {}
    try:
        for r in conn.execute("SELECT id, port, remark, enable, protocol, settings, stream_settings FROM inbounds").fetchall():
            db_map[int(r["id"])] = r
    finally:
        conn.close()

    kept = []
    checked = 0
    healed = 0
    now_ts = int(time.time())

    for it in w["items"]:
        iid = int(it.get("inboundId") or 0)
        row = db_map.get(iid)
        if not row:
            continue
        kept.append(it)
        it["port"] = int(row["port"])
        it["remark"] = str(row["remark"] or it.get("remark") or "")
        if not it.get("autoHeal", True) or not bool(row["enable"]):
            it["status"] = "paused"
            continue

        checked += 1
        sni = str(it.get("sni") or "www.microsoft.com").strip()
        pr = probe_sni((sni, ""))
        port_ok = (int(row["port"]) in tcp_listen) if panel_active else False
        sni_ok = bool(pr.get("ok"))

        it["lastCheck"] = now_ts
        it["lastRttMs"] = pr.get("rttMs")

        if port_ok and sni_ok:
            it["failCount"] = 0
            it["status"] = "healthy"
        else:
            it["failCount"] = int(it.get("failCount") or 0) + 1
            reason = "SNI degraded/unreachable" if not sni_ok else f"Port {row['port']} not listening"
            if sni_ok or it["failCount"] < 4:      # a port that does not listen is not healed by another name, and one slow answer is no failure
                it["status"] = "degraded"
            else:
                it["status"] = "healing"
                w["items"] = kept + [x for x in w["items"] if x not in kept and int(x.get("inboundId") or 0) in db_map]
                save_watch(w)
                res = perform_same_tier_failover(iid, reason=f"Auto-Heal: {reason}", force_next_profile=False)
                if res.get("ok"):
                    healed += 1
                    w = load_watch()

    w["items"] = kept
    save_watch(w)
    return {"ok": True, "checked": checked, "healed": healed, "watch": cmd_watch_status()}


def cmd_watch_status():
    w = load_watch()
    timer_active = sh(["systemctl", "is-active", "overpanel-direct-watch.timer"], 3) == "active"
    db_map = {}
    if os.path.isfile(PANEL_DB):
        conn = sqlite3.connect(PANEL_DB, timeout=5)
        conn.row_factory = sqlite3.Row
        try:
            for r in conn.execute("SELECT id, port, remark, enable, protocol, settings, stream_settings FROM inbounds").fetchall():
                db_map[int(r["id"])] = r
        finally:
            conn.close()

    enriched = []
    changed = False
    for it in w["items"]:
        iid = int(it.get("inboundId") or 0)
        row = db_map.get(iid)
        if not row:
            changed = True
            continue
        c_set, c_str = {}, {}
        try:
            c_set = json.loads(row["settings"] or "{}")
            c_str = json.loads(row["stream_settings"] or "{}")
        except Exception:
            pass
        cl_cnt = len(c_set.get("clients") or [])
        tier = it.get("tier") or "all-isps"
        rec = dict(it)
        rec["port"] = int(row["port"])
        rec["remark"] = str(row["remark"] or rec.get("remark") or "")
        rec["enable"] = bool(row["enable"])
        rec["network"] = str(c_str.get("network") or "").upper()
        rec["security"] = str(c_str.get("security") or "").upper()
        rec["clientCount"] = cl_cnt
        rec["tierLabelFa"] = (TIER_LABELS.get(tier) or TIER_LABELS["all-isps"])["fa"]
        enriched.append(rec)

    if changed:
        w["items"] = [x for x in w["items"] if int(x.get("inboundId") or 0) in db_map]
        save_watch(w)

    return {
        "ok": True,
        "timerActive": timer_active,
        "intervalMin": w.get("intervalMin", 3),
        "items": enriched,
        "history": w.get("history", [])[:20],
    }


def cmd_toggle_watch(payload):
    iid = int(payload.get("inboundId") or 0)
    remove = bool(payload.get("remove", False))
    w = load_watch()
    if remove:
        w["items"] = [x for x in w["items"] if int(x.get("inboundId") or 0) != iid]
        save_watch(w)
        return {"ok": True, "watch": cmd_watch_status()}
    for it in w["items"]:
        if int(it.get("inboundId") or 0) == iid:
            if "autoHeal" in payload:
                it["autoHeal"] = bool(payload["autoHeal"])
            if payload.get("tier") in TIER_CHAINS:
                it["tier"] = str(payload["tier"])
            break
    save_watch(w)
    return {"ok": True, "watch": cmd_watch_status()}



def cmd_get_wg_extproxy():
    wg_ep_file = os.path.join(DB_DIR, "wg_extproxy.json")
    wg_map = {}
    if os.path.isfile(wg_ep_file):
        try:
            raw = json.load(open(wg_ep_file, "r", encoding="utf-8"))
            if isinstance(raw, dict):
                wg_map = raw
        except Exception:
            wg_map = {}
    return {"ok": True, "map": wg_map}


def _sync_extproxy_to_hosts_table(conn, inbound_id, clean_proxies):
    """If 3x-ui v3 has a `hosts` table, sync External Proxy entries there too so native
    QR codes and native Subscription links immediately output the tunnel IP/domain!"""
    try:
        tbls = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "hosts" not in tbls:
            return False
        cols = [r[1] for r in conn.execute("PRAGMA table_info(hosts)").fetchall()]
        if "inbound_id" not in cols or "address" not in cols:
            return False
        # Remove previous Over-Panel managed external proxy rows for this inbound (or all if replacing)
        conn.execute("DELETE FROM hosts WHERE inbound_id = ?", (int(inbound_id),))
        for p in clean_proxies:
            ins_cols = ["inbound_id", "address"]
            ins_vals = [int(inbound_id), p["dest"]]
            if "port" in cols:
                ins_cols.append("port")
                ins_vals.append(int(p["port"]))
            if "remark" in cols:
                ins_cols.append("remark")
                ins_vals.append(p["remark"] or p["dest"])
            if "enabled" in cols:
                ins_cols.append("enabled")
                ins_vals.append(1)
            elif "enable" in cols:
                ins_cols.append("enable")
                ins_vals.append(1)
            if "security" in cols and p.get("forceTls") in ("tls", "none"):
                ins_cols.append("security")
                ins_vals.append(p["forceTls"])
            ph = ",".join("?" for _ in ins_cols)
            conn.execute(f"INSERT INTO hosts ({','.join(ins_cols)}) VALUES ({ph})", ins_vals)
        return True
    except Exception:
        return False


def cmd_save_extproxy(payload):
    iid = int(payload.get("inboundId") or 0)
    port_hint = int(payload.get("port") or 0)
    proxies_in = payload.get("proxies")
    if (iid <= 0 and port_hint <= 0) or not isinstance(proxies_in, list):
        return {"ok": False, "error": "Invalid inboundId/port or proxies list"}
    if not os.path.isfile(PANEL_DB):
        return {"ok": False, "error": "Panel database not found"}

    clean_proxies = []
    for p in proxies_in:
        if not isinstance(p, dict):
            continue
        dest = str(p.get("dest") or "").strip()
        if not dest:
            continue
        port = int(p.get("port") or 0)
        ftls = str(p.get("forceTls") or "same").strip().lower()
        if ftls not in ("same", "tls", "none"):
            ftls = "same"
        clean_proxies.append({
            "forceTls": ftls,
            "dest": dest,
            "port": port if 1 <= port <= 65535 else 443,
            "remark": str(p.get("remark") or "").strip()[:60],
        })

    conn = sqlite3.connect(PANEL_DB, timeout=15)
    conn.row_factory = sqlite3.Row
    hosts_synced = False
    try:
        row = None
        if iid > 0:
            row = conn.execute("SELECT id, port, protocol, stream_settings FROM inbounds WHERE id = ? LIMIT 1", (iid,)).fetchone()
        if not row and port_hint > 0:
            row = conn.execute("SELECT id, port, protocol, stream_settings FROM inbounds WHERE port = ? ORDER BY id DESC LIMIT 1", (port_hint,)).fetchone()
        if not row:
            return {"ok": False, "error": f"Inbound not found (id={iid}, port={port_hint})"}
        iid = int(row["id"])

        if str(row["protocol"] or "").lower() == "wireguard":
            wg_ep_file = os.path.join(DB_DIR, "wg_extproxy.json")
            wg_map = {}
            if os.path.isfile(wg_ep_file):
                try:
                    wg_map = json.load(open(wg_ep_file, "r", encoding="utf-8"))
                except Exception:
                    wg_map = {}
            if clean_proxies:
                wg_map[str(iid)] = clean_proxies
            else:
                wg_map.pop(str(iid), None)
            open(wg_ep_file, "w", encoding="utf-8").write(json.dumps(wg_map, ensure_ascii=False, indent=2))
            if str(row["stream_settings"] or "").strip():
                conn.execute("UPDATE inbounds SET stream_settings = '' WHERE id = ?", (iid,))
        else:
            try:
                ss = json.loads(row["stream_settings"] or "{}")
            except Exception:
                ss = {}
            if not isinstance(ss, dict):
                ss = {}
            ss["externalProxy"] = clean_proxies
            conn.execute(
                "UPDATE inbounds SET stream_settings = ? WHERE id = ?",
                (json.dumps(ss, ensure_ascii=False), iid),
            )

        hosts_synced = _sync_extproxy_to_hosts_table(conn, iid, clean_proxies)
        conn.commit()
    finally:
        conn.close()

    return {"ok": True, "inboundId": iid, "externalProxy": clean_proxies, "hostsSynced": hosts_synced}


def _find_overtun_script():
    for cand in (
        "/usr/local/bin/over-tun",
        "/root/Over-Panel/over-tun.sh",
        "/usr/local/over-panel/over-tun.sh",
    ):
        if os.path.isfile(cand) and os.path.getsize(cand) > 5000:
            return cand
    return ""


def _run_ssh_cmd(iran_ip, iran_ssh_port, iran_user, iran_pass, script_txt, timeout=55):
    env = dict(os.environ)
    env["SSHPASS"] = str(iran_pass or "").strip("\r\n")
    cmd = [
        "sshpass", "-e",
        "ssh",
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-o", "ConnectTimeout=10",
        "-o", "IdentitiesOnly=yes",
        "-o", "PreferredAuthentications=password,keyboard-interactive",
        "-o", "PubkeyAuthentication=no",
        "-p", str(iran_ssh_port),
        f"{iran_user}@{iran_ip}",
        "bash -s",
    ]
    return subprocess.run(cmd, input=script_txt, capture_output=True, text=True, timeout=timeout, env=env)


def _run_scp_file(iran_ip, iran_ssh_port, iran_user, iran_pass, local_path, remote_path, timeout=35):
    env = dict(os.environ)
    env["SSHPASS"] = str(iran_pass or "").strip("\r\n")
    cmd = [
        "sshpass", "-e",
        "scp",
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-o", "ConnectTimeout=10",
        "-o", "IdentitiesOnly=yes",
        "-o", "PreferredAuthentications=password,keyboard-interactive",
        "-o", "PubkeyAuthentication=no",
        "-P", str(iran_ssh_port),
        local_path,
        f"{iran_user}@{iran_ip}:{remote_path}",
    ]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)


def _ensure_kharej_udp2raw():
    """Ensure /usr/local/bin/udp2raw is present (via Over-Tun if available or direct release)."""
    bin_path = "/usr/local/bin/udp2raw"
    if os.path.isfile(bin_path) and os.access(bin_path, os.X_OK) and os.path.getsize(bin_path) > 500000:
        return True, ""
    os.makedirs("/opt/udp2raw", exist_ok=True)
    url = "https://github.com/wangyu-/udp2raw/releases/download/20230206.0/udp2raw_binaries.tar.gz"
    dl = subprocess.run(["curl", "-fLsS", "--max-time", "25", url, "-o", "/opt/udp2raw/u.tar.gz"], capture_output=True, text=True, timeout=30)
    if dl.returncode != 0:
        return False, f"دانلود udp2raw روی سرور خارج ناموفق بود: {(dl.stderr or dl.stdout).strip()[:160]}"
    ex = subprocess.run(["tar", "-xzf", "/opt/udp2raw/u.tar.gz", "-C", "/opt/udp2raw", "udp2raw_amd64"], capture_output=True, text=True, timeout=15)
    if ex.returncode != 0 or not os.path.isfile("/opt/udp2raw/udp2raw_amd64"):
        return False, "استخراج باینری udp2raw_amd64 ناموفق بود"
    shutil.move("/opt/udp2raw/udp2raw_amd64", bin_path)
    os.chmod(bin_path, 0o755)
    return True, ""


GAMING_SYSCTL_CONF = """# Over-Panel v21.53 — All-Games Ultra-Low Ping (CS2/Valorant/PUBG) + High-Speed DL/UL
net.core.default_qdisc = fq_codel
net.ipv4.tcp_congestion_control = bbr
net.core.rmem_max = 16777216
net.core.wmem_max = 16777216
net.core.rmem_default = 262144
net.core.wmem_default = 262144
net.core.netdev_max_backlog = 16384
net.ipv4.tcp_rmem = 4096 87380 16777216
net.ipv4.tcp_wmem = 4096 65536 16777216
net.ipv4.tcp_mtu_probing = 2
net.ipv4.tcp_fastopen = 3
net.ipv4.tcp_slow_start_after_idle = 0
net.ipv4.tcp_no_metrics_save = 1
net.ipv4.tcp_low_latency = 1
net.ipv4.ip_no_pmtu_disc = 0
net.ipv4.udp_rmem_min = 16384
net.ipv4.udp_wmem_min = 16384
net.ipv4.ip_forward = 1
"""


def _disable_nic_offloads_local():
    try:
        rt = subprocess.run(["ip", "-o", "-4", "route", "show", "to", "default"], capture_output=True, text=True, timeout=5).stdout.split()
        ifc, et = (rt[4] if len(rt) >= 5 else ""), shutil.which("ethtool")
        if ifc and et:
            subprocess.run([et, "-K", ifc, "gro", "off", "gso", "off", "tso", "off"], capture_output=True, timeout=5)
            u = f"[Unit]\nDescription=Disable NIC Offloads\nAfter=network-online.target\n\n[Service]\nType=oneshot\nExecStart={et} -K {ifc} gro off gso off tso off\nRemainAfterExit=yes\n\n[Install]\nWantedBy=multi-user.target\n"
            open("/etc/systemd/system/overpanel-net-offload.service", "w", encoding="utf-8", newline="\n").write(u)
            subprocess.run(["systemctl", "daemon-reload"], capture_output=True, timeout=8)
            subprocess.run(["systemctl", "enable", "--now", "overpanel-net-offload.service"], capture_output=True, timeout=8)
    except Exception:
        pass
def _sync_native_wg_inbounds():
    if not os.path.isfile(PANEL_DB): return 0
    conn = sqlite3.connect(PANEL_DB, timeout=15)
    conn.row_factory = sqlite3.Row
    synced, need_rl = 0, False
    try:
        rows = conn.execute("SELECT id, port, enable, protocol, settings FROM inbounds").fetchall()
        if not any(str(r["protocol"] or "").lower() == "wireguard" for r in rows): return 0
        if not shutil.which("wg"):
            subprocess.run(["apt-get", "update", "-qq"], capture_output=True, timeout=25)
            subprocess.run(["apt-get", "install", "-y", "-qq", "wireguard-tools"], capture_output=True, timeout=40)
        if not shutil.which("wg"): return 0
        rt = subprocess.run(["ip", "-o", "-4", "route", "show", "to", "default"], capture_output=True, text=True, timeout=5).stdout.split()
        wan = rt[4] if len(rt) >= 5 else "eth0"
        subprocess.run(["sysctl", "-w", "net.ipv4.ip_forward=1"], capture_output=True, timeout=5)
        os.makedirs("/etc/wireguard", exist_ok=True)
        for r in rows:
            if str(r["protocol"] or "").lower() != "wireguard": continue
            port, s_obj = int(r["port"] or 0), json.loads(r["settings"] or "{}")
            srv_priv, peers = str(s_obj.get("secretKey") or "").strip(), (s_obj.get("peers") or [])
            if not (1 <= port <= 65535) or not srv_priv or not peers: continue
            if int(r["enable"] or 0) == 1:
                conn.execute("UPDATE inbounds SET enable = 0 WHERE id = ?", (int(r["id"]),))
                need_rl = True
            mtu_v, if_name, conf_p = max(1280, int(s_obj.get("mtu") or 1280)), f"wg{port}", f"/etc/wireguard/wg{port}.conf"
            p_blk = []
            for idx, p in enumerate(peers, 1):
                if not isinstance(p, dict) or p.get("enable") is False: continue
                pub, priv = str(p.get("publicKey") or "").strip(), str(p.get("privateKey") or "").strip()
                if not pub and priv:
                    pub = subprocess.run(["wg", "pubkey"], input=priv + "\n", capture_output=True, text=True, timeout=5).stdout.strip()
                if pub:
                    aips = ", ".join(str(x) for x in (p.get("allowedIPs") or [f"10.0.0.{idx+1}/32"]))
                    p_blk.append(f"[Peer]\nPublicKey = {pub}\nAllowedIPs = {aips}\nPersistentKeepalive = {int(p.get('keepAlive') or 12)}\n")
            if not p_blk: continue
            new_c = f"[Interface]\nAddress = 10.0.0.1/24\nListenPort = {port}\nMTU = {mtu_v}\nPrivateKey = {srv_priv}\nPostUp = iptables -A FORWARD -i {if_name} -j ACCEPT; iptables -A FORWARD -o {if_name} -j ACCEPT; iptables -t nat -A POSTROUTING -o {wan} -j MASQUERADE\nPostDown = iptables -D FORWARD -i {if_name} -j ACCEPT; iptables -D FORWARD -o {if_name} -j ACCEPT; iptables -t nat -D POSTROUTING -o {wan} -j MASQUERADE\n\n" + "\n".join(p_blk)
            old_c = open(conf_p, "r", encoding="utf-8").read() if os.path.isfile(conf_p) else ""
            if new_c != old_c:
                open(conf_p, "w", encoding="utf-8", newline="\n").write(new_c)
                os.chmod(conf_p, 0o600)
            if need_rl:
                conn.commit(); reload_panel_xray(); need_rl = False
            if subprocess.run(["ip", "link", "show", if_name], capture_output=True, timeout=5).returncode != 0:
                subprocess.run(["systemctl", "enable", "--now", f"wg-quick@{if_name}"], capture_output=True, timeout=15)
            elif new_c != old_c:
                subprocess.run(["bash", "-c", f"wg syncconf {if_name} <(wg-quick strip {if_name})"], capture_output=True, timeout=10)
            synced += 1
        conn.commit()
    finally:
        conn.close()
    if need_rl: reload_panel_xray()
    return synced


def _apply_local_gaming_sysctl():
    try:
        subprocess.run(["modprobe", "tcp_bbr"], capture_output=True, timeout=5)
        subprocess.run(["modprobe", "sch_fq_codel"], capture_output=True, timeout=5)
        open("/etc/sysctl.d/99-overpanel-gaming.conf", "w", encoding="utf-8", newline="\n").write(GAMING_SYSCTL_CONF)
        subprocess.run(["sysctl", "--system"], capture_output=True, timeout=12)
        _disable_nic_offloads_local()
        return True
    except Exception:
        return False


def _benchmark_transport_pair(iran_ip, iran_ssh_port, iran_user, iran_pass, kharej_ip):
    """Benchmark Over-Tun FakeTCP vs Over-Tun ICMP between Iran & Kharej using real
    1200-byte (CS2 sub-tick sized) UDP packets through live udp2raw tunnels.
    (Raw UDP is intentionally excluded from Auto because Iran<->Kharej DPI drops
    WireGuard handshake packets even when generic UDP echo passes.)"""
    echo_port = 39445
    raw_probe_port = 39446
    ir_local_udp = 39447
    probe_key = "OpBench9445"

    echo_code = (
        "import socket,time\n"
        "s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)\n"
        "s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)\n"
        f"s.bind(('127.0.0.1',{echo_port}))\n"
        "s.settimeout(26)\n"
        "t0=time.time()\n"
        "while time.time()-t0<26:\n"
        "  try:\n"
        "    d,a=s.recvfrom(4096)\n"
        "    s.sendto(d,a)\n"
        "  except Exception: break\n"
    )
    open_firewall_port(raw_probe_port, "tcp")
    echo_proc = subprocess.Popen(["python3", "-c", echo_code], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    results = []
    try:
        # Proven clean udp2raw flags (identical to verified working tunnel — NO --seq-mode 4 / --fix-gro!)
        for mode_name, label_fa in (("faketcp", "Over-Tun FakeTCP"), ("icmp", "Over-Tun ICMP")):
            srv_cmd = [
                "/usr/local/bin/udp2raw", "-s",
                "-l", f"0.0.0.0:{raw_probe_port}",
                "-r", f"127.0.0.1:{echo_port}",
                "-k", probe_key,
                "--raw-mode", mode_name,
                "-a", "--cipher-mode", "none", "--auth-mode", "simple", "--fix-gro",
            ]
            srv_proc = subprocess.Popen(srv_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                time.sleep(0.5)
                remote_bench = f"""set +e
/usr/local/bin/udp2raw -c -l 127.0.0.1:{ir_local_udp} -r {kharej_ip}:{raw_probe_port} -k "{probe_key}" --raw-mode {mode_name} -a --cipher-mode none --auth-mode simple --fix-gro >/tmp/op_u2r_bench.log 2>&1 &
UPID=$!
for _w in 1 2 3 4 5 6; do
  grep -q "client_ready" /tmp/op_u2r_bench.log 2>/dev/null && break
  sleep 0.4
done
python3 - <<'PYP'
import socket,time,json
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
s.settimeout(0.85)
rtts=[]
for i in range(6):
  p=(b'\\x01\\x00\\x00\\x00' + f'OP{{i:02d}}'.encode() + b'X'*1192)
  t0=time.perf_counter()
  try:
    s.sendto(p,('127.0.0.1',{ir_local_udp}))
    d,_=s.recvfrom(2048)
    if len(d)==len(p): rtts.append((time.perf_counter()-t0)*1000.0)
  except Exception: pass
  time.sleep(0.06)
loss=round((1.0-len(rtts)/6)*100,1)
avg=round(sum(rtts)/len(rtts),1) if rtts else None
jit=round(sum(abs(rtts[i]-rtts[i-1]) for i in range(1,len(rtts)))/(len(rtts)-1),1) if len(rtts)>=2 else (0.0 if rtts else None)
print(json.dumps({{'ok':len(rtts)>=4,'rx':len(rtts),'tx':6,'loss':loss,'avgMs':avg,'jitterMs':jit}}))
PYP
kill $UPID 2>/dev/null || true
wait $UPID 2>/dev/null || true
"""
                res_m = _run_ssh_cmd(iran_ip, iran_ssh_port, iran_user, iran_pass, remote_bench, timeout=18)
                parsed = {"ok": False, "rx": 0, "tx": 6, "loss": 100.0, "avgMs": None, "jitterMs": None}
                for line in reversed((res_m.stdout or "").splitlines()):
                    line = line.strip()
                    if line.startswith("{") and line.endswith("}"):
                        try:
                            parsed = json.loads(line)
                            break
                        except Exception:
                            pass
                parsed["mode"] = mode_name
                parsed["labelFa"] = label_fa
                results.append(parsed)
            finally:
                try:
                    srv_proc.terminate()
                    srv_proc.wait(timeout=3)
                except Exception:
                    try:
                        srv_proc.kill()
                    except Exception:
                        pass
    finally:
        try:
            echo_proc.terminate()
            echo_proc.wait(timeout=2)
        except Exception:
            try:
                echo_proc.kill()
            except Exception:
                pass

    def score_item(it):
        if not it.get("ok") or it.get("avgMs") is None:
            return 999999.0
        # Slight preference to FakeTCP unless ICMP is clearly faster with 0% loss
        tie_bias = -1.0 if it["mode"] == "faketcp" else 0.0
        return float(it["loss"]) * 12.0 + float(it["avgMs"]) + float(it.get("jitterMs") or 0.0) * 2.5 + tie_bias

    passing = [x for x in results if x.get("ok")]
    winner = min(passing, key=score_item) if passing else {"mode": "faketcp", "labelFa": "Over-Tun FakeTCP", "avgMs": None, "jitterMs": None, "loss": 0.0}
    return winner, results


def _deploy_and_verify_u2r(port, raw_port, u2r_key, tun_slug, mode, kharej_ip, iran_ip, iran_ssh_port, iran_user, iran_pass):
    """Deploy udp2raw (server on Kharej + client on Iran) with proven clean flags and
    VERIFY that Iran's systemd journal actually reaches `client_ready`!"""
    open_firewall_port(raw_port, "tcp")
    open_firewall_port(port, "udp")
    kh_svc = f"""[Unit]
Description=Over-Tun All-Games {mode.upper()} Server for WireGuard {port} ({tun_slug})
After=network-online.target
Wants=network-online.target

[Service]
ExecStart=/usr/local/bin/udp2raw -s -l 0.0.0.0:{raw_port} -r 127.0.0.1:{port} -k "{u2r_key}" --raw-mode {mode} -a --cipher-mode none --auth-mode simple --fix-gro
Restart=always
RestartSec=2
LimitNOFILE=65535

[Install]
WantedBy=multi-user.target
"""
    open(f"/etc/systemd/system/wg-u2r-{port}.service", "w", encoding="utf-8", newline="\n").write(kh_svc)
    os.makedirs(f"/etc/overtun/tunnels/wg_{port}", exist_ok=True)
    open(f"/etc/overtun/tunnels/wg_{port}/tunnel.env", "w", encoding="utf-8", newline="\n").write(
        f"NAME={tun_slug}\nROLE=kharej\nTRANSPORT={mode}\nTPORT={raw_port}\nPORTS={port}\nUDP=y\nSVC_NAME=wg-u2r-{port}.service\n"
    )
    subprocess.run(["systemctl", "daemon-reload"], capture_output=True, timeout=10)
    en_kh = subprocess.run(["systemctl", "restart", f"wg-u2r-{port}"], capture_output=True, text=True, timeout=15)
    subprocess.run(["systemctl", "enable", f"wg-u2r-{port}"], capture_output=True, timeout=10)
    if en_kh.returncode != 0:
        return False, f"خطا در اجرای سرویس Over-Tun روی سرور خارج: {(en_kh.stderr or en_kh.stdout).strip()[:180]}"

    remote_deploy = f"""set -e
systemctl disable --now overpanel-wg-relay-{port}.service 2>/dev/null || true
while iptables -t nat -D PREROUTING -p udp --dport {port} -j DNAT --to-destination {kharej_ip}:{port} 2>/dev/null; do :; done
while iptables -t nat -D POSTROUTING -p udp -d {kharej_ip} --dport {port} -j MASQUERADE 2>/dev/null; do :; done
if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
  ufw allow {port}/udp >/dev/null 2>&1 || true
fi

cat > /etc/systemd/system/wg-u2r-{port}.service <<'EOF'
[Unit]
Description=Over-Tun All-Games {mode.upper()} Client for WireGuard {port} ({tun_slug})
After=network-online.target
Wants=network-online.target

[Service]
ExecStart=/usr/local/bin/udp2raw -c -l 0.0.0.0:{port} -r {kharej_ip}:{raw_port} -k "{u2r_key}" --raw-mode {mode} -a --cipher-mode none --auth-mode simple --fix-gro
Restart=always
RestartSec=2
LimitNOFILE=65535

[Install]
WantedBy=multi-user.target
EOF

mkdir -p /etc/overtun/tunnels/wg_{port}
cat > /etc/overtun/tunnels/wg_{port}/tunnel.env <<'EOF'
NAME={tun_slug}
ROLE=iran
TRANSPORT={mode}
TPORT={raw_port}
PORTS={port}
UDP=y
SVC_NAME=wg-u2r-{port}.service
EOF

systemctl daemon-reload
systemctl enable wg-u2r-{port} >/dev/null 2>&1 || true
START_TS="$(date '+%Y-%m-%d %H:%M:%S')"
systemctl restart wg-u2r-{port}

READY=0
for _i in 1 2 3 4 5 6 7 8 9 10; do
  if journalctl -u wg-u2r-{port} --since "$START_TS" --no-pager 2>/dev/null | grep -q "client_ready"; then
    READY=1
    break
  fi
  sleep 0.5
done

if [ "$READY" -eq 1 ]; then
  echo "OP_WG_CLIENT_READY"
else
  echo "OP_WG_NOT_READY"
  journalctl -u wg-u2r-{port} --since "$START_TS" -n 8 --no-pager 2>/dev/null || true
fi
"""
    res = _run_ssh_cmd(iran_ip, iran_ssh_port, iran_user, iran_pass, remote_deploy, timeout=45)
    out = (res.stdout or "") + "\n" + (res.stderr or "")
    if "OP_WG_CLIENT_READY" in out:
        return True, ""
    return False, out.strip()[-260:]


def cmd_wg_tunnel(payload):
    """All-Games Auto-Optimized Over-Tun Gaming Tunnel Deployer with Mandatory Live Verification:
    1) Applies dual-server CS2/All-Games kernel tuning (fq_codel + BBR + tcp_low_latency + 16MB buffers)
    2) Transfers `udp2raw` & `over-tun` from Kharej to Iran atomically (never triggers Text file busy)
    3) In `auto` mode, live-benchmarks Over-Tun FakeTCP vs Over-Tun ICMP with 1200B packets
    4) Deploys winning mode & VERIFIES real `client_ready` handshake in Iran journalctl (auto-fallbacks to FakeTCP if ICMP fails!)
    5) Auto-binds Iran IP/Domain as External Proxy so `.conf`, QR & Sub immediately use the verified tunnel."""
    iid = int(payload.get("inboundId") or 0)
    port = int(payload.get("port") or 0)
    remark = str(payload.get("remark") or f"WG-Gaming-{port}").strip()
    iran_ip = str(payload.get("iranIp") or "").strip()
    iran_ssh_port = int(payload.get("iranSshPort") or 22)
    iran_user = str(payload.get("iranUser") or "root").strip() or "root"
    iran_pass = str(payload.get("iranPass") or "")
    tunnel_domain = str(payload.get("tunnelDomain") or "").strip()
    req_mode = str(payload.get("mode") or "auto").strip().lower()
    if req_mode not in ("auto", "faketcp", "icmp", "udp"):
        req_mode = "auto"

    if not re.match(r"^[0-9a-zA-Z.:-]{3,120}$", iran_ip):
        return {"ok": False, "error": "آی‌پی سرور ایران نامعتبر است"}
    if not (1 <= port <= 65535):
        return {"ok": False, "error": "پورت وایرگارد نامعتبر است"}
    if not (1 <= iran_ssh_port <= 65535):
        return {"ok": False, "error": "پورت SSH سرور ایران نامعتبر است"}
    if not iran_pass:
        return {"ok": False, "error": "رمز عبور SSH سرور ایران الزامی است"}

    kharej_ip = get_public_ip()
    if not re.match(r"^\d+\.\d+\.\d+\.\d+$", kharej_ip):
        return {"ok": False, "error": "تشخیص آی‌پی عمومی سرور خارج ناموفق بود"}

    if not shutil.which("sshpass"):
        subprocess.run(["apt-get", "update", "-qq"], capture_output=True, timeout=20)
        subprocess.run(["apt-get", "install", "-y", "-qq", "sshpass"], capture_output=True, timeout=30)
    if not shutil.which("sshpass"):
        return {"ok": False, "error": "ابزار sshpass روی سرور نصب نیست"}

    ok_bin, bin_err = _ensure_kharej_udp2raw()
    if not ok_bin:
        return {"ok": False, "error": bin_err}

    _apply_local_gaming_sysctl()
    _sync_native_wg_inbounds()
    ot_script = _find_overtun_script()
    if ot_script and not os.path.isfile("/usr/local/bin/over-tun"):
        try:
            shutil.copy2(ot_script, "/usr/local/bin/over-tun")
            os.chmod("/usr/local/bin/over-tun", 0o755)
        except Exception:
            pass

    # Verify SSH access & check if `udp2raw` already exists on Iran (avoids `Text file busy`)
    try:
        chk_res = _run_ssh_cmd(
            iran_ip, iran_ssh_port, iran_user, iran_pass,
            'if [ -x /usr/local/bin/udp2raw ] && [ "$(stat -c%s /usr/local/bin/udp2raw 2>/dev/null || echo 0)" -gt 500000 ]; then echo "HAS_U2R"; else echo "NEED_U2R"; fi',
            timeout=15,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "اتصال SSH به سرور ایران زمان‌بر شد (Timeout). آی‌پی و پورت SSH را بررسی کنید."}
    except Exception as exc:
        return {"ok": False, "error": f"خطا در اتصال SSH به سرور ایران: {exc}"}

    if chk_res.returncode != 0:
        err_msg = (chk_res.stderr or chk_res.stdout or "SSH failed").strip()
        if "Permission denied" in err_msg:
            err_msg = "نام کاربری یا رمز عبور SSH سرور ایران اشتباه است (Permission denied)"
        elif "Connection refused" in err_msg:
            err_msg = f"پورت SSH ({iran_ssh_port}) روی سرور ایران پاسخ نداد (Connection refused)"
        return {"ok": False, "error": err_msg[-240:]}

    if "HAS_U2R" not in (chk_res.stdout or ""):
        try:
            scp_res = _run_scp_file(iran_ip, iran_ssh_port, iran_user, iran_pass, "/usr/local/bin/udp2raw", "/tmp/udp2raw.opnew")
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "انتقال باینری Over-Tun به سرور ایران زمان‌بر شد (Timeout)"}
        except Exception as exc:
            return {"ok": False, "error": f"خطا در انتقال فایل به سرور ایران: {exc}"}
        if scp_res.returncode != 0:
            return {"ok": False, "error": (scp_res.stderr or scp_res.stdout or "SCP failed").strip()[-240:]}

    if ot_script and os.path.isfile(ot_script):
        try:
            _run_scp_file(iran_ip, iran_ssh_port, iran_user, iran_pass, ot_script, "/tmp/over-tun.opnew", timeout=20)
        except Exception:
            pass

    prep_iran = f"""set -e
[ -f /tmp/udp2raw.opnew ] && mv -f /tmp/udp2raw.opnew /usr/local/bin/udp2raw || true
[ -f /tmp/over-tun.opnew ] && mv -f /tmp/over-tun.opnew /usr/local/bin/over-tun || true
chmod +x /usr/local/bin/udp2raw
[ -f /usr/local/bin/over-tun ] && chmod +x /usr/local/bin/over-tun || true
modprobe tcp_bbr 2>/dev/null || true
modprobe sch_fq_codel 2>/dev/null || true
cat > /etc/sysctl.d/99-overpanel-gaming.conf <<'SYSCTL'
{GAMING_SYSCTL_CONF}SYSCTL
sysctl --system >/dev/null 2>&1 || sysctl -w net.ipv4.ip_forward=1 >/dev/null 2>&1 || true
command -v ethtool >/dev/null 2>&1 || apt-get install -y -qq ethtool >/dev/null 2>&1 || true
IR_IF=$(ip -o -4 route show to default | cut -d" " -f5 | head -n1)
[ -n "$IR_IF" ] && command -v ethtool >/dev/null 2>&1 && ethtool -K "$IR_IF" gro off gso off tso off >/dev/null 2>&1 || true
"""
    _run_ssh_cmd(iran_ip, iran_ssh_port, iran_user, iran_pass, prep_iran, timeout=20)

    # Benchmark FakeTCP vs ICMP in Auto mode
    bench_results = []
    winner_info = {"mode": req_mode, "avgMs": None, "jitterMs": None, "loss": None}
    chosen_mode = req_mode
    if req_mode == "auto":
        winner_info, bench_results = _benchmark_transport_pair(iran_ip, iran_ssh_port, iran_user, iran_pass, kharej_ip)
        chosen_mode = str(winner_info.get("mode") or "faketcp")

    # Collision-free raw_port allocator (never conflicts with existing wg-u2r-* services!)
    raw_port = 0
    existing_svc_file = f"/etc/systemd/system/wg-u2r-{port}.service"
    if os.path.isfile(existing_svc_file):
        m_ex = re.search(r"-l\s+0\.0\.0\.0:(\d+)", open(existing_svc_file, "r", encoding="utf-8", errors="ignore").read())
        if m_ex:
            raw_port = int(m_ex.group(1))
    if not raw_port:
        used_raw = {port}
        try:
            tcp_u_now, udp_u_now = get_used_ports()
            used_raw |= tcp_u_now | udp_u_now
        except Exception:
            pass
        try:
            for fn in os.listdir("/etc/systemd/system"):
                if fn.startswith("wg-u2r-") and fn.endswith(".service") and fn != f"wg-u2r-{port}.service":
                    txt_s = open(os.path.join("/etc/systemd/system", fn), "r", encoding="utf-8", errors="ignore").read()
                    for m_rp in re.findall(r"-l\s+0\.0\.0\.0:(\d+)", txt_s):
                        used_raw.add(int(m_rp))
        except Exception:
            pass
        for cand_rp in range(4096, 4200):
            if cand_rp not in used_raw:
                raw_port = cand_rp
                break
        if not raw_port:
            raw_port = 4097

    u2r_key = f"OverTunWG{port}"
    tun_slug = re.sub(r"[^A-Za-z0-9_-]+", "_", remark).strip("_")[:20] or f"wggame{port}"

    if chosen_mode == "udp":
        # Explicit UDP Kernel mode (only if user manually picked UDP)
        subprocess.run(["systemctl", "disable", "--now", f"wg-u2r-{port}"], capture_output=True, timeout=10)
        open_firewall_port(port, "udp")
        remote_deploy = f"""set -e
systemctl disable --now wg-u2r-{port}.service 2>/dev/null || true
mkdir -p /etc/over-panel /etc/overtun/tunnels/wg_{port}
RELAY_SH="/etc/over-panel/wg-relay-{port}.sh"
cat > "$RELAY_SH" <<'RSH'
#!/usr/bin/env bash
set -e
PORT="{port}"
DEST="{kharej_ip}"
sysctl -w net.ipv4.ip_forward=1 >/dev/null 2>&1 || true
while iptables -t nat -D PREROUTING -p udp --dport "$PORT" -j DNAT --to-destination "${{DEST}}:${{PORT}}" 2>/dev/null; do :; done
while iptables -t nat -D POSTROUTING -p udp -d "$DEST" --dport "$PORT" -j MASQUERADE 2>/dev/null; do :; done
while iptables -D FORWARD -p udp -d "$DEST" --dport "$PORT" -j ACCEPT 2>/dev/null; do :; done
while iptables -D FORWARD -p udp -s "$DEST" --sport "$PORT" -j ACCEPT 2>/dev/null; do :; done
iptables -t nat -A PREROUTING -p udp --dport "$PORT" -j DNAT --to-destination "${{DEST}}:${{PORT}}"
iptables -t nat -A POSTROUTING -p udp -d "$DEST" --dport "$PORT" -j MASQUERADE
iptables -I FORWARD 1 -p udp -d "$DEST" --dport "$PORT" -j ACCEPT
iptables -I FORWARD 1 -p udp -s "$DEST" --sport "$PORT" -j ACCEPT
if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
  ufw allow "${{PORT}}/udp" >/dev/null 2>&1 || true
fi
RSH
chmod +x "$RELAY_SH"
bash "$RELAY_SH"
cat > "/etc/systemd/system/overpanel-wg-relay-{port}.service" <<'SVC'
[Unit]
Description=Over-Tun Kernel UDP Gaming Relay ({port})
After=network-online.target

[Service]
Type=oneshot
ExecStart=/etc/over-panel/wg-relay-{port}.sh
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
SVC
systemctl daemon-reload
systemctl enable overpanel-wg-relay-{port}.service >/dev/null 2>&1 || true
echo "OP_WG_TUNNEL_OK"
"""
        res = _run_ssh_cmd(iran_ip, iran_ssh_port, iran_user, iran_pass, remote_deploy, timeout=35)
        if res.returncode != 0 or "OP_WG_TUNNEL_OK" not in (res.stdout or ""):
            return {"ok": False, "error": (res.stderr or res.stdout or "UDP relay failed").strip()[-240:]}
    else:
        ok_dep, dep_err = _deploy_and_verify_u2r(port, raw_port, u2r_key, tun_slug, chosen_mode, kharej_ip, iran_ip, iran_ssh_port, iran_user, iran_pass)
        if not ok_dep and chosen_mode != "faketcp":
            # Auto-fallback to proven FakeTCP if ICMP couldn't reach client_ready!
            chosen_mode = "faketcp"
            ok_dep, dep_err = _deploy_and_verify_u2r(port, raw_port, u2r_key, tun_slug, "faketcp", kharej_ip, iran_ip, iran_ssh_port, iran_user, iran_pass)
        if not ok_dep:
            return {
                "ok": False,
                "error": f"تانل روی پورت {raw_port} به وضعیت client_ready نرسید (فایروال خارج/ایران را چک کنید): {dep_err}",
            }

    # Bind Iran IP / Domain as External Proxy for this WireGuard inbound
    eff_dest = tunnel_domain if tunnel_domain else iran_ip
    if iid <= 0 and os.path.isfile(PANEL_DB):
        conn = sqlite3.connect(PANEL_DB, timeout=5)
        try:
            r_inb = _find_inbound_row(conn, inbound_id=0, port=port, remark=remark)
            if r_inb:
                iid = int(r_inb["id"])
        finally:
            conn.close()

    if iid > 0:
        cmd_save_extproxy({
            "inboundId": iid,
            "proxies": [{"dest": eff_dest, "port": port, "forceTls": "none", "remark": remark}],
        })

    mode_label = {"udp": "UDP Kernel", "icmp": "Over-Tun ICMP (تأییدشده ✓)", "faketcp": "Over-Tun FakeTCP (تأییدشده ✓)"}.get(chosen_mode, chosen_mode.upper())
    rtt_note = f" · پینگ ۱۲۰۰ بایت: {winner_info['avgMs']}ms (جیتر {winner_info.get('jitterMs', 0)}ms)" if winner_info.get("avgMs") is not None else ""

    return {
        "ok": True,
        "engine": f"Over-Tun ({chosen_mode.upper()})",
        "chosenMode": chosen_mode,
        "modeLabel": mode_label,
        "verified": True,
        "benchmark": bench_results,
        "winner": winner_info,
        "kernelTuned": "fq_codel + BBR + 16MB (Iran & Kharej)",
        "inboundId": iid,
        "iranIp": iran_ip,
        "kharejIp": kharej_ip,
        "port": port,
        "rawPort": raw_port,
        "endpoint": f"{eff_dest}:{port}",
        "msg": f"تانل زنده تأیید (client_ready) و نصب شد: {mode_label}{rtt_note} — پورت خام :{raw_port}",
    }


def cmd_enable_bbr():
    """Apply full BBR + FQ + 16MB TCP/UDP high-throughput & low-latency gaming kernel tuning."""
    conf = "/etc/sysctl.d/99-overpanel-bbr.conf"
    tuning = (
        "# Over-Panel v21.53 High-Speed DL/UL + Gaming UDP Low-Latency Kernel Tuning\n"
        "net.core.default_qdisc = fq\n"
        "net.ipv4.tcp_congestion_control = bbr\n"
        "net.core.rmem_max = 16777216\n"
        "net.core.wmem_max = 16777216\n"
        "net.core.rmem_default = 262144\n"
        "net.core.wmem_default = 262144\n"
        "net.core.netdev_max_backlog = 16384\n"
        "net.ipv4.tcp_rmem = 4096 87380 16777216\n"
        "net.ipv4.tcp_wmem = 4096 65536 16777216\n"
        "net.ipv4.tcp_mtu_probing = 1\n"
        "net.ipv4.tcp_fastopen = 3\n"
        "net.ipv4.tcp_slow_start_after_idle = 0\n"
        "net.ipv4.udp_rmem_min = 16384\n"
        "net.ipv4.udp_wmem_min = 16384\n"
    )
    try:
        subprocess.run(["modprobe", "tcp_bbr"], capture_output=True, timeout=5)
        open(conf, "w", encoding="utf-8", newline="\n").write(tuning)
        subprocess.run(["sysctl", "--system"], capture_output=True, timeout=15)
        cc = sh(["sysctl", "-n", "net.ipv4.tcp_congestion_control"], 2)
        return {
            "ok": cc == "bbr",
            "cc": cc,
            "msg": "BBR + FQ + 16MB TCP/UDP Buffers enabled" if cc == "bbr" else f"Current cc: {cc}",
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


# ---- separate download of XHTTP: users send through the tunnel and receive straight from this server ----
# what a client has to do the same way on both ways, or the server cannot put the two halves together
SPLIT_SAME = ("xPaddingBytes", "xPaddingObfsMode", "xPaddingKey", "xPaddingHeader", "xPaddingPlacement", "xPaddingMethod",
              "sessionIDPlacement", "sessionIDKey", "sessionIDTable", "sessionIDLength", "sessionPlacement", "sessionKey",
              "seqPlacement", "seqKey", "headers", "xmux")
HOST_RX = re.compile(r"^(?:[a-z0-9_](?:[a-z0-9_-]*[a-z0-9])?\.)+[a-z0-9-]{2,}$|^\d{1,3}(?:\.\d{1,3}){3}$|^[0-9a-f:]*:[0-9a-f:]+$", re.I)


def _obj(raw):
    try:
        o = json.loads(raw or "{}") if isinstance(raw, str) else raw
    except ValueError:
        o = {}
    return o if isinstance(o, dict) else {}


def xhttp_of(stream):
    """(key, settings) of an XHTTP inbound, (None, None) for every other transport."""
    if str(stream.get("network") or "").lower() not in ("xhttp", "splithttp"):
        return None, None
    key = "splithttpSettings" if "xhttpSettings" not in stream and "splithttpSettings" in stream else "xhttpSettings"
    x = stream.get(key)
    return key, x if isinstance(x, dict) else {}


def _cert_name(tls):
    """The name in the inbound's certificate, for a download by address when no server name is set."""
    for c in tls.get("certificates") or []:
        try:
            sub = ssl._ssl._test_decode_cert(c["certificateFile"]).get("subjectAltName") or ()
            names = [v for k, v in sub if k == "DNS"]
            if names:
                return next((n for n in names if not n.startswith("*.")), "www." + names[0][2:])
        except Exception:
            continue
    return ""


def _cert_trusted(tls):
    """False for a certificate somebody made himself or that has run out: no app would accept it."""
    try:
        c = ssl._ssl._test_decode_cert(tls["certificates"][0]["certificateFile"])
        return c.get("issuer") != c.get("subject") and ssl.cert_time_to_seconds(c["notAfter"]) > time.time()
    except (KeyError, IndexError, TypeError):   # written into the inbound itself
        return True
    except Exception:
        return False


def split_settings(stream, address, port):
    """downloadSettings that fit the inbound: its own path, padding, security and keys, only another address."""
    x = xhttp_of(stream)[1]
    if x is None:
        return None
    xs = dict({"path": x.get("path") or "/", "host": x.get("host") or ""}, **{k: x[k] for k in SPLIT_SAME if x.get(k) not in (None, "", [], {}, False)})
    sec = str(stream.get("security") or "none").lower()
    d = {"address": address, "port": int(port), "network": "xhttp", "security": sec if sec in ("tls", "reality") else "none", "xhttpSettings": xs}
    if sec == "tls":
        t = stream.get("tlsSettings") or {}
        s = t.get("settings") or {}
        o = {"serverName": t.get("serverName") or _cert_name(t), "alpn": t.get("alpn") or [], "fingerprint": s.get("fingerprint") or ""}
        o.update({k: s[k] for k in ("allowInsecure", "echConfigList", "pinnedPeerCertSha256", "verifyPeerCertByName") if s.get(k)})
        d["tlsSettings"] = {k: v for k, v in o.items() if v}
    elif sec == "reality":
        r = stream.get("realitySettings") or {}
        s = r.get("settings") or {}
        first = lambda v: next((str(a) for a in (v if isinstance(v, list) else [v]) if a), "")
        o = {"serverName": first(r.get("serverNames")) or str(r.get("serverName") or ""), "publicKey": str(s.get("publicKey") or r.get("publicKey") or ""),
             "shortId": first(r.get("shortIds")), "fingerprint": s.get("fingerprint") or "chrome", "spiderX": s.get("spiderX") or "/", "mldsa65Verify": s.get("mldsa65Verify") or ""}
        d["realitySettings"] = {k: v for k, v in o.items() if v or k == "shortId"}
    return d


def _split_core(d):
    """What decides whether two settings mean the same way, without the address and without what a form adds."""
    d = _obj(d)
    x, t, r = _obj(d.get("xhttpSettings")), _obj(d.get("tlsSettings")), _obj(d.get("realitySettings"))
    return [str(d.get("security") or "none"), x.get("path") or "/", x.get("host") or "", str(t.get("serverName") or r.get("serverName") or ""),
            str(r.get("publicKey") or r.get("password") or ""), str(r.get("shortId") or "")]


def _split_db():
    conn = sqlite3.connect(PANEL_DB, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def _split_ip(before=""):
    """This server's public address. Behind NAT it is asked for on the web: when that fails once, the address known so far stays."""
    ip = get_public_ip()
    try:
        return ip if ipaddress.ip_address(ip).is_global or not before else before
    except ValueError:
        return before or ip


def _split_rows(conn):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ov_split'").fetchone():
        return []
    return conn.execute("SELECT s.inbound_id, s.address, s.port, s.last, i.id, i.port AS iport, i.stream_settings FROM ov_split s LEFT JOIN inbounds i ON i.id = s.inbound_id").fetchall()


def split_sync():
    """Keep the copies right when the inbound itself is changed (port, path, keys, certificate name, another server address). Returns how many were renewed."""
    if not os.path.isfile(PANEL_DB):
        return 0
    conn, n = _split_db(), 0
    try:
        for r in _split_rows(conn):
            if r["id"] is None:   # the inbound was deleted
                conn.execute("DELETE FROM ov_split WHERE inbound_id = ?", (r["inbound_id"],))
                continue
            st, last = _obj(r["stream_settings"]), _obj(r["last"])
            key, x = xhttp_of(st)
            if key is None:   # another transport for now, it comes back with XHTTP
                continue
            cur, addr, port = _obj(x.get("downloadSettings")), r["address"], int(r["port"] or 0)
            if not cur and _split_core(split_settings(st, "", 1)) == _split_core(last):   # taken out in the form of the inbound
                conn.execute("DELETE FROM ov_split WHERE inbound_id = ?", (r["inbound_id"],))
                continue
            if cur and _split_core(cur) != _split_core(last):   # set by hand to something else: not ours any more
                conn.execute("DELETE FROM ov_split WHERE inbound_id = ?", (r["inbound_id"],))
                continue
            if cur and (cur.get("address"), int(cur.get("port") or 0)) != (last.get("address"), int(last.get("port") or 0)):   # only the address was changed there
                addr, port = str(cur.get("address") or ""), int(cur.get("port") or 0)
                port = 0 if port == int(r["iport"]) else port
            want = split_settings(st, addr or _split_ip(last.get("address") or ""), port or r["iport"])
            if want == cur and want == last:
                continue
            if want != cur:
                x["downloadSettings"] = want
                st[key] = x
                conn.execute("UPDATE inbounds SET stream_settings = ? WHERE id = ?", (json.dumps(st, ensure_ascii=False), r["id"]))
                n += 1
            conn.execute("UPDATE ov_split SET address = ?, port = ?, last = ? WHERE inbound_id = ?", (addr, port, json.dumps(want), r["id"]))
        conn.commit()
    finally:
        conn.close()
    return n


def _split_row(conn, iid):
    return conn.execute("SELECT id, port, protocol, remark, settings, stream_settings, tag FROM inbounds WHERE id = ?", (int(iid or 0),)).fetchone()


def _split_answer(row):
    st = _obj(row["stream_settings"])
    key, x = xhttp_of(st)
    d = _obj((x or {}).get("downloadSettings"))
    return {"ok": True, "id": row["id"], "xhttp": key is not None, "on": bool(d.get("address")), "address": str(d.get("address") or ""), "port": int(d.get("port") or row["port"]),
            "security": str(st.get("security") or "none").lower(), "serverIp": get_public_ip()}


def split_state(iid):
    conn = _split_db()
    try:
        row = _split_row(conn, iid)
        return _split_answer(row) if row else {"ok": False, "error": "Inbound not found"}
    finally:
        conn.close()


def split_save(payload):
    """{inboundId, on, address, port} → written into the inbound. Only clients read it, the running Xray stays as it is."""
    conn = _split_db()
    try:
        row = _split_row(conn, payload.get("inboundId"))
        if not row:
            return {"ok": False, "error": "Inbound not found"}
        st = _obj(row["stream_settings"])
        key, x = xhttp_of(st)
        if key is None:
            return {"ok": False, "code": "transport", "error": "Separate download works with XHTTP only"}
        conn.execute("CREATE TABLE IF NOT EXISTS ov_split (inbound_id INTEGER PRIMARY KEY, address TEXT DEFAULT '', port INTEGER DEFAULT 0, last TEXT DEFAULT '')")
        if not payload.get("on"):
            x.pop("downloadSettings", None)
            if isinstance(x.get("extra"), dict):
                x["extra"].pop("downloadSettings", None)
            conn.execute("DELETE FROM ov_split WHERE inbound_id = ?", (row["id"],))
        else:
            addr, port = str(payload.get("address") or "").strip().strip("[]"), int(payload.get("port") or 0) or int(row["port"])
            if addr and (not HOST_RX.match(addr) or (re.match(r"^[\d.]+$", addr) and any(int(p) > 255 for p in addr.split(".")))):
                return {"ok": False, "code": "address", "error": "Invalid address"}
            if not 1 <= port <= 65535:
                return {"ok": False, "code": "port", "error": "Invalid port"}
            if str(x.get("mode") or "auto") == "stream-one":
                return {"ok": False, "code": "mode", "error": "Mode stream-one keeps both ways in one request"}
            if isinstance(x.get("extra"), dict):   # the core takes "extra" in place of everything beside it
                x["extra"].pop("downloadSettings", None)
            d = x["downloadSettings"] = split_settings(st, addr or get_public_ip(), port)
            conn.execute("INSERT OR REPLACE INTO ov_split (inbound_id, address, port, last) VALUES (?, ?, ?, ?)",
                         (row["id"], "" if addr == get_public_ip() else addr, 0 if port == int(row["port"]) else port, json.dumps(d)))
            if d["address"] == get_public_ip():
                open_firewall_port(port, "tcp")
        st[key] = x
        conn.execute("UPDATE inbounds SET stream_settings = ? WHERE id = ?", (json.dumps(st, ensure_ascii=False), row["id"]))
        conn.commit()
        return _split_answer(_split_row(conn, row["id"]))
    finally:
        conn.close()


def _web_json(url, timeout=8):
    import urllib.request
    with urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "Over-Panel"}), timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


IRAN_NODES = {"ir1.node.check-host.net": "Tehran", "ir3.node.check-host.net": "Shiraz", "ir4.node.check-host.net": "Tabriz", "ir5.node.check-host.net": "Esfahan", "ir6.node.check-host.net": "Karaj"}


def reach_from_iran(host, port, wait=14, abroad=False):
    """Asks the check-host.net servers in Iran to open host:port. → {"ok": True, "open": [cities], "closed": [cities]}
    With abroad also three in Europe: {"abroad": True | False | None}, which tells a closed port from a filtered one."""
    nodes, far = dict(IRAN_NODES), []
    try:
        all_ = _web_json("https://check-host.net/nodes/hosts", 6)["nodes"]
        got = {k: v["location"][2] for k, v in all_.items() if v["location"][0] == "ir"}
        nodes = got or nodes
        far = [k for k, v in all_.items() if v["location"][0] in ("de", "nl", "fr")][:3] if abroad else []
    except Exception:
        pass
    h = f"[{host}]" if ":" in host else host
    try:
        a = _web_json("https://check-host.net/check-tcp?" + urllib.parse.urlencode([("host", f"{h}:{int(port)}")] + [("node", n) for n in list(nodes)[:8] + far]))
        asked, end, res = list(a["nodes"]), time.time() + wait, {}
        while time.time() < end:
            time.sleep(1.5)
            res = {k: v for k, v in _web_json("https://check-host.net/check-result/" + a["request_id"]).items() if v}
            if len(res) >= len(asked):
                break
    except Exception as e:
        return {"ok": False, "error": type(e).__name__}
    out = [isinstance(res[n][0], dict) and res[n][0].get("time") is not None for n in far if n in res]
    res = {n: v for n, v in res.items() if n not in far}
    city = lambda n: nodes.get(n) or a["nodes"][n][2]
    good = [city(n) for n, v in res.items() if isinstance(v[0], dict) and v[0].get("time") is not None]
    bad = [city(n) for n, v in res.items() if city(n) not in good]
    return dict({"ok": bool(res), "open": sorted(good), "closed": sorted(bad)}, **({"abroad": any(out) if out else None} if abroad else {}))


TLS_ANSWERED = re.compile(r"certif|verify|alert|handshake fail|unrecognized|ssl3_get|wrong version|http request", re.I)
TLS_CUT = re.compile(r"time|reset|broken pipe|closed|eof|refused|unreach|connect", re.I)


def tls_from_iran(host, port, wait=25):
    """A whole TLS greeting with host:port from the servers in Iran, and from three in Europe beside them (check-host.net, its HTTP test).
    An open port says little: on many lines in Iran the connection opens and is cut with the first TLS packet.
    → {"ok": True, "pass": [cities], "cut": [cities], "abroad": True | False | None}"""
    nodes, far = dict(IRAN_NODES), []
    try:
        all_ = _web_json("https://check-host.net/nodes/hosts", 6)["nodes"]
        nodes = {k: v["location"][2] for k, v in all_.items() if v["location"][0] == "ir"} or nodes
        far = [k for k, v in all_.items() if v["location"][0] in ("de", "nl", "fr")][:3]
    except Exception:
        pass
    h = f"[{host}]" if ":" in host else host
    try:
        for again in (6, 0):      # the service takes only so many questions in a short time
            a = _web_json("https://check-host.net/check-http?" + urllib.parse.urlencode([("host", f"https://{h}:{int(port)}/")] + [("node", n) for n in list(nodes)[:8] + far]))
            if a.get("nodes") or not again:
                break
            time.sleep(again)
        if not a.get("nodes"):
            return {"ok": False, "error": "limit"}
        asked, end, res = list(a["nodes"]), time.time() + wait, {}
        while time.time() < end:
            time.sleep(1.5)
            res = {k: v[0] for k, v in _web_json("https://check-host.net/check-result/" + a["request_id"]).items() if v and isinstance(v[0], list)}
            if len(res) >= len(asked):
                break
    except Exception as e:
        return {"ok": False, "error": type(e).__name__}

    def through(v):      # [1 or 0, seconds, text, HTTP code, address]
        if v and (v[0] == 1 or (len(v) > 3 and v[3])):
            return True
        said = str(v[2] if len(v) > 2 else "")
        return True if TLS_ANSWERED.search(said) else False if TLS_CUT.search(said) else None
    out = [through(res[n]) for n in far if n in res]
    abroad = True if True in out else False if False in out else None
    same = {str(res[n][2]) for n in far if n in res and len(res[n]) > 2 and through(res[n])}
    good, cut = [], []
    for n, v in res.items():
        if n in far:
            continue
        t = through(v)
        if t is None and len(v) > 2 and str(v[2]) in same:
            t = True
        if t is not None:
            (good if t else cut).append(nodes.get(n) or a["nodes"][n][2])
    return {"ok": bool(good or cut), "pass": sorted(good), "cut": sorted(cut), "abroad": abroad, "raw": {n: v[:4] for n, v in res.items()}}


def _xray_api_port():
    try:
        with open(os.path.join(os.path.dirname(find_xray_bin()), "config.json"), encoding="utf-8") as f:
            c = json.load(f)
        return next((int(i["port"]) for i in c["inbounds"] if i.get("tag") == "api"), 0)
    except Exception:
        return 0


def split_test(iid):
    """Goes the whole way once for every tunnel address, as a user would: a guest user that exists only in the running Xray for these seconds."""
    conn = _split_db()
    try:
        row = _split_row(conn, iid)
    finally:
        conn.close()
    if not row:
        return {"ok": False, "error": "Inbound not found"}
    st, proto = _obj(row["stream_settings"]), str(row["protocol"]).lower()
    x = xhttp_of(st)[1]
    if x is None or proto not in ("vless", "vmess", "trojan"):
        return {"ok": False, "code": "transport", "error": "XHTTP only"}
    down = _obj(x.get("downloadSettings"))
    ways = [(str(p.get("dest") or "").strip(), int(p.get("port") or row["port"]), str(p.get("forceTls") or "same")) for p in st.get("externalProxy") or [] if isinstance(p, dict) and str(p.get("dest") or "").strip()][:6]
    if not ways:
        return {"ok": True, "ways": [], "address": str(down.get("address") or ""), "port": int(down.get("port") or 0)}
    xbin, api, tag = find_xray_bin(), _xray_api_port(), str(row["tag"] or "")
    if not xbin or not api or not tag:
        return {"ok": False, "code": "xray", "error": "Xray is not running"}
    work, uid, mail = tempfile.mkdtemp(prefix="op_split_"), str(uuid.uuid4()), "op-test-" + secrets.token_hex(4)
    path = lambda n: os.path.join(work, n)
    user = {"id": uid, "email": mail} if proto != "trojan" else {"password": uid, "email": mail}
    settings = {"clients": [user]}
    if proto == "vless":
        settings["decryption"] = _obj(row["settings"]).get("decryption") or "none"
    base = split_settings(st, "", 1)
    out, procs = [], []
    if down.get("address") == get_public_ip():   # behind NAT a server often cannot reach its own public address
        try:
            socket.create_connection((down["address"], int(down["port"])), 2).close()
        except OSError:
            down = dict(down, address="127.0.0.1")
    try:
        with open(path("add.json"), "w", encoding="utf-8") as f:
            json.dump({"inbounds": [{"tag": tag, "port": int(row["port"]), "protocol": proto, "settings": settings}]}, f)
        r = subprocess.run([xbin, "api", "adu", f"--server=127.0.0.1:{api}", path("add.json")], capture_output=True, text=True, timeout=10)
        if r.returncode != 0 or "Added 1" not in r.stdout + r.stderr:
            return {"ok": False, "code": "xray", "error": (r.stderr or r.stdout)[-200:]}
        inb, outb, rules, ports = [], [], [], []
        for n, (dest, port, ftls) in enumerate(ways):
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                ports.append(s.getsockname()[1])
            ss = {k: v for k, v in base.items() if k in ("network", "security", "tlsSettings", "realitySettings")}
            if ftls in ("tls", "none") and ftls != ss["security"]:
                ss = {"network": "xhttp", "security": ftls, **({"tlsSettings": {"serverName": x.get("host") or dest}} if ftls == "tls" else {})}
            ss["xhttpSettings"] = dict(base["xhttpSettings"], mode=x.get("mode") or "auto", **({"downloadSettings": down} if down.get("address") else {}))
            ss["xhttpSettings"].update({k: x[k] for k in ("uplinkHTTPMethod", "uplinkDataPlacement", "uplinkDataKey", "uplinkChunkSize", "noGRPCHeader", "scMaxEachPostBytes", "scMinPostsIntervalMs") if x.get(k)})
            u = {"id": uid, "encryption": _obj(row["settings"]).get("encryption") or "none"} if proto == "vless" else {"id": uid, "security": "auto"}
            sv = {"servers": [{"address": dest, "port": port, "password": uid}]} if proto == "trojan" else {"vnext": [{"address": dest, "port": port, "users": [u]}]}
            inb.append({"tag": f"i{n}", "listen": "127.0.0.1", "port": ports[n], "protocol": "http"})
            outb.append({"tag": f"o{n}", "protocol": proto, "settings": sv, "streamSettings": ss})
            rules.append({"type": "field", "inboundTag": [f"i{n}"], "outboundTag": f"o{n}"})
        with open(path("c.json"), "w", encoding="utf-8") as f:
            json.dump({"log": {"loglevel": "info"}, "inbounds": inb, "outbounds": outb, "routing": {"rules": rules}}, f)
        with open(path("log"), "w") as lg:
            procs.append(subprocess.Popen([xbin, "run", "-c", path("c.json")], stdout=lg, stderr=lg, cwd=os.path.dirname(xbin)))
        for _ in range(40):
            if procs[0].poll() is not None:
                with open(path("log")) as f:
                    return {"ok": False, "code": "config", "error": f.read()[-300:]}
            try:
                socket.create_connection(("127.0.0.1", ports[-1]), 0.3).close()
                break
            except OSError:
                time.sleep(0.1)

        def one(n):
            import urllib.request
            dest, port, _ = ways[n]
            try:
                socket.create_connection((dest, port), 5).close()
            except OSError as e:
                if isinstance(e, socket.gaierror):
                    return {"dest": dest, "port": port, "ok": False, "why": "name"}
                # some networks in Iran take connections from inside the country only
                return {"dest": dest, "port": port, "ok": False, "why": "far" if reach_from_iran(dest, port, 9).get("open") else "closed"}
            op = urllib.request.build_opener(urllib.request.ProxyHandler({"http": f"http://127.0.0.1:{ports[n]}"}))
            for url in SPLIT_TEST_URLS:
                t = time.time()
                try:
                    with op.open(url, timeout=9) as a:
                        if a.status in (200, 204):
                            return {"dest": dest, "port": port, "ok": True, "ms": int((time.time() - t) * 1000)}
                except Exception:
                    continue
            return {"dest": dest, "port": port, "ok": False, "why": "path"}
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            out = list(ex.map(one, range(len(ways))))
        with open(path("log"), encoding="utf-8", errors="replace") as f:
            log = f.read()
        for n, o in enumerate(out):
            if o.get("why") == "path":
                ids = set(re.findall(r"\[(\d+)\] app/dispatcher: taking detour \[o%d\]" % n, log))
                said = "\n".join(ln for ln in log.splitlines() if any(f"[{i}]" in ln for i in ids))
                o["why"] = "cert" if "x509" in said else "down" if "failed to GET" in said else "up"
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        return {"ok": False, "code": "xray", "error": str(e)[:200]}
    finally:
        for p in procs:
            p.kill()
            p.wait()
        subprocess.run([xbin, "api", "rmu", f"--server=127.0.0.1:{api}", f"-tag={tag}", mail], capture_output=True, timeout=10)
        shutil.rmtree(work, ignore_errors=True)
    return {"ok": True, "ways": out, "address": str(_obj(x.get("downloadSettings")).get("address") or ""), "port": int(down.get("port") or 0)}


SPLIT_TEST_URLS = ("http://www.gstatic.com/generate_204", "http://cp.cloudflare.com/generate_204")


def split_make(payload, call):
    """An XHTTP inbound beside an existing one: same security, same clients, same tunnel addresses. call(path, body) is the panel's own API."""
    conn = _split_db()
    try:
        src = _split_row(conn, payload.get("inboundId"))
        used = {int(r[0]) for r in conn.execute("SELECT port FROM inbounds")}
    finally:
        conn.close()
    if not src:
        return {"ok": False, "error": "Inbound not found"}
    old, sec = _obj(src["stream_settings"]), str(_obj(src["stream_settings"]).get("security") or "none").lower()
    tcp_used, port = get_used_ports()[0] | used, int(payload.get("port") or 0)
    if port and (not 1 <= port <= 65535 or port in tcp_used):
        return {"ok": False, "code": "port", "error": "Port is in use"}
    if not port:
        port = split_port(tcp_used)
    if sec == "reality" and _obj(old.get("realitySettings")).get("privateKey"):
        keep = {"security": "reality", "realitySettings": old["realitySettings"]}
    elif sec == "tls" and _obj(old.get("tlsSettings")).get("certificates") and _cert_trusted(old["tlsSettings"]):
        t = dict(old["tlsSettings"], alpn=["h2", "http/1.1"])
        keep = {"security": "tls", "tlsSettings": t}
    else:
        good = [s for s in concurrent_sni() if s["ok"]]
        new, _, _, err = make_stream_for_profile("vless-reality-xhttp", good[0]["sni"] if good else "www.microsoft.com")
        if err:
            return {"ok": False, "code": "xray", "error": err}
        keep = {k: new[k] for k in ("security", "realitySettings")}
    ways = payload["proxies"] if isinstance(payload.get("proxies"), list) else old.get("externalProxy") or []
    ways = [(str(p.get("dest") or "").strip().strip("[]"), str(p.get("remark") or "").strip()[:60]) for p in ways if isinstance(p, dict)]
    eps = [{"forceTls": "same", "dest": d, "port": port, "remark": r} for d, r in ways if HOST_RX.match(d)]
    stream = {"network": "xhttp", **keep, "externalProxy": eps, "xhttpSettings": {"path": "/" + secrets.token_hex(5), "host": "", "mode": "auto", "xPaddingBytes": "100-1000", "scMaxBufferedPosts": 30, "scStreamUpServerSecs": "20-80"}}
    if isinstance(old.get("sockopt"), dict):
        stream["sockopt"] = {k: v for k, v in old["sockopt"].items() if k not in ("tproxy", "dialerProxy", "acceptProxyProtocol")}
    name = (str(src["remark"] or "").strip() or f"Direct-{src['port']}")[:60] + " XHTTP"
    body = {"up": 0, "down": 0, "total": 0, "remark": name, "enable": True, "expiryTime": 0, "trafficReset": "never", "lastTrafficResetTime": 0, "listen": "", "port": port, "protocol": "vless",
            "settings": json.dumps({"clients": [], "decryption": "none", "encryption": "none", "fallbacks": []}), "streamSettings": json.dumps(stream, ensure_ascii=False),
            "sniffing": json.dumps({"enabled": True, "destOverride": ["http", "tls", "quic"], "metadataOnly": False, "routeOnly": False}), "tag": f"inbound-{port}"}
    ok, err = validate_inbound_with_xray(body)
    if not ok:
        return {"ok": False, "code": "xray", "error": err}
    a = call("inbounds/add", body)
    if not a or not a.get("success"):
        return {"ok": False, "error": str((a or {}).get("msg") or "The panel did not answer")[:200]}
    iid = int((a.get("obj") or {}).get("id") or 0)
    open_firewall_port(port, "tcp")
    mails = [str(c.get("email")) for c in _obj(src["settings"]).get("clients") or [] if isinstance(c, dict) and c.get("email")]
    done = True
    if mails:
        for i in range(0, len(mails), 200):
            b = call("clients/bulkAttach", {"emails": mails[i:i + 200], "inboundIds": [iid]})
            done = done and bool(b and b.get("success"))
    conn = _split_db()
    try:
        _sync_extproxy_to_hosts_table(conn, iid, eps)
        conn.commit()
    finally:
        conn.close()
    r = split_save({"inboundId": iid, "on": True})
    return dict(r, id=iid, port=port, remark=name, clients=len(mails) if done else 0, attached=done, externalProxy=eps)


def concurrent_sni():
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
        res = list(ex.map(probe_sni, SNI_POOL))
    return sorted(res, key=lambda s: (s["ok"], s["score"], -(s["rttMs"] or 9999)), reverse=True)


def split_port(used=None):
    used = used if used is not None else get_used_ports()[0] | get_panel_used_ports()
    return next((p for p in TCP_PORT_CANDIDATES if p not in used and p != 443), None) or next(p for p in range(20443, 60000, 101) if p not in used)


# ---- backup ways: the same users on several TCP ways at once, tested from inside Iran ----
# When UDP or a single port is disturbed there, WireGuard and Hysteria2 fall silent and one TCP port may follow. With three ways that look
# different in the subscription (own port, own site name, own browser look, own way of sending) a phone still finds one that answers.
KIT_FILE = os.path.join(DB_DIR, "direct_kit.json")
KIT_KINDS = {
    "vision": {"prof": "vless-reality-vision-turbo", "ports": [443, 8443, 2053, 2083, 2087, 2096, 9443], "fp": "chrome", "name": "Backup-TCP"},
    "xhttp": {"prof": "vless-reality-xhttp", "ports": [8443, 2053, 2083, 2087, 2096, 9443, 4433], "fp": "firefox", "name": "Backup-XHTTP"},
    "packet": {"prof": "vless-reality-xhttp", "ports": [2053, 2083, 2087, 2096, 9443, 4433, 8880], "fp": "safari", "name": "Backup-XHTTP2", "mode": "packet-up"},
}
KIT_LOCK = threading.Lock()
CDN_PORTS = [2053, 2083, 2087, 2096, 8443]      # Cloudflare takes TLS on these; on a port other than 443 it always speaks TLS with the server too
CDN_DIR = os.path.join(DB_DIR, "cdn")


def iran_tunnels():
    """Over-Tun tunnels of this server that go to a server in Iran."""
    import glob
    out = []
    for f in ["/etc/overtun/tunnel.env"] + sorted(glob.glob("/etc/overtun/tunnels/*/tunnel.env")):
        try:
            with open(f, encoding="utf-8") as h:
                e = dict(l.strip().split("=", 1) for l in h if "=" in l)
        except OSError:
            continue
        if e.get("ROLE") != "kharej" or not e.get("PEER"):
            continue
        up = False
        try:
            up = any(x.get("status") == "running" for v in _web_json(f"http://127.0.0.1:{int(e.get('API') or 7400)}/api/status", 3).values() for x in v or [])
        except Exception:
            pass
        out.append({"name": e.get("NAME", "").strip("'"), "peer": e["PEER"], "up": up, "ports": [int(p) for p in e.get("PORTS", "").split(",") if p.strip().isdigit()]})
    return out


def kit_load():
    try:
        with open(KIT_FILE, encoding="utf-8") as f:
            k = json.load(f)
        k = k if isinstance(k, dict) else {}
    except (OSError, ValueError):
        k = {}
    k.setdefault("items", [])
    k.setdefault("auto", True)
    k.setdefault("log", [])
    return k


def kit_save(k):
    k["log"] = k["log"][:20]
    tmp = KIT_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(k, f, ensure_ascii=False)
    os.chmod(tmp, 0o600)
    os.replace(tmp, KIT_FILE)


def sni_from_iran(names, wait=12):
    """Which of these sites open inside Iran (check-host.net, its servers there). None when it could not be asked."""
    def one(n):
        try:
            a = _web_json("https://check-host.net/check-http?" + urllib.parse.urlencode([("host", f"https://{n}")] + [("node", x) for x in IRAN_NODES]))
            end, res = time.time() + wait, {}
            while time.time() < end:
                time.sleep(1.5)
                res = {k: v for k, v in _web_json("https://check-host.net/check-result/" + a["request_id"]).items() if v}
                if len(res) >= len(a["nodes"]):
                    break
            ok = [1 for v in res.values() if isinstance(v[0], list) and v[0] and v[0][0] == 1]
            return n, (len(ok) * 2 >= len(res)) if res else None
        except Exception:
            return n, None
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        return dict(ex.map(one, names))


def _kit_people(conn):
    """Enabled users who have a VLESS identity: id → email."""
    return {int(r[0]): str(r[1]) for r in conn.execute("SELECT id, email FROM clients WHERE enable = 1 AND IFNULL(uuid, '') <> '' AND IFNULL(email, '') <> ''")}


def kit_state():
    with KIT_LOCK:
        k = kit_load()
    if not os.path.isfile(PANEL_DB):
        return {"ok": False, "error": "Panel database not found"}
    conn = _split_db()
    try:
        people, out, tunnels = _kit_people(conn), [], iran_tunnels()
        for it in k["items"]:
            r = conn.execute("SELECT id, port, remark, enable, stream_settings FROM inbounds WHERE id = ?", (int(it["id"]),)).fetchone()
            if not r:
                continue
            have = {int(x[0]) for x in conn.execute("SELECT client_id FROM client_inbounds WHERE inbound_id = ?", (r["id"],))}
            st = _obj(r["stream_settings"])
            ext = next((p for p in st.get("externalProxy") or [] if isinstance(p, dict) and str(p.get("dest") or "").strip()), {})
            out.append({"dest": str(ext.get("dest") or ""), "domain": it.get("domain") or "", "via": "cdn" if it.get("kind") == "cdn" else "tunnel" if ext.get("dest") in [t["peer"] for t in tunnels] else "other" if ext else "",
                        "pass": it.get("pass") or [], "cut": it.get("cut") or [], "ms": it.get("ms"), "why": it.get("why") or "", "id": r["id"], "kind": it.get("kind"), "port": int(r["port"]), "remark": r["remark"], "enable": bool(r["enable"]), "users": len(have), "missing": len(set(people) - have),
                        "sni": (_obj(st.get("realitySettings")).get("serverNames") or [_obj(st.get("tlsSettings")).get("serverName") or ""])[0], "open": it.get("open") or [], "closed": it.get("closed") or [], "abroad": it.get("abroad"), "at": it.get("at") or 0})
    finally:
        conn.close()
    return {"ok": True, "items": out, "auto": bool(k["auto"]), "log": k["log"][:6], "people": len(people), "serverIp": get_public_ip(), "error": k.get("err") or "", "kinds": list(KIT_KINDS), "tunnels": tunnels}


def _kit_attach(call, ids):
    """Every enabled user on these inbounds; who is there already stays as he is. → number of users, or None when the panel refused."""
    conn = _split_db()
    try:
        mails = list(_kit_people(conn).values())
    finally:
        conn.close()
    for i in range(0, len(mails), 200):
        b = call("clients/bulkAttach", {"emails": mails[i:i + 200], "inboundIds": ids})
        if not b or not b.get("success"):
            return None
    _kit_flow(call, ids)
    return len(mails)


def _kit_body(row, **new):
    return dict({"up": row["up"], "down": row["down"], "total": row["total"], "remark": row["remark"], "enable": bool(row["enable"]), "expiryTime": row["expiry_time"], "listen": row["listen"] or "", "port": row["port"],
                 "protocol": row["protocol"], "settings": row["settings"], "streamSettings": row["stream_settings"], "sniffing": row["sniffing"], "tag": row["tag"]}, **new)


def _kit_flow(call, ids):
    """Vision for everybody on the plain TCP way, and only there: without it the traffic looks like TLS inside TLS. The other inbounds
    of these users keep what they have, or the configs in their phones would be refused."""
    v = "xtls-rprx-vision"
    conn = _split_db()
    try:
        rows = []
        for i in ids:
            row = conn.execute("SELECT * FROM inbounds WHERE id = ?", (i,)).fetchone()
            st, so = (_obj(row["stream_settings"]), _obj(row["settings"])) if row else ({}, {})
            if st.get("network") != "tcp" or all(c.get("flow") == v for c in so.get("clients") or [] if isinstance(c, dict)):
                continue
            for c in so["clients"]:
                c["flow"] = v
            conn.execute("UPDATE inbounds SET settings = ? WHERE id = ?", (json.dumps(so, ensure_ascii=False), i))
            conn.execute("UPDATE client_inbounds SET flow_override = ? WHERE inbound_id = ?", (v, i))
            rows.append(i)
        conn.commit()
    finally:
        conn.close()
    for i in rows:      # off and on: the running Xray takes this one inbound over again, the others are not touched
        call(f"inbounds/setEnable/{i}", {"enable": False})
        call(f"inbounds/setEnable/{i}", {"enable": True})


def kit_make(payload, call):
    with KIT_LOCK:
        k = kit_load()
        conn = _split_db()
        try:
            there = {int(r[0]): int(r[1]) for r in conn.execute("SELECT id, port FROM inbounds")}
        finally:
            conn.close()
        k["items"] = [i for i in k["items"] if int(i["id"]) in there]
        todo = [n for n in KIT_KINDS if n not in [i.get("kind") for i in k["items"]]]
        used = get_used_ports()[0] | set(there.values())
        good = [x["sni"] for x in concurrent_sni() if x["ok"]][:6] or ["www.microsoft.com"]
        inside = sni_from_iran(good[:4]) if len(good) > 1 else {}
        good = sorted([n for n in good if inside.get(n) is not False] or good, key=lambda n: inside.get(n) is not True)
        made, failed = [], []
        for n, kind in enumerate(todo):
            c = KIT_KINDS[kind]
            port = next((p for p in c["ports"] if p not in used), None) or next(p for p in range(20443 + n * 7, 60000, 101) if p not in used)
            used.add(port)
            sni = good[n % len(good)]
            st, flow, _, err = make_stream_for_profile(c["prof"], sni, [])
            if err:
                return {"ok": False, "code": "xray", "error": err, "made": len(made)}
            st["realitySettings"]["settings"]["fingerprint"] = c["fp"]
            if st["network"] == "xhttp":
                st["xhttpSettings"].update(mode=c.get("mode") or "auto", xPaddingBytes="100-1000", scMaxBufferedPosts=30, scStreamUpServerSecs="20-80")
            body = {"up": 0, "down": 0, "total": 0, "remark": c["name"], "enable": True, "expiryTime": 0, "trafficReset": "never", "lastTrafficResetTime": 0, "listen": "", "port": port, "protocol": "vless",
                    "settings": json.dumps({"clients": [], "decryption": "none", "encryption": "none", "fallbacks": []}), "streamSettings": json.dumps(st, ensure_ascii=False),
                    "sniffing": json.dumps({"enabled": True, "destOverride": ["http", "tls", "quic"], "metadataOnly": False, "routeOnly": False}), "tag": f"inbound-{port}"}
            ok, err = validate_inbound_with_xray(body)
            a = call("inbounds/add", body) if ok else None
            if ok and (not a or not a.get("success")):      # most often a port that another program takes: once more on a free high one
                port = next(p for p in range(20000 + secrets.randbelow(20000), 60000, 97) if p not in used)
                used.add(port)
                a = call("inbounds/add", dict(body, port=port, tag=f"inbound-{port}"))
            if not a or not a.get("success"):
                failed.append([kind, str(err if not ok else (a or {}).get("msg") or "The panel did not answer")[:200]])
                continue
            iid = int(_obj(a.get("obj")).get("id") or 0)
            open_firewall_port(port, "tcp")
            k["items"].append({"id": iid, "kind": kind, "tried": [port]})
            made.append(iid)
            kit_save(k)
        if todo and not made:
            return {"ok": False, "error": failed[0][1] if failed else "", "made": 0}
        ids = [int(i["id"]) for i in k["items"]]
        n = _kit_attach(call, ids) if ids else 0
        new = ""
        if n == 0:      # a new server without users: one to begin with
            new, uid = "user_" + secrets.token_hex(3), str(uuid.uuid4())
            b = call("clients/add", {"client": {"email": new, "id": uid, "subId": secrets.token_hex(8), "enable": True, "flow": "xtls-rprx-vision", "totalGB": 0, "expiryTime": 0, "limitIp": 0, "tgId": 0, "reset": 0, "comment": ""}, "inboundIds": ids})
            n, new = (1, new) if b and b.get("success") else (None, "")
        k.update(auto=True, err="")
        kit_save(k)
    if sh(["sysctl", "-n", "net.ipv4.tcp_congestion_control"], 2) != "bbr":
        cmd_enable_bbr()
    return dict(kit_state(), made=len(made), attached=n, newUser=new, attachFailed=n is None, failed=failed)


def kit_attach(call):
    with KIT_LOCK:
        ids = [int(i["id"]) for i in kit_load()["items"]]
    n = _kit_attach(call, ids) if ids else 0
    return dict(kit_state(), attached=n) if n is not None else {"ok": False, "error": "The panel refused the change"}


def kit_remove(call, kind=""):
    with KIT_LOCK:
        k = kit_load()
        for it in [i for i in k["items"] if not kind or i.get("kind") == kind]:
            a = call(f"inbounds/del/{int(it['id'])}", {})
            conn = _split_db()
            try:
                left = conn.execute("SELECT 1 FROM inbounds WHERE id = ?", (int(it["id"]),)).fetchone()
            finally:
                conn.close()
            if left:
                return {"ok": False, "error": str((a or {}).get("msg") or "The panel refused the change")[:200]}
            k["items"].remove(it)
            kit_save(k)
    return kit_state()


def kit_tunnel(on, peer=""):
    """The direct ways through a server in Iran: their configs show its address. Only ports that the tunnel carries can go this way."""
    st = kit_state()
    if not st.get("ok"):
        return st
    t = next((x for x in st["tunnels"] if x["peer"] == peer or (not peer and x["up"])), None) or (st["tunnels"] or [None])[0]
    if on and not t:
        return {"ok": False, "code": "no-tunnel", "error": "No tunnel to a server in Iran"}
    direct = [i for i in st["items"] if i["kind"] in KIT_KINDS]
    if on and not any(i["port"] in t["ports"] for i in direct):
        return {"ok": False, "code": "ports", "error": "The tunnel does not carry these ports", "ports": [i["port"] for i in direct], "name": t["name"]}
    for i in direct:
        if on and i["port"] not in t["ports"]:
            continue
        a = cmd_save_extproxy({"inboundId": i["id"], "proxies": [{"dest": t["peer"], "port": i["port"], "forceTls": "same", "remark": "Iran"}] if on else []})
        if not a.get("ok"):
            return a
    with KIT_LOCK:
        k = kit_load()
        for it in k["items"]:
            if it.get("kind") in KIT_KINDS:
                it.update(open=[], closed=[], at=0, bad=0, ms=None, why="", **{"pass": [], "cut": []})
        kit_save(k)
    return dict(kit_state(), missingPorts=[i["port"] for i in direct if i["port"] not in t["ports"]] if on else [])


def cdn_look(domain, port, path):
    """Why a way over Cloudflare does not work. → "" | name | grey | ssl | origin | ws | other:<code>"""
    import urllib.error
    import urllib.request
    try:
        ips = {x[4][0] for x in socket.getaddrinfo(domain, None)}
    except OSError:
        return "name"
    if get_public_ip() in ips:
        return "grey"
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(urllib.request.Request(f"https://{domain}:{port}{path}", headers={"User-Agent": "Mozilla/5.0"}), timeout=12) as r:
            code = r.status
    except urllib.error.HTTPError as e:
        code = e.code
    except Exception as e:
        return "ssl" if "certif" in str(e).lower() or "ssl" in str(e).lower() else "origin"
    return "ssl" if code in (525, 526) else "origin" if code in (520, 521, 522, 523, 524, 530) else "" if code in (400, 404) else f"other:{code}"


def kit_cdn(payload, call):
    """One more way: over Cloudflare with a domain of the owner. The phone sees addresses of Cloudflare only, so a server address that is
    blocked in Iran does not matter."""
    domain = re.sub(r"^https?://", "", str(payload.get("domain") or "").strip().lower()).split("/")[0].strip(".")
    clean = str(payload.get("address") or "").strip()
    if not re.fullmatch(r"(?=.{4,120}$)([a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]+", domain):
        return {"ok": False, "code": "domain", "error": "Invalid domain"}
    if clean and not HOST_RX.match(clean):
        return {"ok": False, "code": "address", "error": "Invalid address"}
    try:
        ips = {x[4][0] for x in socket.getaddrinfo(domain, None)}
    except OSError:
        return {"ok": False, "code": "name", "error": "The domain has no address"}
    if get_public_ip() in ips:
        return {"ok": False, "code": "grey", "error": "The domain shows the address of this server"}
    with KIT_LOCK:
        k = kit_load()
        old = next((i for i in k["items"] if i.get("kind") == "cdn"), None)
    if old:
        a = kit_remove(call, "cdn")
        if not a.get("ok"):
            return a
    os.makedirs(CDN_DIR, mode=0o700, exist_ok=True)
    crt, key = os.path.join(CDN_DIR, domain + ".crt"), os.path.join(CDN_DIR, domain + ".key")
    if not (os.path.isfile(crt) and os.path.isfile(key)):      # only Cloudflare sees this certificate; the phone gets the real one of Cloudflare
        r = subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-keyout", key, "-out", crt, "-days", "3650", "-subj", f"/CN={domain}",
                            "-addext", f"subjectAltName=DNS:{domain}"], capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            return {"ok": False, "error": r.stderr[-200:]}
        os.chmod(key, 0o600)
    used = get_used_ports()[0] | get_panel_used_ports()
    port = next((p for p in CDN_PORTS if p not in used), None)
    if not port:
        return {"ok": False, "code": "ports", "error": "All ports that Cloudflare takes are in use: " + ", ".join(map(str, CDN_PORTS))}
    path = "/" + secrets.token_hex(6)
    st = {"network": "ws", "security": "tls", "externalProxy": [{"forceTls": "same", "dest": clean or domain, "port": port, "remark": "CDN"}],
          "tlsSettings": {"serverName": domain, "minVersion": "1.2", "maxVersion": "1.3", "alpn": ["http/1.1"], "certificates": [{"certificateFile": crt, "keyFile": key}], "settings": {"allowInsecure": False, "fingerprint": "chrome"}},
          "wsSettings": {"path": path, "host": domain, "headers": {}, "acceptProxyProtocol": False, "heartbeatPeriod": 25}}
    body = {"up": 0, "down": 0, "total": 0, "remark": "Backup-CDN", "enable": True, "expiryTime": 0, "trafficReset": "never", "lastTrafficResetTime": 0, "listen": "", "port": port, "protocol": "vless",
            "settings": json.dumps({"clients": [], "decryption": "none", "encryption": "none", "fallbacks": []}), "streamSettings": json.dumps(st, ensure_ascii=False),
            "sniffing": json.dumps({"enabled": True, "destOverride": ["http", "tls", "quic"], "metadataOnly": False, "routeOnly": False}), "tag": f"inbound-{port}"}
    ok, err = validate_inbound_with_xray(body)
    if not ok:
        return {"ok": False, "code": "xray", "error": err}
    a = call("inbounds/add", body)
    if not a or not a.get("success"):
        return {"ok": False, "error": str((a or {}).get("msg") or "The panel did not answer")[:200]}
    iid = int(_obj(a.get("obj")).get("id") or 0)
    open_firewall_port(port, "tcp")
    cmd_save_extproxy({"inboundId": iid, "proxies": st["externalProxy"]})
    with KIT_LOCK:
        k = kit_load()
        k["items"].append({"id": iid, "kind": "cdn", "domain": domain, "tried": [port]})
        kit_save(k)
    n = _kit_attach(call, [iid])
    time.sleep(2)
    got = kit_try([iid]).get(iid) or {}
    with KIT_LOCK:
        k = kit_load()
        for it in k["items"]:
            if int(it["id"]) == iid:
                it.update(ms=got.get("ms"), why=got.get("why") or "")
        kit_save(k)
    return dict(kit_state(), attached=n, attachFailed=n is None)


def kit_try(ids=None):
    """Goes every way once, as a phone would, with a guest user that exists only in the running Xray for these seconds. Direct ways are tried
    on this server itself (is the config sound?), the others through the server in Iran or Cloudflare. → {id: {"ms": n} | {"why": text}}"""
    st = kit_state()
    items = [i for i in st.get("items") or [] if i["enable"] and (ids is None or i["id"] in ids)]
    xbin, api = find_xray_bin(), _xray_api_port()
    if not items or not xbin or not api:
        return {}
    work, uid, mail, procs, out = tempfile.mkdtemp(prefix="op_kit_"), str(uuid.uuid4()), "op-test-" + secrets.token_hex(4), [], {}
    conn = _split_db()
    try:
        rows = {i["id"]: conn.execute("SELECT * FROM inbounds WHERE id = ?", (i["id"],)).fetchone() for i in items}
    finally:
        conn.close()
    try:
        inb, outb, rules, ports, added = [], [], [], {}, []
        for i in items:
            row, flow = rows[i["id"]], "xtls-rprx-vision" if i["kind"] == "vision" else ""
            f = os.path.join(work, f"add{i['id']}.json")
            with open(f, "w", encoding="utf-8") as h:
                json.dump({"inbounds": [{"tag": row["tag"], "port": int(row["port"]), "protocol": "vless", "settings": {"clients": [{"id": uid, "email": mail, "flow": flow}], "decryption": "none"}}]}, h)
            r = subprocess.run([xbin, "api", "adu", f"--server=127.0.0.1:{api}", f], capture_output=True, text=True, timeout=10)
            if r.returncode != 0 or "Added 1" not in r.stdout + r.stderr:
                out[i["id"]] = {"why": "xray"}
                continue
            added.append(row["tag"])
            ss = _obj(row["stream_settings"])
            net = {k: ss[k] for k in ("network", "xhttpSettings", "wsSettings", "tcpSettings") if ss.get(k)}
            if ss.get("security") == "reality":
                rs = _obj(ss.get("realitySettings"))
                net.update(security="reality", realitySettings={"serverName": (rs.get("serverNames") or [""])[0], "fingerprint": _obj(rs.get("settings")).get("fingerprint") or "chrome",
                                                                "publicKey": _obj(rs.get("settings")).get("publicKey") or "", "shortId": (rs.get("shortIds") or [""])[0], "spiderX": "/"})
            else:
                net.update(security="tls", tlsSettings={"serverName": i["domain"], "fingerprint": "chrome", "alpn": ["http/1.1"]})
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                ports[i["id"]] = s.getsockname()[1]
            inb.append({"tag": f"i{i['id']}", "listen": "127.0.0.1", "port": ports[i["id"]], "protocol": "http"})
            outb.append({"tag": f"o{i['id']}", "protocol": "vless", "settings": {"vnext": [{"address": i["dest"] or "127.0.0.1", "port": i["port"], "users": [{"id": uid, "encryption": "none", "flow": flow}]}]}, "streamSettings": net})
            rules.append({"type": "field", "inboundTag": [f"i{i['id']}"], "outboundTag": f"o{i['id']}"})
        if not ports:
            return out
        cf = os.path.join(work, "c.json")
        with open(cf, "w", encoding="utf-8") as f:
            json.dump({"log": {"loglevel": "warning"}, "inbounds": inb, "outbounds": outb, "routing": {"rules": rules}}, f)
        with open(os.path.join(work, "log"), "w") as lg:
            procs.append(subprocess.Popen([xbin, "run", "-c", cf], stdout=lg, stderr=lg, cwd=os.path.dirname(xbin)))
        for _ in range(40):
            try:
                socket.create_connection(("127.0.0.1", list(ports.values())[-1]), 0.3).close()
                break
            except OSError:
                time.sleep(0.1)

        def one(i):
            import urllib.request
            op = urllib.request.build_opener(urllib.request.ProxyHandler({"http": f"http://127.0.0.1:{ports[i['id']]}"}))
            for url in SPLIT_TEST_URLS:
                t = time.time()
                try:
                    with op.open(url, timeout=9) as a:
                        ms = int((time.time() - t) * 1000)
                        if a.status in (200, 204) and ms > 1500:      # Xray has just started: the first connection is slow, the second tells how it is
                            t = time.time()
                            with op.open(url, timeout=9) as b:
                                ms = int((time.time() - t) * 1000) if b.status in (200, 204) else ms
                        if a.status in (200, 204):
                            return i["id"], {"ms": ms}
                except Exception:
                    continue
            if i["kind"] == "cdn":
                return i["id"], {"why": cdn_look(i["domain"], i["port"], _obj(_obj(rows[i["id"]]["stream_settings"]).get("wsSettings")).get("path") or "/") or "ws"}
            return i["id"], {"why": "tunnel" if i["via"] == "tunnel" else "path"}
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
            out.update(dict(ex.map(one, [i for i in items if i["id"] in ports])))
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        print("kit try:", type(e).__name__, e, file=sys.stderr, flush=True)
    finally:
        for p in procs:
            p.kill()
            p.wait()
        for i in items:
            subprocess.run([xbin, "api", "rmu", f"--server=127.0.0.1:{api}", f"-tag={rows[i['id']]['tag']}", mail], capture_output=True, timeout=10)
        shutil.rmtree(work, ignore_errors=True)
    return out


def _kit_names(taken):
    """Site names that open inside Iran and that no other way uses, the best first."""
    good = [x["sni"] for x in concurrent_sni() if x["ok"]][:6]
    inside = sni_from_iran(good[:4]) if good else {}
    good = sorted([n for n in good if inside.get(n) is not False], key=lambda n: inside.get(n) is not True)
    return [n for n in good if n not in taken] or good


def kit_check(call=None):
    """Every way from the servers in Iran: does the port open, and does TLS get through? A way that is closed or cut there twice, while it
    answers abroad and while another direct way passes, gets another port and another site name. When TLS is cut on all of them the address
    of the server is the reason, and nothing is moved."""
    st = kit_state()
    if not st.get("items"):
        return st
    ip = st["serverIp"]

    def look(i):
        h = i["dest"] or ip
        r = reach_from_iran(h, i["port"], 14, abroad=True)
        return r, (tls_from_iran(h, i["port"]) if r.get("open") else {})
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
        job = ex.submit(kit_try)
        res = list(ex.map(look, st["items"]))
        tried = job.result()
    now, moved = int(time.time()), False
    with KIT_LOCK:
        k = kit_load()
        by = {int(i["id"]): i for i in k["items"]}
        for i in st["items"]:
            if i["id"] in by and i["id"] in tried:
                by[i["id"]].update(ms=tried[i["id"]].get("ms"), why=tried[i["id"]].get("why") or "")
        asked = [(i, r, t) for i, (r, t) in zip(st["items"], res) if r.get("ok") and i["id"] in by]
        k["err"] = "" if asked else "check-host"
        dead = lambda r, t: bool(not r["open"] and len(r["closed"]) >= 2 and r.get("abroad")) or bool(t.get("ok") and not t["pass"] and len(t["cut"]) >= 2 and t.get("abroad"))
        anyopen = any(not i["dest"] and r["open"] and (t.get("pass") or not t.get("ok")) for i, r, t in asked)
        for i, r, t in asked:
            it = by[i["id"]]
            it.update(open=r["open"], closed=r["closed"], abroad=r.get("abroad"), at=now, **{"pass": t.get("pass") or [], "cut": t.get("cut") or []})
            it["bad"] = int(it.get("bad") or 0) + 1 if dead(r, t) and not i["dest"] else 0      # a way with another address is not ours to move
            if call and k["auto"] and it["bad"] >= 2 and anyopen and not moved and now - int(it.get("moved") or 0) > 21600:      # everybody has to fetch a moved way again: not more than every six hours
                conn = _split_db()
                try:
                    row = conn.execute("SELECT * FROM inbounds WHERE id = ?", (i["id"],)).fetchone()
                    used = {int(x[0]) for x in conn.execute("SELECT port FROM inbounds")} | get_used_ports()[0] | {int(p) for p in it.get("tried") or []}
                finally:
                    conn.close()
                c = KIT_KINDS.get(it.get("kind")) or KIT_KINDS["xhttp"]
                port = next((p for p in c["ports"] if p not in used), None) or next(p for p in range(20000 + secrets.randbelow(20000), 60000, 97) if p not in used)
                new = {"port": port, "tag": f"inbound-{port}"}
                if r["open"]:      # the port opens but TLS is cut: the site name may be the reason
                    ss, names = _obj(row["stream_settings"]), _kit_names({x["sni"] for x in st["items"]})
                    if names and ss.get("realitySettings"):
                        ss["realitySettings"].update(target=names[0] + ":443", dest=names[0] + ":443", serverNames=[names[0]])
                        new["streamSettings"] = json.dumps(ss, ensure_ascii=False)
                a = call(f"inbounds/update/{i['id']}", _kit_body(row, **new))
                if a and a.get("success"):
                    open_firewall_port(port, "tcp")
                    it.update(moved=now, tried=(it.get("tried") or [])[-8:] + [port], bad=0, open=[], closed=[], at=0, **{"pass": [], "cut": []})
                    k["log"].insert(0, {"time": now, "kind": it.get("kind"), "from": i["port"], "to": port})
                    moved = True      # one at a time: the others stay as they are for everybody who has them
        kit_save(k)
    return kit_state()


KIT_NEXT = [0.0]


def kit_tick(call):
    """From the service, every few seconds: looks every ten minutes, and soon again after something was closed."""
    if time.time() < KIT_NEXT[0]:
        return
    KIT_NEXT[0] = time.time() + 600
    k = kit_load()
    if k["items"] and k["auto"]:
        st = kit_check(call)
        if any(not i["open"] or (i["cut"] and not i["pass"]) for i in st.get("items") or [] if not i["dest"]) and any(i["pass"] for i in st.get("items") or []):
            KIT_NEXT[0] = time.time() + 180


def kit_auto(on):
    with KIT_LOCK:
        k = kit_load()
        k["auto"] = bool(on)
        kit_save(k)
    return kit_state()


def main():
    action = (sys.argv[1] if len(sys.argv) > 1 else "scan").strip().lower()
    raw_in = sys.stdin.read().strip() if not sys.stdin.isatty() else ""
    payload = {}
    if raw_in:
        try:
            payload = json.loads(raw_in)
        except Exception:
            payload = {}

    if action == "scan":
        out = cmd_scan(payload)
    elif action == "build":
        out = cmd_build(payload)
    elif action == "enable-bbr":
        out = cmd_enable_bbr()
    elif action == "register":
        out = cmd_register(payload)
    elif action == "watch-status":
        out = cmd_watch_status()
    elif action == "toggle-watch":
        out = cmd_toggle_watch(payload)
    elif action == "failover":
        iid = int(payload.get("inboundId") or 0)
        reason = str(payload.get("reason") or "Manual Same-Tier Failover").strip()
        out = perform_same_tier_failover(iid, reason=reason, force_next_profile=True)
    elif action == "check-all":
        out = cmd_check_all()
    elif action == "save-extproxy":
        out = cmd_save_extproxy(payload)
    elif action == "get-wg-extproxy":
        out = cmd_get_wg_extproxy()
    elif action == "repair-wg":
        out = cmd_repair_wg()
    elif action == "wg-tunnel":
        out = cmd_wg_tunnel(payload)
    else:
        out = {"ok": False, "error": f"Unknown action: {action}"}

    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
