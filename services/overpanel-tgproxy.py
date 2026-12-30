#!/usr/bin/env python3
"""Telegram proxies (MTProto) of the panel: what is running, who is online, and a test that goes the same way as the Telegram app.

The proxies themselves are ordinary inbounds of the panel with the protocol "mtproto"; the program that serves them is started by the panel,
and everything about them is changed through the panel's own API. Only the number of people who may use a proxy at the same time is kept here."""
import calendar
import concurrent.futures
import ctypes
import ctypes.util
import email.utils
import hashlib
import hmac
import ipaddress
import json
import os
import re
import socket
import sqlite3
import struct
import subprocess
import threading
import time
import urllib.request

DB = "/etc/over-panel/over-panel.db"
BIN = "/usr/local/over-panel/bin"
PORTS = (443, 8443, 2053, 2083, 2087, 5222, 8880, 2096, 7443, 9443)   # from the least to the most noticeable one
DCS = ("149.154.167.51", "149.154.175.50", "149.154.167.91")
CONFIG_URL = "https://core.telegram.org/getProxyConfig"
_WAY = {"at": 0.0, "list": [], "skew": None}
CHAIN = "OP_TGP"
SEAT = 20      # seconds a place stays reserved for somebody whose connection dropped
BLOCK = 120    # seconds after which a refused address may try again
CHANNEL_URL = "https://t.me/"
CH_RX = re.compile(r"@[A-Za-z]\w{3,31}")
_SEEN = {"at": 0.0}   # when the members of the channels were last counted
_LOCK = threading.Lock()
_SEATS = {}    # proxy → {address: when it was last connected}
_OUT = {}      # (address, port, proxy) → until when it is refused
_RULES = {"now": None}
_PORTS = {"now": None, "at": 0.0}
_PORT_LOCK = threading.Lock()


def _rows():
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=8.0)
    try:
        return con.execute("SELECT id, port, enable, settings FROM inbounds WHERE protocol = 'mtproto' AND COALESCE(node_id, 0) = 0").fetchall()
    finally:
        con.close()


def _addresses():
    """The address users see for each inbound: the first one of the page "Hosts"."""
    con, out = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=8.0), {}
    try:
        for iid, a, p in con.execute("SELECT inbound_id, address, port FROM hosts WHERE COALESCE(is_disabled, 0) = 0 AND COALESCE(address, '') != '' ORDER BY sort_order, id"):
            out.setdefault(iid, (a, int(p or 0)))
    except sqlite3.Error:
        pass
    finally:
        con.close()
    return out


def _engine():
    arch = {"x86_64": "amd64", "aarch64": "arm64"}.get(os.uname().machine)
    return bool(arch) and os.path.isfile(f"{BIN}/mtg-linux-{arch}")


def _stats(iid):
    """The live numbers of one running proxy program; None when it does not run."""
    try:
        with open(f"{BIN}/mtproto/mtg-{int(iid)}.toml", encoding="utf-8") as f:
            t = f.read(200000)
        at, key = (re.search(rf'^{k} = "([^"]+)"', t, re.M) for k in ("api-bind-to", "api-token"))
        q = urllib.request.Request(f"http://{at.group(1)}/stats", headers={"Authorization": f"Bearer {key.group(1)}"} if key else {})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(q, timeout=2.5) as r:
            return json.loads(r.read(5_000_000))
    except (OSError, ValueError, AttributeError):
        return None


def _limits():
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=8.0)
    try:
        return {n: int(v) for n, v in con.execute("SELECT name, people FROM ov_tgp_limits WHERE people > 0")}
    except sqlite3.OperationalError:   # nobody has set one yet
        return {}
    finally:
        con.close()


def set_limit(name, people):
    names = {c.get("email") for r in _rows() for c in (json.loads(r[3] or "{}").get("clients") or [])}
    if name not in names or not 0 <= people <= 100000:
        return {"ok": False, "error": "name"}
    con = sqlite3.connect(DB, timeout=15.0)
    try:
        con.execute("CREATE TABLE IF NOT EXISTS ov_tgp_limits (name TEXT PRIMARY KEY, people INTEGER NOT NULL)")
        for (n,) in con.execute("SELECT name FROM ov_tgp_limits").fetchall():
            if n not in names:
                con.execute("DELETE FROM ov_tgp_limits WHERE name = ?", (n,))
        if people:
            con.execute("INSERT OR REPLACE INTO ov_tgp_limits (name, people) VALUES (?, ?)", (name, people))
        else:
            con.execute("DELETE FROM ov_tgp_limits WHERE name = ?", (name,))
        con.commit()
    finally:
        con.close()
    with _LOCK:   # everybody finds a place again under the new number
        _SEATS.pop(name, None)
        for k in [k for k in _OUT if k[2] == name]:
            del _OUT[k]
    guard()
    return {"ok": True, "enforced": _RULES["now"] is not None}


# ---------------------------------------------------------------- the sponsored channel: how it grows since it is shown
# Telegram tells nobody who joined through a proxy, neither here nor in @MTProxybot. What can be known is the public number of members.
def _members(ch):
    """The number of members of a public channel, None when Telegram shows none (private or wrong name). Raises OSError without a connection."""
    q = urllib.request.Request(CHANNEL_URL + ch.lstrip("@"), headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"})
    with urllib.request.urlopen(q, timeout=8) as r:
        t = r.read(400_000).decode("utf-8", "ignore")
    m = re.search(r'tgme_page_extra">\s*(\d[\d\s,.\u00a0\u202f]*)\s*(?:subscriber|member)', t)
    return int(re.sub(r"\D", "", m.group(1))) if m else None


def _in_use():
    """The channels that are shown by a proxy with a tag."""
    return {c["comment"].lower() for r in _rows() for c in (json.loads(r[3] or "{}").get("clients") or [])
            if CH_RX.fullmatch(str(c.get("comment") or "")) and re.fullmatch(r"[0-9a-fA-F]{32}", str(c.get("adTag") or ""))}


def _note(ch, n):
    con = sqlite3.connect(DB, timeout=15.0)
    try:
        con.execute("CREATE TABLE IF NOT EXISTS ov_tgp_channels (channel TEXT, day TEXT, members INTEGER NOT NULL, at INTEGER NOT NULL, PRIMARY KEY (channel, day))")
        now = int(time.time())
        con.execute("INSERT OR IGNORE INTO ov_tgp_channels VALUES (?, 'start', ?, ?)", (ch, n, now))
        con.execute("INSERT OR REPLACE INTO ov_tgp_channels VALUES (?, ?, ?, ?)", (ch, time.strftime("%Y-%m-%d"), n, now))
        con.execute("DELETE FROM ov_tgp_channels WHERE day != 'start' AND at < ?", (now - 120 * 86400,))
        con.commit()
    finally:
        con.close()


def _channels():
    """→ {channel: {"now", "start", "since", "today"}}"""
    con, d = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=8.0), {}
    try:
        for ch, day, n, at in con.execute("SELECT channel, day, members, at FROM ov_tgp_channels ORDER BY channel, day"):
            d.setdefault(ch, {})[day] = (n, at)
    except sqlite3.OperationalError:
        return {}
    finally:
        con.close()
    out, today = {}, time.strftime("%Y-%m-%d")
    for ch, v in d.items():
        days = sorted(k for k in v if k != "start")
        if not days or "start" not in v:
            continue
        before = [k for k in days if k < today]
        now = v[days[-1]][0]
        out[ch] = {"now": now, "start": v["start"][0], "since": v["start"][1], "today": now - (v[before[-1]] if before else v["start"])[0] if days[-1] == today else 0}
    return out


def channel(name):
    """Asked right after a channel was set: counts it now, so the growth starts here."""
    ch = name.lower()
    if not CH_RX.fullmatch(ch):
        return {"ok": False, "error": "name"}
    try:
        n = _members(ch)
    except (OSError, ValueError):
        return {"ok": False, "error": "net"}
    if n is None:
        return {"ok": False, "error": "private"}
    _note(ch, n)
    return {"ok": True, "members": n}


def watch():
    """Every half an hour: how many members the shown channels have. A channel that is not shown any more is forgotten."""
    if time.time() - _SEEN["at"] < 1800:
        return
    _SEEN["at"], use = time.time(), _in_use()
    for ch in set(_channels()) - use:
        con = sqlite3.connect(DB, timeout=15.0)
        try:
            con.execute("DELETE FROM ov_tgp_channels WHERE channel = ?", (ch,))
            con.commit()
        finally:
            con.close()
    for ch in sorted(use):
        try:
            n = _members(ch)
        except (OSError, ValueError):
            continue
        if n is not None:
            _note(ch, n)


def _people(user):
    """The addresses connected to one proxy. A loopback address is a relay in front of it, not a person."""
    out = []
    for a in (user or {}).get("active_ips") or []:
        try:
            ip = ipaddress.ip_address(a)
        except ValueError:
            continue
        if not ip.is_loopback:
            out.append(str(getattr(ip, "ipv4_mapped", None) or ip))
    return out


def guard():
    """Called every few seconds: whoever has a place keeps it, whoever is one too many is refused on this port until a place is free.
    → True while there is a limit to watch"""
    limits = _limits()
    with _LOCK:
        if not limits and not _OUT and _RULES["now"] in (None, frozenset()):
            return False
        now, alive, rows = time.time(), set(), _rows() if limits else []
        gone = set(limits) - {c.get("email") for r in rows for c in (json.loads(r[3] or "{}").get("clients") or [])}
        if gone:   # deleted proxies: a new one with the same name starts without their limit
            con = sqlite3.connect(DB, timeout=15.0)
            try:
                con.executemany("DELETE FROM ov_tgp_limits WHERE name = ?", [(n,) for n in gone])
                con.commit()
            finally:
                con.close()
        for iid, port, on, settings in rows:
            mine = [c["email"] for c in (json.loads(settings or "{}").get("clients") or []) if c.get("email") in limits]
            st = _stats(iid) if on and mine else None
            if st is None:
                continue
            for name in mine:
                alive.add(name)
                seats, here = _SEATS.setdefault(name, {}), _people((st.get("users") or {}).get(name))
                others = {ip for n, u in (st.get("users") or {}).items() if n != name for ip in _people(u)}   # the block is for a whole port
                for ip in here:
                    if ip in seats:
                        seats[ip] = now
                for ip in [i for i, t in seats.items() if now - t > SEAT]:
                    del seats[ip]
                free = limits[name] - len(seats)
                if free > 0:   # the ones who were refused may come in again at once
                    for k in [k for k in _OUT if k[2] == name]:
                        del _OUT[k]
                for ip in here:
                    if ip in seats:
                        continue
                    if free > 0:
                        seats[ip] = now
                        free -= 1
                    elif (ip, port, name) not in _OUT and ip not in others:   # several customers behind one mobile address
                        _OUT[(ip, port, name)] = now + BLOCK
        for n in [n for n in _SEATS if n not in alive]:
            del _SEATS[n]
        for k in [k for k, t in _OUT.items() if t < now or k[2] not in alive]:
            del _OUT[k]
        _firewall(frozenset((ip, port) for ip, port, _ in _OUT))
        return bool(limits)


# ---------------------------------------------------------------- the firewall of this server: open for the ports of the proxies
def _say(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _ufw_open(text, port):
    """Does `ufw status` already let everybody in on this port?"""
    for l in text.splitlines():
        m = re.match(r"([0-9:,]+)(/tcp)?\s+ALLOW(?: IN)?\s+Anywhere(?:\s+#.*)?\s*$", l)
        if m and any(int(r[0]) <= port <= int(r[-1]) for r in (x.split(":") for x in m.group(1).split(",") if x)):
            return True
    return False


def ports():
    """Every proxy's port is opened in the firewall that runs here, and what was opened for it is closed again when the proxy is gone.
    A rule that somebody else made is neither changed nor removed."""
    with _PORT_LOCK:
        want = {int(r[1]) for r in _rows()}
        if want == _PORTS["now"] and time.time() - _PORTS["at"] < 300:
            return
        con = sqlite3.connect(DB, timeout=15.0)
        try:
            try:
                mine = dict(con.execute("SELECT port, way FROM ov_tgp_ports"))
            except sqlite3.OperationalError:
                mine = {}
            if want or mine:
                ufw, inp = _say("ufw", "status"), _say("iptables", "-w", "5", "-S", "INPUT")
                way = "ufw" if "Status: active" in ufw else "firewalld" if _say("systemctl", "is-active", "firewalld").strip() == "active" else \
                      "iptables" if re.search(r"^-P INPUT DROP|^-A INPUT -j (?:DROP|REJECT)\b", inp, re.M) and "-j OV_PANEL_IN" in inp else ""
                used = {int(r[0]) for r in con.execute("SELECT port FROM inbounds WHERE COALESCE(node_id, 0) = 0")}
                for p in set(mine) - want:
                    if p not in used:   # another inbound may have taken the port over
                        _port(mine[p], p, False)
                    con.execute("DELETE FROM ov_tgp_ports WHERE port = ?", (p,))
                for p in sorted(want):
                    if way and not (way == "ufw" and _ufw_open(ufw, p)) and _port(way, p, True):
                        con.execute("CREATE TABLE IF NOT EXISTS ov_tgp_ports (port INTEGER PRIMARY KEY, way TEXT NOT NULL)")
                        con.execute("INSERT OR REPLACE INTO ov_tgp_ports VALUES (?, ?)", (p, way))
                con.commit()
        finally:
            con.close()
        _PORTS.update(now=want, at=time.time())


def _port(way, p, on):
    """→ True when a rule was made or removed; False when there was nothing to do"""
    if way == "ufw":
        return _run(["ufw", "allow", f"{p}/tcp", "comment", "Telegram proxy"] if on else ["ufw", "delete", "allow", f"{p}/tcp"])
    if way == "firewalld":
        if on and _run(["firewall-cmd", f"--query-port={p}/tcp"]):
            return False
        return all([_run(["firewall-cmd", *k, f"--{'add' if on else 'remove'}-port={p}/tcp"]) for k in ([], ["--permanent"])])
    done, rule = False, ["OV_PANEL_IN", "-p", "tcp", "--dport", str(p), "-j", "ACCEPT"]
    for tool in ("iptables", "ip6tables"):
        if _run([tool, "-w", "5", "-C"] + rule) != on:
            done = _run([tool, "-w", "5", "-A" if on else "-D"] + rule) or done
    return done


def _run(cmd, text=None):
    try:
        return subprocess.run(cmd, input=text, capture_output=True, text=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _firewall(want):
    if want == _RULES["now"]:
        return
    fresh, ok = want - (_RULES["now"] or frozenset()), True
    for tool, v6 in (("iptables", False), ("ip6tables", True)):
        rules = "".join(f"-A {CHAIN} -s {ip} -p tcp --dport {port} -j REJECT --reject-with tcp-reset\n" for ip, port in sorted(want) if (":" in ip) == v6)
        done = _run([tool + "-restore", "-w", "5", "--noflush"], f"*filter\n:{CHAIN} - [0:0]\n{rules}COMMIT\n")
        top = [l.split()[-1] for l in _say(tool, "-w", "5", "-S", "INPUT").splitlines() if l.startswith("-A") and l.split()[-1] in (CHAIN, "OV_PANEL_IN")]
        if done and top[:1] != [CHAIN]:   # whoever is refused must be refused before anything lets the port in
            if CHAIN in top:
                _run([tool, "-w", "5", "-D", "INPUT", "-p", "tcp", "-j", CHAIN])
            done = _run([tool, "-w", "5", "-I", "INPUT", "1", "-p", "tcp", "-j", CHAIN])
        ok = ok and (done or v6)   # a server without IPv6 has no ip6tables to speak of
    _RULES["now"] = want if ok else None
    for ip, port in fresh:   # the connections that are open already
        _run(["ss", "-K", "dst", f"[{ip}]" if ":" in ip else ip, "sport", "=", f":{int(port)}"])


def state(ip=""):
    own = _local_ip()
    out = {"ok": True, "engine": _engine(), "ip": ip, "nat": bool(own and ip and own != ip), "inbounds": {}}
    rows, seen, limits = _rows(), _addresses(), _limits()
    with _LOCK:
        shut = {(k[0], k[2]) for k in _OUT}
    with concurrent.futures.ThreadPoolExecutor(8) as p:
        for (iid, port, on, _), s in zip(rows, p.map(lambda r: _stats(r[0]) if r[2] else None, rows)):
            users = {n: {"ips": len([a for a in _people(u) if (a, n) not in shut]), "refused": len([1 for _, m in shut if m == n]), "limit": limits.get(n, 0), "conns": int(u.get("connections") or 0), "seen": u.get("last_seen")} for n, u in ((s or {}).get("users") or {}).items()}
            out["inbounds"][str(iid)] = {"port": port, "on": bool(on), "run": s is not None, "users": users, "host": seen.get(iid, ("", 0))[0], "hostPort": seen.get(iid, ("", 0))[1]}
    out["limits"], out["channels"] = limits, _channels()
    return out


def _local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((DCS[0], 443))   # sends nothing, only asks the system which address it would use
        return s.getsockname()[0]
    except OSError:
        return ""
    finally:
        s.close()


def port_free(port):
    """True when nothing on this server listens there and no inbound wants it."""
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=8.0)
    try:
        if con.execute("SELECT 1 FROM inbounds WHERE port = ? AND COALESCE(node_id, 0) = 0 LIMIT 1", (int(port),)).fetchone():
            return False
    finally:
        con.close()
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("0.0.0.0", int(port)))
        return True
    except OSError:
        return False
    finally:
        s.close()


def suggest_port():
    return next((p for p in PORTS if port_free(p)), None) or next(p for p in range(20443, 60000, 101) if port_free(p))


# ---------------------------------------------------------------- the test: one question to Telegram, asked through the proxy
class _Ctr:
    """AES-256 in counter mode from the system's OpenSSL; Python has none of its own."""
    lib = None

    def __init__(self, key, iv):
        if _Ctr.lib is None:
            for n in (ctypes.util.find_library("crypto"), "libcrypto.so.3", "libcrypto.so.1.1"):
                try:
                    l = ctypes.CDLL(n) if n else None
                except OSError:
                    l = None
                if l is not None:
                    break
            if l is None:
                raise RuntimeError("no libcrypto")
            for f in ("EVP_CIPHER_CTX_new", "EVP_aes_256_ctr"):
                getattr(l, f).restype = ctypes.c_void_p
            l.EVP_EncryptInit_ex.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
            l.EVP_EncryptUpdate.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_int), ctypes.c_char_p, ctypes.c_int]
            l.EVP_CIPHER_CTX_free.argtypes = [ctypes.c_void_p]
            _Ctr.lib = l
        self.c = _Ctr.lib.EVP_CIPHER_CTX_new()
        if not self.c or _Ctr.lib.EVP_EncryptInit_ex(self.c, _Ctr.lib.EVP_aes_256_ctr(), None, key, iv) != 1:
            raise RuntimeError("aes")

    def __call__(self, data):
        out, n = ctypes.create_string_buffer(len(data) + 16), ctypes.c_int(0)
        _Ctr.lib.EVP_EncryptUpdate(self.c, out, ctypes.byref(n), data, len(data))
        return out.raw[:n.value]

    def __del__(self):
        if getattr(self, "c", None):
            _Ctr.lib.EVP_CIPHER_CTX_free(self.c)
            self.c = None


def _read(s, n):
    b = b""
    while len(b) < n:
        x = s.recv(n - len(b))
        if not x:
            raise ConnectionError("closed")
        b += x
    return b


def _record(s):
    h = _read(s, 5)
    n = struct.unpack(">H", h[3:])[0]
    return h, _read(s, n)


def _hello(host, key):
    ext = lambda t, b: struct.pack(">HH", t, len(b)) + b
    h = host.encode()
    e = ext(0, struct.pack(">HBH", len(h) + 3, 0, len(h)) + h) + ext(10, bytes.fromhex("0006001d00170018")) + ext(11, b"\x01\x00")
    e += ext(13, bytes.fromhex("0012040308040401050308050501080606010201")) + ext(16, b"\x00\x0c\x02h2\x08http/1.1") + ext(43, b"\x04\x03\x04\x03\x03") + ext(45, b"\x01\x01")
    e += ext(51, struct.pack(">HHH", 36, 29, 32) + os.urandom(32))
    room = 508 - (4 + 2 + 32 + 33 + 2 + 12 + 2 + 2 + len(e) + 4)
    e += ext(21, bytes(max(room, 0)))
    b = b"\x03\x03" + bytes(32) + b"\x20" + os.urandom(32) + struct.pack(">H", 12) + bytes.fromhex("130113021303c02bc02fc02c") + b"\x01\x00" + struct.pack(">H", len(e)) + e
    b = b"\x01" + struct.pack(">I", len(b))[1:] + b
    r = b"\x16\x03\x01" + struct.pack(">H", len(b)) + b
    d = bytearray(hmac.new(key, r, hashlib.sha256).digest())
    for i, x in enumerate(struct.pack("<I", int(time.time()))):
        d[28 + i] ^= x
    return r[:11] + bytes(d) + r[43:], bytes(d)


def ask_telegram(host, port, secret, wait=12.0):
    """→ (milliseconds, socket still open). Raises ConnectionError("port" | "secret" | "telegram")."""
    raw = bytes.fromhex(secret)
    key, sni = raw[1:17], raw[17:].decode("ascii")
    t0 = time.time()
    try:
        s = socket.create_connection((host, int(port)), timeout=5)
    except OSError:
        raise ConnectionError("port")
    try:
        s.settimeout(6)
        hello, rnd = _hello(sni, key)
        s.sendall(hello)
        try:
            h, b = _record(s)
            got = h + b
            if h[0] != 0x16 or b[:1] != b"\x02":
                raise ConnectionError
            for _ in range(2):
                h2, b2 = _record(s)
                got += h2 + b2
            want = hmac.new(key, rnd + got[:11] + bytes(32) + got[43:], hashlib.sha256).digest()
            if not hmac.compare_digest(want, got[11:43]):
                raise ConnectionError
        except (OSError, struct.error):
            raise ConnectionError("secret")
        while True:   # the beginning of an obfuscated stream must not look like another protocol
            i = bytearray(os.urandom(64))
            if i[0] != 0xEF and bytes(i[:4]) not in (b"HEAD", b"POST", b"GET ", b"OPTI", b"\xee" * 4, b"\xdd" * 4, b"\x16\x03\x01\x02") and bytes(i[4:8]) != bytes(4):
                break
        i[56:60], i[60:62] = b"\xdd" * 4, struct.pack("<h", 2)
        back = bytes(i[8:56])[::-1]
        enc = _Ctr(hashlib.sha256(bytes(i[8:40]) + key).digest(), bytes(i[40:56]))
        dec = _Ctr(hashlib.sha256(back[:32] + key).digest(), back[32:])
        first = bytes(i[:56]) + enc(bytes(i))[56:]
        nonce = os.urandom(16)
        q = bytes(8) + struct.pack("<qi", int(time.time() * 2 ** 32) & ~3, 20) + bytes.fromhex("f18e7ebe") + nonce
        body = first + enc(struct.pack("<I", len(q)) + q)
        s.settimeout(wait)
        s.sendall(b"\x14\x03\x03\x00\x01\x01\x17\x03\x03" + struct.pack(">H", len(body)) + body)
        buf = b""
        try:
            while len(buf) < 4 or len(buf) < 4 + (struct.unpack("<I", buf[:4])[0] & 0x7FFFFFFF):
                h, b = _record(s)
                if h[0] == 0x17:
                    buf += dec(b)
                if len(buf) > 65536:
                    raise ConnectionError
        except (OSError, struct.error):
            raise ConnectionError("telegram")
        if bytes.fromhex("63241605") + nonce not in buf:   # resPQ with our own number in it: this is Telegram
            raise ConnectionError("telegram")
        return int((time.time() - t0) * 1000), s
    except BaseException:
        s.close()
        raise


def _way():
    """The addresses of Telegram that carry the sponsored channel, and how wrong the clock of this server is."""
    if time.time() - _WAY["at"] > 3600 or not _WAY["list"]:
        with urllib.request.urlopen(CONFIG_URL, timeout=8) as r:
            t = r.read(500_000).decode("ascii", "ignore")
            d = email.utils.parsedate(r.headers.get("Date") or "")
        _WAY.update(at=time.time(), list=re.findall(r"^proxy_for -?\d+ ([0-9.]+):(\d+);", t, re.M), skew=int(time.time() - calendar.timegm(d)) if d else None)
    return _WAY["list"]


def _peers(iid):
    """Where the program of this inbound is connected to right now."""
    try:
        r = subprocess.run(["ss", "-Htnp", "state", "established"], capture_output=True, text=True, timeout=5).stdout
        pids = subprocess.run(["pgrep", "-f", f"mtproto/mtg-{int(iid)}[.]toml"], capture_output=True, text=True, timeout=5).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return set()
    return {l.split()[3].rsplit(":", 1)[0].strip("[]").replace("::ffff:", "") for l in r.splitlines() if any(f"pid={p}," in l for p in pids) and len(l.split()) > 3}


def test(iid, name):
    """The whole way once. → {"ok", "ms", "stage", "sponsor": True | False | None, "skew"}"""
    row = next((r for r in _rows() if r[0] == int(iid)), None)
    c = next((c for c in (json.loads(row[3] or "{}").get("clients") or []) if c.get("email") == name), None) if row else None
    if not c:
        return {"ok": False, "stage": "gone"}
    if not row[2] or not c.get("enable", True):
        return {"ok": False, "stage": "off"}
    if not _engine():
        return {"ok": False, "stage": "engine"}
    ports()
    out = {"ok": False, "stage": "", "sponsor": None, "skew": None}
    tag = bool(re.fullmatch(r"[0-9a-fA-F]{32}", str(c.get("adTag") or "")))
    try:
        way = {a for a, _ in _way()}
    except (OSError, ValueError):
        way = set()
    out["skew"] = _WAY["skew"]
    before = _peers(iid) if tag else set()
    try:
        out["ms"], s = ask_telegram("127.0.0.1", row[1], str(c.get("secret") or ""))
        out["ok"] = True
        if tag:
            now = _peers(iid)
            out["sponsor"] = bool(way) and bool((now - before or now) & way)
        s.close()
    except (ConnectionError, ValueError) as e:
        out["stage"] = str(e) if str(e) in ("port", "secret", "telegram") else "secret"
    except RuntimeError:   # no OpenSSL here to speak like the app: at least see whether it listens
        try:
            socket.create_connection(("127.0.0.1", row[1]), timeout=4).close()
            out["ok"] = True
        except OSError:
            out["stage"] = "port"
    return out


def handle(q, ip, reach):
    act = q.get("act")
    if act == "state":
        return state(ip())
    if act == "port":
        return {"ok": True, "port": suggest_port()}
    if act == "free":
        p = int(q.get("port") or 0)
        return {"ok": True, "free": 0 < p < 65536 and port_free(p)}
    if act == "limit":
        return set_limit(str(q.get("name") or ""), int(q.get("people") or 0))
    if act == "channel":
        return channel(str(q.get("name") or ""))
    if act == "test":
        return test(int(q.get("inboundId") or 0), str(q.get("name") or ""))
    if act == "reach":
        host = str(q.get("address") or "").strip().strip("[]")
        return reach(host, int(q.get("port") or 0)) if re.fullmatch(r"[A-Za-z0-9.:-]{3,253}", host) else {"ok": False, "error": "address"}
    return {"ok": False, "error": "Unknown request"}
