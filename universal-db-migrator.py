#!/usr/bin/env python3
"""
Over-Panel v16.2 — Universal Cross-Panel SQLite Backup Migrator
Supports restoring .db backups from:
  - Over-Panel
  - 3X-UI (v2.x & v3.x)
  - TX-UI (AghayeCoder)
  - X-UI (vaxilu / FranzKafkaYu)
  - Alireza x-ui (alireza0)
"""
import json
import os
import random
import shutil
import sqlite3
import string
import sys
import time


def rand_sub_id(n=16):
    chars = string.ascii_lowercase + string.digits
    return "".join(random.choice(chars) for _ in range(n))


def table_exists(cur, table):
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,))
    return cur.fetchone() is not None


def table_cols(cur, table):
    cur.execute(f"PRAGMA table_info({table})")
    return {row[1]: (row[2] or "").upper() for row in cur.fetchall()}


def ensure_table(cur, ddl):
    cur.execute(ddl)


def add_missing_cols(cur, table, col_defs):
    existing = table_cols(cur, table)
    for col, decl, default_val in col_defs:
        if col not in existing:
            cur.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
        # Eliminate NULLs so Go database/sql & GORM never panic on scan
        if default_val is not None:
            cur.execute(f"UPDATE {table} SET {col} = ? WHERE {col} IS NULL", (default_val,))


def detect_source_panel(cur):
    tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    inb_cols = table_cols(cur, "inbounds") if "inbounds" in tables else {}
    ct_cols = table_cols(cur, "client_traffics") if "client_traffics" in tables else {}
    settings_keys = set()
    if "settings" in tables:
        try:
            settings_keys = {r[0] for r in cur.execute("SELECT key FROM settings").fetchall() if r[0]}
        except Exception:
            pass

    if "client_traffics" not in tables:
        return "X-UI (Legacy)"
    if any(k.lower().startswith("alireza") for k in settings_keys) or "external_proxy" in inb_cols:
        return "Alireza x-ui"
    if any("tx" in k.lower() for k in settings_keys) or "externalTrafficInformEnable" in settings_keys:
        return "TX-UI"
    if "last_online" in ct_cols or "traffic_reset" in inb_cols:
        return "3X-UI / Over-Panel"
    return "3X-UI (v2.x) / Fork"


def normalize_foreign_db(db_path, make_backup=True):
    if not os.path.isfile(db_path):
        print(f"[UNIVERSAL-RESTORE] File not found: {db_path}")
        return False

    with open(db_path, "rb") as f:
        magic = f.read(16)
    if not magic.startswith(b"SQLite format 3\x00"):
        print(f"[UNIVERSAL-RESTORE] Not a SQLite3 database (skipping): {db_path}")
        return False

    if make_backup:
        bak = f"{db_path}.pre_migrate_{int(time.time())}.bak"
        shutil.copy2(db_path, bak)

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    source_panel = detect_source_panel(cur)
    print(f"[UNIVERSAL-RESTORE] Detected backup source: {source_panel}")

    # 1. Ensure core tables exist (critical when restoring legacy X-UI backups)
    ensure_table(cur, """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT DEFAULT 'admin',
            password TEXT DEFAULT 'admin'
        )
    """)
    ensure_table(cur, """
        CREATE TABLE IF NOT EXISTS settings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key TEXT,
            value TEXT
        )
    """)
    ensure_table(cur, """
        CREATE TABLE IF NOT EXISTS inbounds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER DEFAULT 1,
            up INTEGER DEFAULT 0,
            down INTEGER DEFAULT 0,
            total INTEGER DEFAULT 0,
            all_time INTEGER DEFAULT 0,
            remark TEXT DEFAULT '',
            enable INTEGER DEFAULT 1,
            expiry_time INTEGER DEFAULT 0,
            traffic_reset TEXT DEFAULT 'never',
            last_traffic_reset_time INTEGER DEFAULT 0,
            listen TEXT DEFAULT '',
            port INTEGER DEFAULT 0,
            protocol TEXT DEFAULT 'vless',
            settings TEXT DEFAULT '{}',
            stream_settings TEXT DEFAULT '{}',
            tag TEXT DEFAULT '',
            sniffing TEXT DEFAULT '{"enabled":true,"destOverride":["http","tls","quic","fakedns"]}',
            allocate TEXT DEFAULT '{"strategy":"always","refresh":5,"concurrency":3}'
        )
    """)
    ensure_table(cur, """
        CREATE TABLE IF NOT EXISTS client_traffics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            inbound_id INTEGER DEFAULT 0,
            enable INTEGER DEFAULT 1,
            email TEXT DEFAULT '',
            up INTEGER DEFAULT 0,
            down INTEGER DEFAULT 0,
            all_time INTEGER DEFAULT 0,
            expiry_time INTEGER DEFAULT 0,
            total INTEGER DEFAULT 0,
            reset INTEGER DEFAULT 0,
            last_online INTEGER DEFAULT 0
        )
    """)
    ensure_table(cur, """
        CREATE TABLE IF NOT EXISTS inbound_client_ips (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client_email TEXT DEFAULT '',
            ips TEXT DEFAULT '[]'
        )
    """)
    ensure_table(cur, """
        CREATE TABLE IF NOT EXISTS outbound_traffics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tag TEXT DEFAULT '',
            up INTEGER DEFAULT 0,
            down INTEGER DEFAULT 0,
            total INTEGER DEFAULT 0
        )
    """)

    # 2. Add missing columns & normalize NULLs across all tables
    default_sniffing = '{"enabled":true,"destOverride":["http","tls","quic","fakedns"]}'
    default_allocate = '{"strategy":"always","refresh":5,"concurrency":3}'

    add_missing_cols(cur, "inbounds", [
        ("user_id", "INTEGER DEFAULT 1", 1),
        ("up", "INTEGER DEFAULT 0", 0),
        ("down", "INTEGER DEFAULT 0", 0),
        ("total", "INTEGER DEFAULT 0", 0),
        ("all_time", "INTEGER DEFAULT 0", 0),
        ("remark", "TEXT DEFAULT ''", ""),
        ("enable", "INTEGER DEFAULT 1", 1),
        ("expiry_time", "INTEGER DEFAULT 0", 0),
        ("traffic_reset", "TEXT DEFAULT 'never'", "never"),
        ("last_traffic_reset_time", "INTEGER DEFAULT 0", 0),
        ("listen", "TEXT DEFAULT ''", ""),
        ("port", "INTEGER DEFAULT 0", 0),
        ("protocol", "TEXT DEFAULT 'vless'", "vless"),
        ("settings", "TEXT DEFAULT '{}'", "{}"),
        ("stream_settings", "TEXT DEFAULT '{}'", "{}"),
        ("tag", "TEXT DEFAULT ''", ""),
        ("sniffing", f"TEXT DEFAULT '{default_sniffing}'", default_sniffing),
        ("allocate", f"TEXT DEFAULT '{default_allocate}'", default_allocate),
    ])

    add_missing_cols(cur, "client_traffics", [
        ("inbound_id", "INTEGER DEFAULT 0", 0),
        ("enable", "INTEGER DEFAULT 1", 1),
        ("email", "TEXT DEFAULT ''", ""),
        ("up", "INTEGER DEFAULT 0", 0),
        ("down", "INTEGER DEFAULT 0", 0),
        ("all_time", "INTEGER DEFAULT 0", 0),
        ("expiry_time", "INTEGER DEFAULT 0", 0),
        ("total", "INTEGER DEFAULT 0", 0),
        ("reset", "INTEGER DEFAULT 0", 0),
        ("last_online", "INTEGER DEFAULT 0", 0),
    ])

    add_missing_cols(cur, "inbound_client_ips", [
        ("client_email", "TEXT DEFAULT ''", ""),
        ("ips", "TEXT DEFAULT '[]'", "[]"),
    ])

    # 3. Normalize inbounds tags, settings JSON clients, and sync client_traffics
    cur.execute("SELECT id, email, inbound_id FROM client_traffics")
    existing_ct_emails = {}
    seen_emails = set()
    dup_ct_ids = []
    for ct_id, ct_email, ct_inb in cur.fetchall():
        em = (ct_email or "").strip()
        if not em or em in seen_emails:
            dup_ct_ids.append(ct_id)
        else:
            seen_emails.add(em)
            existing_ct_emails[em] = (ct_id, ct_inb)

    for did in dup_ct_ids:
        cur.execute("DELETE FROM client_traffics WHERE id = ?", (did,))

    cur.execute("SELECT id, listen, port, protocol, settings, tag, up, down, total, expiry_time, enable FROM inbounds")
    inbounds_rows = cur.fetchall()
    migrated_clients = 0

    for row in inbounds_rows:
        inb_id, listen, port, proto, settings_raw, tag, inb_up, inb_down, inb_total, inb_exp, inb_en = row
        # Ensure valid tag
        if not tag or not str(tag).strip():
            new_tag = f"inbound-{listen}:{port}" if listen else f"inbound-{port}"
            cur.execute("UPDATE inbounds SET tag = ? WHERE id = ?", (new_tag, inb_id))

        # Parse and sanitize settings JSON
        if not settings_raw or not str(settings_raw).strip():
            continue
        try:
            s_obj = json.loads(settings_raw)
        except Exception:
            continue

        if isinstance(s_obj, dict) and isinstance(s_obj.get("clients"), list):
            changed = False
            for idx, cl in enumerate(s_obj["clients"]):
                if not isinstance(cl, dict):
                    continue
                # Ensure unique non-empty email
                em = str(cl.get("email") or "").strip()
                if not em:
                    em = f"client_{inb_id}_{idx + 1}"
                    while em in seen_emails:
                        em = f"client_{inb_id}_{idx + 1}_{random.randint(100, 999)}"
                    cl["email"] = em
                    changed = True

                # Normalize enable, subId, totalGB, expiryTime, limitIp, reset, tgId
                if "enable" not in cl or cl["enable"] is None:
                    cl["enable"] = bool(inb_en)
                    changed = True
                elif isinstance(cl["enable"], int):
                    cl["enable"] = bool(cl["enable"])
                    changed = True

                if not cl.get("subId"):
                    cl["subId"] = rand_sub_id(16)
                    changed = True

                for int_field in ("totalGB", "expiryTime", "limitIp", "reset"):
                    val = cl.get(int_field)
                    if val is None or val == "":
                        cl[int_field] = 0
                        changed = True
                    elif isinstance(val, str):
                        try:
                            cl[int_field] = int(float(val))
                            changed = True
                        except Exception:
                            cl[int_field] = 0
                            changed = True

                # Over-Panel / 3X-UI v3 expects tgId as int64 (0 when unset); string "" breaks Go json.Unmarshal
                if "tgId" in cl and not isinstance(cl["tgId"], int):
                    try:
                        v_tg = str(cl["tgId"] or "").strip()
                        cl["tgId"] = int(v_tg) if v_tg.lstrip("-").isdigit() else 0
                    except Exception:
                        cl["tgId"] = 0
                    changed = True

                # Ensure matching client_traffics row exists
                if em not in existing_ct_emails:
                    c_total = int(cl.get("totalGB") or 0)
                    c_exp = int(cl.get("expiryTime") or 0)
                    c_reset = int(cl.get("reset") or 0)
                    c_en = 1 if cl.get("enable", True) else 0
                    # For legacy X-UI single-client inbounds, carry over inbound traffic if client has none
                    c_up = inb_up if len(s_obj["clients"]) == 1 else 0
                    c_down = inb_down if len(s_obj["clients"]) == 1 else 0
                    cur.execute(
                        """INSERT INTO client_traffics
                           (inbound_id, enable, email, up, down, all_time, expiry_time, total, reset, last_online)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)""",
                        (inb_id, c_en, em, c_up, c_down, c_up + c_down, c_exp, c_total, c_reset),
                    )
                    existing_ct_emails[em] = (cur.lastrowid, inb_id)
                    seen_emails.add(em)
                    migrated_clients += 1

            if changed:
                cur.execute(
                    "UPDATE inbounds SET settings = ? WHERE id = ?",
                    (json.dumps(s_obj, ensure_ascii=False, indent=2), inb_id),
                )

    # 4. Clean incompatible foreign panel settings keys (Alireza / TX-UI / legacy Xray template)
    if table_exists(cur, "settings"):
        cur.execute("DELETE FROM settings WHERE key IS NULL OR key = ''")
        cur.execute("UPDATE settings SET value = '' WHERE value IS NULL")
        bad_keys = (
            "alirezaTheme", "txUiTheme", "tgBotBackup", "externalTrafficInformEnable",
            "externalTrafficInformURI", "xrayTemplateConfigBackup", "panelTheme",
        )
        cur.execute(f"DELETE FROM settings WHERE key IN ({','.join('?' for _ in bad_keys)})", bad_keys)

        # If xrayTemplateConfig is invalid JSON (from old X-UI/Alireza), drop it so Over-Panel regenerates clean default
        cur.execute("SELECT id, value FROM settings WHERE key = 'xrayTemplateConfig'")
        for sid, sval in cur.fetchall():
            try:
                parsed = json.loads(sval)
                if not isinstance(parsed, dict) or "outbounds" not in parsed:
                    cur.execute("DELETE FROM settings WHERE id = ?", (sid,))
            except Exception:
                cur.execute("DELETE FROM settings WHERE id = ?", (sid,))

    # Ensure all_time is populated where 0
    cur.execute("UPDATE inbounds SET all_time = up + down WHERE (all_time IS NULL OR all_time = 0) AND (up + down) > 0")
    cur.execute("UPDATE client_traffics SET all_time = up + down WHERE (all_time IS NULL OR all_time = 0) AND (up + down) > 0")

    conn.commit()
    try:
        cur.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except Exception:
        pass
    try:
        cur.execute("VACUUM")
    except Exception:
        pass
    conn.close()
    print(f"[UNIVERSAL-RESTORE] Success ({source_panel}): {len(inbounds_rows)} inbounds, +{migrated_clients} synced clients -> {db_path}")
    return True


if __name__ == "__main__":
    if len(sys.argv) < 2:
        target = "/etc/over-panel/over-panel.db"
        mk_bak = True
    else:
        target = sys.argv[1]
        mk_bak = "--no-backup" not in sys.argv
    ok = normalize_foreign_db(target, make_backup=mk_bak)
    sys.exit(0 if ok else 1)
