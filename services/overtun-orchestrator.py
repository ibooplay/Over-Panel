#!/usr/bin/env python3
"""
Over-Panel v18.2 — Over-Tun Smart SSH Orchestrator, Auto-Benchmark & Deployer
Zero third-party dependencies (Python 3 standard library only).
Works on this server and on others over one SSH connection, or with one command pasted on the other server.
"""
import base64
import concurrent.futures
import gzip
import hashlib
import json
import os
import random
import re
import secrets
import shlex
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time

STATE_DIR = "/etc/over-panel"
LINKS_FILE = os.path.join(STATE_DIR, "overtun-links.json")
JOB_FILE = os.path.join(STATE_DIR, "overtun-job.json")
JOB_LOG = os.path.join(STATE_DIR, "overtun-job.log")
OVERTUN_SCRIPT_CANDS = [
    "/usr/local/over-panel/over-tun.sh",
    "/root/Over-Panel/over-tun.sh",
    "/root/Over-Panel-Factory/overtun/over-tun.sh",
    "/usr/local/bin/over-tun",
]
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
FRP_VER = "0.63.0"
PROBE_SH = '\nARCH=$(uname -m)\nCORES=$(nproc 2>/dev/null || echo 1)\nMEM=$(awk \'/MemTotal:/{printf "%d", $2/1024}\' /proc/meminfo 2>/dev/null || echo 1024)\nOS=$(grep -m1 \'^PRETTY_NAME=\' /etc/os-release 2>/dev/null | cut -d= -f2- | tr -d \'"\' || uname -s)\nBBR=$(sysctl -n net.ipv4.tcp_available_congestion_control 2>/dev/null | grep -qw bbr && echo 1 || echo 0)\nPUBIP=$(hostname -I 2>/dev/null | tr \' \' \'\\n\' | grep -E \'^[0-9]+\\.[0-9]+\\.[0-9]+\\.[0-9]+$\' | grep -Ev \'^(127\\.|10\\.|192\\.168\\.|172\\.(1[6-9]|2[0-9]|3[0-1])\\.|100\\.(6[4-9]|[7-9][0-9]|1[0-1][0-9]|12[0-7])\\.)\' | head -1)\n[ -z "$PUBIP" ] && PUBIP=$(curl -4fsS --max-time 3 https://api.ipify.org 2>/dev/null || curl -4fsS --max-time 3 https://icanhazip.com 2>/dev/null | tr -d \'[:space:]\')\n[ -z "$PUBIP" ] && PUBIP=$(hostname -I 2>/dev/null | awk \'{print $1}\')\nFREE_PORTS=""\nfor p in 443 8443 2053 2083 2096 2087 9443 10443 8880 23443 28443 31443 35443; do\n  if ! ss -Hltn "( sport = :$p )" 2>/dev/null | grep -q .; then\n    FREE_PORTS="${FREE_PORTS}${FREE_PORTS:+,}${p}"\n  fi\ndone\nP80_FREE=$(ss -Hltn "( sport = :80 )" 2>/dev/null | grep -q . && echo 0 || echo 1)\nP80_NGINX=$(ss -Hltnp "( sport = :80 )" 2>/dev/null | grep -qi nginx && echo 1 || echo 0)\nFRP_OK=$([ -x /usr/local/bin/frps ] && [ -x /usr/local/bin/frpc ] && /usr/local/bin/frpc --version 2>/dev/null | grep -q "0.63.0" && echo 1 || echo 0)\nXRAY_PORTS=$(ss -Hltnp 2>/dev/null | grep -iE \'xray|v2ray|sing-box\' | awk \'{print $4}\' | sed -E \'s/.*:([0-9]+)$/\\1/\' | grep -E \'^[0-9]+$\' | awk \'$1 >= 100 && $1 != 62789 && $1 < 60000\' | sort -nu | paste -sd, -)\necho "ARCH=$ARCH"\necho "CORES=$CORES"\necho "MEM=$MEM"\necho "OS=$OS"\necho "BBR=$BBR"\necho "PUBIP=$PUBIP"\necho "FREE_PORTS=$FREE_PORTS"\necho "P80_FREE=$P80_FREE"\necho "P80_NGINX=$P80_NGINX"\necho "FRP_OK=$FRP_OK"\necho "XRAY_PORTS=$XRAY_PORTS"\n'


def ensure_state_dir():
    os.makedirs(STATE_DIR, exist_ok=True)


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, obj):
    ensure_state_dir()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def find_overtun_script():
    for p in OVERTUN_SCRIPT_CANDS:
        if os.path.isfile(p) and os.path.getsize(p) > 20000:
            return p
    return ""


def get_local_ips():
    ips = {"127.0.0.1", "localhost", "::1"}
    try:
        out = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=3).stdout
        for tok in out.split():
            if tok.strip():
                ips.add(tok.strip())
    except Exception:
        pass
    return ips


def own_ip():
    """The address other servers reach this one at: the address of the default route, never one of a VPN interface (10.x) while a public one exists."""
    import ipaddress
    try:
        out = subprocess.run(["ip", "-4", "route", "get", "1.1.1.1"], capture_output=True, text=True, timeout=3).stdout
        route = (re.search(r"\bsrc ([0-9.]+)", out) or [None, ""])[1]
    except Exception:
        route = ""
    cands = [route] + sorted(ip for ip in get_local_ips() if re.match(r"^\d+\.\d+\.\d+\.\d+$", ip) and not ip.startswith("127."))
    cands = [ip for ip in cands if ip]
    for ip in cands:
        try:
            if ipaddress.ip_address(ip).is_global:
                return ip
        except ValueError:
            pass
    return cands[0] if cands else ""


def is_local_target(srv):
    if srv.get("isLocal"):
        return True
    host = str(srv.get("host", "")).strip().lower()
    if not host:
        return False
    return host in get_local_ips()


def strip_ansi(s):
    return ANSI_RE.sub("", s or "")


SSH_DIR = "/run/over-panel-ssh"
FRP_CACHE = "/var/cache/over-panel"
_opened = []
_children = set()
_in_job = False


class StepError(Exception):
    """A step that failed for a known reason. code: short name the page explains in its own words."""

    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


def _target(srv):
    host = str(srv.get("host", "")).strip()
    port = str(srv.get("port", 22) or 22).strip()
    user = str(srv.get("user", "root") or "root").strip()
    return host, port, user


def _ssh_base(srv):
    host, port, user = _target(srv)
    sock = os.path.join(SSH_DIR, hashlib.sha1(f"{user}@{host}:{port}/{os.getpid()}".encode()).hexdigest()[:16])
    opts = [
        "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR",
        "-o", "ConnectTimeout=50", "-o", "ServerAliveInterval=10", "-o", "ServerAliveCountMax=6", "-o", "GSSAPIAuthentication=no",
        "-o", "NumberOfPasswordPrompts=1", "-o", f"ControlPath={sock}", "-p", port,
    ]
    return opts, f"{user}@{host}"


def _ssh_reason(out, host, port):
    """Turns what ssh said into one known reason."""
    low = (out or "").lower()
    if "could not resolve" in low or "name or service not known" in low:
        return StepError("dns", f"The address {host} was not found")
    if "connection refused" in low:
        return StepError("refused", f"Port {port} on {host} is closed")
    if "permission denied (publickey)" in low or "no supported authentication" in low:
        return StepError("nopass", f"{host} does not accept passwords, only SSH keys")
    if "permission denied" in low or "too many authentication" in low:
        return StepError("auth", f"Wrong SSH username or password for {host}")
    if "timed out" in low or "timeout" in low or "no route" in low or "unreachable" in low:
        return StepError("timeout", f"No answer from {host} on port {port}")
    if "closed by" in low or "reset by" in low or "kex_exchange" in low or "broken pipe" in low:
        return StepError("dropped", f"{host} closed the connection before the login")
    last = [x.strip() for x in (out or "").splitlines() if x.strip()]
    return StepError("ssh", (last[-1] if last else f"SSH to {host} did not work")[:200])


def _run_group(cmd, timeout, data=None, env=None, progress=None):
    """Runs a command in its own process group, so nothing of it is left behind when the time is over. Returns (rc, output)."""
    with tempfile.TemporaryFile() as out:
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE if data is not None else subprocess.DEVNULL, stdout=out, stderr=out, env=env, start_new_session=True)
        _children.add(p.pid)
        end = time.time() + timeout
        timed_out = False

        def feed():
            sent = 0
            try:
                while sent < len(data):
                    sent += p.stdin.write(data[sent:sent + 65536])
                    if progress:
                        progress(sent, len(data))
                p.stdin.close()
            except (OSError, ValueError):
                pass

        if data is not None:
            threading.Thread(target=feed, daemon=True).start()
        while p.poll() is None:
            if time.time() > end:
                timed_out = True
                try:
                    os.killpg(p.pid, 9)
                except OSError:
                    pass
                p.wait()
                break
            time.sleep(0.05)
        _children.discard(p.pid)
        out.seek(0)
        text = strip_ansi(out.read().decode("utf-8", errors="ignore"))
    return (124, text + "\n[TIMEOUT]") if timed_out else (p.returncode, text)


def _ssh_alive(srv):
    opts, target = _ssh_base(srv)
    return subprocess.run(["ssh"] + opts + ["-O", "check", target], capture_output=True).returncode == 0


def ssh_close(srv):
    if is_local_target(srv):
        return
    opts, target = _ssh_base(srv)
    subprocess.run(["ssh"] + opts + ["-O", "exit", target], capture_output=True)


def _askpass():
    """The little program that hands the password to ssh (it holds no secret itself). Ubuntu and Debian do not let programs run from /run."""
    for d in ("/usr/local/over-panel", "/usr/local/bin", "/root", SSH_DIR):
        ask = os.path.join(d, ".op-askpass")
        try:
            with open(ask, "w") as f:
                f.write("#!/bin/sh\nprintf '%s\\n' \"$OP_SSH_PASS\"\n")
            os.chmod(ask, 0o700)
            if subprocess.run([ask], env={"OP_SSH_PASS": "ok", "PATH": "/usr/bin:/bin"}, capture_output=True, text=True, timeout=5).stdout.strip() == "ok":
                return ask
        except (OSError, subprocess.SubprocessError):
            continue
    raise StepError("script", "No folder on this server lets a program run")


def ssh_open(srv, tries=4):
    """One login for the whole job: every later command goes through this open connection.
    Lines to Iran often drop the first attempts, so a drop or silence is tried again; a wrong password is not."""
    if is_local_target(srv):
        return
    host, port, _ = _target(srv)
    if not host:
        raise StepError("dns", "The server address is empty")
    if _ssh_alive(srv):
        return
    os.makedirs(SSH_DIR, mode=0o700, exist_ok=True)
    opts, target = _ssh_base(srv)
    env = dict(os.environ)
    password = str(srv.get("pass", "") or "")
    cmd = ["ssh"] + opts + ["-o", "ControlMaster=yes", "-o", "ControlPersist=900"]
    if password:
        ask = _askpass()
        env.update({"SSH_ASKPASS": ask, "SSH_ASKPASS_REQUIRE": "force", "DISPLAY": env.get("DISPLAY") or ":0", "OP_SSH_PASS": password})
        cmd += ["-o", "PubkeyAuthentication=no", "-o", "PreferredAuthentications=password,keyboard-interactive"]
    else:
        cmd += ["-o", "BatchMode=yes"]
    err = None
    for n in range(tries):
        # is anything there at all? a server that answers may still take long to say hello, an empty address must not cost minutes
        try:
            socket.create_connection((host, int(port)), timeout=12).close()
        except socket.gaierror:
            raise StepError("dns", f"The address {host} was not found")
        except OSError as e:
            err = StepError("refused", f"Port {port} on {host} is closed") if isinstance(e, ConnectionRefusedError) else StepError("timeout", f"No answer from {host} on port {port}")
            if n >= 2:
                break
            time.sleep(2)
            continue
        job_detail(f"{host}:{port} ({n + 1}/{tries})") if n and _in_job else None
        rc, out = _run_group(cmd + ["-f", "-N", target], 110, env=env)
        if rc == 0 and _ssh_alive(srv):
            _opened.append(srv)
            return
        err = _ssh_reason(out if rc != 124 else "timed out", host, port)
        if err.code in ("auth", "nopass", "dns"):
            break
        if n < tries - 1:
            time.sleep(2 + 3 * n)
    raise err


def run_remote(srv, command, timeout=60, stdin_bytes=None, progress=None):
    if is_local_target(srv):
        return _run_group(["/bin/bash", "-c", command], timeout, data=stdin_bytes)
    rc, out = 255, ""
    for n in range(3):
        try:
            ssh_open(srv)
        except StepError as e:
            return 255, f"[{e.code}] {e}"
        opts, target = _ssh_base(srv)
        rc, out = _run_group(["ssh"] + opts + ["-o", "ControlMaster=no", target, command], timeout, data=stdin_bytes, progress=progress)
        if rc != 255 or _ssh_alive(srv):
            return rc, out
        time.sleep(1 + n)
    return rc, out


def run_long(srv, command, timeout=600, on_line=None):
    """A long command that keeps running on the server by itself: a short break of the line does not stop it."""
    base = f"/tmp/.ot-{int(time.time() * 1000)}-{os.getpid()}"
    b64 = base64.b64encode(command.encode()).decode()
    start = f"umask 077; printf %s {b64} | base64 -d > {base}.sh; setsid nohup bash -c 'bash {base}.sh > {base}.log 2>&1 < /dev/null; echo $? > {base}.rc' >/dev/null 2>&1 & sleep 0.2; [ -f {base}.sh ] && echo STARTED"
    rc, out = run_remote(srv, start, timeout=45)
    if "STARTED" not in out:
        return rc or 1, out
    end, last, seen = time.time() + timeout, "", time.time()
    while time.time() < end:
        time.sleep(2)
        rc, out = run_remote(srv, f"tail -c 2500 {base}.log 2>/dev/null; echo; echo \"@@RC=$(cat {base}.rc 2>/dev/null)\"", timeout=40)
        m = re.search(r"@@RC=(-?\d*)\s*$", out.strip())
        if not m:
            if time.time() - seen > 150:
                return 255, "The connection to the server was lost: " + out.strip()[-200:]
            continue
        seen = time.time()
        lines = [x.strip() for x in out[:out.rfind("@@RC=")].splitlines() if x.strip()]
        if on_line and lines and lines[-1] != last:
            last = lines[-1]
            on_line(last)
        if m.group(1) != "":
            _, full = run_remote(srv, f"cat {base}.log; rm -f {base}.sh {base}.log {base}.rc", timeout=45)
            return int(m.group(1)), full
    run_remote(srv, f"pkill -f {base}.sh; rm -f {base}.sh {base}.log {base}.rc", timeout=20)
    return 124, "[TIMEOUT]"


def upload_bytes(srv, data, remote_path, mode="0755", timeout=900, progress=None):
    """The file is packed on the way and checked on arrival."""
    sha = hashlib.sha256(data).hexdigest()
    packed = data if data[:2] == b"\x1f\x8b" else gzip.compress(data, 6)
    unpack = "cat" if packed is data else "gzip -d"
    q = shlex.quote(remote_path)
    cmd = f"mkdir -p {shlex.quote(os.path.dirname(remote_path))} && {unpack} > {q}.part && echo '{sha}  {q}.part' | sha256sum -c --quiet && chmod {mode} {q}.part && mv -f {q}.part {q}"
    return run_remote(srv, cmd, timeout=timeout, stdin_bytes=packed, progress=progress)


def upload_file(srv, local_path, remote_path, mode="0755", progress=None):
    if is_local_target(srv):
        os.makedirs(os.path.dirname(remote_path), exist_ok=True)
        if os.path.realpath(local_path) != os.path.realpath(remote_path):
            shutil.copyfile(local_path, remote_path + ".part")
            os.chmod(remote_path + ".part", int(mode, 8))
            os.replace(remote_path + ".part", remote_path)
        return 0, "Copied locally"
    with open(local_path, "rb") as f:
        return upload_bytes(srv, f.read(), remote_path, mode, progress=progress)


# from the official frp_sha256_checksums.txt, so a mirror cannot hand over something else
FRP_SHA = {"0.63.0": {"amd64": "d0d2d71165c41c77787f1c9aafe0ae31d1b5fb677ad20071200067382976178d", "arm64": "dda815b56e6a49f12456a7127bf0177213a16bd6c8bbed680b3fcb206aba7b8c"}}


def fetch_frp(arch, srv=None):
    """The FRP package of an architecture, kept on this server. Downloaded here, or by the other server when this one cannot."""
    os.makedirs(FRP_CACHE, exist_ok=True)
    path = os.path.join(FRP_CACHE, f"frp_{FRP_VER}_linux_{arch}.tar.gz")

    def good():
        if not os.path.isfile(path) or os.path.getsize(path) < 500000:
            return False
        want = FRP_SHA.get(FRP_VER, {}).get(arch)
        if want:
            return hashlib.sha256(open(path, "rb").read()).hexdigest() == want
        return subprocess.run(["tar", "tzf", path], capture_output=True).returncode == 0

    if good():
        return path
    url = f"https://github.com/fatedier/frp/releases/download/v{FRP_VER}/frp_{FRP_VER}_linux_{arch}.tar.gz"
    for u in (url, "https://ghfast.top/" + url, "https://gh-proxy.com/" + url):
        subprocess.run(["curl", "-fsSL", "--retry", "2", "--connect-timeout", "12", "--max-time", "150", "-o", path, u], capture_output=True)
        if good():
            return path
    if os.path.isfile(path):
        os.remove(path)
    if srv and not is_local_target(srv):
        rc, out = run_remote(srv, f"curl -fsSL --retry 2 --connect-timeout 12 --max-time 150 {shlex.quote(url)} | base64 -w0", timeout=200)
        try:
            data = base64.b64decode(re.sub(r"[^A-Za-z0-9+/=]", "", out)) if rc == 0 else b""
        except ValueError:
            data = b""
        if len(data) > 500000:
            with open(path, "wb") as f:
                f.write(data)
            if good():
                return path
            os.remove(path)
    return ""


def get_panel_inbound_ports():
    ports = []
    for dbp in ("/etc/over-panel/over-panel.db", "/etc/x-ui/x-ui.db"):
        if not os.path.isfile(dbp):
            continue
        try:
            conn = sqlite3.connect(f"file:{dbp}?mode=ro", uri=True)
            rows = conn.execute(
                "SELECT port, protocol, remark, enable FROM inbounds WHERE enable = 1 ORDER BY id ASC"
            ).fetchall()
            conn.close()
            for port, proto, remark, _ in rows:
                if port and int(port) > 0:
                    ports.append({
                        "port": int(port),
                        "protocol": str(proto or "vless").upper(),
                        "remark": str(remark or f"Port {port}"),
                    })
            break
        except Exception:
            continue
    return ports


def guard_of(tid, kv):
    """What the guard of Over-Tun (server abroad) knows about the ways of this tunnel; None without it."""
    if kv.get("ROLE") != "kharej" or not os.path.isfile("/usr/local/bin/overtun-guard.py"):
        return None
    base = "raw" if kv.get("TRANSPORT") == "faketcp" else kv.get("TRANSPORT", "")
    st = (load_json("/run/overtun-guard/state.json", {}) or {}).get(tid) or {}
    moves = [[h.get("t"), h.get("from"), h.get("to"), h.get("why")] for h in load_json("/etc/overtun/guard.json", []) or [] if h.get("id") == tid][:3]
    return {"auto": kv.get("AUTOSWITCH") != "n", "base": base, "now": kv.get("PATHNOW") or base, "state": st.get("state", ""), "ways": st.get("ways") or [], "tested": st.get("tested") or 0, "moves": moves}


def backup_port(frp):
    m = re.search(r'^auth\.token = "([^"]+)"', frp, re.M)
    return 20000 + int(hashlib.sha256(("overtun-backup:" + m.group(1)).encode()).hexdigest()[:7], 16) % 12000 if m else 0


def list_local_overtun():
    tunnels = []
    if not os.path.isdir("/etc/overtun"):
        return tunnels
    cands = [("main", "/etc/overtun")]
    tdir = "/etc/overtun/tunnels"
    if os.path.isdir(tdir):
        for d in sorted(os.listdir(tdir)):
            if re.match(r"^t([2-9]|1[0-9]|20)$", d):
                cands.append((d, os.path.join(tdir, d)))
    for tid, path in cands:
        envf = os.path.join(path, "tunnel.env")
        if not os.path.isfile(envf):
            continue
        kv = {}
        try:
            for line in open(envf, "r", encoding="utf-8", errors="ignore"):
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    kv[k.strip()] = v.strip().strip("'\"")
        except OSError:
            continue
        svc = kv.get("SVC") or ("overtun" if tid == "main" else f"overtun-{tid}")
        st = subprocess.run(["systemctl", "is-active", svc], capture_output=True, text=True).stdout.strip()
        rawsvc = kv.get("RAWSVC") or ("overtun-raw" if tid == "main" else f"overtun-raw-{tid}")
        raw_st = ""
        if kv.get("TRANSPORT", "") == "faketcp":
            raw_st = subprocess.run(["systemctl", "is-active", rawsvc], capture_output=True, text=True).stdout.strip()
        frp_path = os.path.join(path, "frp.toml")
        frp = ""
        try:
            frp = open(frp_path, "r", encoding="utf-8", errors="ignore").read()
        except OSError:
            pass
        mux_on = "transport.tcpMux = false" not in frp
        tunnels.append({
            "id": tid,
            "name": kv.get("NAME") or tid,
            "role": kv.get("ROLE", ""),
            "transport": kv.get("TRANSPORT", ""),
            "rawmode": kv.get("RAWMODE", "faketcp"),
            "rawcipher": kv.get("RAWCIPHER", "none"),
            "rawauth": kv.get("RAWAUTH", "crc32"),
            "rawsvc": rawsvc if kv.get("TRANSPORT", "") == "faketcp" else "",
            "rawActive": raw_st == "active",
            "mux": mux_on,
            "guard": guard_of(tid, kv),
            "bport": backup_port(frp) if kv.get("TRANSPORT") != "stealth" else 0,
            "tport": kv.get("TPORT", ""),
            "ports": kv.get("PORTS", ""),
            "sni": kv.get("SNI", ""),
            "peer": kv.get("PEER", ""),
            "certmode": kv.get("CERTMODE", "self"),
            "svc": svc,
            "active": st == "active",
            "statusText": st or "inactive",
        })
    return tunnels


def parse_kv_out(text):
    res = {}
    for line in (text or "").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            res[k.strip()] = v.strip()
    return res


def run_benchmark(payload):
    iran = payload.get("iran") or {}
    kharej = payload.get("kharej") or {}
    domain = str(payload.get("domain", "") or "").strip()

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        f_ir = ex.submit(run_remote, iran, PROBE_SH, 90)
        f_kh = ex.submit(run_remote, kharej, PROBE_SH, 90)
        rc_ir, out_ir = f_ir.result()
        rc_kh, out_kh = f_kh.result()

    for rc, out, name in ((rc_ir, out_ir, "Iran"), (rc_kh, out_kh, "Kharej")):
        if rc != 0:
            m = re.match(r"\[(\w+)\] (.*)", out.strip(), re.S)
            return {"ok": False, "code": m.group(1) if m else "probe", "error": m.group(2)[:200] if m else f"{name} server did not answer in time: {out.strip()[-160:]}"}

    ir_info = parse_kv_out(out_ir)
    kh_info = parse_kv_out(out_kh)

    iran_ip = str(iran.get("host", "")).strip()
    if is_local_target(iran) or iran_ip in ("", "127.0.0.1", "localhost"):
        iran_ip = ir_info.get("PUBIP") or iran_ip
    kharej_ip = str(kharej.get("host", "")).strip()
    if is_local_target(kharej) or kharej_ip in ("", "127.0.0.1", "localhost"):
        kharej_ip = kh_info.get("PUBIP") or kharej_ip

    ir_ssh_port = int(iran.get("port", 22) or 22)
    py_tcp_probe = (
        f"import socket,time;b=[]\n"
        f"for _ in range(3):\n"
        f" t=time.time()\n"
        f" try:\n  s=socket.create_connection(({json.dumps(iran_ip)},{ir_ssh_port}),timeout=3);b.append((time.time()-t)*1000);s.close()\n"
        f" except Exception:pass\n"
        f"print(f'{{sum(b)/len(b):.1f}}' if b else '-1')"
    )
    net_probe_cmd = (
        f"PING_OUT=$(ping -c 8 -i 0.25 -W 2 {shlex.quote(iran_ip)} 2>&1)\n"
        'LOSS=$(echo "$PING_OUT" | sed -n "s/.* \\([0-9.]*\\)% packet loss.*/\\1/p" | head -1)\n'
        'RTT=$(echo "$PING_OUT" | sed -n "s/.*= \\([0-9.]*\\)\\/\\([0-9.]*\\)\\/\\([0-9.]*\\)\\/\\([0-9.]*\\).*/\\1,\\2,\\3,\\4/p" | head -1)\n'
        f"TCP_MS=$(python3 -c {shlex.quote(py_tcp_probe)} 2>/dev/null)\n"
        'echo "LOSS=${LOSS:-100}"\n'
        'echo "RTT=${RTT:-0,0,0,0}"\n'
        'echo "TCP_MS=${TCP_MS:--1}"\n'
    )
    _, out_net = run_remote(kharej, net_probe_cmd, timeout=60)
    net_kv = parse_kv_out(out_net)
    try:
        loss_pct = float(net_kv.get("LOSS", "100"))
    except ValueError:
        loss_pct = 100.0
    rtt_parts = (net_kv.get("RTT", "0,0,0,0") + ",0,0,0,0").split(",")
    try:
        min_ms = round(float(rtt_parts[0]), 1)
        avg_ms = round(float(rtt_parts[1]), 1)
        max_ms = round(float(rtt_parts[2]), 1)
        jitter_ms = round(float(rtt_parts[3]), 1)
    except ValueError:
        min_ms = avg_ms = max_ms = jitter_ms = 0.0
    try:
        tcp_ms = round(float(net_kv.get("TCP_MS", "-1")), 1)
    except ValueError:
        tcp_ms = -1.0

    icmp_blocked = loss_pct >= 99.0 and tcp_ms > 0
    eff_ping = tcp_ms if icmp_blocked else (avg_ms if avg_ms > 0 else tcp_ms)

    domain_matches_iran = False
    if domain:
        try:
            resolved = socket.gethostbyname(domain)
            domain_matches_iran = (resolved == iran_ip)
        except Exception:
            domain_matches_iran = False

    free_ports = [int(p) for p in ir_info.get("FREE_PORTS", "").split(",") if p.isdigit()]
    best_port = free_ports[0] if free_ports else 8443

    ir_cores = int(ir_info.get("CORES", "1") or 1)
    kh_cores = int(kh_info.get("CORES", "1") or 1)
    ir_mem = int(ir_info.get("MEM", "1024") or 1024)
    kh_mem = int(kh_info.get("MEM", "1024") or 1024)

    min_cores = min(ir_cores, kh_cores)
    min_mem = min(ir_mem, kh_mem)
    if min_cores >= 2 and min_mem >= 1400:
        best_mode = "advanced"
    elif min_mem >= 850:
        best_mode = "turbo"
    else:
        best_mode = "medium"

    p80_ok = ir_info.get("P80_FREE") == "1" or ir_info.get("P80_NGINX") == "1"
    if domain and domain_matches_iran and p80_ok and (icmp_blocked or loss_pct < 5.0):
        best_transport = "stealth"
        best_cert = "le"
        reason_en = "Domain resolves to Iran IP & port 80 is ready: Stealth Pro+ (Double-Nginx TLS 1.3 + Let's Encrypt) gives maximum Anti-DPI stealth and low latency."
        reason_fa = "دامنه به IP ایران متصل و پورت 80 آزاد است: حالت Stealth Pro+ (دوبل Nginx + TLS 1.3 + گواهی معتبر) بالاترین مقاومت ضد DPI و کمترین پینگ را می‌دهد."
    elif (not icmp_blocked) and loss_pct >= 6.0:
        best_transport = "quic"
        best_cert = "le" if (domain and domain_matches_iran and p80_ok) else "self"
        reason_en = f"Detected {loss_pct:.0f}% packet loss between Iran and Kharej: QUIC over UDP recovers from lossy lines faster than TCP."
        reason_fa = f"پکت‌لاس {loss_pct:.0f}% بین ایران و خارج تشخیص داده شد: پروتکل QUIC روی خطوط پرنوسان پایداری و سرعت بهتری نسبت به TCP دارد."
    elif (not icmp_blocked) and loss_pct <= 1.0 and jitter_ms <= 8.0 and 0 < eff_ping <= 95.0:
        best_transport = "tls"
        best_cert = "le" if (domain and domain_matches_iran and p80_ok) else "self"
        reason_en = f"Clean low-latency route ({eff_ping} ms, {loss_pct:.0f}% loss): TLS looks like an ordinary HTTPS connection and has the lowest latency. If it is cut, the server abroad moves the tunnel to another way by itself."
        reason_fa = f"مسیر تمیز و کم‌پینگ ({eff_ping}ms، پکت‌لاس {loss_pct:.0f}%): روش TLS روی خط مثل یک اتصال معمولی HTTPS است و کمترین تأخیر را دارد. اگر قطع شود، سرور خارج خودش تانل را به راه باز بعدی می‌برد."
    else:
        best_transport = "tls"
        best_cert = "le" if (domain and domain_matches_iran and p80_ok) else "self"
        reason_en = "TLS looks like an ordinary HTTPS connection on the line. If it is cut, the server abroad moves the tunnel to another way by itself."
        reason_fa = "روش TLS روی خط مثل یک اتصال معمولی HTTPS دیده می‌شود. اگر قطع شود، سرور خارج خودش تانل را به راه باز بعدی می‌برد."

    detected_ports = []
    seen_p = set()
    for p_str in kh_info.get("XRAY_PORTS", "").split(","):
        if p_str.isdigit():
            pv = int(p_str)
            if pv not in seen_p:
                seen_p.add(pv)
                detected_ports.append(pv)
    for row in get_panel_inbound_ports():
        pv = row["port"]
        if pv not in seen_p:
            seen_p.add(pv)
            detected_ports.append(pv)

    return {
        "ok": True,
        "iranIp": iran_ip,
        "kharejIp": kharej_ip,
        "iranSpec": {
            "os": ir_info.get("OS", "Linux"),
            "arch": ir_info.get("ARCH", "x86_64"),
            "cores": ir_cores,
            "ramMb": ir_mem,
            "bbr": ir_info.get("BBR") == "1",
            "frpReady": ir_info.get("FRP_OK") == "1",
            "freePorts": free_ports,
            "port80Ready": p80_ok,
        },
        "kharejSpec": {
            "os": kh_info.get("OS", "Linux"),
            "arch": kh_info.get("ARCH", "x86_64"),
            "cores": kh_cores,
            "ramMb": kh_mem,
            "bbr": kh_info.get("BBR") == "1",
            "frpReady": kh_info.get("FRP_OK") == "1",
        },
        "network": {
            "pingAvgMs": eff_ping,
            "pingMinMs": min_ms,
            "pingMaxMs": max_ms,
            "jitterMs": jitter_ms,
            "packetLossPct": 0.0 if icmp_blocked else loss_pct,
            "icmpBlocked": icmp_blocked,
            "tcpHandshakeMs": tcp_ms,
            "domainMatchesIran": domain_matches_iran,
        },
        "recommendation": {
            "transport": best_transport,
            "tport": best_port,
            "mode": best_mode,
            "certmode": best_cert,
            "sni": domain if (domain and domain_matches_iran) else "www.aparat.com",
            "reasonEn": reason_en,
            "reasonFa": reason_fa,
        },
        "detectedPorts": sorted(detected_ports),
    }


_job_lock = threading.Lock()


def _job_put(change):
    with _job_lock:
        cur = load_json(JOB_FILE, {})
        if _in_job and (cur.get("status") == "canceled" or cur.get("id") != _in_job):
            if threading.current_thread() is threading.main_thread():
                sys.exit(1)   # stopped by the owner, or another installation has taken over
            return
        cur.update(change)
        save_json(JOB_FILE, cur)


def job_write(status, step, pct, message, extra=None):
    _job_put({"status": status, "step": step, "percent": pct, "message": message, "detail": "", "updatedAt": int(time.time()), "beatAt": int(time.time()), **(extra or {})})


def job_detail(text, pct=None):
    _job_put({"detail": strip_ansi(str(text))[:180], "beatAt": int(time.time()), **({"percent": pct} if pct is not None else {})})


def job_beat():
    """The page knows from this that the installer is still alive."""
    def run():
        while True:
            time.sleep(5)
            _job_put({"beatAt": int(time.time())})
    threading.Thread(target=run, daemon=True).start()


def job_log(line):
    ensure_state_dir()
    ts = time.strftime("%H:%M:%S")
    line = re.sub(r"[A-Za-z0-9+/=_-]{60,}", "***", str(line))
    with open(JOB_LOG, "a", encoding="utf-8") as f:
        f.write(f"[{ts}] {line}\n")


def map_arch(a):
    return "arm64" if a in ("aarch64", "arm64") else "amd64"


def ensure_frp_on_both(iran, kharej, ir_arch_raw, kh_arch_raw):
    """The FRP program goes to the Iran server through the panel, because GitHub is often blocked or slow there."""
    for label, srv, arch, other in (("Iran", iran, map_arch(ir_arch_raw), kharej), ("Kharej", kharej, map_arch(kh_arch_raw), None)):
        rc, _ = run_remote(srv, f'[ -x /usr/local/bin/frps ] && [ -x /usr/local/bin/frpc ] && /usr/local/bin/frps --version 2>/dev/null | grep -q "{FRP_VER}"', timeout=30)
        if rc == 0:
            job_log(f"OK: {label} already has FRP v{FRP_VER}.")
            continue
        job_detail(f"FRP v{FRP_VER} for {label}")
        path = fetch_frp(arch, other)
        if not path:
            job_log(f"WARN: FRP could not be downloaded here; over-tun will use its own mirrors on {label}.")
            continue
        last = [0.0]

        def progress(sent, total):
            if time.time() - last[0] > 1.5:
                last[0] = time.time()
                job_detail(f"FRP to {label}: {sent / 1048576:.1f} / {total / 1048576:.1f} MB", 44 + int(14 * sent / max(1, total)))

        rc, out = upload_file(srv, path, "/root/frp.tar.gz", mode="0644", progress=progress)
        job_log(f"OK: FRP v{FRP_VER} is on {label}." if rc == 0 else f"WARN: FRP upload to {label} failed ({out.strip()[-120:]}); over-tun will use its mirrors.")


def _tunnel_id(srv, name):
    _, out = run_remote(srv, "/usr/local/bin/over-tun list", timeout=30)
    for ln in out.splitlines():
        parts = ln.split("|")
        if len(parts) >= 2 and parts[1] == name:
            return parts[0]
    return ""


def _said(out):
    """The reason over-tun itself gave."""
    bad = [x.strip() for x in out.splitlines() if "ERROR:" in x]
    return (bad[-1].split("ERROR:", 1)[1].strip() if bad else ([x.strip() for x in out.splitlines() if x.strip()] or ["no answer"])[-1])[:200]


def port_answers(host, port, seconds):
    end = time.time() + seconds
    while True:
        try:
            socket.create_connection((host, int(port)), timeout=4).close()
            return True
        except OSError:
            if time.time() > end:
                return False
            time.sleep(2)


class Plan:
    """What the owner asked for, checked and with the gaps filled."""

    def __init__(self, payload):
        g = lambda k, d="": str(payload.get(k, d) or d).strip()
        self.iran = payload.get("iran") or {}
        self.kharej = payload.get("kharej") or {}
        self.name = re.sub(r"[^A-Za-z0-9._-]", "", g("name", "overtun1"))[:24] or "overtun1"
        self.transport = g("transport", "auto").lower()
        self.tport = g("tport", "auto").lower()
        self.mode = g("mode", "auto").lower()
        self.udp = "y" if payload.get("udp") else "n"
        self.domain = g("domain")
        self.decoy = g("decoy")
        self.cipher = g("rawcipher", "none").lower() if g("rawcipher", "none").lower() in ("none", "xor", "aes128cbc") else "none"
        self.auth = g("rawauth", "crc32").lower() if g("rawauth", "crc32").lower() in ("crc32", "md5", "hmac_sha1", "none") else "crc32"
        self.tried, self.any_port = [], False
        self.shield = bool(payload.get("autoShield", True))
        self.iplock = bool(payload.get("autoIpLock", True))
        ports = re.sub(r"[^0-9,]", "", g("ports")).strip(",")
        if not ports:
            ports = ",".join([str(x["port"]) for x in get_panel_inbound_ports()][:12]) or "2053,8443"
        self.ports = list(dict.fromkeys(p for p in ports.split(",") if p.isdigit() and 0 < int(p) < 65536))
        if self.transport == "spoof-auto":
            self.transport = "faketcp"

    @property
    def raw(self):
        return self.transport in ("faketcp", "icmp", "udp")

    def pick_port(self, free):
        if self.tport in ("auto", "", "0"):
            self.any_port = True
            c = [str(p) for p in free] + [str(random.randrange(20000, 39000)) for _ in range(9)]
            self.tport = next(p for p in c if p not in self.ports and p not in self.tried)
        elif self.tport in self.ports:
            self.ports = [p for p in self.ports if p != self.tport]
        if not self.ports:
            raise StepError("ports", f"Forwarded port cannot equal tunnel port {self.tport}")

    def iran_args(self, name, certmode, sni):
        if self.raw:
            a = ["setup-spoof-iran", self.transport, self.tport, ",".join(self.ports), self.udp, self.mode, name, self.cipher, self.auth, ""]
        else:
            a = ["setup-iran", self.transport, self.tport, sni, ",".join(self.ports), self.udp, self.mode, name, certmode, self.decoy]
        return " ".join(shlex.quote(x) for x in ["/usr/local/bin/over-tun", "-t", "new"] + a)


def _finish(plan, iran_ip, kharej_ip, iran_tid, conn_code, certmode, sni, net, iran_srv):
    """The Iran side is up and gave its code: connect the server abroad, harden, test, remember."""
    kharej = plan.kharej
    job_write("running", "kharej", 78, f"Connecting Kharej server to {iran_ip}:{plan.tport}...")
    if plan.raw:
        _udp2raw(kharej)
    cmd = " ".join(shlex.quote(x) for x in ["/usr/local/bin/over-tun", "-t", "new", "setup-kharej", iran_ip, conn_code, plan.mode, plan.name])
    if _tunnel_id(kharej, plan.name):   # left over from an earlier attempt that did not finish
        old = _tunnel_id(kharej, plan.name)
        run_remote(kharej, f"/usr/local/bin/over-tun -t {shlex.quote(old)} remove-tunnel", timeout=60)
    rc, out = run_long(kharej, cmd, 420, job_detail)
    for ln in out.splitlines()[-25:]:
        if ln.strip():
            job_log("[KHAREJ] " + ln.strip())
    if rc != 0 or "ERROR:" in out:
        raise StepError("kharej", "Kharej tunnel setup failed: " + _said(out))
    kh_tid = _tunnel_id(kharej, plan.name) or "main"

    if plan.shield and not plan.raw and plan.transport in ("wss", "tls", "stealth"):
        job_write("running", "hardening", 88, "Enabling DPI Spoof Shield (NFQUEUE) on Kharej...")
        rc, out = run_remote(kharej, "/usr/local/bin/over-tun spoof on combo www.aparat.com 4 1 auto", timeout=60)
        job_log("[KHAREJ-SPOOF] " + (out.strip()[-300:] or ("OK" if rc == 0 else "skipped")))
    if plan.iplock and kharej_ip and iran_srv is not None:
        job_write("running", "iplock", 92, f"Applying Kernel Anti-DDoS IP Lock on Iran ({kharej_ip})...")
        rc, out = run_remote(iran_srv, f"/usr/local/bin/over-tun -t {shlex.quote(iran_tid)} iplock set {shlex.quote(kharej_ip)}", timeout=45)
        job_log("[IRAN-IPLOCK] " + (out.strip()[-300:] or ("OK" if rc == 0 else "skipped")))

    job_write("running", "test", 95, "Testing the tunnel from end to end...")
    live = port_answers(iran_ip, plan.ports[0], 40)
    job_log(f"OK: port {plan.ports[0]} on {iran_ip} answers through the tunnel." if live else f"WARN: port {plan.ports[0]} on {iran_ip} does not answer yet.")

    rec = {
        "id": f"ot_{int(time.time())}", "name": plan.name, "iranIp": iran_ip, "iranPort": int(plan.iran.get("port", 22) or 22),
        "iranUser": str(plan.iran.get("user", "root") or "root"), "iranLocal": iran_srv is not None and is_local_target(plan.iran), "iranTid": iran_tid,
        "kharejIp": kharej_ip, "kharejPort": int(kharej.get("port", 22) or 22), "kharejUser": str(kharej.get("user", "root") or "root"), "kharejLocal": is_local_target(kharej), "kharejTid": kh_tid,
        "transport": plan.transport, "tport": int(plan.tport), "ports": ",".join(plan.ports), "mode": plan.mode, "certmode": certmode, "sni": sni,
        "pingMs": net.get("pingAvgMs", 0), "lossPct": net.get("packetLossPct", 0), "createdAt": int(time.time()), "status": "connected",
    }
    links = [x for x in load_json(LINKS_FILE, []) if x.get("name") != plan.name]
    save_json(LINKS_FILE, [rec] + links)
    job_log(f"=== {'SUCCESS' if live else 'DONE'}: Tunnel '{plan.name}' ({plan.transport.upper()} :{plan.tport} | ports: {','.join(plan.ports)}) ===")
    job_write("done", "complete", 100, f"Tunnel '{plan.name}' connected successfully!" if live else f"Tunnel '{plan.name}' is built but port {plan.ports[0]} on {iran_ip} does not answer yet", {"result": rec, "live": live})


U2R_URL = "https://github.com/wangyu-/udp2raw/releases/download/20230206.0/udp2raw_binaries.tar.gz"
U2R_SHA = "503cf5781aa97e50b4954c6bc4622c3ea6be02f6a35def4bb3b3eaf95bd2c7e8"


def fetch_udp2raw():
    """The FakeTCP program for every architecture, kept on this server."""
    os.makedirs(FRP_CACHE, exist_ok=True)
    path = os.path.join(FRP_CACHE, "udp2raw_20230206.0.tar.gz")

    def good():
        return os.path.isfile(path) and hashlib.sha256(open(path, "rb").read()).hexdigest() == U2R_SHA

    for u in (U2R_URL, "https://ghfast.top/" + U2R_URL, "https://gh-proxy.com/" + U2R_URL):
        if good():
            break
        subprocess.run(["curl", "-fsSL", "--retry", "2", "--connect-timeout", "12", "--max-time", "100", "-o", path, u], capture_output=True)
    return path if good() else ""


def _udp2raw(srv):
    """Puts the package where over-tun looks for it, so the server does not have to reach GitHub itself."""
    rc, out = run_remote(srv, "[ -x /usr/local/bin/udp2raw ] && echo YES || echo NO", timeout=30)
    if "NO" in out:
        path = fetch_udp2raw()
        if path:
            upload_file(srv, path, "/root/udp2raw.tar.gz", mode="0644")


def _deploy_ssh(plan):
    job_write("running", "connect", 6, "Connecting to both servers...")
    for label, srv in (("Iran", plan.iran), ("Kharej", plan.kharej)):
        if is_local_target(srv):
            continue
        job_detail(f"{label}: {_target(srv)[0]}:{_target(srv)[1]}")
        ssh_open(srv)
        job_log(f"OK: logged in to {label}.")
    job_write("running", "benchmark", 14, "Probing Iran & Kharej servers and running latency benchmark...")
    bm = run_benchmark({"iran": plan.iran, "kharej": plan.kharej, "domain": plan.domain})
    if not bm.get("ok"):
        raise StepError(bm.get("code") or "probe", bm.get("error", "Benchmark failed"))
    rec, net, iran_ip, kharej_ip = bm["recommendation"], bm["network"], bm["iranIp"], bm["kharejIp"]
    if iran_ip and iran_ip == kharej_ip:
        raise StepError("same", "Iran IP and Kharej IP are identical")
    if plan.transport == "auto":
        plan.transport = rec["transport"]
    plan.pick_port(bm["iranSpec"].get("freePorts", []))
    if plan.mode == "auto":
        plan.mode = rec["mode"]
    certmode = "le" if (plan.transport == "stealth" or (plan.domain and net["domainMatchesIran"])) else "self"
    sni = plan.domain or "www.aparat.com"
    job_log(f"OK: Iran={iran_ip} ({bm['iranSpec']['cores']}c/{bm['iranSpec']['ramMb']}MB) <-> Kharej={kharej_ip} ({bm['kharejSpec']['cores']}c/{bm['kharejSpec']['ramMb']}MB)")
    job_log(f"OK: Route Ping={net['pingAvgMs']}ms | Loss={net['packetLossPct']}% | Selected: {plan.transport.upper()} :{plan.tport} ({plan.mode}, cert={certmode})")

    job_write("running", "upload", 28, f"Installing Over-Tun v{detect_overtun_version()} on Iran & Kharej servers...")
    script = find_overtun_script()
    if not script:
        raise StepError("script", "over-tun.sh missing")
    for label, srv in (("Iran", plan.iran), ("Kharej", plan.kharej)):
        job_detail(label)
        rc, out = upload_file(srv, script, "/usr/local/bin/over-tun", mode="0755")
        if rc != 0:
            raise StepError("upload", f"Upload to {label} failed: {out.strip()[-160:]}")
        run_remote(srv, "ln -sf /usr/local/bin/over-tun /usr/local/bin/overtun; ln -sf /usr/local/bin/over-tun /usr/local/bin/Over-Tun", timeout=30)
        job_log(f"OK: Over-Tun v{detect_overtun_version()} installed on {label}.")

    job_write("running", "frp", 44, "Ensuring FRP v0.63.0 binary on both servers...")
    ensure_frp_on_both(plan.iran, plan.kharej, bm["iranSpec"]["arch"], bm["kharejSpec"]["arch"])

    job_write("running", "iran", 60, f"Configuring Iran server ({plan.transport.upper()} :{plan.tport})...")
    if _tunnel_id(plan.iran, plan.name) or _tunnel_id(plan.kharej, plan.name):
        plan.name = f"{plan.name[:18]}-{int(time.time()) % 1000}"
    if plan.raw:
        job_detail("udp2raw")
        _udp2raw(plan.iran)
    while True:
        rc, out = run_long(plan.iran, plan.iran_args(plan.name, certmode, sni), 600, job_detail)
        # a port that belongs to another tunnel which is off right now looks free from outside: take the next one
        if not (plan.any_port and len(plan.tried) < 8 and re.search(rf"ERROR: port {plan.tport} is (already used|reserved)", out)):
            break
        plan.tried.append(plan.tport)
        plan.tport = "auto"
        plan.pick_port(bm["iranSpec"].get("freePorts", []))
        job_log(f"WARN: that port belongs to another tunnel, trying :{plan.tport}")
        job_write("running", "iran", 60, f"Configuring Iran server ({plan.transport.upper()} :{plan.tport})...")
    for ln in out.splitlines()[-25:]:
        if ln.strip():
            job_log("[IRAN] " + ln.strip())
    if rc != 0 or "ERROR:" in out:
        raise StepError("iran", "Iran tunnel setup failed: " + _said(out))
    ir_tid = _tunnel_id(plan.iran, plan.name) or "main"
    rc, raw = run_remote(plan.iran, f"/usr/local/bin/over-tun -t {shlex.quote(ir_tid)} code", timeout=45)
    code = re.sub(r"\s+", "", raw or "")
    if rc != 0 or len(code) < 30:
        raise StepError("code", "Failed to retrieve connection code")
    job_log(f"OK: Iran tunnel '{plan.name}' ({ir_tid}) active! Retrieved V=5 connection code.")
    _finish(plan, iran_ip, kharej_ip, ir_tid, code, certmode, sni, net, plan.iran)


# ---- the second way: one command on the Iran server, no SSH login from here ----
WAY_DIR = os.path.join(STATE_DIR, "overtun-way2")
# -k: the files are checked by the sha256 written in the command and the code is encrypted, so the panel's own certificate need not be a public one
WAY_SCRIPT = r'''#!/bin/bash
# Over-Tun: builds the Iran side of the tunnel "@NAME@" and gives its connection code to the panel.
B='@BASE@'; K="$1"; T=/usr/local/bin/over-tun
get(){ curl -kfsS --retry 4 --retry-delay 2 --connect-timeout 12 --max-time 600 -o "$2" "$B/$1" 2>/dev/null || wget -q --no-check-certificate -T 60 -t 3 -O "$2" "$B/$1"; }
tell(){ curl -kfsS -m 20 --data-urlencode "s=$1" --data-urlencode "m=$2" "$B/tell" >/dev/null 2>&1 || true; }
say(){ echo -e "\033[0;36m>\033[0m $2"; tell "$1" "$2"; }
die(){ echo -e "\033[0;31mx $1\033[0m"; tell error "$1"; exit 1; }
[ "$(id -u)" = 0 ] || { echo "Run this as root: sudo -i"; exit 1; }
[ -n "$K" ] || { echo "The command is not complete. Copy all of it from the panel."; exit 1; }
command -v openssl >/dev/null || die "openssl is not installed (apt install openssl)"
say files "Getting the files from the panel"
get over-tun $T.part && echo "@OTSHA@  $T.part" | sha256sum -c --quiet && chmod 755 $T.part && mv -f $T.part $T || die "The tunnel program could not be downloaded from the panel"
ln -sf $T /usr/local/bin/overtun; ln -sf $T /usr/local/bin/Over-Tun
case "$(uname -m)" in aarch64|arm64) A=arm64; S='@SHAarm64@';; *) A=amd64; S='@SHAamd64@';; esac
if ! { [ -x /usr/local/bin/frps ] && /usr/local/bin/frps --version 2>/dev/null | grep -q '@FRPVER@'; } && [ -n "$S" ]; then
  say frp "Getting FRP from the panel"
  for i in $(seq 1 60); do W=$(curl -ks -m 20 "$B/has-$A" 2>/dev/null); [ "$W" = wait ] || break; sleep 3; done
  get "frp-$A" /root/frp.tar.gz && echo "$S  /root/frp.tar.gz" | sha256sum -c --quiet || rm -f /root/frp.tar.gz
fi
@U2R@
N='@NAME@'; $T list 2>/dev/null | cut -d'|' -f2 | grep -qxF "$N" && N="${N:0:18}-$((RANDOM % 900 + 100))"
M='@MODE@'; if [ "$M" = auto ]; then R=$(awk '/MemTotal:/{printf "%d", $2/1024}' /proc/meminfo); M=medium; [ "$R" -ge 850 ] && M=turbo; [ "$R" -ge 1400 ] && [ "$(nproc)" -ge 2 ] && M=advanced; fi
L='@TPORT@'; [ "$L" = auto ] && L="443 8443 2053 2083 2096 2087 9443 10443 8880 23443 28443 31443 35443 $((RANDOM % 9000 + 20000))"
for P in $L; do
  if [ '@TPORT@' = auto ]; then case ',@PORTS@,' in *",$P,"*) continue;; esac; ss -Hltn "( sport = :$P )" 2>/dev/null | grep -q . && continue; fi
  say iran "Building the Iran side on port $P"
  @SETUP@ 2>&1 | tee /tmp/ot-way2.log
  [ '@TPORT@' = auto ] && grep -qE "ERROR: port $P is (already used|reserved)" /tmp/ot-way2.log || break
done
grep -q "ERROR:" /tmp/ot-way2.log && die "$(grep "ERROR:" /tmp/ot-way2.log | tail -1 | sed 's/\x1b\[[0-9;]*m//g')"
I=$($T list 2>/dev/null | awk -F'|' -v n="$N" '$2==n{print $1; exit}'); I=${I:-main}
C=$($T -t "$I" code 2>/dev/null | tr -d '[:space:]'); [ ${#C} -ge 30 ] || die "The connection code could not be read"
@LOCK@
printf '%s' "$I|$N|$P|$M|$C" | openssl enc -aes-256-cbc -pbkdf2 -a -A -pass "pass:$K" > /tmp/ot-way2.enc
for i in 1 2 3 4 5 6; do curl -kfsS -m 25 --data-binary @/tmp/ot-way2.enc "$B/code" >/dev/null 2>&1 && D=1 && break; sleep 4; done
rm -f /tmp/ot-way2.enc /tmp/ot-way2.log
[ -n "$D" ] || { echo "The panel did not take the code. Paste this in the panel by hand:"; echo "$C"; exit 1; }
echo -e "\033[0;32mDone.\033[0m The Iran side is ready. Go back to the panel; it connects the other server by itself."
'''


def _deploy_way2(plan, base):
    kharej = plan.kharej
    if not is_local_target(kharej):
        job_write("running", "connect", 6, "Connecting to both servers...")
        ssh_open(kharej)
    job_write("running", "prepare", 10, "Preparing the files for the Iran server...")
    if plan.transport == "auto":
        plan.transport = "tls"
    script = find_overtun_script()
    if not script:
        raise StepError("script", "over-tun.sh missing")
    if plan.tport not in ("auto", "", "0"):
        plan.pick_port([])
    if not plan.ports:
        raise StepError("ports", "No forwarded port")
    kharej_ip = str(kharej.get("host", "")).strip()
    if is_local_target(kharej) or not kharej_ip:
        kharej_ip = own_ip()
    token, key = secrets.token_hex(16), secrets.token_urlsafe(18)
    shutil.rmtree(WAY_DIR, ignore_errors=True)
    d = os.path.join(WAY_DIR, token)
    os.makedirs(d, mode=0o700)
    data = open(script, "rb").read()
    open(os.path.join(d, "over-tun"), "wb").write(data)
    sha = dict(FRP_SHA.get(FRP_VER, {}))

    def frp_ready(arch):   # the command does not wait for this; the Iran side asks again until the file is there
        path = fetch_frp(arch)
        if os.path.isdir(d):
            os.symlink(path, os.path.join(d, "frp-" + arch)) if path else open(os.path.join(d, "no-frp-" + arch), "w").close()
    for arch in ("amd64", "arm64"):
        threading.Thread(target=frp_ready, args=(arch,), daemon=True).start()
    u2r = ""
    if plan.raw:
        job_detail("udp2raw")
        path = fetch_udp2raw()
        if path:
            os.symlink(path, os.path.join(d, "udp2raw"))
            u2r = f"[ -x /usr/local/bin/udp2raw ] || {{ get udp2raw /root/udp2raw.tar.gz && echo '{U2R_SHA}  /root/udp2raw.tar.gz' | sha256sum -c --quiet || rm -f /root/udp2raw.tar.gz; }}"
    certmode = "le" if plan.transport == "stealth" else "self"
    sni = plan.domain or "www.aparat.com"
    want_port, want_mode = plan.tport, plan.mode
    plan.tport, plan.mode = "@@P@@", "@@M@@"
    setup = plan.iran_args("@@N@@", certmode, sni)
    for a, b in (("@@P@@", '"$P"'), ("@@M@@", '"$M"'), ("@@N@@", '"$N"')):
        setup = setup.replace("'" + a + "'", b).replace(a, b)
    url = f"{base.rstrip('/')}/__ov_tun/{token}"
    body = WAY_SCRIPT
    for a, b in (("NAME", plan.name), ("BASE", url), ("OTSHA", hashlib.sha256(data).hexdigest()), ("SHAamd64", sha.get("amd64", "")), ("SHAarm64", sha.get("arm64", "")), ("FRPVER", FRP_VER), ("U2R", u2r),
                 ("TPORT", want_port if want_port.isdigit() else "auto"), ("PORTS", ",".join(plan.ports)), ("MODE", want_mode if want_mode in ("medium", "turbo", "advanced") else "auto"), ("SETUP", setup),
                 ("LOCK", f'$T -t "$I" iplock set {shlex.quote(kharej_ip)} >/dev/null 2>&1' if plan.iplock and kharej_ip else "")):
        body = body.replace("@" + a + "@", b)
    open(os.path.join(d, "go"), "w").write(body)
    gsha = hashlib.sha256(body.encode()).hexdigest()
    cmd = f"(curl -kfsS -m 40 {url}/go -o /tmp/ot-go || wget -q --no-check-certificate -O /tmp/ot-go {url}/go) && echo '{gsha}  /tmp/ot-go' | sha256sum -c --quiet && bash /tmp/ot-go {key}"
    job_write("running", "wait", 20, "Waiting for the command to be run on the Iran server...", {"command": cmd})
    job_log("Command for the Iran server is ready; waiting for it to be run.")
    end, seen, pct = time.time() + 3600, "", {"files": 28, "frp": 36, "iran": 50}
    while time.time() < end:
        time.sleep(1.5)
        tell = load_json(os.path.join(d, "tell.json"), {})
        if tell and tell.get("m") != seen:
            seen = tell.get("m")
            job_log("[IRAN] " + str(seen))
            if tell.get("s") == "error":
                raise StepError("iran", "Iran tunnel setup failed: " + str(seen).replace("ERROR:", "").strip())
            job_write("running", "iran", pct.get(tell.get("s"), 40), "Configuring Iran server...", {"command": ""})
            job_detail(seen)
        code = load_json(os.path.join(d, "code.json"), {})
        if code:
            p = subprocess.run(["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-a", "-A", "-pass", "env:OT_K"], input=str(code.get("b", "")).encode(), capture_output=True, env=dict(os.environ, OT_K=key))
            part = p.stdout.decode("utf-8", "ignore").split("|", 4)
            if p.returncode != 0 or len(part) != 5 or len(part[4]) < 30 or not part[2].isdigit():
                os.remove(os.path.join(d, "code.json"))
                job_log("WARN: a code that does not belong to this tunnel was ignored.")
                continue
            tid, plan.name, plan.tport, plan.mode, conn = part
            iran_ip = str(plan.iran.get("host", "")).strip() or str(code.get("ip", ""))
            job_log(f"OK: Iran tunnel '{plan.name}' ({tid}) on {iran_ip} is ready.")
            shutil.rmtree(WAY_DIR, ignore_errors=True)
            _job_put({"command": ""})
            _finish(plan, iran_ip, kharej_ip, tid, conn, certmode, sni, {}, None)
            return
    raise StepError("waited", "The command was not run on the Iran server within one hour")


def run_deploy_worker(job_payload_path):
    try:
        payload = load_json(job_payload_path, {})
    finally:
        try:
            os.unlink(job_payload_path)
        except OSError:
            pass
    global _in_job
    _in_job = payload.get("_job") or "?"
    _job_put({"pid": os.getpid()})
    job_beat()
    try:
        plan = Plan(payload)
        job_log(f"=== Over-Tun v{detect_overtun_version()} setup started ===")
        if payload.get("only") == "benchmark":
            job_write("running", "connect", 10, "Connecting to both servers...")
            for srv in (plan.iran, plan.kharej):
                ssh_open(srv)
            job_write("running", "benchmark", 45, "Probing Iran & Kharej servers and running latency benchmark...")
            bm = run_benchmark(payload)
            if not bm.get("ok"):
                raise StepError(bm.get("code") or "probe", bm.get("error", "Benchmark failed"))
            job_write("done", "benchmark", 100, "Route test finished", {"bench": bm})
        elif payload.get("way") == "command":
            base = str(payload.get("base") or "")
            if not re.match(r"^https?://[A-Za-z0-9.\-\[\]:]+$", base):
                raise StepError("base", "The address of the panel is not known")
            _deploy_way2(plan, base)
        else:
            _deploy_ssh(plan)
    except StepError as exc:
        job_log(f"ERROR: {exc}")
        cur = load_json(JOB_FILE, {})
        job_write("error", cur.get("step", ""), cur.get("percent", 0), str(exc), {"code": exc.code, "command": ""})
    except Exception as exc:
        job_log(f"ERROR: Unexpected exception: {type(exc).__name__}: {exc}")
        cur = load_json(JOB_FILE, {})
        job_write("error", cur.get("step", ""), cur.get("percent", 0), str(exc) or type(exc).__name__, {"code": "bug", "command": ""})
    finally:
        if payload.get("way") == "command":
            shutil.rmtree(WAY_DIR, ignore_errors=True)


def _job_alive(j):
    return j.get("status") == "running" and time.time() - max(j.get("beatAt", 0), j.get("updatedAt", 0)) < 30


def start_deploy_job(payload):
    if _job_alive(load_json(JOB_FILE, {})):
        return {"ok": False, "code": "busy", "error": "Another Over-Tun deployment is already running."}
    ensure_state_dir()
    open(JOB_LOG, "w", encoding="utf-8").write("")
    now = int(time.time())
    payload["_job"] = secrets.token_hex(6)
    save_json(JOB_FILE, {"id": payload["_job"], "status": "running", "step": "init", "percent": 3, "message": "Starting Over-Tun Smart Deployer...", "startedAt": now, "updatedAt": now, "beatAt": now,
                         "kind": "benchmark" if payload.get("only") == "benchmark" else "deploy", "way": str(payload.get("way") or "ssh")})
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(payload, tf)
        pfile = tf.name
    os.chmod(pfile, 0o600)
    cmd = [sys.executable, os.path.abspath(__file__), "deploy-worker", pfile]
    # its own unit: a restart of the panel in the middle does not kill the installation
    if shutil.which("systemd-run") and os.path.isdir("/run/systemd/system"):
        r = subprocess.run(["systemd-run", "--quiet", "--collect", f"--unit=over-tun-setup-{now}"] + cmd, capture_output=True)
        if r.returncode == 0:
            return {"ok": True, "message": "Deployment started"}
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return {"ok": True, "message": "Deployment started"}


def cancel_job():
    j = load_json(JOB_FILE, {})
    if j.get("status") != "running":
        return {"ok": True}
    pid = int(j.get("pid") or 0)
    try:
        if pid and b"deploy-worker" in open(f"/proc/{pid}/cmdline", "rb").read():
            os.kill(pid, 15)
            end = time.time() + 4
            while os.path.exists(f"/proc/{pid}") and time.time() < end:
                time.sleep(0.1)
            if b"deploy-worker" in open(f"/proc/{pid}/cmdline", "rb").read():
                os.kill(pid, 9)
    except OSError:
        pass
    shutil.rmtree(WAY_DIR, ignore_errors=True)
    job_log("Stopped by the owner.")
    _job_put({"status": "canceled", "message": "Stopped", "command": "", "detail": "", "updatedAt": int(time.time())})
    return {"ok": True}


def get_job_state():
    j = load_json(JOB_FILE, {"status": "idle", "percent": 0, "message": ""})
    if j.get("status") == "running" and not _job_alive(j):
        job_log("ERROR: the installer stopped halfway.")
        _job_put({"status": "error", "code": "stopped", "command": "", "message": "The installation stopped halfway"})
        j = load_json(JOB_FILE, j)
    try:
        log_txt = open(JOB_LOG, "r", encoding="utf-8", errors="ignore").read()[-25000:]
    except OSError:
        log_txt = ""
    j.pop("pid", None)
    j["log"] = log_txt
    j["now"] = int(time.time())
    return j


OVERTUN_GITHUB_RAW = "https://raw.githubusercontent.com/ibooplay/Overal-Tun/main/tunnel.sh"


def detect_overtun_version():
    for cand in ["/usr/local/bin/over-tun", "/usr/local/over-panel/over-tun.sh", "/root/Over-Panel/over-tun.sh"]:
        if os.path.isfile(cand):
            try:
                head = open(cand, "r", encoding="utf-8", errors="ignore").read(1600)
                m = re.search(r"Over-Tun\s+v([0-9]+\.[0-9]+(?:\.[0-9]+)?[^\s:#]*)", head, re.I)
                if m:
                    return m.group(1)
            except Exception:
                pass
    return "6.0"


def update_overtun_script(payload):
    """Fetch latest Over-Tun script from official GitHub repo, validate with bash -n, and update local + remote nodes."""
    tmp_path = "/tmp/over-tun-latest.sh"
    try:
        r = subprocess.run(
            ["curl", "-fsSL", "--connect-timeout", "10", "--max-time", "35", OVERTUN_GITHUB_RAW, "-o", tmp_path],
            capture_output=True, text=True, timeout=40,
        )
        if r.returncode != 0 or not os.path.isfile(tmp_path) or os.path.getsize(tmp_path) < 10000:
            return {"ok": False, "error": "Failed to download Over-Tun from GitHub: " + (r.stderr or "empty response")}
        first_line = open(tmp_path, "r", encoding="utf-8", errors="ignore").readline()
        if not first_line.startswith("#!"):
            return {"ok": False, "error": "Downloaded file is not a valid shell script"}
        chk = subprocess.run(["bash", "-n", tmp_path], capture_output=True, text=True, timeout=15)
        if chk.returncode != 0:
            return {"ok": False, "error": "Downloaded script failed bash syntax check: " + chk.stderr}

        for dst in ["/usr/local/over-panel/over-tun.sh", "/usr/local/bin/over-tun", "/root/Over-Panel/over-tun.sh"]:
            d_dir = os.path.dirname(dst)
            if os.path.isdir(d_dir):
                shutil.copyfile(tmp_path, dst)
                os.chmod(dst, 0o755)
        os.remove(tmp_path)
    except Exception as e:
        return {"ok": False, "error": str(e)}

    new_ver = detect_overtun_version()
    if list_local_overtun():      # the tunnels of this server take over what is new
        run_remote({"isLocal": True}, "/usr/local/bin/over-tun migrate; [ -f /etc/overtun/web.conf ] && /usr/local/bin/over-tun panel-refresh", timeout=180)
    out_lines = [f"[OK] Updated local Over-Tun to v{new_ver} from GitHub ({OVERTUN_GITHUB_RAW})"]

    # Also update any saved linked remote servers if credentials are available
    if payload.get("syncRemotes"):
        links = load_json(LINKS_FILE, [])
        for lk in links:
            for side in ("iran", "kharej"):
                node = lk.get(side)
                if isinstance(node, dict) and node.get("host") and not node.get("isLocal"):
                    try:
                        rc, out = run_remote(
                            node,
                            f"curl -fsSL --connect-timeout 10 --max-time 30 {shlex.quote(OVERTUN_GITHUB_RAW)} -o /tmp/ot-upd.sh "
                            "&& bash -n /tmp/ot-upd.sh && mv -f /tmp/ot-upd.sh /usr/local/bin/over-tun && chmod +x /usr/local/bin/over-tun "
                            "&& echo REMOTE_OK",
                            timeout=45,
                        )
                        out_lines.append(f"[{side.upper()} {node.get('host')}] {'OK' if rc == 0 else 'WARN: ' + out[:80]}")
                    except Exception as ex:
                        out_lines.append(f"[{side.upper()} {node.get('host')}] WARN: {ex}")

    return {"ok": True, "version": new_ver, "output": "\n".join(out_lines)}


def get_spoof_state():
    sp_env = {}
    try:
        for line in open("/etc/overtun/spoof.env", "r", encoding="utf-8", errors="ignore"):
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                sp_env[k.strip()] = v.strip().strip("'\"")
    except OSError:
        pass
    st = subprocess.run(["systemctl", "is-active", "overtun-spoof"], capture_output=True, text=True).stdout.strip()
    is_on = (st == "active")
    stats = load_json("/run/overtun-spoof.stats", {}) if is_on else {}
    return {
        "on": is_on,
        "udp2raw": os.path.isfile("/usr/local/bin/udp2raw"),
        "mode": sp_env.get("SPOOF_MODE", "combo"),
        "sni": sp_env.get("SPOOF_SNI", "www.aparat.com"),
        "ttl": int(sp_env.get("SPOOF_TTL", "4") or 4),
        "badsum": sp_env.get("SPOOF_BADSUM", "1") == "1",
        "ports": sp_env.get("SPOOF_PORTS", "auto") or "auto",
        "inspected": int(stats.get("inspected") or 0),
        "fake_sent": int(stats.get("fake_sent") or 0),
        "frag_sent": int(stats.get("frag_sent") or 0),
    }


def get_full_state():
    links = load_json(LINKS_FILE, [])
    local_tuns = list_local_overtun()
    panel_ports = get_panel_inbound_ports()
    return {
        "ok": True,
        "version": detect_overtun_version(),
        "serverIp": own_ip(),
        "links": links,
        "localTunnels": local_tuns,
        "panelPorts": panel_ports,
        "mode": (open("/etc/overtun/mode").read().strip() if os.path.isfile("/etc/overtun/mode") else ""),
        "spoof": get_spoof_state(),
        "job": get_job_state(),
    }


def edit_tunnel(srv, tid, side, cur, want):
    """Change name, forwarded ports, method and mux of one side with the commands of over-tun itself. Returns [{side, what, ok, msg}]."""
    done = []

    def run(what, args):
        rc, out = run_remote(srv, f"/usr/local/bin/over-tun -t {shlex.quote(tid)} {args}", timeout=45)
        msg = strip_ansi(out).strip()
        same = "is already in the list" in msg or (args.startswith("port-del") and "is not in the list" in msg)
        ok = same or (rc == 0 and "ERROR" not in msg)
        done.append({"side": side, "what": what, "ok": ok, "msg": msg.splitlines()[-1][:300] if msg else ""})
        return ok

    if want.get("name") and want["name"] != cur.get("name"):
        run("name", "rename " + shlex.quote(want["name"]))
    if want.get("ports"):
        old = [x for x in re.findall(r"\d+", str(cur.get("ports", "")))]
        new = want["ports"]
        ok = all([run("port+" + x, "port-add " + x) for x in new if x not in old])
        # nothing is taken away when a new port was refused: the tunnel would lose ports without getting the new ones
        if ok:
            for x in old:
                if x not in new:
                    run("port-" + x, "port-del " + x)
    if want.get("method") and want["method"] != cur.get("transport") and side == "kharej":
        run("method", "method " + want["method"])
    if isinstance(want.get("mux"), bool) and want["mux"] != cur.get("mux"):
        run("mux", "mux " + ("on" if want["mux"] else "off"))
    # over-tun restarts the service after every change: a tunnel that was off has to stay off
    if done and cur.get("active") is False:
        run_remote(srv, f"/usr/local/bin/over-tun -t {shlex.quote(tid)} stop", timeout=30)
    return done


def action_edit(payload):
    want = {"name": str(payload.get("name") or "").strip()[:24]}
    if want["name"] and not re.match(r"^[^'\"`$\\;&|<>(){}*?\[\]#=\r\n]{1,24}$", want["name"]):
        return {"ok": False, "code": "name", "output": "Invalid name"}
    if payload.get("ports") is not None:
        raw = payload["ports"] if isinstance(payload["ports"], list) else re.split(r"[\s,]+", str(payload["ports"]))
        ports = list(dict.fromkeys(str(x).strip() for x in raw if str(x).strip()))
        if not ports or len(ports) > 40 or any(not re.match(r"^\d{1,5}$", x) or not 1 <= int(x) <= 65535 for x in ports):
            return {"ok": False, "code": "ports", "output": "Invalid port list"}
        want["ports"] = ports
    if payload.get("method"):
        if payload["method"] not in ("wss", "tls"):
            return {"ok": False, "code": "method", "output": "Method must be wss or tls"}
        want["method"] = payload["method"]
    if isinstance(payload.get("mux"), bool):
        want["mux"] = payload["mux"]

    tid, link_id, done = str(payload.get("tid") or "").strip(), str(payload.get("id") or "").strip(), []
    local = {t["id"]: t for t in list_local_overtun()}
    links = load_json(LINKS_FILE, [])
    rec = next((x for x in links if x.get("id") == link_id), None) if link_id else None
    if rec:
        for side, pw in (("iran", "iranPass"), ("kharej", "kharejPass")):
            here, t = bool(rec.get(side + "Local")), rec.get(side + "Tid") or "main"
            srv = {"host": rec.get(side + "Ip"), "port": rec.get(side + "Port", 22), "user": rec.get(side + "User", "root"), "pass": str(payload.get(pw) or ""), "isLocal": here}
            if not here and not srv["pass"]:
                done.append({"side": side, "what": "skipped", "ok": True, "msg": "no password"})
                continue
            cur = local.get(t) if here else {"name": rec.get("name"), "ports": rec.get("ports"), "transport": rec.get("transport"), "mux": None}
            if not cur:
                done.append({"side": side, "what": "missing", "ok": False, "msg": "tunnel is not installed"})
                continue
            done += edit_tunnel(srv, t, side, cur, want)
        if all(x["ok"] for x in done):
            if want.get("name"):
                rec["name"] = want["name"]
            if want.get("ports"):
                rec["ports"] = ",".join(want["ports"])
            if want.get("method"):
                rec["transport"] = want["method"]
            save_json(LINKS_FILE, links)
    elif tid in local:
        done = edit_tunnel({"isLocal": True}, tid, local[tid].get("role") or "kharej", local[tid], want)
    else:
        return {"ok": False, "code": "missing", "output": "Tunnel not found"}
    return {"ok": all(x["ok"] for x in done), "steps": done, "output": "\n".join(x["msg"] for x in done if x["msg"]) or "Done"}


def handle_action(payload):
    if payload.get("action") == "job-cancel":
        return cancel_job()
    if str(payload.get("action", "")).strip().lower() == "edit":
        return action_edit(payload)
    act = str(payload.get("action", "")).strip().lower()
    link_id = str(payload.get("id", "")).strip()
    local_tid = str(payload.get("tid", "")).strip()
    target_side = str(payload.get("side", "both")).strip().lower()
    method_val = str(payload.get("method", "wss")).strip().lower()
    iran_pass = str(payload.get("iranPass", "") or "")
    kharej_pass = str(payload.get("kharejPass", "") or "")

    # Global DPI Spoof Shield & Diagnostics actions (local or remote target)
    if act in ("spoof-on", "spoof-off", "spoof-test", "spoof-probe", "spoof-status"):
        srv = {"isLocal": True}
        if isinstance(payload.get("target"), dict) and not payload["target"].get("isLocal") and payload["target"].get("host"):
            srv = payload["target"]
        if act == "spoof-on":
            sm = str(payload.get("spoofMode", "combo") or "combo").strip().lower()
            ssni = str(payload.get("spoofSni", "www.aparat.com") or "www.aparat.com").strip()
            sttl = str(max(1, min(15, int(payload.get("spoofTtl", 4) or 4))))
            sbad = "1" if payload.get("spoofBadsum", True) else "0"
            spts = str(payload.get("spoofPorts", "auto") or "auto").strip()
            cmd_sp = " ".join([
                "/usr/local/bin/over-tun", "spoof", "on",
                shlex.quote(sm), shlex.quote(ssni), shlex.quote(sttl), shlex.quote(sbad), shlex.quote(spts),
            ])
        elif act == "spoof-off":
            cmd_sp = "/usr/local/bin/over-tun spoof off"
        elif act == "spoof-test":
            cmd_sp = "/usr/local/bin/over-tun spoof-test"
        elif act == "spoof-probe":
            cmd_sp = "/usr/local/bin/over-tun spoof-probe"
        else:
            cmd_sp = "/usr/local/bin/over-tun spoof status"
        rc, out = run_remote(srv, cmd_sp, timeout=45)
        return {"ok": rc == 0 and "ERROR:" not in out, "output": out.strip() or "Done", "spoof": get_spoof_state()}

    if act == "mode" and str(payload.get("mode", "")) in ("medium", "turbo", "advanced"):
        rc, out = run_remote({"isLocal": True}, "/usr/local/bin/over-tun mode " + payload["mode"], timeout=60)
        return {"ok": rc == 0 and "ERROR" not in out, "output": strip_ansi(out).strip() or "Done"}

    if local_tid and re.match(r"^(main|t([2-9]|1[0-9]|20))$", local_tid):
        raw_svc = "overtun-raw" if local_tid == "main" else f"overtun-raw-{local_tid}"
        cmd_map = {
            "restart": f"/usr/local/bin/over-tun -t {local_tid} restart",
            "stop": f"/usr/local/bin/over-tun -t {local_tid} stop",
            "start": f"/usr/local/bin/over-tun -t {local_tid} start",
            "delete": f"/usr/local/bin/over-tun -t {local_tid} remove-tunnel",
            "audit": f"/usr/local/bin/over-tun -t {local_tid} audit",
            "iplock-auto": f"/usr/local/bin/over-tun -t {local_tid} iplock auto",
            "iplock-off": f"/usr/local/bin/over-tun -t {local_tid} iplock off",
            "mux-on": f"/usr/local/bin/over-tun -t {local_tid} mux on",
            "mux-off": f"/usr/local/bin/over-tun -t {local_tid} mux off",
            "spoof-rekey": f"/usr/local/bin/over-tun -t {local_tid} spoof-rekey",
            "paths": f"/usr/local/bin/over-tun -t {local_tid} paths",
            "path": f"/usr/local/bin/over-tun -t {local_tid} path {shlex.quote(str(payload.get('way') or 'base'))}",
            "auto-on": f"/usr/local/bin/over-tun -t {local_tid} auto on",
            "auto-off": f"/usr/local/bin/over-tun -t {local_tid} auto off",
            "switch-method": f"/usr/local/bin/over-tun -t {local_tid} method {shlex.quote(method_val)}",
            "logs": f"journalctl -u {'overtun' if local_tid == 'main' else 'overtun-' + local_tid} -n 60 --no-pager",
            "raw-logs": f"journalctl -u {raw_svc} -n 60 --no-pager",
        }
        if act not in cmd_map:
            return {"ok": False, "output": "Unknown action"}
        rc, out = run_remote({"isLocal": True}, cmd_map[act], timeout=110 if act == "paths" else 45)
        return {"ok": rc == 0, "output": out.strip() or "Done"}

    links = load_json(LINKS_FILE, [])
    rec = next((x for x in links if x.get("id") == link_id), None)
    if not rec:
        return {"ok": False, "output": "Tunnel record not found"}

    if act == "remove-record":
        links = [x for x in links if x.get("id") != link_id]
        save_json(LINKS_FILE, links)
        return {"ok": True, "output": "Tunnel removed from list"}

    if act == "ping":
        target_ip = rec["kharejIp"] if rec.get("iranLocal") else rec["iranIp"]
        p_out = subprocess.run(["ping", "-c", "4", "-W", "2", target_ip], capture_output=True, text=True, timeout=12).stdout
        m = re.search(r"=\s*[\d.]+/([\d.]+)/", p_out)
        if m:
            rec["pingMs"] = round(float(m.group(1)), 1)
            save_json(LINKS_FILE, links)
            return {"ok": True, "output": f"Ping to {target_ip}: {rec['pingMs']} ms", "pingMs": rec["pingMs"]}
        return {"ok": False, "output": p_out.strip() or "Ping failed"}

    ir_srv = {"host": rec["iranIp"], "port": rec.get("iranPort", 22), "user": rec.get("iranUser", "root"), "pass": iran_pass, "isLocal": rec.get("iranLocal", False)}
    kh_srv = {"host": rec["kharejIp"], "port": rec.get("kharejPort", 22), "user": rec.get("kharejUser", "root"), "pass": kharej_pass, "isLocal": rec.get("kharejLocal", False)}
    ir_tid = rec.get("iranTid", "main")
    kh_tid = rec.get("kharejTid", "main")

    outputs = []
    ok_all = True

    if act == "audit":
        if not ir_srv["isLocal"] and not ir_srv["pass"]:
            return {"ok": False, "output": "Enter the Iran server SSH password in Smart Connect first to run Audit."}
        rc, out = run_remote(ir_srv, f"/usr/local/bin/over-tun -t {shlex.quote(ir_tid)} audit", timeout=35)
        return {"ok": rc == 0, "output": out.strip()}

    if act == "iplock-auto":
        if not ir_srv["isLocal"] and not ir_srv["pass"]:
            return {"ok": False, "output": "Enter the Iran server SSH password in Smart Connect first to apply IP Lock."}
        rc, out = run_remote(ir_srv, f"/usr/local/bin/over-tun -t {shlex.quote(ir_tid)} iplock auto", timeout=30)
        return {"ok": rc == 0, "output": out.strip()}

    if act == "switch-method":
        if method_val not in ("wss", "tls"):
            return {"ok": False, "output": "Method must be wss or tls"}
        if not kh_srv["isLocal"] and not kh_srv["pass"]:
            return {"ok": False, "output": "Enter the Kharej server SSH password in Smart Connect first to switch method."}
        rc, out = run_remote(kh_srv, f"/usr/local/bin/over-tun -t {shlex.quote(kh_tid)} method {method_val}", timeout=30)
        if rc == 0:
            rec["transport"] = method_val
            save_json(LINKS_FILE, links)
        return {"ok": rc == 0, "output": out.strip()}

    if act == "logs":
        srv = ir_srv if target_side == "iran" else kh_srv
        lbl = "Iran" if target_side == "iran" else "Kharej"
        if not srv["isLocal"] and not srv["pass"]:
            return {"ok": False, "output": f"Enter the {lbl} server SSH password in Smart Connect first to view remote logs."}
        tid = ir_tid if target_side == "iran" else kh_tid
        svc = "overtun" if tid == "main" else f"overtun-{tid}"
        rc, out = run_remote(srv, f"journalctl -u {svc} -n 60 --no-pager", timeout=25)
        return {"ok": rc == 0, "output": out.strip()}

    if act in ("restart", "stop", "start", "delete"):
        cli_cmd = "remove-tunnel" if act == "delete" else act
        for lbl, srv, tid in (("Iran", ir_srv, ir_tid), ("Kharej", kh_srv, kh_tid)):
            if not srv["isLocal"] and not srv["pass"]:
                outputs.append(f"[{lbl}] Skipped (enter SSH password to control remote server)")
                continue
            rc, out = run_remote(srv, f"/usr/local/bin/over-tun -t {shlex.quote(tid)} {cli_cmd}", timeout=45)
            outputs.append(f"[{lbl}] {out.strip()}")
            if rc != 0:
                ok_all = False
        if act == "delete":
            links = [x for x in links if x.get("id") != link_id]
            save_json(LINKS_FILE, links)
        elif act == "stop":
            rec["status"] = "stopped"
            save_json(LINKS_FILE, links)
        elif act in ("start", "restart"):
            rec["status"] = "connected"
            save_json(LINKS_FILE, links)
        return {"ok": ok_all, "output": "\n".join(outputs) or "Done"}

    return {"ok": False, "output": f"Unsupported action: {act}"}


def main():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    try:
        _main()
    finally:
        for pid in list(_children):
            try:
                os.killpg(pid, 9)
            except OSError:
                pass
        for srv in _opened:   # no SSH connection of this run stays behind
            ssh_close(srv)


def _main():
    if len(sys.argv) < 2:
        print(json.dumps({"ok": False, "error": "Missing command"}))
        sys.exit(1)

    cmd = sys.argv[1]
    if cmd == "deploy-worker":
        run_deploy_worker(sys.argv[2])
        return

    raw_in = sys.stdin.read().strip() if not sys.stdin.isatty() else ""
    payload = {}
    if raw_in:
        try:
            payload = json.loads(raw_in)
        except Exception:
            payload = {}

    if cmd == "state":
        res = get_full_state()
    elif cmd == "job":
        res = get_job_state()
    elif cmd == "benchmark":
        res = run_benchmark(payload)
    elif cmd == "deploy":
        res = start_deploy_job(payload)
    elif cmd == "action":
        res = handle_action(payload)
    elif cmd == "update-script":
        res = update_overtun_script(payload)
    else:
        res = {"ok": False, "error": f"Unknown command: {cmd}"}

    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
