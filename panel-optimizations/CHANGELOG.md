# Over-Panel v1.2.0

## v1.3.0 (2026-12-13)
- **Core Version & Update Fix:** Patched core Go binary version string (`over-panel -v` & API) to `1.3.0` so panel upgrades accurately report `v1.3.0` across all ports, domains, and sidebar menus.
- **Subscription Duplication Fix (4 -> 8 Configs):** Scoped `sub_extras_lookup` in `overpanel-reseller.py` to WireGuard/AmneziaWG/SOCKS5 only and hardened `sub_page.html` deduplication to eliminate duplicate/broken `127.0.0.1` entries.
- **Domains & SSL Studio Fix:** Captured `apt-get` output in `overpanel-domains.py` to prevent JSON corruption, added IPv6 host-capability checks, detached the final Nginx reload so HTTP responses never drop mid-flight, and added top-level JSON error handling.
- **Performance & Cache:** Retained SQLite WAL/cache tuning, Nginx Keep-Alive/Gzip optimizations, and bumped badge asset cache-buster to `v=28`.

## Performance & Backend
- **SQLite WAL & Cache Tuning:** Enabled `journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=10000`, `temp_store=MEMORY`, `cache_size=-32000` (32 MB), and `PRAGMA optimize`.
- **Nginx Proxy Optimization (`overpanel-online-api.py`):**
  - Added `upstream ov_panel_backend` with `keepalive 32` connection pooling.
  - Enabled `gzip_proxied any`, `gzip_comp_level 5`, and `gzip_vary on`.
  - Separated static asset routes and API routes from `sub_filter`.
  - Added immutable browser caching for `/assets/`, `/static/`, `/res/`, and `/__ov_badge.js?v=27`.

## UI, Layout & Bug Fixes (`ov_online_badge.js`)
- **Version Update:** Updated panel version display to `v1.2.0` across sidebar and login screen.
- **Route Guard & Stacking Fix:** Prevented page views from stacking during navigation and cleaned up stale DOM elements.
- **Loading Toolbar Jump Fix:** Hid sibling toolbars/filters during loading states with a `requestAnimationFrame`-throttled observer.
- **Sidebar Collapse Sync (0ms):** Synchronized `.op-is-collapsed` and bottom `.op-sider-*` labels/pills directly with `.ant-layout-sider-collapsed`.
- **Bottom Button RTL & Clipping Fix:** Fixed spacing, font sizing, and bidi text direction (`dir="auto"`, `unicode-bidi: plaintext`) to stop Persian/English labels from clipping.
- **Resellers Button Fix:** Restyled `.op-sider-resellers-nav` to match standard flat menu items (no extra border/card/badge) and ensured the label (`نمایندگی` / `Resellers`) always renders.

## Apply on Any Server
Run: `bash panel-optimizations/apply-optimizations.sh`
