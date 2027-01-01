# SOPR PANEL · کنسول مستقل آزمایشی
این برنامه فقط برای یک اپراتور روی رایانه شخصی است. آن را پشت پراکسی عمومی قرار ندهید. کاربران محلی به داده‌ها دسترسی دارند. به پایگاه داده پنل اصلی متصل نیست.

```sh
cd sopr-console
python -m pip install -r requirements.txt
python test_console.py
python app.py
```

Open http://127.0.0.1:8765 with Python 3.11 running. Data defaults to ~/.sopr-console (override SOPR_DATA). For TCP monitoring put targets.json there and restart. Use only endpoints under your control.

```json
[{"name":"Local","host":"127.0.0.1","port":8765,"game":"Test","user":"Operator"}]
```

Game/user are labels. TCP connect timing includes DNS. Failed connections do not measure packet loss. No VPN provisioning. Host counters include all interfaces. Samples expire after 24 hours, charts show up to 120 polls. The ledger is manual, amounts in toman, UTC reporting. Daily encrypted SQLite snapshots are created on the first successful poll of each local day. Protect backup.key separately and keep an off-device copy. The live database is plaintext. Backups accumulate until manually archived. No production authentication, remote administration or automated restore.
