# Over-Panel Fixes & Performance Optimizations

## Performance & Backend
- **SQLite WAL & Cache Tuning:** Enabled `journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=10000`, `temp_store=MEMORY`, `cache_size=-32000` (32 MB), and `PRAGMA optimize` to prevent DB locks and UI stalls.
- **Nginx Proxy Tuning (`overpanel-online-api.py`):**
  - Added `upstream ov_panel_backend` with `keepalive 32` connection pooling.
  - Enabled `gzip_proxied any`, `gzip_comp_level 5`, and `gzip_vary on` for proxied responses.
  - Separated static asset routes and API routes from `sub_filter` processing.
  - Added immutable browser caching for `/assets/`, `/static/`, `/res/`, and versioned `/__ov_badge.js?v=26`.

## UI, Layout & Bug Fixes (`ov_online_badge.js`)
- **Route Guard & Stacking Fix:** Prevented page views from stacking during navigation and cleaned up stale DOM nodes.
- **Loading Toolbar Jump Fix:** Hid sibling toolbars/filters during loading states using a `requestAnimationFrame`-throttled observer.
- **Sidebar Collapse Sync (0ms):** Synchronized `.op-is-collapsed` and all `.op-sider-*` bottom labels/pills directly with `.ant-layout-sider-collapsed`.
- **Bottom Button RTL & Clipping Fix:** Fixed padding, font size, and bidi text direction (`dir="auto"`, `unicode-bidi: plaintext`) so Persian/English labels render without clipping.
- **Resellers Button Fix:** Restyled `.op-sider-resellers-nav` to match standard flat menu items (no extra border/card/badge) and ensured the label (`نمایندگی` / `Resellers`) always renders.

## Apply on Any Server
Run: `bash panel-optimizations/apply-optimizations.sh`
