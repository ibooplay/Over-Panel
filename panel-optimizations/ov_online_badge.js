
(function () {
  const STATE = { byPort: {}, byPortClients: {}, portRemarks: {}, clients: {}, subLinks: {}, wgTraffic: {}, wgPeerTraffic: {} };
  const SKIP_TAGS = new Set(["INPUT", "TEXTAREA", "SELECT", "OPTION", "SCRIPT", "STYLE", "NOSCRIPT", "TITLE", "CODE", "PRE"]);

  const ONLINE_RE = /آنلاین|online|онлайн|в\s*сети|在线|在線|çevrimiçi|متصل|en\s*ligne|en\s*línea|trực\s*tuyến|в\s*мережі|オンライン|온라인|daring/i;
  const PORT_RE = /(?:port|پورت|порт|端口|المنفذ|puerto|porta|poort|ポート|포트)\s*[:：]\s*(\d{2,5})/i;
  const DIGIT_RE = /[0-9۰-۹٠-٩]/;

  const I18N = {
    fa: { online: "آنلاین (متصل)", offline: "آفلاین", expired: "اتمام زمان یا حجم", subInfo: "اطلاعات سابسکریپشن", standard: "استاندارد", happ: "لینک رمزگذاری شده Happ", copied: "لینک کپی شد!", copyTitle: "کپی لینک", saveTitle: "ذخیره کد QR" },
    en: { online: "Online (Connected)", offline: "Offline", expired: "Expired / Limit Reached", subInfo: "Subscription Info", standard: "Standard", happ: "Happ Encrypted Link", copied: "Copied!", copyTitle: "Copy link", saveTitle: "Save QR image" },
    ru: { online: "Онлайн (Подключен)", offline: "Офлайн", expired: "Истёк срок или трафик", subInfo: "Данные подписки", standard: "Стандарт", happ: "Зашифрованная ссылка Happ", copied: "Скопировано!", copyTitle: "Копировать", saveTitle: "Сохранить QR" },
    zh: { online: "在线（已连接）", offline: "离线", expired: "已过期或流量用尽", subInfo: "订阅信息", standard: "标准", happ: "Happ 加密链接", copied: "已复制!", copyTitle: "复制链接", saveTitle: "保存二维码" },
    ar: { online: "متصل الآن", offline: "غير متصل", expired: "منتهي الصلاحية أو الحجم", subInfo: "معلومات الاشتراك", standard: "قياسي", happ: "رابط Happ المشفر", copied: "تم النسخ!", copyTitle: "نسخ الرابط", saveTitle: "حفظ رمز QR" },
    tr: { online: "Çevrimiçi (Bağlı)", offline: "Çevrimdışı", expired: "Süre veya Kota Doldu", subInfo: "Abonelik Bilgisi", standard: "Standart", happ: "Şifreli Happ Bağlantısı", copied: "Kopyalandı!", copyTitle: "Kopyala", saveTitle: "QR Kaydet" },
    uk: { online: "Онлайн (Підключено)", offline: "Офлайн", expired: "Вичерпано час або трафік", subInfo: "Дані підписки", standard: "Стандарт", happ: "Зашифроване посилання Happ", copied: "Скопійовано!", copyTitle: "Копіювати", saveTitle: "Зберегти QR" },
    de: { online: "Online (Verbunden)", offline: "Offline", expired: "Abgelaufen / Limit erreicht", subInfo: "Abo-Informationen", standard: "Standard", happ: "Verschlüsselter Happ-Link", copied: "Kopiert!", copyTitle: "Link kopieren", saveTitle: "QR speichern" },
    fr: { online: "En ligne (Connecté)", offline: "Hors ligne", expired: "Expiré / Limite atteinte", subInfo: "Infos d'abonnement", standard: "Standard", happ: "Lien chiffré Happ", copied: "Copié !", copyTitle: "Copier le lien", saveTitle: "Enregistrer QR" },
    es: { online: "En línea (Conectado)", offline: "Desconectado", expired: "Expirado / Límite alcanzado", subInfo: "Info de suscripción", standard: "Estándar", happ: "Enlace cifrado Happ", copied: "¡Copiado!", copyTitle: "Copiar enlace", saveTitle: "Guardar QR" },
    vi: { online: "Trực tuyến (Đã kết nối)", offline: "Ngoại tuyến", expired: "Hết hạn / Hết dung lượng", subInfo: "Thông tin đăng ký", standard: "Tiêu chuẩn", happ: "Liên kết mã hóa Happ", copied: "Đã chép!", copyTitle: "Sao chép", saveTitle: "Lưu mã QR" },
  };

  function detectLang() {
    const candidates = [document.documentElement.lang || ""];
    try {
      for (const k of ["lang", "locale", "language", "i18nextLng", "overpanel_lang", "over_lang", "ui_lang"]) {
        const v = localStorage.getItem(k);
        if (v) candidates.push(v);
      }
    } catch (_) {}
    for (const raw of candidates) {
      const code = String(raw || "").trim().toLowerCase().slice(0, 2);
      if (I18N[code]) return code;
    }
    const sample = (document.body ? document.body.textContent : "").slice(0, 1200);
    if (/[\u0600-\u06FF]/.test(sample)) return /[پچژگکی]/.test(sample) ? "fa" : "ar";
    if (/[\u0400-\u04FF]/.test(sample)) return /[іїєґ]/i.test(sample) ? "uk" : "ru";
    if (/[\u4E00-\u9FFF]/.test(sample)) return "zh";
    if (/çevrimiçi|istemciler|bağlantı/i.test(sample)) return "tr";
    return document.documentElement.dir === "rtl" ? "fa" : "en";
  }

  function t(key) {
    const lang = detectLang();
    return (I18N[lang] && I18N[lang][key]) || I18N.en[key];
  }

  function toEnDigits(s) {
    return String(s || "")
      .replace(/[۰-۹]/g, d => String("۰۱۲۳۴۵۶۷۸۹".indexOf(d)))
      .replace(/[٠-٩]/g, d => String("٠١٢٣٤٥٦٧٨٩".indexOf(d)));
  }

  function formatBytes(b) {
    const n = Number(b || 0);
    if (n <= 0) return "0 B";
    const units = ["B", "KB", "MB", "GB", "TB"];
    let i = 0, v = n;
    while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
    return (v >= 100 ? v.toFixed(0) : v.toFixed(1)) + " " + units[i];
  }

  function injectStyles() {
    if (document.getElementById("ov-dot-style")) return;
    const style = document.createElement("style");
    style.id = "ov-dot-style";
    style.textContent = `
      @keyframes ovPulseBlue {
        0%   { box-shadow: 0 0 0 0 rgba(56, 189, 248, 0.9); }
        70%  { box-shadow: 0 0 0 7px rgba(56, 189, 248, 0); }
        100% { box-shadow: 0 0 0 0 rgba(56, 189, 248, 0); }
      }
      .ov-client-dot {
        display: inline-block; width: 9px; height: 9px; border-radius: 50%;
        margin-inline-end: 7px; margin-inline-start: 2px; vertical-align: middle; flex-shrink: 0;
        transition: background-color 0.25s ease, box-shadow 0.25s ease;
      }
      .ov-dot-online { background-color: #38bdf8; animation: ovPulseBlue 1.4s infinite; }
      .ov-dot-offline { background-color: #6b7280; opacity: 0.8; }
      .ov-dot-expired { background-color: #ef4444; box-shadow: 0 0 6px rgba(239, 68, 68, 0.75); }

      /* Native-style Subscription Accordion inside WireGuard QR Modal */
      .ov-wg-sub-acc {
        width: 100%; box-sizing: border-box; margin-bottom: 10px;
        flex: 0 0 auto !important; flex-shrink: 0 !important; min-height: fit-content;
        border-radius: 12px; border: 1px solid rgba(148, 163, 184, 0.24);
        background: rgba(15, 23, 42, 0.42); overflow: visible;
      }
      .ov-wg-sub-acc-hd {
        width: 100%; box-sizing: border-box; border: none; background: transparent;
        color: #f1f5f9; padding: 12px 14px; font-size: 13px; font-weight: 700;
        display: flex; align-items: center; justify-content: flex-start; gap: 8px;
        cursor: pointer; text-align: start;
      }
      .ov-wg-sub-acc-hd:hover { background: rgba(255, 255, 255, 0.03); }
      .ov-wg-chev {
        display: inline-flex; width: 16px; height: 16px; align-items: center; justify-content: center;
        transition: transform 0.2s ease; opacity: 0.85;
      }
      .ov-wg-sub-acc.open .ov-wg-chev { transform: rotate(90deg); }
      .ov-wg-sub-acc-bd {
        display: none; padding: 2px 14px 16px 14px; box-sizing: border-box;
      }
      .ov-wg-sub-acc.open .ov-wg-sub-acc-bd { display: block; }
      .ov-wg-tabs {
        display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-bottom: 12px;
      }
      .ov-wg-tab {
        border-radius: 10px; padding: 9px 10px; font-size: 12px; font-weight: 700;
        cursor: pointer; border: 1px solid rgba(148, 163, 184, 0.24);
        background: rgba(15, 23, 42, 0.72); color: #e2e8f0;
        display: flex; align-items: center; justify-content: center; gap: 6px;
        transition: all 0.2s ease;
      }
      .ov-wg-tab.active {
        background: linear-gradient(135deg, #facc15, #d97706);
        color: #111827; border-color: rgba(250, 204, 21, 0.8);
        box-shadow: 0 4px 14px rgba(234, 179, 8, 0.28);
      }
      .ov-wg-bar {
        display: flex; align-items: center; justify-content: space-between; gap: 8px;
        padding: 9px 12px; border-radius: 10px; margin-bottom: 14px;
        background: rgba(15, 23, 42, 0.6); border: 1px solid rgba(148, 163, 184, 0.2);
        font-size: 12px;
      }
      .ov-wg-bar-lbl { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
      .ov-wg-bar-sub { color: #4ade80; font-weight: 700; }
      .ov-wg-bar-peer { color: #f8fafc; font-weight: 700; direction: ltr; }
      .ov-wg-bar-acts { display: flex; align-items: center; gap: 6px; flex-shrink: 0; }
      .ov-wg-icon-btn {
        width: 30px; height: 30px; border-radius: 8px;
        border: 1px solid rgba(148, 163, 184, 0.25); background: rgba(30, 41, 59, 0.75);
        color: #e2e8f0; display: inline-flex; align-items: center; justify-content: center;
        cursor: pointer; padding: 0; transition: background 0.15s ease;
      }
      .ov-wg-icon-btn:hover { background: rgba(51, 65, 85, 0.95); }
      .ov-wg-qr-wrap {
        width: 224px; height: 224px; margin: 0 auto; padding: 14px; box-sizing: border-box;
        background: #ffffff; border-radius: 18px;
        display: flex; align-items: center; justify-content: center;
        box-shadow: 0 10px 26px rgba(0, 0, 0, 0.35); cursor: pointer; position: relative;
      }
      .ov-wg-qr-wrap img {
        width: 100%; height: 100%; object-fit: contain; display: block;
      }
      .ov-wg-toast {
        text-align: center; font-size: 11.5px; color: #4ade80; font-weight: 700;
        height: 18px; margin-top: 8px; opacity: 0; transition: opacity 0.2s ease;
      }
      .ov-wg-toast.show { opacity: 1; }
    `;
    (document.head || document.documentElement).appendChild(style);
  }

  function setPillCount(pill, count) {
    const str = String(count);
    const walker = document.createTreeWalker(pill, NodeFilter.SHOW_TEXT);
    let digitNode = null, n;
    while ((n = walker.nextNode())) {
      if (DIGIT_RE.test(n.nodeValue || "")) digitNode = n;
    }
    if (digitNode) {
      const next = digitNode.nodeValue.replace(/[0-9۰-۹٠-٩]+/, str);
      if (digitNode.nodeValue !== next) digitNode.nodeValue = next;
    }
    if (count > 0) {
      pill.style.boxShadow = "0 0 8px rgba(56,189,248,0.55)";
      pill.style.borderColor = "rgba(56,189,248,0.85)";
    } else {
      pill.style.boxShadow = "";
      pill.style.borderColor = "";
    }
  }

  function extractPortFromText(txt) {
    const clean = toEnDigits(txt || "");
    const m = clean.match(PORT_RE);
    if (m) return m[1];
    for (const p of Object.keys(STATE.byPort || {})) {
      if (new RegExp("[:：]\\s*" + p + "(?:\\D|$)").test(clean)) return p;
    }
    return null;
  }

  function countKnownPortsInText(txt) {
    const clean = toEnDigits(txt || "");
    let hits = 0;
    for (const p of Object.keys(STATE.byPort || {})) {
      if (new RegExp("[:：]\\s*" + p + "(?:\\D|$)").test(clean)) hits++;
    }
    if (hits > 0) return hits;
    const g = clean.match(new RegExp(PORT_RE.source, "gi"));
    return g ? g.length : 0;
  }

  function findRowContainer(anchorEl) {
    let cur = anchorEl.parentElement;
    for (let i = 0; i < 8 && cur; i++) {
      const tx = toEnDigits(cur.textContent || "");
      if (countKnownPortsInText(tx) > 1) return null;
      if (ONLINE_RE.test(tx)) return cur;
      if (cur.offsetHeight >= 45 && cur.offsetHeight <= 190 && cur.querySelectorAll("button, span").length >= 4) {
        const hasPill = Array.from(cur.querySelectorAll("span, div")).some(n => {
          const nt = toEnDigits((n.textContent || "").trim());
          return nt.length >= 3 && nt.length <= 28 && /:\s*\d+$/.test(nt) && !PORT_RE.test(nt);
        });
        if (hasPill) return cur;
      }
      cur = cur.parentElement;
    }
    return null;
  }

  function findOnlinePill(row) {
    const candidates = Array.from(row.querySelectorAll("span, div, button")).filter(node => {
      const nt = (node.textContent || "").trim();
      if (!nt || nt.length > 35 || !ONLINE_RE.test(nt) || !DIGIT_RE.test(nt)) return false;
      return !Array.from(node.children).some(ch => {
        const ct = (ch.textContent || "").trim();
        return ONLINE_RE.test(ct) && DIGIT_RE.test(ct);
      });
    });
    if (candidates[0]) return candidates[0];
    return Array.from(row.querySelectorAll("span, div")).find(node => {
      const nt = toEnDigits((node.textContent || "").trim());
      if (!nt || nt.length < 3 || nt.length > 26 || PORT_RE.test(nt)) return false;
      if (!/[:：]\s*\d+$/.test(nt)) return false;
      const cs = getComputedStyle(node);
      return /rgba?\(\s*(?:16|20|34|52|56|74|110),/.test(cs.color + " " + cs.borderColor + " " + cs.backgroundColor);
    }) || null;
  }

  function applyInboundCounts() {
    const all = document.querySelectorAll("span, div, p, small");
    const seen = new Set();
    const remarkToPort = {};
    for (const [p, rem] of Object.entries(STATE.portRemarks || {})) {
      if (rem) remarkToPort[rem] = p;
    }

    all.forEach(el => {
      if (el.children.length > 2 || el.closest(".ov-wg-sub-acc")) return;
      const rawTxt = (el.textContent || "").trim();
      if (!rawTxt || rawTxt.length > 60) return;

      let port = extractPortFromText(rawTxt);
      if (!port && remarkToPort[rawTxt]) port = remarkToPort[rawTxt];
      if (!port) return;

      const row = findRowContainer(el);
      if (!row || seen.has(row)) return;
      seen.add(row);

      const count = Object.prototype.hasOwnProperty.call(STATE.byPort, port) ? Number(STATE.byPort[port] || 0) : 0;
      const pill = findOnlinePill(row);
      if (pill) setPillCount(pill, count);

      const wgt = STATE.wgTraffic && STATE.wgTraffic[port];
      if (wgt && wgt.total > 0) {
        const badge = Array.from(row.querySelectorAll("span, div")).find(node => {
          if (node.children.length > 0) return false;
          const nt = toEnDigits((node.textContent || "").trim());
          return /^0(?:\.0+)?\s*[KMGT]?B$/i.test(nt) || node.dataset.ovWgTraffic === "1";
        });
        if (badge) {
          badge.dataset.ovWgTraffic = "1";
          const formatted = formatBytes(wgt.total);
          if (badge.textContent !== formatted) badge.textContent = formatted;
        }
      }
    });
  }

  function findNearestInboundPort(el) {
    let cur = el.parentElement;
    for (let i = 0; i < 14 && cur; i++) {
      const txt = toEnDigits(cur.textContent || "");
      const hits = countKnownPortsInText(txt);
      if (hits === 1) {
        const p = extractPortFromText(txt);
        if (p) return p;
      } else if (hits > 1) {
        return null;
      }
      cur = cur.parentElement;
    }
    return null;
  }

  function updateWgPeerRowTraffic(anchorEl, email) {
    const pt = STATE.wgPeerTraffic && STATE.wgPeerTraffic[email];
    if (!pt || pt.total <= 0) return;
    const formatted = formatBytes(pt.total);

    let row = anchorEl.closest("tr");
    if (!row) {
      let cur = anchorEl.parentElement;
      for (let i = 0; i < 6 && cur; i++) {
        if (cur.offsetHeight >= 36 && cur.offsetHeight <= 150 && (cur.textContent || "").length < 320) {
          row = cur;
        }
        cur = cur.parentElement;
      }
    }
    if (!row) return;

    const target = Array.from(row.querySelectorAll("span, div, td")).find(node => {
      if (node.children.length > 0) return false;
      const nt = toEnDigits((node.textContent || "").trim());
      return /^0(?:\.0+)?\s*[KMGT]?B$/i.test(nt) || node.dataset.ovWgPeerTraffic === email;
    });
    if (target) {
      target.dataset.ovWgPeerTraffic = email;
      if (target.textContent !== formatted) target.textContent = formatted;
    }
  }

  function updateDotElement(dot, status) {
    const cls = "ov-client-dot " + (
      status === "online" ? "ov-dot-online" :
      status === "expired" ? "ov-dot-expired" : "ov-dot-offline"
    );
    if (dot.className !== cls) dot.className = cls;
    const title = t(status === "online" ? "online" : (status === "expired" ? "expired" : "offline"));
    if (dot.title !== title) dot.title = title;
  }

  function applyClientDots() {
    if (!STATE.clients || !Object.keys(STATE.clients).length) return;
    const nodes = document.querySelectorAll("span, div, p, td, a, strong, b");

    nodes.forEach(el => {
      if (SKIP_TAGS.has(el.tagName)) return;
      if (el.classList.contains("ov-client-dot") || el.closest(".ov-wg-sub-acc")) return;

      let email = null, beforeNode = null;
      const full = (el.textContent || "").trim();
      if (full && full.length <= 120 && Object.prototype.hasOwnProperty.call(STATE.clients, full)) {
        const hasSameChild = Array.from(el.children).some(ch =>
          !ch.classList.contains("ov-client-dot") && (ch.textContent || "").trim() === full
        );
        if (!hasSameChild) email = full;
      } else {
        for (const ch of el.childNodes) {
          if (ch.nodeType === 3) {
            const tx = (ch.nodeValue || "").trim();
            if (tx && tx.length <= 120 && Object.prototype.hasOwnProperty.call(STATE.clients, tx)) {
              email = tx;
              beforeNode = ch;
              break;
            }
          }
        }
      }

      if (!email) return;

      const port = findNearestInboundPort(el);
      let status = STATE.clients[email] || "offline";
      if (port && STATE.byPortClients[port] && STATE.byPortClients[port][email]) {
        status = STATE.byPortClients[port][email];
      }

      let dot = null;
      if (beforeNode) {
        if (beforeNode.previousSibling && beforeNode.previousSibling.classList &&
            beforeNode.previousSibling.classList.contains("ov-client-dot")) {
          dot = beforeNode.previousSibling;
        } else {
          dot = document.createElement("span");
          el.insertBefore(dot, beforeNode);
        }
      } else {
        dot = el.querySelector(":scope > .ov-client-dot");
        if (!dot) {
          dot = document.createElement("span");
          el.insertBefore(dot, el.firstChild);
        }
      }
      updateDotElement(dot, status);
      updateWgPeerRowTraffic(el, email);
    });
  }

  function isHorizontalContainer(el) {
    const cs = getComputedStyle(el);
    if (cs.display.includes("grid")) return true;
    if (cs.display.includes("flex") && !cs.flexDirection.startsWith("column")) return true;
    return false;
  }

  async function copyString(val) {
    try {
      await navigator.clipboard.writeText(val);
      return true;
    } catch (_) {
      const ta = document.createElement("textarea");
      ta.value = val;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
      return true;
    }
  }

  function buildSubAccordion(peerName, subUrl) {
    const lang = detectLang();
    const acc = document.createElement("div");
    acc.className = "ov-wg-sub-acc";
    acc.dataset.ovLang = lang;

    let activeUrl = subUrl;
    let happUrl = "";

    acc.innerHTML = `
      <button type="button" class="ov-wg-sub-acc-hd">
        <span class="ov-wg-chev">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 18 15 12 9 6"></polyline></svg>
        </span>
        <span data-ov-sub-title="1">${t("subInfo")}</span>
      </button>
      <div class="ov-wg-sub-acc-bd">
        <div class="ov-wg-tabs">
          <button type="button" class="ov-wg-tab active" data-ov-tab="std">${t("standard")}</button>
          <button type="button" class="ov-wg-tab" data-ov-tab="happ">
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="11" width="18" height="11" rx="2" ry="2"></rect><path d="M7 11V7a5 5 0 0 1 10 0v4"></path></svg>
            <span data-ov-happ-lbl="1">${t("happ")}</span>
          </button>
        </div>
        <div class="ov-wg-bar">
          <div class="ov-wg-bar-lbl">
            <span class="ov-wg-bar-sub" data-ov-bar-sub="1">${t("subInfo")}</span>
            <span>—</span>
            <span class="ov-wg-bar-peer">${peerName}</span>
          </div>
          <div class="ov-wg-bar-acts">
            <button type="button" class="ov-wg-icon-btn" data-ov-copy="1" title="${t("copyTitle")}">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
            </button>
            <button type="button" class="ov-wg-icon-btn" data-ov-save="1" title="${t("saveTitle")}">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"></rect><circle cx="8.5" cy="8.5" r="1.5"></circle><polyline points="21 15 16 10 5 21"></polyline></svg>
            </button>
          </div>
        </div>
        <div class="ov-wg-qr-wrap" data-ov-qr-click="1" title="${t("copyTitle")}">
          <img data-ov-qr-img="1" alt="Subscription QR" src="/__ov_qr?d=${encodeURIComponent(subUrl)}" />
        </div>
        <div class="ov-wg-toast" data-ov-toast="1">${t("copied")}</div>
      </div>
    `;

    const hd = acc.querySelector(".ov-wg-sub-acc-hd");
    const tabStd = acc.querySelector('[data-ov-tab="std"]');
    const tabHapp = acc.querySelector('[data-ov-tab="happ"]');
    const qrImg = acc.querySelector("[data-ov-qr-img]");
    const copyBtn = acc.querySelector("[data-ov-copy]");
    const saveBtn = acc.querySelector("[data-ov-save]");
    const qrWrap = acc.querySelector("[data-ov-qr-click]");
    const toast = acc.querySelector("[data-ov-toast]");

    function flashToast() {
      toast.textContent = t("copied");
      toast.classList.add("show");
      setTimeout(() => toast.classList.remove("show"), 1400);
    }

    hd.addEventListener("click", () => acc.classList.toggle("open"));

    tabStd.addEventListener("click", () => {
      tabStd.classList.add("active");
      tabHapp.classList.remove("active");
      activeUrl = subUrl;
      qrImg.src = "/__ov_qr?d=" + encodeURIComponent(activeUrl);
    });

    tabHapp.addEventListener("click", async () => {
      tabHapp.classList.add("active");
      tabStd.classList.remove("active");
      if (!happUrl) {
        try {
          const r = await fetch("/__ov_happ?u=" + encodeURIComponent(subUrl), { cache: "no-store" });
          const j = await r.json();
          if (j && j.url) happUrl = j.url;
        } catch (_) {}
        if (!happUrl) happUrl = "happ://add/" + subUrl;
      }
      activeUrl = happUrl;
      qrImg.src = "/__ov_qr?d=" + encodeURIComponent(activeUrl);
    });

    copyBtn.addEventListener("click", async () => {
      await copyString(activeUrl);
      flashToast();
    });

    qrWrap.addEventListener("click", async () => {
      await copyString(activeUrl);
      flashToast();
    });

    saveBtn.addEventListener("click", () => {
      const a = document.createElement("a");
      a.href = qrImg.src;
      a.download = peerName + "-subscription-qr.png";
      document.body.appendChild(a);
      a.click();
      a.remove();
    });

    return acc;
  }

  function findWgAccordionCard(modal, peerName) {
    const modalW = modal.getBoundingClientRect().width;
    const wgHeader = Array.from(modal.querySelectorAll("button, div, span")).find(el => {
      const tx = (el.textContent || "").trim();
      return tx.length > 8 && tx.length < 130 && /WireGuard/i.test(tx) && tx.includes(":") && tx.includes(peerName);
    });
    if (!wgHeader) return null;

    let card = wgHeader;
    while (card.parentElement && card.parentElement !== modal) {
      const parent = card.parentElement;
      const pTxt = parent.textContent || "";
      if (/OVER-PANEL/i.test(pTxt) || /کد\s*QR|QR\s*Code/i.test(pTxt)) {
        if (!isHorizontalContainer(parent) && card.getBoundingClientRect().width >= modalW * 0.75) {
          return card;
        }
        break;
      }
      // If parent contains both the WireGuard accordion and the WireGuard config accordion, `card` is the exact accordion item
      const wgCount = (pTxt.match(/WireGuard/gi) || []).length;
      if (wgCount >= 2 && parent.children.length >= 2 && !isHorizontalContainer(parent)) {
        const ownRect = card.getBoundingClientRect();
        if (ownRect.width >= modalW * 0.75) return card;
      }
      card = parent;
    }
    return card.parentElement ? card : null;
  }

  function applyWgQrSubAccordion() {
    if (!document.querySelector("canvas, [role='dialog']")) return;
    const subMap = STATE.subLinks || {};
    const keys = Object.keys(subMap);
    if (!keys.length) return;
    const lang = detectLang();

    document.querySelectorAll(".ov-wg-sub-acc").forEach(acc => {
      if (acc.dataset.ovLang !== lang) {
        acc.dataset.ovLang = lang;
        const st = acc.querySelector("[data-ov-sub-title]");
        const bs = acc.querySelector("[data-ov-bar-sub]");
        const ts = acc.querySelector('[data-ov-tab="std"]');
        const th = acc.querySelector("[data-ov-happ-lbl]");
        if (st) st.textContent = t("subInfo");
        if (bs) bs.textContent = t("subInfo");
        if (ts) ts.textContent = t("standard");
        if (th) th.textContent = t("happ");
      }
    });

    // Locate visible WireGuard QR modals
    const modalCandidates = Array.from(document.querySelectorAll("div")).filter(el => {
      if (el.querySelector(".ov-wg-sub-acc")) return false;
      const r = el.getBoundingClientRect();
      if (r.width < 280 || r.width > 760 || r.height < 180) return false;
      const tx = el.textContent || "";
      if (tx.length > 3500 || !/WireGuard/i.test(tx) || !/OVER-PANEL/i.test(tx)) return false;
      // Avoid double-matching a larger wrapper if a closer modal child exists
      return !Array.from(el.children).some(ch => {
        const cr = ch.getBoundingClientRect();
        const ct = ch.textContent || "";
        return cr.width >= 280 && cr.width <= 760 && /WireGuard/i.test(ct) && /OVER-PANEL/i.test(ct);
      });
    });

    modalCandidates.forEach(modal => {
      const tx = modal.textContent || "";
      // Skip if panel already has a native Subscription Info section
      if (/اطلاعات سابسکریپشن|Subscription Info|Данные подписки|订阅信息/i.test(tx)) return;

      const matchedPeer = keys.find(k => tx.includes(k));
      if (!matchedPeer) return;

      const wgCard = findWgAccordionCard(modal, matchedPeer);
      if (!wgCard || !wgCard.parentElement) return;

      const acc = buildSubAccordion(matchedPeer, subMap[matchedPeer]);
      wgCard.parentElement.insertBefore(acc, wgCard);
      wgCard.parentElement.style.overflowY = "auto";
      wgCard.parentElement.style.maxHeight = "78vh";
    });
  }

  function applyAll() {
    if (!/\/panel\/(clients|inbounds)/i.test(location.pathname)) return;
    injectStyles();
    applyInboundCounts();
    applyClientDots();
    applyWgQrSubAccordion();
  }

  async function refresh() {
    try {
      const res = await fetch("/__ov_onlines?t=" + Date.now(), { cache: "no-store" });
      if (!res.ok) return;
      const data = await res.json();
      if (data) {
        STATE.byPort = data.byPort || {};
        STATE.byPortClients = data.byPortClients || {};
        STATE.portRemarks = data.portRemarks || {};
        STATE.clients = data.clients || {};
        STATE.subLinks = data.subLinks || {};
        STATE.wgTraffic = data.wgTraffic || {};
        STATE.wgPeerTraffic = data.wgPeerTraffic || {};
        applyAll();
      }
    } catch (_) {}
  }

  let ovDebounceTimer = null;
  const ovObs = new MutationObserver(() => {
    if (!/\/panel\/(clients|inbounds)/i.test(location.pathname)) return;
    clearTimeout(ovDebounceTimer);
    ovDebounceTimer = setTimeout(applyAll, 350);
  });
  if (document.body) ovObs.observe(document.body, { childList: true, subtree: true });

  window.__ovOnlineSync = { refresh, applyAll, detectLang, STATE };
  refresh();
  setInterval(refresh, 5000);
  setInterval(applyAll, 2500);
})();

/* OV_ROUTE_GUARD_V1 */
(function () {
  // 1) Unregister stale PWA service workers that cause 'Failed to fetch' behind proxy
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.getRegistrations().then(regs => {
      regs.forEach(r => r.unregister().catch(() => {}));
    }).catch(() => {});
  }

  // 2) Route-change cleanup to prevent stacked custom pages (domains-branding / direct / over-tun)
  let lastPath = location.pathname;

  function cleanupStackedPages() {
    const main = document.querySelector("main") || document.querySelector('[role="main"]') || document.querySelector("#root > div");
    if (!main) return;
    // If multiple large sibling page wrappers are mounted inside <main>, keep only the last active one
    const bigKids = Array.from(main.children).filter(el => {
      if (el.tagName === "HEADER" || el.tagName === "NAV" || el.tagName === "ASIDE") return false;
      const r = el.getBoundingClientRect();
      return r.height > 260 && r.width > 300;
    });
    if (bigKids.length > 1) {
      for (let i = 0; i < bigKids.length - 1; i++) {
        bigKids[i].style.display = "none";
      }
      bigKids[bigKids.length - 1].style.display = "";
    }
    window.scrollTo({ top: 0, behavior: "instant" });
  }

  function onRouteChange() {
    if (location.pathname !== lastPath) {
      lastPath = location.pathname;
      setTimeout(cleanupStackedPages, 80);
      setTimeout(cleanupStackedPages, 300);
    }
  }

  const origPush = history.pushState;
  history.pushState = function () {
    const ret = origPush.apply(this, arguments);
    onRouteChange();
    return ret;
  };
  const origReplace = history.replaceState;
  history.replaceState = function () {
    const ret = origReplace.apply(this, arguments);
    onRouteChange();
    return ret;
  };
  window.addEventListener("popstate", onRouteChange);
})();

/* OV_FIX_LOADING_PUSH */
(function () {
  if (!document.getElementById("ov-loading-fix-style")) {
    const st = document.createElement("style");
    st.id = "ov-loading-fix-style";
    st.textContent = `
      .ov-loading-host > :not(.ov-loading-box):not(.ov-keep-visible):not(aside):not(nav):not(header) {
        display: none !important;
      }
    `;
    (document.head || document.documentElement).appendChild(st);
  }

  const LOAD_RE = /در حال بارگذاری|loading\.{0,3}|загрузка|加载中|جاري التحميل|yükleniyor/i;

  function isSidebarEl(el) {
    if (!el || el.nodeType !== 1) return false;
    if (el.tagName === "ASIDE") return true;
    const r = el.getBoundingClientRect();
    if (r.width > 0 && r.width <= 320 && r.height >= window.innerHeight * 0.65) return true;
    if (el.querySelector && el.querySelector("aside") && r.height >= window.innerHeight * 0.5) return true;
    return false;
  }

  function isTopBarEl(el) {
    if (!el || el.nodeType !== 1) return false;
    if (el.tagName === "HEADER") return true;
    const r = el.getBoundingClientRect();
    if (r.top <= 16 && r.height > 0 && r.height <= 80 && !el.querySelector("input")) return true;
    return false;
  }

  function findVisibleLoader() {
    const root = document.querySelector("main") || document.getElementById("root") || document.body;
    if (!root) return null;
    const nodes = root.querySelectorAll("div, p, span");
    for (const el of nodes) {
      if (el.children.length > 3) continue;
      const txt = (el.textContent || "").trim();
      if (!txt || txt.length > 40 || !LOAD_RE.test(txt)) continue;
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) continue;
      const cs = getComputedStyle(el);
      if (cs.display === "none" || cs.visibility === "hidden" || cs.opacity === "0") continue;
      return el;
    }
    return null;
  }

  function syncLoadingState() {
    const loader = findVisibleLoader();
    const wantHosts = new Set();
    const wantBoxes = new Set();

    if (loader) {
      let box = loader;
      while (box && box.parentElement && box.parentElement !== document.body && box.parentElement.id !== "root") {
        const parent = box.parentElement;
        const siblings = Array.from(parent.children).filter(ch => ch !== box);

        if (siblings.some(isSidebarEl)) break;

        let hasHideable = false;
        siblings.forEach(ch => {
          if (isTopBarEl(ch)) {
            ch.classList.add("ov-keep-visible");
          } else {
            hasHideable = true;
          }
        });

        if (hasHideable) {
          wantBoxes.add(box);
          wantHosts.add(parent);
        }
        if (parent.tagName === "MAIN") break;
        box = parent;
      }
    }

    document.querySelectorAll(".ov-loading-host").forEach(el => {
      if (!wantHosts.has(el)) el.classList.remove("ov-loading-host");
    });
    document.querySelectorAll(".ov-loading-box").forEach(el => {
      if (!wantBoxes.has(el)) el.classList.remove("ov-loading-box");
    });
    wantBoxes.forEach(el => el.classList.add("ov-loading-box"));
    wantHosts.forEach(el => el.classList.add("ov-loading-host"));
  }

  let ovLoadRaf = 0;
  const scheduleLoadSync = () => {
    if (ovLoadRaf) return;
    ovLoadRaf = requestAnimationFrame(() => { ovLoadRaf = 0; syncLoadingState(); });
  };
  const mo = new MutationObserver(scheduleLoadSync);
  mo.observe(document.documentElement, { childList: true, subtree: true });
  syncLoadingState();
})();

/* OV_SIDEBAR_SYNC_START */
(function () {
  const STYLE_ID = "ov-sidebar-sync-style";
  let st = document.getElementById(STYLE_ID);
  if (!st) {
    st = document.createElement("style");
    st.id = STYLE_ID;
    (document.head || document.documentElement).appendChild(st);
  }

  st.textContent = `
    /* 1) Bottom action buttons: prevent text clipping & RTL scrambling */
    html body .ant-layout-sider .op-sider-overtun-btn,
    html body .ant-layout-sider .op-sider-domains-btn,
    html body .ant-layout-sider .op-sider-direct-btn,
    html body .ant-layout-sider .op-sider-lang-btn,
    html body .ant-layout-sider .op-sider-theme-btn,
    html body .ant-layout-sider .op-tg-support-item,
    html body .ant-layout-sider .op-sider-ovpn-btn {
      overflow: hidden !important;
      white-space: nowrap !important;
      padding: 0 8px !important;
      gap: 6px !important;
      transition: background .15s, border-color .15s, color .15s !important;
    }

    html body .ant-layout-sider .op-sider-overtun-ico,
    html body .ant-layout-sider .op-sider-domains-ico,
    html body .ant-layout-sider .op-sider-direct-ico {
      width: 22px !important;
      height: 22px !important;
      flex-shrink: 0 !important;
    }

    html body .ant-layout-sider .op-sider-overtun-pill,
    html body .ant-layout-sider .op-sider-domains-pill,
    html body .ant-layout-sider .op-sider-direct-pill {
      padding: 1px 6px !important;
      font-size: 9px !important;
      flex-shrink: 0 !important;
    }

    html body .ant-layout-sider:not(.ant-layout-sider-collapsed) .op-sider-overtun-lbl,
    html body .ant-layout-sider:not(.ant-layout-sider-collapsed) .op-sider-domains-lbl,
    html body .ant-layout-sider:not(.ant-layout-sider-collapsed) .op-sider-direct-lbl,
    html body .ant-layout-sider:not(.ant-layout-sider-collapsed) .op-sider-lang-text,
    html body .ant-layout-sider:not(.ant-layout-sider-collapsed) .op-sider-btn-label {
      display: inline-block !important;
      opacity: 1 !important;
      visibility: visible !important;
      white-space: nowrap !important;
      overflow: visible !important;
      text-overflow: clip !important;
      font-size: 11.5px !important;
      font-weight: 700 !important;
      line-height: 1.3 !important;
      flex: 1 1 auto !important;
      min-width: 0 !important;
      text-align: start !important;
      unicode-bidi: plaintext !important;
      transition: none !important;
    }

    html body .ant-layout-sider:not(.ant-layout-sider-collapsed) .op-sider-overtun-pill,
    html body .ant-layout-sider:not(.ant-layout-sider-collapsed) .op-sider-domains-pill,
    html body .ant-layout-sider:not(.ant-layout-sider-collapsed) .op-sider-direct-pill,
    html body .ant-layout-sider:not(.ant-layout-sider-collapsed) .op-sider-lang-right,
    html body .ant-layout-sider:not(.ant-layout-sider-collapsed) .op-sider-lang-code,
    html body .ant-layout-sider:not(.ant-layout-sider-collapsed) .op-sider-lang-chev {
      display: inline-flex !important;
      opacity: 1 !important;
      visibility: visible !important;
      white-space: nowrap !important;
      flex-shrink: 0 !important;
      transition: none !important;
    }

    /* 2) Resellers button: flat & uniform with standard menu items (no box/border/pill) */
    html body .ant-layout-sider .op-sider-resellers-nav {
      background: transparent !important;
      border: none !important;
      box-shadow: none !important;
      transform: none !important;
      border-radius: 8px !important;
      height: 40px !important;
      width: calc(100% - 8px) !important;
      margin: 4px !important;
      padding: 0 20px !important;
      justify-content: flex-start !important;
      align-items: center !important;
      gap: 10px !important;
      color: var(--ant-color-text, rgba(255, 255, 255, 0.85)) !important;
      font-size: 14px !important;
      font-weight: 500 !important;
      transition: background .15s, color .15s !important;
    }

    html body .ant-layout-sider .op-sider-resellers-nav:hover {
      background: var(--ant-control-item-bg-hover, rgba(255, 255, 255, 0.08)) !important;
      border: none !important;
      box-shadow: none !important;
      transform: none !important;
      color: var(--ant-color-text, #fff) !important;
    }

    html body .ant-layout-sider .op-sider-resellers-nav.is-active {
      background: var(--ant-color-primary-bg, rgba(22, 119, 255, 0.16)) !important;
      color: var(--ant-color-primary, #60a5fa) !important;
      border: none !important;
      box-shadow: none !important;
      transform: none !important;
    }

    html body .ant-layout-sider .op-sider-resellers-left {
      display: inline-flex !important;
      align-items: center !important;
      gap: 10px !important;
      min-width: 0 !important;
      flex: 1 1 auto !important;
    }

    html body .ant-layout-sider .op-sider-resellers-ico {
      background: transparent !important;
      border: none !important;
      box-shadow: none !important;
      width: 16px !important;
      height: 16px !important;
      color: inherit !important;
      flex-shrink: 0 !important;
      display: inline-flex !important;
      align-items: center !important;
      justify-content: center !important;
    }

    html body .ant-layout-sider .op-sider-resellers-badge {
      display: none !important;
    }

    html body .ant-layout-sider:not(.ant-layout-sider-collapsed) .op-sider-resellers-lbl {
      display: inline-block !important;
      opacity: 1 !important;
      visibility: visible !important;
      color: inherit !important;
      font-size: 14px !important;
      font-weight: 500 !important;
      white-space: nowrap !important;
      overflow: visible !important;
      width: auto !important;
      max-width: none !important;
      transition: none !important;
    }

    /* 3) COLLAPSED state: instant 0ms sync with top AntD menu */
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-overtun-lbl,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-overtun-pill,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-domains-lbl,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-domains-pill,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-direct-lbl,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-direct-pill,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-resellers-lbl,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-salesbot-lbl,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-salesbot-badge,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-lang-text,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-lang-right,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-lang-code,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-lang-chev,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-btn-label {
      display: none !important;
      opacity: 0 !important;
      transition: none !important;
    }

    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-overtun-btn,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-domains-btn,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-direct-btn,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-resellers-nav,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-salesbot-item,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-lang-btn,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-theme-btn,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-tg-support-item,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-ovpn-btn {
      justify-content: center !important;
      padding-inline: 0 !important;
      gap: 0 !important;
    }

    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-overtun-left,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-resellers-left,
    html body .ant-layout-sider.ant-layout-sider-collapsed .op-sider-lang-left {
      justify-content: center !important;
      flex: 0 0 auto !important;
      gap: 0 !important;
      margin: 0 !important;
    }
  `;

  // Sync .op-is-collapsed instantly with .ant-layout-sider-collapsed & ensure reseller label exists
  function syncSiderNow() {
    const sider = document.querySelector(".ant-layout-sider");
    if (!sider) return;
    const isCollapsed = sider.classList.contains("ant-layout-sider-collapsed");
    sider.classList.toggle("op-is-collapsed", isCollapsed);

    // Fix RTL/bidi direction on bottom labels
    sider.querySelectorAll(
      ".op-sider-overtun-lbl, .op-sider-domains-lbl, .op-sider-direct-lbl, .op-sider-btn-label, .op-sider-resellers-lbl"
    ).forEach(el => {
      if (el.getAttribute("dir") !== "auto") el.setAttribute("dir", "auto");
    });

    // Guarantee visible Resellers label if empty or missing
    const rsBtn = sider.querySelector(".op-sider-resellers-nav");
    if (rsBtn) {
      let lbl = rsBtn.querySelector(".op-sider-resellers-lbl");
      if (!lbl) {
        const left = rsBtn.querySelector(".op-sider-resellers-left") || rsBtn;
        lbl = document.createElement("span");
        lbl.className = "op-sider-resellers-lbl";
        left.appendChild(lbl);
      }
      if (!lbl.textContent || !lbl.textContent.trim()) {
        const isFa = /فارسی|خروج|مسیریابی/.test(sider.textContent || "");
        lbl.textContent = isFa ? "نمایندگی" : "Resellers";
      }
    }
  }

  let observed = null;
  const classObs = new MutationObserver(syncSiderNow);

  function attachObserver() {
    if (observed && observed.isConnected) {
      const lbl = observed.querySelector(".op-sider-resellers-lbl");
      if (lbl && lbl.textContent && lbl.textContent.trim()) return;
    }
    const sider = document.querySelector(".ant-layout-sider");
    if (sider && sider !== observed) {
      observed = sider;
      classObs.disconnect();
      classObs.observe(sider, { attributes: true, attributeFilter: ["class"] });
    }
    syncSiderNow();
  }

  attachObserver();
  setInterval(attachObserver, 2500);
})();
/* OV_SIDEBAR_SYNC_END */

/* OV_VERSION_V120_START */
(function () {
  const TARGET_VER = "v1.3.0";
  const EXACT_RE = /^v?1\.[02]\.0$/i;
  const BRAND_RE = /(Over-Panel\s*)v?1\.[02]\.0/gi;
  const SKIP_TAGS = new Set(["SCRIPT", "STYLE", "TEXTAREA", "INPUT", "CODE", "PRE", "NOSCRIPT"]);

  function updatePanelVersion(root) {
    if (!root) return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let node;
    while ((node = walker.nextNode())) {
      const parent = node.parentElement;
      if (!parent || SKIP_TAGS.has(parent.tagName)) continue;
      const val = node.nodeValue;
      if (!val || val.indexOf("1.0.0") === -1) continue;

      const trimmed = val.trim();
      if (EXACT_RE.test(trimmed)) {
        node.nodeValue = val.replace(trimmed, TARGET_VER);
      } else if (BRAND_RE.test(val)) {
        BRAND_RE.lastIndex = 0;
        node.nodeValue = val.replace(BRAND_RE, "$1" + TARGET_VER);
      } else if (parent.closest(".sider-version, .op-login-mini-foot, .op-sider-meta, .op-sider-tagline")) {
        node.nodeValue = val.replace(/v?1\.[02]\.0/gi, TARGET_VER);
      }
    }
  }

  let verRaf = 0;
  const scheduleVerSync = () => {
    if (verRaf) return;
    verRaf = requestAnimationFrame(() => {
      verRaf = 0;
      updatePanelVersion(document.body);
    });
  };

  if (document.body) updatePanelVersion(document.body);
  const vmo = new MutationObserver(scheduleVerSync);
  vmo.observe(document.documentElement, { childList: true, subtree: true, characterData: true });
})();
/* OV_VERSION_V120_END */
