#!/usr/bin/env python3
import concurrent.futures
import importlib.util
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

DB_DIR = os.environ.get("OP_DB_FOLDER", "/etc/over-panel")
PANEL_DB = os.path.join(DB_DIR, "over-panel.db")
CONF_FILE = os.path.join(DB_DIR, "smart_autoupdate.json")
FEED_CACHE = os.path.join(DB_DIR, "smart_feed_cache.json")
STATE_FILE = os.path.join(DB_DIR, "smart_engine_state.json")
ROLLBACK_FILE = os.path.join(DB_DIR, "smart_rollback_last.json")
LOG_FILE = "/var/log/overpanel-smart-engine.log"


def log(msg):
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def load_direct_module():
    spec = importlib.util.spec_from_file_location("ovd", "/usr/local/over-panel/overpanel-direct.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_json(path, default):
    try:
        if os.path.isfile(path):
            d = json.load(open(path, encoding="utf-8"))
            if isinstance(d, dict):
                return d
    except Exception:
        pass
    return dict(default)


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def parse_ver(v):
    nums = re.findall(r"\d+", str(v or ""))
    return tuple(int(x) for x in nums[:4]) if nums else (0,)


def get_xray_version(xray_bin):
    try:
        out = subprocess.check_output([xray_bin, "version"], text=True, timeout=5, stderr=subprocess.STDOUT)
        m = re.search(r"Xray\s+([0-9]+\.[0-9]+\.[0-9]+)", out)
        return m.group(1) if m else ""
    except Exception:
        return ""


def verify_port_alive(port, timeout_sec=6.0):
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", int(port)), timeout=1.0):
                return True
        except Exception:
            time.sleep(0.5)
    return False


def sync_remote_feed(conf, state, ovd):
    feed_url = str(conf.get("feedUrl") or "").strip()
    if not feed_url:
        return False
    interval = max(1, int(conf.get("feedCheckHours") or 6)) * 3600
    now = int(time.time())
    if (now - int(state.get("lastFeedCheck") or 0)) < interval:
        return False
    state["lastFeedCheck"] = now
    try:
        req = urllib.request.Request(feed_url, headers={"User-Agent": "OverPanel-SmartEngine/1.0"})
        with urllib.request.urlopen(req, timeout=12) as resp:
            raw = resp.read().decode("utf-8")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("Feed root must be JSON object")

        valid_profiles = []
        for ep in data.get("extraProfiles") or []:
            if not isinstance(ep, dict) or not ep.get("id"):
                continue
            # Canary validate any VLESS Reality profile before accepting it into cache
            if ep.get("protocol") == "vless" and ep.get("security") == "reality":
                old_cache = load_json(FEED_CACHE, {})
                save_json(FEED_CACHE, {"version": data.get("version", ""), "sniPool": data.get("sniPool") or [], "extraProfiles": [ep]})
                stream_obj, flow, _, err = ovd.make_stream_for_profile(ep["id"], "www.microsoft.com", [])
                if err:
                    save_json(FEED_CACHE, old_cache)
                    log(f"Feed profile rejected ({ep['id']}): {err}")
                    continue
                test_inb = {
                    "port": 49123,
                    "protocol": "vless",
                    "settings": json.dumps({"clients": [{"id": "11111111-1111-1111-1111-111111111111", "flow": flow}], "decryption": "none"}),
                    "streamSettings": json.dumps(stream_obj),
                    "sniffing": json.dumps({"enabled": True, "destOverride": ["http", "tls"]}),
                }
                ok, verr = ovd.validate_inbound_with_xray(test_inb)
                if not ok:
                    save_json(FEED_CACHE, old_cache)
                    log(f"Feed profile failed Xray canary ({ep['id']}): {verr}")
                    continue
            valid_profiles.append(ep)

        clean_feed = {
            "version": str(data.get("version") or now),
            "updatedAt": now,
            "sniPool": data.get("sniPool") if isinstance(data.get("sniPool"), list) else [],
            "extraProfiles": valid_profiles,
        }
        save_json(FEED_CACHE, clean_feed)
        state["feedVersion"] = clean_feed["version"]
        log(f"Smart Feed updated: version={clean_feed['version']} profiles={len(valid_profiles)} snis={len(clean_feed['sniPool'])}")
        return True
    except Exception as exc:
        log(f"Smart Feed check skipped/error: {exc}")
        return False


def check_xray_autoupdate(conf, state, ovd):
    if not conf.get("autoUpdateXray"):
        return False
    interval = max(1, int(conf.get("xrayCheckDays") or 7)) * 86400
    now = int(time.time())
    if (now - int(state.get("lastXrayCheck") or 0)) < interval:
        return False
    state["lastXrayCheck"] = now

    xray_bin = ovd.find_xray_bin()
    if not xray_bin or not os.path.isfile(xray_bin):
        return False
    cur_ver = get_xray_version(xray_bin)
    state["xrayVersion"] = cur_ver
    try:
        req = urllib.request.Request(
            "https://api.github.com/repos/XTLS/Xray-core/releases/latest",
            headers={"User-Agent": "OverPanel-SmartEngine/1.0", "Accept": "application/vnd.github+json"},
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            rel = json.loads(resp.read().decode("utf-8"))
        latest_tag = str(rel.get("tag_name") or "").lstrip("v")
        if not latest_tag or parse_ver(latest_tag) <= parse_ver(cur_ver):
            log(f"Xray up-to-date: current={cur_ver} latest={latest_tag or cur_ver}")
            return False

        asset = next((a for a in (rel.get("assets") or []) if a.get("name") == "Xray-linux-64.zip"), None)
        if not asset or not asset.get("browser_download_url"):
            return False

        log(f"New Xray release detected ({cur_ver} -> {latest_tag}); downloading & canary testing...")
        with tempfile.TemporaryDirectory(prefix="ov_xray_") as td:
            zpath = os.path.join(td, "xray.zip")
            urllib.request.urlretrieve(asset["browser_download_url"], zpath)
            with zipfile.ZipFile(zpath, "r") as zf:
                zf.extract("xray", td)
            new_bin = os.path.join(td, "xray")
            os.chmod(new_bin, 0o755)
            chk_ver = get_xray_version(new_bin)
            if not chk_ver:
                raise RuntimeError("Downloaded xray binary failed version check")

            bak_bin = xray_bin + ".bak_smart"
            shutil.copy2(xray_bin, bak_bin)
            shutil.copy2(new_bin, xray_bin + ".new")
            os.replace(xray_bin + ".new", xray_bin)
            ovd.reload_panel_xray()
            time.sleep(3)

            panel_ok = ovd.sh(["systemctl", "is-active", "over-panel"], 3) == "active"
            if not panel_ok:
                shutil.copy2(bak_bin, xray_bin)
                ovd.reload_panel_xray()
                raise RuntimeError("over-panel unhealthy after Xray update; rolled back!")

            state["xrayVersion"] = chk_ver
            state["lastXrayUpdate"] = now
            log(f"Xray successfully auto-updated: {cur_ver} -> {chk_ver}")
            return True
    except Exception as exc:
        log(f"Xray auto-update skipped/rolled back: {exc}")
        return False


def tune_sockopt_in_place(ovd, row):
    try:
        stream = json.loads(row["stream_settings"] or "{}")
    except Exception:
        return False
    if not isinstance(stream, dict) or stream.get("network") not in ("tcp", "xhttp", "grpc", "httpupgrade", "ws"):
        return False
    bbr_on = (ovd.sh(["sysctl", "-n", "net.ipv4.tcp_congestion_control"], 2) == "bbr")
    desired = {
        "tcpFastOpen": False,
        "tcpKeepAliveIdle": 45,
        "tcpKeepAliveInterval": 15,
        "tcpUserTimeout": 10000,
        "tcpNoDelay": True,
    }
    if bbr_on:
        desired["tcpCongestion"] = "bbr"

    changed = False
    cur_so = stream.get("sockopt") if isinstance(stream.get("sockopt"), dict) else {}
    for k, v in desired.items():
        if cur_so.get(k) != v:
            cur_so[k] = v
            changed = True
    if changed:
        stream["sockopt"] = cur_so

    if stream.get("security") == "reality" and isinstance(stream.get("realitySettings"), dict):
        rs = stream["realitySettings"]
        if rs.get("maxTimeDiff") != 60000:
            rs["maxTimeDiff"] = 60000
            rs.pop("maxTimediff", None)
            changed = True

    if not changed:
        return False

    candidate = {
        "port": int(row["port"]),
        "protocol": row["protocol"],
        "settings": row["settings"],
        "streamSettings": json.dumps(stream, ensure_ascii=False),
        "sniffing": row["sniffing"],
    }
    ok, err = ovd.validate_inbound_with_xray(candidate)
    if not ok:
        log(f"Sockopt in-place canary rejected for inbound #{row['id']}: {err}")
        return False

    con = sqlite3.connect(PANEL_DB, timeout=15)
    try:
        con.execute("UPDATE inbounds SET stream_settings = ? WHERE id = ?", (candidate["streamSettings"], int(row["id"])))
        con.commit()
    finally:
        con.close()
    ovd.reload_panel_xray()
    if not verify_port_alive(int(row["port"]), 5.0):
        con = sqlite3.connect(PANEL_DB, timeout=15)
        try:
            con.execute("UPDATE inbounds SET stream_settings = ? WHERE id = ?", (row["stream_settings"], int(row["id"])))
            con.commit()
        finally:
            con.close()
        ovd.reload_panel_xray()
        log(f"Sockopt in-place failed live port check on #{row['id']}; rolled back!")
        return False

    log(f"Applied zero-disruption sockopt+BBR tuning to inbound #{row['id']} (port {row['port']})")
    return True


def safe_swap_inbound(ovd, row, item, target_prof_id, target_sni, reason, watch_data):
    iid = int(row["id"])
    port = int(row["port"])
    old_settings_str = row["settings"] or "{}"
    old_stream_str = row["stream_settings"] or "{}"
    cur_settings = json.loads(old_settings_str)
    cur_stream = json.loads(old_stream_str)
    existing_ext = cur_stream.get("externalProxy") if isinstance(cur_stream.get("externalProxy"), list) else []

    new_stream, new_flow, smeta, err = ovd.make_stream_for_profile(target_prof_id, target_sni, existing_ext)
    if err:
        log(f"Canary build error for #{iid} -> {target_prof_id}: {err}")
        return False

    new_settings = json.loads(old_settings_str)
    clients = new_settings.get("clients") if isinstance(new_settings.get("clients"), list) else []
    for cl in clients:
        if isinstance(cl, dict):
            cl["flow"] = new_flow
    new_settings["clients"] = clients

    new_settings_str = json.dumps(new_settings, ensure_ascii=False)
    new_stream_str = json.dumps(new_stream, ensure_ascii=False)

    # Step 1: Canary Xray validation before touching DB
    candidate = {
        "port": port,
        "protocol": row["protocol"],
        "settings": new_settings_str,
        "streamSettings": new_stream_str,
        "sniffing": row["sniffing"],
    }
    ok, verr = ovd.validate_inbound_with_xray(candidate)
    if not ok:
        log(f"Canary Xray validation FAILED for #{iid} -> {target_prof_id}: {verr}")
        return False

    # Step 2: Save rollback snapshot & update DB
    save_json(ROLLBACK_FILE, {
        "time": int(time.time()),
        "inboundId": iid,
        "port": port,
        "oldSettings": old_settings_str,
        "oldStream": old_stream_str,
    })

    con = sqlite3.connect(PANEL_DB, timeout=15)
    try:
        con.execute(
            "UPDATE inbounds SET settings = ?, stream_settings = ?, enable = 1 WHERE id = ?",
            (new_settings_str, new_stream_str, iid),
        )
        con.commit()
    finally:
        con.close()

    # Step 3: Reload Xray & verify port is genuinely alive
    ovd.reload_panel_xray()
    if not verify_port_alive(port, 6.0):
        log(f"LIVE CHECK FAILED on port {port} after swap to {target_prof_id}; ROLLING BACK!")
        con = sqlite3.connect(PANEL_DB, timeout=15)
        try:
            con.execute(
                "UPDATE inbounds SET settings = ?, stream_settings = ? WHERE id = ?",
                (old_settings_str, old_stream_str, iid),
            )
            con.commit()
        finally:
            con.close()
        ovd.reload_panel_xray()
        return False

    now_ts = int(time.time())
    old_prof = item.get("profileId") or "unknown"
    old_sni = item.get("sni") or "—"
    item["profileId"] = target_prof_id
    item["sni"] = target_sni
    item["failCount"] = 0
    item["status"] = "healed"
    item["lastCheck"] = now_ts
    item["lastFailoverAt"] = now_ts
    watch_data.setdefault("history", []).insert(0, {
        "time": now_ts,
        "inboundId": iid,
        "remark": str(row["remark"] or f"#{iid}"),
        "tier": item.get("tier") or "all-isps",
        "fromProfile": old_prof,
        "toProfile": target_prof_id,
        "fromSni": old_sni,
        "toSni": target_sni,
        "clientsPreserved": len(clients),
        "reason": reason,
    })
    watch_data["history"] = watch_data["history"][:60]
    ovd.save_watch(watch_data)
    log(f"SUCCESS swap #{iid} (port {port}): {old_prof}({old_sni}) -> {target_prof_id}({target_sni}) | clients={len(clients)} | {reason}")
    return True


def run_cycle(force=False):
    conf = load_json(CONF_FILE, {"enabled": True})
    if not conf.get("enabled", True) and not force:
        return
    state = load_json(STATE_FILE, {})
    ovd = load_direct_module()

    sync_remote_feed(conf, state, ovd)
    check_xray_autoupdate(conf, state, ovd)

    if not os.path.isfile(PANEL_DB):
        save_json(STATE_FILE, state)
        return

    watch = ovd.load_watch()
    items = watch.get("items") or []
    if not items:
        state["lastRun"] = int(time.time())
        save_json(STATE_FILE, state)
        return

    scan = ovd.cmd_scan()
    vless_profiles = [
        p for p in scan.get("profiles") or []
        if p.get("protocol") == "vless" and p.get("security") == "reality" and not p.get("isWg")
    ]
    vless_profiles.sort(key=lambda x: x.get("score", 0), reverse=True)
    score_by_id = {p["id"]: int(p.get("score", 0)) for p in vless_profiles}
    good_snis = [s for s in (scan.get("sniResults") or []) if s.get("ok")]

    con = sqlite3.connect(PANEL_DB, timeout=10)
    con.row_factory = sqlite3.Row
    db_map = {int(r["id"]): r for r in con.execute("SELECT * FROM inbounds").fetchall()}
    con.close()

    now_ts = int(time.time())
    cooldown_sec = max(1, int(conf.get("upgradeCooldownHours") or 6)) * 3600
    min_gain = int(conf.get("minScoreGain") or 6)
    max_rtt = float(conf.get("maxAllowedRttMs") or 180)
    max_jitter = float(conf.get("maxAllowedJitterMs") or 45)
    fail_thr = max(1, int(conf.get("failThreshold") or 2))

    used_snis = set()
    used_profs = set()
    summary = []

    for it in items:
        iid = int(it.get("inboundId") or 0)
        row = db_map.get(iid)
        if not row or str(row["protocol"] or "").lower() != "vless" or not int(row["enable"] or 0):
            continue

        # 1) Zero-disruption sockopt tuning
        if conf.get("autoTuneSockoptInPlace", True):
            tune_sockopt_in_place(ovd, row)

        port = int(row["port"])
        cur_prof = str(it.get("profileId") or "vless-reality-xhttp")
        cur_sni = str(it.get("sni") or "www.microsoft.com")
        port_ok = verify_port_alive(port, 1.5)
        sni_probe = ovd.probe_sni((cur_sni, "current"))
        rtt = sni_probe.get("rttMs")
        jitter = sni_probe.get("jitterMs")
        sni_ok = bool(sni_probe.get("ok")) and (rtt is not None and rtt <= max_rtt) and (jitter is None or jitter <= max_jitter)

        it["lastCheck"] = now_ts
        it["lastRttMs"] = rtt
        it["lastJitterMs"] = jitter

        needs_failover = (not port_ok) or (not sni_ok)
        if needs_failover:
            it["failCount"] = int(it.get("failCount") or 0) + 1
            it["status"] = "degraded"
        else:
            it["failCount"] = 0
            it["status"] = "healthy"

        last_swap = int(it.get("lastFailoverAt") or 0)
        in_cooldown = (now_ts - last_swap) < cooldown_sec

        # Pick best distinct SNI & profile
        def pick_best_sni(exclude_sni=""):
            for s in good_snis:
                if s["sni"] != exclude_sni and s["sni"] not in used_snis:
                    return s["sni"]
            return good_snis[0]["sni"] if good_snis else "www.microsoft.com"

        swapped = False
        if it.get("autoHeal", True) and conf.get("autoFailoverOnIssue", True) and needs_failover and it["failCount"] >= fail_thr:
            alts = [p for p in vless_profiles if p["id"] != cur_prof] or vless_profiles
            target = alts[0]["id"] if alts else cur_prof
            new_sni = pick_best_sni(cur_sni)
            reason = f"Auto-Failover (port_ok={port_ok}, sni_ok={sni_ok}, rtt={rtt}ms, jitter={jitter}ms)"
            swapped = safe_swap_inbound(ovd, row, it, target, new_sni, reason, watch)

        elif it.get("autoHeal", True) and conf.get("autoUpgradeToBetterProtocol", True) and not in_cooldown and vless_profiles:
            cur_score = score_by_id.get(cur_prof, 80)
            best_cand = next((p for p in vless_profiles if p["id"] not in used_profs), vless_profiles[0])
            best_score = int(best_cand.get("score", 0))
            # Upgrade if strictly better score OR duplicate profile across watched inbounds when a high-scoring alternative exists
            is_dup_prof = (cur_prof in used_profs) and (best_cand["id"] != cur_prof) and (best_score >= cur_score - 2)
            if (best_cand["id"] != cur_prof and (best_score - cur_score) >= min_gain) or is_dup_prof:
                new_sni = pick_best_sni(cur_sni if is_dup_prof else "")
                reason = (
                    f"Smart Auto-Diversify (avoid duplicate {cur_prof} -> {best_cand['id']})"
                    if is_dup_prof
                    else f"Smart Auto-Upgrade ({cur_prof}:{cur_score} -> {best_cand['id']}:{best_score})"
                )
                swapped = safe_swap_inbound(ovd, row, it, best_cand["id"], new_sni, reason, watch)

        used_profs.add(it.get("profileId"))
        used_snis.add(it.get("sni"))
        summary.append({
            "inboundId": iid,
            "port": port,
            "profile": it.get("profileId"),
            "sni": it.get("sni"),
            "portOk": port_ok,
            "rttMs": rtt,
            "jitterMs": jitter,
            "status": it.get("status"),
            "swapped": swapped,
        })

    ovd.save_watch(watch)
    state["lastRun"] = now_ts
    state["xrayVersion"] = get_xray_version(ovd.find_xray_bin() or "")
    state["summary"] = summary
    save_json(STATE_FILE, state)


if __name__ == "__main__":
    force = "--force" in sys.argv or "--run" in sys.argv
    run_cycle(force=force)
