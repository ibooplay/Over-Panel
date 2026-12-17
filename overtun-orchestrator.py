#!/usr/bin/env python3
"""
Over-Panel v18.2 — Over-Tun Smart SSH Orchestrator, Auto-Benchmark & Deployer
Zero third-party dependencies (Python 3 standard library only).
Supports local execution, sshpass SSH/SCP, and pure-Python PTY SSH fallback.
"""
import base64
import concurrent.futures
import json
import os
import pty
import re
import select
import shlex
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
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
PROBE_SH = '\nARCH=$(uname -m)\nCORES=$(nproc 2>/dev/null || echo 1)\nMEM=$(awk \'/MemTotal:/{printf "%d", $2/1024}\' /proc/meminfo 2>/dev/null || echo 1024)\nOS=$(grep -m1 \'^PRETTY_NAME=\' /etc/os-release 2>/dev/null | cut -d= -f2- | tr -d \'"\' || uname -s)\nBBR=$(sysctl -n net.ipv4.tcp_available_congestion_control 2>/dev/null | grep -qw bbr && echo 1 || echo 0)\nPUBIP=$(hostname -I 2>/dev/null | tr \' \' \'\\n\' | grep -E \'^[0-9]+\\.[0-9]+\\.[0-9]+\\.[0-9]+$\' | grep -Ev \'^(127\\.|10\\.|192\\.168\\.|172\\.(1[6-9]|2[0-9]|3[0-1])\\.|100\\.(6[4-9]|[7-9][0-9]|1[0-1][0-9]|12[0-7])\\.)\' | head -1)\n[ -z "$PUBIP" ] && PUBIP=$(curl -4fsS --max-time 3 https://api.ipify.org 2>/dev/null || curl -4fsS --max-time 3 https://icanhazip.com 2>/dev/null | tr -d \'[:space:]\')\n[ -z "$PUBIP" ] && PUBIP=$(hostname -I 2>/dev/null | awk \'{print $1}\')\nFREE_PORTS=""\nfor p in 443 8443 2053 2083 2096 2087; do\n  if ! ss -Hltn "( sport = :$p )" 2>/dev/null | grep -q .; then\n    FREE_PORTS="${FREE_PORTS}${FREE_PORTS:+,}${p}"\n  fi\ndone\nP80_FREE=$(ss -Hltn "( sport = :80 )" 2>/dev/null | grep -q . && echo 0 || echo 1)\nP80_NGINX=$(ss -Hltnp "( sport = :80 )" 2>/dev/null | grep -qi nginx && echo 1 || echo 0)\nFRP_OK=$([ -x /usr/local/bin/frps ] && [ -x /usr/local/bin/frpc ] && /usr/local/bin/frpc --version 2>/dev/null | grep -q "0.63.0" && echo 1 || echo 0)\nXRAY_PORTS=$(ss -Hltnp 2>/dev/null | grep -iE \'xray|v2ray|sing-box\' | awk \'{print $4}\' | sed -E \'s/.*:([0-9]+)$/\\1/\' | grep -E \'^[0-9]+$\' | awk \'$1 >= 100 && $1 != 62789 && $1 < 60000\' | sort -nu | paste -sd, -)\necho "ARCH=$ARCH"\necho "CORES=$CORES"\necho "MEM=$MEM"\necho "OS=$OS"\necho "BBR=$BBR"\necho "PUBIP=$PUBIP"\necho "FREE_PORTS=$FREE_PORTS"\necho "P80_FREE=$P80_FREE"\necho "P80_NGINX=$P80_NGINX"\necho "FRP_OK=$FRP_OK"\necho "XRAY_PORTS=$XRAY_PORTS"\n'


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


def is_local_target(srv):
    if srv.get("isLocal"):
        return True
    host = str(srv.get("host", "")).strip().lower()
    if not host:
        return False
    return host in get_local_ips()


def strip_ansi(s):
    return ANSI_RE.sub("", s or "")


def _pty_run_ssh(cmd_list, password, timeout=60):
    pid, fd = pty.fork()
    if pid == 0:
        os.execvp(cmd_list[0], cmd_list)
    buf = bytearray()
    pw_sent = 0
    start = time.time()
    try:
        while True:
            rem = timeout - (time.time() - start)
            if rem <= 0:
                try:
                    os.kill(pid, 9)
                except OSError:
                    pass
                return 124, buf.decode("utf-8", errors="ignore") + "\n[TIMEOUT]"
            r, _, _ = select.select([fd], [], [], min(0.5, rem))
            if fd in r:
                try:
                    chunk = os.read(fd, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                buf.extend(chunk)
                tail = buf[-256:].decode("utf-8", errors="ignore").lower()
                if "continue connecting" in tail and "(yes/no" in tail:
                    os.write(fd, b"yes\n")
                elif ("password:" in tail or "passphrase" in tail) and pw_sent < 2:
                    os.write(fd, (password + "\n").encode("utf-8"))
                    pw_sent += 1
            else:
                wpid, status = os.waitpid(pid, os.WNOHANG)
                if wpid == pid:
                    rc = os.waitstatus_to_exitcode(status)
                    return rc, buf.decode("utf-8", errors="ignore")
        _, status = os.waitpid(pid, 0)
        rc = os.waitstatus_to_exitcode(status)
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
    text = buf.decode("utf-8", errors="ignore")
    lines = [l for l in text.splitlines() if "password:" not in l.lower()]
    return rc, "\n".join(lines)


def run_remote(srv, command, timeout=60, stdin_bytes=None):
    if is_local_target(srv):
        try:
            p = subprocess.run(
                ["/bin/bash", "-c", command],
                input=stdin_bytes,
                capture_output=True,
                timeout=timeout,
            )
            out = (p.stdout + p.stderr).decode("utf-8", errors="ignore")
            return p.returncode, strip_ansi(out)
        except subprocess.TimeoutExpired:
            return 124, "Local command timed out"
        except Exception as e:
            return 1, str(e)

    host = str(srv.get("host", "")).strip()
    port = str(srv.get("port", 22) or 22).strip()
    user = str(srv.get("user", "root") or "root").strip()
    password = str(srv.get("pass", "") or "")
    if not host:
        return 1, "Missing server IP / hostname"

    ssh_opts = [
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-o", "ConnectTimeout=12",
        "-o", "ServerAliveInterval=15",
        "-o", "LogLevel=ERROR",
        "-p", port,
    ]
    if password:
        ssh_opts += ["-o", "PubkeyAuthentication=no", "-o", "PreferredAuthentications=password,keyboard-interactive"]

    ssh_cmd = ["ssh"] + ssh_opts + [f"{user}@{host}", command]

    if password and shutil.which("sshpass"):
        env = os.environ.copy()
        env["SSHPASS"] = password
        try:
            p = subprocess.run(
                ["sshpass", "-e"] + ssh_cmd,
                input=stdin_bytes,
                capture_output=True,
                timeout=timeout,
                env=env,
            )
            out = (p.stdout + p.stderr).decode("utf-8", errors="ignore")
            return p.returncode, strip_ansi(out)
        except subprocess.TimeoutExpired:
            return 124, f"SSH timeout connecting to {host}:{port}"
        except Exception as e:
            return 1, str(e)

    if password and stdin_bytes is None:
        rc, out = _pty_run_ssh(ssh_cmd, password, timeout=timeout)
        return rc, strip_ansi(out)

    if password and stdin_bytes is not None:
        b64 = base64.b64encode(stdin_bytes).decode("ascii")
        tmp_b64 = f"/tmp/op_up_{int(time.time()*1000)}.b64"
        rc, out = _pty_run_ssh(ssh_cmd[:-1] + [f"rm -f {tmp_b64}"], password, timeout=20)
        if rc != 0:
            return rc, strip_ansi(out)
        chunk_sz = 24000
        for i in range(0, len(b64), chunk_sz):
            part = b64[i:i + chunk_sz]
            rc, out = _pty_run_ssh(ssh_cmd[:-1] + [f"printf '%s' '{part}' >> {tmp_b64}"], password, timeout=30)
            if rc != 0:
                return rc, strip_ansi(out)
        wrapped = f"base64 -d {tmp_b64} | ( {command} ); RC=$?; rm -f {tmp_b64}; exit $RC"
        rc, out = _pty_run_ssh(ssh_cmd[:-1] + [wrapped], password, timeout=timeout)
        return rc, strip_ansi(out)

    try:
        p = subprocess.run(ssh_cmd, input=stdin_bytes, capture_output=True, timeout=timeout)
        out = (p.stdout + p.stderr).decode("utf-8", errors="ignore")
        return p.returncode, strip_ansi(out)
    except Exception as e:
        return 1, str(e)


def upload_file(srv, local_path, remote_path, mode="0755"):
    if is_local_target(srv):
        os.makedirs(os.path.dirname(remote_path), exist_ok=True)
        shutil.copyfile(local_path, remote_path)
        os.chmod(remote_path, int(mode, 8))
        return 0, "Copied locally"
    with open(local_path, "rb") as f:
        data = f.read()
    cmd = f"mkdir -p {shlex.quote(os.path.dirname(remote_path))} && cat > {shlex.quote(remote_path)} && chmod {mode} {shlex.quote(remote_path)}"
    return run_remote(srv, cmd, timeout=120, stdin_bytes=data)


def download_bytes(srv, remote_path, timeout=120):
    if is_local_target(srv):
        with open(remote_path, "rb") as f:
            return 0, f.read()
    rc, out = run_remote(srv, f"base64 -w0 {shlex.quote(remote_path)}", timeout=timeout)
    if rc != 0:
        return rc, b""
    b64 = re.sub(r"[^A-Za-z0-9+/=]", "", out)
    try:
        return 0, base64.b64decode(b64)
    except Exception:
        return 1, b""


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
        mux_on = True
        try:
            mux_on = "transport.tcpMux = false" not in open(frp_path, "r", encoding="utf-8", errors="ignore").read()
        except OSError:
            pass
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
        f_ir = ex.submit(run_remote, iran, PROBE_SH, 25)
        f_kh = ex.submit(run_remote, kharej, PROBE_SH, 25)
        rc_ir, out_ir = f_ir.result()
        rc_kh, out_kh = f_kh.result()

    if rc_ir != 0:
        return {"ok": False, "error": f"Iran SSH connection failed: {out_ir.strip()[:280]}"}
    if rc_kh != 0:
        return {"ok": False, "error": f"Kharej SSH connection failed: {out_kh.strip()[:280]}"}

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
    _, out_net = run_remote(kharej, net_probe_cmd, timeout=25)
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
        best_transport = "wss"
        best_cert = "le" if (domain and domain_matches_iran and p80_ok) else "self"
        reason_en = f"Clean low-latency route ({eff_ping} ms, {loss_pct:.0f}% loss): WSS with tcpMux=false & low parallel sockets delivers HTTPS-like stealth with zero HoL blocking."
        reason_fa = f"مسیر تمیز و کم‌پینگ ({eff_ping}ms، پکت‌لاس {loss_pct:.0f}%): حالت WSS با tcpMux=false و سوکت موازی کم، هم شبیه HTTPS است و هم فریز دسته‌جمعی ندارد."
    else:
        best_transport = "wss"
        best_cert = "le" if (domain and domain_matches_iran and p80_ok) else "self"
        reason_en = "WSS (WebSocket+TLS, tcpMux=false) selected for highest Iran ISP compatibility, BBR+FQ tuning, and zero Head-of-Line blocking."
        reason_fa = "حالت WSS (با tcpMux=false و بهینه‌سازی BBR+FQ) به‌عنوان پایدارترین و سازگارترین روش برای اینترنت ایران انتخاب شد."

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
            "sni": domain if (domain and domain_matches_iran) else "www.speedtest.net",
            "reasonEn": reason_en,
            "reasonFa": reason_fa,
        },
        "detectedPorts": sorted(detected_ports),
    }


def job_write(status, step, pct, message, extra=None):
    cur = load_json(JOB_FILE, {})
    cur.update({
        "status": status,
        "step": step,
        "percent": pct,
        "message": message,
        "updatedAt": int(time.time()),
    })
    if extra:
        cur.update(extra)
    save_json(JOB_FILE, cur)


def job_log(line):
    ensure_state_dir()
    ts = time.strftime("%H:%M:%S")
    with open(JOB_LOG, "a", encoding="utf-8") as f:
        f.write(f"[{ts}] {line}\n")


def ensure_frp_on_both(iran, kharej, ir_arch_raw, kh_arch_raw):
    def map_arch(a):
        if a == "x86_64":
            return "amd64"
        if a in ("aarch64", "arm64"):
            return "arm64"
        return "amd64"

    ir_arch = map_arch(ir_arch_raw)
    kh_arch = map_arch(kh_arch_raw)

    rc_ir_chk, _ = run_remote(iran, f'[ -x /usr/local/bin/frps ] && /usr/local/bin/frps --version 2>/dev/null | grep -q "{FRP_VER}"', timeout=15)
    if rc_ir_chk == 0:
        job_log(f"OK: Iran already has FRP v{FRP_VER} installed.")
        return True

    job_log(f"Staging FRP v{FRP_VER} ({ir_arch}) via Kharej fast relay to guarantee Iran install...")
    url = f"https://github.com/fatedier/frp/releases/download/v{FRP_VER}/frp_{FRP_VER}_linux_{ir_arch}.tar.gz"
    dl_cmd = f"curl -fL --retry 2 --connect-timeout 15 --max-time 90 -o /tmp/overtun_relay_frp.tar.gz {shlex.quote(url)} && tar tzf /tmp/overtun_relay_frp.tar.gz >/dev/null 2>&1"
    rc_dl, out_dl = run_remote(kharej, dl_cmd, timeout=110)
    if rc_dl != 0:
        job_log(f"WARN: Kharej relay download skipped ({out_dl.strip()[:120]}); over-tun.sh will use mirrors.")
        return False

    rc_bytes, frp_bytes = download_bytes(kharej, "/tmp/overtun_relay_frp.tar.gz", timeout=120)
    run_remote(kharej, "rm -f /tmp/overtun_relay_frp.tar.gz", timeout=15)
    if rc_bytes != 0 or len(frp_bytes) < 500000:
        job_log("WARN: Could not read relay tarball from Kharej; over-tun.sh will use mirrors.")
        return False

    with tempfile.NamedTemporaryFile(delete=False) as tf:
        tf.write(frp_bytes)
        local_tmp = tf.name
    try:
        rc_up, out_up = upload_file(iran, local_tmp, "/root/frp.tar.gz", mode="0644")
        if rc_up == 0:
            job_log(f"OK: Relayed FRP v{FRP_VER} ({len(frp_bytes)//1024} KB) to Iran /root/frp.tar.gz!")
        else:
            job_log(f"WARN: Upload to Iran failed ({out_up.strip()[:120]}); falling back to mirrors.")
        if ir_arch == kh_arch:
            upload_file(kharej, local_tmp, "/root/frp.tar.gz", mode="0644")
    finally:
        try:
            os.unlink(local_tmp)
        except OSError:
            pass
    return True


def run_deploy_worker(job_payload_path):
    try:
        payload = load_json(job_payload_path, {})
    finally:
        try:
            os.unlink(job_payload_path)
        except OSError:
            pass

    iran = payload.get("iran") or {}
    kharej = payload.get("kharej") or {}
    tun_name = re.sub(r"[^A-Za-z0-9._-]", "", str(payload.get("name", "") or "overtun1"))[:24] or "overtun1"
    want_tr = str(payload.get("transport", "auto") or "auto").strip().lower()
    want_port = str(payload.get("tport", "auto") or "auto").strip().lower()
    want_mode = str(payload.get("mode", "auto") or "auto").strip().lower()
    ports_csv = re.sub(r"[^0-9,]", "", str(payload.get("ports", "") or "")).strip(",")
    udp_flag = "y" if payload.get("udp") else "n"
    domain = str(payload.get("domain", "") or "").strip()
    decoy = str(payload.get("decoy", "") or "").strip()
    raw_cipher = str(payload.get("rawcipher", "none") or "none").strip().lower()
    if raw_cipher not in ("none", "xor", "aes128cbc"):
        raw_cipher = "none"
    raw_auth = str(payload.get("rawauth", "crc32") or "crc32").strip().lower()
    if raw_auth not in ("crc32", "md5", "hmac_sha1", "none"):
        raw_auth = "crc32"
    auto_shield = bool(payload.get("autoShield", True))
    auto_iplock = bool(payload.get("autoIpLock", True))

    try:
        if not ports_csv:
            detected = [str(x["port"]) for x in get_panel_inbound_ports()]
            ports_csv = ",".join(detected[:12]) if detected else "2053,8443"

        job_write("running", "benchmark", 12, "Probing Iran & Kharej servers and running latency benchmark...")
        job_log("=== Over-Tun v6.0 Spoof Pro Auto-Deploy Started ===")
        bm = run_benchmark({"iran": iran, "kharej": kharej, "domain": domain})
        if not bm.get("ok"):
            job_log("ERROR: " + bm.get("error", "Benchmark failed"))
            job_write("error", "benchmark", 100, bm.get("error", "Benchmark failed"))
            return

        rec = bm["recommendation"]
        iran_ip = bm["iranIp"]
        kharej_ip = bm["kharejIp"]
        if iran_ip and kharej_ip and iran_ip == kharej_ip:
            job_log(f"ERROR: Iran IP and Kharej IP cannot be identical ({iran_ip}).")
            job_write("error", "validate", 100, "Iran IP and Kharej IP are identical")
            return

        if want_tr == "auto":
            transport = rec["transport"]
        elif want_tr == "spoof-auto":
            transport = "faketcp"
        else:
            transport = want_tr
        is_spoof_raw = transport in ("faketcp", "icmp", "udp")
        raw_fwd_set = {p for p in ports_csv.split(",") if p.isdigit()}
        if want_port in ("auto", "", "0"):
            cand_ports = [str(p) for p in bm["iranSpec"].get("freePorts", [])] + ["8443", "2053", "2083", "2096", "9443", "10443"]
            non_colliding = [p for p in cand_ports if p not in raw_fwd_set]
            tport = non_colliding[0] if non_colliding else str(rec["tport"])
        else:
            tport = want_port
        mode = rec["mode"] if want_mode == "auto" else want_mode
        certmode = "le" if (transport == "stealth" or (domain and bm["network"]["domainMatchesIran"])) else "self"
        sni = domain if (domain and certmode == "le") else (domain or "www.speedtest.net")

        fwd_list = [p for p in ports_csv.split(",") if p.isdigit() and p != tport]
        if not fwd_list:
            job_log(f"ERROR: Forwarded ports list is empty or collides with tunnel port {tport}.")
            job_write("error", "validate", 100, f"Forwarded port cannot equal tunnel port {tport}")
            return
        ports_csv = ",".join(dict.fromkeys(fwd_list))

        job_log(f"OK: Iran={iran_ip} ({bm['iranSpec']['cores']}c/{bm['iranSpec']['ramMb']}MB) <-> Kharej={kharej_ip} ({bm['kharejSpec']['cores']}c/{bm['kharejSpec']['ramMb']}MB)")
        job_log(f"OK: Route Ping={bm['network']['pingAvgMs']}ms | Loss={bm['network']['packetLossPct']}% | Selected: {transport.upper()} :{tport} ({mode}, cert={certmode})")

        job_write("running", "upload", 28, "Installing Over-Tun v6.0 Spoof Pro engine on Iran & Kharej servers...")
        script_path = find_overtun_script()
        if not script_path:
            job_log("ERROR: over-tun.sh not found on panel server.")
            job_write("error", "upload", 100, "over-tun.sh missing")
            return

        for label, srv in (("Iran", iran), ("Kharej", kharej)):
            rc, out = upload_file(srv, script_path, "/usr/local/bin/over-tun", mode="0755")
            if rc != 0:
                job_log(f"ERROR: Failed to upload over-tun to {label}: {out[:200]}")
                job_write("error", "upload", 100, f"Upload to {label} failed")
                return
            run_remote(srv, "ln -sf /usr/local/bin/over-tun /usr/local/bin/overtun && ln -sf /usr/local/bin/over-tun /usr/local/bin/Over-Tun", timeout=15)
            job_log(f"OK: Over-Tun v6.0 engine installed on {label}.")

        job_write("running", "frp", 44, "Ensuring FRP v0.63.0 binary on both servers...")
        ensure_frp_on_both(iran, kharej, bm["iranSpec"]["arch"], bm["kharejSpec"]["arch"])

        job_write("running", "iran", 60, f"Configuring Iran server ({transport.upper()} :{tport})...")
        _, out_ls = run_remote(iran, "/usr/local/bin/over-tun list 2>/dev/null || true", timeout=15)
        existing_names = {l.split("|")[1] for l in out_ls.splitlines() if "|" in l}
        if tun_name in existing_names:
            tun_name = f"{tun_name[:18]}-{int(time.time()) % 1000}"

        if is_spoof_raw:
            # Pre-sync udp2raw via Kharej (unrestricted internet) if Iran doesn't have it yet
            job_log(f"Preparing udp2raw ({transport.upper()} raw engine) on Iran & Kharej...")
            kh_dl_u2r = (
                "if [ ! -x /usr/local/bin/udp2raw ]; then "
                "rm -rf /tmp/u2r_kh && mkdir -p /tmp/u2r_kh && "
                "curl -4 -fL --connect-timeout 12 --max-time 60 -o /tmp/u2r_kh/u.tar.gz "
                "https://github.com/wangyu-/udp2raw/releases/download/20230206.0/udp2raw_binaries.tar.gz && "
                "tar xzf /tmp/u2r_kh/u.tar.gz -C /tmp/u2r_kh && "
                "B=$(find /tmp/u2r_kh -maxdepth 2 -type f -name 'udp2raw_amd64' | head -1) && "
                '[ -n "$B" ] && install -m 755 "$B" /usr/local/bin/udp2raw && rm -rf /tmp/u2r_kh; fi'
            )
            run_remote(kharej, kh_dl_u2r, timeout=90)
            if os.path.isfile("/usr/local/bin/udp2raw") and bm["iranSpec"].get("arch") == bm["kharejSpec"].get("arch"):
                rc_chk_u, out_chk_u = run_remote(iran, "[ -x /usr/local/bin/udp2raw ] && echo YES || echo NO", timeout=10)
                if "NO" in out_chk_u:
                    upload_file(iran, "/usr/local/bin/udp2raw", "/usr/local/bin/udp2raw", mode="0755")
            ir_setup_cmd = " ".join([
                "/usr/local/bin/over-tun", "-t", "new", "setup-spoof-iran",
                shlex.quote(transport),
                shlex.quote(tport),
                shlex.quote(ports_csv),
                shlex.quote(udp_flag),
                shlex.quote(mode),
                shlex.quote(tun_name),
                shlex.quote(raw_cipher),
                shlex.quote(raw_auth),
                shlex.quote(""),
            ])
        else:
            ir_setup_cmd = " ".join([
                "/usr/local/bin/over-tun", "-t", "new", "setup-iran",
                shlex.quote(transport),
                shlex.quote(tport),
                shlex.quote(sni),
                shlex.quote(ports_csv),
                shlex.quote(udp_flag),
                shlex.quote(mode),
                shlex.quote(tun_name),
                shlex.quote(certmode),
                shlex.quote(decoy),
            ])
        rc_ir_set, out_ir_set = run_remote(iran, ir_setup_cmd, timeout=240)
        for ln in out_ir_set.splitlines()[-25:]:
            if ln.strip():
                job_log("[IRAN] " + ln.strip())
        if rc_ir_set != 0 or "ERROR:" in out_ir_set:
            job_write("error", "iran", 100, "Iran tunnel setup failed — see log")
            return

        _, out_ls2 = run_remote(iran, "/usr/local/bin/over-tun list", timeout=15)
        ir_tid = "main"
        for ln in out_ls2.splitlines():
            parts = ln.split("|")
            if len(parts) >= 2 and parts[1] == tun_name:
                ir_tid = parts[0]
                break

        rc_code, code_raw = run_remote(iran, f"/usr/local/bin/over-tun -t {shlex.quote(ir_tid)} code", timeout=15)
        conn_code = re.sub(r"\s+", "", code_raw or "")
        if rc_code != 0 or len(conn_code) < 30:
            job_log("ERROR: Could not retrieve connection code from Iran server.")
            job_write("error", "iran", 100, "Failed to retrieve connection code")
            return
        job_log(f"OK: Iran tunnel '{tun_name}' ({ir_tid}) active! Retrieved V=5 connection code.")

        job_write("running", "kharej", 80, f"Connecting Kharej server to {iran_ip}:{tport}...")
        kh_setup_cmd = " ".join([
            "/usr/local/bin/over-tun", "-t", "new", "setup-kharej",
            shlex.quote(iran_ip),
            shlex.quote(conn_code),
            shlex.quote(mode),
            shlex.quote(tun_name),
        ])
        rc_kh_set, out_kh_set = run_remote(kharej, kh_setup_cmd, timeout=240)
        for ln in out_kh_set.splitlines()[-25:]:
            if ln.strip():
                job_log("[KHAREJ] " + ln.strip())
        if rc_kh_set != 0 or "ERROR:" in out_kh_set:
            job_write("error", "kharej", 100, "Kharej tunnel setup failed — see log")
            return

        _, out_kls = run_remote(kharej, "/usr/local/bin/over-tun list", timeout=15)
        kh_tid = "main"
        for ln in out_kls.splitlines():
            parts = ln.split("|")
            if len(parts) >= 2 and parts[1] == tun_name:
                kh_tid = parts[0]
                break

        # v6.0 Post-Deploy Hardening: DPI Spoof Shield on Kharej + Kernel Anti-DDoS IP Lock on Iran
        if auto_shield and not is_spoof_raw and transport in ("wss", "tls", "stealth"):
            job_write("running", "hardening", 90, "Enabling DPI Spoof Shield (NFQUEUE) on Kharej...")
            rc_sp, out_sp = run_remote(kharej, "/usr/local/bin/over-tun spoof on combo www.aparat.com 4 1 auto", timeout=30)
            job_log("[KHAREJ-SPOOF] " + (out_sp.strip() or ("OK" if rc_sp == 0 else "skipped")))
        if auto_iplock and kharej_ip:
            job_write("running", "iplock", 95, f"Applying Kernel Anti-DDoS IP Lock on Iran ({kharej_ip})...")
            rc_lk, out_lk = run_remote(iran, f"/usr/local/bin/over-tun -t {shlex.quote(ir_tid)} iplock set {shlex.quote(kharej_ip)}", timeout=20)
            job_log("[IRAN-IPLOCK] " + (out_lk.strip() or ("OK" if rc_lk == 0 else "skipped")))

        links = load_json(LINKS_FILE, [])
        link_rec = {
            "id": f"ot_{int(time.time())}",
            "name": tun_name,
            "iranIp": iran_ip,
            "iranPort": int(iran.get("port", 22) or 22),
            "iranUser": str(iran.get("user", "root") or "root"),
            "iranLocal": is_local_target(iran),
            "iranTid": ir_tid,
            "kharejIp": kharej_ip,
            "kharejPort": int(kharej.get("port", 22) or 22),
            "kharejUser": str(kharej.get("user", "root") or "root"),
            "kharejLocal": is_local_target(kharej),
            "kharejTid": kh_tid,
            "transport": transport,
            "tport": int(tport),
            "ports": ports_csv,
            "mode": mode,
            "certmode": certmode,
            "sni": sni,
            "pingMs": bm["network"]["pingAvgMs"],
            "lossPct": bm["network"]["packetLossPct"],
            "createdAt": int(time.time()),
            "status": "connected",
        }
        links = [x for x in links if x.get("name") != tun_name]
        links.insert(0, link_rec)
        save_json(LINKS_FILE, links)

        job_log(f"=== SUCCESS: Tunnel '{tun_name}' ({transport.upper()} :{tport} | ports: {ports_csv}) is LIVE & CONNECTED! ===")
        job_write("done", "complete", 100, f"Tunnel '{tun_name}' connected successfully!", {"result": link_rec})
    except Exception as exc:
        job_log(f"ERROR: Unexpected exception: {exc}")
        job_write("error", "exception", 100, str(exc))


def start_deploy_job(payload):
    cur = load_json(JOB_FILE, {})
    if cur.get("status") == "running" and time.time() - cur.get("updatedAt", 0) < 300:
        return {"ok": False, "error": "Another Over-Tun deployment is already running."}

    ensure_state_dir()
    open(JOB_LOG, "w", encoding="utf-8").write("")
    save_json(JOB_FILE, {
        "status": "running",
        "step": "init",
        "percent": 5,
        "message": "Starting Over-Tun Smart Deployer...",
        "startedAt": int(time.time()),
        "updatedAt": int(time.time()),
    })

    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(payload, tf)
        pfile = tf.name
    os.chmod(pfile, 0o600)

    subprocess.Popen(
        [sys.executable, os.path.abspath(__file__), "deploy-worker", pfile],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    return {"ok": True, "message": "Deployment started"}


def get_job_state():
    j = load_json(JOB_FILE, {"status": "idle", "percent": 0, "message": ""})
    try:
        log_txt = open(JOB_LOG, "r", encoding="utf-8", errors="ignore").read()[-25000:]
    except OSError:
        log_txt = ""
    j["log"] = log_txt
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
    local_ips = sorted(ip for ip in get_local_ips() if ip not in ("127.0.0.1", "localhost", "::1") and ":" not in ip)
    return {
        "ok": True,
        "version": detect_overtun_version(),
        "serverIp": local_ips[0] if local_ips else "",
        "links": links,
        "localTunnels": local_tuns,
        "panelPorts": panel_ports,
        "spoof": get_spoof_state(),
        "job": get_job_state(),
    }


def handle_action(payload):
    act = str(payload.get("action", "")).strip().lower()
    link_id = str(payload.get("id", "")).strip()
    local_tid = str(payload.get("tid", "")).strip()
    target_side = str(payload.get("side", "both")).strip().lower()
    method_val = str(payload.get("method", "wss")).strip().lower()
    iran_pass = str(payload.get("iranPass", "") or "")
    kharej_pass = str(payload.get("kharejPass", "") or "")

    # Global v6.0 DPI Spoof Shield & Diagnostics actions (local or remote target)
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
            "switch-method": f"/usr/local/bin/over-tun -t {local_tid} method {shlex.quote(method_val)}",
            "logs": f"journalctl -u {'overtun' if local_tid == 'main' else 'overtun-' + local_tid} -n 60 --no-pager",
            "raw-logs": f"journalctl -u {raw_svc} -n 60 --no-pager",
        }
        if act not in cmd_map:
            return {"ok": False, "output": "Unknown action"}
        rc, out = run_remote({"isLocal": True}, cmd_map[act], timeout=45)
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
